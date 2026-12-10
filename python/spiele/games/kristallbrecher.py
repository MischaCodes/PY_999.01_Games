"""Kristallbrecher – mit Schild und Kugel eine Kristallwand abräumen
(Python-Fassung von src/games/kristallbrecher.html)."""

from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QKeyEvent, QLinearGradient, QPainter, QPen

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
    schrift,
    score_spec,
    shade,
)
from spiele.rahmen import Spieler
from spiele.ton import ton

# ===== Logik =====
# Spielfeld VW × VH Einheiten, y wächst nach unten. Der Schild liegt bei SHIELD_Y,
# die Kristallwand besteht aus COLS Spalten ab WALL_TOP.
VW, VH, SHIELD_Y, SHIELD_H, BALL_R = 400, 500, 462, 10, 6
COLS, BW, BH, GAP = 10, 36, 16, 2
WALL_LEFT, WALL_TOP = (VW - COLS * (BW + GAP) + GAP) / 2, 56
SHIELD_SPEED, CAPSULE_SPEED, MAX_BALLS, AUTO_LAUNCH = 420, 95, 6, 4
WAVE_BONUS, COMBO_STEP, COMBO_MAX = 100, 5, 50
# Kristallarten: Treffer bis zum Bruch und Punkte
KINDS = {
    "glass": {"hits": 1, "points": 10},
    "gold": {"hits": 2, "points": 25},
    "metal": {"hits": 3, "points": 50},
}
# Kapseln: B breiter, D drei Kugeln, L langsamer, + Leben
CAPSULES = ["B", "D", "L", "+"]
# Spielstärke → Grundtempo der Kugel, Schildbreite, Zahl der Reihen
LEVELS = {
    1: {"speed": 230, "shield": 92, "rows": 5},
    2: {"speed": 260, "shield": 82, "rows": 6},
    3: {"speed": 290, "shield": 74, "rows": 6},
    4: {"speed": 320, "shield": 66, "rows": 7},
    5: {"speed": 350, "shield": 58, "rows": 8},
}


def wave_speed(wave: int) -> float:
    """Je Wand 6 % schneller."""
    return 1 + 0.06 * (wave - 1)


