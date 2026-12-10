"""Sortierband – fallende Teile nach Farbe oder Form sortieren
(Python-Fassung von src/games/sortierband.html)."""

from __future__ import annotations

from PySide6.QtCore import QElapsedTimer, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QKeyEvent, QPainter, QPen
from PySide6.QtWidgets import QPushButton

from spiele import kern
from spiele.bausteine import Leinwand, Raetsel, anteil, anzahl, spec_felder, text, zeile
from spiele.rahmen import Spieler
from spiele.ton import ton

# ===== Logik =====
# Stärke → (Zahl der Teile, Fallzeit erstes Teil ms, Fallzeit letztes Teil ms)
LEVELS = {
    1: (30, 3000, 1600),
    2: (40, 2500, 1200),
    3: (50, 2000, 900),
    4: (60, 1700, 750),
    5: (70, 1500, 650),
}
# Regel 0: nach Farbe (blau links, orange rechts); Regel 1: nach Form (rund links, eckig rechts)
RULES = [("Farbe", "blau", "orange"), ("Form", "rund", "eckig")]


def generate(word: str, level: int) -> list[dict]:
    """Farbe und Form zufällig; die Regel wechselt alle 4–8 Teile."""
    count, t_from, t_to = LEVELS[level]
    rnd = kern.seeded("sortierband", word, level)
    items = []
    rule, left = kern.rand_int(rnd, 2), 0
    for i in range(count):
        if left <= 0:  # JS: if (left-- <= 0) { … left = 4 + … } – die Zuweisung gewinnt
            if i:
                rule = 1 - rule
            left = 4 + kern.rand_int(rnd, 5)
        else:
            left -= 1
        items.append(
            {
                "color": kern.rand_int(rnd, 2),
                "shape": kern.rand_int(rnd, 2),
                "rule": rule,
                "ms": kern.js_round(t_from + (t_to - t_from) * i / (count - 1)),
            }
        )
    return items


def side_for(item: dict) -> int:
    """Richtige Seite (0 links, 1 rechts) nach der Regel des Teils."""
    return item["color"] if item["rule"] == 0 else item["shape"]


