"""Wortsuche – versteckte Wörter im Buchstabenfeld finden
(Python-Fassung von src/games/wortsuche.html)."""

from __future__ import annotations

import re
from functools import cache

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter

from spiele import kern, quellen
from spiele.bausteine import Leinwand, Raetsel, anteil, spec_felder, text
from spiele.rahmen import Spieler, loesung
from spiele.texte import parse_term_text
from spiele.ton import ton

# ===== Logik =====
MAX_WORDS = 12
# Schreibrichtungen [Zeile, Spalte]: zuerst → und ↓, dann schräg, dann rückwärts.
ALL_DIRS = [(0, 1), (1, 0), (1, 1), (-1, 1), (0, -1), (-1, 0), (-1, -1), (1, -1)]
LEVELS = {
    1: (9, 6, 2),
    2: (11, 8, 4),
    3: (12, 10, 8),
    4: (13, 11, 8),
    5: (14, 12, 8),
}  # n, count, dirs
# Füllbuchstaben ungefähr nach ihrer Häufigkeit im Deutschen.
FILL = "EEEEEEEENNNNNIIIIISSSSSRRRRRAAAAATTTTTDDDDHHHHUUUULLLCCCGGGMMMOOOBBWWFFKKZPVÄÖÜJ"


def themes_from(terms: list[tuple[str, str]]) -> list[dict]:
    """Themen mit ihren einwortigen Begriffen, ohne Doppelte: [{name, words}, …]."""
    m: dict[str, list[str]] = {}
    for topic, term in terms:
        if not re.fullmatch(r"[A-ZÄÖÜ]+", term):
            continue
        liste = m.setdefault(topic, [])
        if term not in liste:
            liste.append(term)
    return [{"name": k, "words": v} for k, v in m.items()]


@cache
def themen() -> tuple[list[dict], list[dict], list[str]]:
    std = themes_from(parse_term_text(quellen.daten("begriffe.txt")))
    own = themes_from(parse_term_text(quellen.daten("begriffe_eigene.txt")))
    own_words = list(dict.fromkeys(w for t in own for w in t["words"]))
    return std, own, own_words


def word_set_source(word: str, level: int) -> dict | str:
    """Satz und Anzahl aus dem Codewort, ohne Angabe je Spielstärke."""
    n, count, _ = LEVELS[level]
    _, own, own_words = themen()
    own_fit = sum(1 for w in own_words if len(w) <= n)
    s = kern.word_source(
        word,
        MAX_WORDS,
        min(MAX_WORDS, own_fit),
        count,
        f"Wörter mit bis zu {n} Buchstaben",
        "begriffe_eigene.txt",
    )
    if isinstance(s, str):
        return s
    is_own, cnt = s
    return {"tag": kern.content_tag(own) if is_own else "Standard", "own": is_own, "count": cnt}


def generate(word: str, level: int, src: dict) -> dict:
    """Standard: ein Thema mit genug passenden Wörtern; eigene: alle eigenen Wörter zusammen.
    Wörter einzeln platzieren (bis zu 300 Versuche je Wort), Kreuzungen bei gleichem Buchstaben."""
    n, _, dirs = LEVELS[level]
    count = src["count"]
    rnd = kern.seeded("wortsuche", word, level, src["tag"])
    std, own, own_words = themen()
    if src["own"]:
        theme = {"name": own[0]["name"] if len(own) == 1 else "Eigene Begriffe", "words": own_words}
    else:
        fit = [t for t in std if sum(1 for w in t["words"] if len(w) <= n) >= count]
        pool = fit or std
        theme = pool[kern.rand_int(rnd, len(pool))]
    grid = [""] * (n * n)
    placed: list[str] = []
    where: dict[str, list[int]] = {}
    for w in kern.shuffle([x for x in theme["words"] if len(x) <= n], rnd):
        if len(placed) >= count:
            break
        for _ in range(300):
            dr, dc = ALL_DIRS[kern.rand_int(rnd, dirs)]
            r0, c0 = kern.rand_int(rnd, n), kern.rand_int(rnd, n)
            re_, ce = r0 + dr * (len(w) - 1), c0 + dc * (len(w) - 1)
            if not (0 <= re_ < n and 0 <= ce < n):
                continue
            idx = [(r0 + dr * k) * n + c0 + dc * k for k in range(len(w))]
            if any(grid[j] and grid[j] != w[k] for k, j in enumerate(idx)):
                continue
            for k, j in enumerate(idx):
                grid[j] = w[k]
            placed.append(w)
            where[w] = idx
            break
    for j in range(len(grid)):
        if not grid[j]:
            grid[j] = FILL[kern.rand_int(rnd, len(FILL))]
    placed.sort()
    return {"n": n, "theme": theme["name"], "grid": grid, "words": placed, "where": where}


