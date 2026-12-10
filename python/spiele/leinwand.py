"""Gemeinsame Hilfen der Echtzeit-Spiele (Python-Fassung von src/shared/canvas.js).

Die Spiele rechnen wie im Browser in einem festen Koordinatensystem aus „Einheiten“
(z. B. 400 × 500). Beim Zeichnen skaliert :class:`Spielflaeche` den QPainter auf die
tatsächliche Größe, so verhält sich das Spiel in jedem Fenster gleich.

Aufbau eines Spiels::

    class Feld(EchtzeitFeld):
        VW, VH = 400, 500
        TASTEN = {Qt.Key.Key_Left: "left", Qt.Key.Key_Right: "right"}

        def beginne(self, p):           # Spiel aufbauen (nach start)
        def schritt(self, dt):          # je Bild, dt in Sekunden (höchstens 0,05)
        def malen(self, p, t):          # zeichnen in Einheiten (p ist ein QPainter)
"""

from __future__ import annotations

import math
import random
import re
from collections.abc import Callable

from PySide6.QtCore import QElapsedTimer, QPointF, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QFontMetricsF,
    QKeyEvent,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPolygonF,
    QRadialGradient,
)
from PySide6.QtWidgets import QGridLayout, QLabel, QPushButton, QSizePolicy, QWidget

from spiele import kern
from spiele.bausteine import Raetsel, anzahl, spec_felder
from spiele.rahmen import Spieler, label
from spiele.ton import ton


# ---------------------------------------------------------------- Ergebniszeile
def score_spec(game_id: str, unit: str) -> kern.Spec:
    """Stärke | Limit | n Punkte | <unit> n – mehr Punkte zuerst, bei Gleichstand wer weiter
    kam (scoreGame in canvas.js)."""
    muster = re.compile(f"^{unit} (\\d+)$")

    def welle(f: str) -> int | None:
        m = muster.match(f)
        return int(m.group(1)) if m else None

    return spec_felder(
        game_id,
        5,
        [("points", anzahl("Punkte")), ("wave", welle)],
        sort_key=lambda r: (-r["points"], -r["wave"]),
        columns=["Punkte", unit],
        cells=lambda r: [str(r["points"]), str(r["wave"])],
    )


def clamp(v: float, lo: float, hi: float) -> float:
    return lo if v < lo else hi if v > hi else v


# ---------------------------------------------------------------- Farben
# Weltraum: das Spielfeld ist immer ein dunkles Cockpit (auch im Hellmodus), wie in common.css.
COCKPIT = {
    "panel": "#0f1226",
    "ink": "#e8eaff",
    "muted": "#8d93c0",
    "line": "#2a2f5a",
    "cell": "#181c3a",
    "well": "#070919",
    "accent": "#8f92ff",
    "accent_2": "#d08cff",
    "accent_ink": "#0b0d20",
    "accent_soft": "#272a52",
    "ok": "#5cf0a0",
    "bad": "#ff6f6f",
    "warn": "#ffb347",
    "lamp": "#ffe066",
    "p1": "#7aa8ff",
    "p2": "#ff9a5c",
    "p3": "#5cf0a0",
    "p4": "#ffd84a",
    "p5": "#d08cff",
    "p6": "#ff6f6f",
}


def rgb_of(c: str) -> tuple[int, int, int]:
    """Farbe "#rrggbb" in (r, g, b); andere Schreibweisen ergeben Grau."""
    m = re.fullmatch(r"#?([0-9a-fA-F]{6})", (c or "").strip())
    if not m:
        return (128, 128, 128)
    n = int(m.group(1), 16)
    return (n >> 16, (n >> 8) & 255, n & 255)


def farbe(c: str, a: float = 1.0) -> QColor:
    """QColor aus "#rrggbb" mit Deckkraft a."""
    q = QColor(c)
    q.setAlphaF(max(0.0, min(1.0, a)))
    return q


def shade(c: str, k: float, a: float = 1.0) -> QColor:
    """Aufhellen (k > 0, bis 1 = weiß) oder abdunkeln (k < 0, bis -1 = schwarz)."""
    r, g, b = (kern.js_round(v + (255 - v) * k if k >= 0 else v * (1 + k)) for v in rgb_of(c))
    q = QColor(r, g, b)
    q.setAlphaF(max(0.0, min(1.0, a)))
    return q


