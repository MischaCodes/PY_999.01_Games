"""Asteroidenbergbau – mit dem pendelnden Haken Brocken einholen, bis das Soll erfüllt ist
(Python-Fassung von src/games/bergbau.html)."""

from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QBrush,
    QColor,
    QKeyEvent,
    QLinearGradient,
    QPainter,
    QPen,
    QRadialGradient,
)

from spiele import kern
from spiele.leinwand import (
    EchtzeitFeld,
    Funken,
    banner,
    draw_stars,
    flaeche,
    grad_rect,
    halo,
    kreis,
    linie,
    make_stars,
    rechteck,
    score_spec,
    shade,
    text_mitte,
)
from spiele.rahmen import Spieler
from spiele.ton import ton

# ===== Logik =====
# Die Winde sitzt bei ORIGIN; der Haken pendelt mit dem Ausschlag SWING um die Senkrechte.
# Abgeschossen fliegt er mit SHOOT Einheiten/s geradeaus, bis er einen Brocken trifft oder den
# Rand erreicht, und wird dann eingeholt – mit Brocken umso langsamer, je schwerer dieser ist.
VW, VH, ORIGIN, SWING, SHOOT, REEL, HOOK = 400, 500, (200, 64), 1.25, 340, 380, 7
SHIFT_SEC, BONUS_PER_SEC = 40, 5
# Arten: Wert je Größe und Gewicht (bremst die Winde)
KINDS = {
    "stone": {"value": lambda r: kern.js_round(r * 0.8), "weight": 1.0},
    "ore": {"value": lambda r: kern.js_round(r * 3.5), "weight": 1.3},
    "crystal": {"value": lambda r: 120, "weight": 0.4},
    "junk": {"value": lambda r: 5, "weight": 2.4},
}
# Stärke → Soll der ersten Schicht als Anteil am Wert aller Brocken, Tempo, Pendeldauer (s)
LEVELS = {
    1: {"share": 0.3, "speed": 14, "period": 3.4},
    2: {"share": 0.35, "speed": 18, "period": 3.1},
    3: {"share": 0.4, "speed": 24, "period": 2.8},
    4: {"share": 0.45, "speed": 30, "period": 2.5},
    5: {"share": 0.5, "speed": 36, "period": 2.2},
}


def make_shift(word: str, level: int, s: int) -> dict:
    """Schicht s: 14–18 Brocken in vier Bändern, ohne sich zu überlappen. Jeder treibt
    waagrecht (Band für Band abwechselnd nach links und rechts)."""
    cfg = LEVELS[level]
    rnd = kern.seeded("bergbau", word, level, s)
    rocks: list[dict] = []
    n = 14 + min(4, s)
    tries = 0
    while len(rocks) < n and tries < 500:
        tries += 1
        band = kern.rand_int(rnd, 4)
        y = 150 + band * 80 + rnd() * 50
        k = rnd()
        kind = "crystal" if k < 0.12 else "ore" if k < 0.38 else "junk" if k < 0.55 else "stone"
        if kind == "crystal":
            r = 9
        elif kind == "junk":
            r = 14 + rnd() * 8
        else:
            r = 12 + rnd() * 20
        x = rnd() * VW
        if any(math.hypot(o["x"] - x, o["y"] - y) < o["r"] + r + 8 for o in rocks):
            continue
        direction = -1 if band % 2 else 1
        speed = cfg["speed"] * (0.6 + rnd() * 0.8) * (1 + 0.06 * s)
        rocks.append(
            {
                "x": x,
                "y": y,
                "r": r,
                "kind": kind,
                "vx": direction * speed,
                "value": KINDS[kind]["value"](r),
                "spin": rnd() * 6,
            }
        )
    total = sum(r["value"] for r in rocks)
    quota = max(10, kern.js_round(total * min(0.75, cfg["share"] + 0.04 * s) / 10) * 10)
    return {"rocks": rocks, "quota": quota}


def reel_speed(rock: dict | None) -> float:
    """Tempo der Winde mit einem Brocken: je größer und schwerer, desto langsamer."""
    if not rock:
        return REEL * 1.4
    return REEL / (1 + KINDS[rock["kind"]]["weight"] * rock["r"] * rock["r"] / 500)


