"""Pendelgreifer – Kisten vom schwingenden Greifer in die Körbe auf dem Band werfen
(Python-Fassung von src/games/greifer.html)."""

from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QKeyEvent, QLinearGradient, QPainter, QPen

from spiele import kern
from spiele.leinwand import (
    EchtzeitFeld,
    Funken,
    banner,
    clamp,
    flaeche,
    grad_rect,
    halo,
    ist_tipptaste,
    kreis,
    linie,
    orb,
    score_spec,
    shade,
    text_rand,
)
from spiele.rahmen import Spieler
from spiele.ton import ton

# ===== Logik =====
# Das Pendel hängt am Punkt PIVOT und schwingt mit dem Ausschlag SWING (Bogenmaß). Eine
# losgelassene Kiste fliegt mit der Geschwindigkeit des Pendelendes weiter und fällt mit G.
# Das Band läuft auf der Höhe BELT_Y von rechts nach links; die Körbe sind RIM hoch.
VW, VH, PIVOT, ROPE, SWING, G, BOX, BELT_Y, RIM = 400, 500, (200, 30), 120, 0.95, 800, 24, 450, 34
LIVES, PER_ROUND, HIT_POINTS, AIM_POINTS, GOLD_SHARE = 5, 5, 50, 50, 0.2
# Stärke → Schwingdauer (s), Bandtempo (Einheiten/s) und Korbbreite am Anfang
LEVELS = {
    1: {"period": 2.6, "belt": 45, "basket": 84},
    2: {"period": 2.3, "belt": 55, "basket": 78},
    3: {"period": 2.0, "belt": 65, "basket": 72},
    4: {"period": 1.8, "belt": 75, "basket": 64},
    5: {"period": 1.6, "belt": 85, "basket": 58},
}


def make_basket(word: str, level: int, k: int) -> dict:
    """Korb k aus dem Codewort: Abstand zum vorigen (90–220), Breite und ob golden."""
    rnd = kern.seeded("greifer", word, level, k)
    gap = 90 + rnd() * 130
    w = LEVELS[level]["basket"] * (0.85 + rnd() * 0.3)
    return {"gap": gap, "w": w, "gold": rnd() < GOLD_SHARE}


def round_speed(r: int) -> float:
    """Tempo-Faktor in Runde r (ab 1): je Runde 8 % schneller."""
    return 1 + 0.08 * (r - 1)


def catch_points(off: float, w: float, gold: bool) -> int:
    """50 plus bis zu 50 je nach Abstand zur Korbmitte; golden doppelt."""
    aim = kern.js_round(AIM_POINTS * max(0, 1 - abs(off) / (w / 2 - BOX / 2)))
    return (HIT_POINTS + aim) * (2 if gold else 1)


SPEC = score_spec("greifer", "Runde")


