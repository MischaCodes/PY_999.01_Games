"""Farbwort – die Schriftfarbe nennen, nicht das Wort
(Python-Fassung von src/games/farbwort.html)."""

from __future__ import annotations

import re

from PySide6.QtCore import QElapsedTimer, QPropertyAnimation, Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QGridLayout, QProgressBar, QPushButton, QWidget

from spiele import kern
from spiele.bausteine import Raetsel, anteil, anzahl, leeren, spec_felder, text, zeile
from spiele.rahmen import Spieler
from spiele.ton import ton

# ===== Logik =====
# Farben in fester Reihenfolge: Name, Farbe hell, Farbe dunkel
COLORS = [
    ("ROT", "#d32f2f", "#ff5a52"),
    ("BLAU", "#1e63c6", "#5b9be0"),
    ("GRÜN", "#2e8b3a", "#4cc764"),
    ("GELB", "#c99400", "#ffd24a"),
    ("LILA", "#8e44ad", "#c08ae6"),
    ("ORANGE", "#ef7d00", "#ff9a3c"),
]
# Stärke → (Farben, Wörter, Zeit je Wort ms, Anteil Wort = Schriftfarbe)
LEVELS = {
    1: (3, 20, 3000, 0.3),
    2: (4, 24, 2600, 0.25),
    3: (4, 28, 2200, 0.2),
    4: (5, 32, 2000, 0.15),
    5: (6, 36, 1800, 0.1),
}
BASE_POINTS, FAST_POINTS = 20, 80


def generate(word: str, level: int) -> list[dict]:
    """Je Wort Farbname (word) und Schriftfarbe (ink) als Index in COLORS; nie zweimal
    hintereinander dieselbe Schriftfarbe."""
    k, count, _, same = LEVELS[level]
    rnd = kern.seeded("farbwort", word, level)
    out, last = [], -1
    for _ in range(count):
        ink = kern.rand_int(rnd, k)
        while ink == last:
            ink = kern.rand_int(rnd, k)
        w = ink
        if rnd() >= same:
            w = kern.rand_int(rnd, k)
            while w == ink:
                w = kern.rand_int(rnd, k)
        out.append({"word": w, "ink": ink})
        last = ink
    return out


def answer_points(ms: float, show: int) -> int:
    return BASE_POINTS + kern.js_round(FAST_POINTS * max(0, 1 - ms / show))


def _ms(s: str) -> int | None:
    m = re.fullmatch(r"Ø (\d+) ms", s)
    return int(m[1]) if m else None


SPEC = spec_felder(
    "farbwort",
    5,
    [("points", anzahl("Punkte")), ("ok", anteil("richtig")), ("avg", _ms)],
    has_limit=False,
    sort_key=lambda r: (-r["points"], -r["ok"][0], r["avg"]),
    columns=["Punkte", "Richtig", "Ø Antwort"],
    cells=lambda r: [str(r["points"]), f"{r['ok'][0]}/{r['ok'][1]}", f"{r['avg']} ms"],
)


# ===== Oberfläche =====
def farbe(i: int, c: dict) -> str:
    return COLORS[i][2 if c.get("dunkel") else 1]


