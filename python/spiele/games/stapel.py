"""Schuttabbau – fallende Steine zu vollen Reihen stapeln, Schutt von unten abräumen
(Python-Fassung von src/games/stapel.html)."""

from __future__ import annotations

import math
from collections.abc import Callable

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QKeyEvent, QLinearGradient, QPainter, QPen

from spiele import kern
from spiele.bausteine import Leinwand
from spiele.leinwand import EchtzeitFeld, kreis, linie, rechteck, score_spec, shade
from spiele.rahmen import Spieler
from spiele.ton import ton

# ===== Logik =====
# Schacht W×H Felder; Zellwerte: 0 = leer, 1–10 = Steinfarbe, RUBBLE = Schutt.
W, H, RUBBLE, START_RUBBLE = 10, 16, 99, 2
LEVEL_SEC = {1: 60, 2: 40, 3: 20, 4: 15, 5: 10}  # Sekunden je Level, nach Spielstärke
LINE_POINTS, RUBBLE_BONUS = [0, 100, 250, 450, 700], 50
# Steine als Felder (Zeile, Spalte) in einem s×s-Quadrat; s ist auch die Drehgröße
PIECES = [
    {"s": 2, "cells": [[0, 0], [0, 1]]},
    {"s": 3, "cells": [[1, 0], [1, 1], [1, 2]]},
    {"s": 2, "cells": [[0, 0], [1, 0], [1, 1]]},
    {"s": 4, "cells": [[1, 0], [1, 1], [1, 2], [1, 3]]},
    {"s": 2, "cells": [[0, 0], [0, 1], [1, 0], [1, 1]]},
    {"s": 3, "cells": [[0, 1], [1, 0], [1, 1], [1, 2]]},
    {"s": 3, "cells": [[0, 1], [0, 2], [1, 0], [1, 1]]},
    {"s": 3, "cells": [[0, 0], [0, 1], [1, 1], [1, 2]]},
    {"s": 3, "cells": [[0, 2], [1, 0], [1, 1], [1, 2]]},
    {"s": 3, "cells": [[0, 0], [1, 0], [1, 1], [1, 2]]},
]


def level_for(ms: float, strength: int) -> int:
    """Level nach vergangener Spielzeit."""
    return 1 + math.floor(ms / (LEVEL_SEC[strength] * 1000))


def fall_ms(level: int) -> int:
    """Zeit je Fallschritt: mit jedem Level 15 % kürzer, mindestens 90 ms."""
    return max(90, kern.js_round(800 * 0.85 ** (level - 1)))


class Spiel:
    """Steinfolge und Schuttreihen aus zwei getrennten Zufallsquellen (makeGame in JS):
    der n-te Stein und die n-te Schuttreihe sind für alle gleich, egal wie gespielt wird."""

    def __init__(self, word: str) -> None:
        self.r_piece = kern.seeded("stapel", word, "steine")
        self.r_rubble = kern.seeded("stapel", word, "schutt")
        self.bag: list[int] = []
        self.prev_holes: list[int] = []
        self.grid = [[0] * W for _ in range(H)]
        for r in range(H - 1, H - START_RUBBLE - 1, -1):
            self.grid[r] = self.rubble_row()

    def next_piece(self) -> int:
        """„Beutel“: alle 10 Steine gemischt, dann der Reihe nach."""
        if not self.bag:
            self.bag = kern.shuffle(list(range(len(PIECES))), self.r_piece)
        return self.bag.pop()

    def rubble_row(self) -> list[int]:
        """Schuttreihe mit 1–2 Lücken, nicht genau unter den Lücken der vorigen Reihe."""
        g = 1 + kern.rand_int(self.r_rubble, 2)
        while True:
            holes: dict[int, None] = {}
            while len(holes) < g:
                holes[kern.rand_int(self.r_rubble, W)] = None
            if not all(c in self.prev_holes for c in holes):
                break
        self.prev_holes = list(holes)
        return [0 if c in holes else RUBBLE for c in range(W)]


