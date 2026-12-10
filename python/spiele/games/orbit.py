"""Orbitschleuder – die Sonde mit Schwung um die Planeten ins Ziel schießen
(Python-Fassung von src/games/orbit.html)."""

from __future__ import annotations

import math

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QKeyEvent, QPainter, QPainterPath, QPen

from spiele import kern
from spiele.leinwand import (
    EchtzeitFeld,
    Funken,
    banner,
    clamp,
    draw_stars,
    flaeche,
    halo,
    kreis,
    linie,
    make_stars,
    orb,
    polygon,
    schrift,
    score_spec,
    shade,
)
from spiele.rahmen import Spieler
from spiele.ton import ton

# ===== Logik =====
# Die Sonde startet bei LAUNCH mit Richtung aim (0 = nach rechts, negativ = nach oben) und Tempo
# power. Jeder Planet {x, y, r, m} zieht sie mit m / Abstand² an. Gerechnet wird in festen kleinen
# Zeitschritten (DT), damit die Flugbahn für alle gleich ist – auch die Vorschau.
VW, VH, LAUNCH, DT, MAX_T, MARGIN = 400, 500, (36, 250), 1 / 240, 9, 90
MIN_POW, MAX_POW, AIM_SPEED, POW_SPEED, TRY_POINTS = 60, 260, 1.2, 120, [100, 60, 30]
# Stärke → Zahl der Planeten, Zielradius, Länge der Flugvorschau (Sekunden)
LEVELS = {
    1: {"planets": 1, "goal": 24, "preview": 1.4},
    2: {"planets": 2, "goal": 21, "preview": 0.9},
    3: {"planets": 2, "goal": 19, "preview": 0.45},
    4: {"planets": 3, "goal": 17, "preview": 0},
    5: {"planets": 3, "goal": 14, "preview": 0},
}


def simulate(task: dict, aim: float, power: float, up_to: float) -> dict:
    """Flugbahn: Punkte (jeder 4. Schritt) und Ergebnis „hit“, „crash“, „lost“ oder „open“."""
    x, y = float(LAUNCH[0]), float(LAUNCH[1])
    vx, vy = math.cos(aim) * power, math.sin(aim) * power
    pts = [[x, y]]
    planets = [(p["x"], p["y"], p["r"], p["m"]) for p in task["planets"]]
    gx, gy, gr = task["goal"]["x"], task["goal"]["y"], task["goal"]["r"]
    n = min(MAX_T, up_to) / DT
    s = 0
    hypot, sqrt = math.hypot, math.sqrt
    while s < n:
        ax = ay = 0.0
        for px, py, pr, pm in planets:
            dx, dy = px - x, py - y
            d2 = dx * dx + dy * dy
            d = sqrt(d2)
            if d < pr:
                return {"pts": pts, "result": "crash"}
            ax += pm * dx / (d2 * d)
            ay += pm * dy / (d2 * d)
        vx += ax * DT
        vy += ay * DT
        x += vx * DT
        y += vy * DT
        if s % 4 == 0:
            pts.append([x, y])
        if hypot(x - gx, y - gy) < gr:
            pts.append([x, y])
            return {"pts": pts, "result": "hit"}
        if x < -MARGIN or x > VW + MARGIN or y < -MARGIN or y > VH + MARGIN:
            return {"pts": pts, "result": "lost"}
        s += 1
    return {"pts": pts, "result": "open" if up_to < MAX_T else "lost"}


def solvable(task: dict) -> bool:
    """Gibt es überhaupt einen Treffer? Grobe Suche über Richtungen und Stärken."""
    pw = MIN_POW
    while pw <= MAX_POW:
        a = -1.4
        while a <= 1.4:
            if simulate(task, a, pw, MAX_T)["result"] == "hit":
                return True
            a += 0.05
        pw += 20
    return False


