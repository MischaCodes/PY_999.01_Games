"""Fadenlauf – ein Faden durch alle Felder, die Zahlen der Reihe nach
(Python-Fassung von src/games/fadenlauf.html)."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QKeyEvent, QPainter, QPen, QPolygonF

from spiele import kern
from spiele.bausteine import Leinwand, Raetsel, felder_geloest, knopf, spec_geloest, zeile
from spiele.rahmen import Spieler, loesung
from spiele.ton import ton

# ===== Logik =====
# Stärke → Kantenlänge n und Zahl der vorgegebenen Wegpunkte.
LEVELS = {1: (6, 8), 2: (7, 10), 3: (8, 12), 4: (9, 14), 5: (10, 16)}


def neighbors(i: int, n: int) -> list[int]:
    """Nachbarfelder (oben, unten, links, rechts) in derselben Reihenfolge wie in JS."""
    r, c = divmod(i, n)
    a = []
    if r > 0:
        a.append(i - n)
    if r < n - 1:
        a.append(i + n)
    if c > 0:
        a.append(i - 1)
    if c < n - 1:
        a.append(i + 1)
    return a


def generate(word: str, level: int) -> dict:
    """Zufälliger Hamilton-Pfad per „Backbite“: Schlangenlinie als Start, dann viele Umbauten an
    den Enden. Daraus werden die Wegpunkte ungefähr gleichmäßig gewählt."""
    n, k = LEVELS[level]
    rnd = kern.seeded("fadenlauf", word, level)
    size = n * n
    path = [r * n + (n - 1 - c if r % 2 else c) for r in range(n) for c in range(n)]
    pos = [0] * size
    for i, v in enumerate(path):
        pos[v] = i

    def reverse(a: int, b: int) -> None:
        while a < b:
            path[a], path[b] = path[b], path[a]
            pos[path[a]], pos[path[b]] = a, b
            a, b = a + 1, b - 1

    def pick(arr: list[int]) -> int:
        return arr[kern.rand_int(rnd, len(arr))]

    # Backbite: ein Ende mit einem Nachbarfeld im Pfad verbinden, das Stück dazwischen umdrehen.
    for _ in range(size * 300):
        if rnd() < 0.5:
            nb = [x for x in neighbors(path[size - 1], n) if x != path[size - 2]]
            reverse(pos[pick(nb)] + 1, size - 1)
        else:
            nb = [x for x in neighbors(path[0], n) if x != path[1]]
            reverse(0, pos[pick(nb)] - 1)
    idx = [0]
    seg = (size - 1) / (k - 1)
    jit = int(seg // 3)
    for j in range(1, k - 1):
        idx.append(max(idx[-1] + 2, kern.js_round(j * seg) + kern.rand_int(rnd, 2 * jit + 1) - jit))
    idx.append(size - 1)
    wp = {path[pi]: num + 1 for num, pi in enumerate(idx)}
    return {"n": n, "wp": wp, "solution": path[:], "start": path[0]}


SPEC = spec_geloest("fadenlauf", 5, "Rücksetzer")


# ===== Oberfläche =====
def male_faden(p: QPainter, w: float, h: float, puz: dict, way: list[int], c: dict) -> None:
    n = puz["n"]
    size = min(w, h)
    cell = size / n
    ox, oy = (w - size) / 2, (h - size) / 2
    drin = set(way)

    def mitte(i: int) -> QPointF:
        return QPointF(ox + (i % n + 0.5) * cell, oy + (i // n + 0.5) * cell)

    p.setPen(Qt.PenStyle.NoPen)
    for i in range(n * n):
        p.setBrush(QColor(c["accent_soft"] if i in drin else c["cell"]))
        p.drawRoundedRect(
            QRectF(ox + (i % n) * cell + 1, oy + (i // n) * cell + 1, cell - 2, cell - 2), 6, 6
        )
    p.setPen(
        QPen(
            QColor(c["p1"]),
            cell * 0.42,
            Qt.PenStyle.SolidLine,
            Qt.PenCapStyle.RoundCap,
            Qt.PenJoinStyle.RoundJoin,
        )
    )
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawPolyline(QPolygonF([mitte(i) for i in way]))
    f = QFont(p.font())
    f.setPixelSize(int(cell * 0.32))
    f.setBold(True)
    p.setFont(f)
    for cell_i, num in puz["wp"].items():
        an = cell_i in drin
        m = mitte(cell_i)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(c["ink"] if an else c["muted"]))
        p.drawEllipse(m, cell * 0.3, cell * 0.3)
        p.setPen(QColor(c["panel"]))
        p.drawText(
            QRectF(m.x() - cell / 2, m.y() - cell / 2, cell, cell),
            Qt.AlignmentFlag.AlignCenter,
            str(num),
        )


class Feld(Raetsel):
    def __init__(self, rahmen) -> None:
        super().__init__(rahmen)
        self.puz: dict = {}
        self.path: list[int] = []
        self.backs = 0
        self.dragging = False
        self.backed_in_drag = False
        self.last_cell = -1
        self.flaeche = Leinwand(
            self._male,
            self._druck,
            mindest=(400, 400),
            seitenverhaeltnis=1,
            ziehen=self._zug,
            loslassen=self._los,
            taste=self._taste,
        )
        self.body.addWidget(self.flaeche, 1)
        self.body.addWidget(
            zeile(knopf("Rückgängig", self.undo), knopf("Faden löschen", self.clear))
        )

    def _male(self, p: QPainter, w: float, h: float) -> None:
        if self.puz:
            male_faden(p, w, h, self.puz, self.path, self.c)

    def start(self, spieler: Spieler) -> str | None:
        self.spieler = spieler
        self.puz = generate(spieler.word, spieler.level)
        self.path = [self.puz["start"]]
        self.backs = 0
        self.playing = True
        self._render()
        self.starte_uhr(spieler.limit, lambda: self._end(False))
        self.flaeche.setFocus()
        return None

    def _render(self) -> None:
        n = self.puz["n"]
        self.standard_meta(f"Felder: {len(self.path)}/{n * n} · Rücksetzer: {self.backs}")
        self.flaeche.update()

    def _count_back(self) -> None:
        """Ein Zurückziehen über mehrere Felder zählt als ein Rücksetzer."""
        if self.dragging and self.backed_in_drag:
            return
        self.backed_in_drag = self.dragging
        self.backs += 1

    def _next_waypoint(self) -> int:
        return 1 + sum(1 for c in self.path if c in self.puz["wp"])

    def enter(self, cell: int) -> bool:
        """Feld betreten: verlängern oder bei einem Feld des Fadens bis dorthin kürzen."""
        if not self.playing:
            return False
        if cell in self.path:
            i = self.path.index(cell)
            if i < len(self.path) - 1:
                del self.path[i + 1 :]
                self._count_back()
                self._render()
            return False
        n = self.puz["n"]
        if cell not in neighbors(self.path[-1], n):
            return False
        w = self.puz["wp"].get(cell)
        if w is not None and w != self._next_waypoint():
            return False
        self.path.append(cell)
        ton.play("good" if w is not None else "pop", 0.8 + 0.6 * len(self.path) / (n * n))
        self._render()
        if len(self.path) == n * n:
            self._end(True)
        return True

    def _go_toward(self, target: int) -> None:
        """Bei schnellem Ziehen Felder dazwischen schrittweise nachholen."""
        if target in self.path:
            self.enter(target)
            return
        n = self.puz["n"]
        for _ in range(2 * n):
            if not self.playing:
                return
            last = self.path[-1]
            if last == target:
                return
            dr, dc = target // n - last // n, target % n - last % n

            def sign(x: int) -> int:
                return (x > 0) - (x < 0)

            senkrecht = abs(dr) >= abs(dc)
            step = sign(dr) * n if senkrecht else sign(dc)
            alt = sign(dc) if senkrecht else sign(dr) * n
            if not self.enter(last + step) and not (alt and self.enter(last + alt)):
                return

    def _cell_at(self, x: float, y: float) -> int:
        n, w, h = self.puz["n"], self.flaeche.width(), self.flaeche.height()
        size = min(w, h)
        c, r = int((x - (w - size) / 2) // (size / n)), int((y - (h - size) / 2) // (size / n))
        return r * n + c if 0 <= r < n and 0 <= c < n else -1

    def _druck(self, x: float, y: float) -> None:
        if not self.playing:
            return
        c = self._cell_at(x, y)
        if c < 0:
            return
        self.dragging, self.backed_in_drag, self.last_cell = True, False, c
        self._go_toward(c)

    def _zug(self, x: float, y: float) -> None:
        if not self.dragging or not self.playing:
            return
        c = self._cell_at(x, y)
        if c < 0 or c == self.last_cell:
            return
        self.last_cell = c
        self._go_toward(c)

    def _los(self) -> None:
        self.dragging, self.last_cell = False, -1

    def _taste(self, ev: QKeyEvent) -> bool:
        if not self.playing:
            return False
        n, last = self.puz["n"], self.path[-1]
        r, c = divmod(last, n)
        moves = {
            Qt.Key.Key_Up: last - n if r > 0 else -1,
            Qt.Key.Key_Down: last + n if r < n - 1 else -1,
            Qt.Key.Key_Left: last - 1 if c > 0 else -1,
            Qt.Key.Key_Right: last + 1 if c < n - 1 else -1,
        }
        key = Qt.Key(ev.key())
        if key in moves:
            if moves[key] >= 0:
                self.enter(moves[key])
            return True
        if key == Qt.Key.Key_Backspace:
            self.undo()
            return True
        return False

    def undo(self) -> None:
        if self.playing and len(self.path) > 1:
            self.path.pop()
            self.backs += 1
            self._render()

    def clear(self) -> None:
        if self.playing and len(self.path) > 1:
            self.path = [self.puz["start"]]
            self.backs += 1
            self._render()

    def _end(self, solved: bool) -> None:
        if not self.playing:
            return
        self.playing = False
        self.dragging = False
        t, p, puz, c = self.stop_uhr(), self.spieler, self.puz, self.c
        way = self.path[:] if solved else puz["solution"]
        bild = Leinwand(
            lambda q, w, h: male_faden(q, w, h, puz, way, c),
            mindest=(240, 240),
            seitenverhaeltnis=1,
        )
        wort = "Rücksetzer" if self.backs == 1 else "Rücksetzern"
        self.rahmen.finish(
            title=f"Gelöst in {kern.fmt_tenths(t)}!" if solved else "Zeit abgelaufen",
            ok=solved,
            text=(f"Mit {self.backs} {wort}. " if solved else "Leider nicht rechtzeitig gelöst. ")
            + "Deine Ergebniszeile:",
            fields=felder_geloest(p, solved, t, self.backs, "Rücksetzer"),
            extra=loesung(
                "Lösung" if solved else "Eine Lösung",
                "Der Faden durch alle Felder, die Zahlen der Reihe nach.",
                bild,
            ),
            delay=1100 if solved else 400,
        )
