"""Reihenfolge – Dinge nach einer Zahl ordnen (Python-Fassung von src/games/reihenfolge.html).

Die Oberfläche ist die von Zeitstrahl, nur mit größter Zahl oben."""

from __future__ import annotations

from spiele import kern
from spiele.bausteine import anteil, anzahl, spec_felder, tabelle
from spiele.games import zeitstrahl
from spiele.games.vergleich import reihen
from spiele.rahmen import Spieler
from spiele.texte import value_text

# ===== Logik =====
LEVELS = {1: 3, 2: 4, 3: 5, 4: 6, 5: 7}  # Dinge je Runde
DEFAULT_ROUNDS, EXACT_BONUS = 4, 50


def usable(rows: list[dict], n: int) -> list[dict]:
    """Reihen mit mindestens n verschiedenen Zahlen."""
    return [r for r in rows if len({x[1] for x in r["items"]}) >= n]


def order_source(word: str, level: int) -> dict | str:
    n = LEVELS[level]
    std, own_rows = reihen()
    own = kern.word_code(word).set == 1
    s = kern.word_source(
        word,
        len(usable(std, n)),
        len(usable(own_rows, n)),
        DEFAULT_ROUNDS,
        "Reihen (mit genug Dingen)",
        "vergleich_eigene.txt",
    )
    if isinstance(s, str):
        return s
    return {
        "tag": kern.content_tag(own_rows) if own else "Standard",
        "rows": usable(own_rows if own else std, n),
        "count": s[1],
    }


def round_points(order: list[list]) -> tuple[int, bool]:
    """Anteil der Paare in richtiger Reihenfolge (größere Zahl oben) plus Bonus."""
    return zeitstrahl.round_points(order, frueher_oben=False)


def generate(word: str, level: int, src: dict) -> list[dict]:
    """Verschiedene Reihen, je Runde n Dinge mit verschiedenen Zahlen, gemischt; nie schon richtig
    sortiert (dann die beiden obersten tauschen)."""
    n = LEVELS[level]
    rnd = kern.seeded("reihenfolge", word, level, src["tag"])
    out = []
    for row in kern.shuffle(src["rows"][:], rnd)[: src["count"]]:
        pick, seen = [], set()
        for it in kern.shuffle(row["items"][:], rnd):
            if len(pick) < n and it[1] not in seen:
                pick.append(it)
                seen.add(it[1])
        if round_points(pick)[1]:
            pick[0], pick[1] = pick[1], pick[0]
        out.append({"sort": row["sort"], "unit": row["unit"], "items": pick})
    return out


SPEC = spec_felder(
    "reihenfolge",
    5,
    [("points", anzahl("Punkte")), ("ex", anteil("exakt")), ("tenths", kern.parse_tenths)],
    satz="Runden",
    sort_key=lambda r: (-r["points"], r["tenths"]),
    columns=["Punkte", "Exakt", "Zeit"],
    cells=lambda r: [str(r["points"]), f"{r['ex'][0]}/{r['ex'][1]}", kern.fmt_tenths(r["tenths"])],
)


# ===== Oberfläche =====
class Feld(zeitstrahl.Feld):
    oben, unten = "▲ oben", "▼ unten"
    tag = ""

    def runden(self, spieler: Spieler) -> list | str:
        src = order_source(spieler.word, spieler.level)
        if isinstance(src, str):
            return src
        self.tag = f"{src['count']} Runden {src['tag']}"
        return generate(spieler.word, spieler.level, src)

    def eintraege(self, runde: dict) -> list[list]:
        return runde["items"]

    def aufgabe_text(self, runde: dict) -> str:
        return f"Ordne {runde['sort']}."

    def wert(self, item: list) -> str:
        return value_text(item[1], self.rounds[self.idx]["unit"])

    def richtig_sortiert(self, items: list[list]) -> list[list]:
        return sorted(items, key=lambda e: -e[1])

    def wertung(self, order: list[list]) -> tuple[int, bool]:
        return round_points(order)

    def loesungstabelle(self):
        zeilen = []
        for i, runde in enumerate(self.rounds):
            for k, e in enumerate(self.richtig_sortiert(runde["items"])):
                zeilen.append(["" if k else str(i + 1), e[0], value_text(e[1], runde["unit"])])
        return tabelle(["Runde", "Ding", "Wert"], zeilen)

    def felder(self, t: int) -> list[str]:
        p = self.spieler
        return [
            kern.level_text(p.level),
            self.tag,
            kern.limit_text(p.limit),
            f"{self.points} Punkte",
            f"{self.exact}/{len(self.rounds)} exakt",
            kern.fmt_tenths(t),
        ]
