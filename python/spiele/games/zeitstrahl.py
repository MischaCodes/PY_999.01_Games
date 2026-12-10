"""Zeitstrahl – Ereignisse zeitlich ordnen (Python-Fassung von src/games/zeitstrahl.html)."""

from __future__ import annotations

from functools import cache

from PySide6.QtCore import QTimer

from spiele import kern, quellen
from spiele.bausteine import (
    Raetsel,
    SortierListe,
    anteil,
    anzahl,
    knopf,
    spec_felder,
    tabelle,
    text,
    zeile,
)
from spiele.rahmen import Spieler, loesung
from spiele.texte import zeilen
from spiele.ton import ton

# ===== Logik =====
LEVELS = {1: 4, 2: 5, 3: 6, 4: 7, 5: 8}
ROUNDS, EXACT_BONUS = 3, 50


def js_number(s: str) -> float | int | None:
    """Wie ``Number(s)`` für Jahreszahlen (None statt NaN)."""
    s = s.strip()
    if not s:
        return 0
    try:
        v = float(s)
    except ValueError:
        return None
    return int(v) if v.is_integer() else v


@cache
def events() -> list[list]:
    """zeitstrahl.txt: „Ereignis | Jahr“ je Zeile → [[Text, Jahr], …]."""
    out = []
    for line in zeilen(quellen.daten("zeitstrahl.txt")):
        teile = [x.strip() for x in line.split("|")]
        out.append([teile[0], js_number(teile[1]) if len(teile) > 1 else None])
    return out


def year_text(y: int) -> str:
    return f"{-y} v. Chr." if y < 0 else str(y)


def generate(word: str, level: int) -> list[list[list]]:
    """Drei Runden: Ereignisse gemischt, je Runde n Stück mit verschiedenen Jahren; jede Runde nur
    Ereignisse, die noch nicht dran waren."""
    n = LEVELS[level]
    pool = kern.shuffle(events()[:], kern.seeded("zeitstrahl", word, level))
    rounds = []
    for _ in range(ROUNDS):
        pick: list[list] = []
        years: set = set()
        while len(pick) < n and pool:
            k = next((i for i, e in enumerate(pool) if e[1] not in years), -1)
            if k < 0:
                break
            e = pool.pop(k)
            pick.append(e)
            years.add(e[1])
        rounds.append(pick)
    return rounds


def round_points(order: list[list], frueher_oben: bool = True) -> tuple[int, bool]:
    """Anteil der Paare in richtiger Reihenfolge (0–100) plus Bonus, wenn alles stimmt."""
    good = total = 0
    for i in range(len(order)):
        for j in range(i + 1, len(order)):
            total += 1
            a, b = order[i][1], order[j][1]
            if (a < b) if frueher_oben else (a > b):
                good += 1
    exact = good == total
    return kern.js_round(100 * good / total) + (EXACT_BONUS if exact else 0), exact


SPEC = spec_felder(
    "zeitstrahl",
    5,
    [("points", anzahl("Punkte")), ("ex", anteil("exakt")), ("tenths", kern.parse_tenths)],
    sort_key=lambda r: (-r["points"], r["tenths"]),
    columns=["Punkte", "Exakt", "Zeit"],
    cells=lambda r: [str(r["points"]), f"{r['ex'][0]}/{r['ex'][1]}", kern.fmt_tenths(r["tenths"])],
)


