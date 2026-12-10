"""Reaktionsfänger – Ziele treffen, bevor sie verschwinden (Python-Fassung von
src/games/reaktion.html). Die Spielfläche zeichnet ein eigenes Widget mit QPainter.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass

from PySide6.QtCore import QElapsedTimer, QPointF, Qt, QTimer
from PySide6.QtGui import QColor, QMouseEvent, QPainter, QPen
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

from spiele import kern
from spiele.rahmen import Spieler, Spielfeld, SpielFenster, label, panel
from spiele.ton import ton

# ===== Logik =====
# Spielstärke → Anzahl der Ziele und wie lange jedes sichtbar bleibt (ms)
LEVELS = {1: (25, 1400), 2: (30, 1100), 3: (35, 850), 4: (40, 700), 5: (45, 600)}
MISS_PENALTY = 20  # Abzug für einen Klick daneben


@dataclass
class Ziel:
    x: float  # Prozent der Fläche
    y: float
    gap: int  # Pause vor dem Ziel in ms


def generate(word: str, level: int) -> tuple[int, list[Ziel]]:
    """Ort und Wartezeit jedes Ziels; neue Ziele nicht direkt neben dem vorigen.
    Liefert (Sichtdauer ms, Ziele)."""
    count, show = LEVELS[level]
    rnd = kern.seeded("reaktion", word, level)
    out: list[Ziel] = []
    px = py = 50.0
    for _ in range(count):
        while True:  # do … while in JS
            x, y = 8 + rnd() * 84, 10 + rnd() * 80
            if math.hypot(x - px, (y - py) * 0.75) >= 22:
                break
        out.append(Ziel(x, y, 350 + kern.js_round(rnd() * 700)))
        px, py = x, y
    return show, out


def hit_points(ms: float, show: int) -> int:
    """100 bei sofortigem Klick, linear weniger bis 10 kurz vor dem Verschwinden."""
    return max(10, kern.js_round(100 * (1 - ms / show)))


# Ergebniszeile: Stärke | n Punkte | x/y Treffer | Ø n ms
def _parse(f: list[str]) -> kern.Record | None:
    if len(f) != 4:
        return None
    level, points = kern.parse_level(f[0], 5), kern.parse_count(f[1], "Punkte")
    hits, avg = kern.parse_ratio(f[2], "Treffer"), re.fullmatch(r"Ø (\d+) ms", f[3])
    if not level or points is None or not hits or not avg:
        return None
    return {"level": level, "points": points, "hits": hits[0], "total": hits[1], "avg": int(avg[1])}


SPEC = kern.Spec(
    id="reaktion",
    levels=5,
    parse=_parse,
    group=lambda r: kern.level_text(r["level"]),
    sort_key=lambda r: (-r["points"], -r["hits"], r["avg"]),
    columns=["Punkte", "Treffer", "Ø Reaktion"],
    cells=lambda r: [str(r["points"]), f"{r['hits']}/{r['total']}", f"{r['avg']} ms"],
)


# ===== Oberfläche =====
class Arena(QWidget):
    """Spielfläche: zeichnet Countdown und Ziel, meldet Klicks an das Feld."""

    RADIUS = 34

    def __init__(self, feld: Feld) -> None:
        super().__init__()
        self.feld = feld
        self.setMinimumSize(520, 380)
        self.countdown = ""
        self.ziel: Ziel | None = None
        self.pop = QElapsedTimer()  # für die Einblend-Animation
        self.miss = QElapsedTimer()
        self.anim = QTimer(self)
        self.anim.timeout.connect(self.update)
        self.anim.start(16)

    def zielpunkt(self) -> QPointF | None:
        if self.ziel is None:
            return None
        return QPointF(self.ziel.x / 100 * self.width(), self.ziel.y / 100 * self.height())

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802 - Qt-Name
        mitte = self.zielpunkt()
        pos = event.position()
        if (
            mitte is not None
            and math.hypot(pos.x() - mitte.x(), pos.y() - mitte.y()) <= self.RADIUS
        ):
            self.feld.treffer()
        else:
            self.feld.daneben()

    def paintEvent(self, _event) -> None:  # noqa: N802 - Qt-Name
        c = self.feld.rahmen.farben
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        rand = (
            QColor(c["bad"])
            if self.miss.isValid() and self.miss.elapsed() < 300
            else QColor(c["line"])
        )
        p.setPen(QPen(rand, 3))
        p.setBrush(QColor(c["well"]))
        p.drawRoundedRect(self.rect().adjusted(2, 2, -2, -2), 14, 14)
        if self.countdown:
            f = p.font()
            f.setPixelSize(96)
            f.setBold(True)
            p.setFont(f)
            p.setPen(QColor(c["accent"]))
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, self.countdown)
        mitte = self.zielpunkt()
        if mitte is not None:
            k = min(self.pop.elapsed() / 120, 1.0) if self.pop.isValid() else 1.0
            r = self.RADIUS * (0.4 + 0.6 * k)
            for i, col in enumerate((c["accent"], c["panel"], c["accent_2"])):
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(col))
                p.drawEllipse(mitte, r * (1 - i * 0.3), r * (1 - i * 0.3))


class Feld(Spielfeld):
    def __init__(self, rahmen: SpielFenster) -> None:
        super().__init__(rahmen)
        self.show_ms, self.ziele = 0, []
        self.i = self.points = self.hits = 0
        self.sum_ms = 0.0
        self.playing = self.visible = False
        self.n = 3
        self.shown = QElapsedTimer()
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self._next_step = self._appear

        def schritt() -> None:
            self._next_step()

        self.timer.timeout.connect(schritt)

        box, lay = panel()
        hud = QHBoxLayout()
        self.score = label("0", "clock")
        hud.addWidget(self.score)
        self.meta = label("", "hint")
        self.meta.setAlignment(Qt.AlignmentFlag.AlignRight)
        hud.addWidget(self.meta, 1)
        lay.addLayout(hud)
        self.arena = Arena(self)
        lay.addWidget(self.arena, 1)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(box, 1)

    def _plane(self, ms: int, step) -> None:
        self._next_step = step
        self.timer.start(ms)

    def _meta(self) -> None:
        self.score.setText(str(self.points))
        self.meta.setText(
            f"{kern.level_text(self.spieler.level)}\n"
            f"Ziel {self.i + (1 if self.visible else 0)}/{len(self.ziele)}"
            f" · Treffer {self.hits}"
        )

    def start(self, spieler: Spieler) -> str | None:
        self.spieler = spieler
        self.show_ms, self.ziele = generate(spieler.word, spieler.level)
        self.i = self.points = self.hits = 0
        self.sum_ms = 0.0
        self.visible = self.playing = False
        self.arena.ziel = None
        self._meta()
        self.n = 3
        self.arena.countdown = "3"
        self._plane(700, self._countdown)
        return None

    def _countdown(self) -> None:
        self.n -= 1
        if self.n > 0:
            self.arena.countdown = str(self.n)
            ton.play("tick", 0.6)
            self._plane(700, self._countdown)
            return
        ton.play("start")
        self.arena.countdown = ""
        self.playing = True
        self._next()

    def _next(self) -> None:
        if self.i >= len(self.ziele):
            self._end()
            return
        self._plane(self.ziele[self.i].gap, self._appear)

    def _appear(self) -> None:
        self.arena.ziel = self.ziele[self.i]
        self.arena.pop.start()
        self.visible = True
        self.shown.start()
        self._meta()
        self._plane(self.show_ms, self._expire)

    def _hide(self) -> None:
        self.arena.ziel = None
        self.visible = False
        self.i += 1

    def _expire(self) -> None:
        self._hide()
        self._meta()
        self._next()

    def treffer(self) -> None:
        if not self.playing or not self.visible:
            return
        self.timer.stop()
        ms = min(self.shown.elapsed(), self.show_ms)
        self.points += hit_points(ms, self.show_ms)
        self.hits += 1
        self.sum_ms += ms
        ton.play("hit", 0.8 + 0.6 * (1 - ms / self.show_ms))
        self._hide()
        self._meta()
        self._next()

    def daneben(self) -> None:
        if not self.playing:
            return
        self.points = max(0, self.points - MISS_PENALTY)
        self.arena.miss.start()
        self._meta()
        ton.play("bad")

    def abbrechen(self) -> None:
        self.playing = False
        self.timer.stop()

    def _end(self) -> None:
        self.playing = False
        p = self.spieler
        avg = kern.js_round(self.sum_ms / self.hits) if self.hits else 0
        n = len(self.ziele)
        self.rahmen.finish(
            title=f"{self.points} Punkte!",
            text=f"{self.hits} von {n} Zielen getroffen, im Schnitt nach {avg} ms. "
            "Deine Ergebniszeile:",
            fields=[
                kern.level_text(p.level),
                f"{self.points} Punkte",
                f"{self.hits}/{n} Treffer",
                f"Ø {avg} ms",
            ],
            delay=500,
        )