# ---------------------------------------------------------------- Zeichenhilfen
def kreis(p: QPainter, x: float, y: float, r: float, fill=None, pen: QPen | None = None) -> None:
    """Kreis um (x, y); fill: Farbtext, QColor oder Brush/Verlauf."""
    p.setPen(pen if pen is not None else Qt.PenStyle.NoPen)
    if fill is None:
        p.setBrush(Qt.BrushStyle.NoBrush)
    else:
        p.setBrush(QColor(fill) if isinstance(fill, str) else fill)
    p.drawEllipse(QPointF(x, y), r, r)


def rechteck(p: QPainter, x: float, y: float, w: float, h: float, fill, radius: float = 0) -> None:
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(fill) if isinstance(fill, str) else fill)
    if radius:
        p.drawRoundedRect(QRectF(x, y, w, h), radius, radius)
    else:
        p.drawRect(QRectF(x, y, w, h))


def linie(
    p: QPainter, pts: list[tuple[float, float]], color, width: float = 1, *, zu: bool = False
) -> None:
    pen = QPen(QColor(color) if isinstance(color, str) else color, width)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)
    poly = QPolygonF([QPointF(x, y) for x, y in pts])
    if zu:
        p.drawPolygon(poly)
    else:
        p.drawPolyline(poly)


def flaeche(p: QPainter, pts: list[tuple[float, float]], fill, pen: QPen | None = None) -> None:
    """Gefülltes Vieleck aus Punkten."""
    p.setPen(pen if pen is not None else Qt.PenStyle.NoPen)
    p.setBrush(QColor(fill) if isinstance(fill, str) else fill)
    p.drawPolygon(QPolygonF([QPointF(x, y) for x, y in pts]))


def polygon(x: float, y: float, r: float, n: int, rot: float) -> list[tuple[float, float]]:
    """Ecken eines regelmäßigen Vielecks mit n Ecken um (x, y), gedreht um rot."""
    return [
        (x + r * math.cos(rot + i * 2 * math.pi / n), y + r * math.sin(rot + i * 2 * math.pi / n))
        for i in range(n)
    ]


def orb(p: QPainter, x: float, y: float, r: float, color: str) -> None:
    """Kugel mit Glanzlicht (Licht von links oben)."""
    g = QRadialGradient(QPointF(x, y), r, QPointF(x - r * 0.35, y - r * 0.4))
    g.setColorAt(0, shade(color, 0.6))
    g.setColorAt(0.45, shade(color, 0))
    g.setColorAt(1, shade(color, -0.45))
    kreis(p, x, y, r, QBrush(g))


def halo(p: QPainter, x: float, y: float, r: float, color: str, a: float = 0.6) -> None:
    """Weicher Lichthof um (x, y) mit Radius r."""
    if r <= 0:
        return
    g = QRadialGradient(QPointF(x, y), r)
    g.setColorAt(0, shade(color, 0.3, a))
    g.setColorAt(0.4, shade(color, 0, a * 0.45))
    g.setColorAt(1, shade(color, 0, 0))
    kreis(p, x, y, r, QBrush(g))


def grad_rect(
    p: QPainter, x: float, y: float, w: float, h: float, color: str, radius: float = 0
) -> None:
    """Rechteck mit senkrechtem Verlauf (oben heller, unten dunkler) und runden Ecken."""
    g = QLinearGradient(0, y, 0, y + h)
    g.setColorAt(0, shade(color, 0.28))
    g.setColorAt(1, shade(color, -0.18))
    rechteck(p, x, y, w, h, QBrush(g), radius)


def schrift(p: QPainter, size: float, gewicht: int = 700) -> None:
    f = QFont()
    f.setPixelSize(max(1, round(size)))
    f.setWeight(QFont.Weight(gewicht))
    p.setFont(f)


