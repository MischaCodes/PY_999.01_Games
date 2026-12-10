"""Kartenschätzer – Städte auf der Deutschlandkarte finden
(Python-Fassung von src/games/karte.html)."""

from __future__ import annotations

import math
import re

from PySide6.QtCore import QPointF, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen

from spiele import kern
from spiele.bausteine import Leinwand, Raetsel, anzahl, spec_felder, tabelle, text
from spiele.rahmen import Spieler
from spiele.ton import ton

# ===== Logik =====
# Umriss Deutschlands als grobes Vieleck aus (Länge, Breite) in Grad, im Uhrzeigersinn ab Flensburg.
OUTLINE = [
    (9.4, 54.85),
    (10.0, 54.7),
    (10.2, 54.4),
    (11.2, 54.45),
    (10.9, 53.95),
    (11.5, 54.0),
    (12.1, 54.2),
    (12.5, 54.45),
    (13.4, 54.65),
    (14.2, 53.95),
    (14.4, 53.3),
    (14.6, 52.6),
    (14.7, 52.1),
    (14.9, 51.5),
    (15.0, 51.15),
    (14.8, 50.85),
    (14.2, 50.85),
    (13.5, 50.6),
    (12.9, 50.4),
    (12.2, 50.3),
    (12.1, 50.1),
    (12.5, 49.7),
    (13.0, 49.3),
    (13.8, 48.8),
    (13.5, 48.55),
    (13.0, 48.25),
    (12.8, 47.7),
    (13.0, 47.5),
    (12.2, 47.6),
    (11.3, 47.4),
    (11.0, 47.4),
    (10.2, 47.3),
    (9.7, 47.55),
    (9.2, 47.66),
    (8.6, 47.65),
    (7.6, 47.55),
    (7.55, 48.1),
    (7.8, 48.6),
    (8.2, 48.95),
    (7.6, 49.05),
    (7.0, 49.1),
    (6.4, 49.5),
    (6.1, 50.15),
    (6.3, 50.5),
    (6.0, 50.75),
    (6.0, 51.1),
    (6.0, 51.85),
    (6.8, 52.0),
    (7.0, 52.25),
    (7.05, 52.65),
    (7.2, 53.25),
    (7.0, 53.6),
    (7.5, 53.7),
    (8.0, 53.6),
    (8.1, 53.5),
    (8.7, 53.9),
    (8.9, 54.0),
    (8.6, 54.5),
    (8.6, 54.9),
]
# Städte: (Name, Breite, Länge, groß 1/0)
CITIES = [
    ("Berlin", 52.52, 13.4, 1),
    ("Hamburg", 53.55, 9.99, 1),
    ("München", 48.14, 11.58, 1),
    ("Köln", 50.94, 6.96, 1),
    ("Frankfurt am Main", 50.11, 8.68, 1),
    ("Stuttgart", 48.78, 9.18, 1),
    ("Düsseldorf", 51.23, 6.78, 1),
    ("Leipzig", 51.34, 12.37, 1),
    ("Dortmund", 51.51, 7.47, 1),
    ("Bremen", 53.08, 8.8, 1),
    ("Dresden", 51.05, 13.74, 1),
    ("Hannover", 52.37, 9.73, 1),
    ("Nürnberg", 49.45, 11.08, 1),
    ("Essen", 51.46, 7.01, 0),
    ("Duisburg", 51.43, 6.76, 0),
    ("Bielefeld", 52.02, 8.53, 0),
    ("Bonn", 50.74, 7.1, 0),
    ("Münster", 51.96, 7.63, 0),
    ("Karlsruhe", 49.01, 8.4, 0),
    ("Mannheim", 49.49, 8.47, 0),
    ("Augsburg", 48.37, 10.9, 0),
    ("Wiesbaden", 50.08, 8.24, 0),
    ("Kiel", 54.32, 10.13, 0),
    ("Rostock", 54.09, 12.1, 0),
    ("Magdeburg", 52.13, 11.62, 0),
    ("Erfurt", 50.98, 11.03, 0),
    ("Mainz", 50.0, 8.27, 0),
    ("Freiburg im Breisgau", 47.99, 7.84, 0),
    ("Lübeck", 53.87, 10.69, 0),
    ("Saarbrücken", 49.24, 6.99, 0),
    ("Potsdam", 52.4, 13.06, 0),
    ("Schwerin", 53.63, 11.41, 0),
    ("Regensburg", 49.01, 12.1, 0),
    ("Würzburg", 49.79, 9.95, 0),
    ("Passau", 48.57, 13.43, 0),
    ("Flensburg", 54.78, 9.44, 0),
    ("Görlitz", 51.15, 14.99, 0),
    ("Aachen", 50.78, 6.08, 0),
    ("Trier", 49.75, 6.64, 0),
    ("Konstanz", 47.66, 9.18, 0),
    ("Kassel", 51.31, 9.48, 0),
    ("Göttingen", 51.54, 9.93, 0),
    ("Osnabrück", 52.28, 8.05, 0),
    ("Oldenburg", 53.14, 8.21, 0),
    ("Ulm", 48.4, 9.99, 0),
    ("Heidelberg", 49.4, 8.69, 0),
    ("Jena", 50.93, 11.59, 0),
    ("Halle (Saale)", 51.48, 11.97, 0),
    ("Chemnitz", 50.83, 12.92, 0),
    ("Cottbus", 51.76, 14.33, 0),
    ("Stralsund", 54.31, 13.09, 0),
    ("Garmisch-Partenkirchen", 47.49, 11.1, 0),
    ("Bayreuth", 49.95, 11.58, 0),
    ("Ingolstadt", 48.77, 11.43, 0),
    ("Koblenz", 50.36, 7.59, 0),
    ("Paderborn", 51.72, 8.75, 0),
]
# Stärke → (Zahl der Städte, nur große Städte, Hilfspunkte = die ersten großen Städte der Liste)
LEVELS = {1: (6, True, 4), 2: (7, False, 2), 3: (8, False, 1), 4: (8, False, 0), 5: (10, False, 0)}
KM_PER_POINT = 3


