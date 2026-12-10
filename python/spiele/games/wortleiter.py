"""Wortleiter – ein Wort Buchstabe für Buchstabe in ein anderes verwandeln
(Python-Fassung von src/games/wortleiter.html)."""

from __future__ import annotations

from collections import deque
from functools import cache

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QLineEdit

from spiele import kern, quellen
from spiele.bausteine import Raetsel, anteil, anzahl, knopf, spec_felder, tabelle, text, zeile
from spiele.rahmen import Spieler, loesung
from spiele.texte import one_apart, parse_word_list
from spiele.ton import ton

# ===== Logik =====
LEVELS = {1: 2, 2: 3, 3: 4, 4: 5, 5: 6}  # Länge des kürzesten Weges
LADDERS = 3


@cache
def woerter() -> tuple[list[str], dict[str, list[str]]]:
    """Alle Wörter mit 4 Buchstaben und ihre Nachbarn (ein Buchstabe anders) in Listenfolge."""
    words = [w for w in parse_word_list(quellen.daten("woerter.txt")) if len(w) == 4]
    index = {w: i for i, w in enumerate(words)}
    eimer: dict[str, list[str]] = {}
    for w in words:
        for i in range(4):
            eimer.setdefault(w[:i] + "_" + w[i + 1 :], []).append(w)
    nachbarn = {
        w: sorted(
            (x for i in range(4) for x in eimer[w[:i] + "_" + w[i + 1 :]] if x != w),
            key=index.__getitem__,
        )
        for w in words
    }
    return words, nachbarn


def shortest_path(a: str, b: str) -> list[str] | None:
    """Kürzester Weg von a nach b (Breitensuche)."""
    _, nb = woerter()
    prev: dict[str, str | None] = {a: None}
    q = deque([a])
    while q:
        w = q.popleft()
        if w == b:
            break
        for x in nb[w]:
            if x not in prev:
                prev[x] = w
                q.append(x)
    if b not in prev:
        return None
    path: list[str] = []
    cur: str | None = b
    while cur:
        path.insert(0, cur)
        cur = prev[cur]
    return path


def generate(word: str, level: int) -> list[dict]:
    """Drei Leitern: zufälliges Startwort, Ziel im Abstand der Spielstärke; gibt es keines, ein
    anderes Startwort, zur Not ein kürzerer Abstand."""
    words, nb = woerter()
    rnd = kern.seeded("wortleiter", word, level)
    out: list[dict] = []
    used: set[str] = set()
    want = LEVELS[level]
    while len(out) < LADDERS and want >= 2:
        found = False
        for start in kern.shuffle(words[:], rnd):
            if start in used or not nb[start]:
                continue
            dist, q = {start: 0}, deque([start])
            while q:
                w = q.popleft()
                for x in nb[w]:
                    if x not in dist:
                        dist[x] = dist[w] + 1
                        q.append(x)
            goals = [w for w, d in dist.items() if d == want and w not in used]
            if not goals:
                continue
            goal = goals[kern.rand_int(rnd, len(goals))]
            out.append({"start": start, "goal": goal, "best": shortest_path(start, goal)})
            used.update((start, goal))
            found = True
            break
        if not found:
            want -= 1
        if len(out) == LADDERS:
            break
    return out


def ladder_points(steps: int, opt: int) -> int:
    return max(30, 100 + 20 * opt - 15 * (steps - opt))


SPEC = spec_felder(
    "wortleiter",
    5,
    [("points", anzahl("Punkte")), ("got", anteil("Leitern")), ("tenths", kern.parse_tenths)],
    sort_key=lambda r: (-r["points"], r["tenths"]),
    columns=["Punkte", "Leitern", "Zeit"],
    cells=lambda r: [
        str(r["points"]),
        f"{r['got'][0]}/{r['got'][1]}",
        kern.fmt_tenths(r["tenths"]),
    ],
)