def text_mitte(
    p: QPainter, t: str, x: float, y: float, size: float, color, gewicht: int = 700
) -> None:
    """Text mittig um (x, y). Die Schrift wird in Pixeln gesetzt und mitskaliert."""
    schrift(p, size, gewicht)
    p.setPen(QColor(color) if isinstance(color, str) else color)
    p.drawText(QRectF(x - 1000, y - size, 2000, size * 2), Qt.AlignmentFlag.AlignCenter, t)


def text_rand(
    p: QPainter,
    t: str,
    x: float,
    y: float,
    size: float,
    color,
    rand,
    breite: float = 3,
    gewicht: int = 800,
) -> None:
    """Text mittig um (x, y) mit Kontur (strokeText + fillText)."""
    f = QFont()
    f.setPixelSize(max(1, round(size)))
    f.setWeight(QFont.Weight(gewicht))
    fm = QFontMetricsF(f)
    weg = QPainterPath()
    weg.addText(
        QPointF(x - fm.horizontalAdvance(t) / 2, y + (fm.ascent() - fm.descent()) / 2), f, t
    )
    pen = QPen(QColor(rand) if isinstance(rand, str) else rand, breite)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    p.strokePath(weg, pen)
    p.fillPath(weg, QColor(color) if isinstance(color, str) else color)


def ist_tipptaste(ev: QKeyEvent) -> bool:
    """Leertaste oder Eingabetaste (zum Auslösen, Fallenlassen, Abschießen)."""
    return Qt.Key(ev.key()) in (Qt.Key.Key_Space, Qt.Key.Key_Return, Qt.Key.Key_Enter)


def banner(p: QPainter, t: str, x: float, y: float, size: float, c: dict[str, str]) -> None:
    """Hinweistext mittig bei (x, y) in einem abgerundeten Kasten (drawBanner)."""
    p.save()
    schrift(p, size, 800)
    w = QFontMetricsF(p.font()).horizontalAdvance(t) + size * 1.6
    h = size * 1.9
    a0 = p.opacity()
    accent = c.get("accent") or c["ink"]
    halo(p, x, y, w / 2 + 12, accent, 0.25 * a0)
    p.setOpacity(a0 * 0.9)
    rechteck(p, x - w / 2, y - h / 2, w, h, c["panel"], h / 2)
    p.setOpacity(a0)
    p.setPen(QPen(QColor(accent), 1.5))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawRoundedRect(QRectF(x - w / 2, y - h / 2, w, h), h / 2, h / 2)
    text_mitte(p, t, x, y + size * 0.05, size, c["ink"], 800)
    p.restore()


def make_stars(rnd: Callable[[], float], n: int, w: float, h: float) -> list[dict]:
    """Feste Liste zufälliger Sterne (aus dem Codewort, also für alle gleich)."""
    out = []
    for _ in range(n):
        x = rnd() * w
        y = rnd() * h
        r = 0.5 + rnd() * 1.1
        out.append({"x": x, "y": y, "r": r, "a": 0.25 + rnd() * 0.45})
    return out


def draw_stars(
    p: QPainter, stars: list[dict], color: str, t: float, drift: float, h: float
) -> None:
    """Sterne zeichnen; mit drift > 0 ziehen sie langsam nach unten und funkeln leicht."""
    a0 = p.opacity()
    for i, s in enumerate(stars):
        tw = 0.65 + 0.35 * math.sin(t * (1.3 + (i % 5) * 0.4) + i)
        y = math.fmod(s["y"] + t * drift * s["r"], h) if drift else s["y"]
        a = min(1, s["a"] * 1.6) * tw
        if s["r"] > 1.2:
            p.setOpacity(a0 * a * 0.25)
            kreis(p, s["x"], y, s["r"] * 3, color)
        p.setOpacity(a0 * a)
        kreis(p, s["x"], y, s["r"], color)
    p.setOpacity(a0)


def draw_bursts(p: QPainter, liste: list[dict]) -> None:
    """Explosionsringe { x, y, t, dur, r, color }: wachsen in dur Sekunden auf r an."""
    a0 = p.opacity()
    for b in liste:
        k = 1 - b["t"] / b["dur"]
        if k < 0.5:
            halo(p, b["x"], b["y"], b["r"] * (0.5 + k), b["color"], 0.9 * (1 - 2 * k))
        p.setOpacity(a0 * max(0.0, 1 - k))
        kreis(p, b["x"], b["y"], 4 + b["r"] * k, None, QPen(QColor(b["color"]), 3 * (1 - k) + 0.5))
    p.setOpacity(a0)


