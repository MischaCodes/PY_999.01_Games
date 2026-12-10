"""Zahlenmauer – jeder Stein ist die Summe der beiden darunter
(Python-Fassung von src/games/zahlenmauer.html)."""

from __future__ import annotations

import re

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QLabel, QLineEdit, QVBoxLayout, QWidget

from spiele import kern
from spiele.bausteine import Raetsel, leeren, spec_anteil
from spiele.rahmen import Spieler, loesung
from spiele.ton import ton

# ===== Logik =====
# Stein k = r * rows + i: Reihe r (0 = unten), Platz i in der Reihe.
LEVELS = {1: (4, 9), 2: (5, 9), 3: (6, 12), 4: (7, 9), 5: (8, 9)}  # Reihen, größte Zahl unten


def triples(rows: int) -> list[tuple[int, int, int]]:
    """Alle Dreiergruppen (links unten, rechts unten, darüber)."""
    return [
        ((r - 1) * rows + i, (r - 1) * rows + i + 1, r * rows + i)
        for r in range(1, rows)
        for i in range(rows - r)
    ]


def solvable(rows: int, known: list[int], alle: list[int]) -> bool:
    """Lässt sich alles ohne Raten ausrechnen (je Dreiergruppe fehlt höchstens einer)?"""
    k, tr = set(known), triples(rows)
    changed = True
    while changed:
        changed = False
        for t in tr:
            miss = [x for x in t if x not in k]
            if len(miss) == 1:
                k.add(miss[0])
                changed = True
    return len(k) == len(alle)


def generate(word: str, level: int) -> dict:
    """Unterste Reihe zufällig, darüber die Summen; dann möglichst wenige Steine vorgeben."""
    rows, mx = LEVELS[level]
    rnd = kern.seeded("zahlenmauer", word, level)
    val: dict[int, int] = {i: 1 + kern.rand_int(rnd, mx) for i in range(rows)}
    for r in range(1, rows):
        for i in range(rows - r):
            val[r * rows + i] = val[(r - 1) * rows + i] + val[(r - 1) * rows + i + 1]
    alle = sorted(val)  # Object.keys liefert Zahlen-Schlüssel aufsteigend
    given: list[int] = []
    for c in kern.shuffle(alle[:], rnd):
        given.append(c)
        if solvable(rows, given, alle):
            break
    for c in kern.shuffle(given[:], rnd):
        t = [x for x in given if x != c]
        if solvable(rows, t, alle):
            given = t
    return {"rows": rows, "val": val, "given": given}


SPEC = spec_anteil("zahlenmauer", 5, "Steine richtig", "Richtig")


# ===== Oberfläche =====
class Feld(Raetsel):
    def __init__(self, rahmen) -> None:
        super().__init__(rahmen)
        self.wall = QVBoxLayout()
        self.wall.setSpacing(4)
        self.body.addLayout(self.wall)
        self.body.addStretch(1)
        self.inputs: dict[int, QLineEdit] = {}

    def _brick(self, w: QWidget, rows: int, art: str) -> QWidget:
        c = self.c
        bg = {
            "fixed": c["accent_soft"],
            "open": c["cell"],
            "new": c["ok"],
            "miss": c["bad"],
            "bad": c["bad"],
        }[art]
        fg = c["accent_ink"] if art in ("new", "miss") else c["ink"]
        w.setFixedSize(max(44, 360 // rows), 40)
        w.setStyleSheet(
            f"background: {bg}; color: {fg}; border: 1px solid {c['line']};"
            " border-radius: 6px; font-size: 17px; font-weight: 700;"
        )
        if isinstance(w, (QLabel, QLineEdit)):
            w.setAlignment(Qt.AlignmentFlag.AlignCenter)
        return w

    def _mauer(self, layout: QVBoxLayout, puz: dict, inhalt) -> None:
        rows = puz["rows"]
        for r in range(rows - 1, -1, -1):
            row = QHBoxLayout()
            row.setSpacing(4)
            row.addStretch(1)
            for i in range(rows - r):
                row.addWidget(inhalt(r * rows + i))
            row.addStretch(1)
            layout.addLayout(row)

    def start(self, spieler: Spieler) -> str | None:
        self.spieler = spieler
        self.puz = generate(spieler.word, spieler.level)
        self.given = set(self.puz["given"])
        self.inputs = {}
        self.bad_before = 0
        leeren(self.wall)

        def stein(k: int) -> QWidget:
            if k in self.given:
                return self._brick(QLabel(str(self.puz["val"][k])), self.puz["rows"], "fixed")
            e = QLineEdit()
            e.setMaxLength(4)
            e.textEdited.connect(lambda t, e=e: self._eingabe(e, t))
            self.inputs[k] = e
            return self._brick(e, self.puz["rows"], "open")

        self._mauer(self.wall, self.puz, stein)
        self.standard_meta()
        self.playing = True
        self.starte_uhr(spieler.limit, lambda: self._end(False))
        if self.inputs:
            next(iter(self.inputs.values())).setFocus()
        return None

    def _eingabe(self, e: QLineEdit, t: str) -> None:
        nur = re.sub(r"\D", "", t)
        if nur != t:
            e.setText(nur)
        self._check()

    def _wert(self, k: int) -> int | None:
        if k in self.given:
            return self.puz["val"][k]
        t = self.inputs[k].text()
        return int(t) if t else None

    def _richtig(self) -> int:
        return sum(
            1 for k, e in self.inputs.items() if e.text() and int(e.text()) == self.puz["val"][k]
        )

    def _check(self) -> None:
        if not self.playing:
            return
        bad: set[int] = set()
        for t in triples(self.puz["rows"]):
            a, b, c = (self._wert(k) for k in t)
            if a is not None and b is not None and c is not None and a + b != c:
                bad.update(t)
        for k, e in self.inputs.items():
            self._brick(e, self.puz["rows"], "bad" if k in bad else "open")
        if len(bad) > self.bad_before:
            ton.play("bad")
        self.bad_before = len(bad)
        if self._richtig() == len(self.inputs):
            self._end(True)

    def _end(self, solved: bool) -> None:
        if not self.playing:
            return
        self.playing = False
        t, p, right = self.stop_uhr(), self.spieler, self._richtig()
        for e in self.inputs.values():
            e.setReadOnly(True)
        sol = QWidget()
        sol.setObjectName("flach")
        lay = QVBoxLayout(sol)
        lay.setSpacing(3)

        def stein(k: int) -> QWidget:
            e = self.inputs.get(k)
            art = (
                "fixed"
                if e is None
                else ("new" if e.text() and int(e.text()) == self.puz["val"][k] else "miss")
            )
            return self._brick(QLabel(str(self.puz["val"][k])), self.puz["rows"], art)

        self._mauer(lay, self.puz, stein)
        n = len(self.inputs)
        self.rahmen.finish(
            title=f"Mauer steht in {kern.fmt_tenths(t)}!" if solved else "Zeit abgelaufen",
            ok=solved,
            text=("" if solved else f"{right} von {n} Steinen richtig. ") + "Deine Ergebniszeile:",
            fields=[
                kern.level_text(p.level),
                kern.limit_text(p.limit),
                kern.solved_text(solved, t),
                f"{right}/{n} Steine richtig",
            ],
            extra=loesung(
                "Lösung",
                "" if solved else "Grün: richtig ausgefüllt, rot: falsch oder leer gelassen.",
                sol,
            ),
            delay=1000 if solved else 400,
        )