# ===== Oberfläche =====
class Feld(Raetsel):
    def __init__(self, rahmen) -> None:
        super().__init__(rahmen)
        self.leiter = text("", rich=True, center=True)
        self.guess = QLineEdit()
        self.guess.setMaxLength(4)
        self.guess.setFixedWidth(140)
        self.guess.returnPressed.connect(self.submit)
        weiter = knopf("Weiter", self.submit)
        weiter.setObjectName("primary")
        self.msg = text("", "err", center=True)
        self.body.addWidget(self.leiter)
        self.body.addWidget(zeile(self.guess, weiter))
        self.body.addWidget(self.msg)
        self.body.addWidget(
            zeile(knopf("Schritt zurück", self.step_back), knopf("Aufgeben", self.give_up))
        )
        self.body.addStretch(1)
        self.ladders: list[dict] = []
        self.idx = 0
        self.chain: list[str] = []
        self.results: list[dict] = []
        self.points = 0
        self.busy = False

    def start(self, spieler: Spieler) -> str | None:
        self.spieler = spieler
        self.ladders = generate(spieler.word, spieler.level)
        self.idx, self.results, self.points = 0, [], 0
        self.playing = True
        self._start_ladder()
        self.starte_uhr(spieler.limit, self._end)
        return None

    def _start_ladder(self) -> None:
        self.chain = [self.ladders[self.idx]["start"]]
        self.busy = False
        self.msg.setText("")
        self._draw()
        self.guess.clear()
        self.guess.setFocus()

    def _meta(self) -> None:
        self.standard_meta(f"Leiter {self.idx + 1}/{len(self.ladders)} · Punkte {self.points}")

    def _draw(self) -> None:
        """Leiter von oben nach unten; geänderte Buchstaben hervorgehoben, Ziel unten."""
        c = self.c

        def wort(w: str, prev: str | None, farbe: str) -> str:
            teile = [
                f"<span style='color:{c['p2']};'>{ch}</span>" if prev and prev[i] != ch else ch
                for i, ch in enumerate(w)
            ]
            return (
                f"<div style='font-size:24px; font-weight:700; letter-spacing:6px;"
                f" color:{farbe};'>{''.join(teile)}</div>"
            )

        goal = self.ladders[self.idx]["goal"]
        zeilen = [wort(self.chain[0], None, c["p1"])]
        zeilen += [wort(w, self.chain[i], c["ink"]) for i, w in enumerate(self.chain[1:])]
        if self.chain[-1] != goal:
            zeilen += [f"<div style='color:{c['muted']};'>⋮</div>", wort(goal, None, c["ok"])]
        self.leiter.setText("".join(zeilen))
        self._meta()

    def submit(self) -> None:
        if not self.playing or self.busy:
            return
        w = self.guess.text().strip().upper().replace("ß", "SS")
        last = self.chain[-1]
        words, _ = woerter()

        def msg(t: str) -> None:
            if t:
                ton.play("bad")
            self.msg.setText(t)

        if len(w) != 4:
            return msg("Bitte ein Wort mit 4 Buchstaben.")
        if not one_apart(w, last):
            return msg(f"Genau ein Buchstabe muss sich gegenüber {last} ändern.")
        if w not in set(words):
            return msg(f"„{w}“ steht nicht in der Wortliste.")
        if w in self.chain:
            return msg(f"„{w}“ hattest du schon.")
        msg("")
        self.chain.append(w)
        ton.play("pop", 0.9 + 0.1 * len(self.chain))
        self.guess.clear()
        self._draw()
        if w == self.ladders[self.idx]["goal"]:
            self._finish_ladder(True)
        return None

    def step_back(self) -> None:
        if self.playing and not self.busy and len(self.chain) > 1:
            self.chain.pop()
            self._draw()
            self.guess.setFocus()

    def give_up(self) -> None:
        if self.playing and not self.busy:
            self._finish_ladder(False)

    def _finish_ladder(self, ok: bool) -> None:
        self.busy = True
        lad = self.ladders[self.idx]
        steps, opt = len(self.chain) - 1, len(lad["best"]) - 1
        self.results.append({"ok": ok, "steps": steps, "chain": self.chain[:]})
        ton.play("level" if ok else "lose")
        if ok:
            self.points += ladder_points(steps, opt)
            self._meta()
            self.msg.setText(f"Geschafft in {steps} Schritten!")
        else:
            self.chain = lad["best"][:]
            self._draw()
            self.msg.setText("Kürzester Weg: " + " → ".join(lad["best"]))
        QTimer.singleShot(1200 if ok else 2600, self, self._naechste)

    def _naechste(self) -> None:
        if not self.playing:
            return
        self.idx += 1
        if self.idx < len(self.ladders):
            self._start_ladder()
        else:
            self._end()

    def _end(self) -> None:
        if not self.playing:
            return
        self.playing = False
        t, p, c = self.stop_uhr(), self.spieler, self.c
        got = sum(1 for r in self.results if r["ok"])
        zeilen, farben = [], []
        for i, lad in enumerate(self.ladders):
            r = self.results[i] if i < len(self.results) else None
            ok = bool(r and r["ok"])
            zeilen.append(
                [
                    f"{lad['start']} → {lad['goal']}",
                    " → ".join(r["chain"]) if ok and r else "–",
                    " → ".join(lad["best"]),
                ]
            )
            farben.append([None, c["ok"] if ok else c["bad"], None])
        n = len(self.ladders)
        self.rahmen.finish(
            title=f"{self.points} Punkte!",
            ok=got == n,
            text=f"{got} von {n} Leitern geschafft in {kern.fmt_tenths(t)}. Deine Ergebniszeile:",
            fields=[
                kern.level_text(p.level),
                kern.limit_text(p.limit),
                f"{self.points} Punkte",
                f"{got}/{n} Leitern",
                kern.fmt_tenths(t),
            ],
            extra=loesung(
                "Lösungen", "", tabelle(["Aufgabe", "Dein Weg", "Kürzester Weg"], zeilen, farben)
            ),
            delay=300,
        )
