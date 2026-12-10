"""Größer/Kleiner – welches von zwei Dingen ist größer, höher, länger …?
(Python-Fassung von src/games/vergleich.html)."""

from __future__ import annotations

from functools import cache

from PySide6.QtCore import QElapsedTimer, Qt, QTimer
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QPushButton

from spiele import kern, quellen
from spiele.bausteine import Raetsel, anteil, anzahl, spec_felder, tabelle, text, zeile
from spiele.rahmen import Spieler, loesung
from spiele.texte import parse_compare_text, value_text
from spiele.ton import ton

# ===== Logik =====
DEFAULT_COUNT, FAST_MS = 10, 6000


@cache
def reihen() -> tuple[list[dict], list[dict]]:
    return (
        parse_compare_text(quellen.daten("vergleich.txt")),
        parse_compare_text(quellen.daten("vergleich_eigene.txt")),
    )


def all_pairs(rows: list[dict]) -> list[list[int]]:
    """Je Reihe jedes Paar von Dingen mit verschiedenen Zahlen: [Reihe, i, j]."""
    out = []
    for r, row in enumerate(rows):
        items = row["items"]
        for i in range(len(items)):
            for j in range(i + 1, len(items)):
                if items[i][1] != items[j][1]:
                    out.append([r, i, j])
    return out


def compare_source(word: str) -> dict | str:
    std, own_rows = reihen()
    own = kern.word_code(word).set == 1
    s = kern.word_source(
        word,
        len(all_pairs(std)),
        len(all_pairs(own_rows)),
        DEFAULT_COUNT,
        "Vergleiche",
        "vergleich_eigene.txt",
    )
    if isinstance(s, str):
        return s
    return {
        "tag": kern.content_tag(own_rows) if own else "Standard",
        "rows": own_rows if own else std,
        "count": s[1],
    }


def generate(word: str, src: dict) -> list[dict]:
    """Paare gemischt, möglichst abwechselnd aus verschiedenen Reihen, links/rechts zufällig."""
    rnd = kern.seeded("vergleich", word, src["tag"])
    by_row: dict[int, list] = {}
    for p in kern.shuffle(all_pairs(src["rows"]), rnd):
        by_row.setdefault(p[0], []).append(p)
    lists = kern.shuffle(list(by_row.values()), rnd)
    picked: list = []
    k = 0
    while len(picked) < src["count"]:
        for lst in lists:
            if k < len(lst) and len(picked) < src["count"]:
                picked.append(lst[k])
        k += 1
    out = []
    for r, i, j in kern.shuffle(picked, rnd):
        row = src["rows"][r]
        a, b = row["items"][i], row["items"][j]
        pair = [a, b] if rnd() < 0.5 else [b, a]
        out.append(
            {
                "ask": row["ask"],
                "unit": row["unit"],
                "pair": pair,
                "right": 0 if pair[0][1] > pair[1][1] else 1,
            }
        )
    return out


def answer_points(ms: float) -> int:
    """50 sicher, dazu bis zu 50 Zeitbonus (sofort 100, nach 6 s nur noch 50)."""
    return 50 + kern.js_round(50 * max(0, 1 - ms / FAST_MS))


SPEC = spec_felder(
    "vergleich",
    0,
    [("points", anzahl("Punkte")), ("ok", anteil("richtig")), ("tenths", kern.parse_tenths)],
    satz="Fragen",
    sort_key=lambda r: (-r["points"], r["tenths"]),
    columns=["Punkte", "Richtig", "Zeit"],
    cells=lambda r: [str(r["points"]), f"{r['ok'][0]}/{r['ok'][1]}", kern.fmt_tenths(r["tenths"])],
)