class Funken:
    """Partikel (nur Bild): burst, emit, update, draw. Benutzt das Modul random wie
    Math.random in JS, damit der Spielablauf aus dem Codewort für alle gleich bleibt."""

    def __init__(self) -> None:
        self.liste: list[dict] = []

    def burst(
        self,
        x: float,
        y: float,
        color: str,
        n: int = 14,
        speed: float = 120,
        life: float = 0.7,
        gravity: float = 0,
    ) -> None:
        for _ in range(n):
            a = random.random() * 2 * math.pi
            v = speed * (0.3 + random.random() * 0.7)
            self.liste.append(
                {
                    "x": x,
                    "y": y,
                    "vx": math.cos(a) * v,
                    "vy": math.sin(a) * v,
                    "t": life * (0.5 + random.random() * 0.5),
                    "life": life,
                    "color": color,
                    "g": gravity,
                    "r": 1 + random.random() * 1.8,
                }
            )

    def emit(
        self,
        x: float,
        y: float,
        vx: float,
        vy: float,
        color: str,
        life: float = 0.4,
        r: float = 2,
    ) -> None:
        self.liste.append(
            {
                "x": x,
                "y": y,
                "vx": vx,
                "vy": vy,
                "t": life,
                "life": life,
                "color": color,
                "g": 0,
                "r": r,
            }
        )

    def update(self, dt: float) -> None:
        for q in self.liste:
            q["t"] -= dt
            q["x"] += q["vx"] * dt
            q["y"] += q["vy"] * dt
            q["vy"] += q["g"] * dt
            q["vx"] *= 1 - 1.5 * dt
            q["vy"] *= 1 - 1.5 * dt
        self.liste = [q for q in self.liste if q["t"] > 0]

    def draw(self, p: QPainter) -> None:
        p.save()
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Plus)
        for q in self.liste:
            k = q["t"] / q["life"]
            p.setOpacity(k)
            kreis(p, q["x"], q["y"], q["r"] * (0.5 + k), q["color"])
        p.restore()

    def clear(self) -> None:
        self.liste = []


# ---------------------------------------------------------------- Spielfläche
class Spielflaeche(QWidget):
    """Zeichenfläche mit festem Seitenverhältnis VW:VH; rechnet Zeiger in Einheiten um."""

    def __init__(self, feld: EchtzeitFeld) -> None:
        super().__init__()
        self.feld = feld
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMouseTracking(True)
        self.treffer = 0.0  # farbiger Rand nach einem Treffer, Restzeit in s
        self.treffer_farbe = "bad"  # Farbname des Rands (bad, ok …)

    @property
    def k(self) -> float:
        """Faktor Einheiten → Pixel."""
        return min(self.width() / self.feld.VW, self.height() / self.feld.VH)

    def _versatz(self) -> tuple[float, float]:
        k = self.k
        return (self.width() - self.feld.VW * k) / 2, (self.height() - self.feld.VH * k) / 2

    def paintEvent(self, _event) -> None:  # noqa: N802 - Qt-Name
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        ox, oy = self._versatz()
        k = self.k
        rect = QRectF(ox, oy, self.feld.VW * k, self.feld.VH * k)
        weg = QPainterPath()
        weg.addRoundedRect(rect, 12, 12)
        p.setClipPath(weg)
        self.feld.hintergrund(p, rect)
        p.translate(ox, oy)
        p.scale(k, k)
        self.feld.malen(p)
        p.resetTransform()
        p.setClipping(False)
        c = self.feld.cc
        rand = c[self.treffer_farbe] if self.treffer > 0 else c["line"]
        p.setPen(QPen(QColor(rand), 4 if self.treffer > 0 else 1))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(rect.adjusted(0.5, 0.5, -0.5, -0.5), 12, 12)

    def _pos(self, event) -> tuple[float, float]:
        ox, oy = self._versatz()
        k = self.k or 1
        pos = event.position()
        return (pos.x() - ox) / k, (pos.y() - oy) / k

    def mousePressEvent(self, event) -> None:  # noqa: N802 - Qt-Name
        self.setFocus()
        self.feld.zeiger_runter(*self._pos(event))

    def mouseMoveEvent(self, event) -> None:  # noqa: N802 - Qt-Name
        self.feld.zeiger_bewegt(*self._pos(event), bool(event.buttons()))

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802 - Qt-Name
        self.feld.zeiger_hoch(*self._pos(event))

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802 - Qt-Name
        if not self.feld.taste_runter(event):
            super().keyPressEvent(event)

    def keyReleaseEvent(self, event: QKeyEvent) -> None:  # noqa: N802 - Qt-Name
        if not self.feld.taste_hoch(event):
            super().keyReleaseEvent(event)

    def focusOutEvent(self, event) -> None:  # noqa: N802 - Qt-Name
        self.feld.held.clear()
        super().focusOutEvent(event)


