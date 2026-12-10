"""Nebellabyrinth – mit der Laterne durch den Nebel, Schlüssel holen, zum Tor
(Python-Fassung von src/games/nebellabyrinth.html)."""

from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QBrush,
    QColor,
    QImage,
    QKeyEvent,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QRadialGradient,
)

from spiele import kern
from spiele.leinwand import (
    EchtzeitFeld,
    Funken,
    banner,
    halo,
    kreis,
    orb,
    rechteck,
    score_spec,
    shade,
    text_mitte,
)
from spiele.rahmen import Spieler
from spiele.ton import ton

# ===== Logik =====
VW, WALK, GHOST_SPEED, SAFE_TIME = 400, 6, 2.4, 1.5
KEY_POINTS, EXIT_POINTS, SEC_POINTS = 50, 200, 5
# Richtungen 0 oben, 1 rechts, 2 unten, 3 links: Versatz und Bit in der Wandmaske (gesetzt = offen)
DIRS = [(0, -1), (1, 0), (0, 1), (-1, 0)]
# Stärke → Grundgröße, Schlüssel, Lichtradius (Felder), Irrlichter. Ab Labyrinth 3 je zwei
# Felder größer (höchstens 19).
LEVELS = {
    1: {"n": 9, "keys": 1, "light": 3.2, "ghosts": 0},
    2: {"n": 11, "keys": 2, "light": 3, "ghosts": 1},
    3: {"n": 11, "keys": 2, "light": 2.6, "ghosts": 1},
    4: {"n": 13, "keys": 3, "light": 2.4, "ghosts": 2},
    5: {"n": 15, "keys": 3, "light": 2.2, "ghosts": 2},
}


