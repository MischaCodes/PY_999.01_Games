"""Schiebepuzzle – Kacheln der Reihe nach ordnen (Python-Fassung von src/games/schiebe.html)."""

from __future__ import annotations

import random

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QKeyEvent
from PySide6.QtWidgets import QGridLayout, QPushButton, QWidget

from spiele import kern
from spiele.bausteine import Raetsel, felder_geloest, spec_geloest
from spiele.rahmen import Spieler, loesung
from spiele.ton import ton

# ===== Logik =====
LEVELS = {1: 3, 2: 4, 3: 5, 4: 6, 5: 7}


def solved_board(n: int) -> list[int]:
    return [(i + 1) % (n * n) for i in range(n * n)]


def is_solved(b: list[int]) -> bool:
    return all(v == (i + 1) % len(b) for i, v in enumerate(b))


def generate(word: str, level: int) -> tuple[int, list[int]]:
    """Mischen durch viele erlaubte Züge ab der Lösung – so ist das Rätsel sicher lösbar."""
    n = LEVELS[level]
    rnd = kern.seeded("schiebe", word, level)
    b = solved_board(n)
    gap, prev, k = n * n - 1, -1, 0
    while k < n * n * 40 or is_solved(b):
        r, c = divmod(gap, n)
        opts = [
            rr * n + cc
            for rr, cc in ((r - 1, c), (r + 1, c), (r, c - 1), (r, c + 1))
            if 0 <= rr < n and 0 <= cc < n
        ]
        opts = [i for i in opts if i != prev]  # nicht sofort zurückschieben
        i = opts[kern.rand_int(rnd, len(opts))]
        b[gap], b[i] = b[i], 0
        prev, gap = gap, i
        k += 1
    return n, b


SPEC = spec_geloest("schiebe", 5)


def kachel_farbe(v: int, n: int) -> str:
    """Farbton wandert über die Spalten, Helligkeit über die Zeilen (Zielplatz der Kachel)."""
    r, c = divmod(v - 1, n)
    hue = round(200 + 140 * c / max(1, n - 1)) % 360
    light = round(38 + 16 * r / max(1, n - 1))
    return QColor.fromHslF(hue / 360, 0.55, light / 100).name()


# ===== Oberfläche =====
class Feld(Raetsel):
    def __init__(self, rahmen) -> None:
        super().__init__(rahmen)
        self.host = QWidget()
        self.host.setObjectName("flach")
        self.grid = QGridLayout(self.host)
        self.grid.setSpacing(4)
        self.body.addWidget(self.host, 0, Qt.AlignmentFlag.AlignHCenter)
        self.body.addStretch(1)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.buttons: list[QPushButton] = []

    def start(self, spieler: Spieler) -> str | None:
        self.spieler = spieler
        self.n, self.board = generate(spieler.word, spieler.level)
        self.moves = 0
        size = min(440 // self.n - 4, 90)
        while self.grid.count():
            w = self.grid.takeAt(0).widget()
            if w:
                w.deleteLater()
        self.buttons = []
        for i in range(self.n * self.n):
            b = QPushButton()
            b.setFixedSize(size, size)
            b.clicked.connect(lambda _=False, i=i: self._tap(i))
            self.grid.addWidget(b, i // self.n, i % self.n)
            self.buttons.append(b)
        self.playing = True
        self._draw()
        self.starte_uhr(spieler.limit, lambda: self._end(False))
        self.setFocus()
        return None

    def _draw(self) -> None:
        c = self.c
        for i, (b, v) in enumerate(zip(self.buttons, self.board, strict=True)):
            if v == 0:
                b.setText("")
                b.setStyleSheet(f"QPushButton {{ background: {c['well']}; border: none; }}")
                continue
            rand = "#ffffff" if v == i + 1 else "transparent"
            b.setText(str(v))
            b.setStyleSheet(
                f"QPushButton {{ background: {kachel_farbe(v, self.n)}; color: white;"
                f" font-size: {max(14, 34 - 3 * self.n)}px; font-weight: 700;"
                f" border-radius: 8px; border: 3px solid {rand}; }}"
            )
        self.standard_meta(f"Züge: {self.moves}")

    def _tap(self, i: int) -> None:
        """Kachel in Reihe oder Spalte der Lücke: sie und alle dazwischen rücken nach."""
        if not self.playing:
            return
        n, b = self.n, self.board
        gap = b.index(0)
        gr, gc = divmod(gap, n)
        r, c = divmod(i, n)
        if i == gap or (r != gr and c != gc):
            return
        step = (1 if c > gc else -1) if r == gr else (n if r > gr else -n)
        k = gap
        while k != i:
            b[k], b[k + step] = b[k + step], 0
            k += step
            self.moves += 1
        ton.play("tap", 0.8 + 0.4 * random.random())
        self._draw()
        if is_solved(b):
            self._end(True)

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802 - Qt-Name
        """Pfeiltasten: die Kachel auf der Gegenseite der Pfeilrichtung rutscht in die Lücke."""
        d = {
            Qt.Key.Key_Right: (0, -1),
            Qt.Key.Key_Left: (0, 1),
            Qt.Key.Key_Down: (-1, 0),
            Qt.Key.Key_Up: (1, 0),
        }.get(Qt.Key(event.key()))
        if not d or not self.playing:
            return super().keyPressEvent(event)
        gap = self.board.index(0)
        r, c = gap // self.n + d[0], gap % self.n + d[1]
        if 0 <= r < self.n and 0 <= c < self.n:
            self._tap(r * self.n + c)

    def _end(self, solved: bool) -> None:
        if not self.playing:
            return
        self.playing = False
        t, p = self.stop_uhr(), self.spieler
        extra = None
        if not solved:
            ziel = QWidget()
            ziel.setObjectName("flach")
            g = QGridLayout(ziel)
            g.setSpacing(2)
            for i, v in enumerate(solved_board(self.n)):
                b = QPushButton(str(v) if v else "")
                b.setFixedSize(34, 34)
                b.setEnabled(False)
                if v:
                    b.setStyleSheet(
                        f"padding: 0; background: {kachel_farbe(v, self.n)}; color: white;"
                        " border: none; border-radius: 4px;"
                    )
                g.addWidget(b, i // self.n, i % self.n)
            extra = loesung("Ziel", "So hätten die Kacheln am Ende liegen sollen.", ziel)
        self.rahmen.finish(
            title=f"Geordnet in {kern.fmt_tenths(t)}!" if solved else "Zeit abgelaufen",
            ok=solved,
            text=(f"Mit {self.moves} Zügen. " if solved else "Leider nicht rechtzeitig geordnet. ")
            + "Deine Ergebniszeile:",
            fields=felder_geloest(p, solved, t, self.moves),
            extra=extra,
            delay=1000 if solved else 400,
        )
