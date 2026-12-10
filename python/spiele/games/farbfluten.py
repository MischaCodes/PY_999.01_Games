"""Farbfluten – das Feld in eine Farbe fluten (Python-Fassung von src/games/farbfluten.html)."""

from __future__ import annotations

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QHBoxLayout, QLabel, QWidget

from spiele import kern
from spiele.bausteine import Leinwand, Raetsel, knopf, leeren
from spiele.rahmen import Spieler, loesung
from spiele.ton import ton

# ===== Logik =====
LEVELS = {1: (10, 4), 2: (12, 5), 3: (14, 6), 4: (16, 6), 5: (18, 6)}  # n, Farben
COLOR_NAMES = ["Blau", "Orange", "Grün", "Gelb", "Lila", "Rot"]


def region(b: list[int], n: int) -> set[int]:
    """Die eigene Fläche: alle Felder gleicher Farbe, die mit links oben verbunden sind."""
    col, seen, q = b[0], {0}, [0]
    while q:
        i = q.pop()
        r, c = divmod(i, n)
        for dr, dc in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            rr, cc = r + dr, c + dc
            j = rr * n + cc
            if 0 <= rr < n and 0 <= cc < n and j not in seen and b[j] == col:
                seen.add(j)
                q.append(j)
    return seen


def flood(b: list[int], n: int, color: int) -> None:
    for i in region(b, n):
        b[i] = color


def greedy_moves(board: list[int], n: int, k: int) -> list[int]:
    """Computerstrategie: immer die Farbe, die die eigene Fläche am stärksten vergrößert."""
    b, steps = board[:], []
    while len(region(b, n)) < n * n:
        best, best_size = -1, -1
        for c in range(k):
            if c == b[0]:
                continue
            t = b[:]
            flood(t, n, c)
            s = len(region(t, n))
            if s > best_size:
                best, best_size = c, s
        flood(b, n, best)
        steps.append(best)
    return steps


def generate(word: str, level: int) -> dict:
    n, k = LEVELS[level]
    rnd = kern.seeded("farbfluten", word, level)
    board = [kern.rand_int(rnd, k) for _ in range(n * n)]
    way = greedy_moves(board, n, k)
    return {"n": n, "k": k, "board": board, "way": way, "ref": len(way)}


# Ergebniszeile: Stärke | Limit | fertig bzw. x % geflutet | n Züge | Zeit
def _parse(f: list[str]) -> kern.Record | None:
    if len(f) != 5:
        return None
    level, limit = kern.parse_level(f[0], 5), kern.parse_limit(f[1])
    moves, tenths = kern.parse_count(f[3], "Züge"), kern.parse_tenths(f[4])
    pct = 100 if f[2] == "fertig" else kern.parse_count(f[2], "% geflutet")
    if not level or limit is None or pct is None or moves is None or tenths is None:
        return None
    return {
        "level": level,
        "limit": limit,
        "solved": f[2] == "fertig",
        "pct": pct,
        "moves": moves,
        "tenths": tenths,
    }


SPEC = kern.Spec(
    id="farbfluten",
    levels=5,
    parse=_parse,
    group=lambda r: f"{kern.level_text(r['level'])} · {kern.limit_text(r['limit'])}",
    sort_key=lambda r: (not r["solved"], -r["pct"], r["moves"], r["tenths"]),
    columns=["Ergebnis", "Züge", "Zeit"],
    cells=lambda r: [
        "fertig" if r["solved"] else f"{r['pct']} %",
        str(r["moves"]),
        kern.fmt_tenths(r["tenths"]),
    ],
)


