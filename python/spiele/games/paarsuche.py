"""Paarsuche – zusammengehörige Karten aufdecken (Python-Fassung von src/games/paarsuche.html)."""

from __future__ import annotations

import textwrap
from functools import cache

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QGridLayout, QPushButton, QWidget

from spiele import kern, quellen
from spiele.bausteine import Raetsel, anteil, anzahl, leeren, spec_felder, tabelle, text, zeile
from spiele.rahmen import Spieler, loesung
from spiele.texte import zeilen
from spiele.ton import ton

# ===== Logik =====
DEFAULT_COUNT, MAX_COUNT = 8, 20


def parse_pair_text(t: str) -> list[tuple[str, str, str]]:
    """„Thema: A = B; C = D; …“ je Zeile → [(Thema, A, B), …]."""
    out = []
    for line in zeilen(t):
        k = line.find(":")
        topic = line[:k].strip() if k >= 0 else "Allgemein"
        for p in (line[k + 1 :] if k >= 0 else line).split(";"):
            teile = [x.strip() for x in p.split("=")] + ["", ""]
            a, b = teile[0], teile[1]
            if a and b:
                out.append((topic, a, b))
    return out


@cache
def saetze() -> tuple[list, list, list[dict]]:
    std = parse_pair_text(quellen.daten("paare.txt"))
    own = parse_pair_text(quellen.daten("paare_eigene.txt"))
    themen: dict[str, list] = {}
    for p in std:
        themen.setdefault(p[0], []).append(p)
    return std, own, [{"name": k, "pairs": v} for k, v in themen.items()]


def pair_source(word: str) -> dict | str:
    """Standard: ein Thema mit genug Paaren; eigene: alle eigenen Paare zusammen."""
    _, own, themen = saetze()
    max_std = min(MAX_COUNT, max(len(t["pairs"]) for t in themen))
    s = kern.word_source(
        word, max_std, min(MAX_COUNT, len(own)), DEFAULT_COUNT, "Paare", "paare_eigene.txt"
    )
    if isinstance(s, str):
        return s
    is_own, count = s
    return {"tag": kern.content_tag(own) if is_own else "Standard", "own": is_own, "count": count}


def generate(word: str, src: dict) -> dict:
    """Thema wählen (Standard), Paare ziehen, alle Karten mischen. Karte: [Paar, Seite, Text]."""
    rnd = kern.seeded("paarsuche", word, src["tag"])
    _, own, themen = saetze()
    if src["own"]:
        pool = own
        topics = list(dict.fromkeys(p[0] for p in pool))
        topic = topics[0] if len(topics) == 1 else "Eigene Paare"
    else:
        fit = [t for t in themen if len(t["pairs"]) >= src["count"]]
        t = fit[kern.rand_int(rnd, len(fit))]
        topic, pool = t["name"], t["pairs"]
    pairs = kern.shuffle(pool[:], rnd)[: src["count"]]
    cards = kern.shuffle(
        [card for i, (_, a, b) in enumerate(pairs) for card in ([i, 0, a], [i, 1, b])], rnd
    )
    return {
        "topic": topic,
        "pairs": len(pairs),
        "list": [[a, b] for _, a, b in pairs],
        "cards": cards,
        "cols": 4 if len(cards) <= 24 else 5,
    }


SPEC = spec_felder(
    "paarsuche",
    0,
    [("s", kern.parse_solved), ("pairs", anteil("Paare")), ("tries", anzahl("Versuche"))],
    satz="Paare",
    sort_key=lambda r: (
        not r["s"][0],
        r["s"][1] if r["s"][0] else -r["pairs"][0],
        r["tries"],
    ),
    columns=["Zeit", "Paare", "Versuche"],
    cells=lambda r: [
        kern.fmt_tenths(r["s"][1]) if r["s"][0] else "nicht gelöst",
        f"{r['pairs'][0]}/{r['pairs'][1]}",
        str(r["tries"]),
    ],
)


