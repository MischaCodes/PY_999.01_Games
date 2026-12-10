"""Buchstabensalat – aus wenigen Buchstaben möglichst viele Wörter bilden
(Python-Fassung von src/games/buchstabensalat.html)."""

from __future__ import annotations

import random
import re
from collections import Counter
from functools import cache

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QPushButton

from spiele import kern, quellen
from spiele.bausteine import Raetsel, anteil, anzahl, knopf, leeren, spec_felder, text, zeile
from spiele.rahmen import Spieler, loesung
from spiele.texte import de_key, parse_term_text, parse_word_list
from spiele.ton import ton

# ===== Logik =====
LEVELS = {1: 6, 2: 7, 3: 8, 4: 9, 5: 10}  # Zahl der Buchstaben
MIN_WORDS, SEED_BONUS = 8, 50


@cache
def wortschatz() -> tuple[list[str], frozenset[str]]:
    """Wortliste plus alle einwortigen Begriffe (nur Buchstaben, 3–10 lang) aus begriffe.txt."""
    alle = parse_word_list(quellen.daten("woerter.txt")) + [
        t for _, t in parse_term_text(quellen.daten("begriffe.txt"))
    ]
    d = [w for w in dict.fromkeys(alle) if re.fullmatch(r"[A-ZÄÖÜ]{3,10}", w)]
    return d, frozenset(d)


def formable(w: str, pool: str) -> bool:
    """Lässt sich w aus den Buchstaben von pool bilden?"""
    return not Counter(w) - Counter(pool)


def word_points(n: int) -> int:
    return 100 if n >= 8 else [0, 0, 0, 10, 20, 35, 50, 70][n]


def generate(word: str, level: int) -> dict:
    """Zufälliges „Saatwort“ passender Länge, aus dessen Buchstaben sich mindestens MIN_WORDS
    Wörter bilden lassen; die Buchstaben werden gemischt."""
    n = LEVELS[level]
    rnd = kern.seeded("buchstabensalat", word, level)
    d, _ = wortschatz()
    best = None
    for seed in kern.shuffle([w for w in d if len(w) == n], rnd):
        alle = [w for w in d if formable(w, seed)]
        if best is None or len(alle) > len(best[1]):
            best = (seed, alle)
        if len(alle) >= MIN_WORDS:
            break
    assert best is not None
    seed, alle = best
    alle = sorted(alle, key=lambda w: (len(w), de_key(w)))
    return {"seed": seed, "all": alle, "letters": kern.shuffle(list(seed), rnd)}


SPEC = spec_felder(
    "buchstabensalat",
    5,
    [("points", anzahl("Punkte")), ("got", anteil("Wörter"))],
    sort_key=lambda r: (-r["points"], -r["got"][0]),
    columns=["Punkte", "Wörter"],
    cells=lambda r: [str(r["points"]), f"{r['got'][0]}/{r['got'][1]}"],
)


# ===== Oberfläche =====
def wortliste(woerter: list[str], art, c: dict) -> str:
    """Wörter als farbige Kästchen (Rich Text); art(w) → "seed", "found" oder "miss"."""
    farbe = {"seed": c["lamp"], "found": c["accent_soft"], "miss": c["well"]}
    teile = []
    for w in woerter:
        a = art(w)
        schrift = c["muted"] if a == "miss" else c["ink"]
        teile.append(
            f"<span style='background:{farbe[a]}; color:{schrift};'>&nbsp;{w}&nbsp;</span>"
        )
    return " ".join(teile)


