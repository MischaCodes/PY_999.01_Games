"""Lichtstrahl – Spiegel kippen, bis der Strahl alle Ziele trifft
(Python-Fassung von src/games/lichtstrahl.html)."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPen, QPolygonF

from spiele import kern
from spiele.bausteine import Leinwand, Raetsel, felder_geloest, spec_geloest
from spiele.rahmen import Spieler, loesung
from spiele.ton import ton

# ===== Logik =====
# Spiegel: 0 = ╱, 1 = ╲. Der Strahl tritt in Zeile src links ein und läuft nach rechts.
LEVELS = {1: (5, 5, 2), 2: (6, 7, 3), 3: (7, 9, 4), 4: (8, 12, 5), 5: (9, 15, 6)}  # n, m, t


def reflect(d: tuple[int, int], kind: int) -> tuple[int, int]:
    dr, dc = d
    return (-dc, -dr) if kind == 0 else (dc, dr)


def trace(n: int, mirrors: dict[int, int], src: int) -> list[int]:
    """Felder, die der Strahl der Reihe nach durchläuft."""
    r, c, d = src, 0, (0, 1)
    path = []
    guard = 0
    while guard < 4 * n * n and 0 <= r < n and 0 <= c < n:
        i = r * n + c
        path.append(i)
        if i in mirrors:
            d = reflect(d, mirrors[i])
        r, c = r + d[0], c + d[1]
        guard += 1
    return path


def hits(n: int, mirrors: dict[int, int], src: int, goals: list[int]) -> int:
    p = set(trace(n, mirrors, src))
    return sum(g in p for g in goals)


def generate(word: str, level: int) -> dict:
    """Zufällige Spiegel; Ziele gleichmäßig verteilt auf freien Feldern des Lösungswegs. Dann
    Spiegel zufällig kippen, bis nicht schon zufällig alle Ziele getroffen sind."""
    n, m, t = LEVELS[level]
    rnd = kern.seeded("lichtstrahl", word, level)
    while True:
        src = kern.rand_int(rnd, n)
        mirrors: dict[int, int] = {}
        felder = [i for i in range(n * n) if i != src * n]
        for i in kern.shuffle(felder, rnd)[:m]:
            mirrors[i] = kern.rand_int(rnd, 2)
        path = trace(n, mirrors, src)
        free = list(dict.fromkeys(i for i in path if i not in mirrors))
        turns = sum(i in mirrors for i in path)
        if len(free) < t * 2 or turns < min(m, t + 2):
            continue
        goals = list(dict.fromkeys(free[int((k + 0.5) * len(free) / t)] for k in range(t)))
        sol, start = dict(mirrors), dict(mirrors)
        tries = 0
        while tries < 50 and hits(n, start, src, goals) == len(goals):
            for i in list(start):
                if rnd() < 0.5:
                    start[i] = 1 - start[i]
            tries += 1
        if hits(n, start, src, goals) == len(goals):
            continue
        return {"n": n, "src": src, "goals": goals, "sol": sol, "start": start}


SPEC = spec_geloest("lichtstrahl", 5, "Drehungen")


# ===== Oberfläche =====
def male_feld(p: QPainter, w: float, h: float, puz: dict, mir: dict[int, int], c: dict) -> int:
    """Feld, Strahl, Ziele und Spiegel zeichnen; liefert die Zahl der beleuchteten Ziele."""
    n, src = puz["n"], puz["src"]
    cell = min((w - 40) / n, h / n)
    pad = 30
    ox = (w - (pad + n * cell)) / 2

    def mitte(i: int) -> QPointF:
        return QPointF(ox + pad + (i % n) * cell + cell / 2, (i // n) * cell + cell / 2)

    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(c["cell"]))
    for i in range(n * n):
        p.drawRoundedRect(
            QRectF(ox + pad + (i % n) * cell + 1, (i // n) * cell + 1, cell - 2, cell - 2), 5, 5
        )
    path = trace(n, mir, src)
    on = set(path)
    d = (0, 1)
    for i in path:
        if i in mir:
            d = reflect(d, mir[i])
    ende = mitte(path[-1])
    pts = [
        QPointF(ox + pad - 14, src * cell + cell / 2),
        *(mitte(i) for i in path),
        QPointF(ende.x() + d[1] * cell * 0.5, ende.y() + d[0] * cell * 0.5),
    ]
    for g in puz["goals"]:
        p.setBrush(QColor(c["lamp"] if g in on else c["well"]))
        p.setPen(QPen(QColor(c["warn"]), 2))
        p.drawEllipse(mitte(g), cell * 0.22, cell * 0.22)
    p.setPen(QPen(QColor(c["bad"]), 3))
    p.drawPolyline(QPolygonF(pts))
    p.setPen(QPen(QColor(c["ink"]), 4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    for i, kind in mir.items():
        m, k = mitte(i), cell * 0.34
        y1, y2 = (m.y() + k, m.y() - k) if kind == 0 else (m.y() - k, m.y() + k)
        p.drawLine(QPointF(m.x() - k, y1), QPointF(m.x() + k, y2))
    sy = src * cell + cell / 2
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(c["bad"]))
    p.drawPolygon(
        QPolygonF([QPointF(ox + 4, sy - 11), QPointF(ox + pad - 6, sy), QPointF(ox + 4, sy + 11)])
    )
    return sum(g in on for g in puz["goals"])


class Feld(Raetsel):
    def __init__(self, rahmen) -> None:
        super().__init__(rahmen)
        self.puz: dict = {}
        self.mirrors: dict[int, int] = {}
        self.flaeche = Leinwand(self._male, self._klick, mindest=(460, 420))
        self.body.addWidget(self.flaeche, 1)
        self.lit = 0

    def _male(self, p: QPainter, w: float, h: float) -> None:
        if self.puz:
            self.lit = male_feld(p, w, h, self.puz, self.mirrors, self.c)

    def _hits(self) -> int:
        return hits(self.puz["n"], self.mirrors, self.puz["src"], self.puz["goals"])

    def start(self, spieler: Spieler) -> str | None:
        self.spieler = spieler
        self.puz = generate(spieler.word, spieler.level)
        self.mirrors = dict(self.puz["start"])
        self.moves = 0
        self.playing = True
        self._meta()
        self.starte_uhr(spieler.limit, lambda: self._end(False))
        return None

    def _meta(self) -> None:
        self.standard_meta(
            f"Ziele: {self._hits()}/{len(self.puz['goals'])} · Drehungen: {self.moves}"
        )
        self.flaeche.update()

    def _klick(self, x: float, y: float) -> None:
        if not self.playing:
            return
        n, w, h = self.puz["n"], self.flaeche.width(), self.flaeche.height()
        cell = min((w - 40) / n, h / n)
        ox = (w - (30 + n * cell)) / 2 + 30
        col, row = int((x - ox) // cell), int(y // cell)
        i = row * n + col
        if not (0 <= col < n and 0 <= row < n) or i not in self.mirrors:
            return
        before = self._hits()
        self.mirrors[i] = 1 - self.mirrors[i]
        self.moves += 1
        lit = self._hits()
        ton.play("good" if lit > before else "tap", 1 + 0.1 * lit)
        self._meta()
        if lit == len(self.puz["goals"]):
            self._end(True)

    def _end(self, solved: bool) -> None:
        if not self.playing:
            return
        self.playing = False
        t, p = self.stop_uhr(), self.spieler
        puz, c = self.puz, self.c
        extra = None
        if not solved:
            bild = Leinwand(
                lambda q, w, h: male_feld(q, w, h, puz, puz["sol"], c), mindest=(300, 260)
            )
            extra = loesung(
                "Eine Lösung", "Es kann weitere richtige Spiegelstellungen geben.", bild
            )
        self.rahmen.finish(
            title=f"Alle Ziele beleuchtet – {kern.fmt_tenths(t)}!" if solved else "Zeit abgelaufen",
            ok=solved,
            text=(
                f"Mit {self.moves} Drehungen. " if solved else "Leider nicht alle Ziele getroffen. "
            )
            + "Deine Ergebniszeile:",
            fields=felder_geloest(p, solved, t, self.moves, "Drehungen"),
            extra=extra,
            delay=1000 if solved else 400,
        )