def dist_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Abstand zweier Punkte auf der Erdkugel in km (Haversine-Formel)."""
    r, rad = 6371, math.pi / 180
    d_lat, d_lon = (lat2 - lat1) * rad, (lon2 - lon1) * rad
    a = (
        math.sin(d_lat / 2) ** 2
        + math.cos(lat1 * rad) * math.cos(lat2 * rad) * math.sin(d_lon / 2) ** 2
    )
    return 2 * r * math.asin(math.sqrt(a))


def city_points(km: float) -> int:
    return max(0, 100 - kern.js_round(km / KM_PER_POINT))


def generate(word: str, level: int) -> dict:
    """Städte der Runde aus dem Codewort; Hilfspunkte werden nicht gefragt."""
    n, big, n_refs = LEVELS[level]
    refs = [c for c in CITIES if c[3]][:n_refs]
    pool = [c for c in CITIES if c not in refs and (not big or c[3])]
    return {"refs": refs, "ask": kern.shuffle(pool, kern.seeded("karte", word, level))[:n]}


def _avg(s: str) -> int | None:
    m = re.fullmatch(r"Ø (\d+) km", s)
    return int(m[1]) if m else None


SPEC = spec_felder(
    "karte",
    5,
    [("points", anzahl("Punkte")), ("avg", _avg)],
    has_limit=False,
    sort_key=lambda r: (-r["points"], r["avg"]),
    columns=["Punkte", "Ø Abstand"],
    cells=lambda r: [str(r["points"]), f"{r['avg']} km"],
)


# ===== Oberfläche =====
# Projektion: Länge × cos(51°), Breite nach unten; K Einheiten je Grad (wie das SVG in JS).
K, LAT0, LON0, COS, PAD = 60, 55.2, 5.6, math.cos(51 * math.pi / 180), 6
W = math.ceil(2 * PAD + (15.3 - LON0) * COS * K)
H = math.ceil(2 * PAD + (LAT0 - 47.1) * K)


def to_xy(lat: float, lon: float) -> tuple[float, float]:
    return PAD + (lon - LON0) * COS * K, PAD + (LAT0 - lat) * K


def to_lat_lon(x: float, y: float) -> tuple[float, float]:
    return LAT0 - (y - PAD) / K, LON0 + (x - PAD) / (COS * K)


class Karte(Leinwand):
    """Karte in Kartenkoordinaten (W × H), passend in das Widget skaliert."""

    def __init__(self, feld: Feld) -> None:
        super().__init__(self._male, self._tipp, mindest=(300, 360))
        self.feld = feld
        self.marks: tuple | None = None  # (Tipp x, y, Stadt x, y, Name)

    def _massstab(self) -> tuple[float, float, float]:
        s = min(self.width() / W, self.height() / H)
        return s, (self.width() - W * s) / 2, (self.height() - H * s) / 2

    def _male(self, p: QPainter, w: float, h: float) -> None:
        c = self.feld.c
        s, ox, oy = self._massstab()
        p.translate(ox, oy)
        p.scale(s, s)
        pfad = QPainterPath()
        for k, (lon, lat) in enumerate(OUTLINE):
            pt = QPointF(*to_xy(lat, lon))
            pfad.lineTo(pt) if k else pfad.moveTo(pt)
        pfad.closeSubpath()
        p.setPen(QPen(QColor(c["line"]), 1.5))
        p.setBrush(QColor(c["cell"]))
        p.drawPath(pfad)
        f = QFont(p.font())
        f.setPixelSize(11)
        p.setFont(f)
        for name, lat, lon, _ in self.feld.puz.get("refs", []):
            x, y = to_xy(lat, lon)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(c["muted"]))
            p.drawEllipse(QPointF(x, y), 3.5, 3.5)
            p.setPen(QColor(c["muted"]))
            p.drawText(QPointF(x + 6, y + 4), name)
        if self.marks:
            mx, my, rx, ry, name = self.marks
            p.setPen(QPen(QColor(c["muted"]), 1.5, Qt.PenStyle.DashLine))
            p.drawLine(QPointF(mx, my), QPointF(rx, ry))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(c["p2"]))
            p.drawEllipse(QPointF(mx, my), 5, 5)
            p.setBrush(QColor(c["ok"]))
            p.drawEllipse(QPointF(rx, ry), 6, 6)
            f.setPixelSize(14)
            f.setBold(True)
            p.setFont(f)
            p.setPen(QColor(c["ink"]))
            p.drawText(QPointF(rx + 7, ry - 6), name)

    def _tipp(self, x: float, y: float) -> None:
        s, ox, oy = self._massstab()
        self.feld.tipp((x - ox) / s, (y - oy) / s)


class Feld(Raetsel):
    def __init__(self, rahmen) -> None:
        super().__init__(rahmen)
        self.frage = text("", center=True)
        self.frage.setStyleSheet("font-size: 20px; font-weight: 700;")
        self.karte = Karte(self)
        self.res = text("", center=True)
        self.body.addWidget(self.frage)
        self.body.addWidget(self.karte, 1)
        self.body.addWidget(self.res)
        self.puz: dict = {}
        self.guesses: list[tuple[int, int]] = []
        self.idx = self.points = 0
        self.wait = False

    def start(self, spieler: Spieler) -> str | None:
        self.spieler = spieler
        self.puz = generate(spieler.word, spieler.level)
        self.idx = self.points = 0
        self.guesses = []
        self.playing = True
        self._ask()
        return None

    def _ask(self) -> None:
        self.wait = False
        self.clock.setText(str(self.points))
        self.meta.setText(
            f"{kern.level_text(self.spieler.level)}\nStadt {self.idx + 1}/{len(self.puz['ask'])}"
        )
        self.frage.setText(f"Wo liegt {self.puz['ask'][self.idx][0]}?")
        self.res.setText("")
        self.karte.marks = None
        self.karte.update()

    def tipp(self, x: float, y: float) -> None:
        """Tipp in Kartenkoordinaten: Abstand, Punkte, Linie zur echten Lage; dann nächste Stadt."""
        if not self.playing or self.wait:
            return
        lat, lon = to_lat_lon(x, y)
        name, clat, clon, _ = self.puz["ask"][self.idx]
        km = kern.js_round(dist_km(lat, lon, clat, clon))
        pts = city_points(km)
        rx, ry = to_xy(clat, clon)
        self.guesses.append((km, pts))
        self.points += pts
        self.wait = True
        ton.play("good" if pts >= 70 else "pop" if pts >= 30 else "bad")
        self.clock.setText(str(self.points))
        self.res.setText(f"{name}: {km} km daneben – +{pts} Punkte")
        self.karte.marks = (x, y, rx, ry, name)
        self.karte.update()
        QTimer.singleShot(1800, self, self._weiter)

    def _weiter(self) -> None:
        if not self.playing:
            return
        self.idx += 1
        if self.idx < len(self.puz["ask"]):
            self._ask()
        else:
            self._end()

    def _end(self) -> None:
        self.playing = False
        p = self.spieler
        avg = kern.js_round(sum(g[0] for g in self.guesses) / len(self.guesses))
        zeilen = [
            [c[0], f"{g[0]} km", str(g[1])]
            for c, g in zip(self.puz["ask"], self.guesses, strict=True)
        ]
        self.rahmen.finish(
            title=f"{self.points} Punkte!",
            text=f"Im Schnitt {avg} km daneben. Deine Ergebniszeile:",
            fields=[kern.level_text(p.level), f"{self.points} Punkte", f"Ø {avg} km"],
            extra=tabelle(["Stadt", "Abstand", "Punkte"], zeilen),
            delay=300,
        )
