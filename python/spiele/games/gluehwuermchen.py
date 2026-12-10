"""Glühwürmchen – Funken im Heckenlabyrinth sammeln, den Schatten ausweichen
(Python-Fassung von src/games/gluehwuermchen.html)."""

from __future__ import annotations

import math
from collections.abc import Callable

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFontMetricsF,
    QKeyEvent,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QRadialGradient,
)

from spiele import kern
from spiele.leinwand import (
    EchtzeitFeld,
    flaeche,
    halo,
    kreis,
    rechteck,
    schrift,
    score_spec,
    text_mitte,
)
from spiele.rahmen import Spieler
from spiele.ton import ton

# ===== Logik =====
# Gitter aus COLS×ROWS Feldern, jedes Wand oder Gang. Figuren stehen auf einem Feld (c, r) und
# laufen in Richtung dir zum Nachbarfeld; prog (0 … 1) sagt, wie weit. Abbiegen nur bei prog = 0.
COLS, ROWS = 19, 21
MID = (COLS - 1) // 2
DIRS = [(0, -1), (1, 0), (0, 1), (-1, 0)]  # oben, rechts, unten, links
SPARK, LANTERN = 1, 2
HERO_START, HOME_ROW = (MID, ROWS - 2), 9
HOMES = [(MID, HOME_ROW), (MID - 1, HOME_ROW), (MID + 1, HOME_ROW), (MID - 2, HOME_ROW)]
LANTERNS = [(1, 1), (COLS - 2, 1), (1, ROWS - 2), (COLS - 2, ROWS - 2)]
# Stärke → Schatten: Anzahl, Tempo im Verhältnis zum Glühwürmchen, Fluchtdauer (s), Zufallsanteil
LEVELS = {
    1: {"guards": 2, "speed": 0.72, "fright": 8, "rand": 0.4},
    2: {"guards": 3, "speed": 0.8, "fright": 7, "rand": 0.3},
    3: {"guards": 3, "speed": 0.87, "fright": 6, "rand": 0.2},
    4: {"guards": 4, "speed": 0.93, "fright": 5, "rand": 0.12},
    5: {"guards": 4, "speed": 0.98, "fright": 4, "rand": 0.06},
}
HERO_SPEED = 6.5  # Felder pro Sekunde
SPARK_POINTS, LANTERN_POINTS, CATCH_POINTS, ROUND_BONUS = 10, 50, 200, 500


def opposite(d: int) -> int:
    return (d + 2) % 4


def make_maze(word: str, runde: int) -> dict:
    """Labyrinth je Codewort und Runde: Tiefensuche in der linken Hälfte samt Mittelspalte,
    gespiegelt; dann Sackgassen geöffnet und einige Querwände entfernt. 1 = Wand, 0 = Gang."""
    rnd = kern.seeded("gluehwuermchen", word, "labyrinth", runde)
    g = [[1] * COLS for _ in range(ROWS)]

    def open_(r: int, c: int) -> None:
        g[r][c] = 0
        g[r][COLS - 1 - c] = 0

    seen, stack = {(1, 1)}, [(1, 1)]
    open_(1, 1)
    while stack:
        r, c = stack[-1]
        nb = [
            (r + 2 * dy, c + 2 * dx, r + dy, c + dx)
            for dx, dy in DIRS
            if 0 < r + 2 * dy < ROWS - 1
            and 0 < c + 2 * dx <= MID
            and (r + 2 * dy, c + 2 * dx) not in seen
        ]
        if not nb:
            stack.pop()
            continue
        nr, nc, wr, wc = nb[kern.rand_int(rnd, len(nb))]
        open_(wr, wc)
        open_(nr, nc)
        seen.add((nr, nc))
        stack.append((nr, nc))
    for c, r in HOMES:  # Nest der Schatten
        open_(r, c)

    def exits(r: int, c: int) -> int:
        return sum(1 for dx, dy in DIRS if not g[r + dy][c + dx])

    # Sackgassen öffnen, bevorzugt zu einer anderen Sackgasse
    for r in range(1, ROWS - 1, 2):
        for c in range(1, MID + 1, 2):
            if exits(r, c) != 1:
                continue
            walls = [
                (dx, dy)
                for dx, dy in DIRS
                if g[r + dy][c + dx] and 0 < r + 2 * dy < ROWS - 1 and 0 < c + 2 * dx < COLS - 1
            ]
            dead = [(dx, dy) for dx, dy in walls if exits(r + 2 * dy, c + 2 * dx) == 1]
            pick = dead or walls
            dx, dy = pick[kern.rand_int(rnd, len(pick))]
            open_(r + dy, c + dx)
    # etwa 7 % der Wände zwischen zwei Räumen entfernen (weitere Rundwege)
    for r in range(1, ROWS - 1):
        for c in range(1, MID + 1):
            if g[r][c] and (r + c) % 2 and rnd() < 0.07:
                open_(r, c)
    items = [[0 if v else SPARK for v in row] for row in g]
    for c, r in [*HOMES, (MID + 2, HOME_ROW), HERO_START]:
        items[r][c] = 0
    for c, r in LANTERNS:
        items[r][c] = LANTERN
    count = sum(1 for row in items for v in row if v)
    return {"g": g, "items": items, "count": count}