def make_wall(word: str, strength: int, wave: int) -> list[dict]:
    """Kristallwand aus dem Codewort: links-rechts-symmetrisches Muster, je Wand mehr harte
    Kristalle. Jeder Kristall { x, y, kind, hits, row, drop } – drop ist ein Kapselbuchstabe
    oder None."""
    rnd = kern.seeded("kristallbrecher", word, strength, wave)
    rows = LEVELS[strength]["rows"]
    p_gold = min(0.35, 0.1 + 0.04 * wave)
    p_metal = min(0.15, 0.02 * (wave - 1))
    while True:
        bricks: list[dict] = []
        for r in range(rows):
            for c in range(COLS // 2):
                if rnd() < 0.18:  # Lücke (beidseitig gleich)
                    continue
                x = rnd()
                kind = "metal" if x < p_metal else "gold" if x < p_metal + p_gold else "glass"
                for cc in (c, COLS - 1 - c):
                    drop = CAPSULES[kern.rand_int(rnd, len(CAPSULES))] if rnd() < 0.11 else None
                    bricks.append(
                        {
                            "x": WALL_LEFT + cc * (BW + GAP),
                            "y": WALL_TOP + r * (BH + GAP),
                            "kind": kind,
                            "hits": KINDS[kind]["hits"],
                            "row": r,
                            "drop": drop,
                        }
                    )
        if len(bricks) >= 24:
            return bricks


SPEC = score_spec("kristallbrecher", "Wand")


# ===== Oberfläche =====
class Feld(EchtzeitFeld):
    VW, VH = VW, VH
    TASTEN = {
        Qt.Key.Key_Left: "left",
        Qt.Key.Key_Right: "right",
        Qt.Key.Key_A: "left",
        Qt.Key.Key_D: "right",
    }

    def __init__(self, rahmen) -> None:
        super().__init__(rahmen)
        self.lives_lbl = self.wert("Leben")
        self.wave_lbl = self.wert("Wand")
        self.halteknopf("←", "left", 0)
        self.tippknopf("Los", self.launch, 1)
        self.halteknopf("→", "right", 2)
        self.funken = Funken()

    def beginne(self, spieler: Spieler) -> str | None:
        self.word, self.strength = spieler.word, spieler.level
        self.cfg = LEVELS[spieler.level]
        self.wave, self.points, self.lives = 1, 0, 3
        self.stars = make_stars(kern.seeded("kristallbrecher", spieler.word, "sterne"), 80, VW, VH)
        self.shield_x, self.target_x = VW / 2, None
        self.funken.clear()
        self.bricks = make_wall(self.word, self.strength, self.wave)
        self.reset_ball()
        self._anzeigen()
        return None

    def reset_ball(self) -> None:
        """Neue Kugel auf den Schild, Extras und Kapseln weg."""
        self.balls = [
            {"x": self.shield_x, "y": SHIELD_Y - BALL_R - 1, "vx": 0.0, "vy": 0.0, "trail": []}
        ]
        self.capsules: list[dict] = []
        self.wide_t = self.slow_t = 0.0
        self.combo = 0
        self.mode, self.ready_t, self.freeze = "ready", AUTO_LAUNCH, 0.0

    def shield_w(self) -> float:
        return self.cfg["shield"] * (1.5 if self.wide_t > 0 else 1)

    def ball_speed(self) -> float:
        return self.cfg["speed"] * wave_speed(self.wave) * (0.7 if self.slow_t > 0 else 1)

    def launch(self) -> None:
        """Kugel schräg nach oben abschießen, je nach Lage nach links oder rechts."""
        if not self.playing or self.mode != "ready":
            return
        b, s = self.balls[0], self.ball_speed()
        a = 0.35 if self.shield_x < VW / 2 else -0.35
        b["vx"], b["vy"] = s * math.sin(a), -s * math.cos(a)
        self.mode = "play"
        ton.play("laser", 0.8)

    def schritt(self, dt: float) -> None:
        if self.zeit_abgelaufen():
            self.time_up = True
            self._end()
            return
        self.update_spiel(dt)
        self._anzeigen()

    def update_spiel(self, dt: float) -> None:
        self.funken.update(dt)
        self.move_shield(dt)
        if self.mode in ("lost", "clear", "over"):
            self.freeze -= dt
            if self.freeze > 0:
                return
            if self.mode == "over":
                self._end()
                return
            if self.mode == "clear":
                self.wave += 1
                self.bricks = make_wall(self.word, self.strength, self.wave)
            self.reset_ball()
            return
        if self.mode == "ready":
            self.balls[0]["x"], self.balls[0]["y"] = self.shield_x, SHIELD_Y - BALL_R - 1
            self.ready_t -= dt
            if self.ready_t <= 0:
                self.launch()
            return
        self.wide_t = max(0.0, self.wide_t - dt)
        self.slow_t = max(0.0, self.slow_t - dt)
        for b in self.balls:
            self.move_ball(b, dt)
        self.balls = [b for b in self.balls if b["y"] - BALL_R < VH]
        self.move_capsules(dt)
        if not self.balls:
            self.lives -= 1
            self.funken.burst(self.shield_x, SHIELD_Y, self.cc["bad"], 24, 140, 0.9)
            ton.play("boom")
            self.blitz()
            self.mode, self.freeze = ("lost" if self.lives else "over"), 1.3
        elif not self.bricks:
            self.points += WAVE_BONUS * self.wave
            ton.play("level")
            self.mode, self.freeze = "clear", 1.6

    def move_shield(self, dt: float) -> None:
        """Tasten/Knöpfe fahren direkt, Maus/Finger setzt die Zielposition."""
        u = ("right" in self.held) - ("left" in self.held)
        half = self.shield_w() / 2
        if u:
            self.shield_x += u * SHIELD_SPEED * dt
            self.target_x = None
        elif self.target_x is not None:
            m = SHIELD_SPEED * 1.6 * dt
            self.shield_x += clamp(self.target_x - self.shield_x, -m, m)
        self.shield_x = clamp(self.shield_x, half, VW - half)

    def move_ball(self, b: dict, dt: float) -> None:
        """Kugel in kleinen Schritten bewegen (höchstens 4 Einheiten), damit sie nicht durch
        Kristalle rutscht: Ränder, Schild (Abprallwinkel je nach Trefferstelle), Kristalle."""
        b["trail"].append((b["x"], b["y"]))
        if len(b["trail"]) > 8:
            b["trail"].pop(0)
        s = math.hypot(b["vx"], b["vy"])
        n = max(1, math.ceil(s * dt / 4))
        for _ in range(n):
            px, py = b["x"], b["y"]
            b["x"] += b["vx"] * dt / n
            b["y"] += b["vy"] * dt / n
            if b["x"] < BALL_R:
                b["x"], b["vx"] = BALL_R, abs(b["vx"])
                ton.play("tick", 0.5)
            if b["x"] > VW - BALL_R:
                b["x"], b["vx"] = VW - BALL_R, -abs(b["vx"])
                ton.play("tick", 0.5)
            if b["y"] < BALL_R:
                b["y"], b["vy"] = BALL_R, abs(b["vy"])
                ton.play("tick", 0.5)
            half = self.shield_w() / 2
            if (
                b["vy"] > 0
                and b["y"] + BALL_R >= SHIELD_Y
                and py + BALL_R <= SHIELD_Y + 2
                and abs(b["x"] - self.shield_x) <= half + BALL_R
            ):
                off = clamp((b["x"] - self.shield_x) / half, -1, 1)
                a, v = off * 1.05, self.ball_speed()
                b["vx"], b["vy"], b["y"] = v * math.sin(a), -v * math.cos(a), SHIELD_Y - BALL_R
                self.combo = 0
                ton.play("bounce", 0.9 + 0.2 * abs(off))
                self.funken.burst(b["x"], SHIELD_Y, self.cc["accent"], 6, 60, 0.35)
            hit = next(
                (
                    k
                    for k in self.bricks
                    if k["hits"] > 0
                    and b["x"] + BALL_R > k["x"]
                    and b["x"] - BALL_R < k["x"] + BW
                    and b["y"] + BALL_R > k["y"]
                    and b["y"] - BALL_R < k["y"] + BH
                ),
                None,
            )
            if hit:
                # Von der Seite gekommen → waagrecht abprallen, sonst senkrecht
                if px + BALL_R <= hit["x"] or px - BALL_R >= hit["x"] + BW:
                    b["vx"] = -b["vx"]
                else:
                    b["vy"] = -b["vy"]
                b["x"], b["y"] = px, py
                self.strike(hit)
                break

    def strike(self, k: dict) -> None:
        """Ein Treffer weniger. Zerbricht der Kristall: Punkte, Bonus, vielleicht Kapsel."""
        k["hits"] -= 1
        cx, cy, col = k["x"] + BW / 2, k["y"] + BH / 2, self.brick_color(k)
        if k["hits"] > 0:
            ton.play("hit", 1.4)
            self.funken.burst(cx, cy, col, 5, 50, 0.3)
            return
        bonus = min(COMBO_MAX, COMBO_STEP * self.combo)
        self.combo += 1
        self.points += KINDS[k["kind"]]["points"] + bonus
        self.funken.burst(cx, cy, col, 16, 120, 0.7)
        ton.play("pop", 1.5 - 0.08 * k["row"])
        if k["drop"]:
            self.capsules.append({"x": cx, "y": cy, "kind": k["drop"]})
        self.bricks = [x for x in self.bricks if x is not k]

    def move_capsules(self, dt: float) -> None:
        """Kapseln fallen; berührt eine den Schild, wirkt sie."""
        bleiben = []
        for c in self.capsules:
            c["y"] += CAPSULE_SPEED * dt
            if c["y"] > VH + 10:
                continue
            if (
                c["y"] + 7 < SHIELD_Y
                or c["y"] - 7 > SHIELD_Y + SHIELD_H
                or abs(c["x"] - self.shield_x) > self.shield_w() / 2 + 12
            ):
                bleiben.append(c)
                continue
            if c["kind"] == "B":
                self.wide_t = 12
            elif c["kind"] == "L":
                self.slow_t = 10
            elif c["kind"] == "+":
                self.lives = min(5, self.lives + 1)
            elif c["kind"] == "D":
                extra: list[dict] = []
                for b in self.balls:
                    for a in (-0.5, 0.5):
                        if len(self.balls) + len(extra) >= MAX_BALLS:
                            break
                        ca, sa = math.cos(a), math.sin(a)
                        extra.append(
                            {
                                "x": b["x"],
                                "y": b["y"],
                                "vx": b["vx"] * ca - b["vy"] * sa,
                                "vy": b["vx"] * sa + b["vy"] * ca,
                                "trail": [],
                            }
                        )
                self.balls.extend(extra)
            self.funken.burst(c["x"], SHIELD_Y, self.cc["ok"], 14, 90)
            ton.play("coin", 1.2)
        self.capsules = bleiben

    def brick_color(self, k: dict) -> str:
        """Glas je Reihe blau/grün/violett, Gold, Metall grau."""
        c = self.cc
        if k["kind"] == "gold":
            return c["p4"]
        if k["kind"] == "metal":
            return "#a8b0c8"
        return [c["p1"], c["p3"], c["p5"]][k["row"] % 3]

    def _anzeigen(self) -> None:
        self.punkte(self.points)
        self.lives_lbl.setText(str(self.lives))
        self.wave_lbl.setText(str(self.wave))

    # ----- Zeichnen -----
    def malen(self, p: QPainter) -> None:
        c = self.cc
        draw_stars(p, self.stars, c["ink"], self.t, 3, VH)
        for k in self.bricks:
            self._kristall(p, k)
        schrift(p, 10, 800)
        for cap in self.capsules:  # leuchtende Pille mit Buchstaben
            kind = cap["kind"]
            col = (
                c["bad"]
                if kind == "+"
                else c["p5"]
                if kind == "D"
                else c["p1"]
                if kind == "L"
                else c["ok"]
            )
            halo(p, cap["x"], cap["y"], 20, col, 0.5)
            grad_rect(p, cap["x"] - 13, cap["y"] - 7, 26, 14, col, 7)
            p.setPen(QColor("#fff"))
            p.drawText(
                QRectF(cap["x"] - 13, cap["y"] - 6.5, 26, 14), Qt.AlignmentFlag.AlignCenter, kind
            )
        self.funken.draw(p)
        a0 = p.opacity()
        for b in self.balls:
            n = len(b["trail"])
            for i, (x, y) in enumerate(b["trail"]):
                p.setOpacity(a0 * (i + 1) / n * 0.35)
                halo(p, x, y, BALL_R * 1.6, c["lamp"], 0.8)
            p.setOpacity(a0)
            halo(p, b["x"], b["y"], BALL_R * 3, c["p1"] if self.slow_t > 0 else c["lamp"], 0.9)
            orb(p, b["x"], b["y"], BALL_R, "#fff6d0")
        self._schild(p)
        msg = {
            "ready": f"Wand {self.wave}"
            if self.wave > 1 and self.bricks
            else "Tippen zum Abschießen",
            "lost": "Kugel verloren!",
            "clear": "Wand geschafft!",
            "over": "Spiel vorbei",
        }.get(self.mode)
        if msg:
            banner(p, msg, VW / 2, VH * 0.62, 18, c)

    def _kristall(self, p: QPainter, k: dict) -> None:
        """Edelstein mit Verlauf und Facetten, angeschlagene harte Kristalle mit Riss."""
        col, x, y = self.brick_color(k), k["x"], k["y"]
        if k["kind"] != "metal":
            halo(p, x + BW / 2, y + BH / 2, BW * 0.6, col, 0.25)
        grad_rect(p, x, y, BW, BH, col, 3)
        linie(
            p,
            [(x + 3, y + BH - 3), (x + 9, y + 3), (x + BW - 9, y + 3)],
            QColor(255, 255, 255, 140),
            1,
        )
        flaeche(
            p,
            [(x + 9, y + 3), (x + 15, y + 3), (x + 8, y + BH - 3), (x + 3, y + BH - 3)],
            QColor(255, 255, 255, 64),
        )
        if k["kind"] == "metal":  # Nieten
            for dx in (5, BW - 5):
                kreis(p, x + dx, y + BH / 2, 1.6, QColor(40, 45, 70, 128))
        voll = KINDS[k["kind"]]["hits"]
        if k["hits"] < voll:  # Riss
            riss = QColor(20, 20, 40, 179)
            linie(
                p,
                [(x + BW * 0.45, y + 1), (x + BW * 0.55, y + BH * 0.5), (x + BW * 0.4, y + BH - 1)],
                riss,
                1.2,
            )
            if k["hits"] < voll - 1:
                linie(p, [(x + BW * 0.55, y + BH * 0.5), (x + BW * 0.8, y + BH * 0.35)], riss, 1.2)

    def _schild(self, p: QPainter) -> None:
        """Leuchtender Balken mit Verlauf, an den Enden Emitter-Kugeln."""
        c = self.cc
        w = self.shield_w()
        x = self.shield_x - w / 2
        halo(p, self.shield_x, SHIELD_Y + SHIELD_H / 2, w * 0.7, c["accent"], 0.35)
        g = QLinearGradient(0, SHIELD_Y, 0, SHIELD_Y + SHIELD_H)
        g.setColorAt(0, shade(c["accent"], 0.7))
        g.setColorAt(0.5, QColor(c["accent"]))
        g.setColorAt(1, shade(c["accent"], -0.4))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(g))
        p.drawRoundedRect(QRectF(x, SHIELD_Y, w, SHIELD_H), SHIELD_H / 2, SHIELD_H / 2)
        p.setPen(QPen(QColor(255, 255, 255, 153), 1))
        p.drawLine(QPointF(x + 8, SHIELD_Y + 2.5), QPointF(x + w - 8, SHIELD_Y + 2.5))
        emitter = c["ok"] if self.wide_t > 0 else "#c8ccff"
        orb(p, x + 3, SHIELD_Y + SHIELD_H / 2, 6, emitter)
        orb(p, x + w - 3, SHIELD_Y + SHIELD_H / 2, 6, emitter)

    # ----- Eingaben -----
    def zeiger_runter(self, x: float, y: float) -> None:
        if self.playing:
            self.target_x = x
            self.launch()

    def zeiger_bewegt(self, x: float, y: float, gedrueckt: bool) -> None:
        if self.playing:
            self.target_x = x

    def taste(self, ev: QKeyEvent) -> bool:
        if ev.key() == Qt.Key.Key_Space:
            if not ev.isAutoRepeat():
                self.launch()
            return True
        return False

    def _end(self) -> None:
        if not self.playing:
            return
        self.ende(
            ("Zeit abgelaufen – " if self.time_up else "Spiel vorbei – ") + f"{self.points} Punkte",
            f"Bis Wand {self.wave} gekommen. Deine Ergebniszeile:",
            self.points,
            "Wand",
            self.wave,
            delay=1200,
        )
