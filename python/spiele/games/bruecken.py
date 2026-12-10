"""Brückenbau – Inseln mit der richtigen Zahl Brücken verbinden
(Python-Fassung von src/games/bruecken.html)."""

from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPen

from spiele import kern
from spiele.bausteine import Leinwand, Raetsel, spec_anteil
from spiele.rahmen import Spieler, loesung
from spiele.ton import ton

# ===== Logik =====
# Inseln: {"r", "c", "need"} auf einem g×g-Raster. Brücken: {"a", "b", "n"} (n = 1 oder 2).
LEVELS = {1: (7, 8), 2: (8, 11), 3: (9, 14), 4: (10, 18), 5: (11, 22)}  # g, Inseln
DIRS = [(0, 1), (1, 0), (0, -1), (-1, 0)]


def sign(x: int) -> int:
    return (x > 0) - (x < 0)


def crosses(isl: list[dict], x: dict, y: dict) -> bool:
    """Kreuzen sich zwei Brücken (eine waagrecht, eine senkrecht, Schnitt im Inneren)?"""
    a, b, c, d = isl[x["a"]], isl[x["b"]], isl[y["a"]], isl[y["b"]]
    hx, hy = a["r"] == b["r"], c["r"] == d["r"]
    if hx == hy:
        return False
    h1, h2, v1, v2 = (a, b, c, d) if hx else (c, d, a, b)
    r = h1["r"]
    cl, ch = min(h1["c"], h2["c"]), max(h1["c"], h2["c"])
    col, rl, rh = v1["c"], min(v1["r"], v2["r"]), max(v1["r"], v2["r"])
    return cl < col < ch and rl < r < rh


def neighbor_in(isl: list[dict], g: int, i: int, dr: int, dc: int) -> int:
    """Nächste Insel von Insel i aus in Richtung (dr, dc), sonst -1."""
    at = {s["r"] * g + s["c"]: k for k, s in enumerate(isl)}
    r, c = isl[i]["r"] + dr, isl[i]["c"] + dc
    while 0 <= r < g and 0 <= c < g:
        if r * g + c in at:
            return at[r * g + c]
        r, c = r + dr, c + dc
    return -1


def generate(word: str, level: int) -> dict:
    """Inseln wie einen Baum wachsen lassen, dann Zusatzbrücken; die Zahl jeder Insel ist die
    Summe ihrer Brücken – so ist das Rätsel sicher lösbar."""
    g, k = LEVELS[level]
    rnd = kern.seeded("bruecken", word, level)
    attempt = 0
    while True:
        isl = [{"r": kern.rand_int(rnd, g), "c": kern.rand_int(rnd, g)}]
        br: list[dict] = []
        used = {isl[0]["r"] * g + isl[0]["c"]}
        tries = 0
        while len(isl) < k and tries < 4000:
            tries += 1
            i = kern.rand_int(rnd, len(isl))
            dr, dc = DIRS[kern.rand_int(rnd, 4)]
            length = 2 + kern.rand_int(rnd, 3)
            r, c = isl[i]["r"] + dr * length, isl[i]["c"] + dc * length
            if r < 0 or r >= g or c < 0 or c >= g or r * g + c in used:
                continue
            weg = [(isl[i]["r"] + dr * s) * g + isl[i]["c"] + dc * s for s in range(1, length)]
            if any(x in used for x in weg) or any(
                abs(s["r"] - r) + abs(s["c"] - c) == 1 for s in isl
            ):
                continue
            isl.append({"r": r, "c": c})
            used.update(weg)
            used.add(r * g + c)
            br.append({"a": i, "b": len(isl) - 1, "n": 1 + kern.rand_int(rnd, 2)})
        if len(isl) < k and attempt < 30:
            attempt += 1
            continue
        for i in range(len(isl)):
            for dr, dc in DIRS[:2]:
                j = neighbor_in(isl, g, i, dr, dc)
                if j < 0 or rnd() > 0.3 or any({x["a"], x["b"]} == {i, j} for x in br):
                    continue
                nb = {"a": i, "b": j, "n": 1}
                if not any(crosses(isl, x, nb) for x in br):
                    br.append(nb)
        for s in isl:
            s["need"] = 0
        for x in br:
            isl[x["a"]]["need"] += x["n"]
            isl[x["b"]]["need"] += x["n"]
        return {"g": g, "isl": isl, "sol": br}


def evaluate(isl: list[dict], br: list[dict]) -> tuple[list[int], int, bool]:
    """(Brücken je Insel, Zahl der stimmenden Inseln, gelöst?)."""
    deg = [0] * len(isl)
    adj: list[list[int]] = [[] for _ in isl]
    for x in br:
        deg[x["a"]] += x["n"]
        deg[x["b"]] += x["n"]
        adj[x["a"]].append(x["b"])
        adj[x["b"]].append(x["a"])
    seen, q = {0}, [0]
    while q:
        for j in adj[q.pop()]:
            if j not in seen:
                seen.add(j)
                q.append(j)
    full = sum(deg[i] == s["need"] for i, s in enumerate(isl))
    return deg, full, full == len(isl) and len(seen) == len(isl)


SPEC = spec_anteil("bruecken", 5, "Inseln", "Inseln")


