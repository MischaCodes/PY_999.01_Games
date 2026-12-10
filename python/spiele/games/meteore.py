"""Meteorschauer – Abwehrwolken schützen die Kuppeln der Mondstation
(Python-Fassung von src/games/meteore.html)."""

from __future__ import annotations

import math
import random
from collections.abc import Callable

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QBrush,
    QColor,
    QKeyEvent,
    QLinearGradient,
    QPainter,
    QPen,
    QRadialGradient,
)

from spiele import kern
from spiele.leinwand import (
    EchtzeitFeld,
    Funken,
    banner,
    clamp,
    draw_bursts,
    draw_stars,
    flaeche,
    halo,
    kreis,
    linie,
    make_stars,
    orb,
    score_spec,
    shade,
)
from spiele.rahmen import Spieler
from spiele.ton import ton

# ===== Logik =====
# Spielfeld VW × VH Einheiten, y wächst nach unten; GROUND ist die Mondoberfläche.
# Der Abwehrturm steht in der Mitte (TOWER), die Kuppeln links und rechts davon (DOMES).
VW, VH, GROUND = 400, 500, 474
TOWER = (VW / 2, GROUND - 6)
DOMES = [45, 105, 160, 240, 295, 355]  # x-Positionen der Kuppeln
DOME_R = 17
CHARGE_SPEED = 430  # Tempo einer Abwehrladung (Einheiten/s)
CLOUD_R, CLOUD_GROW, CLOUD_HOLD, CLOUD_FADE = 34, 0.45, 0.2, 0.4  # große Abwehrwolke
CHAIN_R, CHAIN_DUR = 17, 0.55  # kleine Wolke eines zerstörten Meteors
CROSS_SPEED = 260  # Fadenkreuz per Tasten
METEOR_POINTS, DOME_BONUS, AMMO_BONUS = 25, 100, 10
# Spielstärke → Grundtempo, Anteil der Meteore, die sich teilen, Abwehrwolken je Welle
LEVELS = {
    1: {"speed": 32, "split": 0, "ammo": 18},
    2: {"speed": 40, "split": 0.08, "ammo": 17},
    3: {"speed": 48, "split": 0.14, "ammo": 16},
    4: {"speed": 56, "split": 0.2, "ammo": 15},
    5: {"speed": 64, "split": 0.26, "ammo": 14},
}


def wave_speed(wave: int) -> float:
    """Je Welle 10 % schneller."""
    return 1 + 0.1 * (wave - 1)


def wave_count(wave: int, strength: int) -> int:
    """Zahl der Meteore einer Welle."""
    return 8 + 2 * wave + strength


def cloud_radius(age: float) -> float:
    """Radius einer Abwehrwolke nach age Sekunden: wachsen, halten, schrumpfen; 0 = vorbei."""
    if age < CLOUD_GROW:
        return CLOUD_R * (age / CLOUD_GROW)
    if age < CLOUD_GROW + CLOUD_HOLD:
        return CLOUD_R
    k = (age - CLOUD_GROW - CLOUD_HOLD) / CLOUD_FADE
    return CLOUD_R * (1 - k) if k < 1 else 0


def chain_radius(age: float) -> float:
    """Kleine Kettenwolke: wächst und schrumpft gleichmäßig."""
    k = age / CHAIN_DUR
    return CHAIN_R * math.sin(math.pi * k) if k < 1 else 0


def launch(
    rnd: Callable[[], float], x: float, y: float, split: float | None, domes: list[bool], v: float
) -> dict:
    """Meteor von (x, y) auf eine stehende Kuppel (selten den Boden daneben) starten."""
    standing = [d for d, steht in zip(DOMES, domes, strict=True) if steht]
    if standing and rnd() < 0.85:
        tx = standing[kern.rand_int(rnd, len(standing))]
    else:
        tx = 10 + rnd() * (VW - 20)
    dx, dy = tx - x, GROUND - y
    n = math.hypot(dx, dy)
    return {"x0": x, "y0": y, "x": x, "y": y, "vx": dx / n * v, "vy": dy / n * v, "split": split}


