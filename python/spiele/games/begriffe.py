"""Begriffe raten – Buchstabe für Buchstabe (Python-Fassung von src/games/begriffe.html)."""

from __future__ import annotations

from functools import cache

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QGridLayout, QPushButton, QWidget

from spiele import kern, quellen
from spiele.bausteine import Raetsel, anteil, anzahl, knopf, satz_quelle, spec_felder, tabelle, text
from spiele.rahmen import Spieler, loesung
from spiele.texte import parse_term_text
from spiele.ton import ton

# ===== Logik =====
DEFAULT_COUNT, MAX_WRONG = 5, 6
LETTERS = "ABCDEFGHIJKLMNOPQRSTUVWXYZÄÖÜ"  # alles andere ist von Anfang an sichtbar
LAYOUTS = {
    "qwertz": ("QWERTZ", ["QWERTZUIOPÜ", "ASDFGHJKLÖÄ", "YXCVBNM"]),
    "abc": ("ABC", ["ABCDEFGHIJ", "KLMNOPQRST", "UVWXYZÄÖÜ"]),
}


@cache
def saetze() -> tuple[list[tuple[str, str]], list[tuple[str, str]]]:
    return (
        parse_term_text(quellen.daten("begriffe.txt")),
        parse_term_text(quellen.daten("begriffe_eigene.txt")),
    )


def term_source(word: str) -> tuple[str, list, int] | str:
    std, own = saetze()
    return satz_quelle(word, std, own, DEFAULT_COUNT, "Begriffe", "begriffe_eigene.txt")


def generate(word: str, src: tuple[str, list, int]) -> list[tuple[str, str]]:
    """Satz mit dem Codewort mischen und die ersten count nehmen."""
    tag, liste, count = src
    return kern.shuffle(liste[:], kern.seeded("begriffe", word, tag))[:count]


def term_points(wrong: int) -> int:
    return max(10, 100 - 15 * wrong)


SPEC = spec_felder(
    "begriffe",
    0,
    [("points", anzahl("Punkte")), ("got", anteil("erraten")), ("tenths", kern.parse_tenths)],
    satz="Begriffe",
    sort_key=lambda r: (-r["points"], r["tenths"]),
    columns=["Punkte", "Erraten", "Zeit"],
    cells=lambda r: [
        str(r["points"]),
        f"{r['got'][0]}/{r['got'][1]}",
        kern.fmt_tenths(r["tenths"]),
    ],
)


# ===== Oberfläche =====
TASTE = "padding: 0; font-size: 16px; font-weight: 700;"