def rotate_cells(cells: list[list[int]], s: int) -> list[list[int]]:
    """Um 90° im Uhrzeigersinn drehen (innerhalb des s×s-Quadrats)."""
    return [[c, s - 1 - r] for r, c in cells]


def fits(grid: list[list[int]], cells: list[list[int]], row: int, col: int) -> bool:
    """Passt der Stein an (row, col)? Oberhalb des Schachts (y < 0) ist erlaubt."""
    for r, c in cells:
        y, x = row + r, col + c
        if x < 0 or x >= W or y >= H:
            return False
        if y >= 0 and grid[y][x]:
            return False
    return True


def clear_rows(grid: list[list[int]]) -> tuple[int, int]:
    """Volle Reihen entfernen; liefert (Anzahl Reihen, davon Schuttreihen)."""
    n = rubble = 0
    r = H - 1
    while r >= 0:
        if all(grid[r]):
            if RUBBLE in grid[r]:
                rubble += 1
            del grid[r]
            grid.insert(0, [0] * W)
            n += 1
        else:
            r -= 1
    return n, rubble


def push_row(grid: list[list[int]], row: list[int]) -> bool:
    """Neue Reihe von unten einschieben; False, wenn dadurch oben etwas herausfällt."""
    lost = any(grid[0])
    grid.pop(0)
    grid.append(row)
    return not lost


def score_for(n: int, rubble: int, level: int) -> int:
    """Grundwert für 1–4 Reihen auf einmal plus Schuttbonus, mal Level."""
    return (LINE_POINTS[n] + rubble * RUBBLE_BONUS) * level


SPEC = score_spec("stapel", "Level")

# Zusatzfarben (hell, dunkel): Schutt, Markierung, Steinfarben 7–10
EXTRA = {
    "rubble": ("#8a8478", "#6b665e"),
    "mark": ("#f4f1ea", "#15181c"),
    "p7": ("#16808a", "#48c0ca"),
    "p8": ("#a0522d", "#d08a5c"),
    "p9": ("#4a5fc1", "#8193f0"),
    "p10": ("#6b8e23", "#a3c45a"),
}
CS = 24  # Feldgröße in Einheiten


def block(p: QPainter, x: float, y: float, cs: float, color: str, alpha: float) -> None:
    """Feld als glasierter Stein; mit alpha < 0,5 nur als Landeschatten."""
    p.setOpacity(alpha)
    g = max(1, cs * 0.06)
    px, py, s = x * cs + g, y * cs + g, cs - 2 * g
    grad = QLinearGradient(px, py, px + s, py + s)
    grad.setColorAt(0, shade(color, 0.35))
    grad.setColorAt(0.5, QColor(color))
    grad.setColorAt(1, shade(color, -0.3))
    rechteck(p, px, py, s, s, QBrush(grad), cs * 0.18)
    if alpha > 0.5:
        lw = max(1, cs * 0.06)
        linie(p, [(px + s * 0.2, py + lw), (px + s * 0.8, py + lw)], QColor(255, 255, 255, 115), lw)
        kreis(p, px + s * 0.28, py + s * 0.3, s * 0.1, QColor(255, 255, 255, 89))
    else:
        p.setOpacity(0.6)
        p.setPen(QPen(QColor(color), max(1, cs * 0.05)))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(QRectF(px, py, s, s), cs * 0.18, cs * 0.18)
    p.setOpacity(1)