class _Halter(QWidget):
    """Hält die Spielfläche mittig, so breit wie möglich (höchstens BREITE), im Verhältnis VW:VH."""

    def __init__(self, flaeche: Spielflaeche) -> None:
        super().__init__()
        self.setObjectName("flach")
        self.f = flaeche
        flaeche.setParent(self)
        sp = QSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        sp.setHeightForWidth(True)
        self.setSizePolicy(sp)
        self.setMinimumWidth(260)

    def _breite(self, w: int) -> int:
        return max(1, min(w, self.f.feld.BREITE))

    def hasHeightForWidth(self) -> bool:  # noqa: N802 - Qt-Name
        return True

    def heightForWidth(self, w: int) -> int:  # noqa: N802 - Qt-Name
        return round(self._breite(w) * self.f.feld.VH / self.f.feld.VW)

    def sizeHint(self) -> QSize:  # noqa: N802 - Qt-Name
        return QSize(self.f.feld.BREITE, self.heightForWidth(self.f.feld.BREITE))

    def minimumSizeHint(self) -> QSize:  # noqa: N802 - Qt-Name
        return QSize(260, self.heightForWidth(260))

    def resizeEvent(self, _event) -> None:  # noqa: N802 - Qt-Name
        w = self._breite(self.width())
        h = min(self.height(), self.heightForWidth(w))
        self.f.setGeometry((self.width() - w) // 2, 0, w, h)


class EchtzeitFeld(Raetsel):
    """Basis der Canvas-Spiele: Spielfläche, Spielschleife, gehaltene Tasten, Zeitlimit.

    Unterklassen setzen ``VW``, ``VH`` (Einheiten), ``TASTEN`` (Qt-Taste → Aktion) und
    überschreiben :meth:`beginne`, :meth:`schritt` und :meth:`malen`. Links oben zeigt
    ``self.clock`` die Punkte; :meth:`wert` legt Anzeigen unter der Spielfläche an."""

    VW, VH = 400, 500
    BREITE = 420  # größte Breite der Spielfläche in Pixeln
    TASTEN: dict[Qt.Key, str] = {}

    def __init__(self, rahmen) -> None:
        super().__init__(rahmen)
        self.weltraum = rahmen.quelle.genre == "Weltraum"
        self.flaeche = Spielflaeche(self)
        self.body.addWidget(_Halter(self.flaeche))
        self.werte_box = QWidget()
        self.werte_box.setObjectName("flach")
        self.werte = QGridLayout(self.werte_box)
        self.werte.setContentsMargins(0, 0, 0, 0)
        self.body.addWidget(self.werte_box)
        knopf_box = QWidget()
        knopf_box.setObjectName("flach")
        knopf_box.setMaximumWidth(self.BREITE)
        self.knoepfe = QGridLayout(knopf_box)
        self.knoepfe.setContentsMargins(0, 0, 0, 0)
        self.body.addWidget(knopf_box, 0, Qt.AlignmentFlag.AlignHCenter)
        self.body.addStretch(1)
        self.zeit_lbl: QLabel | None = None  # Restzeit, als letzte Anzeige (beim Start)
        self.held: set[str] = set()
        self.t = 0.0
        self.limit = 0
        self.time_up = False
        self._end_ms = 0.0
        self._shown = -1
        self._uhr = QElapsedTimer()
        self._last = 0.0
        self._loop = QTimer(self)
        self._loop.setInterval(16)
        self._loop.timeout.connect(self._tick)

    # -- Farben --------------------------------------------------------------------------------
    @property
    def cc(self) -> dict[str, str]:
        """Farben des Spielfelds (im Weltraum immer das dunkle Cockpit)."""
        if self.weltraum:
            return {**self.c, **COCKPIT}
        return self.c

    def hintergrund(self, p: QPainter, rect: QRectF) -> None:
        """Weltraum: dunkler Himmel mit Nebelflecken, sonst sanfter Himmelsverlauf."""
        c = self.cc
        if self.weltraum:
            p.fillRect(rect, QColor("#05061a"))
            for fx, fy, rx, col, a in (
                (0.25, 0.2, 0.6, "#5a46dc", 0.35),
                (0.85, 0.75, 0.55, "#c83ca0", 0.25),
                (0.6, 0.45, 0.4, "#288cdc", 0.15),
            ):
                halo_r = rx * rect.width()
                g = QRadialGradient(
                    QPointF(rect.x() + fx * rect.width(), rect.y() + fy * rect.height()), halo_r
                )
                g.setColorAt(0, farbe(col, a))
                g.setColorAt(1, farbe(col, 0))
                p.fillRect(rect, QBrush(g))
        else:
            g = QLinearGradient(0, rect.top(), 0, rect.bottom())
            top = QColor(c["cell"])
            acc = QColor(c["accent"])
            mix = QColor(
                round(top.red() * 0.93 + acc.red() * 0.07),
                round(top.green() * 0.93 + acc.green() * 0.07),
                round(top.blue() * 0.93 + acc.blue() * 0.07),
            )
            g.setColorAt(0, mix)
            g.setColorAt(1, QColor(c["well"]))
            p.fillRect(rect, QBrush(g))
            r = QRadialGradient(QPointF(rect.center().x(), rect.top()), rect.width() * 0.8)
            r.setColorAt(0, farbe(c["accent_2"], 0.16))
            r.setColorAt(1, farbe(c["accent_2"], 0))
            p.fillRect(rect, QBrush(r))

    # -- Anzeigen und Knöpfe ---------------------------------------------------------------------
    def wert(self, titel: str, start: str = "0") -> QLabel:
        """Anzeige „Titel / Wert“ unter der Spielfläche; liefert das Wert-Label."""
        n = self.werte.count() // 2
        t = label(titel, "hint")
        t.setAlignment(Qt.AlignmentFlag.AlignCenter)
        v = label(start)
        v.setAlignment(Qt.AlignmentFlag.AlignCenter)
        v.setStyleSheet("font-size: 20px; font-weight: 700;")
        self.werte.addWidget(t, 0, n)
        self.werte.addWidget(v, 1, n)
        v._titel = t  # type: ignore[attr-defined]
        return v

    @staticmethod
    def zeigen(lbl: QLabel, sichtbar: bool) -> None:
        lbl.setVisible(sichtbar)
        lbl._titel.setVisible(sichtbar)  # type: ignore[attr-defined]

    def halteknopf(self, text: str, aktion: str, spalte: int, zeile: int = 0) -> QPushButton:
        """Knopf, der die Aktion hält, solange er gedrückt ist (fürs Spielen mit der Maus)."""
        b = QPushButton(text)
        b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        b.setMinimumHeight(48)
        b.pressed.connect(lambda: self.held.add(aktion))
        b.released.connect(lambda: self.held.discard(aktion))
        self.knoepfe.addWidget(b, zeile, spalte)
        return b

    def tippknopf(
        self, text: str, fn: Callable[[], None], spalte: int, zeile: int = 0
    ) -> QPushButton:
        b = QPushButton(text)
        b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        b.setMinimumHeight(48)
        b.pressed.connect(fn)
        self.knoepfe.addWidget(b, zeile, spalte)
        return b

    # -- Ablauf --------------------------------------------------------------------------------
    def start(self, spieler: Spieler) -> str | None:
        self.spieler = spieler
        self.limit = spieler.limit
        self.held.clear()
        self.t = 0.0
        self.time_up = False
        self.flaeche.treffer = 0.0
        self._end_ms = spieler.limit * 60000
        self._shown = -1
        if self.zeit_lbl is None:
            self.zeit_lbl = self.wert("Restzeit", "0:00")
        self.zeigen(self.zeit_lbl, bool(spieler.limit))
        self.standard_meta()
        self.clock.setText("0")
        fehler = self.beginne(spieler)
        if fehler:
            return fehler
        self.playing = True
        self._uhr.start()
        self._last = 0.0
        self.zeit_abgelaufen()
        self._loop.start()
        self.flaeche.setFocus()
        self.flaeche.update()
        return None

    def zeit_abgelaufen(self) -> bool:
        """Restzeit anzeigen (letzte 10 s ticken, ab 15 s rot); True, sobald abgelaufen."""
        if not self.limit or self.zeit_lbl is None:
            return False
        sec = max(0, math.ceil((self._end_ms - self._uhr.elapsed()) / 1000))
        if sec != self._shown:
            if self._shown != -1 and 0 < sec <= 10:
                ton.play("tick")
            self._shown = sec
            self.zeit_lbl.setText(kern.fmt_sec(sec))
            self.zeit_lbl.setStyleSheet(
                "font-size: 20px; font-weight: 700;"
                + (f"color: {self.c['bad']};" if sec <= 15 else "")
            )
        return not sec

    def _tick(self) -> None:
        if not self.playing:
            self._loop.stop()
            return
        now = self._uhr.elapsed() / 1000
        dt = min(0.05, now - self._last)
        self._last = now
        self.t += dt
        if self.flaeche.treffer > 0:
            self.flaeche.treffer = max(0.0, self.flaeche.treffer - dt)
            if not self.flaeche.treffer:
                self.flaeche.treffer_farbe = "bad"
        self.schritt(dt)
        self.flaeche.update()

    def stoppe(self) -> None:
        """Schleife anhalten (am Spielende); das letzte Bild bleibt stehen."""
        self.playing = False
        self._loop.stop()
        self.flaeche.update()

    def abbrechen(self) -> None:
        self._loop.stop()
        self.held.clear()
        super().abbrechen()

    def ende(
        self, title: str, text: str, punkte: int, einheit: str, n: int, delay: int = 600
    ) -> None:
        """Spielende mit der Ergebniszeile Stärke | Limit | n Punkte | <einheit> n."""
        self.stoppe()
        p = self.spieler
        self.rahmen.finish(
            title=title,
            text=text,
            fields=[
                kern.level_text(p.level),
                kern.limit_text(p.limit),
                f"{punkte} Punkte",
                f"{einheit} {n}",
            ],
            delay=delay,
        )

    def punkte(self, n: int) -> None:
        self.clock.setText(str(n))

    # -- Eingabe -------------------------------------------------------------------------------
    def taste_runter(self, ev: QKeyEvent) -> bool:
        """Gehaltene Tasten nach TASTEN; sonst :meth:`taste` (z. B. Leertaste)."""
        a = self.TASTEN.get(Qt.Key(ev.key()))
        if a:
            self.held.add(a)
            return True
        return self.taste(ev)

    def taste_hoch(self, ev: QKeyEvent) -> bool:
        a = self.TASTEN.get(Qt.Key(ev.key()))
        if a and not ev.isAutoRepeat():
            self.held.discard(a)
            return True
        return bool(a)

    # -- zum Überschreiben ---------------------------------------------------------------------
    def beginne(self, spieler: Spieler) -> str | None:  # pragma: no cover - überschreiben
        raise NotImplementedError

    def schritt(self, dt: float) -> None:  # pragma: no cover - überschreiben
        raise NotImplementedError

    def malen(self, p: QPainter) -> None:  # pragma: no cover - überschreiben
        raise NotImplementedError

    def taste(self, ev: QKeyEvent) -> bool:
        return False

    def zeiger_runter(self, x: float, y: float) -> None:
        pass

    def zeiger_bewegt(self, x: float, y: float, gedrueckt: bool) -> None:
        pass

    def zeiger_hoch(self, x: float, y: float) -> None:
        pass
