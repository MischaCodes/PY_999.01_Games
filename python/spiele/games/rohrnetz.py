"""Rohrleitung – Rohrstücke drehen, bis das Wasser alle Abflüsse erreicht
(Python-Fassung von src/games/rohrnetz.html)."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPen

from spiele import kern
from spiele.bausteine import Leinwand, Raetsel, felder_geloest, spec_geloest
from spiele.rahmen import Spieler, loesung
from spiele.ton import ton

# ===== Logik =====
# Ein Feld ist eine Bitmaske der Öffnungen: 1 oben, 2 rechts, 4 unten, 8 links.
LEVELS = {1: 4, 2: 5, 3: 6, 4: 7, 5: 8}
SIDES = [(1, -1, 0), (2, 0, 1), (4, 1, 0), (8, 0, -1)]  # Bit, Zeilenschritt, Spaltenschritt


def opposite(bit: int) -> int:
    return (bit << 2) % 15  # 1↔4, 2↔8


def rotate(m: int) -> int:
    """Vierteldrehung im Uhrzeigersinn."""
    return ((m << 1) | (m >> 3)) & 15


def flow(pipes: list[int], n: int, src: int) -> set[int]:
    """Alle Felder, die Wasser von der Quelle erreicht (Breitensuche)."""
    wet, q = {src}, [src]
    while q:
        c = q.pop(0)
        r, col = divmod(c, n)
        for bit, dr, dc in SIDES:
            rr, cc = r + dr, col + dc
            k = rr * n + cc
            if (
                pipes[c] & bit
                and 0 <= rr < n
                and 0 <= cc < n
                and pipes[k] & opposite(bit)
                and k not in wet
            ):
                wet.add(k)
                q.append(k)
    return wet


def generate(word: str, level: int) -> dict:
    """Zufälliger Baum ab der Quelle (jedes Feld hat genau einen Weg zur Quelle); Abflüsse sind
    die Enden. Danach jedes Stück zufällig drehen, bis es nicht zufällig schon gelöst ist."""
    n = LEVELS[level]
    rnd = kern.seeded("rohrnetz", word, level)
    total = n * n
    src = (n // 2) * n + (n - 1) // 2
    pipes = [0] * total
    seen, front = {src}, [src]
    while front:
        k = kern.rand_int(rnd, len(front))
        c = front[k]
        r, col = divmod(c, n)
        free = [
            s
            for s in SIDES
            if 0 <= r + s[1] < n and 0 <= col + s[2] < n and (r + s[1]) * n + col + s[2] not in seen
        ]
        if not free:
            front.pop(k)
            continue
        bit, dr, dc = free[kern.rand_int(rnd, len(free))]
        nb = (r + dr) * n + col + dc
        pipes[c] |= bit
        pipes[nb] |= opposite(bit)
        seen.add(nb)
        front.append(nb)
    sinks = [i for i, m in enumerate(pipes) if i != src and m in (1, 2, 4, 8)]
    while True:
        start = []
        for m in pipes:
            for _ in range(kern.rand_int(rnd, 4)):
                m = rotate(m)
            start.append(m)
        wet = flow(start, n, src)
        if not all(s in wet for s in sinks):
            return {"n": n, "src": src, "sinks": sinks, "solution": pipes, "start": start}


SPEC = spec_geloest("rohrnetz", 5, "Drehungen")


# ===== Oberfläche =====
def male_rohre(p: QPainter, w: float, h: float, puz: dict, pipes: list[int], c: dict) -> None:
    n = puz["n"]
    size = min(w, h)
    cell = size / n
    ox, oy = (w - size) / 2, (h - size) / 2
    wet = flow(pipes, n, puz["src"])
    ends = {1: (0.5, 0), 2: (1, 0.5), 4: (0.5, 1), 8: (0, 0.5)}
    for i, m in enumerate(pipes):
        x, y = ox + (i % n) * cell, oy + (i // n) * cell
        nass = i in wet
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(c["accent_soft"] if nass else c["cell"]))
        p.drawRoundedRect(QRectF(x + 2, y + 2, cell - 4, cell - 4), 6, 6)
        farbe = QColor(c["p1"] if nass else c["muted"])
        p.setPen(QPen(farbe, cell * 0.16, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        mitte = QPointF(x + cell / 2, y + cell / 2)
        for bit, (ex, ey) in ends.items():
            if m & bit:
                p.drawLine(mitte, QPointF(x + ex * cell, y + ey * cell))
        p.setPen(Qt.PenStyle.NoPen)
        if i == puz["src"]:
            p.setBrush(QColor(c["p1"]))
            p.drawEllipse(mitte, cell * 0.24, cell * 0.24)
        elif i in puz["sinks"]:
            p.setBrush(QColor(c["p1"] if nass else c["line"]))
            p.drawRoundedRect(
                QRectF(x + cell * 0.31, y + cell * 0.31, cell * 0.38, cell * 0.38),
                cell * 0.08,
                cell * 0.08,
            )


class Feld(Raetsel):
    def __init__(self, rahmen) -> None:
        super().__init__(rahmen)
        self.puz: dict = {}
        self.pipes: list[int] = []
        self.flaeche = Leinwand(self._male, self._klick, mindest=(420, 420), seitenverhaeltnis=1)
        self.body.addWidget(self.flaeche, 1)

    def _male(self, p: QPainter, w: float, h: float) -> None:
        if self.puz:
            male_rohre(p, w, h, self.puz, self.pipes, self.c)

    def start(self, spieler: Spieler) -> str | None:
        self.spieler = spieler
        self.puz = generate(spieler.word, spieler.level)
        self.pipes = self.puz["start"][:]
        self.moves = 0
        self.playing = True
        self._meta()
        self.starte_uhr(spieler.limit, lambda: self._end(False))
        return None

    def _voll(self) -> int:
        wet = flow(self.pipes, self.puz["n"], self.puz["src"])
        return sum(s in wet for s in self.puz["sinks"])

    def _meta(self) -> None:
        self.standard_meta(
            f"Drehungen: {self.moves} · Abflüsse: {self._voll()}/{len(self.puz['sinks'])}"
        )
        self.flaeche.update()

    def _klick(self, x: float, y: float) -> None:
        if not self.playing:
            return
        n, w, h = self.puz["n"], self.flaeche.width(), self.flaeche.height()
        size = min(w, h)
        col, row = int((x - (w - size) / 2) // (size / n)), int((y - (h - size) / 2) // (size / n))
        if not (0 <= col < n and 0 <= row < n):
            return
        before = self._voll()
        i = row * n + col
        self.pipes[i] = rotate(self.pipes[i])
        self.moves += 1
        full = self._voll()
        ton.play("good" if full > before else "tap", 0.9 + 0.1 * full)
        self._meta()
        if full == len(self.puz["sinks"]):
            self._end(True)

    def _end(self, solved: bool) -> None:
        if not self.playing:
            return
        self.playing = False
        t, p = self.stop_uhr(), self.spieler
        puz, c = self.puz, self.c
        bild = Leinwand(
            lambda q, w, h: male_rohre(q, w, h, puz, puz["solution"], c),
            mindest=(220, 220),
            seitenverhaeltnis=1,
        )
        self.rahmen.finish(
            title=f"Alles fließt in {kern.fmt_tenths(t)}!" if solved else "Zeit abgelaufen",
            ok=solved,
            text=(
                f"Mit {self.moves} Drehungen. " if solved else "Leider bleiben Abflüsse trocken. "
            )
            + "Deine Ergebniszeile:",
            fields=felder_geloest(p, solved, t, self.moves, "Drehungen"),
            extra=loesung(
                "Lösung",
                "So lagen die Rohre ursprünglich; gerade Stücke dürfen auch andersherum liegen.",
                bild,
            ),
            delay=900 if solved else 400,
        )