SPEC = spec_felder(
    "sortierband",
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
        self.rule = text("", "big", center=True)
        self.band = Leinwand(self._male, mindest=(300, 300))
        self.band.setMaximumWidth(360)
        self.left = self._knopf(0)
        self.right = self._knopf(1)
        for w in (self.rule, zeile(self.band), zeile(self.left, self.right)):
            self.body.addWidget(w)
        self.body.addStretch(1)
        self.takt = QTimer(self)
        self.takt.setInterval(16)
        self.takt.timeout.connect(self._fall)
        self.t0 = QElapsedTimer()
        self.items: list[dict] = []
        self.i = self.points = self.right_n = 0
        self.active = self.rule_shown = False
        self.pos = 0.0
        self.rand = ""

    def _knopf(self, seite: int) -> QPushButton:
        b = QPushButton()
        b.setMinimumSize(170, 60)
        b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        b.pressed.connect(lambda: self.judge(seite))
        return b

    def _male(self, p: QPainter, w: float, h: float) -> None:
        c = self.c
        rand = {"good": c["ok"], "wrong": c["bad"]}.get(self.rand, c["line"])
        p.setPen(QPen(QColor(rand), 4 if self.rand else 1))
        p.setBrush(QColor(c["well"]))
        p.drawRoundedRect(QRectF(2, 2, w - 4, h - 4), 10, 10)
        p.fillRect(QRectF(2, h - 8, w - 4, 6), QColor(c["bad"]))
        if self.active:
            it = self.items[self.i]
            size = 64
            r = QRectF((w - size) / 2, self.pos * (h - size - 8), size, size)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(c["p1"] if it["color"] == 0 else c["p2"]))
            rad = size / 2 if it["shape"] == 0 else 6
            p.drawRoundedRect(r, rad, rad)

    def start(self, spieler: Spieler) -> str | None:
        self.spieler = spieler
        self.items = generate(spieler.word, spieler.level)
        self.i = self.points = self.right_n = 0
        self.active = self.rule_shown = False
        self.playing = True
        self._meta()
        self.setFocus()
        self._show_rule(self.items[0]["rule"], False)
        self.spaeter(1200, self._spawn)
        return None

    def _meta(self) -> None:
        self.clock.setText(str(self.points))
        n = len(self.items)
        self.meta.setText(
            f"{kern.level_text(self.spieler.level)}\n"
            f"Teil {min(self.i + 1, n) if self.active else self.i}/{n} · richtig {self.right_n}"
        )

    def _show_rule(self, rule: int, flash: bool) -> None:
        name, links, rechts = RULES[rule]
        if flash:
            ton.play("whoosh")
            self.rule.setText(f"Neue Regel: nach {name}")
            self.rule.setStyleSheet(f"color: {self.c['warn']};")
        else:
            self.rule.setText(f"Sortieren nach {name}")
            self.rule.setStyleSheet("")
        self.left.setText(f"← {links}")
        self.right.setText(f"{rechts} →")

    def _spawn(self) -> None:
        """Nächstes Teil; wechselt die Regel, zuerst 1,3 s lang die neue Regel zeigen."""
        if self.i >= len(self.items):
            self._end()
            return
        it = self.items[self.i]
        if self.i > 0 and it["rule"] != self.items[self.i - 1]["rule"] and not self.rule_shown:
            self.rule_shown = True
            self._show_rule(it["rule"], True)
            self.spaeter(1300, self._spawn)
            return
        self.rule_shown = False
        self._show_rule(it["rule"], False)
        self.active = True
        self.pos = 0.0
        self._meta()
        self.t0.start()
        self.takt.start()

    def _fall(self) -> None:
        if not self.active or not self.playing:
            self.takt.stop()
            return
        f = self.t0.elapsed() / self.items[self.i]["ms"]
        if f >= 1:
            self.judge(-1)
            return
        self.pos = f
        self.band.update()

    def judge(self, side: int) -> None:
        """side: 0 links, 1 rechts, -1 zu spät."""
        if not self.active or not self.playing:
            return
        self.active = False
        self.takt.stop()
        it = self.items[self.i]
        ok = side == side_for(it)
        if ok:
            rest = max(0, 1 - self.t0.elapsed() / it["ms"])
            self.points += 10 + kern.js_round(10 * rest)
            self.right_n += 1
        ton.play("good" if ok else "bad", (1.2 if side else 1) if ok else 1)
        self.rand = "good" if ok else "wrong"
        self.band.update()
        QTimer.singleShot(220, self, self._rand_weg)
        self.i += 1
        self._meta()
        self.spaeter(250, self._spawn)

    def _rand_weg(self) -> None:
        self.rand = ""
        self.band.update()

    def keyPressEvent(self, ev: QKeyEvent) -> None:  # noqa: N802 - Qt-Name
        seite = {Qt.Key.Key_Left: 0, Qt.Key.Key_Right: 1}.get(Qt.Key(ev.key()))
        if self.playing and seite is not None:
            if not ev.isAutoRepeat():
                self.judge(seite)
        else:
            super().keyPressEvent(ev)

    def abbrechen(self) -> None:
        self.takt.stop()
        self.active = False
        super().abbrechen()

    def _end(self) -> None:
        self.playing = False
        self.takt.stop()
        p, n = self.spieler, len(self.items)
        self.rahmen.finish(
            title=f"{self.points} Punkte!",
            text=f"{self.right_n} von {n} Teilen richtig sortiert. Deine Ergebniszeile:",
            fields=[
                kern.level_text(p.level),
                f"{self.points} Punkte",
                f"{self.right_n}/{n} richtig",
            ],
            delay=500,
        )
