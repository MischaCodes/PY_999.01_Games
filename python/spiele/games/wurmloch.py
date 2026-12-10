"""Wurmlochflug – durch einen Tunnel fliegen, Sonden abschießen, Minen und Sperren ausweichen
(Python-Fassung von src/games/wurmloch.html)."""

from __future__ import annotations

import math
from collections.abc import Callable

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QBrush, QColor, QLinearGradient, QPainter, QPen

from spiele import kern
from spiele.leinwand import (
    EchtzeitFeld,
    banner,
    flaeche,
    halo,
    kreis,
    linie,
    orb,
    polygon,
    score_spec,
    shade,
    text_mitte,
)
from spiele.rahmen import Spieler
from spiele.ton import ton

# ===== Logik =====
# Räumliches Modell: Der Tunnel ist eine Röhre mit Radius 1 entlang der Tiefe z. Die Kamera sitzt
# bei z = 0 und blickt in die Röhre; Dinge in der Tiefe z erscheinen um den Faktor 1/z kleiner
# und näher an der Bildmitte (Zentralprojektion, siehe proj()). Das Schiff fliegt in der Ebene
# SHIP_Z und bewegt sich nur quer. Statt dass das Schiff vorwärts fliegt, kommen alle Dinge mit
# dem Flugtempo auf die Kamera zu (z nimmt ab).
VW, VH, CX, CY, F = 400, 400, 200, 200, 230  # Spielfeld, Bildmitte, Brennweite
SHIP_Z, FAR, RING_GAP = 1.6, 28, 1.5  # Ebene des Schiffs, Sichtweite, Abstand der Ringe
SHIP_MAX, SHIP_SPEED = 0.78, 1.8  # größter Abstand zur Tunnelmitte, Quertempo
SHOT_SPEED, SHOT_COOLDOWN = 45, 0.22  # eigene Schüsse fliegen in die Tiefe
HIT_R, MINE_R = 0.22, 0.3  # Trefferradius für Schüsse, Zusammenstoß mit Minen
SAFE_TIME = 1.2  # Unverwundbarkeit nach einem Zusammenstoß (s)
TARGET_POINTS, MINE_POINTS, SECTION_BONUS = 100, 50, 200
# Spielstärke → Flugtempo, Sekunden zwischen zwei Dingen, Anteil der Sperren und Minen,
# wie weit eine Sperre in den Tunnel ragt (kleiner = mehr gesperrt)
LEVELS = {
    1: {"speed": 8, "every": 1.15, "wall": 0.2, "mine": 0.15, "open": 0.25},
    2: {"speed": 9.5, "every": 1.0, "wall": 0.25, "mine": 0.2, "open": 0.15},
    3: {"speed": 11, "every": 0.9, "wall": 0.3, "mine": 0.25, "open": 0.05},
    4: {"speed": 12.5, "every": 0.8, "wall": 0.35, "mine": 0.3, "open": -0.05},
    5: {"speed": 14, "every": 0.7, "wall": 0.4, "mine": 0.35, "open": -0.15},
}


def section_speed(s: int) -> float:
    """Je Abschnitt 8 % schneller und dichter."""
    return 1 + 0.08 * (s - 1)


def section_count(s: int) -> int:
    """Zahl der Dinge in einem Abschnitt."""
    return 18 + 4 * s


def blocked(wall: dict, x: float, y: float) -> bool:
    """Eine Sperre belegt alle Punkte p mit p · n > d, n = (cos a, sin a).
    d < 0 heißt: mehr als die Hälfte des Tunnels ist gesperrt."""
    return x * math.cos(wall["a"]) + y * math.sin(wall["a"]) > wall["d"]


