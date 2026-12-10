"""Stapelturm – pendelnde Blöcke genau aufeinander setzen
(Python-Fassung von src/games/stapelturm.html)."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QBrush, QColor, QKeyEvent, QLinearGradient, QPainter

from spiele import kern
from spiele.leinwand import EchtzeitFeld, Funken, banner, grad_rect, rechteck, score_spec, shade
from spiele.rahmen import Spieler
from spiele.ton import ton

# ===== Logik =====
# Spielfeld VW × VH Einheiten. Jeder Block ist {x (linke Kante), w (Breite)} auf seiner Etage;
# Etage k liegt k Blockhöhen über dem Boden. Die Kamera fährt mit dem Turm nach oben.
VW, VH, BH, GROUND = 400, 500, 22, 470
PERFECT, PERFECT_GROW, FLOOR_POINTS, PERFECT_POINTS = 4, 8, 10, 20
# Stärke → Startbreite und Starttempo des pendelnden Blocks (Einheiten/s)
LEVELS = {
    1: {"w": 200, "speed": 110},
    2: {"w": 190, "speed": 140},
    3: {"w": 165, "speed": 170},
    4: {"w": 140, "speed": 200},
    5: {"w": 125, "speed": 230},
}


def speed_at(cfg: dict, k: int) -> float:
    """Tempo auf Etage k: je Etage 4 % schneller."""
    return cfg["speed"] * (1 + 0.04 * k)


SPEC = score_spec("stapelturm", "Etage")


# ===== Oberfläche =====
class Feld(EchtzeitFeld):
    VW, VH = VW, VH

    def __init__(self, rahmen) -> None:
        super().__init__(rahmen)
        self.floor_lbl = self.wert("Etage")
        self.streak_lbl = self.wert("Genau in Folge")
        self.funken = Funken()

    def beginne(self, spieler: Spieler) -> str | None:
        self.cfg = LEVELS[spieler.level]
        self.rnd = kern.seeded("stapelturm", spieler.word, spieler.level)
        self.tower = [{"x": (VW - self.cfg["w"]) / 2, "w": self.cfg["w"]}]
        self.debris: list[dict] = []
        self.streak = self.points = 0
        self.cam_y = self.flash_t = self.freeze = 0.0
        self.mode = "play"
        self.funken.clear()
        self.spawn()
        self._anzeigen()
        return None

    def spawn(self) -> None:
        """Neuer Block mit der Breite des obersten, ganz links oder rechts (aus dem Codewort)."""
        top = self.tower[-1]
        left = self.rnd() < 0.5
        self.cur: dict | None = {
            "x": 0 if left else VW - top["w"],
            "w": top["w"],
            "dir": 1 if left else -1,
        }

    def color_of(self, k: int) -> str:
        c = self.cc
        p = [c["p1"], c["p5"], c["p3"], c["p2"], c["p4"], c["p6"]]
        return p[k % len(p)]

    def schritt(self, dt: float) -> None:
        if self.zeit_abgelaufen():
            self.time_up = True
            self._end()
            return
        self.flash_t = max(0.0, self.flash_t - dt)
        self.funken.update(dt)
        for d in self.debris:
            d["vy"] += 900 * dt
            d["y"] += d["vy"] * dt
        self.debris = [d for d in self.debris if d["y"] < VH - self.cam_y + 60]
        self.cam_y += (max(0, (len(self.tower) - 12) * BH) - self.cam_y) * min(1, dt * 4)
        if self.mode == "over":
            self.freeze -= dt
            if self.freeze <= 0:
                self._end()
            return
        cur = self.cur
        cur["x"] += cur["dir"] * speed_at(self.cfg, len(self.tower)) * dt
        if cur["x"] < 0 and cur["dir"] < 0:
            cur["x"], cur["dir"] = 0, 1
        if cur["x"] > VW - cur["w"] and cur["dir"] > 0:
            cur["x"], cur["dir"] = VW - cur["w"], -1

    def drop(self) -> None:
        """Überlappung mit dem obersten Block bleibt, der Rest wird zu Trümmern."""
        if not self.playing or self.mode != "play":
            return
        top, n = self.tower[-1], len(self.tower)
        y = GROUND - n * BH
        x, w = self.cur["x"], self.cur["w"]
        if abs(x - top["x"]) <= PERFECT:
            # Genauer Treffer: exakt auf den Block darunter; drei in Folge machen ihn breiter.
            x = top["x"]
            self.streak += 1
            self.points += PERFECT_POINTS
            self.flash_t = 0.35
            self.funken.burst(x + w / 2, y + BH, self.cc["lamp"], 20, 140)
            ton.play("good", 1 + 0.06 * min(self.streak, 10))
            if self.streak % 3 == 0:
                g = min(PERFECT_GROW, self.cfg["w"] - w)
                x -= g / 2
                w += g
        else:
            self.streak = 0
            lo, hi = max(x, top["x"]), min(x + w, top["x"] + top["w"])
            if hi <= lo:  # ganz daneben
                self.debris.append({"x": x, "y": y, "w": w, "vy": 0.0, "color": self.color_of(n)})
                self.mode, self.freeze, self.cur = "over", 1.3, None
                ton.play("bad")
                self._anzeigen()
                return
            if x < lo:
                self.debris.append(
                    {"x": x, "y": y, "w": lo - x, "vy": 0.0, "color": self.color_of(n)}
                )
            if x + w > hi:
                self.debris.append(
                    {"x": hi, "y": y, "w": x + w - hi, "vy": 0.0, "color": self.color_of(n)}
                )
            x, w = lo, hi - lo
            ton.play("thud", 1 + 0.02 * min(n, 30))
        self.tower.append({"x": x, "w": w})
        self.points += FLOOR_POINTS
        self.spawn()
        self._anzeigen()

    def _anzeigen(self) -> None:
        self.punkte(self.points)
        self.floor_lbl.setText(str(len(self.tower) - 1))
        self.streak_lbl.setText(str(self.streak))

    def _block(self, p: QPainter, x: float, y: float, w: float, color: str, alpha: float) -> None:
        """Block mit Verlauf, heller Oberkante und Fensterreihe."""
        p.setOpacity(alpha)
        grad_rect(p, x, y, w, BH - 2, color, 3)
        rechteck(p, x + 2, y + 1, max(0, w - 4), 2, QColor(255, 255, 255, 115))
        wx = x + 6
        while wx + 5 < x + w - 3:
            rechteck(p, wx, y + BH * 0.35, 5, BH * 0.3, QColor(255, 255, 255, 89))
            wx += 12
        p.setOpacity(1)

    def malen(self, p: QPainter) -> None:
        c = self.cc
        p.save()
        p.translate(0, self.cam_y)
        g = QLinearGradient(0, GROUND, 0, GROUND + 60)  # Wiese
        g.setColorAt(0, shade(c["ok"], 0.1))
        g.setColorAt(1, shade(c["ok"], -0.5))
        rechteck(p, -10, GROUND, VW + 20, 400, QBrush(g))
        for k, b in enumerate(self.tower):
            self._block(p, b["x"], GROUND - (k + 1) * BH, b["w"], self.color_of(k), 1)
        if self.cur:
            n = len(self.tower)
            y, top = GROUND - (n + 1) * BH, self.tower[-1]
            p.setOpacity(0.3)  # Kanten des Blocks darunter als Zielhilfe
            rechteck(p, top["x"], y, 1.5, BH * 2, c["ink"])
            rechteck(p, top["x"] + top["w"] - 1.5, y, 1.5, BH * 2, c["ink"])
            p.setOpacity(1)
            self._block(p, self.cur["x"], y, self.cur["w"], self.color_of(n), 1)
        for d in self.debris:
            self._block(p, d["x"], d["y"], d["w"], d["color"], 0.8)
        self.funken.draw(p)
        p.restore()
        if self.flash_t > 0:
            p.setOpacity(self.flash_t / 0.35)
            banner(p, "Genau!", VW / 2, 60, 18, c)
            p.setOpacity(1)
        if self.mode == "over":
            banner(p, "Daneben!", VW / 2, VH * 0.4, 22, c)

    def zeiger_runter(self, x: float, y: float) -> None:
        self.drop()

    def taste(self, ev: QKeyEvent) -> bool:
        if Qt.Key(ev.key()) in (Qt.Key.Key_Space, Qt.Key.Key_Return, Qt.Key.Key_Enter):
            if not ev.isAutoRepeat():
                self.drop()
            return True
        return False

    def _end(self) -> None:
        if not self.playing:
            return
        floors = len(self.tower) - 1
        self.ende(
            ("Zeit abgelaufen – " if self.time_up else "Turm fertig – ") + f"{self.points} Punkte",
            f"{floors} {'Etage' if floors == 1 else 'Etagen'} gebaut. Deine Ergebniszeile:",
            self.points,
            "Etage",
            floors,
        )
