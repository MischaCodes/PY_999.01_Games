"""Ziffernsumme – Ziffern so eintragen, dass jede Reihe ihre Summe ergibt
(Python-Fassung von src/games/ziffernsumme.html)."""

from __future__ import annotations

import re

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QGridLayout, QLabel, QLineEdit, QWidget

from spiele import kern
from spiele.bausteine import Raetsel, leeren, spec_anteil, zeile
from spiele.rahmen import Spieler, loesung
from spiele.ton import ton

# ===== Logik =====
# Raster S×S; Zeile 0 und Spalte 0 sind immer dunkel. Helle Felder bilden waagrechte ("r") und
# senkrechte ("d") Reihen mit 2 bis MAX_RUN Feldern.
LEVELS = {1: 5, 2: 6, 3: 7, 4: 8, 5: 9}
MAX_RUN = 5


def runs_of(white: list[list[bool]], s: int) -> list[dict]:
    """Reihen: {"dir", "cells": [[r, c], …], "clue": [r, c] (dunkles Feld davor)}."""
    runs = []
    for d in ("r", "d"):
        for a in range(s):
            cur = None
            for b in range(s + 1):
                r, c = (a, b) if d == "r" else (b, a)
                if b < s and white[r][c]:
                    if cur is None:
                        cur = {
                            "dir": d,
                            "cells": [],
                            "clue": [r, c - 1] if d == "r" else [r - 1, c],
                        }
                    cur["cells"].append([r, c])
                elif cur is not None:
                    runs.append(cur)
                    cur = None
    return runs


def fill_digits(white, s: int, runs: list[dict], rnd) -> list[list[int]] | None:
    """Backtracking: Feld für Feld eine Ziffer, die in beiden Reihen des Feldes noch frei ist.
    Nach zu vielen Versuchen None (dann neues Raster)."""
    run_of: dict[tuple[int, int], list[dict]] = {}
    for run in runs:
        for r, c in run["cells"]:
            run_of.setdefault((r, c), []).append(run)
    cells = [(r, c) for r in range(s) for c in range(s) if white[r][c]]
    d = [[0] * s for _ in range(s)]
    budget = [20000]

    def go(k: int) -> bool:
        if k == len(cells):
            return True
        budget[0] -= 1
        if budget[0] < 0:
            return False
        r, c = cells[k]
        used = {d[rr][cc] for run in run_of[(r, c)] for rr, cc in run["cells"]}
        for v in kern.shuffle([1, 2, 3, 4, 5, 6, 7, 8, 9], rnd):
            if v in used:
                continue
            d[r][c] = v
            if go(k + 1):
                return True
        d[r][c] = 0
        return False

    return d if go(0) else None