def size_of(level: int, rnd_: int) -> int:
    return min(19, LEVELS[level]["n"] + 2 * max(0, (rnd_ - 1) // 2))


def round_time(n: int) -> int:
    """Rundenzeit in Sekunden: wächst mit der Fläche."""
    return kern.js_round(40 + n * n * 0.28)


def distances(open_: list[int], n: int, s: int) -> list[int]:
    """Schrittzahl von Feld s zu jedem Feld (Breitensuche)."""
    d = [-1] * (n * n)
    q = [s]
    d[s] = 0
    while q:
        i = q.pop(0)
        c, r = i % n, i // n
        for k in range(4):
            if not open_[i] & (1 << k):
                continue
            j = (r + DIRS[k][1]) * n + c + DIRS[k][0]
            if d[j] < 0:
                d[j] = d[i] + 1
                q.append(j)
    return d


def make_maze(word: str, level: int, runde: int) -> dict:
    """Labyrinth (Tiefensuche mit Rückweg): open[i] = Bitmaske der offenen Seiten von Feld i.
    Eingang links oben, Tor auf dem entferntesten Feld, Schlüssel auf weit entfernten Sackgassen."""
    n = size_of(level, runde)
    rnd = kern.seeded("nebellabyrinth", word, level, runde)
    open_ = [0] * (n * n)
    seen = [False] * (n * n)
    stack = [0]
    seen[0] = True
    while stack:
        i = stack[-1]
        c, r = i % n, i // n
        nxt = [
            d
            for d in range(4)
            if 0 <= c + DIRS[d][0] < n
            and 0 <= r + DIRS[d][1] < n
            and not seen[(r + DIRS[d][1]) * n + c + DIRS[d][0]]
        ]
        if not nxt:
            stack.pop()
            continue
        d = nxt[kern.rand_int(rnd, len(nxt))]
        j = (r + DIRS[d][1]) * n + c + DIRS[d][0]
        open_[i] |= 1 << d
        open_[j] |= 1 << ((d + 2) % 4)
        seen[j] = True
        stack.append(j)
    # ein paar zusätzliche Durchbrüche, damit es Rundwege gibt
    for _ in range(n):
        i = kern.rand_int(rnd, n * n)
        d = kern.rand_int(rnd, 4)
        c, r = i % n, i // n
        cc, rr = c + DIRS[d][0], r + DIRS[d][1]
        if 0 <= cc < n and 0 <= rr < n:
            open_[i] |= 1 << d
            open_[rr * n + cc] |= 1 << ((d + 2) % 4)
    dist = distances(open_, n, 0)
    exit_ = dist.index(max(dist))
    far = [i for i in range(n * n) if i != exit_ and dist[i] >= n]
    ends = [i for i in far if sum(1 for d in range(4) if open_[i] & (1 << d)) == 1]
    keys = LEVELS[level]["keys"]
    pool = kern.shuffle(ends if len(ends) >= keys else far, rnd)
    return {"n": n, "open": open_, "exit": exit_, "keys": pool[:keys]}


SPEC = score_spec("nebellabyrinth", "Labyrinth")
HOLD_DIR = {"up": 0, "right": 1, "down": 2, "left": 3}


# ===== Oberfläche =====
class Feld(EchtzeitFeld):
    VW, VH = VW, VW
    TASTEN = {
        Qt.Key.Key_Up: "up",
        Qt.Key.Key_Right: "right",
        Qt.Key.Key_Down: "down",
        Qt.Key.Key_Left: "left",
        Qt.Key.Key_W: "up",
        Qt.Key.Key_D: "right",
        Qt.Key.Key_S: "down",
        Qt.Key.Key_A: "left",
    }

    def __init__(self, rahmen) -> None:
        super().__init__(rahmen)
        self.wave_lbl = self.wert("Labyrinth")
        self.keys_lbl = self.wert("Schlüssel")
        self.round_lbl = self.wert("Runde")
        self.halteknopf("↑", "up", 1, 0)
        self.halteknopf("←", "left", 0, 1)
        self.halteknopf("↓", "down", 1, 1)
        self.halteknopf("→", "right", 2, 1)
        self.funken = Funken()
        self.swipe: tuple[float, float] | None = None

    def beginne(self, spieler: Spieler) -> str | None:
        self.word, self.level = spieler.word, spieler.level
        self.cfg = LEVELS[spieler.level]
        self.round, self.points = 1, 0
        self.new_round()
        self._anzeigen()
        return None

    def new_round(self) -> None:
        """Figuren aufstellen (Irrlichter weit weg vom Eingang), Rundenzeit setzen."""
        self.M = M = make_maze(self.word, self.level, self.round)
        self.rnd = kern.seeded("nebellabyrinth", self.word, self.level, self.round, "irrlichter")
        self.keys_left = M["keys"][:]
        self.seen: dict[int, None] = {0: None}
        self.pops: list[dict] = []
        self.funken.clear()
        self.hero = {"i": 0, "j": -1, "k": 0.0, "d": 1}
        self.run, self.safe = -1, 0.0
        dist = distances(M["open"], M["n"], 0)
        far = kern.shuffle([i for i in range(len(dist)) if dist[i] > M["n"]], self.rnd)
        anzahl = self.cfg["ghosts"] + (1 if self.round > 3 else 0)
        self.ghosts = [{"i": i, "j": -1, "k": 0.0, "d": -1} for i in far[:anzahl]]
        self.round_left = float(round_time(M["n"]))
        self.mode, self.freeze = "ready", 1.3

    def cell_xy(self, i: int) -> tuple[int, int]:
        return i % self.M["n"], i // self.M["n"]

    def can_go(self, i: int, d: int) -> bool:
        return d >= 0 and bool(self.M["open"][i] & (1 << d))

    def step_to(self, i: int, d: int) -> int:
        return i + DIRS[d][0] + DIRS[d][1] * self.M["n"]

    def pos_of(self, f: dict) -> tuple[float, float]:
        """Ort einer Figur in Feldern (während des Gehens zwischen zwei Feldern)."""
        c, r = self.cell_xy(f["i"])
        if f["j"] < 0:
            return c, r
        c2, r2 = self.cell_xy(f["j"])
        return c + (c2 - c) * f["k"], r + (r2 - r) * f["k"]

    def schritt(self, dt: float) -> None:
        if self.zeit_abgelaufen():
            self.time_up = True
            self._end()
            return
        self.funken.update(dt)
        for pp in self.pops:
            pp["t"] -= dt
        self.pops = [pp for pp in self.pops if pp["t"] > 0]
        if self.mode != "play":
            self.freeze -= dt
            if self.freeze > 0:
                return
            if self.mode in ("ready", "caught"):
                self.mode = "play"
            elif self.mode == "exit":
                self.round += 1
                self.new_round()
            elif self.mode == "over":
                self._end()
                return
            self._anzeigen()
            return
        before = math.ceil(self.round_left)
        self.round_left -= dt
        if math.ceil(self.round_left) != before and 0 < self.round_left <= 10:
            ton.play("tick")
        if self.round_left <= 0:
            self.round_left = 0
            ton.play("lose")
            self.mode, self.freeze = "over", 1.6
            self._anzeigen()
            return
        self.safe = max(0.0, self.safe - dt)
        self.walk_hero(dt)
        for g in self.ghosts:
            self.walk_ghost(g, dt)
        if self.safe <= 0 and self.mode == "play":
            x, y = self.pos_of(self.hero)
            for g in self.ghosts:
                a, b = self.pos_of(g)
                if math.hypot(a - x, b - y) < 0.55:
                    self.caught()
                    break
        self._anzeigen()

    def wanted(self) -> int:
        """Gehaltene Taste/Knopf, sonst die Laufrichtung nach einem Wischer."""
        for name, d in HOLD_DIR.items():
            if name in self.held:
                self.run = -1
                return d
        return self.run

    def walk_hero(self, dt: float) -> None:
        """Von Feld zu Feld gehen; nach einem Wischer bis Wand oder Abzweigung."""
        hero = self.hero
        left = WALK * dt
        while left > 0:
            if hero["j"] < 0:
                d = self.wanted()
                if not self.can_go(hero["i"], d):
                    if d == self.run:
                        self.run = -1
                    return
                hero["j"], hero["d"], hero["k"] = self.step_to(hero["i"], d), d, 0.0
            s = min(left, 1 - hero["k"])
            hero["k"] += s
            left -= s
            if hero["k"] >= 1:
                hero["i"], hero["j"], hero["k"] = hero["j"], -1, 0.0
                self.arrive()
                if self.mode != "play":
                    return

    def _mitte(self, i: int) -> tuple[float, float]:
        cs = VW / self.M["n"]
        c, r = self.cell_xy(i)
        return (c + 0.5) * cs, (r + 0.5) * cs

    def arrive(self) -> None:
        """Feld erreicht: merken, Schlüssel aufheben, am offenen Tor die Runde beenden."""
        hero = self.hero
        self.seen[hero["i"]] = None
        ton.play("tick", 0.4)
        if hero["i"] in self.keys_left:
            self.keys_left.remove(hero["i"])
            self.points += KEY_POINTS
            self.funken.burst(*self._mitte(hero["i"]), self.cc["lamp"], 18, 90)
            self.pops.append({"i": hero["i"], "text": f"+{KEY_POINTS}", "t": 0.9})
            ton.play("coin" if self.keys_left else "level")
        if hero["i"] == self.M["exit"] and not self.keys_left:
            gain = EXIT_POINTS + SEC_POINTS * math.ceil(self.round_left)
            self.points += gain
            self.pops.append({"i": hero["i"], "text": f"+{gain}", "t": 1.4})
            self.funken.burst(*self._mitte(hero["i"]), self.cc["ok"], 30, 140)
            ton.play("win")
            self.mode, self.freeze = "exit", 1.6
            return
        if self.run >= 0:
            wege = [d for d in range(4) if self.can_go(hero["i"], d) and d != (self.run + 2) % 4]
            if len(wege) > 1:
                self.run = -1

    def walk_ghost(self, g: dict, dt: float) -> None:
        """Zufällig weiter, nicht umkehren außer in Sackgassen (eigene Zufallsquelle)."""
        left = GHOST_SPEED * (1 + 0.04 * (self.round - 1)) * dt
        while left > 0:
            if g["j"] < 0:
                opts = [d for d in range(4) if self.can_go(g["i"], d) and d != (g["d"] + 2) % 4]
                if not opts:
                    opts = [d for d in range(4) if self.can_go(g["i"], d)]
                g["d"] = opts[kern.rand_int(self.rnd, len(opts))]
                g["j"], g["k"] = self.step_to(g["i"], g["d"]), 0.0
            s = min(left, 1 - g["k"])
            g["k"] += s
            left -= s
            if g["k"] >= 1:
                g["i"], g["j"], g["k"] = g["j"], -1, 0.0

    def caught(self) -> None:
        """Von einem Irrlicht berührt: zurück zum Eingang, kurz geschützt."""
        x, y = self.pos_of(self.hero)
        cs = VW / self.M["n"]
        self.funken.burst((x + 0.5) * cs, (y + 0.5) * cs, self.cc["p5"], 22, 120)
        ton.play("bad")
        ton.play("whoosh", 0.6)
        self.blitz()
        self.hero = {"i": 0, "j": -1, "k": 0.0, "d": 1}
        self.run, self.safe = -1, SAFE_TIME
        self.mode, self.freeze = "caught", 0.8

    def _anzeigen(self) -> None:
        c = self.c
        self.punkte(self.points)
        self.wave_lbl.setText(str(self.round))
        n = len(self.M["keys"])
        self.keys_lbl.setText(f"{n - len(self.keys_left)}/{n}")
        stil = "font-size: 20px; font-weight: 700;"
        self.keys_lbl.setStyleSheet(stil + (f"color: {c['ok']};" if not self.keys_left else ""))
        self.round_lbl.setText(kern.fmt_sec(math.ceil(self.round_left)))
        self.round_lbl.setStyleSheet(
            stil + (f"color: {c['bad']};" if self.round_left <= 10 else "")
        )

    # -- Zeichnen ------------------------------------------------------------------------------
    def malen(self, p: QPainter) -> None:
        c, M, t = self.cc, self.M, self.t
        n = M["n"]
        cs = VW / n
        hx, hy = self.pos_of(self.hero)
        cx, cy = (hx + 0.5) * cs, (hy + 0.5) * cs
        for i in range(n * n):  # Boden: Steinplatten im Schachbrett
            col, row = self.cell_xy(i)
            rechteck(
                p,
                col * cs,
                row * cs,
                cs + 0.3,
                cs + 0.3,
                "#3a3f4e" if (col + row) % 2 else "#343847",
            )
        self._tor(p, cs)
        for k in self.keys_left:
            self._schluessel(p, k, cs)
        weg = QPainterPath()  # Mauern: dunkler Schatten, darüber helle Steinkante
        for i in range(n * n):
            col, row = self.cell_xy(i)
            x, y = col * cs, row * cs
            if not self.can_go(i, 0):
                weg.moveTo(x, y)
                weg.lineTo(x + cs, y)
            if not self.can_go(i, 3):
                weg.moveTo(x, y)
                weg.lineTo(x, y + cs)
            if row == n - 1 and not self.can_go(i, 2):
                weg.moveTo(x, y + cs)
                weg.lineTo(x + cs, y + cs)
            if col == n - 1 and not self.can_go(i, 1):
                weg.moveTo(x + cs, y)
                weg.lineTo(x + cs, y + cs)
        for dx, dy, farbe_, breite in (
            (0, 0, QColor("#151824"), cs * 0.3),
            (0, 0, QColor("#8a8fa8"), cs * 0.16),
            (-cs * 0.025, -cs * 0.03, QColor(220, 225, 255, 89), cs * 0.05),
        ):
            pen = QPen(farbe_, breite)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            p.save()
            p.translate(dx, dy)
            p.strokePath(weg, pen)
            p.restore()
        for g in self.ghosts:
            self._irrlicht(p, g, cs)
        self.funken.draw(p)
        self._laterne(p, cx, cy, cs)
        r_licht = self.cfg["light"] * cs * (1 + 0.03 * math.sin(t * 7))
        self._nebel(p, cs, cx, cy, r_licht)
        halo(p, cx, cy, r_licht * 0.9, c["lamp"], 0.12)  # warmes Laternenlicht
        # Glimmen in der Ferne: Schlüssel und Tor schimmern schwach durch den Nebel
        for k in self.keys_left:
            p.setOpacity(0.25 + 0.15 * math.sin(t * 3 + k))
            halo(p, *self._mitte(k), cs * 0.6, c["lamp"], 0.8)
        p.setOpacity(0.25)
        halo(p, *self._mitte(M["exit"]), cs * 0.7, c["bad"] if self.keys_left else c["ok"], 0.8)
        p.setOpacity(1)
        for pp in self.pops:
            x, y = self._mitte(pp["i"])
            p.setOpacity(min(1, pp["t"] * 2))
            text_mitte(p, pp["text"], x, y - (1 - pp["t"]) * cs, cs * 0.55, c["lamp"], 800)
        p.setOpacity(1)
        msg = {
            "ready": f"Labyrinth {self.round}",
            "exit": "Ausgang gefunden!",
            "caught": "Vom Irrlicht erwischt!",
            "over": "Zeit der Runde um",
        }.get(self.mode)
        if msg:
            banner(p, msg, VW / 2, VW * 0.5, 18, c)

    def _nebel(self, p: QPainter, cs: float, cx: float, cy: float, r_licht: float) -> None:
        """Alles dunkel, besuchte Felder etwas heller, Lichtkreis um die Laterne frei."""
        k = max(1.0, p.transform().m11())
        groesse = max(1, round(VW * k))
        img = QImage(groesse, groesse, QImage.Format.Format_ARGB32_Premultiplied)
        img.fill(QColor(6, 8, 16, 247))
        q = QPainter(img)
        q.setRenderHint(QPainter.RenderHint.Antialiasing)
        q.scale(k, k)
        q.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationOut)
        for i in self.seen:
            col, row = self.cell_xy(i)
            q.fillRect(QRectF(col * cs, row * cs, cs, cs), QColor(0, 0, 0, 77))
        g = QRadialGradient(QPointF(cx, cy), r_licht)
        t0 = min(0.99, cs * 0.3 / r_licht)  # innerer Radius wie im Browser-Verlauf
        g.setColorAt(0, QColor(0, 0, 0, 255))
        g.setColorAt(t0, QColor(0, 0, 0, 255))
        g.setColorAt(t0 + 0.65 * (1 - t0), QColor(0, 0, 0, 217))
        g.setColorAt(1, QColor(0, 0, 0, 0))
        q.setPen(Qt.PenStyle.NoPen)
        q.setBrush(QBrush(g))
        q.drawEllipse(QPointF(cx, cy), r_licht, r_licht)
        q.end()
        p.drawImage(QRectF(0, 0, VW, VW), img)

    def _tor(self, p: QPainter, cs: float) -> None:
        """Steinerner Bogen; verschlossen rot mit Gitter, offen als grün leuchtendes Portal."""
        c = self.cc
        x, y = self._mitte(self.M["exit"])
        offen = not self.keys_left
        halo(p, x, y, cs * 0.8, c["ok"] if offen else c["bad"], 0.7 if offen else 0.35)
        r = cs * 0.3
        weg = QPainterPath(QPointF(x - r, y - cs * 0.05))
        weg.arcTo(x - r, y - cs * 0.05 - r, 2 * r, 2 * r, 180, -180)
        weg.lineTo(x + r, y + cs * 0.32)
        weg.lineTo(x - r, y + cs * 0.32)
        weg.closeSubpath()
        p.fillPath(weg, shade(c["ok"], 0.3, 0.9) if offen else QColor("#22252f"))
        p.strokePath(weg, QPen(QColor("#9a9fb8"), cs * 0.07))
        if not offen:
            for dx in (-0.15, 0, 0.15):
                p.setPen(QPen(QColor(c["bad"]), cs * 0.04))
                p.drawLine(QPointF(x + dx * cs, y - cs * 0.25), QPointF(x + dx * cs, y + cs * 0.3))

    def _schluessel(self, p: QPainter, i: int, cs: float) -> None:
        """Goldener Ring mit Bart, leicht schwebend."""
        c = self.cc
        x, y = self._mitte(i)
        y += math.sin(self.t * 3 + i) * cs * 0.05
        halo(p, x, y, cs * 0.6, c["lamp"], 0.5)
        pen = QPen(QColor(c["lamp"]), cs * 0.08)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        kreis(p, x - cs * 0.12, y, cs * 0.12, None, pen)
        p.setPen(pen)
        p.drawLine(QPointF(x, y), QPointF(x + cs * 0.28, y))
        p.drawLine(QPointF(x + cs * 0.2, y), QPointF(x + cs * 0.2, y + cs * 0.1))
        p.drawLine(QPointF(x + cs * 0.28, y), QPointF(x + cs * 0.28, y + cs * 0.12))

    def _irrlicht(self, p: QPainter, g: dict, cs: float) -> None:
        """Bläulich-violette Flamme, die flackert."""
        c = self.cc
        a, b = self.pos_of(g)
        x, y = (a + 0.5) * cs, (b + 0.5) * cs
        f = 1 + 0.15 * math.sin(self.t * 9 + g["i"])
        halo(p, x, y, cs * 0.7 * f, c["p5"], 0.6)
        gr = QRadialGradient(QPointF(x, y), cs * 0.28 * f, QPointF(x, y - cs * 0.05))
        gr.setColorAt(0, QColor("#ffffff"))
        gr.setColorAt(0.4, shade(c["p5"], 0.4))
        gr.setColorAt(1, shade(c["p5"], 0, 0))
        kreis(p, x, y, cs * 0.28 * f, QBrush(gr))

    def _laterne(self, p: QPainter, x: float, y: float, cs: float) -> None:
        """Gehäuse mit leuchtender Flamme; nach einer Berührung blinkt sie."""
        c = self.cc
        if self.safe > 0 and math.floor(self.t * 10) % 2:
            return
        halo(p, x, y, cs * 0.9, c["lamp"], 0.7)
        rechteck(p, x - cs * 0.16, y - cs * 0.24, cs * 0.32, cs * 0.06, "#5a4630")
        rechteck(p, x - cs * 0.16, y + cs * 0.18, cs * 0.32, cs * 0.06, "#5a4630")
        gl = QLinearGradient(x - cs * 0.14, 0, x + cs * 0.14, 0)
        gl.setColorAt(0, QColor(255, 220, 140, 128))
        gl.setColorAt(0.5, QColor(255, 250, 220, 230))
        gl.setColorAt(1, QColor(255, 220, 140, 128))
        rechteck(p, x - cs * 0.13, y - cs * 0.18, cs * 0.26, cs * 0.36, QBrush(gl))
        orb(p, x, y + cs * 0.02, cs * 0.08 * (1 + 0.15 * math.sin(self.t * 12)), c["warn"])
        p.setPen(QPen(QColor("#5a4630"), cs * 0.04))
        p.setBrush(Qt.BrushStyle.NoBrush)
        r = cs * 0.1
        p.drawArc(QRectF(x - r, y - cs * 0.26 - r, 2 * r, 2 * r), 0, 180 * 16)

    # -- Steuerung -----------------------------------------------------------------------------
    def zeiger_runter(self, x: float, y: float) -> None:
        if self.playing:
            self.swipe = (x, y)

    def zeiger_bewegt(self, x: float, y: float, gedrueckt: bool) -> None:
        if not self.swipe or not self.playing or not gedrueckt:
            return
        dx, dy = x - self.swipe[0], y - self.swipe[1]
        if math.hypot(dx, dy) < 18:
            return
        self.run = (1 if dx > 0 else 3) if abs(dx) > abs(dy) else (2 if dy > 0 else 0)
        self.swipe = (x, y)

    def zeiger_hoch(self, x: float, y: float) -> None:
        self.swipe = None

    def taste(self, ev: QKeyEvent) -> bool:
        return False

    def _end(self) -> None:
        if not self.playing:
            return
        r = self.round
        self.ende(
            ("Zeit abgelaufen – " if self.time_up else "Spiel vorbei – ") + f"{self.points} Punkte",
            f"{r - 1} {'Labyrinth' if r == 2 else 'Labyrinthe'} geschafft. Deine Ergebniszeile:",
            self.points,
            "Labyrinth",
            r,
            delay=1200,
        )
