"""Schwerkraftlandung – die Fähre sanft auf einer Landefläche aufsetzen
(Python-Fassung von src/games/landung.html)."""

from __future__ import annotations

import math
import random

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QBrush, QColor, QLinearGradient, QPainter, QPainterPath, QPen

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
    schrift,
    score_spec,
    shade,
    text_mitte,
)
from spiele.rahmen import Spieler
from spiele.ton import ton

# ===== Logik =====
# y nach unten. Die Fähre hat Position, Geschwindigkeit und Winkel a (0 = aufrecht). Schub
# beschleunigt in Richtung ihrer Oberseite und kostet Treibstoff; die Schwerkraft zieht nach unten.
VW, VH, THRUST, TURN, BURN, FOOT, BODY = 400, 500, 62, 2.6, 9, 10, 12
SAFE_VY, SAFE_VX, SAFE_A, LAND_POINTS, REFUEL = 28, 18, 0.25, 100, 18
# Stärke → Schwerkraft (Einheiten/s²) und Treibstoff zu Beginn
LEVELS = {
    1: {"g": 18, "fuel": 120},
    2: {"g": 22, "fuel": 110},
    3: {"g": 26, "fuel": 100},
    4: {"g": 30, "fuel": 90},
    5: {"g": 34, "fuel": 80},
}


def make_terrain(word: str, level: int, runde: int) -> dict:
    """Hügel aus Zufallspunkten alle 20 Einheiten, dazu 2–3 Landeflächen (Breite 70, 45 oder
    30 → Faktor ×1, ×2, ×3), die sich nicht überlappen."""
    rnd = kern.seeded("landung", word, level, runde)
    pads: list[dict] = []
    sizes = kern.shuffle([[70, 1], [45, 2], [30, 3]], rnd)
    sizes = sizes[: 2 + kern.rand_int(rnd, 2)]
    for w, mult in sizes:
        for _ in range(50):
            x = 15 + rnd() * (VW - 30 - w)
            if all(x + w + 25 < p["x"] or x > p["x"] + p["w"] + 25 for p in pads):
                pads.append({"x": x, "w": w, "mult": mult, "y": 330 + rnd() * 120})
                break
    pts = [[x, 300 + rnd() * 170] for x in range(0, VW + 1, 20)]
    for p in pads:  # Gelände auf der Landefläche flach machen
        for q in pts:
            if p["x"] - 5 <= q[0] <= p["x"] + p["w"] + 5:
                q[1] = p["y"]
        pts += [[p["x"], p["y"]], [p["x"] + p["w"], p["y"]]]
    pts.sort(key=lambda q: q[0])
    return {"pts": pts, "pads": pads}


def ground_at(terrain: dict, x: float) -> float:
    """Geländehöhe an der Stelle x (lineare Verbindung der Punkte)."""
    p = terrain["pts"]
    for i in range(1, len(p)):
        if x <= p[i][0]:
            k = (x - p[i - 1][0]) / (p[i][0] - p[i - 1][0] or 1)
            return p[i - 1][1] + k * (p[i][1] - p[i - 1][1])
    return p[-1][1]


SPEC = score_spec("landung", "Runde")


