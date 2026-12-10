"""Kachelweg – Kacheln drehen, bis ein Weg vom Eingang zum Ausgang führt
(Python-Fassung von src/games/kachelweg.html)."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPen

from spiele import kern
from spiele.bausteine import Leinwand, Raetsel, felder_geloest, spec_geloest
from spiele.rahmen import Spieler, loesung
from spiele.ton import ton

# ===== Logik =====
# Stärke → Kantenlänge. Eine Kachel ist eine Bitmaske der offenen Seiten: N 1, O 2, S 4, W 8.
LEVELS = {1: 5, 2: 6, 3: 7, 4: 8, 5: 9}
DN, DE, DS, DW = 1, 2, 4, 8
DIRS = [(DN, -1, 0), (DE, 0, 1), (DS, 1, 0), (DW, 0, -1)]
OPP = {1: 4, 2: 8, 4: 1, 8: 2}


def rot(m: int, k: int = 1) -> int:
    """Kachel k-mal um 90° im Uhrzeigersinn drehen (N→O→S→W→N)."""
    for _ in range(k):
        m = ((m << 1) | (m >> 3)) & 15
    return m


def connected(tiles: list[int], n: int) -> tuple[set[int], bool]:
    """Vom Eingang (Westseite links oben) erreichbare Kacheln und ob der Ausgang (Ostseite rechts
    unten) dazugehört. Zwei Kacheln sind verbunden, wenn beide zur gemeinsamen Seite offen sind."""
    reach: set[int] = set()
    if tiles[0] & DW:
        q = [0]
        reach.add(0)
        while q:
            i = q.pop()
            r, c = divmod(i, n)
            for d, dr, dc in DIRS:
                rr, cc = r + dr, c + dc
                j = rr * n + cc
                if not tiles[i] & d or not (0 <= rr < n and 0 <= cc < n):
                    continue
                if j not in reach and tiles[j] & OPP[d]:
                    reach.add(j)
                    q.append(j)
    last = n * n - 1
    return reach, last in reach and bool(tiles[last] & DE)


def generate(word: str, level: int) -> dict:
    """1. Zufälliger Weg von links oben nach rechts unten (Tiefensuche mit Zurückgehen).
    2. Wegkacheln bekommen genau die Öffnungen zu Vorgänger und Nachfolger.
    3. Übrige Kacheln: Ecken, Geraden oder T-Stücke als Ablenkung.
    4. Alles zufällig verdrehen, bis es nicht zufällig schon gelöst ist."""
    n = LEVELS[level]
    rnd = kern.seeded("kachelweg", word, level)
    seen, path = {0}, [0]

    def dfs(i: int) -> bool:
        if i == n * n - 1:
            return True
        r, c = divmod(i, n)
        for _, dr, dc in kern.shuffle(DIRS[:], rnd):
            rr, cc = r + dr, c + dc
            j = rr * n + cc
            if not (0 <= rr < n and 0 <= cc < n) or j in seen:
                continue
            seen.add(j)
            path.append(j)
            if dfs(j):
                return True
            path.pop()
        return False

    dfs(0)

    def dir_to(a: int, b: int) -> int:
        return DN if b == a - n else DE if b == a + 1 else DS if b == a + n else DW

    tiles = [0] * (n * n)
    for k, i in enumerate(path):
        vor = DW if k == 0 else dir_to(i, path[k - 1])
        nach = DE if k == len(path) - 1 else dir_to(i, path[k + 1])
        tiles[i] = vor | nach
    on_path = set(path)
    for i in range(n * n):
        if i in on_path:
            continue
        x = rnd()
        tiles[i] = DN | DE if x < 0.45 else DN | DS if x < 0.75 else DN | DE | DS
    sol = tiles[:]
    tiles = [rot(m, kern.rand_int(rnd, 4)) for m in tiles]
    while connected(tiles, n)[1]:
        i = path[kern.rand_int(rnd, len(path))]
        tiles[i] = rot(tiles[i])
    return {"n": n, "tiles": tiles, "sol": sol, "path": path}


SPEC = spec_geloest("kachelweg", 5, "Drehungen")


# ===== Oberfläche =====
def male_kacheln(p: QPainter, w: float, h: float, n: int, masks: list[int], on: set[int], c: dict):
    """Feld mit einer Randspalte links und rechts für die Pfeile ▶ an Ein- und Ausgang."""
    cell = min(w / (n + 1), h / n)
    edge = cell / 2
    ox, oy = (w - cell * (n + 1)) / 2 + edge, (h - cell * n) / 2
    p.setPen(QColor(c["p1"]))
    f = QFont(p.font())
    f.setPixelSize(int(edge * 0.8))
    p.setFont(f)
    mitte = Qt.AlignmentFlag.AlignCenter
    p.drawText(QRectF(ox - edge, oy, edge, cell), mitte, "▶")
    p.drawText(QRectF(ox + n * cell, oy + (n - 1) * cell, edge, cell), mitte, "▶")
    ends = {DN: (0.5, 0), DE: (1, 0.5), DS: (0.5, 1), DW: (0, 0.5)}
    for i, m in enumerate(masks):
        x, y = ox + (i % n) * cell, oy + (i // n) * cell
        an = i in on
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(c["accent_soft"] if an else c["cell"]))
        p.drawRoundedRect(QRectF(x + 2, y + 2, cell - 4, cell - 4), 6, 6)
        farbe = QColor(c["p1"] if an else c["muted"])
        p.setPen(QPen(farbe, cell * 0.14, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        mp = QPointF(x + cell / 2, y + cell / 2)
        for d, (ex, ey) in ends.items():
            if m & d:
                p.drawLine(mp, QPointF(x + ex * cell, y + ey * cell))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(farbe)
        p.drawEllipse(mp, cell * 0.1, cell * 0.1)


class Feld(Raetsel):
    def __init__(self, rahmen) -> None:
        super().__init__(rahmen)
        self.puz: dict = {}
        self.cur: list[int] = []
        self.flaeche = Leinwand(self._male, self._klick, mindest=(440, 400))
        self.body.addWidget(self.flaeche, 1)

    def _male(self, p: QPainter, w: float, h: float) -> None:
        if self.puz:
            reach = connected(self.cur, self.puz["n"])[0]
            male_kacheln(p, w, h, self.puz["n"], self.cur, reach, self.c)

    def start(self, spieler: Spieler) -> str | None:
        self.spieler = spieler
        self.puz = generate(spieler.word, spieler.level)
        self.cur = self.puz["tiles"][:]
        self.moves = 0
        self.playing = True
        self._meta()
        self.starte_uhr(spieler.limit, lambda: self._end(False))
        return None

    def _meta(self) -> None:
        self.standard_meta(f"Drehungen: {self.moves}")
        self.flaeche.update()

    def _klick(self, x: float, y: float) -> None:
        if not self.playing:
            return
        n, w, h = self.puz["n"], self.flaeche.width(), self.flaeche.height()
        cell = min(w / (n + 1), h / n)
        ox, oy = (w - cell * (n + 1)) / 2 + cell / 2, (h - cell * n) / 2
        col, row = int((x - ox) // cell), int((y - oy) // cell)
        if not (0 <= col < n and 0 <= row < n):
            return
        i = row * n + col
        self.cur[i] = rot(self.cur[i])
        self.moves += 1
        ton.play("tap", 0.9 + 0.1 * (self.moves % 4))
        self._meta()
        if connected(self.cur, n)[1]:
            self._end(True)

    def _end(self, solved: bool) -> None:
        if not self.playing:
            return
        self.playing = False
        t, p = self.stop_uhr(), self.spieler
        puz, c, n = self.puz, self.c, self.puz["n"]
        # Gelöst: der eigene Weg; sonst der erzeugte Weg in Lösungsstellung, Rest wie zuletzt.
        way = connected(self.cur, n)[0] if solved else set(puz["path"])
        masks = (
            self.cur[:]
            if solved
            else [puz["sol"][i] if i in way else m for i, m in enumerate(self.cur)]
        )
        bild = Leinwand(
            lambda q, w, h: male_kacheln(q, w, h, n, masks, way, c),
            mindest=(260, 220),
        )
        self.rahmen.finish(
            title=f"Gelöst in {kern.fmt_tenths(t)}!" if solved else "Zeit abgelaufen",
            ok=solved,
            text=(
                f"Mit {self.moves} Drehungen. "
                if solved
                else "Leider nicht rechtzeitig verbunden. "
            )
            + "Deine Ergebniszeile:",
            fields=felder_geloest(p, solved, t, self.moves, "Drehungen"),
            extra=loesung(
                "Lösung" if solved else "Eine Lösung",
                "Farbig: der Weg vom Eingang zum Ausgang.",
                bild,
            ),
            delay=1100 if solved else 400,
        )