SPEC = score_spec("bergbau", "Schicht")


# ===== Oberfläche =====
class Feld(EchtzeitFeld):
    VW, VH = VW, VH

    def __init__(self, rahmen) -> None:
        super().__init__(rahmen)
        self.shift_lbl = self.wert("Schicht")
        self.quota_lbl = self.wert("Soll")
        self.clock_lbl = self.wert("Schichtzeit")
        self.funken = Funken()

    def beginne(self, spieler: Spieler) -> str | None:
        self.word, self.level = spieler.word, spieler.level
        self.cfg = LEVELS[spieler.level]
        self.s, self.points = 0, 0
        self.stars = make_stars(kern.seeded("bergbau", spieler.word, "sterne"), 70, VW, VH)
        self.funken.clear()
        self.new_shift()
        self._anzeigen()
        return None

    def new_shift(self) -> None:
        self.S = make_shift(self.word, self.level, self.s)
        self.got, self.left, self.phase = 0, float(SHIFT_SEC), 0.0
        self.pops: list[dict] = []
        self.hook = {"state": "swing", "a": 0.0, "len": 0.0, "rock": None}
        self.mode, self.freeze = "ready", 1.4
        self.banner = f"Schicht {self.s + 1} · Soll {self.S['quota']}"

    def tip_of(self) -> tuple[float, float]:
        h = self.hook
        return (
            ORIGIN[0] + math.sin(h["a"]) * (24 + h["len"]),
            ORIGIN[1] + math.cos(h["a"]) * (24 + h["len"]),
        )

    def schritt(self, dt: float) -> None:
        if self.zeit_abgelaufen():
            self.time_up = True
            self._end()
            return
        for pp in self.pops:
            pp["t"] -= dt
            pp["y"] -= 30 * dt
        self.pops = [pp for pp in self.pops if pp["t"] > 0]
        self.funken.update(dt)
        if self.mode != "play":
            self.freeze -= dt
            if self.freeze > 0:
                return
            if self.mode == "ready":
                self.mode, self.banner = "play", ""
                return
            if self.mode == "fail":
                self._end()
                return
            self.s += 1
            self.new_shift()
            self._anzeigen()
            return
        self.left -= dt
        if self.left <= 0:
            self.left = 0
            self.mode, self.freeze, self.banner = "fail", 1.8, "Soll verfehlt"
            ton.play("lose")
            self._anzeigen()
            return
        hook = self.hook
        for r in self.S["rocks"]:
            if r is hook["rock"]:
                continue
            r["x"] += r["vx"] * dt
            r["spin"] += dt * 0.6
            if r["x"] < -r["r"]:
                r["x"] += VW + 2 * r["r"]
            if r["x"] > VW + r["r"]:
                r["x"] -= VW + 2 * r["r"]
        if hook["state"] == "swing":
            self.phase += 2 * math.pi / self.cfg["period"] * dt
            hook["a"] = SWING * math.sin(self.phase)
        elif hook["state"] == "out":
            hook["len"] += SHOOT * dt
            x, y = self.tip_of()
            hit = next(
                (r for r in self.S["rocks"] if math.hypot(r["x"] - x, r["y"] - y) < r["r"] + HOOK),
                None,
            )
            if hit:
                hook["rock"], hook["state"] = hit, "in"
                self.funken.burst(x, y, self.cc["lamp"], 10, 80)
                ton.play("hit", 1.3)
            elif x < 0 or x > VW or y > VH:
                hook["state"] = "in"
        else:
            hook["len"] -= reel_speed(hook["rock"]) * dt
            rock = hook["rock"]
            if rock:
                x, y = self.tip_of()
                rock["x"] = x + math.sin(hook["a"]) * rock["r"] * 0.7
                rock["y"] = y + math.cos(hook["a"]) * rock["r"] * 0.7
            if hook["len"] <= 0:
                hook["len"], hook["state"] = 0.0, "swing"
                if rock:
                    v = rock["value"]
                    self.got += v
                    self.points += v
                    self.pops.append(
                        {"x": ORIGIN[0], "y": ORIGIN[1] + 40, "text": f"+{v}", "t": 0.9}
                    )
                    ton.play("coin", 1.25 if v >= 100 else 1)
                    self.S["rocks"] = [r for r in self.S["rocks"] if r is not rock]
                    hook["rock"] = None
                    if self.got >= self.S["quota"]:
                        bonus = math.ceil(self.left) * BONUS_PER_SEC
                        self.points += bonus
                        self.mode, self.freeze = "pass", 1.8
                        self.banner = f"Soll geschafft! +{bonus}"
                        ton.play("level")
        self._anzeigen()

    def shoot(self) -> None:
        if self.playing and self.mode == "play" and self.hook["state"] == "swing":
            self.hook["state"] = "out"
            ton.play("whoosh")

    def _anzeigen(self) -> None:
        c = self.c
        stil = "font-size: 20px; font-weight: 700;"
        self.punkte(self.points)
        self.shift_lbl.setText(str(self.s + 1))
        self.quota_lbl.setText(f"{self.got}/{self.S['quota']}")
        self.quota_lbl.setStyleSheet(
            stil + (f"color: {c['ok']};" if self.got >= self.S["quota"] else "")
        )
        self.clock_lbl.setText(kern.fmt_sec(math.ceil(self.left)))
        self.clock_lbl.setStyleSheet(stil + (f"color: {c['bad']};" if self.left <= 10 else ""))

    # -- Zeichnen ------------------------------------------------------------------------------
    def _brocken(self, p: QPainter, r: dict) -> None:
        """Gestein und Erz als unregelmäßige Vielecke, Kristall als Raute, Schrott als Kasten."""
        c, rr = self.cc, r["r"]
        p.save()
        p.translate(r["x"], r["y"])
        p.rotate(math.degrees(r["spin"]))
        if r["kind"] == "crystal":  # leuchtender Kristall mit Facetten
            halo(p, 0, 0, rr * 2.2, "#7af0ff", 0.4 + 0.15 * math.sin(self.t * 4 + rr))
            g = QLinearGradient(-rr, -rr, rr, rr)
            g.setColorAt(0, QColor("#e8fdff"))
            g.setColorAt(0.5, QColor("#5fd8f0"))
            g.setColorAt(1, QColor("#2a6bd0"))
            pts = [(0, -rr * 1.3), (rr, 0), (0, rr * 1.3), (-rr, 0)]
            flaeche(p, pts, QBrush(g), QPen(QColor("#e8fdff"), 1.2))
            hell = QColor(255, 255, 255, 102)
            linie(p, [(0, -rr * 1.3), (0, rr * 1.3)], hell, 1.2)
            linie(p, [(-rr, 0), (rr, 0)], hell, 1.2)
        elif r["kind"] == "junk":  # Schrott: rostiger Kasten mit Nieten
            grad_rect(p, -rr, -rr * 0.7, 2 * rr, 1.4 * rr, "#8a6a5a", 2)
            p.setPen(QPen(QColor("#c8a088"), 1.2))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRect(QRectF(-rr, -rr * 0.7, 2 * rr, 1.4 * rr))
            p.drawLine(QPointF(-rr, 0), QPointF(rr, 0))
            for x, y in ((-0.75, -0.45), (0.75, -0.45), (-0.75, 0.45), (0.75, 0.45)):
                kreis(p, x * rr, y * rr, 1.4, "#e0c0a8")
        else:  # Gestein bzw. Erz mit goldenen Adern
            ore = r["kind"] == "ore"
            pts = []
            for i in range(9):
                a = i * 2 * math.pi / 9
                k = 0.82 + 0.18 * math.sin(i * 2.7 + rr)
                pts.append((math.cos(a) * rr * k, math.sin(a) * rr * k))
            g = QRadialGradient(QPointF(0, 0), rr, QPointF(-rr * 0.4, -rr * 0.4))
            g.setColorAt(0, QColor("#d8c088" if ore else "#b0aab8"))
            g.setColorAt(1, QColor("#5a4020" if ore else "#3a3848"))
            if ore:
                halo(p, 0, 0, rr * 1.4, c["lamp"], 0.3)
            rand = shade(c["lamp"], 0.2, 0.8) if ore else QColor(220, 220, 255, 89)
            flaeche(p, pts, QBrush(g), QPen(rand, 1.2))
            if ore:
                for i in range(4):
                    a = i * 1.7 + rr
                    kreis(p, math.cos(a) * rr * 0.45, math.sin(a) * rr * 0.45, rr * 0.12, c["lamp"])
        p.restore()

    def malen(self, p: QPainter) -> None:
        c, t, hook = self.cc, self.t, self.hook
        draw_stars(p, self.stars, c["ink"], t, 0, VH)
        for r in self.S["rocks"]:
            self._brocken(p, r)
        ox, oy = ORIGIN
        for px in (ox - 90, ox + 40):  # Sonde mit Sonnensegeln
            g = QLinearGradient(px, 0, px + 50, 0)
            g.setColorAt(0, QColor("#2a4fb0"))
            g.setColorAt(0.5, QColor("#5f8cff"))
            g.setColorAt(1, QColor("#1d3580"))
            rechteck(p, px, oy - 32, 50, 16, QBrush(g))
            for gx in range(10, 50, 10):
                linie(p, [(px + gx, oy - 32), (px + gx, oy - 16)], QColor(200, 220, 255, 115), 0.7)
        body = QLinearGradient(0, oy - 40, 0, oy - 6)
        body.setColorAt(0, QColor("#eef0ff"))
        body.setColorAt(1, QColor("#6a70a8"))
        halo(p, ox, oy - 23, 50, c["accent"], 0.3)
        p.setPen(QPen(QColor("#c8ccff"), 1.5))
        p.setBrush(QBrush(body))
        p.drawRoundedRect(QRectF(ox - 34, oy - 40, 68, 34), 8, 8)
        for lx, col in ((-28, c["bad"]), (28, c["ok"])):
            p.setOpacity(0.5 + 0.5 * math.sin(t * 4 + lx))
            halo(p, ox + lx, oy - 34, 6, col, 1)
            p.setOpacity(1)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#2a2f5a"))
        p.drawChord(QRectF(ox - 8, oy - 14, 16, 16), 0, -180 * 16)
        hx, hy = self.tip_of()
        if hook["state"] == "swing" and self.mode == "play":  # gestrichelte Ziellinie
            pen = QPen(shade(c["lamp"], 0, 0.35), 1)
            pen.setDashPattern([3, 6])
            p.setPen(pen)
            p.drawLine(
                QPointF(hx, hy),
                QPointF(hx + math.sin(hook["a"]) * 600, hy + math.cos(hook["a"]) * 600),
            )
        linie(p, [(ox, oy), (hx, hy)], shade(c["accent"], 0, 0.3), 5)
        linie(p, [(ox, oy), (hx, hy)], "#d8dcff", 2)
        p.save()
        p.translate(hx, hy)
        p.rotate(math.degrees(-hook["a"]))
        linie(p, [(-HOOK, -2), (-HOOK, 5), (0, 9), (HOOK, 5), (HOOK, -2)], c["lamp"], 2.5)
        p.restore()
        self.funken.draw(p)
        for pp in self.pops:
            p.setOpacity(min(1, pp["t"] * 2))
            text_mitte(p, pp["text"], pp["x"], pp["y"], 17, c["ok"], 800)
        p.setOpacity(1)
        if self.banner:
            banner(p, self.banner, VW / 2, VH * 0.5, 18, c)

    def zeiger_runter(self, x: float, y: float) -> None:
        self.shoot()

    def taste(self, ev: QKeyEvent) -> bool:
        if Qt.Key(ev.key()) in (
            Qt.Key.Key_Space,
            Qt.Key.Key_Return,
            Qt.Key.Key_Enter,
            Qt.Key.Key_Down,
        ):
            if not ev.isAutoRepeat():
                self.shoot()
            return True
        return False

    def _end(self) -> None:
        if not self.playing:
            return
        s = self.s
        self.ende(
            ("Zeit abgelaufen – " if self.time_up else "Feierabend – ") + f"{self.points} Punkte",
            f"{s} {'Schicht' if s == 1 else 'Schichten'} mit erfülltem Soll. Deine Ergebniszeile:",
            self.points,
            "Schicht",
            s + 1,
            delay=800,
        )