# ===== Oberfläche =====
class Feld(Raetsel):
    """Auch Grundlage für „Reihenfolge“ (dort: größte Zahl oben statt frühestes Jahr)."""

    oben, unten = "▲ früher", "▼ später"

    def __init__(self, rahmen) -> None:
        super().__init__(rahmen)
        self.aufgabe = text("", center=True)
        self.liste = SortierListe(self.swap)
        self.done_btn = knopf("Abgeben", self.abgeben)
        self.done_btn.setObjectName("primary")
        self.msg = text("", "hint", center=True)
        self.msg.setWordWrap(True)
        teile = [self.aufgabe, self.liste, zeile(self.done_btn), self.msg]
        if self.oben:
            teile[1:2] = [
                text(self.oben, "hint", center=True),
                self.liste,
                text(self.unten, "hint", center=True),
            ]
        for w in teile:
            self.body.addWidget(w)
        self.body.addStretch(1)
        self.rounds: list = []
        self.order: list[list] = []
        self.idx = self.points = self.exact = 0
        self.shown = False

    # Was sich bei „Reihenfolge“ unterscheidet:
    def runden(self, spieler: Spieler) -> list | str:
        return generate(spieler.word, spieler.level)

    def eintraege(self, runde) -> list[list]:
        return runde

    def aufgabe_text(self, runde) -> str:
        return ""

    def wert(self, item: list) -> str:
        return year_text(item[1])

    def richtig_sortiert(self, items: list[list]) -> list[list]:
        return sorted(items, key=lambda e: e[1])

    def wertung(self, order: list[list]) -> tuple[int, bool]:
        return round_points(order)

    def start(self, spieler: Spieler) -> str | None:
        r = self.runden(spieler)
        if isinstance(r, str):
            return r
        self.spieler = spieler
        self.rounds = r
        self.idx = self.points = self.exact = 0
        self.playing = True
        self._start_round()
        self.starte_uhr(spieler.limit, self._end)
        return None

    def kopf(self) -> str:
        p = self.spieler
        return f"{kern.level_text(p.level)} · {kern.limit_text(p.limit)}"

    def _meta(self) -> None:
        self.meta.setText(
            f"{self.kopf()}\nRunde {self.idx + 1}/{len(self.rounds)} · Punkte {self.points}"
        )

    def _start_round(self) -> None:
        self.order = self.eintraege(self.rounds[self.idx])[:]
        self.shown = False
        self.aufgabe.setText(self.aufgabe_text(self.rounds[self.idx]))
        self.aufgabe.setVisible(bool(self.aufgabe.text()))
        self.msg.setText("")
        self.done_btn.setEnabled(True)
        self._draw()

    def _draw(self) -> None:
        self._meta()
        texte = [e[0] for e in self.order]
        if not self.shown:
            self.liste.zeigen(texte, self.c)
            return
        soll = self.richtig_sortiert(self.order)
        self.liste.zeigen(
            texte,
            self.c,
            werte=[self.wert(e) for e in self.order],
            richtig=[soll[i] == e for i, e in enumerate(self.order)],
        )

    def swap(self, i: int, j: int) -> None:
        if self.playing and not self.shown:
            self.order[i], self.order[j] = self.order[j], self.order[i]
            self._draw()
            ton.play("whoosh", 2)

    def abgeben(self) -> None:
        if not self.playing or self.shown:
            return
        pts, exact = self.wertung(self.order)
        self.points += pts
        self.exact += exact
        self.shown = True
        self.done_btn.setEnabled(False)
        ton.play("level" if exact else "pop" if pts else "bad")
        self.msg.setText(
            f"+{pts}"
            + (" – alles richtig!" if exact else " – grün: richtiger Platz, rot: falscher Platz.")
        )
        self._draw()
        QTimer.singleShot(1600 if exact else 3200, self, self._weiter)

    def _weiter(self) -> None:
        if not self.playing:
            return
        self.idx += 1
        if self.idx < len(self.rounds):
            self._start_round()
        else:
            self._end()

    def loesungstabelle(self):
        zeilen_ = []
        for i, runde in enumerate(self.rounds):
            for k, e in enumerate(self.richtig_sortiert(self.eintraege(runde))):
                zeilen_.append(["" if k else str(i + 1), self.wert(e), e[0]])
        return tabelle(["Runde", "Jahr", "Ereignis"], zeilen_)

    def felder(self, t: int) -> list[str]:
        p = self.spieler
        return [
            kern.level_text(p.level),
            kern.limit_text(p.limit),
            f"{self.points} Punkte",
            f"{self.exact}/{len(self.rounds)} exakt",
            kern.fmt_tenths(t),
        ]

    def _end(self) -> None:
        if not self.playing:
            return
        self.playing = False
        t = self.stop_uhr()
        n = len(self.rounds)
        self.rahmen.finish(
            title=f"{self.points} Punkte!",
            ok=self.idx >= n,
            text=("Zeit abgelaufen. " if self.idx < n else "")
            + f"{self.exact} von {n} Runden ganz richtig. Deine Ergebniszeile:",
            fields=self.felder(t),
            extra=loesung("Richtige Reihenfolge", "", self.loesungstabelle()),
            delay=300,
        )