def make_task(word: str, level: int, k: int) -> dict:
    """Aufgabe k: Ziel rechts, Planeten dazwischen (einer ungefähr auf der Linie Start–Ziel).
    Jede Aufgabe wird auf Lösbarkeit geprüft, sonst neu gewürfelt."""
    cfg = LEVELS[level]
    rnd = kern.seeded("orbit", word, level, k)
    layout = 0
    while True:
        gx = 330 + rnd() * 40
        goal = {"x": gx, "y": 60 + rnd() * 380, "r": cfg["goal"]}
        planets: list[dict] = []
        tries = 0
        while len(planets) < cfg["planets"] and tries < 500:
            tries += 1
            first = not planets
            f = 0.35 + rnd() * 0.3
            x = LAUNCH[0] + (goal["x"] - LAUNCH[0]) * f if first else 110 + rnd() * 190
            if first:
                y = LAUNCH[1] + (goal["y"] - LAUNCH[1]) * f + (rnd() - 0.5) * 30
            else:
                y = 50 + rnd() * 400
            r = 16 + rnd() * 18
            m = r * r * (180 + rnd() * 120)

            def far(a: tuple[float, float], b: tuple[float, float], d: float) -> bool:
                return math.hypot(a[0] - b[0], a[1] - b[1]) > d

            if (
                far((x, y), LAUNCH, r + 70)
                and far((x, y), (goal["x"], goal["y"]), r + goal["r"] + 35)
                and all(far((x, y), (p["x"], p["y"]), r + p["r"] + 40) for p in planets)
            ):
                planets.append({"x": x, "y": y, "r": r, "m": m})
        task = {"goal": goal, "planets": planets}
        if layout >= 40 or solvable(task):
            return task
        layout += 1


SPEC = score_spec("orbit", "Aufgabe")