def can_go(g: list[list[int]], e: dict, d: int) -> bool:
    return d >= 0 and not g[e["r"] + DIRS[d][1]][e["c"] + DIRS[d][0]]


def pos_of(e: dict) -> tuple[float, float]:
    if e["dir"] < 0:
        return e["c"], e["r"]
    return e["c"] + DIRS[e["dir"]][0] * e["prog"], e["r"] + DIRS[e["dir"]][1] * e["prog"]


def reverse(e: dict) -> None:
    """Mitten auf dem Weg umkehren: Ziel- und Startfeld tauschen, prog spiegeln."""
    e["c"] += DIRS[e["dir"]][0]
    e["r"] += DIRS[e["dir"]][1]
    e["prog"] = 1 - e["prog"]
    e["dir"] = opposite(e["dir"])


def advance(
    e: dict, dist: float, decide: Callable[[dict], None], arrive: Callable[[dict], None] | None
) -> None:
    """Figur um dist Felder bewegen; an jeder Feldmitte entscheidet decide über die Richtung."""
    while dist > 0:
        if e["prog"] == 0:
            decide(e)
            if e["dir"] < 0:
                return
        step = min(dist, 1 - e["prog"])
        e["prog"] += step
        dist -= step
        if e["prog"] >= 1 - 1e-9:
            e["c"] += DIRS[e["dir"]][0]
            e["r"] += DIRS[e["dir"]][1]
            e["prog"] = 0
            if arrive:
                arrive(e)


def guard_speed(cfg: dict, runde: int) -> float:
    """Je Runde 4 % schneller, höchstens 4 % schneller als das Glühwürmchen."""
    return HERO_SPEED * min(1.04, cfg["speed"] * (1 + 0.04 * (runde - 1)))


SPEC = score_spec("gluehwuermchen", "Runde")
CS = 20
GUARD_COLORS = ["#ff8a5c", "#c88cff", "#ff6f7f", "#6ab4ff"]
NIGHT, HEDGE = "#0b1a1c", "#2f9a5a"
TASTEN_RICHTUNG = {
    Qt.Key.Key_Up: 0,
    Qt.Key.Key_Right: 1,
    Qt.Key.Key_Down: 2,
    Qt.Key.Key_Left: 3,
    Qt.Key.Key_W: 0,
    Qt.Key.Key_D: 1,
    Qt.Key.Key_S: 2,
    Qt.Key.Key_A: 3,
}