# ===== Oberfläche =====
class Feld(EchtzeitFeld):
    VW, VH = VW, VH

    def __init__(self, rahmen) -> None:
        super().__init__(rahmen)
        self.lives_lbl = self.wert("Kisten")
        self.hits_lbl = self.wert("Treffer")
        self.round_lbl = self.wert("Runde")
        self.funken = Funken()

    def beginne(self, spieler: Spieler) -> str | None:
        self.word, self.level = spieler.word, spieler.level
        self.cfg = LEVELS[spieler.level]
        self.phase = self.shift = 0.0
        self.box: dict | None = None
        self.holding = False
        self.reload = 1.0
        self.baskets: list[dict] = []
        self.next = 0
        self.pops: list[dict] = []
        self.lives, self.hits, self.round, self.points = LIVES, 0, 1, 0
        self.funken.clear()
        self.fill_belt(60)
        self.banner, self.banner_t = "Los geht's", 1.2
        self._anzeigen()
        return None

    def fill_belt(self, x0: float) -> None:
        """Körbe rechts anhängen, bis das Band über den rechten Rand hinaus gefüllt ist."""
        last = self.baskets[-1] if self.baskets else None
        while not last or last["x"] < VW + 200:
            nb = make_basket(self.word, self.level, self.next)
            self.next += 1
            x = last["x"] + last["w"] / 2 + nb["gap"] + nb["w"] / 2 if last else x0
            last = {"x": x, "w": nb["w"], "gold": nb["gold"], "got": False}
            self.baskets.append(last)

    def omega(self) -> float:
        return 2 * math.pi * round_speed(self.round) / self.cfg["period"]

    def angle(self) -> float:
        return SWING * math.sin(self.phase)

    def tip(self) -> tuple[float, float]:
        a = self.angle()
        return PIVOT[0] + ROPE * math.sin(a), PIVOT[1] + ROPE * math.cos(a)

    def schritt(self, dt: float) -> None:
        if self.zeit_abgelaufen():
            self.time_up = True
            self._end()
            return
        self.phase += self.omega() * dt
        self.banner_t -= dt
        # Band: Körbe nach links schieben, neue rechts anhängen, verschwundene vergessen
        v = self.cfg["belt"] * round_speed(self.round)
        self.shift += v * dt
        for b in self.baskets:
            b["x"] -= v * dt
        self.baskets = [b for b in self.baskets if b["x"] + b["w"] / 2 > -20]
        self.fill_belt(VW)
        for pp in self.pops:
            pp["t"] -= dt
            pp["y"] -= 30 * dt
        self.pops = [pp for pp in self.pops if pp["t"] > 0]
        self.funken.update(dt)
        if not self.holding and not self.box:
            self.reload -= dt
            if self.reload <= 0:
                self.holding = self.lives > 0
        box = self.box
        if not box:
            return
        box["vy"] += G * dt
        box["x"] += box["vx"] * dt
        box["y"] += box["vy"] * dt
        # Landung: im Korb, wenn die Kiste ganz zwischen die Ränder passt
        if box["y"] + BOX / 2 >= BELT_Y - RIM:
            b = next(
                (
                    k
                    for k in self.baskets
                    if abs(box["x"] - k["x"]) <= k["w"] / 2 - BOX / 2 and not k["got"]
                ),
                None,
            )
            c = self.cc
            if b:
                gain = catch_points(box["x"] - b["x"], b["w"], b["gold"])
                self.points += gain
                self.hits += 1
                b["got"] = True
                self.pops.append(
                    {"x": b["x"], "y": BELT_Y - RIM - 20, "text": f"+{gain}", "t": 0.9}
                )
                self.funken.burst(
                    b["x"],
                    BELT_Y - RIM,
                    c["lamp"] if b["gold"] else c["ok"],
                    26 if b["gold"] else 14,
                    120,
                    0.7,
                    200,
                )
                ton.play("coin", 1.3 if b["gold"] else 1)
                if self.hits % PER_ROUND == 0:
                    self.round += 1
                    self.banner, self.banner_t = f"Runde {self.round}", 1.2
                    ton.play("level")
            else:
                self.lives -= 1
                self.pops.append(
                    {
                        "x": clamp(box["x"], 30, VW - 30),
                        "y": BELT_Y - RIM - 20,
                        "text": "daneben",
                        "t": 0.9,
                        "bad": True,
                    }
                )
                ton.play("thud")
                ton.play("bad")
                if not self.lives:
                    self.box = None
                    self._anzeigen()
                    self._end()
                    return
            self.box = None
            self.reload = 0.6
            self._anzeigen()

    def _anzeigen(self) -> None:
        self.punkte(self.points)
        self.lives_lbl.setText(str(self.lives))
        self.hits_lbl.setText(str(self.hits))
        self.round_lbl.setText(str(self.round))

    def drop(self) -> None:
        """Loslassen: Kiste übernimmt Ort und Geschwindigkeit des Pendelendes."""
        if not self.playing or not self.holding:
            return
        a = self.angle()
        w = SWING * math.cos(self.phase) * self.omega()
        x, y = self.tip()
        self.box = {
            "x": x,
            "y": y + BOX / 2 + 4,
            "vx": ROPE * math.cos(a) * w,
            "vy": -ROPE * math.sin(a) * w,
        }
        self.holding = False
        ton.play("drop")

    def _kiste(self, p: QPainter, x: float, y: float) -> None:
        """Holzkiste mit Brettern und Querstreben."""
        c = self.cc
        le, tp = x - BOX / 2, y - BOX / 2
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(0, 0, 0, 50))  # Schatten
        p.drawRoundedRect(QRectF(le + 1, tp + 3, BOX, BOX), 3, 3)
        grad_rect(p, le, tp, BOX, BOX, c["p2"], 2)
        p.setPen(QPen(shade(c["p2"], -0.45), 1.5))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRect(QRectF(le + 0.75, tp + 0.75, BOX - 1.5, BOX - 1.5))
        linie(p, [(le + 3, tp + 3), (le + BOX - 3, tp + BOX - 3)], shade(c["p2"], -0.45), 3)
        hell = shade(c["p2"], 0.35, 0.6)
        linie(p, [(le + 2, tp + BOX / 3), (le + BOX - 2, tp + BOX / 3)], hell)
        linie(p, [(le + 2, tp + 2 * BOX / 3), (le + BOX - 2, tp + 2 * BOX / 3)], hell)

    def malen(self, p: QPainter) -> None:
        c = self.cc
        grad_rect(p, 0, PIVOT[1] - 9, VW, 8, "#8a92a8")  # Laufschiene aus Stahl
        for x in range(12, VW, 40):
            kreis(p, x, PIVOT[1] - 5, 1.6, QColor(0, 0, 0, 64))
        tx, ty = self.tip()
        kette = QPen(shade(c["muted"], -0.2), 2.5)
        kette.setDashPattern([3 / 2.5, 2 / 2.5])
        p.setPen(kette)
        p.drawLine(QPointF(*PIVOT), QPointF(tx, ty))
        orb(p, PIVOT[0], PIVOT[1], 7, "#9aa2b8")
        # Greifer: zwei Klauen, offen ohne Kiste
        op = 0 if self.holding else 6
        p.save()
        p.translate(tx, ty)
        p.rotate(math.degrees(-self.angle()))
        a = BOX / 2 + 3 + op
        for farbe_, breite in (("#5a6278", 4.5), ("#c8d0e0", 1.5)):
            linie(p, [(-a, 14), (-a, 0), (a, 0), (a, 14)], farbe_, breite)
        orb(p, 0, 0, 4, c["ok"] if self.holding else c["bad"])
        if self.holding:
            self._kiste(p, 0, BOX / 2 + 4)
        p.restore()
        if self.box:
            self._kiste(p, self.box["x"], self.box["y"])
        # Förderband mit Rollen und laufenden Querstreifen
        grad_rect(p, 0, BELT_Y, VW, 14, "#4a5064")
        x = -math.fmod(self.shift, 24)
        while x < VW:
            linie(p, [(x, BELT_Y + 1), (x + 8, BELT_Y + 13)], QColor(255, 255, 255, 46), 2)
            x += 24
        x = -math.fmod(self.shift, 48) + 24
        while x < VW + 24:
            orb(p, x, BELT_Y + 18, 5, "#8a92a8")
            x += 48
        for b in self.baskets:
            le, r = b["x"] - b["w"] / 2, b["x"] + b["w"] / 2
            col = c["ok"] if b["got"] else c["lamp"] if b["gold"] else "#b07a48"
            if b["gold"] and not b["got"]:
                a = 0.35 + 0.15 * math.sin(self.t * 5)
                halo(p, b["x"], BELT_Y - RIM / 2, b["w"] * 0.8, c["lamp"], a)
            g = QLinearGradient(0, BELT_Y - RIM, 0, BELT_Y)
            g.setColorAt(0, shade(col, 0.3))
            g.setColorAt(1, shade(col, -0.3))
            pen = QPen(shade(col, -0.5), 2.5)
            pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            pts = [(le, BELT_Y - RIM), (le + 6, BELT_Y), (r - 6, BELT_Y), (r, BELT_Y - RIM)]
            flaeche(p, pts, QBrush(g))
            linie(p, pts, pen.color(), 2.5)
            for k in (1, 2):  # Flechtmuster
                y, d = BELT_Y - RIM + k * RIM / 3, 6 * k / 3
                linie(p, [(le + d, y), (r - d, y)], shade(col, -0.35, 0.5))
            if b["got"]:
                self._kiste(p, b["x"], BELT_Y - BOX / 2 - 3)
        self.funken.draw(p)
        for pp in self.pops:
            p.setOpacity(min(1, pp["t"] * 2))
            col = c["bad"] if pp.get("bad") else c["ok"]
            text_rand(p, pp["text"], pp["x"], pp["y"], 17, col, c["panel"])
        p.setOpacity(1)
        if self.banner_t > 0:
            banner(p, self.banner, VW / 2, VH * 0.45, 20, c)

    def zeiger_runter(self, x: float, y: float) -> None:
        self.drop()

    def taste(self, ev: QKeyEvent) -> bool:
        if ist_tipptaste(ev):
            if not ev.isAutoRepeat():
                self.drop()
            return True
        return False

    def _end(self) -> None:
        if not self.playing:
            return
        self.ende(
            ("Zeit abgelaufen – " if self.time_up else "Spiel vorbei – ") + f"{self.points} Punkte",
            f"{self.hits} {'Kiste' if self.hits == 1 else 'Kisten'} im Korb. Deine Ergebniszeile:",
            self.points,
            "Runde",
            self.round,
            delay=800,
        )