def line_cells(a: int, b: int, n: int) -> list[int] | None:
    """Zellen auf der Geraden von a nach b (waagrecht, senkrecht, diagonal), sonst None."""
    ra, ca, rb, cb = a // n, a % n, b // n, b % n
    if ra != rb and ca != cb and abs(rb - ra) != abs(cb - ca):
        return None
    dr, dc = (rb > ra) - (rb < ra), (cb > ca) - (cb < ca)
    length = max(abs(rb - ra), abs(cb - ca))
    return [(ra + dr * k) * n + ca + dc * k for k in range(length + 1)]


SPEC = spec_felder(
    "wortsuche",
    5,
    [("got", anteil("Wörter")), ("tenths", kern.parse_tenths)],
    satz="Wörter",
    sort_key=lambda r: (-r["got"][0], r["tenths"]),
    columns=["Wörter", "Zeit"],
    cells=lambda r: [f"{r['got'][0]}/{r['got'][1]}", kern.fmt_tenths(r["tenths"])],
)


# ===== Oberfläche =====
def male_raster(p: QPainter, w: float, h: float, puz: dict, farbe, c: dict) -> None:
    """Buchstabenfeld; farbe(i) → Hintergrundfarbe oder None."""
    n = puz["n"]
    size = min(w, h)
    cell = size / n
    ox, oy = (w - size) / 2, (h - size) / 2
    f = QFont(p.font())
    f.setPixelSize(int(cell * 0.55))
    f.setBold(True)
    p.setFont(f)
    for i, ch in enumerate(puz["grid"]):
        r = QRectF(ox + (i % n) * cell, oy + (i // n) * cell, cell, cell)
        bg = farbe(i)
        if bg:
            p.fillRect(r.adjusted(1, 1, -1, -1), QColor(bg))
        p.setPen(QColor(c["ink"]))
        p.drawText(r, Qt.AlignmentFlag.AlignCenter, ch)


def wortliste(words: list[str], art, c: dict) -> str:
    """Wortliste als Rich Text; art(w) → "got", "miss" oder ""."""
    teile = []
    for w in words:
        a = art(w)
        if a == "got":
            teile.append(f"<s style='color:{c['muted']};'>{w}</s>")
        elif a == "miss":
            teile.append(f"<b style='color:{c['bad']};'>{w}</b>")
        else:
            teile.append(f"<b>{w}</b>")
    return " &nbsp; ".join(teile)


class Feld(Raetsel):
    def __init__(self, rahmen) -> None:
        super().__init__(rahmen)
        self.theme = text("", "hint", center=True)
        self.flaeche = Leinwand(
            self._male,
            self._druck,
            mindest=(380, 380),
            seitenverhaeltnis=1,
            ziehen=self._zug,
            loslassen=self._los,
        )
        self.liste = text("", rich=True, center=True)
        self.liste.setWordWrap(True)
        for w in (self.theme, self.flaeche, self.liste):
            self.body.addWidget(w)
        self.puz: dict = {}
        self.found: dict[str, None] = {}
        self.found_cells: set[int] = set()
        self.sel: list[int] = []
        self.drag_from: int | None = None
        self.pending: int | None = None
        self.last: int | None = None
        self.tag = ""

    def _farbe(self, i: int) -> str | None:
        if i in self.sel:
            return self.c["lamp"]
        if i in self.found_cells:
            return self.c["accent_soft"]
        return None

    def _male(self, p: QPainter, w: float, h: float) -> None:
        if self.puz:
            male_raster(p, w, h, self.puz, self._farbe, self.c)

    def start(self, spieler: Spieler) -> str | None:
        src = word_set_source(spieler.word, spieler.level)
        if isinstance(src, str):
            return src
        self.spieler = spieler
        self.tag = f"{src['count']} Wörter {src['tag']}"
        self.puz = generate(spieler.word, spieler.level, src)
        self.found, self.found_cells, self.sel = {}, set(), []
        self.drag_from = self.pending = None
        self.theme.setText("Thema: " + self.puz["theme"])
        self.playing = True
        self._zeigen()
        self.starte_uhr(spieler.limit, lambda: self._end(False))
        return None

    def _zeigen(self) -> None:
        p = self.spieler
        self.meta.setText(
            f"{kern.level_text(p.level)} · {self.tag} · {kern.limit_text(p.limit)}\n"
            f"Gefunden: {len(self.found)}/{len(self.puz['words'])}"
        )
        self.liste.setText(
            wortliste(self.puz["words"], lambda w: "got" if w in self.found else "", self.c)
        )
        self.flaeche.update()

    def _cell_at(self, x: float, y: float) -> int | None:
        n, w, h = self.puz["n"], self.flaeche.width(), self.flaeche.height()
        size = min(w, h)
        c, r = int((x - (w - size) / 2) // (size / n)), int((y - (h - size) / 2) // (size / n))
        return r * n + c if 0 <= r < n and 0 <= c < n else None

    def _mark(self, cells: list[int] | None) -> None:
        self.sel = cells or []
        self.flaeche.update()

    def attempt(self, a: int, b: int) -> None:
        """Ergibt die Markierung von a nach b (vorwärts oder rückwärts) ein neues Wort?"""
        line = line_cells(a, b, self.puz["n"])
        self._mark(None)
        if not line:
            return
        s = "".join(self.puz["grid"][i] for i in line)
        w = next((x for x in self.puz["words"] if x not in self.found and x in (s, s[::-1])), None)
        if w is None:
            if len(line) > 1:
                ton.play("bad")
            return
        self.found[w] = None
        self.found_cells.update(line)
        ton.play("coin", 0.9 + 0.08 * len(self.found))
        self._zeigen()
        if len(self.found) == len(self.puz["words"]):
            self._end(True)

    def _druck(self, x: float, y: float) -> None:
        if not self.playing:
            return
        c = self._cell_at(x, y)
        if c is None:
            return
        if self.pending is not None and self.pending != c:
            a, self.pending = self.pending, None
            self.attempt(a, c)
            return
        self.pending = None
        self.drag_from = self.last = c
        self._mark([c])

    def _zug(self, x: float, y: float) -> None:
        if self.drag_from is None:
            return
        c = self._cell_at(x, y)
        if c is not None:
            self.last = c
            self._mark(line_cells(self.drag_from, c, self.puz["n"]) or [self.drag_from])

    def _los(self) -> None:
        if self.drag_from is None or not self.playing:
            return
        a, c = self.drag_from, self.last
        self.drag_from = None
        if c is None or c == a:  # angetippt: auf den zweiten Tipp warten
            self.pending = a
            self._mark([a])
            return
        self.attempt(a, c)

    def _end(self, solved: bool) -> None:
        if not self.playing:
            return
        self.playing = False
        t, p, puz, c = self.stop_uhr(), self.spieler, self.puz, self.c
        self._mark(None)
        found = dict(self.found)
        fehlt = {i for w in puz["words"] if w not in found for i in puz["where"][w]}
        gefunden = set(self.found_cells)

        def farbe(i: int) -> str | None:
            return c["bad"] if i in fehlt else c["accent_soft"] if i in gefunden else None

        bild = Leinwand(
            lambda q, w, h: male_raster(q, w, h, puz, farbe, c),
            mindest=(260, 260),
            seitenverhaeltnis=1,
        )
        liste = text(
            wortliste(puz["words"], lambda w: "got" if w in found else "miss", c),
            rich=True,
            center=True,
        )
        liste.setWordWrap(True)
        n = len(puz["words"])
        self.rahmen.finish(
            title=f"Alle Wörter in {kern.fmt_tenths(t)}!" if solved else "Zeit abgelaufen",
            ok=solved,
            text=("" if solved else f"{len(found)} von {n} Wörtern gefunden. ")
            + "Deine Ergebniszeile:",
            fields=[
                kern.level_text(p.level),
                self.tag,
                kern.limit_text(p.limit),
                f"{len(found)}/{n} Wörter",
                kern.fmt_tenths(t),
            ],
            extra=loesung(
                "Lösung",
                f"Thema: {puz['theme']}" + ("" if solved else " · rot: nicht gefunden"),
                bild,
                liste,
            ),
            delay=1000 if solved else 400,
        )
