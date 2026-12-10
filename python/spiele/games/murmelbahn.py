"""Murmelbahn – die Kugel durch das Labyrinth ins Ziel kippen
(Python-Fassung von src/games/murmelbahn.html)."""

from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QBrush,
    QColor,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QRadialGradient,
)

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
)
from spiele.rahmen import Spieler
from spiele.ton import ton

# ===== Logik =====
# Das Labyrinth besteht aus cols × rows Zellen der Größe cell; Wände sind Strecken, an denen die
# Kugel abprallt. Start ist die Zelle links oben, Ziel die am weitesten entfernte Zelle.
VW, VH, WALL = 400, 500, 4
TILT_ACC, FRICTION, MAX_V, BOUNCE, FALL_TIME = 520, 0.9, 300, 0.35, 0.7
BOARD_POINTS, FAST_POINTS, FAST_SEC = 100, 100, 50
# Stärke → Zellen quer/hoch, Löcher in Sackgassen und Löcher seitlich am Weg
LEVELS = {
    1: {"cols": 4, "rows": 5, "dead": 1, "side": 0},
    2: {"cols": 5, "rows": 6, "dead": 2, "side": 0},
    3: {"cols": 5, "rows": 6, "dead": 2, "side": 1},
    4: {"cols": 6, "rows": 7, "dead": 3, "side": 2},
    5: {"cols": 6, "rows": 8, "dead": 4, "side": 3},
}