def generate(word: str, level: int) -> dict:
    """Raster sprenkeln, aufräumen (Reihen der Länge 1 und zu lange Reihen auflösen), Ziffern per
    Backtracking verteilen, Summen ausrechnen."""
    s = LEVELS[level]
    rnd = kern.seeded("ziffernsumme", word, level)
    while True:
        white = [[r > 0 and c > 0 and rnd() > 0.2 for c in range(s)] for r in range(s)]
        changed = True
        while changed:
            changed = False
            for run in runs_of(white, s):
                if len(run["cells"]) == 1:
                    r, c = run["cells"][0]
                    white[r][c] = False
                    changed = True
                elif len(run["cells"]) > MAX_RUN:
                    r, c = run["cells"][len(run["cells"]) // 2]
                    white[r][c] = False
                    changed = True
        count = sum(v for row in white for v in row)
        if count < (s - 1) * (s - 1) * 0.5:
            continue
        runs = runs_of(white, s)
        digits = fill_digits(white, s, runs, rnd)
        if digits is None:
            continue
        for run in runs:
            run["sum"] = sum(digits[r][c] for r, c in run["cells"])
        return {"S": s, "white": white, "runs": runs, "digits": digits}


def run_state(run: dict, val) -> tuple[bool, bool]:
    """(ok, bad): ok = voll, ohne Doppelte, Summe stimmt; bad = Doppelte oder Summe überschritten
    bzw. bei voller Reihe falsch."""
    v = [val(r, c) for r, c in run["cells"]]
    filled = [x for x in v if x]
    total = sum(filled)
    bad = (
        len(set(filled)) != len(filled)
        or total > run["sum"]
        or (len(filled) == len(v) and total != run["sum"])
    )
    return not bad and len(filled) == len(v), bad


SPEC = spec_anteil("ziffernsumme", 5, "Summen richtig", "Summen")


# ===== Oberfläche =====
class Zelle(QLineEdit):
    """Eingabefeld mit Pfeiltasten zum nächsten hellen Feld."""

    def __init__(self, feld: Feld, r: int, c: int) -> None:
        super().__init__()
        self.feld, self.r, self.c = feld, r, c

    def keyPressEvent(self, ev: QKeyEvent) -> None:  # noqa: N802 - Qt-Name
        d = {
            Qt.Key.Key_Up: (-1, 0),
            Qt.Key.Key_Down: (1, 0),
            Qt.Key.Key_Left: (0, -1),
            Qt.Key.Key_Right: (0, 1),
        }.get(Qt.Key(ev.key()))
        if d is None:
            super().keyPressEvent(ev)
            return
        s = self.feld.puz["S"]
        rr, cc = self.r + d[0], self.c + d[1]
        while 0 <= rr < s and 0 <= cc < s:
            ziel = self.feld.inputs.get((rr, cc))
            if ziel:
                ziel.setFocus()
                ziel.selectAll()
                return
            rr, cc = rr + d[0], cc + d[1]


class Feld(Raetsel):
    def __init__(self, rahmen) -> None:
        super().__init__(rahmen)
        box = QWidget()
        self.raster = QGridLayout(box)
        self.raster.setSpacing(3)
        self.body.addWidget(zeile(box))
        self.body.addStretch(1)
        self.puz: dict = {}
        self.inputs: dict[tuple[int, int], Zelle] = {}

    def _stil(self, w: QWidget, art: str) -> QWidget:
        c = self.c
        bg = {"open": c["cell"], "bad": c["bad"], "sol": c["accent_soft"], "clue": c["muted"]}[art]
        fg = c["accent_ink"] if art == "bad" else c["panel"] if art == "clue" else c["ink"]
        w.setFixedSize(46, 46)
        w.setStyleSheet(
            f"background: {bg}; color: {fg}; border: 1px solid {c['line']};"
            " border-radius: 4px; font-size: 18px; font-weight: 700;"
        )
        if isinstance(w, (QLabel, QLineEdit)):
            w.setAlignment(Qt.AlignmentFlag.AlignCenter)
        return w

    def _hinweis(self, sums: dict) -> QLabel:
        """Dunkles Feld: Summe nach rechts oben rechts, Summe nach unten unten links."""
        rechts, unten = sums.get("r"), sums.get("d")
        lab = QLabel()
        lab.setTextFormat(Qt.TextFormat.RichText)
        if rechts or unten:
            oben = f"<div align='right'>{rechts or '&nbsp;'}</div>"
            lab.setText(f"{oben}<div align='left'>{unten or '&nbsp;'}</div>")
        self._stil(lab, "clue")
        lab.setStyleSheet(lab.styleSheet().replace("font-size: 18px", "font-size: 12px"))
        return lab

    def _zeichne(self, layout: QGridLayout, editable: bool) -> None:
        puz = self.puz
        s = puz["S"]
        sums: dict[tuple[int, int], dict] = {}
        for run in puz["runs"]:
            sums.setdefault(tuple(run["clue"]), {})[run["dir"]] = run["sum"]
        for r in range(s):
            for c in range(s):
                if not puz["white"][r][c]:
                    layout.addWidget(self._hinweis(sums.get((r, c), {})), r, c)
                elif not editable:
                    layout.addWidget(self._stil(QLabel(str(puz["digits"][r][c])), "sol"), r, c)
                else:
                    e = Zelle(self, r, c)
                    e.setMaxLength(2)
                    e.textEdited.connect(lambda t, e=e: self._eingabe(e, t))
                    self.inputs[(r, c)] = e
                    layout.addWidget(self._stil(e, "open"), r, c)

    def start(self, spieler: Spieler) -> str | None:
        self.spieler = spieler
        self.puz = generate(spieler.word, spieler.level)
        self.inputs = {}
        self.bad_before = 0
        leeren(self.raster)
        self._zeichne(self.raster, True)
        self.playing = True
        self._meta()
        self.starte_uhr(spieler.limit, lambda: self._end(False))
        if self.inputs:
            next(iter(self.inputs.values())).setFocus()
        return None

    def _meta(self) -> None:
        self.standard_meta(f"Summen richtig: {self._ok()}/{len(self.puz['runs'])}")

    def _val(self, r: int, c: int) -> int:
        t = self.inputs[(r, c)].text()
        return int(t) if t else 0

    def _ok(self) -> int:
        return sum(run_state(run, self._val)[0] for run in self.puz["runs"])

    def _eingabe(self, e: QLineEdit, t: str) -> None:
        nur = re.sub(r"[^1-9]", "", t)[-1:]
        if nur != t:
            e.setText(nur)
        self._check()

    def _check(self) -> None:
        if not self.playing:
            return
        bad = {
            (r, c)
            for run in self.puz["runs"]
            if run_state(run, self._val)[1]
            for r, c in run["cells"]
        }
        for k, e in self.inputs.items():
            self._stil(e, "bad" if k in bad else "open")
        if len(bad) > self.bad_before:
            ton.play("bad")
        self.bad_before = len(bad)
        self._meta()
        if self._ok() == len(self.puz["runs"]):
            self._end(True)

    def _end(self, solved: bool) -> None:
        if not self.playing:
            return
        self.playing = False
        t, p, ok, total = self.stop_uhr(), self.spieler, self._ok(), len(self.puz["runs"])
        for e in self.inputs.values():
            e.setReadOnly(True)
        extra = None
        if not solved:
            sol = QWidget()
            sol.setObjectName("flach")
            lay = QGridLayout(sol)
            lay.setSpacing(3)
            self._zeichne(lay, False)
            extra = loesung("Eine Lösung", "Es kann weitere richtige Lösungen geben.", zeile(sol))
        self.rahmen.finish(
            title=f"Alle Summen stimmen – {kern.fmt_tenths(t)}!" if solved else "Zeit abgelaufen",
            ok=solved,
            text=("" if solved else f"{ok} von {total} Summen richtig. ") + "Deine Ergebniszeile:",
            fields=[
                kern.level_text(p.level),
                kern.limit_text(p.limit),
                kern.solved_text(solved, t),
                f"{ok}/{total} Summen richtig",
            ],
            extra=extra,
            delay=1000 if solved else 400,
        )
