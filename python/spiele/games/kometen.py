"""Kometenfeld – mit dem Schiff Kometen zerschießen, ohne mit ihnen zusammenzustoßen
(Python-Fassung von src/games/kometen.html)."""

from __future__ import annotations

import math
import random
from collections.abc import Callable

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QBrush, QColor, QLinearGradient, QPainter, QPen, QRadialGradient

from spiele import kern
from spiele.leinwand import (
    EchtzeitFeld,
    Funken,
    banner,
    draw_bursts,
    draw_stars,
    flaeche,
    halo,
    kreis,
    make_stars,
    orb,
    score_spec,
    shade,
)
from spiele.rahmen import Spieler
from spiele.ton import ton

# ===== Logik =====
# Was einen Rand verlässt, erscheint am gegenüberliegenden wieder. Das Schiff hat Position,
# Geschwindigkeit und Blickwinkel a (0 = nach oben, im Uhrzeigersinn).
VW, VH = 400, 500
TURN, THRUST, DRAG, MAX_V, SHIP_R = 3.8, 240, 0.6, 280, 9
SHOT_SPEED, SHOT_LIFE, SHOT_COOLDOWN, MAX_SHOTS = 400, 0.85, 0.2, 5
SAFE_TIME = 2.5
# Kometengrößen: Radius und Punkte (3 = groß, 2 = mittel, 1 = klein)
SIZES = {3: {"r": 34, "points": 20}, 2: {"r": 20, "points": 50}, 1: {"r": 11, "points": 100}}
WAVE_BONUS = 100
# Stärke → große Kometen in Welle 1 und deren Grundtempo
LEVELS = {
    1: {"count": 3, "speed": 30},
    2: {"count": 4, "speed": 38},
    3: {"count": 4, "speed": 46},
    4: {"count": 5, "speed": 54},
    5: {"count": 6, "speed": 62},
}


def wave_speed(wave: int) -> float:
    """Je Welle 7 % schneller."""
    return 1 + 0.07 * (wave - 1)


def wrap(o: dict) -> None:
    """Position auf das Spielfeld zurückholen (wie % in JS, also mit fmod)."""
    o["x"] = math.fmod(o["x"] + VW, VW)
    o["y"] = math.fmod(o["y"] + VH, VH)


def wrap_dist(a: dict, b: dict) -> float:
    """Kürzester Abstand zweier Punkte unter Berücksichtigung des Umlaufs."""
    dx, dy = abs(a["x"] - b["x"]), abs(a["y"] - b["y"])
    return math.hypot(min(dx, VW - dx), min(dy, VH - dy))


def make_comet(rnd: Callable[[], float], x: float, y: float, size: int, speed: float) -> dict:
    """Komet mit unregelmäßigem Umriss: 10 Eckpunkte mit eigenem Abstand zur Mitte."""
    a = rnd() * 2 * math.pi
    v = speed * (0.7 + rnd() * 0.6)
    rot = rnd() * 6
    spin = (rnd() - 0.5) * 1.6
    shape = [0.75 + rnd() * 0.35 for _ in range(10)]
    return {
        "x": x,
        "y": y,
        "size": size,
        "vx": math.cos(a) * v,
        "vy": math.sin(a) * v,
        "rot": rot,
        "spin": spin,
        "shape": shape,
    }


def new_wave(
    word: str, level: int, wave: int, ship: dict
) -> tuple[list[dict], Callable[[], float]]:
    """Große Kometen am Rand verteilen, mindestens 130 Einheiten vom Schiff entfernt.
    Liefert die Kometen und die Zufallsquelle der Welle (für die Bruchstücke)."""
    cfg = LEVELS[level]
    rnd = kern.seeded("kometen", word, level, wave)
    comets: list[dict] = []
    n = cfg["count"] + wave - 1
    v = cfg["speed"] * wave_speed(wave)
    while len(comets) < n:
        x = rnd() * VW
        y = rnd() * VH
        c = make_comet(rnd, x, y, 3, v)
        if wrap_dist(c, ship) > 130:
            comets.append(c)
    return comets, rnd


