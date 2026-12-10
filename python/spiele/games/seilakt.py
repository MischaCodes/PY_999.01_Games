"""Seilakt – auf dem Hochseil gegen den Wind balancieren
(Python-Fassung von src/games/seilakt.html)."""

from __future__ import annotations

import math
from collections.abc import Callable

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QLinearGradient, QPainter, QPainterPath, QPen

from spiele import kern
from spiele.leinwand import (
    EchtzeitFeld,
    banner,
    clamp,
    flaeche,
    halo,
    linie,
    orb,
    rechteck,
    score_spec,
    shade,
    text_mitte,
)
from spiele.rahmen import Spieler
from spiele.ton import ton

# ===== Logik =====
# Die Figur ist ein umgekehrtes Pendel: Neigung th (0 = aufrecht, positiv = nach rechts) und
# Drehgeschwindigkeit om. Die Schwerkraft verstärkt jede Neigung (G · sin th), der Wind drückt
# zur Seite, Lehnen wirkt dagegen (± LEAN), Dämpfung beruhigt. Ab |th| > FALL fällt sie.
VW, VH, ROPE_Y, PX_PER_M = 400, 500, 330, 40
LEAN, DAMP, FALL, WALK = 4.2, 1.3, 1.0, 1.25
METER_POINTS, STAGE_M, STAGE_BONUS = 10, 50, 100
LEVELS = {
    1: {"wind": 0.6, "G": 1.6},
    2: {"wind": 0.85, "G": 1.8},
    3: {"wind": 1.1, "G": 2.0},
    4: {"wind": 1.35, "G": 2.2},
    5: {"wind": 1.6, "G": 2.4},
}


def make_wind(word: str, level: int) -> Callable[[float], float]:
    """Wind entlang der Strecke (nach Metern): zwei langsame Wellen plus Böen alle 3–7 m."""
    rnd = kern.seeded("seilakt", word, level)
    p1 = rnd() * 6
    p2 = rnd() * 6
    gusts = []
    m = 6.0
    while m < 3000:
        a = (-1 if rnd() < 0.5 else 1) * (0.8 + rnd() * 0.8)
        gusts.append((m, a, 1.2 + rnd() * 1.6))
        m += 3 + rnd() * 4
    amp = LEVELS[level]["wind"]

    def wind(m: float) -> float:
        w = 0.6 * math.sin(m * 0.35 + p1) + 0.4 * math.sin(m * 0.9 + p2)
        for gm, ga, glen in gusts:
            if gm > m:
                break
            k = (m - gm) / glen
            if k < 1:
                w += ga * math.sin(math.pi * k)
        return amp * w * (1 + m / 600)

    return wind


