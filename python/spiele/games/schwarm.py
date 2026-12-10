"""Schwarmabwehr – eine Drohnenformation abschießen, bevor sie landet
(Python-Fassung von src/games/schwarm.html)."""

from __future__ import annotations

import math
from collections.abc import Callable

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QLinearGradient, QPainter, QPen, QRadialGradient

from spiele import kern
from spiele.leinwand import (
    EchtzeitFeld,
    Funken,
    banner,
    clamp,
    draw_bursts,
    draw_stars,
    flaeche,
    grad_rect,
    halo,
    kreis,
    make_stars,
    orb,
    polygon,
    score_spec,
    shade,
)
from spiele.rahmen import Spieler
from spiele.ton import ton

# ===== Logik =====
# Spielfeld VW × VH Einheiten, y wächst nach unten. Das Schiff fährt auf der Höhe SHIP_Y; die
# Drohnen sitzen in einem Raster (Formation) mit COLS Spalten. Ihre Plätze ergeben sich aus
# Spalte, Reihe und einem gemeinsamen Versatz (fx, fy) der ganzen Formation.
VW, VH = 400, 500
SHIP_Y, SHIP_SPEED = 468, 230
SHOT_SPEED, SHOT_COOLDOWN, MAX_SHOTS = 520, 0.3, 2
COLS, GAP_X, GAP_Y, TOP = 8, 38, 34, 60
FLOOR = 436  # erreicht der Schwarm diese Linie, ist das Spiel vorbei
WAVE_BONUS = 100
# Drohnenarten: Ecken der Form, Punkte, Farbe (p1 … p6 → 0 … 5)
KINDS = [
    {"sides": 6, "points": 30, "color": 4},
    {"sides": 4, "points": 20, "color": 0},
    {"sides": 3, "points": 10, "color": 2},
]
# Spielstärke → Reihen, Marschtempo, Sekunden zwischen gegnerischen Schüssen,
# gleichzeitige Sturzflieger, Tempo gegnerischer Schüsse
LEVELS = {
    1: {"rows": 3, "march": 20, "fire": 1.4, "dive": 1, "bullet": 170},
    2: {"rows": 4, "march": 26, "fire": 1.2, "dive": 1, "bullet": 185},
    3: {"rows": 4, "march": 32, "fire": 1.0, "dive": 2, "bullet": 200},
    4: {"rows": 5, "march": 38, "fire": 0.85, "dive": 2, "bullet": 215},
    5: {"rows": 5, "march": 44, "fire": 0.7, "dive": 3, "bullet": 230},
}


def kind_of_row(r: int, rows: int) -> int:
    """Oberste Reihe Sechsecke, dann Rauten, unten Dreiecke."""
    return 0 if r == 0 else 1 if r <= rows // 2 else 2


def make_swarm(rows: int) -> list[dict]:
    """Neue Formation: jede Drohne mit Spalte, Reihe und Art; dive = Sturzflug (sonst None)."""
    return [
        {"col": c, "row": r, "kind": kind_of_row(r, rows), "alive": True, "dive": None}
        for r in range(rows)
        for c in range(COLS)
    ]


def slot_of(e: dict, fx: float, fy: float) -> tuple[float, float]:
    """Platz einer Drohne in der Formation bei Versatz (fx, fy)."""
    return VW / 2 + (e["col"] - (COLS - 1) / 2) * GAP_X + fx, TOP + e["row"] * GAP_Y + fy


def wave_mode(wave: int) -> str:
    """Wellen 1, 3, 5 …: Marsch nach unten; Wellen 2, 4, 6 …: Sturzflüge."""
    return "marsch" if wave % 2 else "sturz"


def wave_speed(wave: int) -> float:
    """Je Welle wird alles 8 % schneller."""
    return 1 + 0.08 * (wave - 1)


