"""Neunerfeld – jede Ziffer einmal je Zeile, Spalte und Block
(Python-Fassung von src/games/neunerfeld.html)."""

from __future__ import annotations

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QKeyEvent, QPainter, QPen

from spiele import kern
from spiele.bausteine import Leinwand, Raetsel, knopf, spec_anteil, zeile
from spiele.rahmen import Spieler, loesung
from spiele.ton import ton

# ===== Logik =====
# Stärke → Zahl der vorgegebenen Ziffern. Bleibt das Rätsel beim Wegnehmen nicht mehr eindeutig,
# hört der Generator auch mit ein paar Ziffern mehr auf.
LEVELS = {1: 42, 2: 38, 3: 34, 4: 30, 5: 27}


def row_of(i: int) -> int:
    return i // 9


def col_of(i: int) -> int:
    return i % 9


def box_of(i: int) -> int:
    return row_of(i) // 3 * 3 + col_of(i) // 3


# Die 20 „Nachbarn“ jedes Feldes (gleiche Zeile, Spalte oder Block).
PEERS = [
    [
        j
        for j in range(81)
        if j != i and (row_of(j) == row_of(i) or col_of(j) == col_of(i) or box_of(j) == box_of(i))
    ]
    for i in range(81)
]


def candidates(g: list[int], i: int) -> int:
    """Erlaubte Ziffern für Feld i als Bitmaske (Bit d = Ziffer d frei)."""
    m = 0x3FE
    for j in PEERS[i]:
        if g[j]:
            m &= ~(1 << g[j])
    return m


def count_solutions(g: list[int], limit: int) -> int:
    """Lösungen zählen (höchstens bis limit), das Feld mit den wenigsten Möglichkeiten zuerst."""
    best, bm, bc = -1, 0, 10
    for i in range(81):
        if g[i]:
            continue
        m = candidates(g, i)
        c = m.bit_count()
        if c < bc:
            best, bm, bc = i, m, c
            if not c:
                return 0
    if best < 0:
        return 1
    n = 0
    for d in range(1, 10):
        if n >= limit:
            break
        if not bm & (1 << d):
            continue
        g[best] = d
        n += count_solutions(g, limit - n)
        g[best] = 0
    return n


def full_grid(rnd) -> list[int]:
    """Vollständig gefülltes Feld: der Reihe nach, Ziffern je Feld in zufälliger Reihenfolge."""
    g = [0] * 81

    def fill(i: int) -> bool:
        if i == 81:
            return True
        for d in kern.shuffle([1, 2, 3, 4, 5, 6, 7, 8, 9], rnd):
            if not candidates(g, i) & (1 << d):
                continue
            g[i] = d
            if fill(i + 1):
                return True
        g[i] = 0
        return False

    fill(0)
    return g


def generate(word: str, level: int) -> dict:
    """Volle Lösung, dann in zufälliger Reihenfolge Ziffern wegnehmen, solange es genau eine
    Lösung gibt und noch mehr als LEVELS[level] Ziffern stehen."""
    rnd = kern.seeded("neunerfeld", word, level)
    sol = full_grid(rnd)
    puz = sol[:]
    givens = 81
    for i in kern.shuffle(list(range(81)), rnd):
        if givens <= LEVELS[level]:
            break
        v = puz[i]
        puz[i] = 0
        if count_solutions(puz[:], 2) == 1:
            givens -= 1
        else:
            puz[i] = v
    return {"sol": sol, "puz": puz}


def conflicts(g: list[int]) -> set[int]:
    """Felder, deren Ziffer in Zeile, Spalte oder Block doppelt vorkommt."""
    return {i for i in range(81) if g[i] and any(g[j] == g[i] for j in PEERS[i])}


SPEC = spec_anteil("neunerfeld", 5, "Felder richtig", "Richtig")


# ===== Oberfläche =====
def male_raster(p: QPainter, w: float, h: float, werte: list[int], farbe, c: dict) -> None:
    """9×9-Raster; farbe(i) → (Hintergrund, Schriftfarbe, fett)."""
    size = min(w, h)
    cell = size / 9
    ox, oy = (w - size) / 2, (h - size) / 2
    f = QFont(p.font())
    f.setPixelSize(int(cell * 0.55))
    for i, v in enumerate(werte):
        x, y = ox + col_of(i) * cell, oy + row_of(i) * cell
        bg, fg, fett = farbe(i)
        p.fillRect(QRectF(x, y, cell, cell), QColor(bg))
        if v:
            f.setBold(fett)
            p.setFont(f)
            p.setPen(QColor(fg))
            p.drawText(QRectF(x, y, cell, cell), Qt.AlignmentFlag.AlignCenter, str(v))
    for k in range(10):
        p.setPen(QPen(QColor(c["ink"] if k % 3 == 0 else c["line"]), 2.5 if k % 3 == 0 else 1))
        p.drawLine(int(ox + k * cell), int(oy), int(ox + k * cell), int(oy + size))
        p.drawLine(int(ox), int(oy + k * cell), int(ox + size), int(oy + k * cell))