SPEC = score_spec("kometen", "Welle")


# ===== Oberfläche =====
class Feld(EchtzeitFeld):
    VW, VH = VW, VH
    TASTEN = {
        Qt.Key.Key_Left: "left",
        Qt.Key.Key_Right: "right",
        Qt.Key.Key_Up: "thrust",
        Qt.Key.Key_Space: "fire",
        Qt.Key.Key_A: "left",
        Qt.Key.Key_D: "right",
        Qt.Key.Key_W: "thrust",
    }

    def __init__(self, rahmen) -> None:
        super().__init__(rahmen)
        self.lives_lbl = self.wert("Leben")
        self.wave_lbl = self.wert("Welle")
        self.halteknopf("⟲", "left", 0)
        self.halteknopf("⟳", "right", 1)
        self.halteknopf("Schub", "thrust", 2)
        self.halteknopf("Feuer", "fire", 3)
        self.funken = Funken()

    def beginne(self, spieler: Spieler) -> str | None:
        self.word, self.level = spieler.word, spieler.level
        self.cfg = LEVELS[spieler.level]
        self.wave, self.points, self.lives = 1, 0, 3
        self.stars = make_stars(kern.seeded("kometen", spieler.word, "sterne"), 70, VW, VH)
        self.thrusting = False
        self.bursts: list[dict] = []
        self.cool = 0.0
        self.funken.clear()
        self.reset_ship(0)
        self.start_wave()
        self._anzeigen()
        return None

    def reset_ship(self, safe: float) -> None:
        self.ship = {"x": VW / 2, "y": VH / 2, "vx": 0.0, "vy": 0.0, "a": 0.0, "safe": safe}

    def start_wave(self) -> None:
        self.comets, self.rnd = new_wave(self.word, self.level, self.wave, self.ship)
        self.shots: list[dict] = []
        self.mode, self.freeze = "ready", 1.4

    def schritt(self, dt: float) -> None:
        if self.zeit_abgelaufen():
            self.time_up = True
            self._end()
            return
        for b in self.bursts:
            b["t"] -= dt
        self.bursts = [b for b in self.bursts if b["t"] > 0]
        self.funken.update(dt)
        for c in self.comets:  # Kometen treiben auch in den Pausen weiter
            c["x"] += c["vx"] * dt
            c["y"] += c["vy"] * dt
            c["rot"] += c["spin"] * dt
            wrap(c)
        if self.mode != "play":
            self.freeze -= dt
            if self.freeze <= 0:
                if self.mode == "ready":
                    self.mode = "play"
                elif self.mode == "dead":
                    if not self.lives:
                        self._end()
                        return
                    self.reset_ship(SAFE_TIME)
                    self.mode = "play"
                elif self.mode == "clear":
                    self.wave += 1
                    self.start_wave()
            self._anzeigen()
            return
        self.fly_ship(dt)
        self.move_shots(dt)
        if self.mode == "play":
            self.crash()
        if self.mode == "play" and not self.comets:
            self.points += WAVE_BONUS * self.wave
            self.mode, self.freeze = "clear", 1.6
            ton.play("level")
        self._anzeigen()

    def fly_ship(self, dt: float) -> None:
        """Drehen, Schub in Blickrichtung (höchstens MAX_V), sonst langsam abbremsen; schießen."""
        ship = self.ship
        if "left" in self.held:
            ship["a"] -= TURN * dt
        if "right" in self.held:
            ship["a"] += TURN * dt
        self.thrusting = "thrust" in self.held
        sx, sy = math.sin(ship["a"]), -math.cos(ship["a"])
        if self.thrusting:
            ship["vx"] += sx * THRUST * dt
            ship["vy"] += sy * THRUST * dt
            j = (random.random() - 0.5) * 40  # Abgas nach hinten (nur Bild)
            self.funken.emit(
                ship["x"] - sx * 9,
                ship["y"] - sy * 9,
                -sx * 120 + sy * j + ship["vx"],
                -sy * 120 - sx * j + ship["vy"],
                self.cc["warn"],
                0.35,
                1.8,
            )
        damp = math.exp(-DRAG * dt)
        v = math.hypot(ship["vx"], ship["vy"])
        cap = MAX_V / v if v > MAX_V else 1
        ship["vx"] *= damp * cap
        ship["vy"] *= damp * cap
        ship["x"] += ship["vx"] * dt
        ship["y"] += ship["vy"] * dt
        wrap(ship)
        ship["safe"] = max(0.0, ship["safe"] - dt)
        self.cool -= dt
        if "fire" in self.held and self.cool <= 0 and len(self.shots) < MAX_SHOTS:
            self.shots.append(
                {
                    "x": ship["x"] + sx * 12,
                    "y": ship["y"] + sy * 12,
                    "vx": sx * SHOT_SPEED + ship["vx"],
                    "vy": sy * SHOT_SPEED + ship["vy"],
                    "life": SHOT_LIFE,
                }
            )
            self.cool = SHOT_COOLDOWN
            ton.play("laser", 1.3)

    def move_shots(self, dt: float) -> None:
        """Schüsse bewegen (mit Umlauf), nach SHOT_LIFE verlöschen; Treffer zerbrechen Kometen."""
        bleiben = []
        for s in self.shots:
            s["x"] += s["vx"] * dt
            s["y"] += s["vy"] * dt
            wrap(s)
            s["life"] -= dt
            if s["life"] <= 0:
                continue
            hit = next((c for c in self.comets if wrap_dist(c, s) < SIZES[c["size"]]["r"]), None)
            if not hit:
                bleiben.append(s)
                continue
            self.break_comet(hit)
        self.shots = bleiben

    def break_comet(self, c: dict) -> None:
        """Punkte, Explosionsring und (außer bei kleinen) zwei kleinere, schnellere Teile."""
        self.comets = [k for k in self.comets if k is not c]
        size = c["size"]
        self.points += SIZES[size]["points"]
        self.bursts.append(
            {
                "x": c["x"],
                "y": c["y"],
                "t": 0.4,
                "dur": 0.4,
                "r": SIZES[size]["r"],
                "color": self.cc["accent"],
            }
        )
        self.funken.burst(c["x"], c["y"], "#9fe8ff", 6 + 5 * size, 60 + 30 * size)
        ton.play("hit", 1.5 - 0.25 * size)
        if size > 1:
            v = math.hypot(c["vx"], c["vy"]) * 1.25
            for _ in range(2):
                self.comets.append(make_comet(self.rnd, c["x"], c["y"], size - 1, v))

    def crash(self) -> None:
        """Zusammenstoß Schiff–Komet (außer während der Unverwundbarkeit)."""
        ship = self.ship
        if ship["safe"] > 0:
            return
        c = next(
            (k for k in self.comets if wrap_dist(k, ship) < SIZES[k["size"]]["r"] + SHIP_R), None
        )
        if not c:
            return
        self.lives -= 1
        self.bursts.append(
            {"x": ship["x"], "y": ship["y"], "t": 0.8, "dur": 0.8, "r": 40, "color": self.cc["bad"]}
        )
        self.funken.burst(ship["x"], ship["y"], self.cc["warn"], 30, 160, 1)
        ton.play("boom")
        self.blitz()
        self.break_comet(c)
        self.shots = []
        self.mode, self.freeze = "dead", 1.4

    def _anzeigen(self) -> None:
        self.punkte(self.points)
        self.lives_lbl.setText(str(self.lives))
        self.wave_lbl.setText(str(self.wave))

    def malen(self, p: QPainter) -> None:
        c, t = self.cc, self.t
        draw_stars(p, self.stars, c["ink"], t, 0, 0)
        for k in self.comets:  # eisige Brocken mit Schweif gegen die Flugrichtung
            r = SIZES[k["size"]]["r"]
            v = math.hypot(k["vx"], k["vy"]) or 1
            ex, ey = k["x"] - k["vx"] / v * r * 3, k["y"] - k["vy"] / v * r * 3
            tail = QLinearGradient(k["x"], k["y"], ex, ey)
            tail.setColorAt(0, QColor(120, 220, 255, 89))
            tail.setColorAt(1, QColor(120, 220, 255, 0))
            pen = QPen(QBrush(tail), r * 1.3)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            p.setPen(pen)
            p.drawLine(QPointF(k["x"], k["y"]), QPointF(ex, ey))
            n = len(k["shape"])
            pts = []
            for i, f in enumerate(k["shape"]):
                a = k["rot"] + i * 2 * math.pi / n
                pts.append((k["x"] + math.cos(a) * r * f, k["y"] + math.sin(a) * r * f))
            g = QRadialGradient(
                QPointF(k["x"], k["y"]), r * 1.1, QPointF(k["x"] - r * 0.4, k["y"] - r * 0.4)
            )
            g.setColorAt(0, QColor("#e6f6ff"))
            g.setColorAt(0.45, QColor("#7f9cc4"))
            g.setColorAt(1, QColor("#2e3a66"))
            halo(p, k["x"], k["y"], r * 1.4, "#6fd8ff", 0.3)
            rand = QPen(QColor(200, 240, 255, 179), 1.2)
            rand.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            flaeche(p, pts, QBrush(g), rand)
            for i in range(k["size"]):  # Krater
                a = k["rot"] * 0.7 + i * 2.1
                kreis(
                    p,
                    k["x"] + math.cos(a) * r * 0.4,
                    k["y"] + math.sin(a) * r * 0.4,
                    r * 0.16,
                    QColor(20, 30, 70, 89),
                )
        for s in self.shots:
            halo(p, s["x"], s["y"], 7, c["lamp"], 1)
        for s in self.shots:
            kreis(p, s["x"], s["y"], 1.8, "#fff")
        self.funken.draw(p)
        ship = self.ship
        if self.mode != "dead" and (ship["safe"] <= 0 or math.floor(t * 8) % 2):
            self._schiff(p)
        draw_bursts(p, self.bursts)
        msg = {
            "ready": f"Welle {self.wave}",
            "dead": "Zusammenstoß!" if self.lives else "Spiel vorbei",
            "clear": "Feld geräumt!",
        }.get(self.mode)
        if msg:
            banner(p, msg, VW / 2, VH * 0.3, 20, c)

    def _schiff(self, p: QPainter) -> None:
        """Schmaler Pfeil in Blickrichtung, beim Schub eine flackernde Flamme."""
        c, t, ship = self.cc, self.t, self.ship
        p.save()
        p.translate(ship["x"], ship["y"])
        p.rotate(math.degrees(ship["a"]))
        if self.thrusting and self.mode == "play":
            halo(p, 0, 11, 10, c["warn"], 0.9)
            flaeche(p, [(-4, 7), (0, 15 + 5 * math.sin(t * 40)), (4, 7)], c["lamp"])
        if ship["safe"] > 0:  # Schutzschild
            kreis(p, 0, 0, 16 + math.sin(t * 8), None, QPen(shade(c["ok"], 0, 0.5), 1.5))
        g = QLinearGradient(-8, 0, 8, 0)
        g.setColorAt(0, shade(c["accent"], -0.3))
        g.setColorAt(0.5, shade(c["accent"], 0.6))
        g.setColorAt(1, shade(c["accent"], -0.3))
        halo(p, 0, 0, 18, c["accent"], 0.35)
        flaeche(
            p, [(0, -12), (8, 9), (0, 5), (-8, 9)], QBrush(g), QPen(shade(c["accent"], 0.5), 1.5)
        )
        orb(p, 0, -2, 2.6, c["ok"])  # Cockpit
        p.restore()

    def _end(self) -> None:
        if not self.playing:
            return
        self.ende(
            ("Zeit abgelaufen – " if self.time_up else "Spiel vorbei – ") + f"{self.points} Punkte",
            f"Bis Welle {self.wave} gekommen. Deine Ergebniszeile:",
            self.points,
            "Welle",
            self.wave,
            delay=1200,
        )
