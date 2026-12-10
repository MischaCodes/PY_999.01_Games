"""Lückentext – fehlende Wörter in Sprichwörtern ergänzen
(Python-Fassung von src/games/lueckentext.html)."""

from __future__ import annotations

import re
from dataclasses import dataclass
from functools import cache

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QLabel, QLineEdit

from spiele import kern, quellen
from spiele.bausteine import (
    Raetsel,
    anteil,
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
LEVELS = {
    1: (1, True),
    2: (2, True),
    3: (2, False),
    4: (3, False),
    5: (4, False),
}  # Stärke → (Zahl der Lücken, Anfangsbuchstabe steht da)
ROUNDS, GAP_POINTS, HINT_COST, WRONG_COST, MIN_POINTS = 6, 100, 20, 10, 20
BUCHST = "A-Za-zÄÖÜäöüß"


@cache
def proverbs() -> list[str]:
    return zeilen(quellen.daten("sprichwoerter.txt"))


def fold(s: str) -> str:
    """Vergleichsform: Großbuchstaben, Umlaute und ß ausgeschrieben (ÄPFEL = AEPFEL)."""
    s = s.strip().upper()
    for a, b in (("Ä", "AE"), ("Ö", "OE"), ("Ü", "UE"), ("ß", "SS")):
        s = s.replace(a, b)
    return s


def tokens(t: str) -> list[str]:
    """Wörter (Buchstaben) und alles dazwischen."""
    return re.findall(f"[{BUCHST}]+|[^{BUCHST}]+", t)


def generate(word: str, level: int) -> list[dict]:
    """Sechs verschiedene Sprichwörter, je so viele Lücken wie die Stärke vorgibt (höchstens so
    viele, wie es Wörter mit mindestens 4 Buchstaben hat)."""
    gaps = LEVELS[level][0]
    rnd = kern.seeded("lueckentext", word, level)
    out = []
    for t in kern.shuffle(proverbs()[:], rnd)[:ROUNDS]:
        parts = tokens(t)
        cand = [i for i, p in enumerate(parts) if re.fullmatch(f"[{BUCHST}]{{4,}}", p)]
        holes = sorted(kern.shuffle(cand, rnd)[:gaps])
        out.append({"text": t, "parts": parts, "holes": holes})
    return out


def gap_points(hints: int, wrong: int) -> int:
    return max(MIN_POINTS, GAP_POINTS - HINT_COST * hints - WRONG_COST * wrong)


SPEC = spec_felder(
    "lueckentext",
    5,
    [("points", anzahl("Punkte")), ("ok", anteil("Lücken")), ("tenths", kern.parse_tenths)],
    sort_key=lambda r: (-r["points"], r["tenths"]),
    columns=["Punkte", "Lücken", "Zeit"],
    cells=lambda r: [str(r["points"]), f"{r['ok'][0]}/{r['ok'][1]}", kern.fmt_tenths(r["tenths"])],
)


# ===== Oberfläche =====
@dataclass
class Luecke:
    edit: QLineEdit
    answer: str
    given: int
    hints: int = 0
    wrong: int = 0
    done: bool = False

    def platzhalter(self) -> str:
        return self.answer[: self.given] + "_" * (len(self.answer) - self.given)


class Feld(Raetsel):
    def __init__(self, rahmen) -> None:
        super().__init__(rahmen)
        self.satz = fluss(abstand=5)
        self.satz.setStyleSheet("font-size: 20px;")
        self.check_btn = knopf("Prüfen", self.check)
        self.check_btn.setObjectName("primary")
        self.hint_btn = knopf("Buchstabe", self.hint)
        self.skip_btn = knopf("Weiter", self.skip)
        self.gain = text("", center=True)
        for w in (self.satz, zeile(self.check_btn, self.hint_btn, self.skip_btn), self.gain):
            self.body.addWidget(w)
        self.body.addStretch(1)
        self.rounds: list[dict] = []
        self.gaps: list[Luecke] = []
        self.idx = self.points = self.filled = self.last_gap = 0
        self.busy = False

    def start(self, spieler: Spieler) -> str | None:
        self.spieler = spieler
        self.rounds = generate(spieler.word, spieler.level)
        self.idx = self.points = self.filled = 0
        self.playing = True
        self._show_round()
        self.starte_uhr(spieler.limit, self._end)
        return None

    def _meta(self) -> None:
        self.standard_meta(f"Sprichwort {self.idx + 1}/{ROUNDS} · Punkte {self.points}")

    def _gain(self, t: str, ok: bool | None) -> None:
        farbe = "" if ok is None else self.c["ok"] if ok else self.c["bad"]
        self.gain.setStyleSheet(f"font-size: 18px; font-weight: 700; color: {farbe};")
        self.gain.setText(t)

    def _show_round(self) -> None:
        r = self.rounds[self.idx]
        first = LEVELS[self.spieler.level][1]
        self.busy, self.gaps, self.last_gap = False, [], 0
        self._meta()
        self._gain("", None)
        lay = self.satz.layout()
        leeren(lay)
        # Text zwischen den Lücken: ein Baustein je Wort (samt Satzzeichen), Leerzeichen = Abstand.
        puffer = ""
        for i, t in enumerate(r["parts"]):
            if i not in r["holes"]:
                puffer += t
                continue
            for w in puffer.split():
                lay.addWidget(QLabel(w))
            puffer = ""
            e = QLineEdit()
            e.setMaxLength(len(t) + 2)
            e.setFixedWidth(int(len(t) * 15 + 26))
            g = Luecke(e, t, 1 if first else 0)
            e.setPlaceholderText(g.platzhalter())
            if g.given:
                e.setText(t[: g.given])
            e.returnPressed.connect(self.check)
            k = len(self.gaps)
            e.cursorPositionChanged.connect(lambda *_, k=k: self._fokus(k))
            self.gaps.append(g)
            lay.addWidget(e)
        for w in puffer.split():
            lay.addWidget(QLabel(w))
        for b in (self.hint_btn, self.check_btn, self.skip_btn):
            b.setEnabled(True)
        self.gaps[0].edit.setFocus()

    def _fokus(self, k: int) -> None:
        self.last_gap = k

    def check(self) -> None:
        if not self.playing or self.busy:
            return
        gain = bad = 0
        for g in self.gaps:
            if g.done or not g.edit.text().strip():
                continue
            if fold(g.edit.text()) == fold(g.answer):
                g.done = True
                g.edit.setText(g.answer)
                g.edit.setReadOnly(True)
                g.edit.setStyleSheet(f"background: {self.c['ok']}; color: {self.c['accent_ink']};")
                gain += gap_points(g.hints, g.wrong)
                self.filled += 1
            else:
                g.wrong += 1
                bad += 1
                g.edit.setStyleSheet(f"border: 2px solid {self.c['bad']};")
        self.points += gain
        self._meta()
        if gain:
            ton.play("coin")
        elif bad:
            ton.play("bad")
        self._gain(f"+{gain}" if gain else "Noch nicht richtig" if bad else "", bool(gain))
        offen = next((g for g in self.gaps if not g.done), None)
        if offen is None:
            self._next(1300)
        else:
            offen.edit.setFocus()

    def hint(self) -> None:
        """Einen Buchstaben in der zuletzt gewählten (oder ersten offenen) Lücke aufdecken."""
        if not self.playing or self.busy:
            return
        g = self.gaps[self.last_gap] if not self.gaps[self.last_gap].done else None
        g = g or next((x for x in self.gaps if not x.done), None)
        if g is None or g.given >= len(g.answer) - 1:
            return
        g.given += 1
        g.hints += 1
        g.edit.setPlaceholderText(g.platzhalter())
        g.edit.setText(g.answer[: g.given])
        g.edit.setFocus()

    def skip(self) -> None:
        if not self.playing or self.busy:
            return
        for g in self.gaps:
            if not g.done:
                g.edit.setText(g.answer)
                g.edit.setReadOnly(True)
        self._gain("Aufgelöst", False)
        self._next(1800)

    def _next(self, delay: int) -> None:
        self.busy = True
        for b in (self.hint_btn, self.check_btn, self.skip_btn):
            b.setEnabled(False)
        QTimer.singleShot(delay, self, self._weiter)

    def _weiter(self) -> None:
        if not self.playing:
            return
        self.idx += 1
        if self.idx < ROUNDS:
            self._show_round()
        else:
            self._end()

    def _end(self) -> None:
        if not self.playing:
            return
        self.playing = False
        t, p = self.stop_uhr(), self.spieler
        done = min(self.idx + 1, ROUNDS)
        alle = sum(len(r["holes"]) for r in self.rounds)
        tbl = tabelle(
            ["Sprichwort", "Gesucht"],
            [[r["text"], ", ".join(r["parts"][i] for i in r["holes"])] for r in self.rounds],
        )
        self.rahmen.finish(
            title=f"{self.points} Punkte!",
            ok=self.idx >= ROUNDS,
            text=("Zeit abgelaufen. " if self.idx < ROUNDS else "")
            + f"{self.filled} von {alle} Lücken gefüllt, {done} Sprichwörter gesehen. "
            "Deine Ergebniszeile:",
            fields=[
                kern.level_text(p.level),
                kern.limit_text(p.limit),
                f"{self.points} Punkte",
                f"{self.filled}/{alle} Lücken",
                kern.fmt_tenths(t),
            ],
            extra=loesung("Alle Sprichwörter", "", tbl),
            delay=300,
        )