# ===== Oberfläche =====
class Feld(Raetsel):
    def __init__(self, rahmen) -> None:
        super().__init__(rahmen)
        self.topic = text("", "hint", center=True)
        self.box = QWidget()
        self.raster = QGridLayout(self.box)
        self.raster.setSpacing(6)
        self.body.addWidget(self.topic)
        self.body.addWidget(zeile(self.box))
        self.body.addStretch(1)
        self.zudecken = QTimer(self)
        self.zudecken.setSingleShot(True)
        self.zudecken.timeout.connect(self._close_open)
        self.puz: dict = {}
        self.cards: list[QPushButton] = []
        self.open: list[int] = []
        self.done: set[int] = set()
        self.got: set[int] = set()
        self.found = self.tries = 0
        self.tag = ""

    def start(self, spieler: Spieler) -> str | None:
        src = pair_source(spieler.word)
        if isinstance(src, str):
            return src
        self.spieler = spieler
        self.tag = f"{src['count']} Paare {src['tag']}"
        self.puz = generate(spieler.word, src)
        self.open, self.done, self.got = [], set(), set()
        self.found = self.tries = 0
        self.topic.setText("Thema: " + self.puz["topic"])
        leeren(self.raster)
        self.cards = []
        cols = self.puz["cols"]
        for i in range(len(self.puz["cards"])):
            b = QPushButton()
            b.setFixedSize(124 if cols == 4 else 104, 76)
            b.clicked.connect(lambda _=False, i=i: self.flip(i))
            self.raster.addWidget(b, i // cols, i % cols)
            self.cards.append(b)
            self._karte(i)
        self.playing = True
        self._meta()
        self.starte_uhr(spieler.limit, lambda: self._end(False))
        return None

    def _meta(self) -> None:
        self.meta.setText(
            f"{self.tag} · {kern.limit_text(self.spieler.limit)}\n"
            f"Paare {self.found}/{self.puz['pairs']} · Versuche {self.tries}"
        )

    def _karte(self, i: int) -> None:
        """Karte zeichnen: verdeckt, offen oder gefunden; A-Seiten mit anderer Farbe."""
        c, (_, side, txt) = self.c, self.puz["cards"][i]
        offen = i in self.open or i in self.done
        if not offen:
            bg, fg, t = c["accent"], c["accent_ink"], "?"
        elif i in self.done:
            bg, fg, t = c["ok"], c["accent_ink"], txt
        else:
            bg, fg, t = (c["accent_soft"] if side == 0 else c["cell"]), c["ink"], txt
        breite = 12 if self.puz["cols"] == 4 else 10
        b = self.cards[i]
        b.setText("\n".join(textwrap.wrap(t, breite, break_long_words=False)) or t)
        groesse = 15 if max((len(w) for w in t.split()), default=0) <= breite else 12
        b.setStyleSheet(
            f"padding: 2px; font-size: {groesse}px; font-weight: 700;"
            f" background: {bg}; color: {fg};"
        )

    def _close_open(self) -> None:
        self.zudecken.stop()
        alt, self.open = self.open, []
        for j in alt:
            self._karte(j)

    def flip(self, i: int) -> None:
        """Bei der zweiten Karte: gleiches Paar bleibt offen, sonst nach 1,2 s zudecken."""
        if not self.playing or i in self.done:
            return
        if len(self.open) == 2:
            self._close_open()
        if i in self.open:
            return
        self.open.append(i)
        self._karte(i)
        ton.play("whoosh", 2.2)
        if len(self.open) < 2:
            return
        self.tries += 1
        a, b = self.open
        cards = self.puz["cards"]
        if cards[a][0] == cards[b][0]:
            self.done.update((a, b))
            self.got.add(cards[a][0])
            self.open = []
            self._karte(a)
            self._karte(b)
            ton.play("coin", 1 + 0.05 * self.found)
            self.found += 1
            self._meta()
            if self.found == self.puz["pairs"]:
                self._end(True)
        else:
            self._meta()
            self.zudecken.start(1200)
            ton.play("drop", 0.8)

    def _end(self, solved: bool) -> None:
        if not self.playing:
            return
        self.playing = False
        self.zudecken.stop()
        t, p, c = self.stop_uhr(), self.spieler, self.c
        zeilen_ = [
            [a, b, "✓" if i in self.got else "–"] for i, (a, b) in enumerate(self.puz["list"])
        ]
        farben = [[None, None, c["ok"] if i in self.got else c["bad"]] for i in range(len(zeilen_))]
        n = self.puz["pairs"]
        self.rahmen.finish(
            title=f"Alle Paare in {kern.fmt_tenths(t)}!" if solved else "Zeit abgelaufen",
            ok=solved,
            text=(
                f"Mit {self.tries} Versuchen. "
                if solved
                else f"{self.found} von {n} Paaren gefunden. "
            )
            + "Deine Ergebniszeile:",
            fields=[
                self.tag,
                kern.limit_text(p.limit),
                kern.solved_text(solved, t),
                f"{self.found}/{n} Paare",
                f"{self.tries} Versuche",
            ],
            extra=loesung(
                "Lösung",
                f"Thema: {self.puz['topic']}",
                tabelle(["Karte", "gehört zu", "Gefunden"], zeilen_, farben),
            ),
            delay=900 if solved else 400,
        )