def pick_shooter(rnd: Callable[[], float], swarm: list[dict]) -> dict | None:
    """Unterste Drohne einer zufälligen Spalte (ohne Sturzflieger); None, wenn keine da ist."""
    cols = list(dict.fromkeys(e["col"] for e in swarm if e["alive"] and not e["dive"]))
    if not cols:
        return None
    col = cols[kern.rand_int(rnd, len(cols))]
    low = None
    for e in swarm:
        if (
            e["alive"]
            and not e["dive"]
            and e["col"] == col
            and (low is None or e["row"] > low["row"])
        ):
            low = e
    return low


SPEC = score_spec("schwarm", "Welle")


# ===== Oberfläche =====
class Feld(EchtzeitFeld):
    VW, VH = VW, VH
    TASTEN = {
        Qt.Key.Key_Left: "left",
        Qt.Key.Key_Right: "right",
        Qt.Key.Key_A: "left",
        Qt.Key.Key_D: "right",
        Qt.Key.Key_Space: "fire",
    }

    def __init__(self, rahmen) -> None:
        super().__init__(rahmen)
        self.lives_lbl = self.wert("Leben", "3")
        self.wave_lbl = self.wert("Welle", "1")
        self.halteknopf("←", "left", 0)
        self.halteknopf("Feuer", "fire", 1)
        self.halteknopf("→", "right", 2)
        self.funken = Funken()

    def beginne(self, spieler: Spieler) -> str | None:
        self.word, self.strength = spieler.word, spieler.level
        self.cfg = LEVELS[spieler.level]
        self.wave, self.points, self.lives = 1, 0, 3
        self.stars = make_stars(kern.seeded("schwarm", spieler.word, "sterne"), 70, VW, VH)
        self.cool = 0.0
        self.new_wave()
        self._anzeigen()
        return None

    def new_wave(self) -> None:
        """Frische Formation oben, Schiff in die Mitte, eigene Zufallsquelle der Welle."""
        self.rnd = kern.seeded("schwarm", self.word, self.strength, self.wave)
        self.swarm = make_swarm(self.cfg["rows"])
        self.fx, self.fy, self.dir = 0.0, 0.0, 1
        self.ship_x, self.target_x = VW / 2, None
        self.shots: list[dict] = []
        self.bullets: list[dict] = []
        self.bursts: list[dict] = []
        self.funken.clear()
        self.fire_in, self.dive_in = 1.5, 2.0
        self.mode, self.freeze = "ready", 1.4

    def farbe_p(self, i: int) -> str:
        return self.cc[f"p{i + 1}"]

    def schritt(self, dt: float) -> None:
        if self.zeit_abgelaufen():
            self.time_up = True
            self._end()
            return
        self.update_spiel(dt)
        self._anzeigen()

    def update_spiel(self, dt: float) -> None:
        for b in self.bursts:
            b["t"] -= dt
        self.bursts = [b for b in self.bursts if b["t"] > 0]
        self.funken.update(dt)
        if self.mode != "play":
            self.freeze -= dt
            if self.freeze <= 0:
                self.after_freeze()
            return
        sp = wave_speed(self.wave)
        # Jeder Teilschritt nur, solange niemand getroffen wurde
        self.move_ship(dt)
        self.move_formation(dt, sp)
        if self.mode == "play" and wave_mode(self.wave) == "sturz":
            self.move_divers(dt, sp)
        if self.mode == "play":
            self.enemy_fire(dt, sp)
        if self.mode == "play":
            self.move_shots(dt)
        if self.mode == "play" and not any(e["alive"] for e in self.swarm):
            self.points += WAVE_BONUS * self.wave
            self.mode, self.freeze = "clear", 1.6
            ton.play("level")

    def after_freeze(self) -> None:
        if self.mode == "ready":
            self.mode = "play"
        elif self.mode == "dead":
            if self.lives:
                self.mode = "play"
            else:
                self._end()
        elif self.mode == "clear":
            self.wave += 1
            self.new_wave()
        elif self.mode == "over":
            self._end()

    def move_ship(self, dt: float) -> None:
        """Tasten/Knöpfe fahren direkt, beim Ziehen fährt das Schiff auf den Finger zu.
        Geschossen wird mit Feuer oder solange der Finger auf dem Spielfeld liegt."""
        v = ("right" in self.held) - ("left" in self.held)
        if self.target_x is not None and not v:
            v = clamp((self.target_x - self.ship_x) / (SHIP_SPEED * dt), -1, 1)
        self.ship_x = clamp(self.ship_x + v * SHIP_SPEED * dt, 16, VW - 16)
        self.cool -= dt
        if (
            ("fire" in self.held or self.target_x is not None)
            and self.cool <= 0
            and len(self.shots) < MAX_SHOTS
        ):
            self.shots.append({"x": self.ship_x, "y": SHIP_Y - 14})
            self.cool = SHOT_COOLDOWN
            ton.play("shoot", 1.4)

    def move_formation(self, dt: float, sp: float) -> None:
        """Marsch: seitlich hin und her, am Rand eine Stufe herab; je weniger Drohnen übrig sind,
        desto schneller (bis 2,5-fach). Sturz: sanftes Pendeln oben."""
        alive = [e for e in self.swarm if e["alive"]]
        if wave_mode(self.wave) == "sturz":
            self.fx = 40 * math.sin(self.t * 0.8)
            return
        if not alive:
            return
        speed = self.cfg["march"] * sp * (1 + 1.5 * (1 - len(alive) / len(self.swarm)))
        self.fx += self.dir * speed * dt
        xs = [slot_of(e, self.fx, self.fy)[0] for e in alive]
        if min(xs) < 18 or max(xs) > VW - 18:
            self.fx -= self.dir * speed * dt
            self.dir = -self.dir
            self.fy += 14
        if max(slot_of(e, self.fx, self.fy)[1] for e in alive) + 12 >= FLOOR:
            self.lives = 0
            self.bursts.append(
                {
                    "x": self.ship_x,
                    "y": SHIP_Y,
                    "t": 0.8,
                    "dur": 0.8,
                    "r": 40,
                    "color": self.cc["bad"],
                }
            )
            self.mode, self.freeze = "over", 1.6
            ton.play("boom")
            self.blitz()

    def move_divers(self, dt: float, sp: float) -> None:
        """Sturzflug: Eine Drohne löst sich, fliegt in Schlangenlinie nach unten auf das Schiff
        zu und schießt einmal. Unten verschwindet sie, kommt oben wieder und kehrt zurück."""
        diving = [e for e in self.swarm if e["alive"] and e["dive"]]
        self.dive_in -= dt
        if self.dive_in <= 0 and len(diving) < self.cfg["dive"]:
            free = [e for e in self.swarm if e["alive"] and not e["dive"]]
            if free:
                e = free[kern.rand_int(self.rnd, len(free))]
                x, y = slot_of(e, self.fx, self.fy)
                e["dive"] = {"x": x, "y": y, "age": 0.0, "back": False, "shot": False}
            self.dive_in = (2.4 - 0.2 * self.strength) / sp
        for e in diving:
            d = e["dive"]
            d["age"] += dt
            if d["back"]:  # Rückflug von oben an den eigenen Platz
                sx, sy = slot_of(e, self.fx, self.fy)
                dx, dy = sx - d["x"], sy - d["y"]
                n = math.hypot(dx, dy)
                if n < 4:
                    e["dive"] = None
                    continue
                d["x"] += dx / n * 160 * dt
                d["y"] += dy / n * 160 * dt
                continue
            d["y"] += (120 + 25 * self.strength) * sp * dt
            d["x"] += (
                clamp(self.ship_x - d["x"], -90 * dt, 90 * dt) + 70 * math.cos(d["age"] * 3) * dt
            )
            if not d["shot"] and d["y"] > 240:
                d["shot"] = True
                self.bullets.append({"x": d["x"], "y": d["y"] + 10})
            if abs(d["x"] - self.ship_x) < 20 and abs(d["y"] - SHIP_Y) < 16:  # rammt das Schiff
                e["alive"] = False
                col = self.farbe_p(KINDS[e["kind"]]["color"])
                self.bursts.append(
                    {"x": d["x"], "y": d["y"], "t": 0.4, "dur": 0.4, "r": 22, "color": col}
                )
                self.hit_ship()
                return
            if d["y"] > VH + 20:
                d["y"], d["back"] = -20, True

    def enemy_fire(self, dt: float, sp: float) -> None:
        """In festen Abständen schießt die unterste Drohne einer zufälligen Spalte."""
        self.fire_in -= dt
        if self.fire_in > 0:
            return
        self.fire_in = max(0.35, self.cfg["fire"] / sp)
        frei = any(e["alive"] and not e["dive"] for e in self.swarm)
        if not frei or len(self.bullets) >= 3 + self.strength:
            return
        low = pick_shooter(self.rnd, self.swarm)
        if low:
            x, y = slot_of(low, self.fx, self.fy)
            self.bullets.append({"x": x, "y": y + 12})

    def move_shots(self, dt: float) -> None:
        """Eigene Schüsse gegen Drohnen (Abstand < 13), gegnerische gegen das Schiff."""
        bleiben = []
        for s in self.shots:
            s["y"] -= SHOT_SPEED * dt
            if s["y"] < -10:
                continue
            for e in self.swarm:
                if not e["alive"]:
                    continue
                x, y = (
                    (e["dive"]["x"], e["dive"]["y"]) if e["dive"] else slot_of(e, self.fx, self.fy)
                )
                if abs(x - s["x"]) < 13 and abs(y - s["y"]) < 13:
                    e["alive"] = False
                    k = KINDS[e["kind"]]
                    col = self.farbe_p(k["color"])
                    self.points += k["points"] * (2 if e["dive"] else 1)
                    self.bursts.append(
                        {"x": x, "y": y, "t": 0.35, "dur": 0.35, "r": 18, "color": col}
                    )
                    self.funken.burst(x, y, col, 14, 130)
                    ton.play("hit", 0.8 + 0.15 * e["kind"])
                    break
            else:
                bleiben.append(s)
        self.shots = bleiben
        tempo = self.cfg["bullet"] * wave_speed(self.wave)
        for b in self.bullets:
            b["y"] += tempo * dt
        self.bullets = [b for b in self.bullets if b["y"] < VH + 10]
        for b in self.bullets:
            if abs(b["x"] - self.ship_x) < 15 and abs(b["y"] - SHIP_Y) < 10:
                self.hit_ship()
                return

    def hit_ship(self) -> None:
        """Ein Leben weniger, Schüsse weg, Sturzflieger zurück an ihre Plätze, kurze Pause."""
        self.lives -= 1
        self.bursts.append(
            {"x": self.ship_x, "y": SHIP_Y, "t": 0.7, "dur": 0.7, "r": 36, "color": self.cc["bad"]}
        )
        self.funken.burst(self.ship_x, SHIP_Y, self.cc["warn"], 30, 170, 1)
        ton.play("boom")
        self.blitz()
        self.bullets, self.shots = [], []
        for e in self.swarm:
            e["dive"] = None
        self.mode, self.freeze = "dead", 1.5

    def _anzeigen(self) -> None:
        self.punkte(self.points)
        self.lives_lbl.setText(str(self.lives))
        self.wave_lbl.setText(str(self.wave))

    # ----- Zeichnen -----
    def malen(self, p: QPainter) -> None:
        c, t = self.cc, self.t
        draw_stars(p, self.stars, c["ink"], t, 4, VH)
        if wave_mode(self.wave) == "marsch":
            pen = QPen(shade(c["bad"], 0, 0.45), 1.5)
            pen.setDashPattern([4, 4])
            p.setPen(pen)
            p.drawLine(QPointF(0, FLOOR), QPointF(VW, FLOOR))
        for e in self.swarm:
            if e["alive"]:
                self._drohne(p, e)
        for s in self.shots:
            halo(p, s["x"], s["y"], 9, c["lamp"], 0.5)
            g = QLinearGradient(0, s["y"] - 9, 0, s["y"] + 7)
            g.setColorAt(0, QColor("#ffffff"))
            g.setColorAt(1, shade(c["lamp"], 0, 0))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QBrush(g))
            p.drawRoundedRect(QRectF(s["x"] - 1.8, s["y"] - 9, 3.6, 16), 2, 2)
        for b in self.bullets:
            halo(p, b["x"], b["y"], 10, c["bad"], 0.6)
            flaeche(p, polygon(b["x"], b["y"], 4.5, 4, t * 6), c["bad"])
            kreis(p, b["x"], b["y"], 1.5, "#fff")
        if self.mode != "dead" or math.floor(t * 8) % 2:
            self._schiff(p)
        draw_bursts(p, self.bursts)
        self.funken.draw(p)
        msg = {
            "ready": f"Welle {self.wave}"
            + (" · Sturzflug" if wave_mode(self.wave) == "sturz" else ""),
            "dead": "Getroffen!" if self.lives else "Spiel vorbei",
            "clear": "Welle geschafft!",
            "over": "Der Schwarm ist gelandet",
        }.get(self.mode)
        if msg:
            banner(p, msg, VW / 2, VH * 0.55, 20, c)

    def _drohne(self, p: QPainter, e: dict) -> None:
        """Leuchtende Form mit glimmendem „Auge“; Dreiecke zeigen mit der Spitze nach unten."""
        t = self.t
        x, y = (e["dive"]["x"], e["dive"]["y"]) if e["dive"] else slot_of(e, self.fx, self.fy)
        k = KINDS[e["kind"]]
        r = 11 * (1 + 0.07 * math.sin(t * 6 + e["col"]))  # leichtes Pulsieren
        rot = math.pi / 2 if k["sides"] == 3 else 0 if k["sides"] == 4 else math.pi / 6
        col = self.farbe_p(k["color"])
        halo(p, x, y, r * 1.9, col, 0.4)
        g = QRadialGradient(QPointF(x, y), r, QPointF(x - 3, y - 4))
        g.setColorAt(0, shade(col, 0.55))
        g.setColorAt(0.6, QColor(col))
        g.setColorAt(1, shade(col, -0.4))
        flaeche(p, polygon(x, y, r, k["sides"], rot), QBrush(g), QPen(shade(col, 0.5, 0.8), 1))
        kreis(p, x, y, 3.6, "#0b0d20")
        glimm = 0.6 + 0.4 * math.sin(t * 5 + e["col"] + e["row"])
        kreis(p, x, y + 0.5, 1.8, shade(self.cc["bad"], 0.2, max(0.0, glimm)))

    def _schiff(self, p: QPainter) -> None:
        """Flacher Rumpf mit Metallverlauf, Kanone in der Mitte, Cockpit und Triebwerken."""
        c, t, x = self.cc, self.t, self.ship_x
        for dx in (-9, 9):
            halo(p, x + dx, SHIP_Y + 12, 7 + 2 * math.sin(t * 30 + dx), c["accent"], 0.9)
        g = QLinearGradient(x - 17, 0, x + 17, 0)
        g.setColorAt(0, shade(c["accent"], -0.3))
        g.setColorAt(0.5, shade(c["accent"], 0.5))
        g.setColorAt(1, shade(c["accent"], -0.3))
        halo(p, x, SHIP_Y + 3, 26, c["accent"], 0.3)
        flaeche(
            p,
            [
                (x - 17, SHIP_Y + 9),
                (x - 11, SHIP_Y - 2),
                (x + 11, SHIP_Y - 2),
                (x + 17, SHIP_Y + 9),
            ],
            QBrush(g),
        )
        grad_rect(p, x - 2.5, SHIP_Y - 13, 5, 12, c["lamp"], 1.5)
        orb(p, x, SHIP_Y + 3, 3.5, c["ok"])  # Cockpit

    # ----- Eingaben -----
    def zeiger_runter(self, x: float, y: float) -> None:
        if self.playing:
            self.target_x = x

    def zeiger_bewegt(self, x: float, y: float, gedrueckt: bool) -> None:
        if self.target_x is not None:
            self.target_x = x

    def zeiger_hoch(self, x: float, y: float) -> None:
        self.target_x = None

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