SPEC = score_spec("seilakt", "Etappe")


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
        self.lives_lbl = self.wert("Versuche")
        self.dist_lbl = self.wert("Meter")
        self.halteknopf("← links", "left", 0)
        self.halteknopf("rechts →", "right", 1)

    def beginne(self, spieler: Spieler) -> str | None:
        self.cfg = LEVELS[spieler.level]
        self.wind = make_wind(spieler.word, spieler.level)
        self.th = self.om = self.dist = self.fall_y = 0.0
        self.stage, self.lives, self.points = 0, 3, 0
        self.mode, self.freeze = "ready", 1.2
        self._anzeigen()
        return None

    def schritt(self, dt: float) -> None:
        if self.zeit_abgelaufen():
            self.time_up = True
            self._end()
            return
        if self.mode == "fall":
            self.fall_y += 300 * dt
            self.freeze -= dt
            if self.freeze <= 0:
                if not self.lives:
                    self._end()
                    return
                self.th = self.om = self.fall_y = 0.0
                self.mode, self.freeze = "ready", 1.0
            return
        if self.mode == "ready":
            self.freeze -= dt
            if self.freeze <= 0:
                self.mode = "play"
            return
        # Pendel in kleinen Schritten weiterrechnen, damit es stabil bleibt
        u = ("right" in self.held) - ("left" in self.held)
        for _ in range(4):
            h = dt / 4
            acc = (
                self.cfg["G"] * math.sin(self.th) + self.wind(self.dist) + u * LEAN - DAMP * self.om
            )
            self.om += acc * h
            self.th += self.om * h
        if abs(self.th) > FALL:
            self.lives -= 1
            self.mode, self.freeze, self.fall_y = "fall", 1.4, 0.0
            ton.play("whoosh", 0.5)
            ton.play("bad")
            self._anzeigen()
            return
        # Vorwärts: je aufrechter, desto zügiger
        before = self.dist
        self.dist += WALK * (1 - 0.5 * abs(self.th) / FALL) * dt
        self.points += METER_POINTS * (math.floor(self.dist) - math.floor(before))
        if math.floor(self.dist / STAGE_M) > self.stage:
            self.stage += 1
            self.points += STAGE_BONUS
            ton.play("level")
        self._anzeigen()

    def _anzeigen(self) -> None:
        self.punkte(self.points)
        self.lives_lbl.setText(str(self.lives))
        self.dist_lbl.setText(str(math.floor(self.dist)))

    def malen(self, p: QPainter) -> None:
        c = self.cc
        off = math.fmod(self.dist * PX_PER_M, 300)
        fx = VW / 2
        # Zirkuszelt: Bahnen im Hintergrund, zwei Scheinwerferkegel auf die Figur
        x = math.fmod(-(off * 0.3), 60) - 60
        while x < VW + 60:
            rechteck(p, x, 0, 30, VH, QColor(200, 50, 60, 18))
            x += 60
        for sx in (fx - 160, fx + 160):
            g = QLinearGradient(sx, 0, fx, ROPE_Y)
            g.setColorAt(0, shade(c["lamp"], 0.4, 0.35))
            g.setColorAt(1, shade(c["lamp"], 0.4, 0.05))
            flaeche(
                p,
                [(sx - 6, 0), (sx + 6, 0), (fx + 60, ROPE_Y + 20), (fx - 60, ROPE_Y + 20)],
                QBrush(g),
            )
        halo(p, fx, ROPE_Y + 10, 90, c["lamp"], 0.25)
        # Netz weit unten und Masten alle 300 Einheiten
        p.setOpacity(0.55)
        x = math.fmod(-off, 20)
        while x < VW:
            linie(p, [(x, 460), (x + 10, 475), (x + 20, 460)], c["muted"])
            x += 20
        linie(p, [(0, 460), (VW, 460)], c["muted"])
        p.setOpacity(1)
        x = -off
        while x < VW + 300:
            g = QLinearGradient(x - 5, 0, x + 5, 0)
            g.setColorAt(0, QColor("#7a5030"))
            g.setColorAt(0.5, QColor("#d8a070"))
            g.setColorAt(1, QColor("#6a4020"))
            rechteck(p, x - 5, ROPE_Y - 6, 10, VH - ROPE_Y + 6, QBrush(g))
            orb(p, x, ROPE_Y - 8, 6, c["lamp"])
            x += 300
        seil = QPainterPath(QPointF(0, ROPE_Y))
        seil.quadTo(QPointF(fx, ROPE_Y + 10), QPointF(VW, ROPE_Y))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(shade(c["ink"], 0.15), 2.5))
        p.drawPath(seil)
        p.setPen(QPen(QColor(255, 255, 255, 77), 1))
        p.drawPath(seil)
        self._figur(p, c, fx)
        # Neigungsanzeige: Bogen mit Zeiger, rot nahe dem Sturzwinkel
        for a0, a1, col in (
            (-FALL, -0.7 * FALL, c["bad"]),
            (-0.7 * FALL, 0.7 * FALL, c["ok"]),
            (0.7 * FALL, FALL, c["bad"]),
        ):
            pen = QPen(shade(col, 0.2, 0.5), 7)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            p.setPen(pen)
            # Qt: Winkel in 1/16 Grad, gegen den Uhrzeigersinn ab 3 Uhr
            start = 90 - math.degrees(a0)
            p.drawArc(
                QRectF(fx - 50, 70, 100, 100), round(start * 16), round(-math.degrees(a1 - a0) * 16)
            )
        danger = c["bad"] if abs(self.th) > FALL * 0.7 else c["ok"]
        halo(p, fx + math.sin(self.th) * 40, 120 - math.cos(self.th) * 40, 16, danger, 0.4)
        linie(
            p, [(fx, 120), (fx + math.sin(self.th) * 52, 120 - math.cos(self.th) * 52)], danger, 3
        )
        orb(p, fx, 120, 5, danger)
        # Wind: Pfeil, Länge nach Stärke
        length = clamp(self.wind(self.dist) * 22, -80, 80)
        sg = (length > 0) - (length < 0)
        linie(p, [(fx - length, 40), (fx + length, 40)], c["warn"], 3)
        linie(
            p,
            [(fx + length - sg * 8, 34), (fx + length, 40), (fx + length - sg * 8, 46)],
            c["warn"],
            3,
        )
        text_mitte(p, "Wind", fx, 18, 12, c["muted"], 600)
        msg = ""
        if self.mode == "ready":
            msg = "Weiter geht's" if self.dist else "Los geht's"
        elif self.mode == "fall":
            msg = "Ins Netz gefallen!" if self.lives else "Spiel vorbei"
        if msg:
            banner(p, msg, fx, 220, 20, c)

    def _figur(self, p: QPainter, c: dict[str, str], fx: float) -> None:
        """Figur um den Fußpunkt auf dem Seil gedreht, im Glitzeranzug."""
        p.save()
        p.translate(fx, ROPE_Y + 5 + self.fall_y)
        p.rotate(math.degrees(self.th * 1.6 if self.mode == "fall" else self.th))
        step_k = math.sin(self.dist * 9) * 6 if self.mode == "play" else 0
        linie(p, [(-5 + step_k, 0), (0, -38), (5 - step_k, 0)], shade(c["p5"], -0.2), 5)  # Beine
        body = QLinearGradient(-8, 0, 8, 0)
        body.setColorAt(0, shade(c["bad"], -0.2))
        body.setColorAt(0.5, shade(c["bad"], 0.3))
        body.setColorAt(1, shade(c["bad"], -0.3))
        rechteck(p, -7, -80, 14, 44, QBrush(body), 6)  # Körper
        for y in (-72, -62, -52, -44):  # Knöpfe
            p.setBrush(QColor(c["lamp"]))
            p.drawEllipse(QPointF(0, y), 1.5, 1.5)
        pole = QLinearGradient(0, -66, 0, -56)
        pole.setColorAt(0, shade(c["accent"], 0.4))
        pole.setColorAt(1, shade(c["accent"], -0.3))
        stange = QPainterPath(QPointF(-70, -62))
        stange.quadTo(QPointF(0, -54), QPointF(70, -62))
        pen = QPen(QBrush(pole), 3.5)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(stange)  # Balancierstange
        orb(p, -70, -62, 5, c["accent"])
        orb(p, 70, -62, 5, c["accent"])
        orb(p, 0, -90, 11, "#f2c8a0")  # Kopf
        flaeche(p, [(-8, -97), (0, -114), (8, -97)], c["bad"])  # Spitzhut
        orb(p, 0, -115, 3, c["lamp"])
        p.setBrush(QColor("#2a2030"))
        p.drawEllipse(QPointF(-4, -91), 1.4, 1.4)
        p.drawEllipse(QPointF(4, -91), 1.4, 1.4)
        p.restore()

    def _end(self) -> None:
        if not self.playing:
            return
        self.ende(
            ("Zeit abgelaufen – " if self.time_up else "Spiel vorbei – ") + f"{self.points} Punkte",
            f"{math.floor(self.dist)} Meter geschafft. Deine Ergebniszeile:",
            self.points,
            "Etappe",
            self.stage + 1,
            delay=800,
        )