# ===== Oberfläche =====
class Feld(Raetsel):
    def __init__(self, rahmen) -> None:
        super().__init__(rahmen)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.frage = text("", center=True)
        self.frage.setWordWrap(True)
        self.frage.setStyleSheet("font-size: 20px; font-weight: 700;")
        self.btns = [QPushButton(), QPushButton()]
        for i, b in enumerate(self.btns):
            b.setMinimumSize(220, 110)
            b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            b.clicked.connect(lambda _=False, i=i: self.pick(i))
        self.gain = text("", center=True)
        for w in (self.frage, zeile(*self.btns), self.gain):
            self.body.addWidget(w)
        self.body.addStretch(1)
        self.shown = QElapsedTimer()
        self.qs: list[dict] = []
        self.picks: list[int] = []
        self.idx = self.points = self.right = 0
        self.tag = ""
        self.busy = False

    def start(self, spieler: Spieler) -> str | None:
        src = compare_source(spieler.word)
        if isinstance(src, str):
            return src
        self.spieler = spieler
        self.tag = f"{src['count']} Fragen {src['tag']}"
        self.qs = generate(spieler.word, src)
        self.idx = self.points = self.right = 0
        self.picks = []
        self.playing = True
        self._show_q()
        self.starte_uhr(spieler.limit, self._end)
        self.setFocus()
        return None

    def _meta(self) -> None:
        self.meta.setText(
            f"{self.tag} · {kern.limit_text(self.spieler.limit)}\n"
            f"Frage {self.idx + 1}/{len(self.qs)} · Punkte {self.points}"
        )

    def _show_q(self) -> None:
        q = self.qs[self.idx]
        self.busy = False
        self._meta()
        self.frage.setText(q["ask"])
        self.gain.setText("")
        for i, b in enumerate(self.btns):
            b.setEnabled(True)
            b.setStyleSheet("font-size: 18px; font-weight: 700;")
            b.setText(q["pair"][i][0])
        self.shown.start()

    def pick(self, i: int) -> None:
        if not self.playing or self.busy:
            return
        self.busy = True
        q, c = self.qs[self.idx], self.c
        ok = i == q["right"]
        self.picks.append(i)
        for j, b in enumerate(self.btns):
            b.setEnabled(False)
            name, wert = q["pair"][j]
            b.setText(f"{name}\n{value_text(wert, q['unit'])}")
            farbe = c["ok"] if j == q["right"] else c["bad"] if j == i else None
            if farbe:
                b.setStyleSheet(
                    f"font-size: 18px; font-weight: 700; background: {farbe};"
                    f" color: {c['accent_ink']};"
                )
        ton.play("good" if ok else "bad")
        if ok:
            gain = answer_points(self.shown.elapsed())
            self.points += gain
            self.right += 1
            self._meta()
            self.gain.setStyleSheet(f"font-weight: 700; color: {c['ok']};")
            self.gain.setText(f"+{gain}")
        else:
            self.gain.setStyleSheet(f"font-weight: 700; color: {c['bad']};")
            self.gain.setText("Leider falsch")
        QTimer.singleShot(1100 if ok else 1900, self, self._weiter)

    def _weiter(self) -> None:
        if not self.playing:
            return
        self.idx += 1
        if self.idx < len(self.qs):
            self._show_q()
        else:
            self._end()

    def keyPressEvent(self, ev: QKeyEvent) -> None:  # noqa: N802 - Qt-Name
        k = ev.key()
        i = (
            0
            if k in (Qt.Key.Key_Left, Qt.Key.Key_1)
            else 1
            if k in (Qt.Key.Key_Right, Qt.Key.Key_2)
            else None
        )
        if self.playing and i is not None:
            self.pick(i)
        else:
            super().keyPressEvent(ev)

    def _end(self) -> None:
        if not self.playing:
            return
        self.playing = False
        t, p, c = self.stop_uhr(), self.spieler, self.c
        zeilen, farben = [], []
        for i, q in enumerate(self.qs):
            a, b = q["pair"][q["right"]], q["pair"][1 - q["right"]]
            mine = ("✓" if self.picks[i] == q["right"] else "✗") if i < len(self.picks) else "–"
            zeilen.append(
                [
                    q["ask"],
                    f"{a[0]} ({value_text(a[1], q['unit'])})",
                    f"{b[0]} ({value_text(b[1], q['unit'])})",
                    mine,
                ]
            )
            farben.append([None, None, None, c["ok"] if mine == "✓" else c["bad"]])
        n = len(self.qs)
        self.rahmen.finish(
            title=f"{self.points} Punkte!",
            ok=self.idx >= n,
            text=("Zeit abgelaufen. " if self.idx < n else "")
            + f"{self.right} von {n} richtig. Deine Ergebniszeile:",
            fields=[
                self.tag,
                kern.limit_text(p.limit),
                f"{self.points} Punkte",
                f"{self.right}/{n} richtig",
                kern.fmt_tenths(t),
            ],
            extra=loesung(
                "Alle Fragen", "", tabelle(["Frage", "Richtig", "Andere", "Du"], zeilen, farben)
            ),
            delay=200,
        )