# ===== Oberfläche =====
class Feld(Raetsel):
    def __init__(self, rahmen) -> None:
        super().__init__(rahmen)
        self.puz: dict = {}
        self.board: list[int] = []
        self.flaeche = Leinwand(self._male, self._klick, mindest=(420, 420), seitenverhaeltnis=1)
        self.body.addWidget(self.flaeche, 1)
        self.farben = QHBoxLayout()
        self.body.addLayout(self.farben)

    def _col(self, c: int) -> str:
        return self.c[f"p{c + 1}"]

    def _male(self, p: QPainter, w: float, h: float) -> None:
        if not self.puz:
            return
        n = self.puz["n"]
        size = min(w, h)
        cell = size / n
        ox, oy = (w - size) / 2, (h - size) / 2
        own = region(self.board, n)
        p.setPen(Qt.PenStyle.NoPen)
        for i, v in enumerate(self.board):
            p.setBrush(QColor(self._col(v)))
            p.drawRect(QRectF(ox + (i % n) * cell, oy + (i // n) * cell, cell + 0.5, cell + 0.5))
        p.setPen(QPen(QColor(self.c["ink"]), 2))
        p.setBrush(Qt.BrushStyle.NoBrush)
        for i in own:  # eigene Fläche umranden (nur Außenkanten)
            r, c = divmod(i, n)
            x, y = ox + c * cell, oy + r * cell
            if r == 0 or i - n not in own:
                p.drawLine(int(x), int(y), int(x + cell), int(y))
            if r == n - 1 or i + n not in own:
                p.drawLine(int(x), int(y + cell), int(x + cell), int(y + cell))
            if c == 0 or i - 1 not in own:
                p.drawLine(int(x), int(y), int(x), int(y + cell))
            if c == n - 1 or i + 1 not in own:
                p.drawLine(int(x + cell), int(y), int(x + cell), int(y + cell))

    def start(self, spieler: Spieler) -> str | None:
        self.spieler = spieler
        self.puz = generate(spieler.word, spieler.level)
        self.board = self.puz["board"][:]
        self.moves = 0
        leeren(self.farben)
        self.farben.addStretch(1)
        self.knoepfe = []
        for c in range(self.puz["k"]):
            b = knopf("", lambda c=c: self._pick(c), size=48)
            self.farben.addWidget(b)
            self.knoepfe.append(b)
        self.farben.addStretch(1)
        self.playing = True
        self._draw()
        self.starte_uhr(spieler.limit, lambda: self._end(False))
        return None

    def _draw(self) -> None:
        for c, b in enumerate(self.knoepfe):
            cur = c == self.board[0]
            b.setEnabled(not cur)
            rand = self.c["ink"] if cur else "transparent"
            b.setStyleSheet(
                f"QPushButton {{ background: {self._col(c)}; border-radius: 24px;"
                f" border: 3px solid {rand}; }}"
            )
        self.standard_meta(f"Züge: {self.moves} · Computer: {self.puz['ref']}")
        self.flaeche.update()

    def _klick(self, x: float, y: float) -> None:
        n, w, h = self.puz.get("n", 0), self.flaeche.width(), self.flaeche.height()
        if not n:
            return
        size = min(w, h)
        col, row = int((x - (w - size) / 2) // (size / n)), int((y - (h - size) / 2) // (size / n))
        if 0 <= col < n and 0 <= row < n:
            self._pick(self.board[row * n + col])

    def _pick(self, c: int) -> None:
        if not self.playing or c == self.board[0]:
            return
        flood(self.board, self.puz["n"], c)
        self.moves += 1
        ton.play("whoosh", 1.4)
        self._draw()
        if len(region(self.board, self.puz["n"])) == len(self.board):
            self._end(True)

    def _end(self, solved: bool) -> None:
        if not self.playing:
            return
        self.playing = False
        t, p, puz = self.stop_uhr(), self.spieler, self.puz
        pct = 100 * len(region(self.board, puz["n"])) // len(self.board)
        steps = QWidget()
        steps.setObjectName("flach")
        lay = QHBoxLayout(steps)
        lay.setSpacing(3)
        for c in puz["way"]:
            s = QLabel()
            s.setFixedSize(22, 22)
            s.setToolTip(COLOR_NAMES[c])
            s.setStyleSheet(f"background: {self._col(c)}; border-radius: 5px;")
            lay.addWidget(s)
        lay.addStretch(1)
        self.rahmen.finish(
            title=f"Geschafft in {self.moves} Zügen!" if solved else "Zeit abgelaufen",
            ok=solved,
            text=(
                f"Zeit {kern.fmt_tenths(t)}, der Computer braucht {puz['ref']} Züge. "
                if solved
                else f"{pct} % geflutet. "
            )
            + "Deine Ergebniszeile:",
            fields=[
                kern.level_text(p.level),
                kern.limit_text(p.limit),
                "fertig" if solved else f"{pct} % geflutet",
                f"{self.moves} Züge",
                kern.fmt_tenths(t),
            ],
            extra=loesung(
                "Lösungsweg des Computers",
                f"{puz['ref']} Züge, der Reihe nach diese Farben wählen:",
                steps,
            ),
            delay=900 if solved else 400,
        )
