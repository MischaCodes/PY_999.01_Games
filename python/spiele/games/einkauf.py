"""Einkaufsliste – eine Liste einprägen, dann Wörter wiedererkennen
(Python-Fassung von src/games/einkauf.html)."""

from __future__ import annotations

from PySide6.QtCore import QElapsedTimer, QPropertyAnimation, Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QProgressBar, QStackedWidget, QVBoxLayout, QWidget

from spiele import kern
from spiele.bausteine import Raetsel, anteil, anzahl, knopf, spec_felder, tabelle, text, zeile
from spiele.rahmen import Spieler, loesung
from spiele.ton import ton

# ===== Logik =====
# Waren nach Abteilung; neue Wörter kommen bevorzugt aus den Abteilungen der Liste.
AISLES = {
    "Obst": ["Äpfel", "Birnen", "Bananen", "Kirschen", "Trauben", "Zitronen", "Orangen",
             "Pflaumen", "Erdbeeren", "Kiwis", "Melone", "Mango"],
    "Gemüse": ["Tomaten", "Gurke", "Karotten", "Zwiebeln", "Kartoffeln", "Paprika", "Salat",
               "Brokkoli", "Lauch", "Spinat", "Knoblauch", "Zucchini"],
    "Milch": ["Milch", "Butter", "Joghurt", "Quark", "Sahne", "Käse", "Eier", "Frischkäse",
              "Kefir", "Schmand", "Mozzarella", "Buttermilch"],
    "Backwaren": ["Brot", "Brötchen", "Brezeln", "Toast", "Croissants", "Knäckebrot", "Kuchen",
                  "Zwieback", "Laugenstange", "Baguette"],
    "Vorrat": ["Nudeln", "Reis", "Mehl", "Zucker", "Salz", "Linsen", "Haferflocken", "Honig",
               "Marmelade", "Senf", "Ketchup", "Essig", "Öl", "Kaffee", "Tee"],
    "Getränke": ["Wasser", "Apfelsaft", "Orangensaft", "Limonade", "Cola", "Eistee", "Kakao",
                 "Saftschorle"],
    "Fleisch und Fisch": ["Würstchen", "Hackfleisch", "Schinken", "Salami", "Hähnchen", "Lachs",
                          "Thunfisch", "Fischstäbchen", "Speck", "Leberwurst"],
    "Süßes": ["Schokolade", "Gummibärchen", "Kekse", "Chips", "Salzstangen", "Müsliriegel",
              "Bonbons", "Eis", "Popcorn", "Nüsse"],
    "Drogerie": ["Zahnpasta", "Seife", "Shampoo", "Duschgel", "Taschentücher", "Klopapier",
                 "Spülmittel", "Waschmittel", "Zahnbürste", "Sonnencreme"],
}  # fmt: skip
LEVELS = {1: (5, 8), 2: (7, 10), 3: (9, 12), 4: (11, 13), 5: (13, 14)}  # (Länge, Sekunden)
ROUNDS, HIT_POINTS, FAST_BONUS, FAST_MS = 3, 10, 5, 2500


def generate(word: str, level: int) -> list[dict]:
    """Drei Listen: je n Waren aus drei bis vier Abteilungen; abgefragt werden alle Waren der Liste
    und ebenso viele neue (zwei Drittel aus denselben Abteilungen), gemischt. Keine Ware kommt
    in zwei Listen vor."""
    n = LEVELS[level][0]
    rnd = kern.seeded("einkauf", word, level)
    used: set[str] = set()

    def fresh(items: list[str]) -> list[str]:
        return kern.shuffle([x for x in items if x not in used], rnd)

    def waren(aisles: list[str]) -> list[str]:
        return [w for a in aisles for w in AISLES[a]]

    out = []
    alle = [w for ws in AISLES.values() for w in ws]
    ziel = n + kern.js_round(n * 2 / 3)
    for _ in range(ROUNDS):
        order = kern.shuffle(list(AISLES), rnd)
        m = 3 if n <= 7 else 4
        aisles, order = order[:m], order[m:]
        while order and len(fresh(waren(aisles))) < ziel:
            aisles.append(order.pop(0))
        near = fresh(waren(aisles))
        lst, near = near[:n], near[n:]
        used.update(lst)
        news = near[: kern.js_round(n * 2 / 3)]
        rest = [x for x in fresh(alle) if x not in news and x not in lst]
        news += rest[: n - len(news)]
        used.update(news)
        probes = kern.shuffle([[w, True] for w in lst] + [[w, False] for w in news], rnd)
        out.append({"list": lst, "probes": probes})
    return out


SPEC = spec_felder(
    "einkauf",
    5,
    [("points", anzahl("Punkte")), ("ok", anteil("richtig"))],
    has_limit=False,
    sort_key=lambda r: (-r["points"], -r["ok"][0]),
    columns=["Punkte", "Richtig"],
    cells=lambda r: [str(r["points"]), f"{r['ok'][0]}/{r['ok'][1]}"],
)


