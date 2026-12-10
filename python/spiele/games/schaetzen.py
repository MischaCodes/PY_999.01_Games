"""Schätzrunde – Zahlen schätzen, je näher, desto mehr Punkte
(Python-Fassung von src/games/schaetzen.html)."""

from __future__ import annotations

from functools import cache

from PySide6.QtWidgets import QLineEdit

from spiele import kern, quellen
from spiele.bausteine import Raetsel, anzahl, knopf, satz_quelle, spec_felder, tabelle, text, zeile
from spiele.rahmen import Spieler
from spiele.texte import parse_num, zahl_de, zeilen
from spiele.ton import ton

# ===== Logik =====
DEFAULT_COUNT = 5


def q_points(guess: float | None, answer: float, rng: float) -> int:
    """100 bei exakter Antwort, linear weniger mit dem Abstand; 0 ab Abstand „Spielraum“."""
    if guess is None:
        return 0
    return max(0, kern.js_round(100 * (1 - abs(guess - answer) / rng)))


def parse_questions(t: str) -> list[list] | str:
    """„Frage | Antwort | Spielraum“ je Zeile → [[Frage, Antwort, Spielraum], …] oder Fehlertext."""
    out = []
    for line in zeilen(t):
        parts = [x.strip() for x in line.split("|")]
        ans = parse_num(parts[1] if len(parts) > 1 else "")
        if len(parts) > 2 and parts[2]:
            rng = parse_num(parts[2])
        else:
            rng = abs(ans) if ans else 1
        if len(parts) > 3 or not parts[0] or ans is None or rng is None or not rng > 0:
            return f"Ungültige Zeile: „{line}“"
        out.append([parts[0][:200], ans, rng])
    return out


@cache
def saetze() -> tuple[list, list]:
    std = parse_questions(quellen.daten("schaetzfragen.txt"))
    own = parse_questions(quellen.daten("schaetzfragen_eigene.txt"))
    # Fehlerhafte Datei: wie in JS ein Text statt einer Liste; len() zählt dann dessen Zeichen
    return std, own  # type: ignore[return-value]


def question_source(word: str) -> tuple[str, list, int] | str:
    std, own = saetze()
    return satz_quelle(word, std, own, DEFAULT_COUNT, "Fragen", "schaetzfragen_eigene.txt")


def generate(word: str, src: tuple[str, list, int]) -> list[list]:
    tag, liste, count = src
    return kern.shuffle(liste[:], kern.seeded("schaetzen", word, tag))[:count]


SPEC = spec_felder(
    "schaetzen",
    0,
    [("points", anzahl("Punkte")), ("tenths", kern.parse_tenths)],
    satz="Fragen",
    sort_key=lambda r: (-r["points"], r["tenths"]),
    columns=["Punkte", "Zeit"],
    cells=lambda r: [str(r["points"]), kern.fmt_tenths(r["tenths"])],
)


# ===== Oberfläche =====
class Feld(Raetsel):
    def __init__(self, rahmen) -> None:
        super().__init__(rahmen)
        self.frage = text("", center=True)
        self.frage.setWordWrap(True)
        self.frage.setStyleSheet("font-size: 20px; font-weight: 700;")
        self.antwort = QLineEdit()
        self.antwort.setFixedWidth(220)
        self.antwort.returnPressed.connect(self.submit)
        weiter = knopf("Weiter", self.submit)
        weiter.setObjectName("primary")
        self.err = text("", "err", center=True)
        for w in (self.frage, zeile(self.antwort, weiter), self.err):
            self.body.addWidget(w)
        self.body.addStretch(1)
        self.qs: list[list] = []
        self.guesses: list[float] = []
        self.tag = ""

    def start(self, spieler: Spieler) -> str | None:
        src = question_source(spieler.word)
        if isinstance(src, str):
            return src
        self.spieler = spieler
        self.tag = f"{src[2]} Fragen {src[0]}"
        self.qs = generate(spieler.word, src)
        self.guesses = []
        self.playing = True
        self._show_q()
        self.starte_uhr(spieler.limit, self._end)
        return None

    def _show_q(self) -> None:
        self.meta.setText(
            f"{self.tag} · {kern.limit_text(self.spieler.limit)}\n"
            f"Frage {len(self.guesses) + 1}/{len(self.qs)}"
        )
        self.frage.setText(self.qs[len(self.guesses)][0])
        self.antwort.clear()
        self.err.setText("")
        self.antwort.setFocus()

    def submit(self) -> None:
        if not self.playing:
            return
        v = parse_num(self.antwort.text())
        if v is None:
            self.err.setText("Bitte eine Zahl eingeben.")
            return
        self.guesses.append(v)
        ton.play("pop", 0.9 + 0.1 * len(self.guesses))
        if len(self.guesses) < len(self.qs):
            self._show_q()
        else:
            self._end()

    def _end(self) -> None:
        """Erst hier werden die Punkte berechnet (die Antworten sind vorher nicht zu sehen)."""
        if not self.playing:
            return
        self.playing = False
        t, p = self.stop_uhr(), self.spieler
        points, zeilen_ = 0, []
        for i, (q, a, rng) in enumerate(self.qs):
            g = self.guesses[i] if i < len(self.guesses) else None
            pts = q_points(g, a, rng)
            points += pts
            zeilen_.append([q, "–" if g is None else zahl_de(g), zahl_de(a), str(pts)])
        n = len(self.qs)
        self.rahmen.finish(
            title=f"{points} von {n * 100} Punkten",
            ok=len(self.guesses) == n,
            text=("Zeit abgelaufen. " if len(self.guesses) < n else "") + "Deine Ergebniszeile:",
            fields=[self.tag, kern.limit_text(p.limit), f"{points} Punkte", kern.fmt_tenths(t)],
            extra=tabelle(["Frage", "Deine Schätzung", "Richtig", "Punkte"], zeilen_),
            delay=200,
        )