class Feld(Raetsel):
    def __init__(self, rahmen) -> None:
        super().__init__(rahmen)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        self.bar.setRange(0, 1000)
        self.bar.setFixedHeight(8)
        self.anim = QPropertyAnimation(self.bar, b"value", self)
        self.wort = text("", center=True)
        self.box = QWidget()
        self.raster = QGridLayout(self.box)
        self.raster.setSpacing(8)
        self.gain = text("", center=True)
        for w in (self.bar, self.wort, zeile(self.box), self.gain):
            self.body.addWidget(w)
        self.body.addStretch(1)
        self.shown = QElapsedTimer()
        self.btns: list[QPushButton] = []
        self.liste: list[dict] = []
        self.i = self.points = self.right = 0
        self.sum_ms = 0.0
        self.open = False

    def _wort(self, t: str, farbe_: str = "") -> None:
        self.wort.setText(t)
        self.wort.setStyleSheet(f"font-size: 64px; font-weight: 800; color: {farbe_};")

    def start(self, spieler: Spieler) -> str | None:
        self.spieler = spieler
        k = LEVELS[spieler.level][0]
        self.liste = generate(spieler.word, spieler.level)
        self.i = self.points = self.right = 0
        self.sum_ms, self.open = 0.0, False
        self.gain.setText("")
        leeren(self.raster)
        cols = 2 if k == 4 else 3
        self.btns = []
        for j in range(k):
            b = QPushButton(f"●  {COLORS[j][0]}")
            b.setMinimumSize(150, 54)
            b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            b.clicked.connect(lambda _=False, j=j: self.answer(j))
            self.raster.addWidget(b, j // cols, j % cols)
            self.btns.append(b)
        self._knoepfe()
        self.playing = True
        self._meta()
        self.setFocus()
        self.n = 3
        self._wort("3")
        self.spaeter(700, self._tick)
        return None

    def _tick(self) -> None:
        """Countdown 3-2-1 im Wortfeld, dann geht es los."""
        self.n -= 1
        if self.n > 0:
            self._wort(str(self.n))
            ton.play("tick", 0.6)
            self.spaeter(700, self._tick)
            return
        ton.play("start")
        self._show()

    def _knoepfe(self, right: int = -1, wrong: int = -1) -> None:
        c = self.c
        for j, b in enumerate(self.btns):
            rand = (
                f"border: 3px solid {c['ok']};"
                if j == right
                else f"border: 3px solid {c['bad']};"
                if j == wrong
                else ""
            )
            b.setStyleSheet(f"font-size: 17px; font-weight: 700; color: {farbe(j, c)}; {rand}")

    def _meta(self) -> None:
        self.clock.setText(str(self.points))
        self.meta.setText(
            f"{kern.level_text(self.spieler.level)}\n"
            f"Wort {self.i + 1 if self.open else self.i}/{len(self.liste)} · richtig {self.right}"
        )

    def _show(self) -> None:
        s, show = self.liste[self.i], LEVELS[self.spieler.level][2]
        self._wort(COLORS[s["word"]][0], farbe(s["ink"], self.c))
        self._knoepfe()
        self.anim.stop()
        self.anim.setDuration(show)
        self.anim.setStartValue(1000)
        self.anim.setEndValue(0)
        self.anim.start()
        self.open = True
        self._meta()
        self.shown.start()
        nr = self.i
        self.spaeter(show, lambda: self.open and self.i == nr and self._result(-1))

    def answer(self, k: int) -> None:
        if self.playing and self.open:
            self._result(k)

    def _result(self, k: int) -> None:
        """Antwort k werten (-1 = zu langsam), kurz Rückmeldung, dann das nächste Wort."""
        self.open = False
        s, show, c = self.liste[self.i], LEVELS[self.spieler.level][2], self.c
        ms = min(self.shown.elapsed(), show)
        ok = k == s["ink"]
        self._knoepfe(s["ink"], k if k >= 0 and not ok else -1)
        ton.play("good" if ok else "bad", 0.9 + 0.3 * (1 - ms / show) if ok else 1)
        if ok:
            gain = answer_points(ms, show)
            self.points += gain
            self.right += 1
            self.sum_ms += ms
            self.gain.setStyleSheet(f"font-weight: 700; color: {c['ok']};")
            self.gain.setText(f"+{gain}")
        else:
            self.gain.setStyleSheet(f"font-weight: 700; color: {c['bad']};")
            self.gain.setText(
                "Zu langsam" if k < 0 else f"Falsch – die Schrift war {COLORS[s['ink']][0]}"
            )
        self._meta()
        self.spaeter(300 if ok else 900, self._weiter)

    def _weiter(self) -> None:
        self.i += 1
        if self.i < len(self.liste):
            self._show()
        else:
            self._end()

    def keyPressEvent(self, ev: QKeyEvent) -> None:  # noqa: N802 - Qt-Name
        t = ev.text()
        if self.playing and t.isdigit() and 1 <= int(t) <= len(self.btns):
            self.answer(int(t) - 1)
        else:
            super().keyPressEvent(ev)

    def _end(self) -> None:
        self.playing = False
        p = self.spieler
        avg = kern.js_round(self.sum_ms / self.right) if self.right else 0
        n = len(self.liste)
        self.rahmen.finish(
            title=f"{self.points} Punkte!",
            text=f"{self.right} von {n} richtig, im Schnitt nach {avg} ms. Deine Ergebniszeile:",
            fields=[
                kern.level_text(p.level),
                f"{self.points} Punkte",
                f"{self.right}/{n} richtig",
                f"Ø {avg} ms",
            ],
            delay=400,
        )
