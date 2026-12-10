"""Tonfolge – eine wachsende Folge aus Farben und Tönen nachspielen
(Python-Fassung von src/games/tonfolge.html)."""

from __future__ import annotations

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor, QKeyEvent
from PySide6.QtWidgets import QGridLayout, QPushButton, QWidget

from spiele import kern
from spiele.bausteine import Raetsel, anzahl, knopf, leeren, spec_felder, text, zeile
from spiele.rahmen import Spieler
from spiele.ton import ton

# ===== Logik =====
# Stärke → (Zahl der Felder, Leuchtdauer ms, Pause ms beim Vorspielen)
LEVELS = {1: (4, 620, 220), 2: (4, 460, 170), 3: (6, 460, 170), 4: (6, 360, 140), 5: (9, 340, 130)}
MAX_LEN = 60
# Je Feld Farbe (Schlüssel der Farbtabelle), Symbol und Tonhöhe (Hz, Dur-Tonleiter)
PADS = [
    ("p1", "●", 262),
    ("p2", "▲", 294),
    ("p3", "■", 330),
    ("p5", "◆", 349),
    ("p6", "★", 392),
    ("p4", "♥", 440),
    ("accent", "✚", 494),
    ("warn", "⬟", 523),
    ("ok", "☾", 587),
]


def generate(word: str, level: int) -> list[int]:
    """Die ganze Folge steht von Anfang an fest; nie dreimal hintereinander dasselbe Feld."""
    n = LEVELS[level][0]
    rnd = kern.seeded("tonfolge", word, level)
    seq: list[int] = []
    while len(seq) < MAX_LEN:
        v = kern.rand_int(rnd, n)
        if len(seq) >= 2 and seq[-1] == v and seq[-2] == v:
            continue
        seq.append(v)
    return seq


SPEC = spec_felder(
    "tonfolge",
    5,
    [("len", anzahl("Töne"))],
    has_limit=False,
    sort_key=lambda r: -r["len"],
    columns=["Längste Folge"],
    cells=lambda r: [f"{r['len']} Töne"],
)


# ===== Oberfläche =====
class Feld(Raetsel):
    def __init__(self, rahmen) -> None:
        super().__init__(rahmen)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.state = text("", "big", center=True)
        self.pads_box = QWidget()
        self.pads = QGridLayout(self.pads_box)
        self.pads.setSpacing(10)
        self.sound = True
        self.sound_btn = knopf("🔊 Ton an", self._ton)
        self.sound_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        for w in (self.state, zeile(self.pads_box), zeile(self.sound_btn)):
            self.body.addWidget(w)
        self.body.addStretch(1)
        self.btns: list[QPushButton] = []
        self.seq: list[int] = []
        self.length = self.pos = self.best = 0
        self.listening = False

    def _ton(self) -> None:
        self.sound = not self.sound
        self.sound_btn.setText("🔊 Ton an" if self.sound else "🔇 Ton aus")

    def start(self, spieler: Spieler) -> str | None:
        self.spieler = spieler
        n = LEVELS[spieler.level][0]
        self.seq = generate(spieler.word, spieler.level)
        self.length, self.best = 1, 0
        leeren(self.pads)
        self.btns = []
        cols = 2 if n == 4 else 3
        for i, (_, sym, _) in enumerate(PADS[:n]):
            b = QPushButton(sym)
            b.setFixedSize(110, 110)
            b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            b.pressed.connect(lambda i=i: self.press(i))
            self.pads.addWidget(b, i // cols, i % cols)
            self.btns.append(b)
            self._leuchten(i, False)
        self.clock.setText("0")
        self.meta.setText(kern.level_text(spieler.level))
        self.playing = True
        self.setFocus()
        self.spaeter(700, self._play_back)
        return None

    def _leuchten(self, i: int, an: bool) -> None:
        """Aus: Grundfarbe; an: heller mit Rahmen (Qt-Stylesheets kennen keine Deckkraft)."""
        farbe = QColor(self.c[PADS[i][0]])
        if an:
            farbe = farbe.lighter(150)
        rand = f"border: 4px solid {self.c['ink']};" if an else "border: 4px solid transparent;"
        self.btns[i].setStyleSheet(
            f"padding: 0; font-size: 40px; color: white; background: {farbe.name()}; {rand}"
            " border-radius: 14px;"
        )

    def _flash(self, i: int, ms: int) -> None:
        """Feld i kurz leuchten lassen (mit Ton)."""
        self._leuchten(i, True)
        if self.sound:
            ton.play("pad", PADS[i][2])
        gen = self._gen
        QTimer.singleShot(ms, self, lambda: gen == self._gen and self._leuchten(i, False))

    def _play_back(self) -> None:
        """Die ersten len Töne vorspielen, danach ist der Spieler dran."""
        _, on, gap = LEVELS[self.spieler.level]
        self.listening, self.pos = False, 0
        self.meta.setText(f"{kern.level_text(self.spieler.level)}\nFolge mit {self.length} Tönen")
        self.state.setText("Gut zuhören …")
        for k in range(self.length):
            self.spaeter(k * (on + gap), lambda k=k: self._flash(self.seq[k], on))
        self.spaeter(self.length * (on + gap), self._dran)

    def _dran(self) -> None:
        self.listening = True
        self.state.setText("Du bist dran!")

    def press(self, i: int) -> None:
        if not self.playing or not self.listening:
            return
        self._flash(i, 220)
        if i != self.seq[self.pos]:
            self._end(True)
            return
        self.pos += 1
        if self.pos < self.length:
            return
        self.best = self.length
        self.clock.setText(str(self.best))
        self.listening = False
        self.state.setText("Richtig!")
        if self.length >= MAX_LEN:
            self._end(False)
            return
        self.length += 1
        self.spaeter(900, self._play_back)

    def keyPressEvent(self, ev: QKeyEvent) -> None:  # noqa: N802 - Qt-Name
        t = ev.text()
        if self.playing and t.isdigit() and 1 <= int(t) <= len(self.btns):
            self.press(int(t) - 1)
        else:
            super().keyPressEvent(ev)

    def _end(self, falsch: bool) -> None:
        if not self.playing:
            return
        if falsch:
            richtig = self.seq[self.pos]
            self.state.setText(f"Leider falsch – richtig wäre {PADS[richtig][1]} gewesen.")
            self._flash(richtig, 900)
        self.playing = self.listening = False
        p = self.spieler
        self.rahmen.finish(
            title=f"{self.best} {'Ton' if self.best == 1 else 'Töne'} gemerkt!",
            text="Deine längste richtig nachgespielte Folge. Deine Ergebniszeile:",
            fields=[kern.level_text(p.level), f"{self.best} Töne"],
            delay=1600,
        )