def spawn_thing(
    rnd: Callable[[], float], cfg: dict, section: int, last_wall: float
) -> tuple[float, dict]:
    """Nächstes Ding in der Ferne. Sperren nicht dichter als 0,9 s hintereinander, sonst wird es
    eine Sonde. Liefert die Wartezeit bis zum nächsten und das Ding."""
    spawn_in = cfg["every"] / section_speed(section) * (0.7 + rnd() * 0.6)
    x = rnd()
    kind = "wall" if x < cfg["wall"] else "mine" if x < cfg["wall"] + cfg["mine"] else "target"
    if kind == "wall" and last_wall < 0.9:
        kind = "target"
    ang = rnd() * 2 * math.pi
    rad = math.sqrt(rnd()) * 0.7
    a = rnd() * 2 * math.pi
    d = cfg["open"] + (rnd() - 0.5) * 0.2
    return spawn_in, {
        "kind": kind,
        "x": math.cos(ang) * rad,
        "y": math.sin(ang) * rad,
        "z": FAR,
        "pz": FAR,
        "a": a,
        "d": d,
        "spin": 0.0,
    }


SPEC = score_spec("wurmloch", "Abschnitt")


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
        self.lives_lbl = self.wert("Schild", "3")
        self.wave_lbl = self.wert("Abschnitt", "1")
        self.halteknopf("↑", "up", 0)
        self.halteknopf("←", "left", 1)
        self.halteknopf("↓", "down", 2)
        self.halteknopf("→", "right", 3)
        self.halteknopf("Feuer", "fire", 4)

    def beginne(self, spieler: Spieler) -> str | None:
        self.word, self.strength = spieler.word, spieler.level
        self.cfg = LEVELS[spieler.level]
        self.section, self.points, self.lives = 1, 0, 3
        self.flown, self.cool, self.safe = 0.0, 0.0, 0.0
        self.ship = [0.0, 0.0]
        self.target: list[float] | None = None
        self.new_section()
        self._anzeigen()
        return None

    def new_section(self) -> None:
        """Eigene Zufallsquelle, Zahl der Dinge festlegen, kurze Pause mit Hinweis."""
        self.rnd = kern.seeded("wurmloch", self.word, self.strength, self.section)
        self.things: list[dict] = []
        self.shots: list[dict] = []
        self.pops: list[dict] = []
        self.to_spawn, self.spawn_in, self.last_wall = section_count(self.section), 0.8, 9.0
        self.mode, self.freeze = "ready", 1.4

    def proj(self, x: float, y: float, z: float) -> tuple[float, float]:
        """Zentralprojektion mit sanfter, langsam pendelnder Krümmung (nur Bild)."""
        t = self.t
        bx = z * z * 0.0035 * math.sin(t * 0.4)
        by = z * z * 0.0025 * math.sin(t * 0.31 + 1)
        return CX + F * (x + bx) / z, CY + F * (y + by) / z

    def schritt(self, dt: float) -> None:
        if self.zeit_abgelaufen():
            self.time_up = True
            self._end()
            return
        self.update_spiel(dt)
        self._anzeigen()

    def update_spiel(self, dt: float) -> None:
        for p in self.pops:
            p["t"] -= dt
        self.pops = [p for p in self.pops if p["t"] > 0]
        speed = self.cfg["speed"] * section_speed(self.section)
        self.flown += speed * dt * (1 if self.mode == "play" else 0.3)  # Pausen: Tunnel gleitet
        if self.mode != "play":
            self.freeze -= dt
            if self.freeze <= 0:
                self.after_freeze()
            return
        self.steer(dt)
        self.spawn(dt)
        for o in self.things:
            o["pz"] = o["z"]
            o["z"] -= speed * dt
            o["spin"] += dt * 2
        for s in self.shots:
            s["pz"] = s["z"]
            s["z"] += SHOT_SPEED * dt
        self.shoot()
        self.pass_ship()
        self.things = [o for o in self.things if o["z"] > 0.7]
        self.shots = [s for s in self.shots if s["z"] < FAR]
        if self.mode == "play" and not self.to_spawn and not self.things:
            self.points += SECTION_BONUS * self.section
            self.mode, self.freeze = "clear", 1.6
            ton.play("level")

    def after_freeze(self) -> None:
        if self.mode == "ready":
            self.mode = "play"
        elif self.mode == "clear":
            self.section += 1
            self.new_section()
        elif self.mode == "dead":
            self._end()

    def steer(self, dt: float) -> None:
        """Tasten/Knöpfe direkt, beim Ziehen auf den Finger zu; nie aus dem Tunnel.
        Geschossen wird mit der Feuer-Taste oder solange der Finger liegt."""
        dx = ("right" in self.held) - ("left" in self.held)
        dy = ("down" in self.held) - ("up" in self.held)
        ship = self.ship
        if self.target and not dx and not dy:
            ex, ey = self.target[0] - ship[0], self.target[1] - ship[1]
            n = math.hypot(ex, ey)
            if n > 0.02:
                k = min(1, n / (SHIP_SPEED * dt))
                dx, dy = ex / n * k, ey / n * k
        ship[0] += dx * SHIP_SPEED * dt
        ship[1] += dy * SHIP_SPEED * dt
        r = math.hypot(ship[0], ship[1])
        if r > SHIP_MAX:
            ship[0] *= SHIP_MAX / r
            ship[1] *= SHIP_MAX / r
        self.safe = max(0.0, self.safe - dt)
        self.cool -= dt
        if ("fire" in self.held or self.target) and self.cool <= 0:
            self.shots.append({"x": ship[0], "y": ship[1], "z": SHIP_Z, "pz": SHIP_Z})
            self.cool = SHOT_COOLDOWN
            ton.play("shoot", 1.6)

    def spawn(self, dt: float) -> None:
        self.last_wall += dt
        if not self.to_spawn:
            return
        self.spawn_in -= dt
        if self.spawn_in > 0:
            return
        self.to_spawn -= 1
        self.spawn_in, o = spawn_thing(self.rnd, self.cfg, self.section, self.last_wall)
        if o["kind"] == "wall":
            self.last_wall = 0
        self.things.append(o)

    def shoot(self) -> None:
        """Treffer: Schuss und Ding haben in diesem Bild die Tiefen getauscht und liegen quer nah
        genug beieinander. Sperren halten Schüsse nicht auf."""
        bleiben = []
        for s in self.shots:
            hit = next(
                (
                    o
                    for o in self.things
                    if o["kind"] != "wall"
                    and (s["pz"] - o["pz"]) * (s["z"] - o["z"]) <= 0
                    and math.hypot(s["x"] - o["x"], s["y"] - o["y"]) < HIT_R
                ),
                None,
            )
            if not hit:
                bleiben.append(s)
                continue
            self.things.remove(hit)
            if hit["kind"] == "mine":
                n = MINE_POINTS
            else:
                n = TARGET_POINTS + kern.js_round(50 * hit["z"] / FAR)
            self.points += n
            self.pops.append(
                {
                    "x": hit["x"],
                    "y": hit["y"],
                    "z": hit["z"],
                    "text": f"+{n}",
                    "t": 0.7,
                    "kind": hit["kind"],
                }
            )
            ton.play("hit" if hit["kind"] == "mine" else "coin")
        self.shots = bleiben

    def pass_ship(self) -> None:
        """Dinge, die gerade die Ebene des Schiffs passieren: Mine nah dran oder Schiff im
        gesperrten Teil → Zusammenstoß."""
        sx, sy = self.ship
        for o in self.things:
            if not (o["pz"] > SHIP_Z >= o["z"]) or self.safe > 0:
                continue
            if o["kind"] == "mine":
                crash = math.hypot(o["x"] - sx, o["y"] - sy) < MINE_R
            else:
                crash = o["kind"] == "wall" and blocked(o, sx, sy)
            if not crash:
                continue
            self.lives -= 1
            self.safe = SAFE_TIME
            ton.play("boom")
            self.blitz()
            if o["kind"] == "mine":
                o["z"] = 0  # Mine ist verbraucht
            if not self.lives:
                self.mode, self.freeze = "dead", 1.6
                return

    def _anzeigen(self) -> None:
        self.punkte(self.points)
        self.lives_lbl.setText(str(self.lives))
        self.wave_lbl.setText(str(self.section))

    # ----- Zeichnen -----
    def malen(self, p: QPainter) -> None:
        c, t = self.cc, self.t
        self._tunnel(p)
        for o in sorted(self.things, key=lambda o: -o["z"]):
            self._ding(p, o)
        for s in self.shots:
            x, y = self.proj(s["x"], s["y"], s["z"])
            r = max(1.2, 9 / s["z"])
            p.setOpacity(1 - s["z"] / FAR)
            halo(p, x, y, r * 3, c["ok"], 0.8)
            kreis(p, x, y, r * 0.7, "#fff")
        p.setOpacity(1)
        for pop in self.pops:
            x, y = self.proj(pop["x"], pop["y"], pop["z"])
            col = c["bad"] if pop["kind"] == "mine" else c["lamp"]
            if pop["t"] > 0.45:  # Lichtblitz beim Treffer
                halo(p, x, y, (0.7 - pop["t"]) * 160, col, (pop["t"] - 0.45) * 3)
            p.setOpacity(min(1, pop["t"] * 2))
            text_mitte(p, pop["text"], x, y - (0.7 - pop["t"]) * 30, 15, col, 800)
        p.setOpacity(1)
        if self.safe <= 0 or math.floor(t * 10) % 2:
            self._schiff(p)
        msg = {
            "ready": f"Abschnitt {self.section}",
            "clear": "Abschnitt geschafft!",
            "dead": "Schild verbraucht",
        }.get(self.mode)
        if msg:
            banner(p, msg, CX, CY - 120, 18, c)

    def _tunnel(self, p: QPainter) -> None:
        """Ringe im Abstand RING_GAP kommen mit dem Flug näher (vorn kräftiger), dazu 8 Längslinien.
        Hinten leuchtet das Ende des Wurmlochs; die Ringe wechseln zwischen zwei Farben."""
        c = self.cc
        ex, ey = self.proj(0, 0, FAR)
        halo(p, ex, ey, 90, c["p5"], 0.55)
        halo(p, ex, ey, 30, "#ffffff", 0.7)
        off = math.fmod(self.flown, RING_GAP)
        z = RING_GAP - off
        while z < FAR:
            if z > 0.9:
                ring = kern.js_round((self.flown + z) / RING_GAP)
                col = c["accent"] if ring % 2 else c["p5"]
                p.setOpacity(0.9 * (1 - z / FAR))
                pts = [
                    self.proj(math.cos(a), math.sin(a), z)
                    for a in (i / 32 * 2 * math.pi for i in range(33))
                ]
                linie(p, pts, shade(col, 0, 0.35), min(4, 6 / z) + 3)  # Leuchten
                linie(p, pts, col, min(4, 6 / z))
            z += RING_GAP
        p.setOpacity(0.3)
        for k in range(8):
            a = k / 8 * 2 * math.pi
            pts = [self.proj(math.cos(a), math.sin(a), zz) for zz in range(1, FAR + 1)]
            linie(p, pts, c["accent"], 1)
        p.setOpacity(1)

    def _ding(self, p: QPainter, o: dict) -> None:
        """Ein Ding in seiner Tiefe; Größe ∝ 1/z, in der Ferne blasser."""
        c, t = self.cc, self.t
        alpha = min(1, 1.3 * (1 - o["z"] / FAR))
        p.setOpacity(alpha)
        if o["kind"] == "wall":
            # Gesperrter Teil der Kreisscheibe, abgeschlossen durch die Wandkante
            pts = []
            for i in range(65):
                a = i / 64 * 2 * math.pi
                px, py = math.cos(a), math.sin(a)
                if blocked(o, px, py):
                    pts.append(self.proj(px, py, o["z"]))
            if len(pts) >= 2:
                p.setOpacity(alpha * 0.5)
                flaeche(p, pts, c["p5"])
                p.setOpacity(alpha)
                linie(p, pts, shade(c["p5"], 0, 0.4), 6, zu=True)
                linie(p, pts, shade(c["p5"], 0.4), 2, zu=True)
        else:
            x, y = self.proj(o["x"], o["y"], o["z"])
            r = F * 0.13 / o["z"]
            if o["kind"] == "target":
                halo(p, x, y, r * 2.2, c["lamp"], 0.6)
                g = QLinearGradient(x - r, y - r, x + r, y + r)
                g.setColorAt(0, QColor("#fffbe0"))
                g.setColorAt(1, QColor(c["lamp"]))
                flaeche(p, polygon(x, y, r, 4, o["spin"]), QBrush(g))
            else:
                halo(p, x, y, r * 1.8, c["bad"], 0.35 + 0.2 * math.sin(t * 8))
                orb(p, x, y, r * 0.7, c["bad"])
                pen = QPen(QColor(c["bad"]), max(1, r * 0.25))
                p.setPen(pen)
                for k in range(8):  # Stacheln
                    a = o["spin"] + k * math.pi / 4
                    p.drawLine(
                        QPointF(x + math.cos(a) * r * 0.7, y + math.sin(a) * r * 0.7),
                        QPointF(x + math.cos(a) * r * 1.15, y + math.sin(a) * r * 1.15),
                    )
        p.setOpacity(1)

    def _schiff(self, p: QPainter) -> None:
        """Schiff (von hinten) in der Ebene SHIP_Z, dazu das Zielkreuz in der Tiefe."""
        c, t = self.cc, self.t
        x, y = self.proj(self.ship[0], self.ship[1], SHIP_Z)
        ax, ay = self.proj(self.ship[0], self.ship[1], 9)
        halo(p, ax, ay, 12, c["lamp"], 0.3)
        kreis(p, ax, ay, 6, None, QPen(QColor(c["lamp"]), 1.5))
        linie(p, [(ax - 10, ay), (ax - 3, ay)], c["lamp"], 1.5)
        linie(p, [(ax + 3, ay), (ax + 10, ay)], c["lamp"], 1.5)
        halo(p, x, y + 4, 14 + 2 * math.sin(t * 30), c["accent"], 0.9)  # Triebwerk
        g = QLinearGradient(x - 22, 0, x + 22, 0)
        g.setColorAt(0, QColor("#5a5f99"))
        g.setColorAt(0.5, QColor("#f0f2ff"))
        g.setColorAt(1, QColor("#5a5f99"))
        flaeche(p, [(x, y - 9), (x + 22, y + 8), (x, y + 3), (x - 22, y + 8)], QBrush(g))
        kreis(p, x, y + 4, 2 + math.sin(t * 30), "#fff")
        p.setOpacity(1 if math.floor(t * 3) % 2 else 0.3)  # Positionslichter
        kreis(p, x - 21, y + 7.5, 1.6, c["bad"])
        kreis(p, x + 21, y + 7.5, 1.6, c["ok"])
        p.setOpacity(1)

    # ----- Eingaben -----
    @staticmethod
    def _im_tunnel(x: float, y: float) -> list[float]:
        """Bildpunkt zurückgerechnet auf die Ebene des Schiffs."""
        return [(x - CX) * SHIP_Z / F, (y - CY) * SHIP_Z / F]

    def zeiger_runter(self, x: float, y: float) -> None:
        if self.playing:
            self.target = self._im_tunnel(x, y)

    def zeiger_bewegt(self, x: float, y: float, gedrueckt: bool) -> None:
        if self.target:
            self.target = self._im_tunnel(x, y)

    def zeiger_hoch(self, x: float, y: float) -> None:
        self.target = None

    def _end(self) -> None:
        if not self.playing:
            return
        self.ende(
            ("Zeit abgelaufen – " if self.time_up else "Spiel vorbei – ") + f"{self.points} Punkte",
            f"Bis Abschnitt {self.section} gekommen. Deine Ergebniszeile:",
            self.points,
            "Abschnitt",
            self.section,
            delay=1200,
        )