class Feld(Raetsel):
    def __init__(self, rahmen) -> None:
        super().__init__(rahmen)
        self.puz: dict = {}
        self.g: list[int] = []
        self.sel = -1
        self.bad: set[int] = set()
        self.flaeche = Leinwand(
            self._male, self._klick, mindest=(380, 380), seitenverhaeltnis=1, taste=self._taste
        )
        self.body.addWidget(self.flaeche, 1)
        self.ziffern = [knopf(str(d), lambda d=d: self.put(d), size=40) for d in range(1, 10)]
        self.body.addWidget(zeile(*self.ziffern, knopf("⌫", lambda: self.put(0), size=40)))

    def _farbe(self, i: int) -> tuple[str, str, bool]:
        c, sv = self.c, self.g[self.sel] if self.sel >= 0 else 0
        if i in self.bad:
            return c["bad"], c["accent_ink"], True
        if i == self.sel:
            return c["accent"], c["accent_ink"], True
        if sv and self.g[i] == sv:
            return c["accent_soft"], c["ink"], True
        if self.sel >= 0 and i in PEERS[self.sel]:
            return c["well"], c["ink"] if self.puz["puz"][i] else c["p1"], bool(self.puz["puz"][i])
        return c["cell"], c["ink"] if self.puz["puz"][i] else c["p1"], bool(self.puz["puz"][i])

    def _male(self, p: QPainter, w: float, h: float) -> None:
        if self.puz:
            male_raster(p, w, h, self.g, self._farbe, self.c)

    def start(self, spieler: Spieler) -> str | None:
        self.spieler = spieler
        self.puz = generate(spieler.word, spieler.level)
        self.g = self.puz["puz"][:]
        self.bad = set()
        self.sel = self.g.index(0) if 0 in self.g else -1
        self.playing = True
        self._zeigen()
        self.starte_uhr(spieler.limit, lambda: self._end(False))
        self.flaeche.setFocus()
        return None

    def _zeigen(self) -> None:
        self.standard_meta(f"Leer: {self.g.count(0)}")
        for d, b in enumerate(self.ziffern, 1):
            b.setEnabled(self.g.count(d) < 9)
        self.flaeche.update()

    def _klick(self, x: float, y: float) -> None:
        if not self.playing:
            return
        w, h = self.flaeche.width(), self.flaeche.height()
        size = min(w, h)
        col, row = int((x - (w - size) / 2) // (size / 9)), int((y - (h - size) / 2) // (size / 9))
        if 0 <= col < 9 and 0 <= row < 9:
            self.sel = row * 9 + col
            ton.play("tick", 0.8)
            self._zeigen()

    def _taste(self, ev: QKeyEvent) -> bool:
        if not self.playing:
            return False
        k, t = ev.key(), ev.text()
        if t in "123456789" and t:
            self.put(int(t))
        elif k in (Qt.Key.Key_Backspace, Qt.Key.Key_Delete, Qt.Key.Key_0, Qt.Key.Key_Space):
            self.put(0)
        else:
            d = {Qt.Key.Key_Up: -9, Qt.Key.Key_Down: 9, Qt.Key.Key_Left: -1, Qt.Key.Key_Right: 1}
            step = d.get(Qt.Key(k))
            if step is None:
                return False
            i = max(self.sel, 0)
            rand = (step == -1 and col_of(i) == 0) or (step == 1 and col_of(i) == 8)
            if not rand and 0 <= i + step <= 80:
                self.sel = i + step
                self._zeigen()
        return True

    def _einheit_fertig(self, i: int) -> bool:
        """Ist durch Feld i eine Zeile, Spalte oder ein Block vollständig und widerspruchsfrei?"""
        for f in (row_of, col_of, box_of):
            if all(self.g[j] and j not in self.bad for j in range(81) if f(j) == f(i)):
                return True
        return False

    def put(self, d: int) -> None:
        s = self.sel
        if not self.playing or s < 0 or self.puz["puz"][s] or self.g[s] == d:
            return
        before = len(self.bad)
        self.g[s] = d
        self.bad = conflicts(self.g)
        self._zeigen()
        if len(self.bad) > before:
            ton.play("bad")
        elif d and self._einheit_fertig(s):
            ton.play("good", 1 + 0.05 * (81 - self.g.count(0)) / 9)
        else:
            ton.play("tap" if d else "drop", 0.8 + d * 0.06 if d else 1)
        if self.g == self.puz["sol"]:
            self._end(True)

    def _end(self, solved: bool) -> None:
        if not self.playing:
            return
        self.playing = False
        t, p, puz, c = self.stop_uhr(), self.spieler, self.puz, self.c
        offen = puz["puz"].count(0)
        g = self.g[:]
        right = sum(1 for i in range(81) if not puz["puz"][i] and g[i] == puz["sol"][i])
        self.sel = -1
        self._zeigen()
        extra = None
        if not solved:

            def farbe(i: int) -> tuple[str, str, bool]:
                if puz["puz"][i]:
                    return c["cell"], c["ink"], True
                return (c["ok"] if g[i] == puz["sol"][i] else c["bad"]), c["accent_ink"], True

            bild = Leinwand(
                lambda q, w, h: male_raster(q, w, h, puz["sol"], farbe, c),
                mindest=(240, 240),
                seitenverhaeltnis=1,
            )
            extra = loesung(
                "Lösung", "Grün: richtig ausgefüllt, rot: falsch oder leer gelassen.", bild
            )
        self.rahmen.finish(
            title=f"Gelöst in {kern.fmt_tenths(t)}!" if solved else "Zeit abgelaufen",
            ok=solved,
            text=("" if solved else f"{right} von {offen} Feldern richtig. ")
            + "Deine Ergebniszeile:",
            fields=[
                kern.level_text(p.level),
                kern.limit_text(p.limit),
                kern.solved_text(solved, t),
                f"{right}/{offen} Felder richtig",
            ],
            extra=extra,
            delay=1100 if solved else 400,
        )
