"""Lochfahrt – die rollende Kugel an Löchern vorbeilenken
(Python-Fassung von src/games/lochfahrt.html)."""

from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QLinearGradient, QPainter, QPen, QRadialGradient

from spiele import kern
from spiele.leinwand import (
    EchtzeitFeld,
    Funken,
    banner,
    clamp,
    flaeche,
    halo,
    kreis,
    linie,
    orb,
    rechteck,
    score_spec,
    shade,
)
from spiele.rahmen import Spieler
from spiele.ton import ton

# ===== Logik =====
# Die Kugel bleibt auf der Höhe BALL_Y; die Bahn zieht unter ihr nach oben vorbei (Strecke s).
# Löcher und Sterne liegen fest auf der Bahn (Strecke y, Querlage x), aus Codewort und Reihennummer.
VW, VH, BALL_Y, BALL_R, EDGE, UNITS_PER_M = 400, 500, 130, 11, 24, 10
ACCEL, FRICTION, MAX_VX = 1100, 3.2, 280
STAR_POINTS, STAGE_M, STAGE_BONUS, SAFE_TIME = 25, 100, 50, 1.5
# Stärke → Tempo (Einheiten/s), höchstens Löcher je Reihe, Abstand der Reihen
LEVELS = {
    1: {"speed": 120, "holes": 2, "gap": 115},
    2: {"speed": 140, "holes": 2, "gap": 105},
    3: {"speed": 160, "holes": 3, "gap": 95},
    4: {"speed": 180, "holes": 3, "gap": 88},
    5: {"speed": 200, "holes": 4, "gap": 80},
}


def make_row(word: str, level: int, k: int) -> dict:
    """Reihe k: 1 … holes Löcher (Radius 16–30), so dass irgendwo eine Lücke von mindestens
    70 Einheiten bleibt; manchmal ein Stern in der Lücke. Die ersten Reihen bleiben frei."""
    cfg = LEVELS[level]
    rnd = kern.seeded("lochfahrt", word, level, k)
    y = VH + k * cfg["gap"]
    if k < 2:
        return {"y": y, "holes": [], "star": None}
    while True:
        n = 1 + kern.rand_int(rnd, cfg["holes"])
        holes = []
        for _ in range(n):
            x = EDGE + 20 + rnd() * (VW - 2 * EDGE - 40)
            holes.append({"x": x, "r": 16 + rnd() * 14})
        spans = sorted(([h["x"] - h["r"], h["x"] + h["r"]] for h in holes), key=lambda s: s[0])
        x, gap = EDGE, None
        for a, b in spans:
            if a - x >= 70 and not gap:
                gap = (x, a)
            x = max(x, b)
        if not gap and VW - EDGE - x >= 70:
            gap = (x, VW - EDGE)
        if not gap:
            continue
        star = {"x": (gap[0] + gap[1]) / 2, "got": False} if rnd() < 0.35 else None
        return {"y": y, "holes": holes, "star": star}


SPEC = score_spec("lochfahrt", "Abschnitt")


