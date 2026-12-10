"""Waagschale – Gewichte so verteilen, dass jede Waage im Gleichgewicht ist
(Python-Fassung von src/games/waage.html)."""

from __future__ import annotations

from PySide6.QtWidgets import QFrame, QGridLayout, QHBoxLayout, QVBoxLayout

from spiele import kern
from spiele.bausteine import Raetsel, felder_geloest, knopf, leeren, spec_geloest, tabelle, text
from spiele.rahmen import Spieler, loesung
from spiele.ton import ton

# ===== Logik =====
LEVELS = {1: (2, 5, 9), 2: (2, 7, 9), 3: (3, 8, 9), 4: (3, 10, 12), 5: (4, 12, 12)}  # k, n, max


def generate(word: str, level: int) -> tuple[list[int], list[int], list[list[int]]]:
    """n Gewichte zufällig auf k Waagen verteilt (je mindestens zwei); die Blöcke wiegen so viel
    wie ihre Gewichte. Liefert (Gewichte, Blöcke, Lösung als Gewicht-Indizes je Waage)."""
    k, n, mx = LEVELS[level]
    rnd = kern.seeded("waage", word, level)
    while True:
        weights = [1 + kern.rand_int(rnd, mx) for _ in range(n)]
        order = kern.shuffle(list(range(n)), rnd)
        groups: list[list[int]] = [[] for _ in range(k)]
        for i, w in enumerate(order):
            groups[i % k if i < 2 * k else kern.rand_int(rnd, k)].append(w)
        targets = [sum(weights[i] for i in g) for g in groups]
        if len(set(targets)) == k:
            return weights, targets, groups


SPEC = spec_geloest("waage", 5)


# ===== Oberfläche =====
class Feld(Raetsel):
    def __init__(self, rahmen) -> None:
        super().__init__(rahmen)
        self.scales = QGridLayout()
        self.body.addLayout(self.scales)
        self.body.addWidget(text("Vorrat – Gewicht antippen, dann eine Waage", "hint"))
        self.stock = QHBoxLayout()
        self.body.addLayout(self.stock)
        self.body.addStretch(1)

    def start(self, spieler: Spieler) -> str | None:
        self.spieler = spieler
        self.weights, self.targets, self.solution = generate(spieler.word, spieler.level)
        self.place = [-1] * len(self.weights)
        self.sel = -1
        self.moves = 0
        self.playing = True
        self._draw()
        self.starte_uhr(spieler.limit, lambda: self._end(False))
        return None

    def _load(self, s: int) -> int:
        return sum(self.weights[i] for i, at in enumerate(self.place) if at == s)

    def _gewicht(self, i: int):
        c = self.c
        sel = i == self.sel
        qss = (
            f"QPushButton {{ border-radius: 20px; font-weight: 700; font-size: 16px;"
            f" background: {c['accent'] if sel else c['cell']};"
            f" color: {c['accent_ink'] if sel else c['ink']}; border: 2px solid {c['accent']}; }}"
        )
        return knopf(str(self.weights[i]), lambda: self._tap_gewicht(i), size=42, qss=qss)

    def _tap_gewicht(self, i: int) -> None:
        if not self.playing:
            return
        if self.place[i] >= 0:
            self.place[i] = -1
            self.sel = -1
            self.moves += 1
            ton.play("drop")
        else:
            self.sel = -1 if self.sel == i else i
            ton.play("tap")
        self._draw()

    def _tap_waage(self, s: int) -> None:
        if not self.playing or self.sel < 0:
            return
        self.place[self.sel] = s
        self.sel = -1
        self.moves += 1
        self._draw()
        ton.play("good" if self._load(s) == self.targets[s] else "thud", 1.4)
        if all(at >= 0 for at in self.place) and all(
            self._load(s) == g for s, g in enumerate(self.targets)
        ):
            self._end(True)

    def _draw(self) -> None:
        c = self.c
        leeren(self.scales)
        for s, goal in enumerate(self.targets):
            have = self._load(s)
            even = have == goal
            card = QFrame()
            rand = c["ok"] if even else (c["accent"] if self.sel >= 0 else c["line"])
            card.setStyleSheet(
                f"QFrame {{ border: 2px solid {rand}; border-radius: 12px;"
                f" background: {c['cell']}; }} QLabel {{ border: none; }}"
            )
            lay = QVBoxLayout(card)
            neigung = max(-1.0, min(1.0, (have - goal) / max(4, goal * 0.5)))
            balken = "⟍" if neigung > 0.2 else ("⟋" if neigung < -0.2 else "—")
            lay.addWidget(
                text(
                    f"<span style='font-size:22px'>▣ {goal}  {balken}  "
                    f"{have if have else ''} ◡</span>",
                    rich=True,
                    center=True,
                )
            )
            pan = QHBoxLayout()
            pan.addStretch(1)
            for i, at in enumerate(self.place):
                if at == s:
                    pan.addWidget(self._gewicht(i))
            pan.addStretch(1)
            lay.addLayout(pan)
            lay.addWidget(
                text(f"Block <b>{goal}</b> · Schale <b>{have}</b>", rich=True, center=True)
            )
            ziel = knopf("hierher legen" if self.sel >= 0 else " ", lambda s=s: self._tap_waage(s))
            ziel.setEnabled(self.sel >= 0)
            lay.addWidget(ziel)
            self.scales.addWidget(card, s // 2, s % 2)
        leeren(self.stock)
        self.stock.addStretch(1)
        frei = [i for i, at in enumerate(self.place) if at < 0]
        for i in frei:
            self.stock.addWidget(self._gewicht(i))
        if not frei:
            self.stock.addWidget(text("leer", "hint"))
        self.stock.addStretch(1)
        self.standard_meta(f"Züge: {self.moves}")

    def _end(self, solved: bool) -> None:
        if not self.playing:
            return
        self.playing = False
        t, p = self.stop_uhr(), self.spieler
        zeilen = [
            [str(s + 1), str(self.targets[s]), " + ".join(str(self.weights[i]) for i in g)]
            for s, g in enumerate(self.solution)
        ]
        self.rahmen.finish(
            title=f"Alles im Gleichgewicht in {kern.fmt_tenths(t)}!"
            if solved
            else "Zeit abgelaufen",
            ok=solved,
            text=(f"Mit {self.moves} Zügen. " if solved else "Leider nicht ganz ausgeglichen. ")
            + "Deine Ergebniszeile:",
            fields=felder_geloest(p, solved, t, self.moves),
            extra=loesung(
                "Eine mögliche Lösung",
                "Waagen der Reihe nach; oft gibt es weitere.",
                tabelle(["Waage", "Block", "Gewichte"], zeilen),
            ),
            delay=900 if solved else 400,
        )
