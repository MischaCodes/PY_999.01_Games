"""Quiz – Wissensfragen mit mehreren Antworten (Python-Fassung von src/games/quiz.html).

Fragen aus src/data/quiz.txt (Standard) bzw. quiz_eigene.txt (3. Ziffer im Codewort = 1).
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import cache

from PySide6.QtCore import QElapsedTimer, Qt, QTimer
from PySide6.QtGui import QColor, QKeyEvent
from PySide6.QtWidgets import QHBoxLayout, QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout

from spiele import kern, quellen
from spiele.rahmen import Spieler, Spielfeld, SpielFenster, Uhr, label, panel
from spiele.ton import ton

# ===== Logik =====
DEFAULT_COUNT = 5  # Fragen je Runde ohne Anzahl im Codewort
FAST_MS = 20000  # bis zu dieser Antwortzeit gibt es Zeitbonus

Frage = tuple[str, str, list[str]]  # (Frage, richtig, [falsch, …])


def parse_quiz_text(text: str) -> list[Frage]:
    """Quizdateien: „Frage | richtig | falsch | …“ je Zeile; # und Leerzeilen übergehen."""
    out: list[Frage] = []
    for line in (raw.strip() for raw in text.split("\n")):
        if not line or line.startswith("#"):
            continue
        q, right, *wrong = (x.strip() for x in line.split("|"))
        if q and right and wrong:
            out.append((q, right, [w for w in wrong if w]))
    return out


@cache
def saetze() -> tuple[list[Frage], list[Frage]]:
    """(Standard, eigene) aus src/data/."""
    return (
        parse_quiz_text(quellen.daten("quiz.txt")),
        parse_quiz_text(quellen.daten("quiz_eigene.txt")),
    )


@dataclass
class Quelle:
    tag: str  # „Standard“ oder „Datei XXXX“
    fragen: list[Frage]
    count: int


def quiz_source(word: str) -> Quelle | str:
    """Satz und Anzahl aus dem Codewort; Fehlertext, wenn es nicht passt."""
    std, own = saetze()
    s = kern.word_source(word, len(std), len(own), DEFAULT_COUNT, "Fragen", "quiz_eigene.txt")
    if isinstance(s, str):
        return s
    is_own, count = s
    # contentTag rechnet über die JSON-Form [[Frage, richtig, [falsch …]], …] wie in JS
    tag = kern.content_tag([list(f) for f in own]) if is_own else "Standard"
    return Quelle(tag, own if is_own else std, count)


@dataclass
class Runde:
    q: str
    right: str
    answers: list[str]


def generate(word: str, src: Quelle) -> list[Runde]:
    """Fragen und Antwortreihenfolge – für alle mit gleichem Codewort gleich."""
    rnd = kern.seeded("quiz", word, src.tag)
    gezogen = kern.shuffle(src.fragen[:], rnd)[: src.count]
    return [Runde(q, right, kern.shuffle([right, *wrong], rnd)) for q, right, wrong in gezogen]


def answer_points(ms: float) -> int:
    """50 sicher, dazu bis zu 50 Zeitbonus (sofort 100, nach 20 s nur noch 50)."""
    return 50 + kern.js_round(50 * max(0.0, 1 - ms / FAST_MS))


# Ergebniszeile: <n> Fragen <Satz> | Limit | n Punkte | x/y richtig | Zeit
def _parse(f: list[str]) -> kern.Record | None:
    import re

    if len(f) != 5:
        return None
    m = re.fullmatch(r"(\d+) Fragen (Standard|Datei [0-9A-Z]{4})", f[0])
    limit, points = kern.parse_limit(f[1]), kern.parse_count(f[2], "Punkte")
    ok, tenths = kern.parse_ratio(f[3], "richtig"), kern.parse_tenths(f[4])
    if not m or limit is None or points is None or not ok or tenths is None:
        return None
    return {
        "count": int(m[1]),
        "set": m[2],
        "limit": limit,
        "points": points,
        "right": ok[0],
        "total": ok[1],
        "tenths": tenths,
    }


SPEC = kern.Spec(
    id="quiz",
    parse=_parse,
    group=lambda r: f"{r['count']} Fragen {r['set']} · {kern.limit_text(r['limit'])}",
    sort_key=lambda r: (-r["points"], r["tenths"]),
    columns=["Punkte", "Richtig", "Zeit"],
    cells=lambda r: [str(r["points"]), f"{r['right']}/{r['total']}", kern.fmt_tenths(r["tenths"])],
)