def spawn(rnd: Callable[[], float], cfg: dict, wave: int, domes: list[bool]) -> tuple[float, dict]:
    """Nächsten Meteor oben an zufälliger Stelle losschicken. Liefert die Wartezeit bis zum
    nächsten und den Meteor; manche teilen sich später auf der Höhe „split“."""
    spawn_in = (0.6 + rnd() * 1.1) / wave_speed(wave)
    split = 120 + rnd() * 140 if rnd() < cfg["split"] else None
    x = 10 + rnd() * (VW - 20)
    return spawn_in, launch(rnd, x, -8, split, domes, cfg["speed"] * wave_speed(wave))


SPEC = score_spec("meteore", "Welle")
KRATER = [(20, 14), (130, 10), (200, 18), (270, 9), (330, 15), (385, 8)]


# ===== Oberfläche =====
class Feld(EchtzeitFeld):
    VW, VH = VW, VH
    TASTEN = {
        Qt.Key.Key_Left: "left",
        Qt.Key.Key_Right: "right",
        Qt.Key.Key_Up: "up",
        Qt.Key.Key_Down: "down",
    }

    def __init__(self, rahmen) -> None:
        super().__init__(rahmen)
        self.domes_lbl = self.wert("Kuppeln", "6")
        self.ammo_lbl = self.wert("Abwehr")
        self.wave_lbl = self.wert("Welle")
        self.halteknopf("←", "left", 0)
        self.halteknopf("↑", "up", 1)
        self.tippknopf("Los", lambda: self.fire(self.cross[0], self.cross[1]), 2)
        self.halteknopf("↓", "down", 3)
        self.halteknopf("→", "right", 4)
        self.fx = Funken()

    def beginne(self, spieler: Spieler) -> str | None:
        self.word, self.strength = spieler.word, spieler.level
        self.cfg = LEVELS[spieler.level]
        self.wave, self.points = 1, 0
        self.domes = [True] * len(DOMES)
        self.stars = make_stars(kern.seeded("meteore", spieler.word, "sterne"), 80, VW, GROUND - 20)
        self.cross = [VW / 2, VH / 2]
        self.note = ""
        self.new_wave()
        self._anzeigen()
        return None

    def new_wave(self) -> None:
        """Volle Munition, Zahl der Meteore festlegen; eigene Zufallsquelle je Welle."""
        self.rnd = kern.seeded("meteore", self.word, self.strength, self.wave)
        self.meteors: list[dict] = []
        self.charges: list[dict] = []
        self.clouds: list[dict] = []
        self.impacts: list[dict] = []
        self.fx.clear()
        self.ammo = self.cfg["ammo"]
        self.to_spawn = wave_count(self.wave, self.strength)
        self.spawn_in = 1.0
        self.mode, self.freeze = "ready", 1.4

    def schritt(self, dt: float) -> None:
        if self.zeit_abgelaufen():
            self.time_up = True
            self._end()
            return
        self.update_spiel(dt)
        self._anzeigen()

    def update_spiel(self, dt: float) -> None:
        for m in self.impacts:
            m["t"] -= dt
        self.impacts = [m for m in self.impacts if m["t"] > 0]
        self.fx.update(dt)
        self.move_cross(dt)
        if self.mode != "play":
            self.freeze -= dt
            if self.freeze <= 0:
                self.after_freeze()
            return
        self.spawn(dt)
        self.move_meteors(dt)
        self.move_charges(dt)
        self.burn_clouds(dt)
        # Welle vorbei, wenn nichts mehr kommt und alles verglüht ist
        if self.mode == "play" and not (
            self.to_spawn or self.meteors or self.charges or self.clouds
        ):
            self.finish_wave()

    def after_freeze(self) -> None:
        """Ende einer Pause: ready → los, clear → nächste Welle, over → Spielende."""
        if self.mode == "ready":
            self.mode = "play"
        elif self.mode == "clear":
            self.wave += 1
            self.new_wave()
        elif self.mode == "over":
            self._end()

    def move_cross(self, dt: float) -> None:
        """Fadenkreuz mit Tasten oder Knöpfen bewegen (nicht unter den Boden)."""
        dx = ("right" in self.held) - ("left" in self.held)
        dy = ("down" in self.held) - ("up" in self.held)
        self.cross[0] = clamp(self.cross[0] + dx * CROSS_SPEED * dt, 5, VW - 5)
        self.cross[1] = clamp(self.cross[1] + dy * CROSS_SPEED * dt, 5, GROUND - 40)

    def spawn(self, dt: float) -> None:
        if not self.to_spawn:
            return
        self.spawn_in -= dt
        if self.spawn_in > 0:
            return
        self.to_spawn -= 1
        self.spawn_in, m = spawn(self.rnd, self.cfg, self.wave, self.domes)
        self.meteors.append(m)

    def move_meteors(self, dt: float) -> None:
        """Meteore bewegen; an der Teilungshöhe in zwei teilen; am Boden einschlagen."""
        born: list[tuple[float, float]] = []
        bleiben = []
        for m in self.meteors:
            m["x"] += m["vx"] * dt
            m["y"] += m["vy"] * dt
            if m["split"] is not None and m["y"] >= m["split"]:
                m["split"] = None
                born += [(m["x"], m["y"])] * 2
            if m["y"] < GROUND - 4:
                bleiben.append(m)
                continue
            self.impacts.append(
                {"x": m["x"], "y": GROUND, "t": 0.6, "dur": 0.6, "r": 26, "color": self.cc["bad"]}
            )
            self.fx.burst(m["x"], GROUND - 2, self.cc["warn"], 18, 140, 0.8, 200)
            ton.play("boom")
            for i, x in enumerate(DOMES):
                if self.domes[i] and abs(x - m["x"]) < DOME_R + 6:
                    self.domes[i] = False
                    self.blitz()
            if not any(self.domes):
                self.mode, self.freeze, self.note = "over", 2, "Alle Kuppeln zerstört"
        self.meteors = bleiben
        v = self.cfg["speed"] * wave_speed(self.wave)
        for x, y in born:
            self.meteors.append(launch(self.rnd, x, y, None, self.domes, v))

    def move_charges(self, dt: float) -> None:
        """Abwehrladungen fliegen geradlinig zum Ziel und gehen dort als Wolke auf."""
        bleiben = []
        for c in self.charges:
            dx, dy = c["tx"] - c["x"], c["ty"] - c["y"]
            n, s = math.hypot(dx, dy), CHARGE_SPEED * dt
            if n <= s:
                self.clouds.append({"x": c["tx"], "y": c["ty"], "age": 0.0, "chain": False})
                continue
            c["x"] += dx / n * s
            c["y"] += dy / n * s
            bleiben.append(c)
        self.charges = bleiben

    @staticmethod
    def _radius(c: dict) -> float:
        return chain_radius(c["age"]) if c["chain"] else cloud_radius(c["age"])

    def burn_clouds(self, dt: float) -> None:
        """Wolken altern; jeder Meteor in einer Wolke zerfällt und hinterlässt eine Kettenwolke."""
        for c in self.clouds:
            c["age"] += dt
        self.clouds = [c for c in self.clouds if self._radius(c) > 0 or c["age"] < 0.05]
        i = 0
        while i < len(self.clouds):  # neue Kettenwolken kommen hinten dazu und wirken mit
            c = self.clouds[i]
            r = self._radius(c)
            bleiben = []
            for m in self.meteors:
                if math.hypot(m["x"] - c["x"], m["y"] - c["y"]) > r:
                    bleiben.append(m)
                    continue
                self.points += METEOR_POINTS
                self.clouds.append({"x": m["x"], "y": m["y"], "age": 0.0, "chain": True})
                self.fx.burst(m["x"], m["y"], self.cc["lamp"], 10, 90)
                ton.play("pop", 0.8 + random.random() * 0.6)
            self.meteors = bleiben
            i += 1

    def finish_wave(self) -> None:
        """Bonus für Kuppeln und übrige Munition; alle drei Wellen eine Kuppel zurück."""
        self.points += DOME_BONUS * sum(self.domes) + AMMO_BONUS * self.ammo
        self.note = "Welle geschafft!"
        if self.wave % 3 == 0 and False in self.domes:
            self.domes[self.domes.index(False)] = True
            self.note = "Kuppel wieder aufgebaut"
        self.mode, self.freeze = "clear", 1.8
        ton.play("level")

    def fire(self, x: float, y: float) -> None:
        """Abwehrladung zum Punkt (x, y) – nur im Spiel, mit Munition und über dem Turm."""
        if not self.playing or self.mode != "play" or self.ammo <= 0 or y > GROUND - 30:
            return
        self.ammo -= 1
        self.charges.append({"x": TOWER[0], "y": TOWER[1] - 10, "tx": x, "ty": y})
        ton.play("shoot")

    def _anzeigen(self) -> None:
        self.punkte(self.points)
        self.domes_lbl.setText(str(sum(self.domes)))
        self.ammo_lbl.setText(str(self.ammo))
        self.wave_lbl.setText(str(self.wave))

    # ----- Zeichnen -----
    def malen(self, p: QPainter) -> None:
        c, t = self.cc, self.t
        draw_stars(p, self.stars, c["ink"], t, 0, 0)
        for m in self.meteors:  # glühender Schweif vom Startpunkt
            tail = QLinearGradient(m["x0"], m["y0"], m["x"], m["y"])
            tail.setColorAt(0, shade(c["warn"], 0, 0))
            tail.setColorAt(1, shade(c["warn"], 0.2, 0.8))
            pen = QPen(QBrush(tail), 3)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            p.setPen(pen)
            p.drawLine(QPointF(m["x0"], m["y0"]), QPointF(m["x"], m["y"]))
            halo(p, m["x"], m["y"], 12, c["warn"], 0.7)
            orb(p, m["x"], m["y"], 4, c["warn"])
        for ch in self.charges:
            trail = QLinearGradient(TOWER[0], TOWER[1] - 10, ch["x"], ch["y"])
            trail.setColorAt(0, shade(c["accent"], 0, 0))
            trail.setColorAt(1, shade(c["accent"], 0.3, 0.9))
            pen = QPen(QBrush(trail), 2)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            p.setPen(pen)
            p.drawLine(QPointF(TOWER[0], TOWER[1] - 10), QPointF(ch["x"], ch["y"]))
            halo(p, ch["x"], ch["y"], 8, c["accent"], 0.9)
            tx, ty = ch["tx"], ch["ty"]  # Zielmarke ×
            linie(p, [(tx - 4, ty - 4), (tx + 4, ty + 4)], c["accent"], 1.5)
            linie(p, [(tx + 4, ty - 4), (tx - 4, ty + 4)], c["accent"], 1.5)
        p.save()
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Plus)
        for cl in self.clouds:
            r = self._radius(cl)
            if r <= 0:
                continue
            col = c["lamp"] if cl["chain"] else c["accent"]
            g = QRadialGradient(QPointF(cl["x"], cl["y"]), r)
            g.setColorAt(0, shade(col, 0.7, 0.85))
            g.setColorAt(0.55, shade(col, 0.1, 0.45))
            g.setColorAt(1, shade(col, 0, 0.12))
            kreis(p, cl["x"], cl["y"], r, QBrush(g), QPen(shade(col, 0.3, 0.8), 1.2))
        p.restore()
        draw_bursts(p, self.impacts)
        self._boden(p)
        self.fx.draw(p)
        self._fadenkreuz(p)
        msg = (
            f"Welle {self.wave}"
            if self.mode == "ready"
            else ""
            if self.mode == "play"
            else self.note
        )
        if msg:
            banner(p, msg, VW / 2, VH * 0.45, 20, c)

    def _boden(self, p: QPainter) -> None:
        """Mondboden mit Kratern, Glaskuppeln (oder Trümmer mit Glut), Abwehrturm."""
        c, t = self.cc, self.t
        g = QLinearGradient(0, GROUND, 0, VH)
        g.setColorAt(0, QColor("#4a4f7a"))
        g.setColorAt(1, QColor("#1c1f3a"))
        p.fillRect(QRectF(0, GROUND, VW, VH - GROUND), QBrush(g))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(0, 0, 0, 64))
        for cx, w in KRATER:
            p.drawEllipse(QPointF(cx, GROUND + 13), w, 3)
        p.fillRect(QRectF(0, GROUND, VW, 1.5), QColor(160, 170, 255, 128))
        for i, x in enumerate(DOMES):
            if self.domes[i]:  # Glaskuppel mit Lichtern
                halo(p, x, GROUND - 6, DOME_R * 1.6, c["accent"], 0.35)
                g = QRadialGradient(QPointF(x, GROUND), DOME_R, QPointF(x - 5, GROUND - 10))
                g.setColorAt(0, QColor(255, 255, 255, 217))
                g.setColorAt(0.35, shade(c["accent"], 0.4, 0.55))
                g.setColorAt(1, shade(c["accent"], -0.2, 0.35))
                p.setPen(QPen(shade(c["accent"], 0.4), 1.5))
                p.setBrush(QBrush(g))
                p.drawChord(
                    QRectF(x - DOME_R, GROUND - DOME_R, 2 * DOME_R, 2 * DOME_R), 0, 180 * 16
                )
                for dx in (-7, 0, 7):
                    kreis(p, x + dx, GROUND - 4, 1.2, c["lamp"])
            else:  # Trümmer und Glut
                for dx in (-10, -3, 5, 11):
                    p.fillRect(QRectF(x + dx, GROUND - 4 - abs(dx) / 4, 4, 4), QColor(c["muted"]))
                halo(p, x, GROUND - 3, 10, c["warn"], 0.25 + 0.15 * math.sin(t * 6 + i))
        tx, ty = TOWER
        g = QLinearGradient(tx - 13, 0, tx + 13, 0)
        g.setColorAt(0, QColor("#9aa2d8"))
        g.setColorAt(0.5, QColor("#e8eaff"))
        g.setColorAt(1, QColor("#5a5f99"))
        flaeche(
            p,
            [(tx - 13, GROUND), (tx - 5, ty - 12), (tx + 5, ty - 12), (tx + 13, GROUND)],
            QBrush(g),
        )
        halo(p, tx, ty - 13, 7 + math.sin(t * 4), c["ok"] if self.ammo else c["bad"], 0.9)

    def _fadenkreuz(self, p: QPainter) -> None:
        """Leuchtendes Fadenkreuz, dreht sich langsam."""
        c = self.cc
        p.save()
        p.translate(self.cross[0], self.cross[1])
        p.rotate(math.degrees(self.t * 0.8))
        halo(p, 0, 0, 14, c["ok"], 0.3)
        kreis(p, 0, 0, 8, None, QPen(QColor(c["ok"]), 1.5))
        for a, b in (
            ((-13, 0), (-4, 0)),
            ((4, 0), (13, 0)),
            ((0, -13), (0, -4)),
            ((0, 4), (0, 13)),
        ):
            linie(p, [a, b], c["ok"], 1.5)
        p.restore()

    # ----- Eingaben -----
    def zeiger_runter(self, x: float, y: float) -> None:
        self.cross = [x, min(y, GROUND - 40)]
        self.fire(x, y)

    def zeiger_bewegt(self, x: float, y: float, gedrueckt: bool) -> None:
        self.cross = [x, min(y, GROUND - 40)]

    def taste(self, ev: QKeyEvent) -> bool:
        if ev.key() == Qt.Key.Key_Space:
            if not ev.isAutoRepeat():
                self.fire(self.cross[0], self.cross[1])
            return True
        return False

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