# ===== Oberfläche =====
class Feld(EchtzeitFeld):
    VW, VH = COLS * CS, ROWS * CS

    def __init__(self, rahmen) -> None:
        super().__init__(rahmen)
        self.lives_lbl = self.wert("Leben")
        self.round_lbl = self.wert("Runde")
        self.left_lbl = self.wert("Funken")
        for text, d, sp, ze in (("↑", 0, 1, 0), ("←", 3, 0, 1), ("↓", 2, 1, 1), ("→", 1, 2, 1)):
            self.tippknopf(text, lambda d=d: self._wunsch(d), sp, ze)
        self.swipe: tuple[float, float] | None = None

    def hintergrund(self, p: QPainter, rect: QRectF) -> None:
        sky = QRadialGradient(
            QPointF(rect.center().x(), rect.y() + rect.height() / 2), rect.width() * 0.8
        )
        sky.setColorAt(0, QColor("#143236"))
        sky.setColorAt(1, QColor(NIGHT))
        p.fillRect(rect, QBrush(sky))

    def beginne(self, spieler: Spieler) -> str | None:
        self.word, self.strength = spieler.word, spieler.level
        self.cfg = LEVELS[spieler.level]
        self.round, self.points, self.lives = 1, 0, 3
        self.new_round()
        self._anzeigen()
        return None

    def new_round(self) -> None:
        self.maze = make_maze(self.word, self.round)
        self.left = self.maze["count"]
        self.rnd = kern.seeded("gluehwuermchen", self.word, "schatten", self.strength, self.round)
        self.reset_positions()

    def reset_positions(self) -> None:
        """Figuren auf die Startfelder; die Schatten verlassen das Nest nacheinander."""
        self.hero = {"c": HERO_START[0], "r": HERO_START[1], "dir": -1, "prog": 0.0, "face": 0}
        self.want = -1
        self.guards = [
            {"i": i, "c": c, "r": r, "dir": -1, "prog": 0.0, "wait": 0.5 + 2.5 * i, "scared": False}
            for i, (c, r) in enumerate(HOMES[: self.cfg["guards"]])
        ]
        self.fright_left, self.chain = 0.0, 0
        self.pops: list[dict] = []
        self.mode, self.freeze = "ready", 1.5

    def hero_decide(self, e: dict) -> None:
        g = self.maze["g"]
        if can_go(g, e, self.want):
            e["dir"] = self.want
        elif not can_go(g, e, e["dir"]):
            e["dir"] = -1
        if e["dir"] >= 0:
            e["face"] = e["dir"]

    def hero_arrive(self, e: dict) -> None:
        """Funke oder Laterne einsammeln; eine Laterne macht alle Schatten ängstlich."""
        it = self.maze["items"][e["r"]][e["c"]]
        if not it:
            return
        self.maze["items"][e["r"]][e["c"]] = 0
        self.left -= 1
        if it == SPARK:
            self.points += SPARK_POINTS
            ton.play("pop", 1.3 + 0.2 * (self.left % 3))
        else:
            self.points += LANTERN_POINTS
            ton.play("level")
            self.fright_left, self.chain = self.cfg["fright"], 0
            for gd in self.guards:
                gd["scared"] = True
                if gd["dir"] >= 0 and gd["prog"] > 0:
                    reverse(gd)
        if not self.left:
            self.points += ROUND_BONUS * self.round
            self.mode, self.freeze = "clear", 1.6
            ton.play("win")

    def target_of(self, gd: dict) -> tuple[float, float]:
        """Direkt, vor das Glühwürmchen, scheu (aus der Nähe in eine Ecke) oder von der Seite."""
        hx, hy = pos_of(self.hero)
        d = DIRS[self.hero["face"]]
        if gd["i"] == 1:
            return hx + 4 * d[0], hy + 4 * d[1]
        if gd["i"] == 2:
            return (hx, hy) if math.hypot(gd["c"] - hx, gd["r"] - hy) > 6 else (1, ROWS - 2)
        if gd["i"] == 3:
            g0 = self.guards[0]
            return 2 * hx - g0["c"], 2 * hy - g0["r"]
        return hx, hy

    def guard_decide(self, gd: dict) -> None:
        g = self.maze["g"]
        rev = -1 if gd["dir"] < 0 else opposite(gd["dir"])
        opts = [d for d in range(4) if d != rev and can_go(g, gd, d)]
        if not opts:
            opts = [d for d in range(4) if can_go(g, gd, d)]
        if not opts:
            gd["dir"] = -1
            return
        if self.rnd() < (0.25 if gd["scared"] else self.cfg["rand"]):
            gd["dir"] = opts[kern.rand_int(self.rnd, len(opts))]
            return
        tx, ty = pos_of(self.hero) if gd["scared"] else self.target_of(gd)
        sign = -1 if gd["scared"] else 1

        def dist(d: int) -> float:
            return sign * math.hypot(gd["c"] + DIRS[d][0] - tx, gd["r"] + DIRS[d][1] - ty)

        best = opts[0]
        for d in opts[1:]:
            if dist(d) < dist(best):
                best = d
        gd["dir"] = best

    def collide(self) -> None:
        """Ängstlicher Schatten → gefangen, zurück ins Nest; sonst ein Leben weniger."""
        hx, hy = pos_of(self.hero)
        for gd in self.guards:
            x, y = pos_of(gd)
            if math.hypot(x - hx, y - hy) > 0.6:
                continue
            if gd["scared"]:
                n = CATCH_POINTS << min(self.chain, 3)
                self.chain += 1
                self.points += n
                self.pops.append({"x": x, "y": y, "text": str(n), "t": 1.0})
                ton.play("coin", 1 + 0.15 * min(self.chain, 4))
                c, r = HOMES[gd["i"]]
                gd.update(c=c, r=r, dir=-1, prog=0.0, wait=3.0, scared=False)
            else:
                self.lives -= 1
                self.mode, self.freeze = "dead", 1.4
                ton.play("bad")
                ton.play("drop", 0.5)
                return

    def schritt(self, dt: float) -> None:
        if self.zeit_abgelaufen():
            self.time_up = True
            self._end()
            return
        for pp in self.pops:
            pp["t"] -= dt
        self.pops = [pp for pp in self.pops if pp["t"] > 0]
        if self.mode != "play":
            self.freeze -= dt
            if self.freeze <= 0:
                if self.mode == "ready":
                    self.mode = "play"
                elif self.mode == "dead":
                    if not self.lives:
                        self._end()
                        return
                    self.reset_positions()
                elif self.mode == "clear":
                    self.round += 1
                    self.new_round()
            self._anzeigen()
            return
        if self.fright_left > 0:
            self.fright_left -= dt
            if self.fright_left <= 0:
                self.fright_left = 0
                for gd in self.guards:
                    gd["scared"] = False
        # in kleinen Schritten, damit niemand durch einen anderen hindurchläuft
        steps = math.ceil(dt * HERO_SPEED / 0.25)
        h = dt / steps if steps else 0
        hero = self.hero
        for _ in range(steps):
            if self.mode != "play":
                break
            if hero["dir"] >= 0 and self.want == opposite(hero["dir"]) and hero["prog"] > 0:
                reverse(hero)
                hero["face"] = hero["dir"]
            advance(hero, HERO_SPEED * h, self.hero_decide, self.hero_arrive)
            for gd in self.guards:
                if gd["wait"] > 0:
                    gd["wait"] -= h
                    continue
                tempo = HERO_SPEED * 0.55 if gd["scared"] else guard_speed(self.cfg, self.round)
                advance(gd, tempo * h, self.guard_decide, None)
            if self.mode == "play":
                self.collide()
        self._anzeigen()

    def _anzeigen(self) -> None:
        self.punkte(self.points)
        self.lives_lbl.setText(str(self.lives))
        self.round_lbl.setText(str(self.round))
        self.left_lbl.setText(str(self.left))

    # -- Zeichnen ------------------------------------------------------------------------------
    def malen(self, p: QPainter) -> None:
        t, g = self.t, self.maze["g"]

        def mid(v: float) -> float:
            return (v + 0.5) * CS

        hecke = QPainterPath()  # Wände als Hecken: dunkler Sockel, darüber hellere Blätter
        for r in range(ROWS):
            for c in range(COLS):
                if not g[r][c]:
                    continue
                hecke.moveTo(mid(c), mid(r))
                hecke.lineTo(mid(c) + 0.01, mid(r))
                if c + 1 < COLS and g[r][c + 1]:
                    hecke.moveTo(mid(c), mid(r))
                    hecke.lineTo(mid(c + 1), mid(r))
                if r + 1 < ROWS and g[r + 1][c]:
                    hecke.moveTo(mid(c), mid(r))
                    hecke.lineTo(mid(c), mid(r + 1))
        for dx, dy, col, breite in (
            (0, 0, QColor("#174a2c"), CS * 0.5),
            (0, 0, QColor(HEDGE), CS * 0.34),
            (-CS * 0.04, -CS * 0.05, QColor(160, 240, 170, 89), CS * 0.1),
        ):
            pen = QPen(col, breite)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            p.save()
            p.translate(dx, dy)
            p.strokePath(hecke, pen)
            p.restore()
        lamp = self.c["lamp"]
        for r in range(ROWS):
            for c in range(COLS):
                it = self.maze["items"][r][c]
                if it == SPARK:
                    k = 0.75 + 0.25 * math.sin(t * 4 + r * 1.7 + c)
                    gl = QRadialGradient(QPointF(mid(c), mid(r)), CS * 0.35)
                    gl.setColorAt(0, QColor(255, 230, 120, round(255 * 0.5 * k)))
                    gl.setColorAt(1, QColor(255, 230, 120, 0))
                    kreis(p, mid(c), mid(r), CS * 0.35, QBrush(gl))
                    kreis(p, mid(c), mid(r), CS * 0.09 * k, "#fff6c0")
                elif it == LANTERN:
                    rr = CS * 0.26 * (1 + 0.12 * math.sin(t * 6))
                    gl = QRadialGradient(QPointF(mid(c), mid(r)), CS * 0.9)
                    gl.setColorAt(0, QColor(255, 200, 80, 153))
                    gl.setColorAt(1, QColor(255, 200, 80, 0))
                    kreis(p, mid(c), mid(r), CS * 0.9, QBrush(gl))
                    body = QRadialGradient(
                        QPointF(mid(c), mid(r)), rr, QPointF(mid(c) - rr * 0.3, mid(r) - rr * 0.3)
                    )
                    body.setColorAt(0, QColor("#fffbe0"))
                    body.setColorAt(1, QColor(lamp))
                    kreis(p, mid(c), mid(r), rr, QBrush(body))
                    p.setPen(QPen(QColor("#6a4a20"), CS * 0.05))  # Henkel
                    p.setBrush(Qt.BrushStyle.NoBrush)
                    h = rr * 0.5
                    p.drawArc(QRectF(mid(c) - h, mid(r) - rr - h, 2 * h, 2 * h), 0, 180 * 16)
        for gd in self.guards:
            self._schatten(p, gd)
        if self.mode != "dead" or math.floor(t * 8) % 2:
            self._gluehwurm(p)
        for pp in self.pops:
            p.setOpacity(min(1, pp["t"] * 2))
            x, y = mid(pp["x"]), mid(pp["y"]) - (1 - pp["t"]) * CS
            halo(p, x, y, CS * 0.8, lamp, 0.4)
            text_mitte(p, pp["text"], x, y, CS * 0.6, "#fff6c0", 700)
        p.setOpacity(1)
        msg = {
            "ready": f"Runde {self.round}"
            if self.round > 1 and self.left == self.maze["count"]
            else "Bereit?",
            "dead": "Erwischt!" if self.lives else "Spiel vorbei",
            "clear": "Runde geschafft!",
        }.get(self.mode)
        if msg:
            self._banner(p, msg)

    def _banner(self, p: QPainter, text: str) -> None:
        """Hinweistext in einem Kasten unter dem Nest."""
        lamp = self.c["lamp"]
        schrift(p, CS * 0.95, 700)
        w = QFontMetricsF(p.font()).horizontalAdvance(text) + CS * 1.4
        h = CS * 1.6
        x, y = (self.VW - w) / 2, (HOME_ROW + 2.5) * CS - h / 2
        halo(p, self.VW / 2, y + h / 2, w / 2 + CS * 0.8, lamp, 0.3)
        p.setOpacity(0.88)
        rechteck(p, x, y, w, h, NIGHT, h / 2)
        p.setOpacity(1)
        p.setPen(QPen(QColor(lamp), max(1, CS * 0.06)))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(QRectF(x, y, w, h), h / 2, h / 2)
        text_mitte(p, text, self.VW / 2, y + h / 2, CS * 0.95, "#fff6c0", 700)

    def _augen(self, p: QPainter, x: float, y: float, d: int, size: float) -> None:
        """Zwei Augen, die in Richtung d schauen (ohne Richtung nach unten)."""
        dx, dy = DIRS[2 if d < 0 else d]
        sx = CS * 0.13
        for s in (-1, 1):
            ex = x + (s * sx if dy else dx * CS * 0.06)
            ey = y + (s * sx if dx else dy * CS * 0.06) - (CS * 0.05 if dx else 0)
            kreis(p, ex, ey, CS * 0.09 * size, self.c["panel"])
            kreis(p, ex + dx * CS * 0.035, ey + dy * CS * 0.035, CS * 0.045 * size, "#111")

    def _gluehwurm(self, p: QPainter) -> None:
        """Leuchtender Körper mit zwei Flügeln, die flattern."""
        hero, t, lamp = self.hero, self.t, self.c["lamp"]
        c, r = pos_of(hero)
        x, y = (c + 0.5) * CS, (r + 0.5) * CS
        flap = 0.7 + 0.3 * math.sin(t * (30 if hero["dir"] >= 0 else 8))
        p.setOpacity(0.45)
        for s in (-1, 1):
            p.save()
            p.translate(x + s * CS * 0.26, y - CS * 0.16)
            p.rotate(math.degrees(s * 0.6))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor("#cfe8ff"))
            p.drawEllipse(QPointF(0, 0), CS * 0.2 * flap, CS * 0.12)
            p.restore()
        p.setOpacity(1)
        gl = QRadialGradient(QPointF(x, y), CS * 1.3)  # Lichtkreis
        gl.setColorAt(0, QColor(255, 240, 120, 115))
        gl.setColorAt(1, QColor(255, 240, 120, 0))
        kreis(p, x, y, CS * 1.3, QBrush(gl))
        halo(p, x, y, CS * 0.8, lamp, 0.5)
        body = QRadialGradient(QPointF(x, y), CS * 0.3, QPointF(x - CS * 0.1, y - CS * 0.1))
        body.setColorAt(0, QColor("#ffffe8"))
        body.setColorAt(1, QColor(lamp))
        kreis(p, x, y, CS * 0.3, QBrush(body))
        self._augen(p, x, y, hero["face"], 0.9)

    def _schatten(self, p: QPainter, gd: dict) -> None:
        """Raute in eigener Farbe; auf der Flucht grau, kurz vor Ende blinkend."""
        c, r = pos_of(gd)
        x, y, k = (c + 0.5) * CS, (r + 0.5) * CS, CS * 0.34
        col = GUARD_COLORS[gd["i"]]
        if gd["scared"]:
            col = "#e8f0ff" if self.fright_left < 1.5 and math.floor(self.t * 6) % 2 else "#5a6aa0"
        p.setOpacity(0.55 if gd["wait"] > 0 else 1)
        halo(p, x, y, CS * 0.7, col, 0.4)
        body = QLinearGradient(x, y - k, x, y + k)
        body.setColorAt(0, QColor(col))
        body.setColorAt(1, QColor("#1a1030"))
        pen = QPen(QColor(col), CS * 0.12)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        flaeche(p, [(x, y - k), (x + k, y), (x, y + k), (x - k, y)], QBrush(body), pen)
        p.setOpacity(1)
        self._augen(p, x, y, gd["dir"], 0.7 if gd["scared"] else 1)

    # -- Steuerung -----------------------------------------------------------------------------
    def _wunsch(self, d: int) -> None:
        if self.playing:
            self.want = d

    def taste(self, ev: QKeyEvent) -> bool:
        d = TASTEN_RICHTUNG.get(Qt.Key(ev.key()))
        if d is None or not self.playing:
            return False
        self.want = d
        return True

    def zeiger_runter(self, x: float, y: float) -> None:
        self.swipe = (x, y)

    def zeiger_bewegt(self, x: float, y: float, gedrueckt: bool) -> None:
        if not self.swipe or not self.playing or not gedrueckt:
            return
        dx, dy = x - self.swipe[0], y - self.swipe[1]
        if math.hypot(dx, dy) < 18:
            return
        self.want = (1 if dx > 0 else 3) if abs(dx) > abs(dy) else (2 if dy > 0 else 0)
        self.swipe = (x, y)

    def zeiger_hoch(self, x: float, y: float) -> None:
        self.swipe = None

    def _end(self) -> None:
        if not self.playing:
            return
        self.ende(
            ("Zeit abgelaufen – " if self.time_up else "Spiel vorbei – ") + f"{self.points} Punkte",
            f"Bis Runde {self.round} gekommen. Deine Ergebniszeile:",
            self.points,
            "Runde",
            self.round,
            delay=1200,
        )