# ===== Oberfläche =====
class Feld(EchtzeitFeld):
    VW, VH = W * CS, H * CS
    BREITE = 300

    def __init__(self, rahmen) -> None:
        super().__init__(rahmen)
        vorschau = Leinwand(self._vorschau, mindest=(76, 76))
        vorschau.setMaximumSize(76, 76)
        platzhalter = self.wert("Nächster", "")  # Wert-Label weicht der Vorschau
        platzhalter.hide()
        self.werte.addWidget(vorschau, 1, 0, Qt.AlignmentFlag.AlignHCenter)
        self.vorschau = vorschau
        self.level_lbl = self.wert("Level", "1")
        self.lines_lbl = self.wert("Reihen")
        aktionen: list[tuple[str, Callable[[], None], bool]] = [
            ("←", lambda: self.move(-1), True),
            ("↻", self.rotate, False),
            ("→", lambda: self.move(1), True),
            ("↓", self.down, True),
            ("⤓", self.drop, False),
        ]
        for k, (text, fn, wiederholen) in enumerate(aktionen):
            b = self.tippknopf(text, fn, k)
            if wiederholen:  # gedrückt halten wiederholt Schieben und Schnellfall
                b.setAutoRepeat(True)
                b.setAutoRepeatDelay(220)
                b.setAutoRepeatInterval(70)

    def farbe(self, name: str) -> str:
        if name in EXTRA:
            return EXTRA[name][1 if self.c.get("dunkel") else 0]
        return self.c[name]

    def hintergrund(self, p: QPainter, rect: QRectF) -> None:
        p.fillRect(rect, QColor(self.c["well"]))

    def beginne(self, spieler: Spieler) -> str | None:
        self.strength = spieler.level
        self.game = Spiel(spieler.word)
        self.grid = self.game.grid
        self.points = self.lines = 0
        self.level = 1
        self.next_k = self.game.next_piece()
        self.cur: dict | None = None
        self.last_fall = 0.0
        self.spawn()
        self._anzeigen()
        return None

    def jetzt(self) -> float:
        return float(self._uhr.elapsed()) if self.playing else 0.0

    def spawn(self) -> None:
        """Nächsten Stein oben in die Mitte setzen; passt er nicht, ist das Spiel vorbei."""
        k = self.next_k
        pc = PIECES[k]
        self.next_k = self.game.next_piece()
        self.cur = {
            "k": k,
            "s": pc["s"],
            "cells": pc["cells"],
            "row": -1,
            "col": (W - pc["s"]) // 2,
        }
        self.vorschau.update()
        if not fits(self.grid, self.cur["cells"], self.cur["row"], self.cur["col"]):
            self._end()

    def move(self, dc: int) -> None:
        cur = self.cur
        if self.playing and cur and fits(self.grid, cur["cells"], cur["row"], cur["col"] + dc):
            cur["col"] += dc
            ton.play("tick", 0.6)

    def rotate(self) -> None:
        """Drehen; stößt der Stein an, wird er bis zu 2 Felder seitlich versetzt."""
        cur = self.cur
        if not self.playing or not cur:
            return
        rc = rotate_cells(cur["cells"], cur["s"])
        for dc in (0, -1, 1, -2, 2):
            if fits(self.grid, rc, cur["row"], cur["col"] + dc):
                cur["cells"] = rc
                cur["col"] += dc
                ton.play("tap")
                return

    def fall(self) -> None:
        cur = self.cur
        if not self.playing or not cur:
            return
        if fits(self.grid, cur["cells"], cur["row"] + 1, cur["col"]):
            cur["row"] += 1
            return
        self.lock()

    def down(self) -> None:
        self.fall()
        self.last_fall = self.jetzt()

    def drop(self) -> None:
        cur = self.cur
        if not self.playing or not cur:
            return
        while fits(self.grid, cur["cells"], cur["row"] + 1, cur["col"]):
            cur["row"] += 1
        ton.play("whoosh", 1.5)
        self.lock()

    def lock(self) -> None:
        """Stein ins Gitter übernehmen, volle Reihen abräumen, nächsten Stein holen."""
        cur = self.cur
        for r, c in cur["cells"]:
            y = cur["row"] + r
            if y < 0:
                self._end()
                return
            self.grid[y][cur["col"] + c] = cur["k"] + 1
        self.cur = None
        ton.play("thud")
        n, rubble = clear_rows(self.grid)
        if n:
            self.points += score_for(n, rubble, self.level)
            self.lines += n
            ton.play("level" if n >= 3 else "good", 1 + 0.1 * (n - 1))
            self.blitz("ok")
        self.last_fall = self.jetzt()
        self.spawn()
        self._anzeigen()

    def schritt(self, dt: float) -> None:
        if self.zeit_abgelaufen():
            self.time_up = True
            self._end()
            return
        now = self.jetzt()
        # Pro neuem Level eine Schuttreihe von unten; der fallende Stein weicht nach oben aus
        nl = level_for(now, self.strength)
        while self.level < nl:
            self.level += 1
            ton.play("whoosh", 0.6)
            if not push_row(self.grid, self.game.rubble_row()):
                self._end()
                return
            cur = self.cur
            while cur and not fits(self.grid, cur["cells"], cur["row"], cur["col"]):
                cur["row"] -= 1
                if cur["row"] < -cur["s"]:
                    self._end()
                    return
            self._anzeigen()
        if now - self.last_fall >= fall_ms(self.level):
            self.last_fall = now
            self.fall()

    def _anzeigen(self) -> None:
        self.punkte(self.points)
        self.level_lbl.setText(str(self.level))
        self.lines_lbl.setText(str(self.lines))

    def malen(self, p: QPainter) -> None:
        line = QColor(self.c["line"])
        line.setAlphaF(0.5)
        for c in range(1, W):
            linie(p, [(c * CS, 0), (c * CS, H * CS)], line)
        for r in range(1, H):
            linie(p, [(0, r * CS), (W * CS, r * CS)], line)
        for r in range(H):
            for c in range(W):
                v = self.grid[r][c]
                if v == RUBBLE:
                    block(p, c, r, CS, self.farbe("rubble"), 1)
                    p.setOpacity(0.55)
                    rechteck(
                        p,
                        c * CS + CS * 0.38,
                        r * CS + CS * 0.38,
                        CS * 0.24,
                        CS * 0.24,
                        self.farbe("mark"),
                    )
                    p.setOpacity(1)
                elif v:
                    block(p, c, r, CS, self.farbe(f"p{v}"), 1)
        cur = self.cur
        if cur:
            col = self.farbe(f"p{cur['k'] + 1}")
            gr = cur["row"]
            while fits(self.grid, cur["cells"], gr + 1, cur["col"]):
                gr += 1
            for r, c in cur["cells"]:
                if gr + r >= 0:
                    block(p, cur["col"] + c, gr + r, CS, col, 0.22)
            for r, c in cur["cells"]:
                if cur["row"] + r >= 0:
                    block(p, cur["col"] + c, cur["row"] + r, CS, col, 1)

    def _vorschau(self, p: QPainter, w: float, h: float) -> None:
        p.setPen(QPen(QColor(self.c["line"]), 1))
        p.setBrush(QColor(self.c["well"]))
        p.drawRoundedRect(QRectF(0.5, 0.5, w - 1, h - 1), 8, 8)
        if not self.playing and not getattr(self, "game", None):
            return
        np = PIECES[self.next_k]
        ncs = w / 5
        rs = [r for r, _ in np["cells"]]
        cl = [c for _, c in np["cells"]]
        hh, ww = max(rs) - min(rs) + 1, max(cl) - min(cl) + 1
        ox, oy = (5 - ww) / 2 - min(cl), (5 - hh) / 2 - min(rs)
        for r, c in np["cells"]:
            block(p, c + ox, r + oy, ncs, self.farbe(f"p{self.next_k + 1}"), 1)

    def taste(self, ev: QKeyEvent) -> bool:
        if not self.playing:
            return False
        key = Qt.Key(ev.key())
        aktion = {
            Qt.Key.Key_Left: lambda: self.move(-1),
            Qt.Key.Key_Right: lambda: self.move(1),
            Qt.Key.Key_Up: self.rotate,
            Qt.Key.Key_Down: self.down,
            Qt.Key.Key_Space: self.drop,
        }.get(key)
        if not aktion:
            return False
        if key == Qt.Key.Key_Space and ev.isAutoRepeat():
            return True
        aktion()
        return True

    def _end(self) -> None:
        if not self.playing:
            return
        n = self.lines
        self.ende(
            ("Zeit abgelaufen – " if self.time_up else "Spiel vorbei – ") + f"{self.points} Punkte",
            f"Level {self.level}, {n} {'Reihe' if n == 1 else 'Reihen'} abgeräumt. "
            "Deine Ergebniszeile:",
            self.points,
            "Level",
            self.level,
            delay=1200,
        )