def make_board(word: str, level: int, b: int) -> dict:
    """Bahn b: Labyrinth (Tiefensuche mit Zufall), Ziel, Wände als Strecken und Löcher.
    Mit jeder Bahn kommt ein Loch dazu."""
    cfg = LEVELS[level]
    cols, rows, dead, side = cfg["cols"], cfg["rows"], cfg["dead"], cfg["side"]
    rnd = kern.seeded("murmelbahn", word, level, b)
    cell = min(VW / cols, VH / rows)
    ox, oy = (VW - cols * cell) / 2, (VH - rows * cell) / 2
    n_cells = cols * rows
    link: list[dict[int, None]] = [{} for _ in range(n_cells)]  # geordnete Mengen wie Set in JS
    seen, stack = {0}, [0]

    def nb(i: int) -> list[int]:
        out = []
        for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
            x, y = i % cols + dx, i // cols + dy
            if 0 <= x < cols and 0 <= y < rows:
                out.append(y * cols + x)
        return out

    while stack:
        c = stack[-1]
        free = [k for k in nb(c) if k not in seen]
        if not free:
            stack.pop()
            continue
        k = free[kern.rand_int(rnd, len(free))]
        link[c][k] = None
        link[k][c] = None
        seen.add(k)
        stack.append(k)
    # Abstände vom Start; das Ziel ist die fernste Zelle, der Weg dorthin wird zurückverfolgt
    dist, prev, q = [-1] * n_cells, [-1] * n_cells, [0]
    dist[0] = 0
    while q:
        c = q.pop(0)
        for k in link[c]:
            if dist[k] < 0:
                dist[k] = dist[c] + 1
                prev[k] = c
                q.append(k)
    goal = dist.index(max(dist))
    path: dict[int, None] = {}
    c = goal
    while c >= 0:
        path[c] = None
        c = prev[c]

    def center(i: int) -> list[float]:
        return [ox + (i % cols + 0.5) * cell, oy + (i // cols + 0.5) * cell]

    # Wände: Rand plus jede fehlende Verbindung nach rechts und nach unten
    rw, rh = ox + cols * cell, oy + rows * cell
    walls = [[ox, oy, rw, oy], [ox, rh, rw, rh], [ox, oy, ox, rh], [rw, oy, rw, rh]]
    for i in range(n_cells):
        x, y = ox + (i % cols) * cell, oy + (i // cols) * cell
        if i % cols < cols - 1 and i + 1 not in link[i]:
            walls.append([x + cell, y, x + cell, y + cell])
        if i // cols < rows - 1 and i + cols not in link[i]:
            walls.append([x, y + cell, x + cell, y + cell])
    holes = []
    dead_ends = kern.shuffle(
        [i for i in range(n_cells) if i and i not in path and len(link[i]) == 1], rnd
    )
    for i in dead_ends[: dead + b]:
        x, y = center(i)
        holes.append({"x": x, "y": y, "r": cell * 0.24})
    if side:
        # gerade Wegstücke (Nachbarn auf dem Weg liegen sich gegenüber): Loch seitlich versetzt
        def gerade(i: int) -> bool:
            if not i or i == goal or len(link[i]) != 2:
                return False
            a, c2 = list(link[i])
            return a in path and c2 in path and abs(a - c2) in (2, 2 * cols)

        straight = kern.shuffle([i for i in path if gerade(i)], rnd)
        for i in straight[: side + b // 2]:
            x, y = center(i)
            a = next(iter(link[i]))
            horiz = abs(a - i) == 1
            s = (-1 if rnd() < 0.5 else 1) * cell * 0.24
            holes.append({"x": x if horiz else x + s, "y": y + s if horiz else y, "r": cell * 0.15})
    return {
        "cell": cell,
        "start": center(0),
        "goal": center(goal),
        "walls": walls,
        "holes": holes,
        "ball": cell * 0.15,
    }


def collide(p: dict, r: float, w: list[float]) -> bool:
    """Kugel (x, y, Radius r, Geschwindigkeit vx/vy) an der Strecke w abprallen lassen."""
    x1, y1, x2, y2 = w
    dx, dy = x2 - x1, y2 - y1
    t = clamp(((p["x"] - x1) * dx + (p["y"] - y1) * dy) / (dx * dx + dy * dy or 1), 0, 1)
    cx, cy = x1 + t * dx, y1 + t * dy
    ex, ey = p["x"] - cx, p["y"] - cy
    d = math.hypot(ex, ey)
    lim = r + WALL / 2
    if d >= lim or d == 0:
        return False
    nx, ny = ex / d, ey / d
    vn = p["vx"] * nx + p["vy"] * ny
    p["x"], p["y"] = cx + nx * lim, cy + ny * lim
    if vn < 0:
        p["vx"] -= (1 + BOUNCE) * vn * nx
        p["vy"] -= (1 + BOUNCE) * vn * ny
    return True


SPEC = score_spec("murmelbahn", "Bahn")


# ===== Oberfläche =====
class Feld(EchtzeitFeld):
    VW, VH = VW, VH
    TASTEN = {
        Qt.Key.Key_Left: "left",
        Qt.Key.Key_Right: "right",
        Qt.Key.Key_Up: "up",
        Qt.Key.Key_Down: "down",
        Qt.Key.Key_A: "left",
        Qt.Key.Key_D: "right",
        Qt.Key.Key_W: "up",
        Qt.Key.Key_S: "down",
    }

    def __init__(self, rahmen) -> None:
        super().__init__(rahmen)
        self.lives_lbl = self.wert("Kugeln")
        self.board_lbl = self.wert("Bahn")
        self.halteknopf("↑", "up", 1, 0)
        self.halteknopf("←", "left", 0, 1)
        self.halteknopf("↓", "down", 1, 1)
        self.halteknopf("→", "right", 2, 1)
        self.funken = Funken()

    def beginne(self, spieler: Spieler) -> str | None:
        self.word, self.level = spieler.word, spieler.level
        self.b, self.lives, self.points = 0, 3, 0
        self.drag: tuple[float, float] | None = None
        self.funken.clear()
        self.new_board()
        self._anzeigen()
        return None

    def new_board(self) -> None:
        self.B = make_board(self.word, self.level, self.b)
        self.board_t = 0.0
        self.reset_ball()
        self.banner = f"Bahn {self.b + 1}"

    def reset_ball(self) -> None:
        self.ball = {"x": self.B["start"][0], "y": self.B["start"][1], "vx": 0.0, "vy": 0.0}
        self.fall = -1.0
        self.mode, self.freeze = "ready", 1.0

    def schritt(self, dt: float) -> None:
        if self.zeit_abgelaufen():
            self.time_up = True
            self._end()
            return
        self.funken.update(dt)
        if self.mode == "ready":
            self.freeze -= dt
            if self.freeze <= 0:
                self.mode, self.banner = "play", ""
            return
        if self.mode == "done":
            self.freeze -= dt
            if self.freeze <= 0:
                self.b += 1
                self.new_board()
                self._anzeigen()
            return
        if self.fall >= 0:
            self.fall += dt / FALL_TIME
            if self.fall >= 1:
                if not self.lives:
                    self._end()
                    return
                self.reset_ball()
                self.banner = "Noch einmal"
            return
        self.board_t += dt
        B, ball = self.B, self.ball
        # Neigung aus Tasten/Knöpfen; beim Ziehen zeigt der Finger, wohin es bergab geht
        tx: float = ("right" in self.held) - ("left" in self.held)
        ty: float = ("down" in self.held) - ("up" in self.held)
        if not tx and not ty and self.drag:
            dx, dy = self.drag[0] - ball["x"], self.drag[1] - ball["y"]
            d = math.hypot(dx, dy)
            if d > 6:
                k = min(1, d / 70) / d
                tx, ty = dx * k, dy * k
        f = math.exp(-FRICTION * dt)
        ball["vx"] = (ball["vx"] + tx * TILT_ACC * dt) * f
        ball["vy"] = (ball["vy"] + ty * TILT_ACC * dt) * f
        sp = math.hypot(ball["vx"], ball["vy"])
        if sp > MAX_V:
            ball["vx"] *= MAX_V / sp
            ball["vy"] *= MAX_V / sp
        # in kleinen Schritten bewegen, damit die Kugel nie durch eine Wand rutscht
        n = max(1, math.ceil(sp * dt / (B["ball"] * 0.4)))
        for _ in range(n):
            ball["x"] += ball["vx"] * dt / n
            ball["y"] += ball["vy"] * dt / n
            for w in B["walls"]:
                collide(ball, B["ball"], w)
        for h in B["holes"]:
            if math.hypot(h["x"] - ball["x"], h["y"] - ball["y"]) < h["r"] - B["ball"] * 0.25:
                self.lives -= 1
                self.fall = 0.0
                ball["x"], ball["y"] = h["x"], h["y"]
                self.banner = "Ins Loch gefallen!" if self.lives else "Spiel vorbei"
                ton.play("drop", 0.6)
                ton.play("bad")
                self._anzeigen()
                return
        gx, gy = B["goal"]
        if math.hypot(gx - ball["x"], gy - ball["y"]) < B["cell"] * 0.3:
            gain = BOARD_POINTS + kern.js_round(FAST_POINTS * max(0, 1 - self.board_t / FAST_SEC))
            self.points += gain
            self.banner = f"Geschafft! +{gain}"
            self.mode, self.freeze = "done", 1.3
            self.funken.burst(gx, gy, self.cc["ok"], 24, 130)
            self.funken.burst(gx, gy, "#ffd24a", 14, 90)
            ton.play("level")
            self._anzeigen()

    def _anzeigen(self) -> None:
        self.punkte(self.points)
        self.lives_lbl.setText(str(self.lives))
        self.board_lbl.setText(str(self.b + 1))

    def malen(self, p: QPainter) -> None:
        c, B, ball = self.cc, self.B, self.ball
        wood = QLinearGradient(0, 0, VW, VH)  # Holzbrett mit Maserung
        wood.setColorAt(0, QColor("#e6c08a"))
        wood.setColorAt(1, QColor("#c8955a"))
        rechteck(p, 0, 0, VW, VH, QBrush(wood))
        for y in range(8, VH, 14):
            pts = [(0.0, float(y))] + [
                (x, y + 3 * math.sin(x / 45 + y)) for x in range(0, VW + 1, 20)
            ]
            linie(p, pts, QColor(120, 70, 30, 33), 1.5)
        for h in B["holes"]:  # Loch: dunkler Trichter mit Lichtkante
            g = QRadialGradient(
                QPointF(h["x"], h["y"]), h["r"], QPointF(h["x"], h["y"] + h["r"] * 0.2)
            )
            g.setColorAt(0, QColor("#000"))
            g.setColorAt(0.75, QColor("#24140a"))
            g.setColorAt(1, QColor("#6a4020"))
            kreis(p, h["x"], h["y"], h["r"], QBrush(g))
            r = h["r"]
            p.setPen(QPen(QColor(255, 230, 190, 140), 1.5))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawArc(QRectF(h["x"] - r, h["y"] - r, 2 * r, 2 * r), -18 * 16, -144 * 16)
        (gx, gy), ce = B["goal"], B["cell"]  # Ziel: leuchtende Mulde mit Fähnchen
        halo(p, gx, gy, ce * 0.55, c["ok"], 0.5 + 0.2 * math.sin(self.t * 4))
        kreis(p, gx, gy, ce * 0.3, None, QPen(QColor(c["ok"]), 3))
        linie(p, [(gx - ce * 0.08, gy + ce * 0.2), (gx - ce * 0.08, gy - ce * 0.22)], "#5a3a20", 2)
        wave = math.sin(self.t * 6) * ce * 0.03
        flaeche(
            p,
            [
                (gx - ce * 0.08, gy - ce * 0.22),
                (gx + ce * 0.16, gy - ce * 0.13 + wave),
                (gx - ce * 0.08, gy - ce * 0.04),
            ],
            c["bad"],
        )
        start_pen = QPen(QColor(90, 50, 20, 115), 1.5)
        start_pen.setDashPattern([4 / 1.5, 4 / 1.5])
        kreis(p, B["start"][0], B["start"][1], ce * 0.26, None, start_pen)
        # Wände: erhabene Holzleisten mit Schatten und Lichtkante
        weg = QPainterPath()
        for x1, y1, x2, y2 in B["walls"]:
            weg.moveTo(x1, y1)
            weg.lineTo(x2, y2)
        for dx, dy, col, breite in (
            (2, 3, QColor(60, 30, 10, 89), WALL + 1),
            (0, 0, QColor("#7a4a24"), WALL),
            (-0.8, -0.8, QColor(255, 220, 170, 115), max(1, WALL * 0.3)),
        ):
            pen = QPen(col, breite)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            p.save()
            p.translate(dx, dy)
            p.strokePath(weg, pen)
            p.restore()
        self.funken.draw(p)
        r = B["ball"] * (1 - self.fall if self.fall >= 0 else 1)
        if r > 0:  # Glasmurmel mit Schatten
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(60, 30, 10, 77))
            p.drawEllipse(QPointF(ball["x"] + r * 0.3, ball["y"] + r * 0.5), r * 0.95, r * 0.6)
            orb(p, ball["x"], ball["y"], r, c["accent"])
            p.save()
            p.translate(ball["x"] - r * 0.35, ball["y"] - r * 0.4)
            p.rotate(math.degrees(-0.6))
            p.setBrush(QColor(255, 255, 255, 191))
            p.drawEllipse(QPointF(0, 0), r * 0.28, r * 0.16)
            p.restore()
        if self.banner:
            banner(p, self.banner, VW / 2, VH / 2, 20, c)

    def zeiger_runter(self, x: float, y: float) -> None:
        if self.playing:
            self.drag = (x, y)

    def zeiger_bewegt(self, x: float, y: float, gedrueckt: bool) -> None:
        if self.drag and gedrueckt:
            self.drag = (x, y)

    def zeiger_hoch(self, x: float, y: float) -> None:
        self.drag = None

    def _end(self) -> None:
        if not self.playing:
            return
        b = self.b
        self.ende(
            ("Zeit abgelaufen – " if self.time_up else "Spiel vorbei – ") + f"{self.points} Punkte",
            f"{b} {'Bahn' if b == 1 else 'Bahnen'} geschafft. Deine Ergebniszeile:",
            self.points,
            "Bahn",
            b + 1,
            delay=800,
        )
