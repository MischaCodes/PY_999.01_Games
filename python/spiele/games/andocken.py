"""Andockmanöver – die Kapsel langsam und genau an den Stutzen der Station steuern
(Python-Fassung von src/games/andocken.html)."""

from __future__ import annotations

import math
import random

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QLinearGradient, QPainter, QPen, QRadialGradient

from spiele import kern
from spiele.leinwand import (
    EchtzeitFeld,
    Funken,
    banner,
    clamp,
    draw_stars,
    flaeche,
    grad_rect,
    halo,
    kreis,
    linie,
    make_stars,
    orb,
    polygon,
    rechteck,
    score_spec,
    shade,
)
from spiele.rahmen import Spieler
from spiele.ton import ton

# ===== Logik =====
# Die Station ist ein Rechteck; der Stutzen sitzt mitten auf einer Seite (unten, links oder
# rechts) und zeigt nach außen (Richtung n). Andocken: Kapsel berührt die Stationsseite am
# Stutzen, seitlich höchstens tol daneben, höchstens vmax Tempo hinein und wenig Tempo quer.
VW, VH, SHIP, THRUST, BURN, EMPTY_WAIT = 400, 500, 9, 70, 14, 6
DOCK_POINTS, FUEL_POINTS, AIM_POINTS = 100, 100, 50
# Stärke → erlaubtes Tempo, Spielraum seitlich, Treiben der Station, Trümmer
LEVELS = {
    1: {"vmax": 34, "tol": 16, "drift": 0, "rocks": 0},
    2: {"vmax": 28, "tol": 13, "drift": 0, "rocks": 0},
    3: {"vmax": 26, "tol": 12, "drift": 40, "rocks": 0},
    4: {"vmax": 24, "tol": 10, "drift": 50, "rocks": 2},
    5: {"vmax": 22, "tol": 9, "drift": 70, "rocks": 3},
}


def _sign(v: float) -> int:
    return (v > 0) - (v < 0)