# ===== Oberfläche =====
class Feld(Spielfeld):
    def __init__(self, rahmen: SpielFenster) -> None:
        super().__init__(rahmen)
        self.qs: list[Runde] = []
        self.idx = self.points = self.right = 0
        self.picks: list[str] = []
        self.tag = ""
        self.playing = self.busy = False
        self.uhr: Uhr | None = None
        self.shown = QElapsedTimer()
        self.weiter = QTimer(self)
        self.weiter.setSingleShot(True)
        self.weiter.timeout.connect(self._weiter)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

        box, lay = panel()
        hud = QHBoxLayout()
        self.clock = label("0:00", "clock")
        hud.addWidget(self.clock)
        self.meta = label("", "hint")
        self.meta.setAlignment(Qt.AlignmentFlag.AlignRight)
        hud.addWidget(self.meta, 1)
        lay.addLayout(hud)
        self.question = label("", "big")
        self.question.setStyleSheet("font-size: 20px;")
        lay.addWidget(self.question)
        self.answers = QVBoxLayout()
        lay.addLayout(self.answers)
        self.gain = label("")
        self.gain.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(self.gain)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(box)
        outer.addStretch(1)

    def start(self, spieler: Spieler) -> str | None:
        src = quiz_source(spieler.word)
        if isinstance(src, str):
            return src
        self.spieler = spieler
        self.tag = f"{src.count} Fragen {src.tag}"
        self.qs = generate(spieler.word, src)
        self.idx = self.points = self.right = 0
        self.picks = []
        self.playing = True
        self._show_q()
        self.uhr = Uhr(self.clock, spieler.limit, self._end)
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
        self.question.setText(q.q)
        self.gain.setText("")
        while self.answers.count():
            w = self.answers.takeAt(0).widget()
            if w:
                w.deleteLater()
        self.buttons: list[QPushButton] = []
        for i, a in enumerate(q.answers):
            b = QPushButton(f"{i + 1}   {a}")
            b.setStyleSheet("text-align: left; padding: 10px 14px;")
            b.clicked.connect(lambda _=False, i=i: self._pick(i))
            self.answers.addWidget(b)
            self.buttons.append(b)
        self.shown.start()

    def _pick(self, i: int) -> None:
        if not self.playing or self.busy:
            return
        self.busy = True
        c = self.rahmen.farben
        q = self.qs[self.idx]
        ok = q.answers[i] == q.right
        self.picks.append(q.answers[i])
        for j, b in enumerate(self.buttons):
            b.setEnabled(False)
            if q.answers[j] == q.right:
                b.setStyleSheet(b.styleSheet() + f"border: 2px solid {c['ok']}; color: {c['ok']};")
        ton.play("good" if ok else "bad")
        if ok:
            gain = answer_points(self.shown.elapsed())
            self.points += gain
            self.right += 1
            self.gain.setText(f"+{gain}")
            self.gain.setStyleSheet(f"color: {c['ok']}; font-size: 22px; font-weight: 700;")
        else:
            self.buttons[i].setStyleSheet(
                self.buttons[i].styleSheet() + f"border: 2px solid {c['bad']}; color: {c['bad']};"
            )
            self.gain.setText("Leider falsch")
            self.gain.setStyleSheet(f"color: {c['bad']}; font-size: 22px; font-weight: 700;")
        self._meta()
        self.weiter.start(900 if ok else 1600)

    def _weiter(self) -> None:
        if not self.playing:
            return
        self.idx += 1
        if self.idx < len(self.qs):
            self._show_q()
        else:
            self._end()

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802 - Qt-Name
        """Ziffern 1–5 wählen die entsprechende Antwort."""
        text = event.text()
        if self.playing and text.isdigit() and 1 <= int(text) <= len(self.qs[self.idx].answers):
            self._pick(int(text) - 1)
        else:
            super().keyPressEvent(event)

    def abbrechen(self) -> None:
        self.playing = False
        self.weiter.stop()
        if self.uhr:
            self.uhr.stop()

    def _end(self) -> None:
        if not self.playing:
            return
        self.playing = False
        self.weiter.stop()
        assert self.uhr is not None
        t, p, c = self.uhr.stop(), self.spieler, self.rahmen.farben
        tbl = QTableWidget(len(self.qs), 3)
        tbl.setHorizontalHeaderLabels(["Frage", "Richtig", "Deine Antwort"])
        tbl.verticalHeader().setVisible(False)
        for i, q in enumerate(self.qs):
            mine = self.picks[i] if i < len(self.picks) else "–"
            for j, v in enumerate((q.q, q.right, mine)):
                item = QTableWidgetItem(v)
                if j == 2:
                    item.setForeground(QColor(c["ok"] if mine == q.right else c["bad"]))
                tbl.setItem(i, j, item)
        tbl.resizeColumnsToContents()
        tbl.setMinimumHeight(min(60 + 32 * len(self.qs), 420))
        fertig = self.idx >= len(self.qs)
        self.rahmen.finish(
            title=f"{self.points} Punkte!",
            ok=fertig,
            text=("" if fertig else "Zeit abgelaufen. ")
            + f"{self.right} von {len(self.qs)} richtig. Deine Ergebniszeile:",
            fields=[
                self.tag,
                kern.limit_text(p.limit),
                f"{self.points} Punkte",
                f"{self.right}/{len(self.qs)} richtig",
                kern.fmt_tenths(t),
            ],
            extra=tbl,
            delay=200,
        )
