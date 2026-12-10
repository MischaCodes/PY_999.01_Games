"""Ampel – nur bei Grün drücken (Python-Fassung von src/games/ampel.html)."""

from __future__ import annotations

from PySide6.QtCore import QElapsedTimer, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QKeyEvent, QPainter, QRadialGradient

from spiele import kern
from spiele.bausteine import Leinwand, Raetsel, anteil, anzahl, knopf, spec_felder, text, zeile
from spiele.rahmen import Spieler
from spiele.ton import ton

# ===== Logik =====
# Stärke → (Zahl der Signale, Sichtdauer am Anfang ms, Anteil grüner Signale)
LEVELS = {
    1: (25, 1300, 0.6),
    2: (30, 1100, 0.55),
    3: (35, 950, 0.5),
    4: (40, 800, 0.45),
    5: (45, 700, 0.4),
}
TRAPS = [["red"], ["yellow"], ["red", "yellow"]]  # Fallen: welche Lampen leuchten
FOUL_PENALTY, SPEEDUP = 30, 0.35
LAMPEN = {"red": "#e5483b", "yellow": "#f2b705", "green": "#31c45a"}


def generate(word: str, level: int) -> list[dict]:
    """Je Signal die Lampen, die Sichtdauer (bis zum Ende 35 % kürzer) und die dunkle Pause
    davor (350–1100 ms). Nie mehr als drei Fallen hintereinander."""
    count, show, green_share = LEVELS[level]
    rnd = kern.seeded("ampel", word, level)
    out, traps = [], 0
    for i in range(count):
        green = traps >= 3 or rnd() < green_share
        traps = 0 if green else traps + 1
        lamps = ["green"] if green else TRAPS[kern.rand_int(rnd, len(TRAPS))]
        out.append(
            {
                "lamps": lamps,
                "show": kern.js_round(show * (1 - SPEEDUP * i / count)),
                "gap": 350 + kern.js_round(rnd() * 750),
            }
        )
    return out


def hit_points(ms: float, show: int) -> int:
    """100 bei sofortigem Druck, linear weniger bis 10 kurz vor dem Umschalten."""
    return max(10, kern.js_round(100 * (1 - ms / show)))


SPEC = spec_felder(
    "ampel",
    5,
    [("points", anzahl("Punkte")), ("hits", anteil("Grün")), ("fouls", anzahl("Fehlstarts"))],
    has_limit=False,
    sort_key=lambda r: (-r["points"], r["fouls"], -r["hits"][0]),
    columns=["Punkte", "Grün", "Fehlstarts"],
    cells=lambda r: [str(r["points"]), f"{r['hits'][0]}/{r['hits'][1]}", str(r["fouls"])],
)