def make_approach(word: str, level: int, k: int) -> dict:
    """Anflug k: Lage und Größe der Station, Seite des Stutzens, Startpunkt und Anfangsdrift
    der Kapsel, Trümmer. Mit jedem Anflug treibt die Station schneller, es gibt mehr Trümmer."""
    cfg = LEVELS[level]
    rnd = kern.seeded("andocken", word, level, k)
    side = ["down", "left", "right"][0 if k == 0 else kern.rand_int(rnd, 3)]
    w = 120 + rnd() * 50
    h = 50 + rnd() * 20
    if side == "left":
        cx = 280 + rnd() * 30
    elif side == "right":
        cx = 120 - rnd() * 30
    else:
        cx = 120 + rnd() * 160
    cy = 90 + rnd() * 60
    if side == "left":
        start = [40 + rnd() * 60]
        start.append(380 + rnd() * 60)
    elif side == "right":
        start = [300 + rnd() * 60]
        start.append(380 + rnd() * 60)
    else:
        start = [60 + rnd() * 280]
        start.append(420 + rnd() * 40)
    n_rocks = cfg["rocks"] + (min(2, k // 2) if cfg["rocks"] else 0)
    rocks = []
    for _ in range(n_rocks):
        x = rnd() * VW
        y = 220 + rnd() * 140
        r = 9 + rnd() * 9
        sg = -1 if rnd() < 0.5 else 1
        rocks.append({"x": x, "y": y, "r": r, "vx": sg * (12 + rnd() * 18)})
    # nie so weit treiben, dass die Station (samt Mast) den Rand verlässt
    drift = min(cfg["drift"] * (1 + 0.15 * k), cx - w / 2 - 10, VW - 10 - cx - w / 2)
    v0 = [(rnd() - 0.5) * 14]
    v0.append(-4 - rnd() * 8)
    drift_t = 7 + rnd() * 3
    return {
        "side": side,
        "w": w,
        "h": h,
        "cx": cx,
        "cy": cy,
        "start": start,
        "v0": v0,
        "drift": max(0, drift),
        "driftT": drift_t,
        "rocks": rocks,
        "fuel": max(60, 100 - 4 * k),
    }


def port(a: dict, dx: float) -> dict:
    """Mitte des Stutzens und Richtung n (nach außen), Station um dx verschoben."""
    x = a["cx"] + dx
    if a["side"] == "down":
        return {"x": x, "y": a["cy"] + a["h"] / 2, "n": [0, 1]}
    if a["side"] == "left":
        return {"x": x - a["w"] / 2, "y": a["cy"], "n": [-1, 0]}
    return {"x": x + a["w"] / 2, "y": a["cy"], "n": [1, 0]}


SPEC = score_spec("andocken", "Anflug")


# ===== Oberfläche =====
class Feld(EchtzeitFeld):
    VW, VH = VW, VH
    TASTEN = {
        Qt.Key.Key_Left: "left",
        Qt.Key.Key_Right: "right",
        Qt.Key.Key_Up: "up",
        Qt.Key.Key_Down: "down",
        Qt.Key.Key_A: "left",
        Qt.Key.Key_D: "right",
        Qt.Key.Key_W: "up",
        Qt.Key.Key_S: "down",
    }

    def __init__(self, rahmen) -> None:
        super().__init__(rahmen)
        self.lives_lbl = self.wert("Kapseln")
        self.fuel_lbl = self.wert("Treibstoff")
        self.speed_lbl = self.wert("Tempo")
        self.halteknopf("↑", "up", 1, 0)
        self.halteknopf("←", "left", 0, 1)
        self.halteknopf("↓", "down", 1, 1)
        self.halteknopf("→", "right", 2, 1)
        self.funken = Funken()

    def beginne(self, spieler: Spieler) -> str | None:
        self.word, self.level = spieler.word, spieler.level
        self.cfg = LEVELS[spieler.level]
        self.k, self.lives, self.points = 0, 3, 0
        self.stars = make_stars(kern.seeded("andocken", spieler.word, "sterne"), 60, VW, VH)
        self.drag: tuple[float, float] | None = None
        self.flames: list[tuple[int, int]] = []
        self.funken.clear()
        self.new_approach()
        self._anzeigen()
        return None

    def new_approach(self) -> None:
        self.A = A = make_approach(self.word, self.level, self.k)
        self.ship = {"x": A["start"][0], "y": A["start"][1], "vx": A["v0"][0], "vy": A["v0"][1]}
        self.fuel = float(A["fuel"])
        self.empty = self.at = self.dx = 0.0
        self.mode, self.freeze, self.banner = "ready", 1.2, f"Anflug {self.k + 1}"

    def lose(self, text: str) -> None:
        """Kapsel verloren (Bruch oder Treibstoff leer)."""
        self.lives -= 1
        self.mode, self.freeze = "crash", 1.6
        self.banner = text if self.lives else "Spiel vorbei"
        self.funken.burst(self.ship["x"], self.ship["y"], self.cc["warn"], 26, 150, 0.9)
        ton.play("boom")
        self.blitz()
        self._anzeigen()

    def schritt(self, dt: float) -> None:
        if self.zeit_abgelaufen():
            self.time_up = True
            self._end()
            return
        self.funken.update(dt)
        if self.mode != "fly":
            self.freeze -= dt
            if self.freeze > 0:
                return
            if self.mode == "ready":
                self.mode, self.banner = "fly", ""
                return
            if self.mode == "crash" and not self.lives:
                self._end()
                return
            if self.mode == "docked":
                self.k += 1
            self.new_approach()
            self._anzeigen()
            return
        A, ship, cfg = self.A, self.ship, self.cfg
        self.at += dt
        self.dx = A["drift"] * math.sin(2 * math.pi * self.at / A["driftT"])
        ux = ("right" in self.held) - ("left" in self.held)
        uy = ("down" in self.held) - ("up" in self.held)
        if not ux and not uy and self.drag:
            ex, ey = self.drag[0] - ship["x"], self.drag[1] - ship["y"]
            d = math.hypot(ex, ey)
            if d > 20:
                ux = _sign(ex) if abs(ex) > d * 0.38 else 0
                uy = _sign(ey) if abs(ey) > d * 0.38 else 0
        self.flames = []
        if self.fuel > 0 and (ux or uy):
            ship["vx"] += ux * THRUST * dt
            ship["vy"] += uy * THRUST * dt
            self.fuel = max(0.0, self.fuel - BURN * dt * (abs(ux) + abs(uy)))
            if ux:
                self.flames.append((-ux, 0))
            if uy:
                self.flames.append((0, -uy))
            for fx, fy in self.flames:
                self.funken.emit(
                    ship["x"] + fx * SHIP,
                    ship["y"] + fy * SHIP,
                    fx * 90 + ship["vx"],
                    fy * 90 + ship["vy"],
                    self.cc["warn"],
                    0.3,
                    1.6,
                )
        if self.fuel <= 0:
            self.empty += dt
            if self.empty > EMPTY_WAIT:
                self.lose("Treibstoff leer!")
                return
        ship["x"] += ship["vx"] * dt
        ship["y"] += ship["vy"] * dt
        if ship["x"] < SHIP or ship["x"] > VW - SHIP:  # Rand: Kapsel prallt weich ab
            ship["x"] = clamp(ship["x"], SHIP, VW - SHIP)
            ship["vx"] *= -0.5
        if ship["y"] < SHIP or ship["y"] > VH - SHIP:
            ship["y"] = clamp(ship["y"], SHIP, VH - SHIP)
            ship["vy"] *= -0.5
        for r in A["rocks"]:
            r["x"] += r["vx"] * dt
            if r["x"] < -r["r"]:
                r["x"] += VW + 2 * r["r"]
            if r["x"] > VW + r["r"]:
                r["x"] -= VW + 2 * r["r"]
            if math.hypot(r["x"] - ship["x"], r["y"] - ship["y"]) < r["r"] + SHIP - 2:
                self.lose("Trümmer gerammt!")
                return
        # Berührung der Station: am Stutzen und passend = angedockt, sonst Bruch
        sx = A["cx"] + self.dx
        le, ri = sx - A["w"] / 2 - SHIP, sx + A["w"] / 2 + SHIP
        top, bot = A["cy"] - A["h"] / 2 - SHIP, A["cy"] + A["h"] / 2 + SHIP
        if le < ship["x"] < ri and top < ship["y"] < bot:
            P = port(A, self.dx)
            nx, ny = P["n"]
            off = abs(ship["y"] - P["y"] if nx else ship["x"] - P["x"])
            svx = (
                2
                * math.pi
                * A["drift"]
                / A["driftT"]
                * math.cos(2 * math.pi * self.at / A["driftT"])
            )
            rvx, rvy = ship["vx"] - svx, ship["vy"]
            vin = -(rvx * nx + rvy * ny)
            vside = abs(rvx * ny - rvy * nx)
            if nx:
                face = ship["x"] <= le + 4 if nx < 0 else ship["x"] >= ri - 4
            else:
                face = ship["y"] >= bot - 4
            if face and off <= cfg["tol"] and vin <= cfg["vmax"] and vside <= cfg["vmax"] * 0.6:
                gain = (
                    DOCK_POINTS
                    + kern.js_round(FUEL_POINTS * self.fuel / A["fuel"])
                    + kern.js_round(AIM_POINTS * (1 - off / cfg["tol"]))
                )
                self.points += gain
                self.mode, self.freeze, self.banner = "docked", 1.6, f"Angedockt! +{gain}"
                self.funken.burst(P["x"], P["y"], self.cc["ok"], 22, 110)
                ton.play("level")
                ship.update(x=P["x"] + nx * SHIP, y=P["y"] + ny * SHIP, vx=0.0, vy=0.0)
            else:
                self.lose(
                    "Zu schnell – Bruch!"
                    if face and off <= cfg["tol"]
                    else "Gegen die Station – Bruch!"
                )
                return
        self._anzeigen()

    def rel_speed(self) -> float:
        A = self.A
        svx = 0.0
        if self.mode == "fly":
            svx = (
                2
                * math.pi
                * A["drift"]
                / A["driftT"]
                * math.cos(2 * math.pi * self.at / A["driftT"])
            )
        return math.hypot(self.ship["vx"] - svx, self.ship["vy"])

    def _anzeigen(self) -> None:
        c, stil = self.c, "font-size: 20px; font-weight: 700;"
        self.punkte(self.points)
        self.lives_lbl.setText(str(self.lives))
        self.fuel_lbl.setText(str(math.ceil(self.fuel)))
        self.fuel_lbl.setStyleSheet(stil + (f"color: {c['warn']};" if self.fuel < 20 else ""))
        v = self.rel_speed()
        self.speed_lbl.setText(str(kern.js_round(v)))
        self.speed_lbl.setStyleSheet(
            stil + f"color: {c['ok'] if v <= self.cfg['vmax'] else c['warn']};"
        )

    def malen(self, p: QPainter) -> None:
        c, t, A, cfg, ship = self.cc, self.t, self.A, self.cfg, self.ship
        draw_stars(p, self.stars, c["ink"], t, 0, VH)
        P = port(A, self.dx)
        nx, ny = P["n"]
        tx, ty = -ny, nx
        sx = A["cx"] + self.dx
        pen = QPen(shade(c["lamp"], 0, 0.6), 1.2)  # Schneise vor dem Stutzen
        pen.setDashPattern([5 / 1.2, 6 / 1.2])
        pen.setDashOffset(-t * 20 / 1.2)
        p.setPen(pen)
        for s in (-1, 1):
            x0, y0 = P["x"] + tx * s * cfg["tol"], P["y"] + ty * s * cfg["tol"]
            p.drawLine(QPointF(x0, y0), QPointF(x0 + nx * 140, y0 + ny * 140))
        top = A["cy"] - A["h"] / 2  # Station: Mast mit Sonnensegeln, Rumpf mit Fenstern, Stutzen
        grad_rect(p, sx - 3, top - 34, 6, 34, "#8a90c0")
        for px in (sx - 62, sx + 8):
            g = QLinearGradient(px, top - 40, px + 54, top - 22)
            g.setColorAt(0, QColor("#2a4fb0"))
            g.setColorAt(0.5, QColor("#5f8cff"))
            g.setColorAt(1, QColor("#1d3580"))
            rechteck(p, px, top - 40, 54, 18, QBrush(g))
            fein = QColor(200, 220, 255, 115)
            for gx in range(9, 54, 9):
                linie(p, [(px + gx, top - 40), (px + gx, top - 22)], fein, 0.7)
            linie(p, [(px, top - 31), (px + 54, top - 31)], fein, 0.7)
        hull = QLinearGradient(0, top, 0, top + A["h"])
        hull.setColorAt(0, QColor("#e8ebff"))
        hull.setColorAt(0.5, QColor("#9aa1cf"))
        hull.setColorAt(1, QColor("#4b5085"))
        halo(p, sx, A["cy"], A["w"] * 0.7, c["accent"], 0.25)
        p.setPen(QPen(QColor("#c8ccff"), 1.5))
        p.setBrush(QBrush(hull))
        p.drawRoundedRect(QRectF(sx - A["w"] / 2, top, A["w"], A["h"]), 8, 8)
        wx = sx - A["w"] / 2 + 10
        while wx < sx + A["w"] / 2 - 6:
            kreis(p, wx, A["cy"], 2.2, shade(c["lamp"], 0.3, 0.85))
            wx += 12
        blink = 0.55 + 0.45 * math.sin(t * 6)
        halo(p, P["x"], P["y"], cfg["tol"] * 1.4, c["ok"], 0.35)
        if ny:
            rechteck(
                p, P["x"] - cfg["tol"], P["y"] - 3, 2 * cfg["tol"], 6, shade(c["ok"], 0.2, blink)
            )
        else:
            rechteck(
                p, P["x"] - 3, P["y"] - cfg["tol"], 6, 2 * cfg["tol"], shade(c["ok"], 0.2, blink)
            )
        for r in A["rocks"]:
            g = QRadialGradient(
                QPointF(r["x"], r["y"]),
                r["r"],
                QPointF(r["x"] - r["r"] * 0.4, r["y"] - r["r"] * 0.4),
            )
            g.setColorAt(0, QColor("#b8b0a8"))
            g.setColorAt(1, QColor("#4a4038"))
            pts = polygon(r["x"], r["y"], r["r"], 7, r["x"] / 40)
            flaeche(p, pts, QBrush(g), QPen(QColor(255, 200, 150, 89), 1))
        self.funken.draw(p)
        if not (self.mode == "crash" and math.floor(t * 8) % 2):  # Kapsel mit Düsenflammen
            for fx, fy in self.flames:
                halo(
                    p, ship["x"] + fx * (SHIP + 8), ship["y"] + fy * (SHIP + 8), 10, c["warn"], 0.9
                )
                lang = SHIP + 10 + random.random() * 4
                flaeche(
                    p,
                    [
                        (ship["x"] + fx * SHIP + fy * 4, ship["y"] + fy * SHIP + fx * 4),
                        (ship["x"] + fx * lang, ship["y"] + fy * lang),
                        (ship["x"] + fx * SHIP - fy * 4, ship["y"] + fy * SHIP - fx * 4),
                    ],
                    c["lamp"],
                )
            base = c["bad"] if self.mode == "crash" else c["accent"]
            halo(p, ship["x"], ship["y"], SHIP * 2.2, base, 0.35)
            grad_rect(p, ship["x"] - SHIP, ship["y"] - SHIP, 2 * SHIP, 2 * SHIP, base, 4)
            p.setPen(QPen(shade(base, 0.5), 1.2))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(QRectF(ship["x"] - SHIP, ship["y"] - SHIP, 2 * SHIP, 2 * SHIP), 4, 4)
            orb(p, ship["x"], ship["y"], 3.4, "#9fe8ff")
        if self.banner:
            banner(p, self.banner, VW / 2, VH * 0.62, 20, c)

    def zeiger_runter(self, x: float, y: float) -> None:
        if self.playing:
            self.drag = (x, y)

    def zeiger_bewegt(self, x: float, y: float, gedrueckt: bool) -> None:
        if self.drag and gedrueckt:
            self.drag = (x, y)

    def zeiger_hoch(self, x: float, y: float) -> None:
        self.drag = None

    def _end(self) -> None:
        if not self.playing:
            return
        k = self.k
        self.ende(
            ("Zeit abgelaufen – " if self.time_up else "Spiel vorbei – ") + f"{self.points} Punkte",
            f"{k} {'Andockung' if k == 1 else 'Andockungen'} geschafft. Deine Ergebniszeile:",
            self.points,
            "Anflug",
            k + 1,
            delay=800,
        )