# ===== Oberfläche =====
class Feld(EchtzeitFeld):
    VW, VH = VW, VH
    TASTEN = {
        Qt.Key.Key_Up: "up",
        Qt.Key.Key_Down: "down",
        Qt.Key.Key_Left: "less",
        Qt.Key.Key_Right: "more",
    }

    def __init__(self, rahmen) -> None:
        super().__init__(rahmen)
        self.task_lbl = self.wert("Aufgabe")
        self.try_lbl = self.wert("Versuch")
        self.hits_lbl = self.wert("Treffer")
        self.halteknopf("↑", "up", 0)
        self.halteknopf("↓", "down", 1)
        self.halteknopf("−", "less", 2)
        self.halteknopf("+", "more", 3)
        self.tippknopf("Start", self.fire, 4)
        self.funken = Funken()
        self.drag = False

    def beginne(self, spieler: Spieler) -> str | None:
        self.word, self.level = spieler.word, spieler.level
        self.cfg = LEVELS[spieler.level]
        self.k, self.points, self.hits = 1, 0, 0
        self.aim, self.power = -0.2, 150.0
        self.stars = make_stars(kern.seeded("orbit", spieler.word, "sterne"), 70, VW, VH)
        self.note = ""
        self.funken.clear()
        self.new_task()
        self._anzeigen()
        return None

    def new_task(self) -> None:
        self.task = make_task(self.word, self.level, self.k)
        self.try_no = 1
        self.trails: list[list] = []
        self.flight: dict | None = None
        self.mode, self.freeze = "aim", 0.0

    def schritt(self, dt: float) -> None:
        if self.zeit_abgelaufen():
            self.time_up = True
            self._end()
            return
        self.funken.update(dt)
        if self.mode == "aim":
            if "up" in self.held:
                self.aim -= AIM_SPEED * dt
            if "down" in self.held:
                self.aim += AIM_SPEED * dt
            if "less" in self.held:
                self.power -= POW_SPEED * dt
            if "more" in self.held:
                self.power += POW_SPEED * dt
            self.aim = clamp(self.aim, -1.5, 1.5)
            self.power = clamp(self.power, MIN_POW, MAX_POW)
            return
        if self.mode == "fly":
            fl = self.flight
            fl["shown"] = min(len(fl["pts"]), fl["shown"] + dt / (4 * DT))
            if fl["shown"] >= len(fl["pts"]):
                self.finish_try()
            return
        self.freeze -= dt
        if self.freeze <= 0:
            if self.mode == "next":
                self.k += 1
                self.new_task()
            else:
                self.mode = "aim"
            self._anzeigen()

    def fire(self) -> None:
        """Starten: ganze Flugbahn berechnen, dann abspielen."""
        if not self.playing or self.mode != "aim":
            return
        self.flight = {**simulate(self.task, self.aim, self.power, MAX_T), "shown": 1}
        self.mode = "fly"
        ton.play("whoosh")

    def finish_try(self) -> None:
        """Treffer → Punkte und nächste Aufgabe; sonst nächster Versuch (nach dem 3. weiter)."""
        fl, c = self.flight, self.cc
        self.trails.append(fl["pts"])
        lx, ly = fl["pts"][-1]
        res = fl["result"]
        if res == "hit":
            self.funken.burst(lx, ly, c["ok"], 26, 140)
            ton.play("level")
        elif res == "crash":
            self.funken.burst(lx, ly, c["warn"], 20, 120)
            ton.play("boom")
        else:
            ton.play("drop")
        if res == "hit":
            gain = TRY_POINTS[self.try_no - 1]
            self.points += gain
            self.hits += 1
            self.note, self.mode, self.freeze = f"Treffer! +{gain}", "next", 1.4
        elif self.try_no >= 3:
            self.note = (
                "Aufgeschlagen – nächste Aufgabe" if res == "crash" else "Daneben – nächste Aufgabe"
            )
            self.mode, self.freeze = "next", 1.4
        else:
            self.try_no += 1
            self.note = "Aufgeschlagen!" if res == "crash" else "Daneben!"
            self.mode, self.freeze = "wait", 0.9
        self.flight = None
        self._anzeigen()

    def _anzeigen(self) -> None:
        self.punkte(self.points)
        self.task_lbl.setText(str(self.k))
        self.try_lbl.setText(f"{self.try_no}/3")
        self.hits_lbl.setText(str(self.hits))

    def malen(self, p: QPainter) -> None:
        c, t, task = self.cc, self.t, self.task
        draw_stars(p, self.stars, c["ink"], t, 0, 0)
        for i, pl in enumerate(task["planets"]):  # Planeten mit Atmosphäre und Schwerefeld
            col = c["p2"] if i % 2 else c["p5"]
            for k in (1.4, 2.0, 2.6):
                kreis(p, pl["x"], pl["y"], pl["r"] * k, None, QPen(shade(col, 0.2, 0.12), 1))
            halo(p, pl["x"], pl["y"], pl["r"] * 1.7, col, 0.45)
            orb(p, pl["x"], pl["y"], pl["r"], col)
            p.save()  # Wolkenbänder
            rand = QPainterPath()
            rand.addEllipse(QPointF(pl["x"], pl["y"]), pl["r"], pl["r"])
            p.setClipPath(rand, Qt.ClipOperation.IntersectClip)
            for dy in (-0.45, 0, 0.4):
                linie(
                    p,
                    [
                        (pl["x"] - pl["r"], pl["y"] + dy * pl["r"] + math.sin(t + i) * 2),
                        (pl["x"] + pl["r"], pl["y"] + dy * pl["r"] * 0.8),
                    ],
                    shade(col, 0.5, 0.25),
                    pl["r"] * 0.18,
                )
            p.restore()
        g = task["goal"]  # Ziel: leuchtendes Tor
        halo(p, g["x"], g["y"], g["r"] * 1.8, c["ok"], 0.5)
        kreis(p, g["x"], g["y"], g["r"], None, QPen(QColor(c["ok"]), 3))
        pen = QPen(QColor(c["ok"]), 3)
        pen.setDashPattern([4 / 3, 5 / 3])
        pen.setDashOffset(t * 12 / 3)
        kreis(p, g["x"], g["y"], g["r"] * 0.45 * (1 + 0.15 * math.sin(t * 5)), None, pen)
        for tr in self.trails:
            spur = QPen(shade(c["muted"], 0, 0.45), 1.5)
            spur.setDashPattern([2 / 1.5, 4 / 1.5])
            p.setPen(spur)
            weg = QPainterPath(QPointF(*tr[0]))
            for x, y in tr[1:]:
                weg.lineTo(x, y)
            p.drawPath(weg)
        if self.mode == "aim":
            if self.cfg["preview"]:
                pv = simulate(task, self.aim, self.power, self.cfg["preview"])["pts"]
                for i, (x, y) in enumerate(pv):
                    if i % 3 == 0:
                        p.setOpacity(1 - i / len(pv))
                        kreis(p, x, y, 1.8, c["lamp"])
                p.setOpacity(1)
            length = 20 + self.power / MAX_POW * 50
            ex, ey = (
                LAUNCH[0] + math.cos(self.aim) * length,
                LAUNCH[1] + math.sin(self.aim) * length,
            )
            halo(p, ex, ey, 14, c["accent"], 0.4)
            linie(p, [LAUNCH, (ex, ey)], c["accent"], 3)
            flaeche(p, polygon(ex, ey, 6, 3, self.aim), c["accent"])
        if self.flight:
            n = math.floor(self.flight["shown"])
            pts = self.flight["pts"][:n]
            linie(p, [tuple(q) for q in pts], shade(c["lamp"], 0, 0.3), 5)
            linie(p, [tuple(q) for q in pts], c["lamp"], 2)
            x, y = pts[-1]
            halo(p, x, y, 12, c["lamp"], 0.9)
            kreis(p, x, y, 3, "#fff")
        self.funken.draw(p)
        halo(p, LAUNCH[0], LAUNCH[1], 16, c["accent"], 0.5)  # Startplatz
        orb(p, LAUNCH[0], LAUNCH[1], 8, "#c8ccff")
        schrift(p, 12, 600)
        p.setPen(QColor(c["muted"]))
        prozent = kern.js_round(100 * (self.power - MIN_POW) / (MAX_POW - MIN_POW))
        p.drawText(QPointF(10, VH - 12), f"Stärke {prozent} %")
        if self.mode in ("wait", "next"):
            banner(p, self.note, VW / 2, 40, 17, c)

    def _ziel_aus(self, x: float, y: float) -> None:
        """Wie bei einer Schleuder: Richtung vom Finger zum Startplatz, Stärke = Ziehweite."""
        dx, dy = LAUNCH[0] - x, LAUNCH[1] - y
        d = math.hypot(dx, dy)
        if d < 8:
            return
        self.aim = clamp(math.atan2(dy, dx), -1.5, 1.5)
        self.power = clamp(MIN_POW + d / 140 * (MAX_POW - MIN_POW), MIN_POW, MAX_POW)

    def zeiger_runter(self, x: float, y: float) -> None:
        if not self.playing or self.mode != "aim":
            return
        self.drag = True
        self._ziel_aus(x, y)

    def zeiger_bewegt(self, x: float, y: float, gedrueckt: bool) -> None:
        if self.drag and gedrueckt:
            self._ziel_aus(x, y)

    def zeiger_hoch(self, x: float, y: float) -> None:
        if self.drag:
            self.drag = False
            self.fire()

    def taste(self, ev: QKeyEvent) -> bool:
        if Qt.Key(ev.key()) == Qt.Key.Key_Space:
            if not ev.isAutoRepeat():
                self.fire()
            return True
        return False

    def _end(self) -> None:
        if not self.playing:
            return
        k = self.k
        self.ende(
            ("Zeit abgelaufen – " if self.time_up else "Spiel vorbei – ") + f"{self.points} Punkte",
            f"{self.hits} Treffer in {k} {'Aufgabe' if k == 1 else 'Aufgaben'}. "
            "Deine Ergebniszeile:",
            self.points,
            "Aufgabe",
            k,
            delay=800,
        )