class Feld(Raetsel):
    layout_name = "qwertz"  # gilt für alle Spiele bis zum Programmende

    def __init__(self, rahmen) -> None:
        super().__init__(rahmen)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.topic = text("", "hint", center=True)
        self.term = text("", "big", center=True)
        self.term.setStyleSheet("letter-spacing: 4px;")
        self.lives = text("", rich=True, center=True)
        self.tasten = QWidget()
        self.raster = QGridLayout(self.tasten)
        self.raster.setSpacing(4)
        self.keys: dict[str, QPushButton] = {}
        for ch in LETTERS:
            b = QPushButton(ch)
            b.setFixedSize(38, 40)
            b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            b.setStyleSheet(TASTE)
            b.clicked.connect(lambda _=False, ch=ch: self.guess(ch))
            self.keys[ch] = b
        self.umschalten = knopf("", self._umschalten)
        self.umschalten.setObjectName("linkish")
        self.umschalten.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        for w in (self.topic, self.term, self.lives, self.tasten, self.umschalten):
            self.body.addWidget(w, 0, Qt.AlignmentFlag.AlignHCenter)
        self.body.addStretch(1)
        self._anordnen()
        self.terms: list[tuple[str, str]] = []
        self.results: list[bool] = []
        self.guessed: set[str] = set()
        self.idx = self.wrong = self.points = self.got = 0
        self.tag = ""
        self.busy = False

    def _anordnen(self) -> None:
        """Dieselben Knöpfe in Reihen der gewählten Anordnung setzen."""
        for b in self.keys.values():
            self.raster.removeWidget(b)
        for r, reihe in enumerate(LAYOUTS[Feld.layout_name][1]):
            for c, ch in enumerate(reihe):
                self.raster.addWidget(self.keys[ch], r, c)
        other = "abc" if Feld.layout_name == "qwertz" else "qwertz"
        self.umschalten.setText(f"⌨ Auf {LAYOUTS[other][0]} umschalten")

    def _umschalten(self) -> None:
        Feld.layout_name = "abc" if Feld.layout_name == "qwertz" else "qwertz"
        self._anordnen()

    def start(self, spieler: Spieler) -> str | None:
        src = term_source(spieler.word)
        if isinstance(src, str):
            return src
        self.spieler = spieler
        self.tag = f"{src[2]} Begriffe {src[0]}"
        self.terms = generate(spieler.word, src)
        self.idx = self.points = self.got = 0
        self.results = []
        self.playing = True
        self._start_term()
        self.starte_uhr(spieler.limit, self._end)
        self.setFocus()
        return None

    def _start_term(self) -> None:
        self.guessed, self.wrong, self.busy = set(), 0, False
        for b in self.keys.values():
            b.setEnabled(True)
            b.setStyleSheet(TASTE)
        self.topic.setText("Thema: " + self.terms[self.idx][0])
        self.term.setStyleSheet("letter-spacing: 4px;")
        self._draw()

    def _solved(self) -> bool:
        return all(ch not in LETTERS or ch in self.guessed for ch in self.terms[self.idx][1])

    def _draw(self, reveal: bool = False) -> None:
        self.meta.setText(
            f"{self.tag} · {kern.limit_text(self.spieler.limit)}\n"
            f"Begriff {self.idx + 1}/{len(self.terms)} · Punkte {self.points}"
        )
        self.term.setText(
            "".join(
                ch if ch not in LETTERS or ch in self.guessed or reveal else "_"
                for ch in self.terms[self.idx][1]
            )
        )
        self.lives.setText(
            f"Fehler: <b style='color:{self.c['bad']};'>{'✕' * self.wrong}</b>"
            + "·" * (MAX_WRONG - self.wrong)
        )

    def guess(self, ch: str) -> None:
        if not self.playing or self.busy or ch in self.guessed:
            return
        self.guessed.add(ch)
        hit = ch in self.terms[self.idx][1]
        b = self.keys[ch]
        b.setEnabled(False)
        farbe = self.c["ok"] if hit else self.c["bad"]
        b.setStyleSheet(f"{TASTE} background: {farbe}; color: {self.c['accent_ink']};")
        if not hit:
            self.wrong += 1
        ton.play("pop" if hit else "bad", 1 + 0.1 * len(self.guessed) % 5 if hit else 1)
        self._draw()
        if self._solved():
            self._next(True)
        elif self.wrong >= MAX_WRONG:
            self._next(False)

    def _next(self, ok: bool) -> None:
        self.busy = True
        self.results.append(ok)
        if ok:
            self.points += term_points(self.wrong)
            self.got += 1
            ton.play("coin")
        else:
            ton.play("lose")
        self._draw(reveal=True)
        self.term.setStyleSheet(
            f"letter-spacing: 4px; color: {self.c['ok'] if ok else self.c['bad']};"
        )
        QTimer.singleShot(1300, self, self._weiter)

    def _weiter(self) -> None:
        if not self.playing:
            return
        self.idx += 1
        if self.idx < len(self.terms):
            self._start_term()
        else:
            self._end()

    def keyPressEvent(self, ev: QKeyEvent) -> None:  # noqa: N802 - Qt-Name
        mods = Qt.KeyboardModifier
        ch = ev.text().upper()
        frei = not ev.modifiers() & (mods.ControlModifier | mods.AltModifier)
        if self.playing and frei and len(ch) == 1 and ch in LETTERS:
            self.guess(ch)
        else:
            super().keyPressEvent(ev)

    def _end(self) -> None:
        if not self.playing:
            return
        self.playing = False
        t, p, c = self.stop_uhr(), self.spieler, self.c
        zeilen, farben = [], []
        for i, (topic, term) in enumerate(self.terms):
            r = self.results[i] if i < len(self.results) else None
            zeilen.append([topic, term, "–" if r is None else "✓" if r else "✗"])
            farben.append([None, None, None if r is None else c["ok"] if r else c["bad"]])
        n = len(self.terms)
        self.rahmen.finish(
            title=f"{self.points} Punkte!",
            text=f"{self.got} von {n} Begriffen erraten in {kern.fmt_tenths(t)}. "
            "Deine Ergebniszeile:",
            fields=[
                self.tag,
                kern.limit_text(p.limit),
                f"{self.points} Punkte",
                f"{self.got}/{n} erraten",
                kern.fmt_tenths(t),
            ],
            extra=loesung("Lösung", "", tabelle(["Thema", "Begriff", "Erraten"], zeilen, farben)),
            delay=300,
        )