# ===== Oberfläche =====
class Feld(EchtzeitFeld):
    VW, VH = VW, VH
    TASTEN = {
        Qt.Key.Key_Left: "left",
        Qt.Key.Key_Right: "right",
        Qt.Key.Key_Up: "thrust",
        Qt.Key.Key_Space: "thrust",
        Qt.Key.Key_A: "left",
        Qt.Key.Key_D: "right",
        Qt.Key.Key_W: "thrust",
    }

    def __init__(self, rahmen) -> None:
        super().__init__(rahmen)
        self.lives_lbl = self.wert("Fähren")
        self.fuel_lbl = self.wert("Treibstoff")
        self.round_lbl = self.wert("Runde")
        self.halteknopf("⟲", "left", 0)
        self.halteknopf("Schub", "thrust", 1)
        self.halteknopf("⟳", "right", 2)
        self.funken = Funken()

    def beginne(self, spieler: Spieler) -> str | None:
        self.word, self.level = spieler.word, spieler.level
        self.cfg = LEVELS[spieler.level]
        self.round, self.points, self.lives = 1, 0, 3
        self.fuel = float(self.cfg["fuel"])
        self.stars = make_stars(kern.seeded("landung", spieler.word, "sterne"), 60, VW, 300)
        self.landed_on: dict | None = None
        self.flame = False
        self.funken.clear()
        self.new_round()
        self._anzeigen()
        return None

    def new_round(self) -> None:
        """Neues Gelände, Fähre oben mit leichter Seitwärtsbewegung (Richtung aus dem Codewort)."""
        self.terrain = make_terrain(self.word, self.level, self.round)
        r = kern.seeded("landung", self.word, self.level, self.round, "start")
        left = r() < 0.5
        vx = (1 if left else -1) * (15 + r() * 20)
        self.ship = {"x": 60 if left else VW - 60, "y": 50.0, "vx": vx, "vy": 0.0, "a": 0.0}
        self.bursts: list[dict] = []
        self.mode, self.freeze = "ready", 1.2

    def schritt(self, dt: float) -> None:
        if self.zeit_abgelaufen():
            self.time_up = True
            self._end()
            return
        for b in self.bursts:
            b["t"] -= dt
        self.bursts = [b for b in self.bursts if b["t"] > 0]
        self.funken.update(dt)
        if self.mode != "fly":
            self.freeze -= dt
            if self.freeze > 0:
                return
            if self.mode == "ready":
                self.mode = "fly"
                return
            if not self.lives or self.fuel <= 0:
                self._end()
                return
            if self.mode == "landed":
                self.round += 1
            self.new_round()
            self._anzeigen()
            return
        ship = self.ship
        if "left" in self.held:
            ship["a"] -= TURN * dt
        if "right" in self.held:
            ship["a"] += TURN * dt
        ship["a"] = clamp(ship["a"], -1.4, 1.4)
        self.flame = "thrust" in self.held and self.fuel > 0
        if self.flame:
            ship["vx"] += math.sin(ship["a"]) * THRUST * dt
            ship["vy"] -= math.cos(ship["a"]) * THRUST * dt
            self.fuel = max(0.0, self.fuel - BURN * dt)
            sx, cy = math.sin(ship["a"]), math.cos(ship["a"])
            j = (random.random() - 0.5) * 50  # Abgas nach unten (nur Bild)
            self.funken.emit(
                ship["x"] - sx * 6,
                ship["y"] + cy * 6,
                -sx * 110 + cy * j + ship["vx"],
                cy * 110 + sx * j + ship["vy"],
                self.cc["warn"],
                0.4,
                1.8,
            )
        ship["vy"] += self.cfg["g"] * dt
        ship["x"] += ship["vx"] * dt
        ship["y"] += ship["vy"] * dt
        if ship["x"] < 0:  # seitlich umlaufen
            ship["x"] += VW
        if ship["x"] > VW:
            ship["x"] -= VW
        if ship["y"] < 15:  # Decke: nicht aus dem Bild steigen
            ship["y"] = 15
            ship["vy"] = max(ship["vy"], 0)
        self.touchdown()
        self._anzeigen()

    def touchdown(self) -> None:
        """Füße unter der Geländehöhe → Landung prüfen (auf einer Fläche, gerade, langsam)."""
        ship, terrain = self.ship, self.terrain
        feet_y = ship["y"] + FOOT
        gl, gr = ground_at(terrain, ship["x"] - 8), ground_at(terrain, ship["x"] + 8)
        if feet_y < min(gl, gr):
            return
        pad = next(
            (
                p
                for p in terrain["pads"]
                if ship["x"] - 8 >= p["x"] and ship["x"] + 8 <= p["x"] + p["w"]
            ),
            None,
        )
        soft = abs(ship["vy"]) < SAFE_VY and abs(ship["vx"]) < SAFE_VX and abs(ship["a"]) < SAFE_A
        if pad and soft:
            gain = LAND_POINTS * pad["mult"]
            self.points += gain
            self.fuel += REFUEL
            self.landed_on = {"gain": gain, "mult": pad["mult"]}
            ship["y"] = pad["y"] - FOOT
            ship["vx"] = ship["vy"] = ship["a"] = 0.0
            self.mode, self.freeze = "landed", 1.6
            self.funken.burst(ship["x"], pad["y"], "#d8d0ff", 16, 70, 0.8, 60)  # Staubwolke
            ton.play("level")
        else:
            self.lives -= 1
            c = self.cc
            self.bursts.append(
                {"x": ship["x"], "y": ship["y"], "t": 0.9, "dur": 0.9, "r": 40, "color": c["bad"]}
            )
            self.funken.burst(ship["x"], ship["y"], c["warn"], 30, 160, 1, 150)
            ton.play("boom")
            self.blitz()
            self.mode, self.freeze = "crashed", 1.6
        self.flame = False

    def _anzeigen(self) -> None:
        self.punkte(self.points)
        self.lives_lbl.setText(str(self.lives))
        self.fuel_lbl.setText(str(kern.js_round(self.fuel)))
        stil = "font-size: 20px; font-weight: 700;"
        self.fuel_lbl.setStyleSheet(stil + (f"color: {self.c['warn']};" if self.fuel < 20 else ""))
        self.round_lbl.setText(str(self.round))

    def malen(self, p: QPainter) -> None:
        c, t, ship = self.cc, self.t, self.ship
        draw_stars(p, self.stars, c["ink"], t, 0, 0)
        halo(p, VW * 0.82, 70, 46, "#7aa8ff", 0.35)  # ferner Planet am Himmel
        orb(p, VW * 0.82, 70, 18, "#5a7fd8")
        ground = QLinearGradient(0, 250, 0, VH)  # Mondgelände mit Verlauf und hellem Rand
        ground.setColorAt(0, QColor("#5a5f8f"))
        ground.setColorAt(1, QColor("#1a1d38"))
        pts = [(0.0, float(VH))] + [(x, y) for x, y in self.terrain["pts"]] + [(VW, VH)]
        flaeche(p, pts, QBrush(ground))
        rand = [(x, y) for x, y in self.terrain["pts"]]
        linie(p, rand, shade(c["accent"], 0, 0.35), 5)
        linie(p, rand, "#b8bdf0", 1.5)
        for pad in self.terrain["pads"]:
            blink = 0.5 + 0.5 * math.sin(t * 5 + pad["x"])
            x0, x1, y = pad["x"], pad["x"] + pad["w"], pad["y"]
            linie(p, [(x0, y), (x1, y)], shade(c["ok"], 0, 0.35), 10)
            linie(p, [(x0, y), (x1, y)], c["ok"], 4)
            for lx in (x0, x1):
                kreis(p, lx, y - 2, 2, shade(c["lamp"], 0.2, blink))
            text_mitte(p, f"×{pad['mult']}", (x0 + x1) / 2, y + 12, 12, c["ok"], 800)
        self.funken.draw(p)
        if self.mode != "crashed":
            self._faehre(p)
        draw_bursts(p, self.bursts)
        # Anzeigen: grün = passt für eine Landung, rot = zu schnell/zu schief
        ind = [
            ("↓", abs(ship["vy"]), SAFE_VY),
            ("↔", abs(ship["vx"]), SAFE_VX),
            ("∠", abs(ship["a"]) * 57.3, SAFE_A * 57.3),
        ]
        schrift(p, 13, 700)
        f = p.font()
        f.setFamily("monospace")
        p.setFont(f)
        for i, (sym, v, lim) in enumerate(ind):
            p.setPen(QColor(c["ok"] if v < lim else c["bad"]))
            p.drawText(QPointF(10 + i * 70, 20), f"{sym} {kern.js_round(v)}")
        msg = {
            "ready": f"Runde {self.round}",
            "landed": f"Gelandet! +{self.landed_on['gain']}" if self.landed_on else "",
            "crashed": "Bruchlandung!" if self.lives else "Spiel vorbei",
        }.get(self.mode)
        if msg:
            banner(p, msg, VW / 2, 150, 20, c)

    def _faehre(self, p: QPainter) -> None:
        """Kapsel mit zwei Beinen; beim Schub eine Flamme unter dem Triebwerk."""
        c, ship = self.cc, self.ship
        p.save()
        p.translate(ship["x"], ship["y"])
        p.rotate(math.degrees(ship["a"]))
        if self.flame:
            halo(p, 0, 12, 14, c["warn"], 0.9)
            flaeche(p, [(-5, 4), (0, 16 + 6 * math.sin(self.t * 45)), (5, 4)], c["lamp"])
        bein = QPen(QColor("#c8ccff"), 2)
        for a, b in (
            ((-7, 2), (-11, FOOT)),
            ((7, 2), (11, FOOT)),
            ((-14, FOOT), (-8, FOOT)),
            ((8, FOOT), (14, FOOT)),
        ):
            p.setPen(bein)
            p.drawLine(QPointF(*a), QPointF(*b))
        g = QLinearGradient(-9, 0, 9, 0)
        g.setColorAt(0, shade(c["accent"], -0.3))
        g.setColorAt(0.45, shade(c["accent"], 0.6))
        g.setColorAt(1, shade(c["accent"], -0.35))
        halo(p, 0, -2, 18, c["accent"], 0.35)
        r = BODY * 0.7
        weg = QPainterPath(QPointF(-r, -4))
        weg.arcTo(-r, -4 - r, 2 * r, 2 * r, 180, -180)
        weg.lineTo(9, 3)
        weg.lineTo(-9, 3)
        weg.closeSubpath()
        p.fillPath(weg, QBrush(g))
        orb(p, 0, -5, 2.8, "#9fe8ff")  # Fenster
        p.restore()

    def _end(self) -> None:
        if not self.playing:
            return
        grund = (
            "Zeit abgelaufen – "
            if self.time_up
            else "Treibstoff leer – "
            if self.fuel <= 0
            else "Spiel vorbei – "
        )
        self.ende(
            f"{grund}{self.points} Punkte",
            f"Bis Runde {self.round} gekommen. Deine Ergebniszeile:",
            self.points,
            "Runde",
            self.round,
            delay=1000,
        )
