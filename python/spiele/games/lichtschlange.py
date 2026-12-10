"""Lichtschlange – Funken fressen, den Schatten ausweichen
(Python-Fassung von src/games/lichtschlange.html)."""

from __future__ import annotations

import math

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import (
    QBrush,
    QColor,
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
    Funken,
    banner,
    flaeche,
    grad_rect,
    halo,
    kreis,
    orb,
    rechteck,
    score_spec,
    shade,
    text_mitte,
)
from spiele.rahmen import Spieler
from spiele.ton import ton

# ===== Logik =====
# Spielfeld N × N Felder (Rand ist Mauer), gezeichnet auf VW × VW Einheiten. Felder als r * N + c.
VW, N = 400, 20
START = [N // 2 * N + 5, N // 2 * N + 4, N // 2 * N + 3]
DIRS = [(0, -1), (1, 0), (0, 1), (-1, 0)]
SPARK_POINTS, LANTERN_POINTS, EAT_POINTS, PER_STAGE, LANTERN_EVERY, FRIGHT = 10, 50, 200, 10, 5, 6
CORNERS = [N + 1, 2 * N - 2, (N - 2) * N + 1, (N - 1) * N - 2]
# Stärke → Felder je Sekunde, Schatten zu Beginn, Tempo der Schatten, wie oft sie gezielt jagen
LEVELS = {
    1: {"speed": 6, "ghosts": 1, "gs": 3, "chase": 0.35},
    2: {"speed": 7, "ghosts": 1, "gs": 3.5, "chase": 0.45},
    3: {"speed": 8, "ghosts": 2, "gs": 4, "chase": 0.5},
    4: {"speed": 9, "ghosts": 2, "gs": 4.6, "chase": 0.6},
    5: {"speed": 10, "ghosts": 3, "gs": 5.2, "chase": 0.65},
}


def make_walls(word: str, level: int) -> list[int]:
    """Rand plus Mauerstücke, im Viertel links oben gewählt und in alle vier Viertel gespiegelt.
    Mittelzeile und Mittelspalte bleiben frei. Ergebnis in der Reihenfolge des JS-Sets."""
    rnd = kern.seeded("lichtschlange", word, level, "mauern")
    w: dict[int, None] = {}
    for k in range(N):
        for i in (k, (N - 1) * N + k, k * N, k * N + N - 1):
            w[i] = None
    pieces = 3 + kern.rand_int(rnd, 2)
    for _ in range(pieces):
        c0 = 2 + kern.rand_int(rnd, 6)
        r0 = 2 + kern.rand_int(rnd, 6)
        length = 2 + kern.rand_int(rnd, 3)
        horiz = rnd() < 0.5
        for k in range(length):
            c, r = (c0 + k, r0) if horiz else (c0, r0 + k)
            if c >= N / 2 - 1 or r >= N / 2 - 1:
                continue
            for cc, rr in ((c, r), (N - 1 - c, r), (c, N - 1 - r), (N - 1 - c, N - 1 - r)):
                w[rr * N + cc] = None
    return list(w)


SPEC = score_spec("lichtschlange", "Stufe")
CS = VW / N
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


def xy(i: int) -> tuple[float, float]:
    return (i % N + 0.5) * CS, (i // N + 0.5) * CS


def step_to(i: int, d: int) -> int:
    return i + DIRS[d][0] + DIRS[d][1] * N


# ===== Oberfläche =====
class Feld(EchtzeitFeld):
    VW, VH = VW, VW

    def __init__(self, rahmen) -> None:
        super().__init__(rahmen)
        self.lives_lbl = self.wert("Leben")
        self.len_lbl = self.wert("Länge")
        self.wave_lbl = self.wert("Stufe")
        for text, d, sp, ze in (("↑", 0, 1, 0), ("←", 3, 0, 1), ("↓", 2, 1, 1), ("→", 1, 2, 1)):
            self.tippknopf(text, lambda d=d: self.turn(d), sp, ze)
        self.funken = Funken()
        self.swipe: tuple[float, float] | None = None

    def beginne(self, spieler: Spieler) -> str | None:
        self.cfg = LEVELS[spieler.level]
        self.stage, self.points, self.lives, self.eaten, self.chain = 1, 0, 3, 0, 0
        self.walls = set(make_walls(spieler.word, spieler.level))
        self.wall_list = make_walls(spieler.word, spieler.level)
        self.rnd = kern.seeded("lichtschlange", spieler.word, spieler.level, "funken")
        self.grnd = kern.seeded("lichtschlange", spieler.word, spieler.level, "schatten")
        self.spark = self.lantern = -1
        self.funken.clear()
        self.reset_snake()
        self.place_spark()
        self._anzeigen()
        return None

    def reset_snake(self) -> None:
        """Schlange (Länge 3) in die Mitte, Schatten in die Ecken; kurze Pause."""
        self.snake = START[:]
        self.dir, self.turns, self.acc, self.grow, self.fright = 1, [], 0.0, 0, 0.0
        self.pops: list[dict] = []
        n = min(4, self.cfg["ghosts"] + self.stage - 1)
        self.ghosts = [
            {"i": CORNERS[k % 4], "d": -1, "acc": 0.0, "home": CORNERS[k % 4]} for k in range(n)
        ]
        self.mode, self.freeze = "ready", 1.3

    def free_cell(self, i: int) -> bool:
        return (
            i not in self.walls
            and i not in self.snake
            and i != self.spark
            and i != self.lantern
            and not any(g["i"] == i for g in self.ghosts)
        )

    def place_spark(self) -> None:
        """Nächster Funke an zufälliger freier Stelle (Zufallsfolge aus dem Codewort)."""
        self.spark = -1
        while True:
            i = kern.rand_int(self.rnd, N * N)
            if self.free_cell(i):
                break
        self.spark = i

    def place_lantern(self) -> None:
        while True:
            i = kern.rand_int(self.rnd, N * N)
            if self.free_cell(i):
                break
        self.lantern = i

    def schritt(self, dt: float) -> None:
        if self.zeit_abgelaufen():
            self.time_up = True
            self._end()
            return
        self.funken.update(dt)
        for pp in self.pops:
            pp["t"] -= dt
        self.pops = [pp for pp in self.pops if pp["t"] > 0]
        if self.mode != "play":
            self.freeze -= dt
            if self.freeze > 0:
                return
            if self.mode == "ready":
                self.mode = "play"
            elif self.mode == "dead":
                if not self.lives:
                    self._end()
                    return
                self.reset_snake()
            return
        self.fright = max(0.0, self.fright - dt)
        self.acc += dt * self.cfg["speed"] * (1 + 0.06 * (self.stage - 1))
        while self.acc >= 1 and self.mode == "play":
            self.acc -= 1
            self.move_snake()
        for g in self.ghosts:
            g["acc"] += (
                dt
                * self.cfg["gs"]
                * (0.6 if self.fright > 0 else 1)
                * (1 + 0.05 * (self.stage - 1))
            )
            while g["acc"] >= 1 and self.mode == "play":
                g["acc"] -= 1
                self.move_ghost(g)
        self._anzeigen()

    def move_snake(self) -> None:
        """Ein Feld weiter: vorgemerkte Abbiegung übernehmen (nie direkt zurück)."""
        while self.turns:
            d = self.turns.pop(0)
            if d != self.dir and d != (self.dir + 2) % 4:
                self.dir = d
                break
        head = step_to(self.snake[0], self.dir)
        tail_moves = self.grow == 0
        koerper = self.snake[:-1] if tail_moves else self.snake
        if head in self.walls or head in koerper:
            self.die()
            return
        g = next((x for x in self.ghosts if x["i"] == head), None)
        if g and not self.eat_ghost(g):
            self.die()
            return
        self.snake.insert(0, head)
        if self.grow > 0:
            self.grow -= 1
        else:
            self.snake.pop()
        if head == self.spark:
            self.eaten += 1
            self.grow += 1
            gain = SPARK_POINTS + len(self.snake)
            self.points += gain
            self.funken.burst(*xy(head), self.cc["lamp"], 14, 90)
            self.pops.append({"i": head, "text": f"+{gain}", "t": 0.8})
            ton.play("pop", 0.9 + 0.02 * min(len(self.snake), 40))
            if self.eaten % LANTERN_EVERY == 0 and self.lantern < 0:
                self.place_lantern()
            if self.eaten % PER_STAGE == 0:
                self.next_stage()
            self.place_spark()
        if head == self.lantern:
            self.lantern = -1
            self.fright = FRIGHT
            self.chain = 0
            for gg in self.ghosts:
                gg["d"] = (gg["d"] + 2) % 4 if gg["d"] >= 0 else -1
            self.points += LANTERN_POINTS
            ton.play("level")

    def next_stage(self) -> None:
        """Neue Stufe: schneller und ein Schatten mehr (höchstens 4)."""
        self.stage += 1
        if len(self.ghosts) < 4:
            h = CORNERS[len(self.ghosts)]
            self.ghosts.append({"i": h, "d": -1, "acc": 0.0, "home": h})
        ton.play("whoosh", 0.8)
        self.pops.append({"i": self.snake[0], "text": f"Stufe {self.stage}", "t": 1.2})

    def eat_ghost(self, g: dict) -> bool:
        """Auf der Flucht wird der Schatten gefressen (zurück in seine Ecke), sonst nicht."""
        if self.fright <= 0:
            return False
        gain = EAT_POINTS * (1 << min(self.chain, 3))
        self.chain += 1
        self.points += gain
        self.funken.burst(*xy(g["i"]), self.cc["p5"], 20, 120)
        self.pops.append({"i": g["i"], "text": f"+{gain}", "t": 1})
        ton.play("coin", 1 + 0.15 * self.chain)
        g["i"], g["d"], g["acc"] = g["home"], -1, -2.0  # kurz in der Ecke warten
        return True

    def move_ghost(self, g: dict) -> None:
        """An jeder Kreuzung mit Wahrscheinlichkeit chase Richtung Kopf (auf der Flucht weg)."""
        opts = [
            d for d in range(4) if step_to(g["i"], d) not in self.walls and d != (g["d"] + 2) % 4
        ]
        if not opts:
            opts = [d for d in range(4) if step_to(g["i"], d) not in self.walls]
        if not opts:
            return
        hx, hy = self.snake[0] % N, self.snake[0] // N
        sign = -1 if self.fright > 0 else 1

        def dist(d: int) -> float:
            j = step_to(g["i"], d)
            return sign * math.hypot(j % N - hx, j // N - hy)

        if self.grnd() < (0.75 if self.fright > 0 else self.cfg["chase"]):
            best = opts[0]
            for d in opts[1:]:
                if dist(d) < dist(best):
                    best = d
            g["d"] = best
        else:
            g["d"] = opts[kern.rand_int(self.grnd, len(opts))]
        g["i"] = step_to(g["i"], g["d"])
        if g["i"] in self.snake:
            k = self.snake.index(g["i"])
            if k == 0:
                if not self.eat_ghost(g):
                    self.die()
            elif self.fright <= 0:
                self.bite(k)

    def bite(self, k: int) -> None:
        """Alles ab Glied k fällt ab (mindestens der Kopf und zwei Glieder bleiben)."""
        cut = max(3, k)
        if cut >= len(self.snake):
            return
        for i in self.snake[cut:]:
            self.funken.burst(*xy(i), self.cc["accent"], 3, 40, 0.4)
        self.snake = self.snake[:cut]
        self.grow = 0
        ton.play("bad")

    def die(self) -> None:
        """Leben verloren: Funkenregen, kurze Pause, dann neu aufstellen."""
        self.lives -= 1
        for i in self.snake:
            self.funken.burst(*xy(i), self.cc["warn"], 3, 70, 0.7)
        ton.play("boom")
        self.blitz()
        self.mode, self.freeze = "dead", 1.4

    def _anzeigen(self) -> None:
        self.punkte(self.points)
        self.lives_lbl.setText(str(self.lives))
        self.len_lbl.setText(str(len(self.snake)))
        self.wave_lbl.setText(str(self.stage))

    # -- Zeichnen ------------------------------------------------------------------------------
    def malen(self, p: QPainter) -> None:
        c, t = self.cc, self.t
        bg = QRadialGradient(QPointF(VW / 2, VW / 2), VW * 0.75)
        bg.setColorAt(0, QColor("#1a1c3a"))
        bg.setColorAt(1, QColor("#0a0b1c"))
        rechteck(p, 0, 0, VW, VW, QBrush(bg))
        raster = QPainterPath()
        for k in range(1, N):
            raster.moveTo(k * CS, 0)
            raster.lineTo(k * CS, VW)
            raster.moveTo(0, k * CS)
            raster.lineTo(VW, k * CS)
        p.strokePath(raster, QPen(QColor(140, 150, 255, 18), 1))
        for i in self.wall_list:
            x, y = xy(i)
            grad_rect(p, x - CS / 2 + 1, y - CS / 2 + 1, CS - 2, CS - 2, "#4a4f8a", 4)
        if self.spark >= 0:  # Funke: pulsierender Stern
            x, y = xy(self.spark)
            k = 1 + 0.15 * math.sin(t * 8)
            halo(p, x, y, CS * 1.1 * k, c["lamp"], 0.7)
            p.save()
            p.translate(x, y)
            p.rotate(math.degrees(t * 2))
            pts = []
            for n in range(8):
                a = n * math.pi / 4
                r = CS * 0.14 if n % 2 else CS * 0.36 * k
                pts.append((math.cos(a) * r, math.sin(a) * r))
            flaeche(p, pts, "#fff6c0")
            p.restore()
        if self.lantern >= 0:
            x, y = xy(self.lantern)
            halo(p, x, y, CS * 1.4, c["warn"], 0.7)
            grad_rect(p, x - CS * 0.22, y - CS * 0.3, CS * 0.44, CS * 0.6, c["lamp"], 3)
            orb(p, x, y, CS * 0.12, c["warn"])
        for g in self.ghosts:
            self._schatten(p, g)
        self.funken.draw(p)
        if self.mode != "dead" or math.floor(t * 8) % 2:
            self._schlange(p)
        for pp in self.pops:
            x, y = xy(pp["i"])
            p.setOpacity(min(1, pp["t"] * 2))
            text_mitte(p, pp["text"], x, y - (1 - pp["t"]) * 26, 13, c["lamp"], 800)
        p.setOpacity(1)
        msg = {
            "ready": "Weiter geht's" if self.stage > 1 else "Los geht's",
            "dead": "Autsch!" if self.lives else "Spiel vorbei",
        }.get(self.mode)
        if msg:
            banner(p, msg, VW / 2, VW * 0.3, 18, c)

    def _schlange(self, p: QPainter) -> None:
        """Glieder als leuchtende Kugeln mit Farbverlauf vom Kopf zum Schwanz; Kopf mit Augen."""
        c = self.cc
        n = len(self.snake)
        pos = [xy(i) for i in self.snake]
        halo_pen = QPen(shade(c["accent"], 0, 0.25), CS * 0.9)
        pen = QPen(shade(c["accent"], -0.1, 0.9), CS * 0.62)
        weg = QPainterPath(QPointF(*pos[0]))
        for x, y in pos[1:]:
            weg.lineTo(x, y)
        for q in (halo_pen, pen):
            q.setCapStyle(Qt.PenCapStyle.RoundCap)
            q.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            p.strokePath(weg, q)
        for k in range(n - 1, -1, -1):
            x, y = pos[k]
            f = k / max(1, n - 1)
            if k:
                orb(p, x, y, CS * (0.36 - 0.1 * f), c["accent"] if f < 0.5 else c["p5"])
            else:
                kopf = shade(c["accent"], 0.2)
                orb(p, x, y, CS * 0.46, kopf.name())
        hx, hy = pos[0]
        dx, dy = DIRS[self.dir]
        for s in (-1, 1):
            ex = hx + dx * CS * 0.12 + dy * s * CS * 0.18
            ey = hy + dy * CS * 0.12 - dx * s * CS * 0.18
            kreis(p, ex, ey, CS * 0.12, "#fff")
            kreis(p, ex + dx * CS * 0.05, ey + dy * CS * 0.05, CS * 0.06, "#111")

    def _schatten(self, p: QPainter, g: dict) -> None:
        """Dunkle Tropfenform mit roten Augen; auf der Flucht blau und blinkend."""
        c, t = self.cc, self.t
        if g["acc"] < 0 and math.floor(t * 6) % 2:
            return  # wartet nach dem Gefressenwerden blinkend in der Ecke
        x, y = xy(g["i"])
        scared = self.fright > 0
        if scared:
            col = "#e8f0ff" if self.fright < 1.5 and math.floor(t * 6) % 2 else c["p1"]
        else:
            col = c["p6"]
        halo(p, x, y, CS * 0.9, col, 0.45)
        body = QLinearGradient(x, y - CS * 0.4, x, y + CS * 0.4)
        body.setColorAt(0, shade(col, 0.2))
        body.setColorAt(1, QColor("#140a20"))
        r = CS * 0.38
        weg = QPainterPath(QPointF(x - r, y - CS * 0.05))
        weg.arcTo(x - r, y - CS * 0.05 - r, 2 * r, 2 * r, 180, -180)
        for k in range(5):
            weg.lineTo(
                x + r - k * CS * 0.76 / 4,
                y + r - (CS * 0.12 if k % 2 else 0) + math.sin(t * 10 + k) * 1.5,
            )
        weg.closeSubpath()
        p.fillPath(weg, QBrush(body))
        for s in (-1, 1):
            kreis(p, x + s * CS * 0.13, y - CS * 0.08, CS * 0.07, "#fff" if scared else "#ffdd55")

    # -- Steuerung -----------------------------------------------------------------------------
    def turn(self, d: int) -> None:
        """Abbiegung vormerken (bis zu zwei, für schnelle Haken)."""
        if self.playing and len(self.turns) < 2 and (not self.turns or self.turns[-1] != d):
            self.turns.append(d)
            ton.play("tick", 0.7)

    def taste(self, ev: QKeyEvent) -> bool:
        d = TASTEN_RICHTUNG.get(Qt.Key(ev.key()))
        if d is None:
            return False
        self.turn(d)
        return True

    def zeiger_runter(self, x: float, y: float) -> None:
        self.swipe = (x, y)

    def zeiger_bewegt(self, x: float, y: float, gedrueckt: bool) -> None:
        if not self.swipe or not gedrueckt:
            return
        dx, dy = x - self.swipe[0], y - self.swipe[1]
        if math.hypot(dx, dy) < 18:
            return
        if abs(dx) > abs(dy):
            self.turn(1 if dx > 0 else 3)
        else:
            self.turn(2 if dy > 0 else 0)
        self.swipe = (x, y)

    def zeiger_hoch(self, x: float, y: float) -> None:
        self.swipe = None

    def _end(self) -> None:
        if not self.playing:
            return
        e = self.eaten
        self.ende(
            ("Zeit abgelaufen – " if self.time_up else "Spiel vorbei – ") + f"{self.points} Punkte",
            f"{e} {'Funke' if e == 1 else 'Funken'} gefressen, bis Stufe {self.stage}. "
            "Deine Ergebniszeile:",
            self.points,
            "Stufe",
            self.stage,
            delay=1000,
        )