class Feld(Raetsel):
    def __init__(self, rahmen) -> None:
        super().__init__(rahmen)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.current = text("", "big", center=True)
        self.kacheln = zeile()
        self.msg = text("", "err", center=True)
        self.gefunden = text("", rich=True, center=True)
        self.gefunden.setWordWrap(True)
        knoepfe = [
            knopf("Prüfen", self.submit),
            knopf("⌫", self.back),
            knopf("Mischen", self.mix),
        ]
        knoepfe[0].setObjectName("primary")
        for b in knoepfe:
            b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        for w in (self.current, self.kacheln, zeile(*knoepfe), self.msg, self.gefunden):
            self.body.addWidget(w)
        self.body.addStretch(1)
        self.puz: dict = {}
        self.picked: list[int] = []
        self.found: dict[str, None] = {}
        self.points = 0

    def start(self, spieler: Spieler) -> str | None:
        self.spieler = spieler
        self.puz = generate(spieler.word, spieler.level)
        self.picked, self.found, self.points = [], {}, 0
        self.msg.setText("")
        self.playing = True
        self._tiles()
        self._meta()
        self.starte_uhr(spieler.limit, self._end)
        self.setFocus()
        return None

    def _meta(self) -> None:
        self.standard_meta(
            f"Wörter {len(self.found)}/{len(self.puz['all'])} · Punkte {self.points}"
        )
        self.gefunden.setText(
            wortliste(
                list(self.found),
                lambda w: "seed" if len(w) == len(self.puz["seed"]) else "found",
                self.c,
            )
        )

    def _tiles(self) -> None:
        lay = self.kacheln.layout()
        leeren(lay)
        lay.addStretch(1)
        for i, ch in enumerate(self.puz["letters"]):
            b = QPushButton(ch)
            b.setFixedSize(48, 48)
            b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            b.setEnabled(i not in self.picked)
            b.setStyleSheet("padding: 0; font-size: 20px; font-weight: 700;")
            b.clicked.connect(lambda _=False, i=i: self._tipp(i))
            lay.addWidget(b)
        lay.addStretch(1)
        self.current.setText("".join(self.puz["letters"][i] for i in self.picked) or " ")

    def _tipp(self, i: int) -> None:
        self.pick(i)
        ton.play("tap", 0.8 + 0.08 * len(self.picked))

    def pick(self, i: int) -> None:
        if self.playing and i not in self.picked:
            self.picked.append(i)
            self._tiles()

    def back(self) -> None:
        if self.playing and self.picked:
            self.picked.pop()
            self._tiles()

    def mix(self) -> None:
        """Ordnet nur die Anzeige neu; angetippte Buchstaben werden zurückgelegt."""
        if self.playing:
            self.picked = []
            random.shuffle(self.puz["letters"])
            self._tiles()

    def submit(self) -> None:
        if not self.playing or not self.picked:
            return
        w = "".join(self.puz["letters"][i] for i in self.picked)
        self.picked = []
        self._tiles()

        def no(t: str) -> None:
            ton.play("bad")
            self.msg.setText(t)

        _, dict_set = wortschatz()
        if len(w) < 3:
            return no("Mindestens 3 Buchstaben.")
        if w in self.found:
            return no(f"„{w}“ hast du schon.")
        if w not in dict_set:
            return no(f"„{w}“ steht nicht in der Wortliste.")
        voll = len(w) == len(self.puz["seed"])
        ton.play("level" if voll else "coin")
        self.found[w] = None
        gain = word_points(len(w)) + (SEED_BONUS if voll else 0)
        self.points += gain
        self.msg.setText(f"+{gain} für „{w}“")
        self._meta()
        if len(self.found) == len(self.puz["all"]):
            self._end()
        return None

    def keyPressEvent(self, ev: QKeyEvent) -> None:  # noqa: N802 - Qt-Name
        mods = Qt.KeyboardModifier
        if not self.playing or ev.modifiers() & (mods.ControlModifier | mods.AltModifier):
            return super().keyPressEvent(ev)
        if ev.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            return self.submit()
        if ev.key() == Qt.Key.Key_Backspace:
            return self.back()
        ch = ev.text().upper()
        for k, x in enumerate(self.puz["letters"]):
            if len(ch) == 1 and x == ch and k not in self.picked:
                self.pick(k)
                return None
        return super().keyPressEvent(ev)

    def _end(self) -> None:
        if not self.playing:
            return
        self.playing = False
        t, p, puz = self.stop_uhr(), self.spieler, self.puz
        n = len(puz["all"])
        found = dict(self.found)

        def art(w: str) -> str:
            return "seed" if w == puz["seed"] else "found" if w in found else "miss"

        box = text(wortliste(puz["all"], art, self.c), rich=True)
        box.setWordWrap(True)
        self.rahmen.finish(
            title=f"{self.points} Punkte!",
            ok=True,
            text=f"{len(found)} von {n} Wörtern gefunden ({kern.fmt_tenths(t)}). "
            "Deine Ergebniszeile:",
            fields=[
                kern.level_text(p.level),
                kern.limit_text(p.limit),
                f"{self.points} Punkte",
                f"{len(found)}/{n} Wörter",
            ],
            extra=loesung(
                "Alle Wörter",
                "Blau: gefunden, gelb: das Wort aus allen Buchstaben, grau: nicht gefunden.",
                box,
            ),
            delay=300,
        )