# ===== Oberfläche =====
class Feld(EchtzeitFeld):
    VW, VH = VW, VH
    TASTEN = {
        Qt.Key.Key_Left: "left",
        Qt.Key.Key_Right: "right",
        Qt.Key.Key_A: "left",
        Qt.Key.Key_D: "right",
    }

    def __init__(self, rahmen) -> None:
        super().__init__(rahmen)
        self.lives_lbl = self.wert("Kugeln")
        self.dist_lbl = self.wert("Meter")
        self.halteknopf("← links", "left", 0)
        self.halteknopf("rechts →", "right", 1)
        self.funken = Funken()

    def beginne(self, spieler: Spieler) -> str | None:
        self.word, self.level = spieler.word, spieler.level
        self.cfg = LEVELS[spieler.level]
        self.ball = {"x": VW / 2, "vx": 0.0}
        self.s = self.safe = 0.0
        self.rows: dict[int, dict] = {}
        self.stage, self.lives, self.points, self.star_pts = 0, 3, 0, 0
        self.sink = -1.0
        self.target_x: float | None = None
        self.mode, self.freeze = "ready", 1.2
        self.funken.clear()
        self._anzeigen()
        return None

    def visible_rows(self) -> list[dict]:
        """Reihen, die gerade sichtbar sind (bei Bedarf erzeugen, alte vergessen)."""
        gap = self.cfg["gap"]
        k0 = max(0, math.floor((self.s - VH) / gap) - 1)
        k1 = math.ceil(self.s / gap) + 1
        out = []
        for k in range(k0, k1 + 1):
            if k not in self.rows:
                self.rows[k] = make_row(self.word, self.level, k)
            out.append(self.rows[k])
        for k in [k for k in self.rows if k < k0]:
            del self.rows[k]
        return out

    def schritt(self, dt: float) -> None:
        if self.zeit_abgelaufen():
            self.time_up = True
            self._end()
            return
        self.funken.update(dt)
        if self.mode == "ready":
            self.freeze -= dt
            if self.freeze <= 0:
                self.mode = "play"
            return
        ball = self.ball
        if self.sink >= 0:
            self.sink += dt / 0.8
            if self.sink >= 1:
                self.sink = -1
                if not self.lives:
                    self._end()
                    return
                self.safe = SAFE_TIME
                ball["vx"] = 0.0
            return
        # Lenken mit Schwung; beim Ziehen zum Finger hin
        u: float = ("right" in self.held) - ("left" in self.held)
        if not u and self.target_x is not None:
            u = clamp((self.target_x - ball["x"]) / 40, -1, 1)
        ball["vx"] = clamp(
            (ball["vx"] + u * ACCEL * dt) * math.exp(-FRICTION * dt), -MAX_VX, MAX_VX
        )
        ball["x"] += ball["vx"] * dt
        if ball["x"] < EDGE + BALL_R:
            if ball["vx"] < -60:
                ton.play("bounce", 0.7)
            ball["x"], ball["vx"] = EDGE + BALL_R, abs(ball["vx"]) * 0.4
        if ball["x"] > VW - EDGE - BALL_R:
            if ball["vx"] > 60:
                ton.play("bounce", 0.7)
            ball["x"], ball["vx"] = VW - EDGE - BALL_R, -abs(ball["vx"]) * 0.4
        before = math.floor(self.s / UNITS_PER_M)
        self.s += self.cfg["speed"] * (1 + 0.05 * self.stage) * dt
        m = math.floor(self.s / UNITS_PER_M)
        self.points += m - before
        if math.floor(m / STAGE_M) > self.stage:
            self.stage += 1
            self.points += STAGE_BONUS
            ton.play("level")
        self.safe = max(0.0, self.safe - dt)
        # Sterne und Löcher an der Kugel prüfen (fällt, wenn ihr Mittelpunkt im Loch liegt)
        for row in self.visible_rows():
            dy = row["y"] - self.s - BALL_Y
            star = row["star"]
            if star and not star["got"] and math.hypot(star["x"] - ball["x"], dy) < BALL_R + 12:
                star["got"] = True
                self.points += STAR_POINTS
                self.star_pts += STAR_POINTS
                self.funken.burst(star["x"], BALL_Y + dy, self.cc["lamp"], 16, 110)
                ton.play("coin")
            if self.safe > 0:
                continue
            for h in row["holes"]:
                if math.hypot(h["x"] - ball["x"], dy) < h["r"] - 3:
                    self.lives -= 1
                    self.sink = 0.0
                    ton.play("drop", 0.6)
                    ton.play("bad")
                    self._anzeigen()
                    return
        self._anzeigen()

    def _anzeigen(self) -> None:
        self.punkte(self.points)
        self.lives_lbl.setText(str(self.lives))
        self.dist_lbl.setText(str(math.floor(self.s / UNITS_PER_M)))

    def malen(self, p: QPainter) -> None:
        c, s = self.cc, self.s
        # Holzbahn mit Maserung und erhöhten Rändern
        lane = QLinearGradient(EDGE, 0, VW - EDGE, 0)
        lane.setColorAt(0, QColor("#c89a64"))
        lane.setColorAt(0.5, QColor("#e2bb86"))
        lane.setColorAt(1, QColor("#c89a64"))
        rechteck(p, EDGE, 0, VW - 2 * EDGE, VH, QBrush(lane))
        for x0, w in ((0, EDGE), (VW - EDGE, EDGE)):
            g = QLinearGradient(x0, 0, x0 + w, 0)
            g.setColorAt(0, QColor("#6a4424" if x0 else "#8a5a32"))
            g.setColorAt(1, QColor("#8a5a32" if x0 else "#6a4424"))
            rechteck(p, x0, 0, w, VH, QBrush(g))
        rille = QColor(110, 70, 30, 56)
        y = -math.fmod(s, 40)
        while y < VH:
            linie(p, [(EDGE, y), (VW - EDGE, y)], rille)
            y += 40
        x = EDGE + 14
        while x < VW - EDGE:  # Maserung
            pts = [(x, 0.0)] + [
                (x + 3 * math.sin((yy + s) / 37 + x), yy) for yy in range(0, VH + 1, 20)
            ]
            linie(p, pts, rille)
            x += 26
        for row in self.visible_rows():
            y = row["y"] - s
            for h in row["holes"]:  # Loch: dunkler Trichter mit hellem Rand
                g = QRadialGradient(QPointF(h["x"], y), h["r"], QPointF(h["x"], y + h["r"] * 0.25))
                g.setColorAt(0, QColor("#000"))
                g.setColorAt(0.75, QColor("#2a1a10"))
                g.setColorAt(1, QColor("#6a4424"))
                kreis(p, h["x"], y, h["r"], QBrush(g))
                p.setPen(QPen(QColor(255, 230, 190, 153), 1.5))
                p.setBrush(Qt.BrushStyle.NoBrush)
                r = h["r"]
                p.drawArc(QRectF(h["x"] - r, y - r, 2 * r, 2 * r), -18 * 16, -144 * 16)
            star = row["star"]
            if star and not star["got"]:
                halo(p, star["x"], y, 20, c["lamp"], 0.55)
                p.save()
                p.translate(star["x"], y)
                p.rotate(math.degrees(math.sin(self.t * 3 + row["y"]) * 0.3))
                g = QRadialGradient(QPointF(0, 0), 11, QPointF(-2, -3))
                g.setColorAt(0, QColor("#fff8c8"))
                g.setColorAt(1, QColor(c["lamp"]))
                pts = []
                for i in range(10):
                    a = -math.pi / 2 + i * math.pi / 5
                    r = 5 if i % 2 else 11
                    pts.append((math.cos(a) * r, math.sin(a) * r))
                flaeche(p, pts, QBrush(g), QPen(shade(c["lamp"], -0.35), 1))
                p.restore()
        self.funken.draw(p)
        ball = self.ball
        if not (self.safe > 0 and math.floor(self.t * 10) % 2):
            r = max(0.1, BALL_R * (1 - self.sink if self.sink >= 0 else 1))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(60, 30, 10, 77))  # Schatten
            p.drawEllipse(QPointF(ball["x"] + r * 0.25, BALL_Y + r * 0.8), r * 0.9, r * 0.35)
            orb(p, ball["x"], BALL_Y, r, c["accent"])
            a = s / BALL_R  # rollende Linie
            p.setPen(QPen(QColor(255, 255, 255, 89), 1.2))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(QPointF(ball["x"], BALL_Y), r * 0.85, abs(math.cos(a)) * r * 0.85)
        if self.mode == "ready":
            banner(p, "Los geht's", VW / 2, VH * 0.5, 20, c)
        if self.sink >= 0:
            banner(
                p, "Ins Loch gefallen!" if self.lives else "Spiel vorbei", VW / 2, VH * 0.5, 20, c
            )

    def zeiger_runter(self, x: float, y: float) -> None:
        if self.playing:
            self.target_x = x

    def zeiger_bewegt(self, x: float, y: float, gedrueckt: bool) -> None:
        if self.target_x is not None and gedrueckt:
            self.target_x = x

    def zeiger_hoch(self, x: float, y: float) -> None:
        self.target_x = None

    def _end(self) -> None:
        if not self.playing:
            return
        self.ende(
            ("Zeit abgelaufen – " if self.time_up else "Spiel vorbei – ") + f"{self.points} Punkte",
            f"{math.floor(self.s / UNITS_PER_M)} Meter gerollt, "
            f"{self.star_pts // STAR_POINTS} Sterne gesammelt. Deine Ergebniszeile:",
            self.points,
            "Abschnitt",
            self.stage + 1,
            delay=800,
        )
