"""Wegweiser – einen gezeigten Weg aus dem Gedächtnis nachlaufen
(Python-Fassung von src/games/wegweiser.html)."""

from __future__ import annotations

from PySide6.QtCore import QPropertyAnimation, Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QGridLayout, QProgressBar, QPushButton, QWidget

from spiele import kern
from spiele.bausteine import Raetsel, anteil, anzahl, leeren, spec_felder, text, zeile
from spiele.rahmen import Spieler
from spiele.ton import ton

# ===== Logik =====
# Stärke → (Kantenlänge n, Schritte des ersten Weges, Sekunden zum Einprägen + 0,4 s je Schritt)
LEVELS = {1: (4, 3, 2.5), 2: (5, 4, 2.5), 3: (5, 5, 2), 4: (6, 6, 2), 5: (6, 8, 1.5)}
ROUNDS, STEP_POINTS, FULL_BONUS = 5, 10, 30
DIRS = [
    (-1, 0, "↑", Qt.Key.Key_Up),
    (0, 1, "→", Qt.Key.Key_Right),
    (1, 0, "↓", Qt.Key.Key_Down),
    (0, -1, "←", Qt.Key.Key_Left),
]


def generate(word: str, level: int) -> list[list[int]]:
    """Fünf Wege: zufälliger Start, dann Schritt für Schritt in ein unbesuchtes Nachbarfeld.
    Weg r hat len + r Schritte; findet sich keiner, wird neu gewürfelt."""
    n, length, _ = LEVELS[level]
    rnd = kern.seeded("wegweiser", word, level)
    out = []
    for r in range(ROUNDS):
        while True:
            path = [kern.rand_int(rnd, n * n)]
            while len(path) <= length + r:
                c = path[-1]
                options = []
                for dr, dc, _, _ in DIRS:
                    rr, cc = c // n + dr, c % n + dc
                    k = rr * n + cc
                    if 0 <= rr < n and 0 <= cc < n and k not in path:
                        options.append(k)
                if not options:
                    break
                path.append(options[kern.rand_int(rnd, len(options))])
            if len(path) > length + r:
                out.append(path)
                break
    return out


def arrow(a: int, b: int, n: int) -> str:
    """Pfeil vom Feld a zum Nachbarfeld b (leer, wenn b kein Nachbar ist)."""
    for dr, dc, pfeil, _ in DIRS:
        if a + dr * n + dc == b and abs(a % n - b % n) <= 1:
            return pfeil
    return ""


SPEC = spec_felder(
    "wegweiser",
    5,
    [("points", anzahl("Punkte")), ("full", anteil("ganze Wege"))],
    has_limit=False,
    sort_key=lambda r: (-r["points"], -r["full"][0]),
    columns=["Punkte", "Ganze Wege"],
    cells=lambda r: [str(r["points"]), f"{r['full'][0]}/{r['full'][1]}"],
)


