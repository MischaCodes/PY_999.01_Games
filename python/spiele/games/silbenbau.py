"""Silbenbau – aus Silben Wörter bauen (Python-Fassung von src/games/silbenbau.html)."""

from __future__ import annotations

import re
from functools import cache

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QPushButton

from spiele import kern, quellen
from spiele.bausteine import (
    Raetsel,
    anzahl,
    fluss,
    knopf,
    leeren,
    spec_felder,
    tabelle,
    text,
    zeile,
)
from spiele.rahmen import Spieler, loesung
from spiele.texte import zeilen
from spiele.ton import ton

# ===== Logik =====
LEVELS = {1: (3, 2), 2: (4, 2), 3: (5, 4), 4: (6, 4), 5: (7, 4)}  # (Wörter je Runde, max. Silben)
ROUNDS, SYL_POINTS, CLEAR_BONUS = 8, 20, 50


def parse_syllables(t: str) -> list[dict]:
    """silben.txt: Wörter mit Bindestrichen („BLU-ME“) → [{word, syl: [Silbe, …]}, …]."""
    out, seen = [], set()
    for line in zeilen(t):
        for w in re.split(r"[\s,]+", line):
            syl = [s for s in w.upper().split("-") if s]
            word = "".join(syl)
            if len(syl) >= 2 and word not in seen:
                seen.add(word)
                out.append({"word": word, "syl": syl})
    return out


@cache
def wortliste() -> tuple[list[dict], frozenset[str]]:
    words = parse_syllables(quellen.daten("silben.txt"))
    return words, frozenset(w["word"] for w in words)


def generate(word: str, level: int) -> list[dict]:
    """Runde r: k verschiedene Wörter (nicht aus früheren Runden), ihre Silben gemischt."""
    k, mx = LEVELS[level]
    rnd = kern.seeded("silbenbau", word, level)
    pool = kern.shuffle([w for w in wortliste()[0] if len(w["syl"]) <= mx], rnd)
    out = []
    for r in range(ROUNDS):
        words = pool[r * k : r * k + k]
        out.append(
            {"words": words, "tiles": kern.shuffle([s for w in words for s in w["syl"]], rnd)}
        )
    return [r for r in out if len(r["words"]) == k]


SPEC = spec_felder(
    "silbenbau",
    5,
    [("points", anzahl("Punkte")), ("words", anzahl("Wörter")), ("tenths", kern.parse_tenths)],
    sort_key=lambda r: (-r["points"], r["tenths"]),
    columns=["Punkte", "Wörter", "Zeit"],
    cells=lambda r: [str(r["points"]), str(r["words"]), kern.fmt_tenths(r["tenths"])],
)


