"""Lichterfeld – ein Schalt-Rätsel (Python-Fassung von src/games/lichter.html).

Ein Tipp schaltet ein Feld und seine vier Nachbarn um; Ziel: alle Lichter aus.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from spiele import kern
from spiele.rahmen import Spieler, Spielfeld, SpielFenster, Uhr, button, label, loesung, panel
from spiele.ton import ton

# ===== Logik =====
# Spielstärke → Kantenlänge n und Zahl k der Schaltungen beim Erzeugen.
LEVELS = {1: (4, 4), 2: (5, 7), 3: (6, 10), 4: (7, 13), 5: (8, 16)}


def press(board: list[int], n: int, i: int) -> None:
    """Feld i drücken: es selbst und seine 4 Nachbarn wechseln zwischen an (1) und aus (0)."""
    r, c = divmod(i, n)
    for dr, dc in ((0, 0), (1, 0), (-1, 0), (0, 1), (0, -1)):
        rr, cc = r + dr, c + dc
        if 0 <= rr < n and 0 <= cc < n:
            board[rr * n + cc] ^= 1


def generate(word: str, level: int) -> tuple[int, list[int]]:
    """Vom dunklen Feld aus k verschiedene Felder schalten – so ist das Rätsel sicher lösbar.
    Liefert (n, Startfeld)."""
    n, k = LEVELS[level]
    rnd = kern.seeded("lichter", word, level)
    while True:  # wiederholen, falls sich alles aufhebt
        board = [0] * (n * n)
        for i in kern.shuffle(list(range(n * n)), rnd)[:k]:
            press(board, n, i)
        if any(board):
            return n, board


def solutions(board: list[int], n: int) -> list[list[int]]:
    """Alle Lösungen: erste Reihe frei wählen (2^n Möglichkeiten), jede weitere Reihe löscht
    die Lichter der Reihe darüber. Kürzeste zuerst."""
    out = []
    for m in range(1 << n):
        b, taps = board[:], []

        def tap(i: int, b: list[int] = b, taps: list[int] = taps) -> None:
            press(b, n, i)
            taps.append(i)

        for c in range(n):
            if m & (1 << c):
                tap(c)
        for r in range(1, n):
            for c in range(n):
                if b[(r - 1) * n + c]:
                    tap(r * n + c)
        if not any(b):
            out.append(taps)
    return sorted(out, key=len)  # stabil wie Array.sort in JS


# Ergebniszeile: Stärke | Limit | gelöst/nicht gelöst | n Schaltungen | n Rücksetzer
def _parse(f: list[str]) -> kern.Record | None:
    if len(f) != 5:
        return None
    level, limit, s = kern.parse_level(f[0], 5), kern.parse_limit(f[1]), kern.parse_solved(f[2])
    moves, backs = kern.parse_count(f[3], "Schaltungen"), kern.parse_count(f[4], "Rücksetzer")
    if not level or limit is None or s is None or moves is None or backs is None:
        return None
    return {
        "level": level,
        "limit": limit,
        "solved": s[0],
        "tenths": s[1],
        "moves": moves,
        "backs": backs,
    }


SPEC = kern.Spec(
    id="lichter",
    levels=5,
    parse=_parse,
    group=lambda r: f"{kern.level_text(r['level'])} · {kern.limit_text(r['limit'])}",
    # gelöste zuerst, dann schneller, weniger Schaltungen, weniger Rücksetzer
    sort_key=lambda r: (not r["solved"], r["tenths"] or 0, r["moves"], r["backs"]),
    columns=["Zeit", "Schaltungen", "Rücksetzer"],
    cells=lambda r: [
        kern.fmt_tenths(r["tenths"]) if r["solved"] else "nicht gelöst",
        str(r["moves"]),
        str(r["backs"]),
    ],
)


# ===== Oberfläche =====
def _lampe_qss(c: dict[str, str], an: bool, size: int) -> str:
    rad = max(size // 6, 4)
    if an:
        return (
            f"QPushButton {{ border-radius: {rad}px; border: 1px solid {c['lamp']};"
            f" background: qradialgradient(cx:0.35, cy:0.3, radius:0.8, fx:0.35, fy:0.3,"
            f" stop:0 #fffbe0, stop:0.55 {c['lamp']}, stop:1 #c08000); }}"
        )
    return (
        f"QPushButton {{ border-radius: {rad}px; border: 1px solid {c['line']};"
        f" background: qradialgradient(cx:0.35, cy:0.3, radius:0.8, fx:0.35, fy:0.3,"
        f" stop:0 {c['panel']}, stop:0.7 {c['well']}); }}"
    )


class Feld(Spielfeld):
    def __init__(self, rahmen: SpielFenster) -> None:
        super().__init__(rahmen)
        self.n, self.start_board, self.board = 4, [0] * 16, [0] * 16
        self.cells: list[QPushButton] = []
        self.moves = self.backs = 0
        self.playing = False
        self.uhr: Uhr | None = None

        box, lay = panel()
        hud = QHBoxLayout()
        self.clock = label("0:00", "clock")
        hud.addWidget(self.clock)
        self.meta = label("", "hint")
        self.meta.setAlignment(Qt.AlignmentFlag.AlignRight)
        hud.addWidget(self.meta, 1)
        lay.addLayout(hud)
        self.grid_host = QWidget()
        self.grid_host.setObjectName("flach")
        self.grid = QGridLayout(self.grid_host)
        self.grid.setSpacing(6)
        lay.addWidget(self.grid_host, 0, Qt.AlignmentFlag.AlignHCenter)
        lay.addWidget(button("Von vorn", on_click=self._reset), 0, Qt.AlignmentFlag.AlignHCenter)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(box)
        outer.addStretch(1)

    def start(self, spieler: Spieler) -> str | None:
        self.n, self.start_board = generate(spieler.word, spieler.level)
        self.board = self.start_board[:]
        self.moves = self.backs = 0
        self.spieler = spieler
        while self.grid.count():
            w = self.grid.takeAt(0).widget()
            if w:
                w.deleteLater()
        size = min(400 // self.n - 6, 72)
        self.cells = []
        for i in range(self.n * self.n):
            b = QPushButton()
            b.setFixedSize(size, size)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setAccessibleName(f"Feld {i // self.n + 1}/{i % self.n + 1}")
            b.clicked.connect(lambda _=False, i=i: self._tap(i))
            self.grid.addWidget(b, i // self.n, i % self.n)
            self.cells.append(b)
        self._draw()
        self.playing = True
        self.uhr = Uhr(self.clock, spieler.limit, lambda: self._end(False))
        return None

    def _meta_text(self) -> str:
        p = self.spieler
        return (
            f"{kern.level_text(p.level)} · {kern.limit_text(p.limit)}\n"
            f"Schaltungen: {self.moves} · Rücksetzer: {self.backs}"
        )

    def _draw(self) -> None:
        c, size = self.rahmen.farben, self.cells[0].width() if self.cells else 60
        for b, v in zip(self.cells, self.board, strict=True):
            b.setStyleSheet(_lampe_qss(c, bool(v), size))
        self.meta.setText(self._meta_text())

    def _tap(self, i: int) -> None:
        if not self.playing:
            return
        press(self.board, self.n, i)
        self.moves += 1
        self._draw()
        frac = sum(self.board) / len(self.board)
        ton.play("pop" if self.board[i] else "drop", 0.8 + 0.6 * (1 - frac))
        if not any(self.board):
            self._end(True)

    def _reset(self) -> None:
        """„Von vorn“ zählt nur, wenn sich seit dem Start etwas geändert hat."""
        if not self.playing or self.board == self.start_board:
            return
        self.board = self.start_board[:]
        self.backs += 1
        self._draw()

    def abbrechen(self) -> None:
        self.playing = False
        if self.uhr:
            self.uhr.stop()

    def _end(self, solved: bool) -> None:
        if not self.playing:
            return
        self.playing = False
        assert self.uhr is not None
        t, p = self.uhr.stop(), self.spieler
        alle = solutions(self.start_board, self.n)
        shown = alle[:4]
        sols = QWidget()
        sols.setObjectName("flach")
        row = QHBoxLayout(sols)
        c = self.rahmen.farben
        for taps in shown:
            g = QWidget()
            g.setObjectName("flach")
            gl = QGridLayout(g)
            gl.setSpacing(3)
            for i, v in enumerate(self.start_board):
                cell = QLabel("●" if i in taps else "")
                cell.setFixedSize(22, 22)
                cell.setAlignment(Qt.AlignmentFlag.AlignCenter)
                cell.setStyleSheet(
                    f"border: 1px solid {c['line']}; border-radius: 4px;"
                    f" color: {c['accent']};"
                    f" background: {c['lamp'] if v else c['well']};"
                )
                gl.addWidget(cell, i // self.n, i % self.n)
            row.addWidget(g)
        row.addStretch(1)
        if len(alle) == 1:
            zahl = f"Es gibt genau diese eine Lösung ({len(alle[0])} Schaltungen)."
        else:
            mehr = f", hier die {len(shown)} kürzesten" if len(alle) > len(shown) else ""
            zahl = f"Es gibt {len(alle)} Lösungen{mehr} (ab {len(alle[0])} Schaltungen)."
        note = "Startfeld; jedes Feld mit Punkt einmal antippen, die Reihenfolge ist egal. " + zahl
        rueck = " Rücksetzer. " if self.backs == 1 else " Rücksetzern. "
        self.rahmen.finish(
            title=f"Alles dunkel in {kern.fmt_tenths(t)}!" if solved else "Zeit abgelaufen",
            ok=solved,
            text=(
                f"Mit {self.moves} Schaltungen und {self.backs}{rueck}"
                if solved
                else "Leider brennt noch Licht. "
            )
            + "Deine Ergebniszeile:",
            fields=[
                kern.level_text(p.level),
                kern.limit_text(p.limit),
                kern.solved_text(solved, t),
                f"{self.moves} Schaltungen",
                f"{self.backs} Rücksetzer",
            ],
            extra=loesung("Lösung" if len(alle) == 1 else "Lösungen", note, sols),
            delay=900 if solved else 400,
        )