# ===== Oberfläche =====
class Feld(Raetsel):
    def __init__(self, rahmen) -> None:
        super().__init__(rahmen)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.ampel = Leinwand(self._male, lambda x, y: self.press(), mindest=(160, 380))
        self.ampel.setFixedWidth(180)
        los = knopf("Los!", self.press)
        los.setObjectName("primary")
        los.setMinimumSize(180, 56)
        los.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        los.pressed.connect(self.press)
        los.clicked.disconnect()
        self.gain = text("", center=True)
        for w in (zeile(self.ampel), zeile(los), self.gain):
            self.body.addWidget(w)
        self.body.addStretch(1)
        self.shown = QElapsedTimer()
        self.liste: list[dict] = []
        self.on: list[str] = []
        self.countdown = ""
        self.blitz = ""
        self.i = self.points = self.hits = self.fouls = 0
        self.lit = self.pressed = self.bereit = False

    def _male(self, p: QPainter, w: float, h: float) -> None:
        c = self.c
        rand = {"hit": c["ok"], "miss": c["bad"]}.get(self.blitz, "#202326")
        p.setPen(QColor(rand))
        p.setBrush(QColor("#202326"))
        p.drawRoundedRect(QRectF(20, 4, w - 40, h - 8), 26, 26)
        r = min((w - 40) * 0.36, (h - 8) / 7)
        for k, name in enumerate(LAMPEN):
            m = QPointF(w / 2, 4 + (h - 8) * (k + 0.5) / 3)
            g = QRadialGradient(m - QPointF(r * 0.3, r * 0.4), r * 1.2)
            if name in self.on:
                g.setColorAt(0, QColor("#ffffff"))
                g.setColorAt(0.45, QColor(LAMPEN[name]))
                g.setColorAt(1, QColor(LAMPEN[name]).darker(160))
            else:
                g.setColorAt(0, QColor("#5a5f66"))
                g.setColorAt(1, QColor("#2a2d31"))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(g)
            p.drawEllipse(m, r, r)
        if self.countdown:
            f = QFont(p.font())
            f.setPixelSize(64)
            f.setBold(True)
            p.setFont(f)
            p.setPen(QColor("#ffffff"))
            p.drawText(QRectF(0, 0, w, h), Qt.AlignmentFlag.AlignCenter, self.countdown)

    def _light(self, on: list[str]) -> None:
        self.on = on
        self.ampel.update()

    def start(self, spieler: Spieler) -> str | None:
        self.spieler = spieler
        self.liste = generate(spieler.word, spieler.level)
        self.i = self.points = self.hits = self.fouls = 0
        self.lit = self.bereit = False
        self.blitz = ""
        self.gain.setText("")
        self._light([])
        self.playing = True
        self._meta()
        self.setFocus()
        self.n = 3
        self.countdown = "3"
        self.spaeter(700, self._tick)
        return None

    def _tick(self) -> None:
        self.n -= 1
        if self.n > 0:
            self.countdown = str(self.n)
            ton.play("tick", 0.6)
            self.ampel.update()
            self.spaeter(700, self._tick)
            return
        ton.play("start")
        self.countdown = ""
        self.bereit = True
        self._next()

    def _meta(self) -> None:
        self.clock.setText(str(self.points))
        self.meta.setText(
            f"{kern.level_text(self.spieler.level)}\n"
            f"Signal {min(self.i + 1, len(self.liste)) if self.bereit else 0}/{len(self.liste)}"
            f" · Grün {self.hits} · Fehlstarts {self.fouls}"
        )

    def _next(self) -> None:
        """Nächstes Signal nach seiner dunklen Pause – oder Spielende."""
        if self.i >= len(self.liste):
            self._end()
            return
        nr = self.i
        self.spaeter(self.liste[nr]["gap"], lambda: self.i == nr and self._appear())

    def _appear(self) -> None:
        s = self.liste[self.i]
        self._light(s["lamps"])
        self.lit, self.pressed = True, False
        self.shown.start()
        self._meta()
        nr = self.i
        self.spaeter(s["show"], lambda: self.i == nr and self.lit and self._off())

    def _off(self) -> None:
        self._light([])
        self.lit = False
        self.i += 1
        self._next()

    def press(self) -> None:
        """Bei Grün Punkte und gleich weiter, sonst Fehlstart."""
        if not self.playing or not self.bereit:
            return
        c = self.c
        s = self.liste[self.i] if self.i < len(self.liste) else None
        if s and self.lit and not self.pressed and s["lamps"][0] == "green":
            self.pressed = True
            gain = hit_points(self.shown.elapsed(), s["show"])
            self.points += gain
            self.hits += 1
            self.gain.setStyleSheet(f"font-size: 20px; font-weight: 700; color: {c['ok']};")
            self.gain.setText(f"+{gain}")
            ton.play("coin", 0.8 + 0.6 * gain / 100)
            self.blitz = "hit"
            self._off()
        else:
            self.fouls += 1
            self.points = max(0, self.points - FOUL_PENALTY)
            self.gain.setStyleSheet(f"font-size: 20px; font-weight: 700; color: {c['bad']};")
            self.gain.setText(f"Fehlstart −{FOUL_PENALTY}")
            ton.play("bad")
            self.blitz = "miss"
        self.ampel.update()
        self._meta()

    def keyPressEvent(self, ev: QKeyEvent) -> None:  # noqa: N802 - Qt-Name
        if ev.key() == Qt.Key.Key_Space and not ev.isAutoRepeat() and self.playing:
            self.press()
        else:
            super().keyPressEvent(ev)

    def _end(self) -> None:
        self.playing = False
        p = self.spieler
        greens = sum(1 for s in self.liste if s["lamps"][0] == "green")
        fehl = "Fehlstart" if self.fouls == 1 else "Fehlstarts"
        self.rahmen.finish(
            title=f"{self.points} Punkte!",
            text=f"{self.hits} von {greens} grünen Signalen erwischt, {self.fouls} {fehl}. "
            "Deine Ergebniszeile:",
            fields=[
                kern.level_text(p.level),
                f"{self.points} Punkte",
                f"{self.hits}/{greens} Grün",
                f"{self.fouls} Fehlstarts",
            ],
            delay=500,
        )