# ===== Oberfläche =====
class Feld(Raetsel):
    def __init__(self, rahmen) -> None:
        super().__init__(rahmen)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.score = text("0", "big", center=True)
        self.bau = text("", "big", center=True)
        self.kacheln = fluss()
        self.gain = text("", center=True)
        self.found_lbl = text("", center=True)
        knoepfe = [
            knopf("Prüfen", self.check),
            knopf("⌫ Silbe", self.back),
            knopf("Leeren", self.clear),
            knopf("Neue Silben", self.skip),
        ]
        knoepfe[0].setObjectName("primary")
        for b in knoepfe:
            b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        for w in (self.score, self.bau, self.kacheln, zeile(*knoepfe), self.gain, self.found_lbl):
            self.body.addWidget(w)
        self.body.addStretch(1)
        self.rounds: list[dict] = []
        self.btns: list[QPushButton] = []
        self.gone: set[int] = set()
        self.pick: list[int] = []
        self.found: list[list[str]] = []
        self.idx = self.points = self.words = 0
        self.busy = False

    def start(self, spieler: Spieler) -> str | None:
        self.spieler = spieler
        self.rounds = generate(spieler.word, spieler.level)
        self.idx = self.points = self.words = 0
        self.found = []
        self.playing = True
        self._show_round()
        self.starte_uhr(spieler.limit, self._end)
        self.setFocus()
        return None

    def _meta(self) -> None:
        self.standard_meta(f"Runde {self.idx + 1}/{len(self.rounds)} · Wörter {self.words}")
        self.score.setText(str(self.points))

    def _gain(self, t: str, ok: bool | None) -> None:
        farbe = "" if ok is None else self.c["ok"] if ok else self.c["bad"]
        self.gain.setStyleSheet(f"font-weight: 700; color: {farbe};")
        self.gain.setText(t)

    def _show_round(self) -> None:
        r = self.rounds[self.idx]
        self.busy, self.gone, self.pick = False, set(), []
        self.found.append([])
        self._gain("", None)
        lay = self.kacheln.layout()
        leeren(lay)
        self.btns = []
        for i, s in enumerate(r["tiles"]):
            b = QPushButton(s)
            b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            b.setMinimumHeight(44)
            b.clicked.connect(lambda _=False, i=i: self.tap(i))
            self.btns.append(b)
            lay.addWidget(b)
        self._draw()

    def _draw(self) -> None:
        tiles, c = self.rounds[self.idx]["tiles"], self.c
        self.bau.setText("".join(tiles[i] for i in self.pick) or " ")
        for i, b in enumerate(self.btns):
            b.setEnabled(i not in self.gone)
            if i in self.gone:
                b.setStyleSheet(f"font-size: 18px; color: {c['line']};")
            elif i in self.pick:
                b.setStyleSheet(f"font-size: 18px; background: {c['accent_soft']};")
            else:
                b.setStyleSheet("font-size: 18px; font-weight: 700;")
        f = self.found[self.idx]
        self.found_lbl.setText(f"Gefunden: {', '.join(f)}" if f else "")
        self._meta()

    def tap(self, i: int) -> None:
        """Kachel ans Wort hängen oder, wenn sie schon drin ist, das Wort bis dorthin kürzen."""
        if not self.playing or self.busy or i in self.gone:
            return
        k = self.pick.index(i) if i in self.pick else -1
        if k >= 0:
            del self.pick[k:]
        else:
            self.pick.append(i)
        ton.play("drop" if k >= 0 else "tap", 0.8 + 0.1 * len(self.pick))
        self._draw()

    def check(self) -> None:
        if not self.playing or self.busy or not self.pick:
            return
        tiles = self.rounds[self.idx]["tiles"]
        w = "".join(tiles[i] for i in self.pick)
        if len(self.pick) < 2 or w not in wortliste()[1] or w in self.found[self.idx]:
            ton.play("bad")
            kurz = len(self.pick) < 2
            self._gain(
                "Ein Wort braucht mindestens zwei Silben." if kurz else "Kein Wort aus der Liste.",
                False,
            )
            return
        gain = SYL_POINTS * len(self.pick)
        self.gone.update(self.pick)
        self.found[self.idx].append(w)
        self.words += 1
        self.points += gain
        self.pick = []
        alle = len(self.gone) == len(self.btns)
        ton.play("level" if alle else "coin")
        msg = f"+{gain} für {w}"
        if alle:
            self.points += CLEAR_BONUS
            msg += f" – alle Silben verbaut, +{CLEAR_BONUS}"
            self._next_round(1400)
        self._gain(msg, True)
        self._draw()

    def back(self) -> None:
        if self.playing and not self.busy and self.pick:
            self.pick.pop()
            self._draw()

    def clear(self) -> None:
        if self.playing and not self.busy:
            self.pick = []
            self._draw()

    def skip(self) -> None:
        if not self.playing or self.busy:
            return
        gesucht = ", ".join("-".join(w["syl"]) for w in self.rounds[self.idx]["words"])
        self._gain(f"Gesucht waren: {gesucht}", None)
        self._next_round(2200)

    def _next_round(self, delay: int) -> None:
        self.busy = True
        QTimer.singleShot(delay, self, self._weiter)

    def _weiter(self) -> None:
        if not self.playing:
            return
        self.idx += 1
        if self.idx < len(self.rounds):
            self._show_round()
        else:
            self._end()

    def keyPressEvent(self, ev: QKeyEvent) -> None:  # noqa: N802 - Qt-Name
        if self.playing and ev.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.check()
        elif self.playing and ev.key() == Qt.Key.Key_Backspace:
            self.back()
        else:
            super().keyPressEvent(ev)

    def _end(self) -> None:
        if not self.playing:
            return
        self.playing = False
        t, p = self.stop_uhr(), self.spieler
        zeilen_ = [
            [
                str(i + 1),
                ", ".join("-".join(w["syl"]) for w in self.rounds[i]["words"]),
                ", ".join(f) or "–",
            ]
            for i, f in enumerate(self.found)
        ]
        n = len(self.rounds)
        self.rahmen.finish(
            title=f"{self.points} Punkte!",
            ok=self.idx >= n,
            text=("Zeit abgelaufen. " if self.idx < n else "")
            + f"{self.words} {'Wort' if self.words == 1 else 'Wörter'} gebaut. "
            "Deine Ergebniszeile:",
            fields=[
                kern.level_text(p.level),
                kern.limit_text(p.limit),
                f"{self.points} Punkte",
                f"{self.words} Wörter",
                kern.fmt_tenths(t),
            ],
            extra=loesung(
                "Gesuchte Wörter",
                "Es zählte jedes Wort aus der Liste, nicht nur die gesuchten.",
                tabelle(["Runde", "Gesucht", "Gefunden"], zeilen_),
            ),
            delay=300,
        )
