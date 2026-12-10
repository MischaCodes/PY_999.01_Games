"""Sternenjäger – Gegnerstaffeln eines Sektors abschießen, Kapseln einsammeln
(Python-Fassung von src/games/sternenjaeger.html)."""

from __future__ import annotations

import math
import random

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QLinearGradient, QPainter, QPen

from spiele import kern
from spiele.leinwand import (
    EchtzeitFeld,
    Funken,
    banner,
    clamp,
    draw_bursts,
    draw_stars,
    flaeche,
    halo,
    kreis,
    make_stars,
    orb,
    score_spec,
    shade,
    text_mitte,
)
from spiele.rahmen import Spieler
from spiele.ton import ton

# ===== Logik =====
# Spielfeld VW × VH Einheiten, y wächst nach unten. Der Jäger bleibt in der unteren Hälfte
# (TOP_Y … VH − 24).
VW, VH, TOP_Y, SHIP_SPEED, SHIP_R = 400, 500, 250, 260, 11
SHOT_SPEED, SHOT_COOLDOWN, SAFE_TIME, SHIELD_TIME, CAPSULE_SPEED = 540, 0.17, 2, 8, 80
SECTOR_BONUS = 100
# Gegnerarten: Treffer, Punkte, Größe (Radius), Grundtempo nach unten
KINDS = {
    "dart": {"hp": 1, "points": 20, "r": 11, "v": 120},
    "bomber": {"hp": 3, "points": 60, "r": 16, "v": 55},
    "mine": {"hp": 2, "points": 30, "r": 10, "v": 70},
}
# Spielstärke → Tempo der Gegner, wie oft sie feuern, zusätzliche Staffeln je Sektor
LEVELS = {
    1: {"speed": 0.8, "fire": 0.5, "extra": 0},
    2: {"speed": 0.9, "fire": 0.7, "extra": 1},
    3: {"speed": 1, "fire": 0.9, "extra": 2},
    4: {"speed": 1.12, "fire": 1.1, "extra": 3},
    5: {"speed": 1.25, "fire": 1.3, "extra": 4},
}


def sector_speed(k: int) -> float:
    """Je Sektor 7 % schneller."""
    return 1 + 0.07 * (k - 1)


def make_sector(word: str, strength: int, k: int) -> list[dict]:
    """Flugplan eines Sektors aus dem Codewort: Gegner { at (s ab Sektorbeginn), kind, path, x0,
    phase, dir, fireIn (s bis zum ersten Schuss oder None), drop (Kapsel oder None) }.
    Staffeln: Pfeiljäger in Schlangenlinie, Bogenflug von der Seite, Bomber, Minenfeld.
    Die Reihenfolge der rnd()-Aufrufe folgt den Objektliteralen in JS."""
    rnd = kern.seeded("sternenjaeger", word, strength, k)
    cfg = LEVELS[strength]
    out: list[dict] = []
    groups = 4 + k + cfg["extra"]
    gap = max(1.3, 2.6 - 0.1 * k)
    at = 1.0

    def drop() -> str | None:
        return ("W" if rnd() < 0.55 else "S") if rnd() < 0.09 else None

    def fire(base: float) -> float | None:
        return 0.8 + rnd() * 1.6 if rnd() < base * cfg["fire"] else None

    def gegner(at_, kind, path, x0, phase, dir_, fire_in, drop_) -> dict:
        return {
            "at": at_,
            "kind": kind,
            "path": path,
            "x0": x0,
            "phase": phase,
            "dir": dir_,
            "fireIn": fire_in,
            "drop": drop_,
        }

    for _ in range(groups):
        x = rnd()
        if x < 0.4:  # Schlangenlinie: 4–6 Pfeiljäger hintereinander
            n = 4 + kern.rand_int(rnd, 3)
            x0 = 70 + rnd() * (VW - 140)
            ph = rnd() * 6
            for i in range(n):
                f = fire(0.25)
                out.append(gegner(at + i * 0.32, "dart", "sine", x0, ph + i * 0.5, 1, f, drop()))
        elif x < 0.65:  # Bogenflug von links oder rechts
            n = 4 + kern.rand_int(rnd, 3)
            d = 1 if rnd() < 0.5 else -1
            for i in range(n):
                f = fire(0.2)
                x0 = 40 if d > 0 else VW - 40
                out.append(gegner(at + i * 0.28, "dart", "swoop", x0, 0, d, f, drop()))
        elif x < 0.85:  # ein oder zwei Bomber
            n = 1 + (1 if rnd() < 0.3 + 0.05 * k else 0)
            for i in range(n):
                x0 = 60 + rnd() * (VW - 120)
                f = 0.6 + rnd()
                out.append(gegner(at + i * 0.6, "bomber", "line", x0, 0, 1, f, drop()))
        else:  # Minenfeld: 3–5 Minen nebeneinander
            n = 3 + kern.rand_int(rnd, 3)
            for i in range(n):
                a = at + rnd() * 0.6
                x0 = VW / (n + 1) * (i + 1) + (rnd() - 0.5) * 30
                ph = rnd() * 6
                out.append(gegner(a, "mine", "line", x0, ph, 1, None, drop()))
        at += gap * (0.8 + rnd() * 0.4)
    return sorted(out, key=lambda e: e["at"])