# ===== Oberfläche =====
class Feld(Raetsel):
    def __init__(self, rahmen) -> None:
        super().__init__(rahmen)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.seiten = QStackedWidget()
        lern, quiz = QWidget(), QWidget()
        for w in (self.seiten, lern, quiz):
            w.setObjectName("flach")
        ll = QVBoxLayout(lern)
        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        self.bar.setRange(0, 1000)
        self.bar.setFixedHeight(8)
        self.anim = QPropertyAnimation(self.bar, b"value", self)
        self.liste = text("", center=True)
        self.liste.setStyleSheet("font-size: 20px; line-height: 150%;")
        ll.addWidget(self.bar)
        ll.addWidget(self.liste)
        ll.addStretch(1)
        ql = QVBoxLayout(quiz)
        self.pos = text("", "hint", center=True)
        self.probe = text("", "big", center=True)
        self.yes = knopf("✓ Stand drauf", lambda: self.answer(True))
        self.no = knopf("✗ Neu", lambda: self.answer(False))
        for b in (self.yes, self.no):
            b.setMinimumSize(170, 64)
            b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.gain = text("", center=True)
        for w in (self.pos, self.probe, zeile(self.yes, self.no), self.gain):
            ql.addWidget(w)
        ql.addStretch(1)
        self.seiten.addWidget(lern)
        self.seiten.addWidget(quiz)
        self.body.addWidget(self.seiten, 1)
        self.asked = QElapsedTimer()
        self.rounds: list[dict] = []
        self.answers: list[list] = []
        self.idx = self.q = self.points = self.right = self.total = 0
        self.phase = "wait"

    def start(self, spieler: Spieler) -> str | None:
        self.spieler = spieler
        self.rounds = generate(spieler.word, spieler.level)
        self.idx = self.points = self.right = self.total = 0
        self.answers = []
        self.playing = True
        self.setFocus()
        self._show_list()
        return None

    def _meta(self) -> None:
        self.clock.setText(str(self.points))
        self.meta.setText(
            f"{kern.level_text(self.spieler.level)}\n"
            f"Liste {self.idx + 1}/{ROUNDS} · richtig {self.right}"
        )

    def _show_list(self) -> None:
        r = self.rounds[self.idx]
        show = LEVELS[self.spieler.level][1]
        self.phase, self.q = "show", 0
        self.answers.append([])
        self._meta()
        self.seiten.setCurrentIndex(0)
        self.liste.setText("\n".join(r["list"]))
        self.anim.stop()
        self.anim.setDuration(show * 1000)
        self.anim.setStartValue(1000)
        self.anim.setEndValue(0)
        self.anim.start()
        self.spaeter(show * 1000, self._quiz)

    def _quiz(self) -> None:
        self.seiten.setCurrentIndex(1)
        self._ask_next()

    def _ask_next(self) -> None:
        r = self.rounds[self.idx]
        self.phase = "ask"
        self.pos.setText(f"Stand das auf der Liste? ({self.q + 1}/{len(r['probes'])})")
        self.probe.setText(r["probes"][self.q][0])
        self.gain.setText("")
        for b in (self.yes, self.no):
            b.setStyleSheet("font-size: 17px;")
            b.setEnabled(True)
        self.asked.start()

    def answer(self, yes: bool) -> None:
        if not self.playing or self.phase != "ask":
            return
        w, on_list = self.rounds[self.idx]["probes"][self.q]
        ok = yes == on_list
        c = self.c
        self.phase = "wait"
        self.total += 1
        self.answers[self.idx].append((w, on_list, ok))
        for b in (self.yes, self.no):
            b.setEnabled(False)
        mine = self.yes if yes else self.no
        mine.setStyleSheet(
            f"font-size: 17px; background: {c['ok'] if ok else c['bad']}; color: {c['accent_ink']};"
        )
        ton.play("good" if ok else "bad")
        if ok:
            gain = HIT_POINTS + kern.js_round(
                FAST_BONUS * max(0, 1 - self.asked.elapsed() / FAST_MS)
            )
            self.points += gain
            self.right += 1
            self._meta()
            self.gain.setStyleSheet(f"font-weight: 700; color: {c['ok']};")
            self.gain.setText(f"+{gain}")
        else:
            self.gain.setStyleSheet(f"font-weight: 700; color: {c['bad']};")
            self.gain.setText("Stand drauf!" if on_list else "War nicht auf der Liste.")
        self.spaeter(450 if ok else 1100, self._weiter)

    def _weiter(self) -> None:
        self.q += 1
        if self.q < len(self.rounds[self.idx]["probes"]):
            self._ask_next()
            return
        self.idx += 1
        if self.idx < ROUNDS:
            self._show_list()
        else:
            self._end()

    def keyPressEvent(self, ev: QKeyEvent) -> None:  # noqa: N802 - Qt-Name
        k = ev.key()
        yes = (
            True
            if k in (Qt.Key.Key_Left, Qt.Key.Key_J)
            else False
            if k in (Qt.Key.Key_Right, Qt.Key.Key_N)
            else None
        )
        if self.playing and yes is not None:
            self.answer(yes)
        else:
            super().keyPressEvent(ev)

    def _end(self) -> None:
        self.playing = False
        p, c = self.spieler, self.c
        zeilen, farben = [], []
        for i, r in enumerate(self.rounds):
            wrong = [
                w + (" (stand drauf)" if on_list else " (neu)")
                for w, on_list, ok in self.answers[i]
                if not ok
            ]
            zeilen.append([str(i + 1), ", ".join(r["list"]), ", ".join(wrong) or "keine"])
            farben.append([None, None, c["bad"] if wrong else c["ok"]])
        self.rahmen.finish(
            title=f"{self.points} Punkte!",
            text=f"{self.right} von {self.total} Antworten richtig. Deine Ergebniszeile:",
            fields=[
                kern.level_text(p.level),
                f"{self.points} Punkte",
                f"{self.right}/{self.total} richtig",
            ],
            extra=loesung(
                "Die Listen",
                "",
                tabelle(["Liste", "Stand drauf", "Falsch beantwortet"], zeilen, farben),
            ),
            delay=400,
        )