# ===== Oberfläche =====
def male_meer(
    p: QPainter, w: float, h: float, puz: dict, br: list[dict], sel: int, c: dict
) -> None:
    g, isl = puz["g"], puz["isl"]
    cell = min(w, h) / g
    ox, oy = (w - cell * g) / 2, (h - cell * g) / 2
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(c["accent_soft"]))
    p.drawRoundedRect(QRectF(ox, oy, cell * g, cell * g), 12, 12)

    def pos(s: dict) -> QPointF:
        return QPointF(ox + s["c"] * cell + cell / 2, oy + s["r"] * cell + cell / 2)

    p.setPen(QPen(QColor(c["ink"]), 3))
    for x in br:
        a, b = pos(isl[x["a"]]), pos(isl[x["b"]])
        hor = a.y() == b.y()
        for o in (-4, 4) if x["n"] == 2 else (0,):
            d = QPointF(0, o) if hor else QPointF(o, 0)
            p.drawLine(a + d, b + d)
    deg, _, _ = evaluate(isl, br)
    f = p.font()
    f.setPixelSize(int(cell * 0.4))
    f.setBold(True)
    p.setFont(f)
    for i, s in enumerate(isl):
        if i == sel:
            bg, fg = c["accent"], c["accent_ink"]
        elif deg[i] == s["need"]:
            bg, fg = c["ok"], c["accent_ink"]
        elif deg[i] > s["need"]:
            bg, fg = c["bad"], c["accent_ink"]
        else:
            bg, fg = c["panel"], c["ink"]
        p.setPen(QPen(QColor(c["ink"]), 2))
        p.setBrush(QColor(bg))
        m = pos(s)
        p.drawEllipse(m, cell * 0.38, cell * 0.38)
        p.setPen(QColor(fg))
        p.drawText(
            QRectF(m.x() - cell / 2, m.y() - cell / 2, cell, cell),
            Qt.AlignmentFlag.AlignCenter,
            str(s["need"]),
        )


class Feld(Raetsel):
    def __init__(self, rahmen) -> None:
        super().__init__(rahmen)
        self.puz: dict = {}
        self.bridges: list[dict] = []
        self.sel = -1
        self.flaeche = Leinwand(self._male, self._klick, mindest=(440, 440), seitenverhaeltnis=1)
        self.body.addWidget(self.flaeche, 1)

    def _male(self, p: QPainter, w: float, h: float) -> None:
        if self.puz:
            male_meer(p, w, h, self.puz, self.bridges, self.sel, self.c)

    def start(self, spieler: Spieler) -> str | None:
        self.spieler = spieler
        self.puz = generate(spieler.word, spieler.level)
        self.bridges, self.sel = [], -1
        self.playing = True
        self._render()
        self.starte_uhr(spieler.limit, lambda: self._end(False))
        return None

    def _render(self) -> bool:
        _, full, solved = evaluate(self.puz["isl"], self.bridges)
        self.standard_meta(f"Inseln fertig: {full}/{len(self.puz['isl'])}")
        self.flaeche.update()
        return solved

    def _klick(self, x: float, y: float) -> None:
        if not self.playing:
            return
        g, w, h = self.puz["g"], self.flaeche.width(), self.flaeche.height()
        cell = min(w, h) / g
        ox, oy = (w - cell * g) / 2, (h - cell * g) / 2
        for i, s in enumerate(self.puz["isl"]):
            mx, my = ox + s["c"] * cell + cell / 2, oy + s["r"] * cell + cell / 2
            if math.hypot(x - mx, y - my) <= cell * 0.45:
                self.tap(i)
                return

    def tap(self, i: int) -> None:
        """Erste Insel wählen, zweite antippen: 0 → 1 → 2 → 0 Brücken."""
        if not self.playing:
            return
        if self.sel < 0 or self.sel == i:
            self.sel = -1 if self.sel == i else i
            ton.play("tap")
            self._render()
            return
        isl = self.puz["isl"]
        a, b = self.sel, i
        A, B = isl[a], isl[b]
        self.sel = -1
        dr, dc = sign(B["r"] - A["r"]), sign(B["c"] - A["c"])
        if (A["r"] != B["r"] and A["c"] != B["c"]) or neighbor_in(
            isl, self.puz["g"], a, dr, dc
        ) != b:
            self.sel = b
            self._render()
            return
        k = next((n for n, x in enumerate(self.bridges) if {x["a"], x["b"]} == {a, b}), -1)
        if k < 0:
            nb = {"a": a, "b": b, "n": 1}
            if any(crosses(isl, x, nb) for x in self.bridges):
                ton.play("bad")
                self._render()
                return
            self.bridges.append(nb)
            ton.play("thud", 1.6)
        elif self.bridges[k]["n"] == 1:
            self.bridges[k]["n"] = 2
            ton.play("thud", 1.9)
        else:
            self.bridges.pop(k)
            ton.play("drop")
        if self._render():
            self._end(True)

    def _end(self, solved: bool) -> None:
        if not self.playing:
            return
        self.playing = False
        self.sel = -1
        t, p = self.stop_uhr(), self.spieler
        _, full, _ = evaluate(self.puz["isl"], self.bridges)
        self._render()
        puz, c, n = self.puz, self.c, len(self.puz["isl"])
        extra = None
        if not solved:
            bild = Leinwand(
                lambda q, w, h: male_meer(q, w, h, puz, puz["sol"], -1, c),
                mindest=(260, 260),
                seitenverhaeltnis=1,
            )
            extra = loesung("Eine Lösung", "Es kann weitere richtige Lösungen geben.", bild)
        self.rahmen.finish(
            title=f"Alle Inseln verbunden – {kern.fmt_tenths(t)}!" if solved else "Zeit abgelaufen",
            ok=solved,
            text=("" if solved else f"{full} von {n} Inseln stimmen. ") + "Deine Ergebniszeile:",
            fields=[
                kern.level_text(p.level),
                kern.limit_text(p.limit),
                kern.solved_text(solved, t),
                f"{full}/{n} Inseln",
            ],
            extra=extra,
            delay=1000 if solved else 400,
        )