def enemy_pos(e: dict, age: float, sp: float) -> tuple[float, float]:
    """Ort eines Gegners age Sekunden nach seinem Erscheinen (Tempofaktor sp)."""
    k = KINDS[e["kind"]]
    y = -20 + k["v"] * sp * age
    if e["path"] == "sine":
        return e["x0"] + 60 * math.sin(2.2 * age + e["phase"]), y
    if e["path"] == "swoop":
        x = e["x0"] + e["dir"] * 260 * math.sin(min(age * 0.9, math.pi / 2))
        return x, -20 + k["v"] * 1.1 * sp * age
    if e["kind"] == "mine":
        return e["x0"] + 10 * math.sin(age + e["phase"]), y
    return e["x0"], y


def make_sky(word: str) -> tuple[list[dict], list[dict]]:
    """Nahe und ferne Sterne aus derselben Zufallsquelle (ferne kleiner)."""
    sr = kern.seeded("sternenjaeger", word, "sterne")
    stars = make_stars(sr, 70, VW, VH)
    far = [{**s, "r": s["r"] * 0.6} for s in make_stars(sr, 50, VW, VH)]
    return stars, far


SPEC = score_spec("sternenjaeger", "Sektor")


# ===== Oberfläche =====
class Feld(EchtzeitFeld):
    VW, VH = VW, VH
    TASTEN = {
        Qt.Key.Key_Left: "left",
        Qt.Key.Key_Right: "right",
        Qt.Key.Key_Up: "up",
        Qt.Key.Key_Down: "down",
        Qt.Key.Key_Space: "fire",
        Qt.Key.Key_A: "left",
        Qt.Key.Key_D: "right",
        Qt.Key.Key_W: "up",
        Qt.Key.Key_S: "down",
    }

    def __init__(self, rahmen) -> None:
        super().__init__(rahmen)
        self.lives_lbl = self.wert("Leben", "3")
        self.wave_lbl = self.wert("Sektor", "1")
        self.gun_lbl = self.wert("Waffe", "1")
        self.halteknopf("↑", "up", 0)
        self.halteknopf("←", "left", 1)
        self.halteknopf("↓", "down", 2)
        self.halteknopf("→", "right", 3)
        self.halteknopf("Feuer", "fire", 4)
        self.funken = Funken()

    def beginne(self, spieler: Spieler) -> str | None:
        self.word, self.strength = spieler.word, spieler.level
        self.cfg = LEVELS[spieler.level]
        self.sector, self.points, self.lives, self.gun = 1, 0, 3, 1
        self.stars, self.far = make_sky(spieler.word)
        self.ship = [VW / 2, VH - 60]
        self.target: tuple[float, float] | None = None
        self.safe = self.shield_t = self.cool = 0.0
        self.funken.clear()
        self.new_sector()
        self._anzeigen()
        return None

    def new_sector(self) -> None:
        self.plan = make_sector(self.word, self.strength, self.sector)
        self.foes: list[dict] = []
        self.shots: list[dict] = []
        self.bullets: list[dict] = []
        self.capsules: list[dict] = []
        self.bursts: list[dict] = []
        self.sec_t = 0.0
        self.mode, self.freeze = "ready", 1.4

    def sp(self) -> float:
        return self.cfg["speed"] * sector_speed(self.sector)

    def schritt(self, dt: float) -> None:
        if self.zeit_abgelaufen():
            self.time_up = True
            self._end()
            return
        self.update_spiel(dt)
        self._anzeigen()

    def update_spiel(self, dt: float) -> None:
        self.funken.update(dt)
        for b in self.bursts:
            b["t"] -= dt
        self.bursts = [b for b in self.bursts if b["t"] > 0]
        if self.mode != "play":
            if self.mode in ("ready", "clear"):
                self.fly_ship(dt, False)
            self.freeze -= dt
            if self.freeze > 0:
                return
            if self.mode == "ready":
                self.mode = "play"
            elif self.mode == "clear":
                self.sector += 1
                self.new_sector()
            elif self.mode == "dead":
                if not self.lives:
                    self._end()
                    return
                self.safe = SAFE_TIME
                self.mode = "play"
            elif self.mode == "over":
                self._end()
            return
        self.sec_t += dt
        self.safe = max(0.0, self.safe - dt)
        self.shield_t = max(0.0, self.shield_t - dt)
        self.fly_ship(dt, True)
        self.spawn()
        self.move_foes(dt)
        self.move_shots(dt)
        if self.mode == "play":
            self.move_capsules(dt)
        if self.mode == "play" and not self.plan and not self.foes:
            self.points += SECTOR_BONUS * self.sector
            ton.play("level")
            self.mode, self.freeze = "clear", 1.8

    def fly_ship(self, dt: float, armed: bool) -> None:
        """Tasten/Knöpfe direkt, beim Ziehen auf den Finger zu (etwas darüber, damit der Jäger
        sichtbar bleibt); feuern."""
        ship = self.ship
        dx = ("right" in self.held) - ("left" in self.held)
        dy = ("down" in self.held) - ("up" in self.held)
        if not dx and not dy and self.target:
            ex, ey = self.target[0] - ship[0], self.target[1] - 40 - ship[1]
            d = math.hypot(ex, ey)
            if d > 2:
                k = min(1, d / (SHIP_SPEED * dt)) / d
                dx, dy = ex * k, ey * k
        n = math.hypot(dx, dy) or 1
        f = min(1, n) / n
        ship[0] = clamp(ship[0] + dx * f * SHIP_SPEED * dt, 16, VW - 16)
        ship[1] = clamp(ship[1] + dy * f * SHIP_SPEED * dt, TOP_Y, VH - 24)
        self.funken.emit(
            ship[0] + (random.random() - 0.5) * 4,
            ship[1] + 14,
            (random.random() - 0.5) * 20,
            140,
            self.cc["warn"],
            0.25,
            1.6,
        )
        self.cool -= dt
        if not armed or not ("fire" in self.held or self.target) or self.cool > 0:
            return
        self.cool = SHOT_COOLDOWN
        spread = [0] if self.gun == 1 else [-6, 6] if self.gun == 2 else [-0.18, 0, 0.18]
        for s in spread:
            if self.gun == 3:
                v = {"vx": math.sin(s) * SHOT_SPEED, "vy": -math.cos(s) * SHOT_SPEED}
                self.shots.append({"x": ship[0], "y": ship[1] - 14, **v})
            else:
                self.shots.append({"x": ship[0] + s, "y": ship[1] - 14, "vx": 0, "vy": -SHOT_SPEED})
        ton.play("shoot", 1.8)

    def spawn(self) -> None:
        """Gegner des Plans erscheinen lassen, sobald ihre Zeit gekommen ist."""
        while self.plan and self.plan[0]["at"] <= self.sec_t:
            e = self.plan.pop(0)
            self.foes.append(
                {
                    **e,
                    "born": self.sec_t,
                    "hp": KINDS[e["kind"]]["hp"],
                    "x": e["x0"],
                    "y": -20,
                    "flash": 0.0,
                }
            )

    def move_foes(self, dt: float) -> None:
        """Gegner bewegen und feuern lassen; unten hinaus sind sie weg; Zusammenstoß prüfen."""
        v = self.sp()
        ship = self.ship
        bleiben = []
        for e in self.foes:
            e["x"], e["y"] = enemy_pos(e, self.sec_t - e["born"], v)
            e["flash"] = max(0.0, e["flash"] - dt)
            if e["fireIn"] is not None and e["y"] > 10:
                e["fireIn"] -= dt
                if e["fireIn"] <= 0:
                    bv = 170 * v
                    if e["kind"] == "bomber":  # gezielt auf den Jäger
                        dx, dy = ship[0] - e["x"], ship[1] - e["y"]
                        d = math.hypot(dx, dy) or 1
                        self.bullets.append(
                            {"x": e["x"], "y": e["y"] + 12, "vx": dx / d * bv, "vy": dy / d * bv}
                        )
                        e["fireIn"] = 1.7 / self.cfg["fire"]
                    else:
                        self.bullets.append({"x": e["x"], "y": e["y"] + 8, "vx": 0, "vy": bv * 1.2})
                        e["fireIn"] = None
            if e["y"] > VH + 30:
                continue
            if (
                math.hypot(e["x"] - ship[0], e["y"] - ship[1]) < KINDS[e["kind"]]["r"] + SHIP_R - 3
                and self.hurt()
            ):
                self.kill(e, False)
                continue
            bleiben.append(e)
        self.foes = bleiben

    def move_shots(self, dt: float) -> None:
        """Eigene Schüsse treffen Gegner, gegnerische den Jäger."""
        bleiben = []
        for s in self.shots:
            s["x"] += s["vx"] * dt
            s["y"] += s["vy"] * dt
            if s["y"] < -10 or s["x"] < -10 or s["x"] > VW + 10:
                continue
            e = next(
                (
                    f
                    for f in self.foes
                    if math.hypot(f["x"] - s["x"], f["y"] - s["y"]) < KINDS[f["kind"]]["r"] + 3
                ),
                None,
            )
            if not e:
                bleiben.append(s)
                continue
            e["hp"] -= 1
            e["flash"] = 0.08
            if e["hp"] <= 0:
                self.kill(e, True)
                self.foes = [f for f in self.foes if f is not e]
            else:
                ton.play("hit", 1.6)
                self.funken.burst(s["x"], s["y"], self.cc["lamp"], 4, 50, 0.25)
        self.shots = bleiben
        for b in self.bullets:
            b["x"] += b["vx"] * dt
            b["y"] += b["vy"] * dt
        self.bullets = [
            b for b in self.bullets if -10 < b["y"] < VH + 10 and -10 < b["x"] < VW + 10
        ]
        sx, sy = self.ship
        hit_b = next(
            (b for b in self.bullets if math.hypot(b["x"] - sx, b["y"] - sy) < SHIP_R), None
        )
        if hit_b and self.hurt():
            self.bullets = [b for b in self.bullets if b is not hit_b]

    def kill(self, e: dict, by_shot: bool) -> None:
        """Punkte (nur durch Schüsse), Explosion, vielleicht eine Kapsel."""
        col = self.foe_color(e)
        k = KINDS[e["kind"]]
        if by_shot:
            self.points += k["points"]
        self.bursts.append(
            {"x": e["x"], "y": e["y"], "t": 0.45, "dur": 0.45, "r": k["r"] * 2, "color": col}
        )
        bomber = e["kind"] == "bomber"
        self.funken.burst(e["x"], e["y"], col, 28 if bomber else 14, 160 if bomber else 120, 0.7)
        ton.play("boom" if bomber else "hit", 0.7 if e["kind"] == "mine" else 1)
        if by_shot and e["drop"]:
            self.capsules.append({"x": e["x"], "y": e["y"], "kind": e["drop"]})

    def hurt(self) -> bool:
        """Treffer am Jäger (außer geschützt): Schild schluckt ihn, sonst ein Leben weniger und
        Waffe zurück auf 1."""
        if self.safe > 0 or self.mode != "play":
            return False
        sx, sy = self.ship
        if self.shield_t > 0:
            self.shield_t, self.safe = 0.0, 0.6
            ton.play("bounce", 0.6)
            self.funken.burst(sx, sy, self.cc["p1"], 18, 110)
            return True
        self.lives -= 1
        self.gun = 1
        self.bursts.append(
            {"x": sx, "y": sy, "t": 0.8, "dur": 0.8, "r": 40, "color": self.cc["bad"]}
        )
        self.funken.burst(sx, sy, self.cc["warn"], 34, 170, 1)
        ton.play("boom")
        self.blitz()
        self.bullets, self.target = [], None
        self.mode, self.freeze = "dead", 1.4
        return True

    def move_capsules(self, dt: float) -> None:
        """Kapseln treiben nach unten; der Jäger sammelt sie ein."""
        bleiben = []
        sx, sy = self.ship
        for c in self.capsules:
            c["y"] += CAPSULE_SPEED * dt
            if c["y"] > VH + 10:
                continue
            if math.hypot(c["x"] - sx, c["y"] - sy) > SHIP_R + 12:
                bleiben.append(c)
                continue
            if c["kind"] == "W":
                self.gun = min(3, self.gun + 1)
            else:
                self.shield_t = SHIELD_TIME
            self.funken.burst(c["x"], c["y"], self.cc["ok"], 16, 100)
            ton.play("coin", 1.2)
        self.capsules = bleiben

    def foe_color(self, e: dict) -> str:
        c = self.cc
        return c["p2"] if e["kind"] == "bomber" else c["bad"] if e["kind"] == "mine" else c["p5"]

    def _anzeigen(self) -> None:
        self.punkte(self.points)
        self.lives_lbl.setText(str(self.lives))
        self.wave_lbl.setText(str(self.sector))
        self.gun_lbl.setText(str(self.gun))

    # ----- Zeichnen -----
    def malen(self, p: QPainter) -> None:
        c, t = self.cc, self.t
        draw_stars(p, self.far, c["muted"], t, 10, VH)
        py = math.fmod(t * 8, VH + 240) - 120  # ferner Planet zieht langsam vorbei
        halo(p, VW * 0.78, py, 60, c["p5"], 0.3)
        orb(p, VW * 0.78, py, 26, shade(c["p5"], -0.2).name())
        draw_stars(p, self.stars, c["ink"], t, 40, VH)
        for cap in self.capsules:
            col = c["ok"] if cap["kind"] == "W" else c["p1"]
            halo(p, cap["x"], cap["y"], 18, col, 0.5)
            kreis(p, cap["x"], cap["y"], 9, col)
            text_mitte(p, cap["kind"], cap["x"], cap["y"] + 0.5, 10, "#fff", 800)
        for e in self.foes:
            self._gegner(p, e)
        for s in self.shots:
            halo(p, s["x"], s["y"], 9, c["lamp"], 0.5)
            g = QLinearGradient(0, s["y"] - 9, 0, s["y"] + 7)
            g.setColorAt(0, QColor("#ffffff"))
            g.setColorAt(1, shade(c["lamp"], 0, 0))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QBrush(g))
            p.drawRoundedRect(QRectF(s["x"] - 1.8, s["y"] - 9, 3.6, 16), 2, 2)
        for b in self.bullets:
            halo(p, b["x"], b["y"], 10, c["bad"], 0.6)
            kreis(p, b["x"], b["y"], 4, c["bad"])
            kreis(p, b["x"], b["y"], 1.5, "#fff")
        self.funken.draw(p)
        if self.mode != "dead" and (self.safe <= 0 or math.floor(t * 10) % 2):
            self._jaeger(p)
        draw_bursts(p, self.bursts)
        msg = {
            "ready": f"Sektor {self.sector}",
            "clear": "Sektor geschafft!",
            "dead": "Getroffen!" if self.lives else "Spiel vorbei",
        }.get(self.mode)
        if msg:
            banner(p, msg, VW / 2, VH * 0.35, 20, c)

    def _gegner(self, p: QPainter, e: dict) -> None:
        """Pfeiljäger als Pfeilspitze, Bomber als breiter Rumpf, Mine als Stachelkugel."""
        c, t = self.cc, self.t
        col = "#ffffff" if e["flash"] > 0 else self.foe_color(e)
        r = KINDS[e["kind"]]["r"]
        p.save()
        p.translate(e["x"], e["y"])
        halo(p, 0, 0, r * 2, col, 0.4)
        if e["kind"] == "mine":
            p.rotate(math.degrees(t * 2 + e["phase"]))
            pen = QPen(QColor(col), 2.5)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            p.setPen(pen)
            for k in range(8):
                a = k * math.pi / 4
                p.drawLine(
                    QPointF(math.cos(a) * r * 0.6, math.sin(a) * r * 0.6),
                    QPointF(math.cos(a) * r * 1.2, math.sin(a) * r * 1.2),
                )
            orb(p, 0, 0, r * 0.75, col)
            kreis(p, 0, 0, 2, "#fff" if math.floor(t * 4 + e["phase"]) % 2 else c["lamp"])
        else:
            g = QLinearGradient(-r, 0, r, 0)
            g.setColorAt(0, shade(col, -0.35))
            g.setColorAt(0.5, shade(col, 0.45))
            g.setColorAt(1, shade(col, -0.35))
            if e["kind"] == "dart":
                pts = [(0, r), (r, -r * 0.7), (0, -r * 0.2), (-r, -r * 0.7)]
            else:
                pts = [
                    (0, r * 0.8),
                    (r, 0),
                    (r * 0.9, -r * 0.6),
                    (r * 0.3, -r * 0.4),
                    (0, -r * 0.8),
                    (-r * 0.3, -r * 0.4),
                    (-r * 0.9, -r * 0.6),
                    (-r, 0),
                ]
            flaeche(p, pts, QBrush(g))
            orb(p, 0, -r * 0.05 if e["kind"] == "dart" else r * 0.1, r * 0.22, c["bad"])  # Kanzel
            halo(p, 0, -r * 0.8, r * 0.6, c["warn"], 0.7)  # Triebwerk (fliegt nach unten)
        p.restore()
        voll = KINDS["bomber"]["hp"]
        if e["kind"] == "bomber" and e["hp"] < voll:  # Trefferbalken
            p.fillRect(QRectF(e["x"] - 14, e["y"] - r - 8, 28, 3), QColor(0, 0, 0, 128))
            p.fillRect(QRectF(e["x"] - 14, e["y"] - r - 8, 28 * e["hp"] / voll, 3), QColor(c["ok"]))

    def _jaeger(self, p: QPainter) -> None:
        """Schlanker Rumpf mit Metallglanz, Kanzel und Triebwerksglut, mit Schild ein Leuchtring."""
        c, t = self.cc, self.t
        x, y = self.ship
        halo(p, x, y + 14, 12 + 2 * math.sin(t * 30), c["warn"], 0.9)
        g = QLinearGradient(x - 16, 0, x + 16, 0)
        g.setColorAt(0, shade(c["accent"], -0.35))
        g.setColorAt(0.5, shade(c["accent"], 0.65))
        g.setColorAt(1, shade(c["accent"], -0.35))
        halo(p, x, y, 26, c["accent"], 0.3)
        rumpf = [
            (x, y - 16),
            (x + 5, y - 4),
            (x + 16, y + 8),
            (x + 16, y + 12),
            (x + 5, y + 8),
            (x + 3, y + 13),
            (x - 3, y + 13),
            (x - 5, y + 8),
            (x - 16, y + 12),
            (x - 16, y + 8),
            (x - 5, y - 4),
        ]
        flaeche(p, rumpf, QBrush(g))
        orb(p, x, y - 3, 3.2, "#9fe8ff")
        p.setOpacity(1 if math.floor(t * 3) % 2 else 0.35)  # Positionslichter
        kreis(p, x - 15, y + 10, 1.6, c["bad"])
        kreis(p, x + 15, y + 10, 1.6, c["ok"])
        p.setOpacity(1)
        if self.shield_t > 0:
            a = 0.25 if self.shield_t < 2 and math.floor(t * 8) % 2 else 0.8
            r = 22 + math.sin(t * 6)
            halo(p, x, y, r + 8, c["p1"], 0.25)
            kreis(p, x, y, r, None, QPen(shade(c["p1"], 0.3, a), 2))

    # ----- Eingaben -----
    def zeiger_runter(self, x: float, y: float) -> None:
        if self.playing:
            self.target = (x, y)

    def zeiger_bewegt(self, x: float, y: float, gedrueckt: bool) -> None:
        if self.target:
            self.target = (x, y)

    def zeiger_hoch(self, x: float, y: float) -> None:
        self.target = None

    def _end(self) -> None:
        if not self.playing:
            return
        self.ende(
            ("Zeit abgelaufen – " if self.time_up else "Spiel vorbei – ") + f"{self.points} Punkte",
            f"Bis Sektor {self.sector} gekommen. Deine Ergebniszeile:",
            self.points,
            "Sektor",
            self.sector,
            delay=1200,
        )
