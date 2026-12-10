"""Blitzbild – Symbole kurz einprägen und wiederfinden
(Python-Fassung von src/games/blitzbild.html)."""

from __future__ import annotations

from PySide6.QtCore import QElapsedTimer, QPropertyAnimation
from PySide6.QtWidgets import QGridLayout, QProgressBar, QPushButton, QWidget

from spiele import kern
from spiele.bausteine import Raetsel, anteil, anzahl, leeren, spec_felder, text, zeile
from spiele.rahmen import Spieler
from spiele.ton import ton

# ===== Logik =====
# Stärke → (Rastergröße n, Zahl der Symbole k, Sekunden zum Einprägen)
LEVELS = {1: (3, 3, 4), 2: (4, 4, 4), 3: (4, 5, 3.5), 4: (5, 6, 3.5), 5: (5, 8, 3)}
ROUNDS, HIT_POINTS, FAST_BONUS, FAST_MS = 5, 10, 5, 3000
SYMBOLS = ["★", "●", "▲", "■", "◆", "♥", "☀", "☂", "♪", "✿", "☾", "⚑"]


def generate(word: str, level: int) -> list[dict]:
    """Fünf Bilder: je Bild k verschiedene Symbole auf k zufälligen Feldern, dazu die Reihenfolge
    der Fragen. ``at``: Symbol → Feld (in der Reihenfolge der Symbole)."""
    n, k, _ = LEVELS[level]
    rnd = kern.seeded("blitzbild", word, level)
    out = []
    for _ in range(ROUNDS):
        syms = kern.shuffle(SYMBOLS[:], rnd)[:k]
        cells = kern.shuffle(list(range(n * n)), rnd)[:k]
        out.append({"at": dict(zip(syms, cells, strict=True)), "order": kern.shuffle(syms[:], rnd)})
    return out


SPEC = spec_felder(
    "blitzbild",
    5,
    [("points", anzahl("Punkte")), ("ok", anteil("richtig"))],
    has_limit=False,
    sort_key=lambda r: (-r["points"], -r["ok"][0]),
    columns=["Punkte", "Richtig"],
    cells=lambda r: [str(r["points"]), f"{r['ok'][0]}/{r['ok'][1]}"],
)


# ===== Oberfläche =====
class Feld(Raetsel):
    def __init__(self, rahmen) -> None:
        super().__init__(rahmen)
        self.ask = text("", "big", center=True)
        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        self.bar.setRange(0, 1000)
        self.bar.setFixedHeight(8)
        self.anim = QPropertyAnimation(self.bar, b"value", self)
        self.raster_box = QWidget()
        self.raster = QGridLayout(self.raster_box)
        self.raster.setSpacing(6)
        for w in (self.ask, self.bar, zeile(self.raster_box)):
            self.body.addWidget(w)
        self.body.addStretch(1)
        self.asked = QElapsedTimer()
        self.btns: list[QPushButton] = []
        self.rounds: list[dict] = []
        self.idx = self.q = self.points = self.right = self.total = 0
        self.phase = "wait"

    def start(self, spieler: Spieler) -> str | None:
        self.spieler = spieler
        n = LEVELS[spieler.level][0]
        self.rounds = generate(spieler.word, spieler.level)
        self.idx = self.points = self.right = self.total = 0
        leeren(self.raster)
        self.btns = []
        for i in range(n * n):
            b = QPushButton()
            b.setFixedSize(68, 68)
            b.clicked.connect(lambda _=False, i=i: self.tap(i))
            self.raster.addWidget(b, i // n, i % n)
            self.btns.append(b)
        self.playing = True
        self._show_round()
        return None

    def _meta(self) -> None:
        self.clock.setText(str(self.points))
        self.meta.setText(
            f"{kern.level_text(self.spieler.level)}\n"
            f"Bild {self.idx + 1}/{ROUNDS} · richtig {self.right}"
        )

    def _knopf(self, b: QPushButton, sym: str, art: str = "") -> None:
        c = self.c
        bg = {"": c["cell"], "ok": c["ok"], "bad": c["bad"], "was": c["lamp"]}[art]
        fg = c["ink"] if art in ("", "was") else c["accent_ink"]
        b.setText(sym)
        b.setStyleSheet(f"padding: 0; font-size: 30px; background: {bg}; color: {fg};")

    def _show_round(self) -> None:
        """Bild zeigen; der Balken läuft in der Einprägezeit ab, dann beginnen die Fragen."""
        r = self.rounds[self.idx]
        show = LEVELS[self.spieler.level][2]
        self.phase, self.q = "show", 0
        self._meta()
        self.ask.setText("Einprägen!")
        for b in self.btns:
            self._knopf(b, "")
            b.setEnabled(False)
        for s, i in r["at"].items():
            self._knopf(self.btns[i], s)
        self.anim.stop()
        self.anim.setDuration(int(show * 1000))
        self.anim.setStartValue(1000)
        self.anim.setEndValue(0)
        self.anim.start()
        self.spaeter(int(show * 1000), self._ask_next)

    def _ask_next(self) -> None:
        r = self.rounds[self.idx]
        self.phase = "ask"
        for b in self.btns:
            self._knopf(b, "")
            b.setEnabled(True)
        self.ask.setText(f"Wo war {r['order'][self.q]} ?")
        self.asked.start()

    def tap(self, i: int) -> None:
        """Richtig → Punkte (plus Schnelligkeitsbonus), falsch → richtiges Feld zeigen."""
        if not self.playing or self.phase != "ask":
            return
        r = self.rounds[self.idx]
        sym = r["order"][self.q]
        goal = r["at"][sym]
        ok = i == goal
        self.phase = "wait"
        self.total += 1
        self._knopf(self.btns[i], sym if ok else "", "ok" if ok else "bad")
        ton.play("good" if ok else "bad", 1 + 0.05 * self.q if ok else 1)
        if not ok:
            self._knopf(self.btns[goal], sym, "was")
        else:
            fast = max(0, 1 - self.asked.elapsed() / FAST_MS)
            self.points += HIT_POINTS + kern.js_round(FAST_BONUS * fast)
            self.right += 1
            self._meta()
        self.spaeter(500 if ok else 1200, self._weiter)

    def _weiter(self) -> None:
        self.q += 1
        if self.q < len(self.rounds[self.idx]["order"]):
            self._ask_next()
            return
        self.idx += 1
        if self.idx < ROUNDS:
            self._show_round()
        else:
            self._end()

    def _end(self) -> None:
        self.playing = False
        p = self.spieler
        self.rahmen.finish(
            title=f"{self.points} Punkte!",
            text=f"{self.right} von {self.total} Symbolen richtig gefunden. Deine Ergebniszeile:",
            fields=[
                kern.level_text(p.level),
                f"{self.points} Punkte",
                f"{self.right}/{self.total} richtig",
            ],
            delay=400,
        )