# ===== Oberfläche =====
class Feld(Raetsel):
    def __init__(self, rahmen) -> None:
        super().__init__(rahmen)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.ask = text("", "big", center=True)
        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        self.bar.setRange(0, 1000)
        self.bar.setFixedHeight(8)
        self.anim = QPropertyAnimation(self.bar, b"value", self)
        self.box = QWidget()
        self.raster = QGridLayout(self.box)
        self.raster.setSpacing(5)
        for w in (self.ask, self.bar, zeile(self.box)):
            self.body.addWidget(w)
        self.body.addStretch(1)
        self.btns: list[QPushButton] = []
        self.paths: list[list[int]] = []
        self.idx = self.at = self.points = self.full = 0
        self.phase = "wait"

    def start(self, spieler: Spieler) -> str | None:
        self.spieler = spieler
        n = LEVELS[spieler.level][0]
        self.paths = generate(spieler.word, spieler.level)
        self.idx = self.points = self.full = 0
        leeren(self.raster)
        self.btns = []
        for i in range(n * n):
            b = QPushButton()
            b.setFixedSize(60, 60)
            b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            b.clicked.connect(lambda _=False, i=i: self.step(i))
            self.raster.addWidget(b, i // n, i % n)
            self.btns.append(b)
        self.playing = True
        self.setFocus()
        self._show_path()
        return None

    def _meta(self) -> None:
        self.clock.setText(str(self.points))
        self.meta.setText(
            f"{kern.level_text(self.spieler.level)}\nWeg {self.idx + 1}/{ROUNDS} · ganz {self.full}"
        )

    def _feld(self, i: int, sym: str, art: str = "") -> None:
        c = self.c
        bg = {
            "": c["cell"],
            "arrow": c["accent_soft"],
            "start": c["accent"],
            "here": c["accent"],
            "walked": c["accent_soft"],
            "goal": c["ok"],
            "bad": c["bad"],
            "was": c["lamp"],
        }[art]
        fg = c["accent_ink"] if art in ("start", "here", "goal", "bad") else c["ink"]
        self.btns[i].setText(sym)
        self.btns[i].setStyleSheet(f"padding: 0; font-size: 26px; background: {bg}; color: {fg};")

    def _clear(self) -> None:
        for i, b in enumerate(self.btns):
            self._feld(i, "")
            b.setEnabled(False)

    def _pfeile(self, ab: int, art: str) -> None:
        p, n = self.paths[self.idx], LEVELS[self.spieler.level][0]
        for k, c in enumerate(p):
            if k >= ab:
                self._feld(c, arrow(c, p[k + 1], n) if k < len(p) - 1 else "●", art)

    def _show_path(self) -> None:
        """Weg mit Pfeilen zeigen (Ziel als Punkt), dann ausblenden."""
        p = self.paths[self.idx]
        secs = LEVELS[self.spieler.level][2] + 0.4 * (len(p) - 1)
        self.phase, self.at = "show", 0
        self._meta()
        self.ask.setText(f"Einprägen! {len(p) - 1} Schritte")
        self._clear()
        self._pfeile(0, "arrow")
        self._feld(p[0], self.btns[p[0]].text(), "start")
        self.anim.stop()
        self.anim.setDuration(int(secs * 1000))
        self.anim.setStartValue(1000)
        self.anim.setEndValue(0)
        self.anim.start()
        self.spaeter(int(secs * 1000), self._walk)

    def _walk(self) -> None:
        self.phase = "walk"
        self._clear()
        for b in self.btns:
            b.setEnabled(True)
        self._feld(self.paths[self.idx][0], "", "here")
        self.ask.setText("Lauf den Weg nach!")

    def step(self, i: int) -> None:
        """Richtig, wenn i das nächste Feld des Weges ist; Nicht-Nachbarn werden übergangen."""
        if not self.playing or self.phase != "walk":
            return
        p, n = self.paths[self.idx], LEVELS[self.spieler.level][0]
        cur = p[self.at]
        if not arrow(cur, i, n):
            return
        self._feld(cur, arrow(cur, i, n), "walked")
        if i == p[self.at + 1]:
            self.at += 1
            self.points += STEP_POINTS
            letzter = self.at == len(p) - 1
            ton.play("level" if letzter else "pop", 0.9 + 0.08 * self.at)
            if letzter:
                self.points += FULL_BONUS
                self.full += 1
                self._feld(i, "●", "goal")
                self.ask.setText(f"Geschafft! +{STEP_POINTS + FULL_BONUS}")
                self._done(1100)
                return
            self._feld(i, "", "here")
        else:
            self._feld(i, "", "bad")
            ton.play("bad")
            self.ask.setText("Falscher Schritt – so ging der Weg:")
            self._pfeile(self.at + 1, "was")
            self._done(2600)
        self._meta()

    def _done(self, delay: int) -> None:
        self.phase = "wait"
        self._meta()
        self.spaeter(delay, self._weiter)

    def _weiter(self) -> None:
        self.idx += 1
        if self.idx < ROUNDS:
            self._show_path()
        else:
            self._end()

    def keyPressEvent(self, ev: QKeyEvent) -> None:  # noqa: N802 - Qt-Name
        d = next((x for x in DIRS if x[3] == ev.key()), None)
        if not self.playing or self.phase != "walk" or d is None:
            super().keyPressEvent(ev)
            return
        n = LEVELS[self.spieler.level][0]
        c = self.paths[self.idx][self.at]
        r, cc = c // n + d[0], c % n + d[1]
        if 0 <= r < n and 0 <= cc < n:
            self.step(r * n + cc)

    def _end(self) -> None:
        self.playing = False
        p = self.spieler
        self.rahmen.finish(
            title=f"{self.points} Punkte!",
            text=f"{self.full} von {ROUNDS} Wegen ganz nachgelaufen. Deine Ergebniszeile:",
            fields=[
                kern.level_text(p.level),
                f"{self.points} Punkte",
                f"{self.full}/{ROUNDS} ganze Wege",
            ],
            delay=400,
        )
