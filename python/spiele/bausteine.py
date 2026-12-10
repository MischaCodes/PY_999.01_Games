"""Wiederkehrende Teile der Spiele: Kopfzeile mit Uhr, Lösungstabelle, Standard-Wertungen.

Viele Spiele haben dieselbe Ergebniszeile, z. B. „Stärke | Limit | gelöst | n Züge“. Statt
parse/group/sort_key/cells in jedem Spiel neu zu schreiben, baut :func:`spec_geloest` sie.
:class:`Raetsel` ist eine Spielfeld-Basis mit Kopfzeile (Uhr links, Angaben rechts) und
einem Bereich ``self.body`` für das eigentliche Spielfeld.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Sequence
from typing import Any

from PySide6.QtCore import QPoint, QRect, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QKeyEvent
from PySide6.QtWidgets import (
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLayout,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from spiele import kern
from spiele.rahmen import Spieler, Spielfeld, SpielFenster, Uhr, label, panel


# ---------------------------------------------------------------- Wertungen
def spec_geloest(
    game_id: str,
    levels: int,
    unit: str = "Züge",
    *,
    has_limit: bool = True,
    extra_unit: str | None = None,
) -> kern.Spec:
    """Ergebniszeile „Stärke | Limit | gelöst/nicht gelöst | n <unit> [| n <extra_unit>]“.
    Rangliste: gelöste zuerst, dann schneller, dann weniger <unit> (und <extra_unit>)."""
    n_fields = 4 + (extra_unit is not None) - (not has_limit)

    def parse(f: list[str]) -> kern.Record | None:
        if len(f) != n_fields:
            return None
        i = 0
        level = kern.parse_level(f[i], levels) if levels else 0
        i += 1 if levels else 0
        limit = kern.parse_limit(f[i]) if has_limit else 0
        i += 1 if has_limit else 0
        s = kern.parse_solved(f[i])
        moves = kern.parse_count(f[i + 1], unit)
        extra = kern.parse_count(f[i + 2], extra_unit) if extra_unit else 0
        if (levels and not level) or limit is None or s is None or moves is None or extra is None:
            return None
        return {
            "level": level,
            "limit": limit,
            "solved": s[0],
            "tenths": s[1],
            "moves": moves,
            "extra": extra,
        }

    def group(r: kern.Record) -> str:
        parts = []
        if levels:
            parts.append(kern.level_text(r["level"]))
        if has_limit:
            parts.append(kern.limit_text(r["limit"]))
        return " · ".join(parts)

    cols = ["Zeit", unit] + ([extra_unit] if extra_unit else [])
    return kern.Spec(
        id=game_id,
        levels=levels,
        parse=parse,
        group=group,
        sort_key=lambda r: (not r["solved"], r["tenths"] or 0, r["moves"], r["extra"]),
        columns=cols,
        cells=lambda r: (
            [kern.fmt_tenths(r["tenths"]) if r["solved"] else "nicht gelöst", str(r["moves"])]
            + ([str(r["extra"])] if extra_unit else [])
        ),
    )


def felder_geloest(
    p: Spieler,
    solved: bool,
    tenths: int,
    moves: int,
    unit: str = "Züge",
    *,
    levels: bool = True,
    has_limit: bool = True,
) -> list[str]:
    """Die Felder zu :func:`spec_geloest`."""
    out = []
    if levels:
        out.append(kern.level_text(p.level))
    if has_limit:
        out.append(kern.limit_text(p.limit))
    return out + [kern.solved_text(solved, tenths), f"{moves} {unit}"]


# ---------------------------------------------------------------- Spielfeld mit Kopfzeile
class Raetsel(Spielfeld):
    """Spielfeld mit Kopfzeile: links ``self.clock`` (Uhr oder Punkte), rechts ``self.meta``.
    Darunter ``self.body`` (QVBoxLayout) für das Spiel."""

    def __init__(self, rahmen: SpielFenster) -> None:
        super().__init__(rahmen)
        self.playing = False
        self._gen = 0
        self.uhr: Uhr | None = None
        self.spieler = Spieler("", "", 0, 0)
        box, lay = panel()
        hud = QHBoxLayout()
        self.clock = label("0:00", "clock")
        hud.addWidget(self.clock)
        self.meta = label("", "hint")
        self.meta.setAlignment(Qt.AlignmentFlag.AlignRight)
        hud.addWidget(self.meta, 1)
        lay.addLayout(hud)
        self.body = QVBoxLayout()
        self.body.setSpacing(10)
        lay.addLayout(self.body, 1)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(box, 1)
        self.stretch_end = outer

    @property
    def c(self) -> dict[str, str]:
        """Die Farben des Fensters (accent, ok, bad, lamp, p1 … p6 usw.)."""
        return self.rahmen.farben

    def starte_uhr(self, limit: int, on_timeout: Callable[[], None]) -> None:
        self.uhr = Uhr(self.clock, limit, on_timeout)

    def stop_uhr(self) -> int:
        return self.uhr.stop() if self.uhr else 0

    def zeit(self) -> int:
        """Bisher vergangene Zeit in Zehntelsekunden (ohne anzuhalten)."""
        return self.uhr.tenths() if self.uhr else 0

    def abbrechen(self) -> None:
        self.playing = False
        self._gen += 1
        if self.uhr:
            self.uhr.stop()

    def spaeter(self, ms: int, fn: Callable[[], None]) -> None:
        """fn nach ms Millisekunden aufrufen – aber nur, wenn das Spiel noch läuft und
        seitdem nicht abgebrochen oder neu gestartet wurde (wie setTimeout mit Prüfung)."""
        gen = self._gen

        def los() -> None:
            if gen == self._gen and self.playing:
                fn()

        QTimer.singleShot(ms, self, los)

    def standard_meta(self, *zusatz: str) -> None:
        """„Stärke n · Limit“ (soweit vorhanden) und darunter weitere Angaben."""
        p, q = self.spieler, self.rahmen.quelle
        kopf = []
        if self.rahmen.spec.levels:
            kopf.append(kern.level_text(p.level))
        if q.limit_default is not None:
            kopf.append(kern.limit_text(p.limit))
        self.meta.setText("\n".join([" · ".join(kopf), *zusatz]).strip())


# ---------------------------------------------------------------- kleine Helfer
def leeren(layout: QLayout) -> None:
    """Alle Widgets und Unter-Layouts aus einem Layout entfernen."""
    while layout.count():
        item = layout.takeAt(0)
        if item is None:
            break
        if item.widget():
            item.widget().deleteLater()
        elif item.layout():
            leeren(item.layout())


def tabelle(
    kopf: Sequence[str],
    zeilen: Sequence[Sequence[str]],
    farben: Sequence[Sequence[str | None]] | None = None,
) -> QTableWidget:
    """Kleine Tabelle für Lösungen; farben[i][j] färbt eine Zelle (Hex-Farbe oder None)."""
    tbl = QTableWidget(len(zeilen), len(kopf))
    tbl.setHorizontalHeaderLabels(list(kopf))
    tbl.verticalHeader().setVisible(False)
    tbl.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
    for i, row in enumerate(zeilen):
        for j, v in enumerate(row):
            item = QTableWidgetItem(str(v))
            if farben and farben[i][j]:
                item.setForeground(QColor(farben[i][j]))
            tbl.setItem(i, j, item)
    tbl.resizeColumnsToContents()
    tbl.horizontalHeader().setSectionResizeMode(len(kopf) - 1, QHeaderView.ResizeMode.Stretch)
    tbl.setMinimumHeight(min(40 + 30 * len(zeilen), 420))
    return tbl


def knopf(
    text: str, on_click: Callable[[], None], *, size: int | None = None, qss: str = ""
) -> QPushButton:
    """Knopf für Spielfelder (feste Größe auf Wunsch)."""
    b = QPushButton(text)
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    if size:
        b.setFixedSize(size, size)
        qss = "padding: 0; font-weight: 700; " + qss  # sonst schneidet das Padding den Text ab
    if qss:
        b.setStyleSheet(qss)
    b.clicked.connect(lambda _=False: on_click())
    return b


def zeile(*widgets: QWidget, stretch: bool = True) -> QWidget:
    """Widgets nebeneinander, zentriert."""
    w = QWidget()
    w.setObjectName("flach")
    lay = QHBoxLayout(w)
    lay.setContentsMargins(0, 0, 0, 0)
    if stretch:
        lay.addStretch(1)
    for x in widgets:
        lay.addWidget(x)
    if stretch:
        lay.addStretch(1)
    return w


def text(t: str, name: str = "", *, rich: bool = False, center: bool = False) -> QLabel:
    lbl = label(t, name, rich=rich)
    if center:
        lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
    return lbl


class Leinwand(QWidget):
    """Zeichenfläche: ``malen(p, w, h)`` zeichnet mit QPainter, ``klick(x, y)`` bekommt
    Mausklicks in Pixeln. Mit ``seitenverhaeltnis`` (Breite/Höhe) bleibt die Form erhalten.
    Optional: ``ziehen(x, y)`` bei gedrückter Maustaste, ``loslassen()`` beim Loslassen und
    ``taste(event)`` für Tasten (liefert True, wenn die Taste verbraucht ist)."""

    def __init__(
        self,
        malen: Callable[..., None],
        klick: Callable[[float, float], None] | None = None,
        *,
        mindest: tuple[int, int] = (300, 300),
        seitenverhaeltnis: float | None = None,
        ziehen: Callable[[float, float], None] | None = None,
        loslassen: Callable[[], None] | None = None,
        taste: Callable[[QKeyEvent], bool] | None = None,
    ) -> None:
        super().__init__()
        self.malen, self.klick, self.ratio = malen, klick, seitenverhaeltnis
        self.ziehen, self.loslassen, self.taste = ziehen, loslassen, taste
        self.setMinimumSize(*mindest)
        if klick:
            self.setCursor(Qt.CursorShape.PointingHandCursor)
        if taste:
            self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    def hasHeightForWidth(self) -> bool:  # noqa: N802 - Qt-Name
        return self.ratio is not None

    def heightForWidth(self, w: int) -> int:  # noqa: N802 - Qt-Name
        return int(w / self.ratio) if self.ratio else w

    def paintEvent(self, _event) -> None:  # noqa: N802 - Qt-Name
        from PySide6.QtGui import QPainter

        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.malen(p, self.width(), self.height())

    def mousePressEvent(self, event) -> None:  # noqa: N802 - Qt-Name
        if self.taste:
            self.setFocus()
        if self.klick:
            pos = event.position()
            self.klick(pos.x(), pos.y())

    def mouseMoveEvent(self, event) -> None:  # noqa: N802 - Qt-Name
        if self.ziehen and event.buttons():
            pos = event.position()
            self.ziehen(pos.x(), pos.y())

    def mouseReleaseEvent(self, _event) -> None:  # noqa: N802 - Qt-Name
        if self.loslassen:
            self.loslassen()

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802 - Qt-Name
        if not (self.taste and self.taste(event)):
            super().keyPressEvent(event)


def spec_anteil(game_id: str, levels: int, unit: str, column: str) -> kern.Spec:
    """Ergebniszeile „Stärke | Limit | gelöst/nicht gelöst | x/y <unit>“.
    Rangliste: gelöste zuerst nach Zeit, ungelöste nach mehr Richtigen."""

    def parse(f: list[str]) -> kern.Record | None:
        if len(f) != 4:
            return None
        level, limit = kern.parse_level(f[0], levels), kern.parse_limit(f[1])
        s, ok = kern.parse_solved(f[2]), kern.parse_ratio(f[3], unit)
        if not level or limit is None or s is None or not ok:
            return None
        return {
            "level": level,
            "limit": limit,
            "solved": s[0],
            "tenths": s[1],
            "right": ok[0],
            "total": ok[1],
        }

    return kern.Spec(
        id=game_id,
        levels=levels,
        parse=parse,
        group=lambda r: f"{kern.level_text(r['level'])} · {kern.limit_text(r['limit'])}",
        sort_key=lambda r: (not r["solved"], r["tenths"] if r["solved"] else -r["right"]),
        columns=["Zeit", column],
        cells=lambda r: [
            kern.fmt_tenths(r["tenths"]) if r["solved"] else "nicht gelöst",
            f"{r['right']}/{r['total']}",
        ],
    )


def anzahl(unit: str) -> Callable[[str], int | None]:
    """Feldleser „n <unit>“ für :func:`spec_felder`."""
    return lambda s: kern.parse_count(s, unit)


def anteil(unit: str) -> Callable[[str], tuple[int, int] | None]:
    """Feldleser „x/y <unit>“ für :func:`spec_felder` (liefert (x, y))."""
    return lambda s: kern.parse_ratio(s, unit)


def spec_felder(
    game_id: str,
    levels: int,
    felder: list[tuple[str, Callable[[str], Any]]],
    *,
    sort_key: Callable[[kern.Record], Any],
    columns: list[str],
    cells: Callable[[kern.Record], list[str]],
    has_limit: bool = True,
    satz: str | None = None,
    group: Callable[[kern.Record], str] | None = None,
) -> kern.Spec:
    """Ergebniszeile „[Stärke |] [n <satz> Standard/Datei XXXX |] [Limit |] Feld | Feld …“;
    ``felder`` = [(Name, Leser), …]. Liefert ein Leser None, ist die Zeile ungültig.
    Gruppe (ohne ``group``): Stärke, Satz und Limit. Der Satz landet in r["count"], r["set"]."""
    n_fields = len(felder) + bool(levels) + has_limit + bool(satz)
    satz_re = re.compile(rf"(\d+) {satz} (Standard|Datei [0-9A-Z]{{4}})") if satz else None

    def parse(f: list[str]) -> kern.Record | None:
        if len(f) != n_fields:
            return None
        r: kern.Record = {"level": 0, "limit": 0}
        i = 0
        if levels:
            r["level"] = kern.parse_level(f[0], levels)
            i = 1
        if satz_re:
            m = satz_re.fullmatch(f[i])
            if not m:
                return None
            r["count"], r["set"] = int(m[1]), m[2]
            i += 1
        if has_limit:
            r["limit"] = kern.parse_limit(f[i])
            i += 1
        if (levels and not r["level"]) or r["limit"] is None:
            return None
        for (name, leser), text in zip(felder, f[i:], strict=True):
            v = leser(text)
            if v is None:
                return None
            r[name] = v
        return r

    def standard_group(r: kern.Record) -> str:
        parts = []
        if levels:
            parts.append(kern.level_text(r["level"]))
        if satz:
            parts.append(f"{r['count']} {satz} {r['set']}")
        if has_limit:
            parts.append(kern.limit_text(r["limit"]))
        return " · ".join(parts)

    return kern.Spec(
        id=game_id,
        levels=levels,
        parse=parse,
        group=group or standard_group,
        sort_key=sort_key,
        columns=columns,
        cells=cells,
    )


class Fluss(QLayout):
    """Layout, das Widgets nebeneinander setzt und bei Platzmangel umbricht (wie Text);
    nach dem Flow-Layout-Beispiel aus der Qt-Dokumentation. ``mitte`` zentriert jede Zeile."""

    def __init__(self, parent: QWidget | None = None, abstand: int = 6, mitte: bool = True):
        super().__init__(parent)
        self.items: list = []
        self.abstand, self.mitte = abstand, mitte
        self.setContentsMargins(0, 0, 0, 0)

    def addItem(self, item) -> None:  # noqa: N802 - Qt-Name
        self.items.append(item)

    def count(self) -> int:
        return len(self.items)

    def itemAt(self, i: int):  # noqa: N802 - Qt-Name
        return self.items[i] if 0 <= i < len(self.items) else None

    def takeAt(self, i: int):  # noqa: N802 - Qt-Name
        return self.items.pop(i) if 0 <= i < len(self.items) else None

    def expandingDirections(self):  # noqa: N802 - Qt-Name
        return Qt.Orientation(0)

    def hasHeightForWidth(self) -> bool:  # noqa: N802 - Qt-Name
        return True

    def heightForWidth(self, w: int) -> int:  # noqa: N802 - Qt-Name
        return self._anordnen(QRect(0, 0, w, 0), setzen=False)

    def setGeometry(self, rect: QRect) -> None:  # noqa: N802 - Qt-Name
        super().setGeometry(rect)
        self._anordnen(rect, setzen=True)

    def sizeHint(self) -> QSize:  # noqa: N802 - Qt-Name
        return self.minimumSize()

    def minimumSize(self) -> QSize:  # noqa: N802 - Qt-Name
        s = QSize()
        for it in self.items:
            s = s.expandedTo(it.minimumSize())
        return s

    def _anordnen(self, rect: QRect, setzen: bool) -> int:
        zeilen: list[list] = [[]]
        x = 0
        for it in self.items:
            w = it.sizeHint().width()
            if zeilen[-1] and x + w > rect.width():
                zeilen.append([])
                x = 0
            zeilen[-1].append(it)
            x += w + self.abstand
        y = rect.y()
        for zeile_ in zeilen:
            if not zeile_:
                continue
            breite = sum(i.sizeHint().width() for i in zeile_) + self.abstand * (len(zeile_) - 1)
            hoehe = max(i.sizeHint().height() for i in zeile_)
            x = rect.x() + (max(0, rect.width() - breite) // 2 if self.mitte else 0)
            for it in zeile_:
                h = it.sizeHint()
                if setzen:
                    it.setGeometry(QRect(QPoint(x, y + (hoehe - h.height()) // 2), h))
                x += h.width() + self.abstand
            y += hoehe + self.abstand
        return max(0, y - rect.y() - self.abstand)


def fluss(*widgets: QWidget, abstand: int = 6, mitte: bool = True) -> QWidget:
    """Widget mit :class:`Fluss`-Layout (``w.layout()``), gefüllt mit ``widgets``."""
    w = QWidget()
    w.setObjectName("flach")
    lay = Fluss(w, abstand, mitte)
    for x in widgets:
        lay.addWidget(x)
    return w


def satz_quelle(
    word: str,
    std: list,
    own: list,
    default_count: int,
    noun: str,
    own_file: str,
    json_form: Callable[[list], object] = list,
) -> tuple[str, list, int] | str:
    """Satz und Anzahl aus dem Codewort (wordSource + contentTag in JS): (Kürzel, Liste, Anzahl)
    oder ein Fehlertext. ``json_form`` bringt den eigenen Satz in die JSON-Form wie in JS."""
    s = kern.word_source(word, len(std), len(own), default_count, noun, own_file)
    if isinstance(s, str):
        return s
    is_own, count = s
    tag = kern.content_tag(json_form(own)) if is_own else "Standard"
    return tag, own if is_own else std, count


class SortierListe(QWidget):
    """Liste zum Umsortieren mit ↑/↓ je Eintrag (Reihenfolge, Zeitstrahl). Nach dem Abgeben
    (``zeigen(..., werte=...)``) stehen statt der Pfeile die Werte da, grün/rot markiert."""

    def __init__(self, beim_tauschen: Callable[[int, int], None]) -> None:
        super().__init__()
        self.setObjectName("flach")
        self.tauschen = beim_tauschen
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(0, 0, 0, 0)
        self.lay.setSpacing(4)

    def zeigen(
        self,
        texte: Sequence[str],
        farben: dict[str, str],
        werte: Sequence[str] | None = None,
        richtig: Sequence[bool] | None = None,
    ) -> None:
        leeren(self.lay)
        for i, t in enumerate(texte):
            box = QWidget()
            if richtig is None:
                bg = farben["cell"]
            else:
                bg = farben["ok"] if richtig[i] else farben["bad"]
            fg = farben["ink"] if richtig is None else farben["accent_ink"]
            box.setStyleSheet(f"background: {bg}; color: {fg}; border-radius: 8px;")
            row = QHBoxLayout(box)
            row.setContentsMargins(12, 6, 6, 6)
            lab = QLabel(t)
            lab.setWordWrap(True)
            lab.setStyleSheet("font-size: 16px; background: transparent;")
            row.addWidget(lab, 1)
            if werte is not None:
                val = QLabel(werte[i])
                val.setStyleSheet("font-weight: 700; background: transparent;")
                row.addWidget(val)
            else:
                for pfeil, j in (("↑", i - 1), ("↓", i + 1)):
                    b = knopf(pfeil, lambda i=i, j=j: self.tauschen(i, j), size=34)
                    b.setEnabled(0 <= j < len(texte))
                    row.addWidget(b)
            self.lay.addWidget(box)
