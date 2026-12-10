"""Gemeinsame Oberfläche aller Spiele – Python-Gegenstück zu src/common.js (Teil 2, „UI“).

Ein :class:`SpielFenster` hat wie die HTML-Seite vier Seiten, von denen immer genau eine
sichtbar ist (``QStackedWidget``):

    setup  – Name, Codewort, Regeln, „Start“
    game   – das Spielfeld (vom Spiel geliefert, Unterklasse von :class:`Spielfeld`)
    done   – Ergebnis mit Ergebniszeile zum Kopieren
    verify – Prüfseite für die Moderation (Rangliste)

Ablauf: „Start“ prüft Name und Codewort, liest die Ziffern (Zeitlimit, Spielstärke) und ruft
``Spielfeld.start(spieler)`` auf. Am Ende ruft das Spiel ``self.rahmen.finish(...)``.
"""

from __future__ import annotations

import random
from collections.abc import Callable
from dataclasses import dataclass

from PySide6.QtCore import QElapsedTimer, QPointF, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QGuiApplication, QPainter
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from spiele import kern
from spiele.quellen import Quelle
from spiele.ton import ton

# ---------------------------------------------------------------- Farben (aus common.css)
HELL = {
    "bg": "#eef1f7",
    "panel": "#ffffff",
    "ink": "#1c2130",
    "muted": "#5d6578",
    "line": "#dbe0ea",
    "cell": "#f7f8fc",
    "well": "#e9edf5",
    "accent_ink": "#ffffff",
    "ok": "#1a8a45",
    "bad": "#c62a22",
    "warn": "#b86200",
    "lamp": "#f2b705",
    "p1": "#2f6db5",
    "p2": "#d9601c",
    "p3": "#1f8a45",
    "p4": "#c99106",
    "p5": "#8e44ad",
    "p6": "#d0352b",
}
DUNKEL = {
    "bg": "#10131b",
    "panel": "#191d28",
    "ink": "#e9ecf3",
    "muted": "#9aa2b4",
    "line": "#2e3445",
    "cell": "#212634",
    "well": "#141823",
    "accent_ink": "#0b0e16",
    "ok": "#5cd38a",
    "bad": "#ff8278",
    "warn": "#f0b050",
    "lamp": "#ffd24a",
    "p1": "#6aa8f0",
    "p2": "#f08e4f",
    "p3": "#5cd38a",
    "p4": "#f0c64a",
    "p5": "#c088e8",
    "p6": "#f47466",
}
# Hauptfarbe je Genre: (accent, accent_2, accent_soft) hell bzw. dunkel
GENRE_HELL = {
    "Logik": ("#6a46d6", "#b84fd6", "#e8e1fb"),
    "Wort": ("#0d8582", "#2f8fd0", "#d6f1ef"),
    "Wissen": ("#2f6db5", "#18a0c8", "#dbe7f6"),
    "Gedächtnis": ("#c2306f", "#e8693a", "#f9dfea"),
    "Reaktion": ("#d2441a", "#e8a000", "#fbe3d8"),
    "Geschicklichkeit": ("#1f8a4c", "#13a3a0", "#d9f2e2"),
    "Weltraum": ("#4b4fd6", "#a94fd8", "#e2e3fb"),
}
GENRE_DUNKEL = {
    "Logik": ("#a68cff", "#e07cf0", "#2f2650"),
    "Wort": ("#3fd2c8", "#6ab4f8", "#163a3c"),
    "Wissen": ("#6aa8f0", "#4fd0e8", "#22324c"),
    "Gedächtnis": ("#f47ab0", "#ff9a6a", "#452338"),
    "Reaktion": ("#ff8a5c", "#ffc94a", "#48291e"),
    "Geschicklichkeit": ("#5cd38a", "#4fd8d0", "#1c3a2a"),
    "Weltraum": ("#8f92ff", "#d08cff", "#272a52"),
}


def farben(genre: str) -> dict[str, str]:
    """Alle Farben für ein Genre im aktuellen Hell-/Dunkelmodus des Systems."""
    dunkel = QGuiApplication.styleHints().colorScheme() == Qt.ColorScheme.Dark
    base = dict(DUNKEL if dunkel else HELL)
    acc = (GENRE_DUNKEL if dunkel else GENRE_HELL).get(genre, ("#2f6db5", "#18a0c8", "#dbe7f6"))
    base.update(accent=acc[0], accent_2=acc[1], accent_soft=acc[2])
    base["dunkel"] = "1" if dunkel else ""  # für Spiele mit eigenen Farben je Modus
    return base


def stylesheet(c: dict[str, str]) -> str:
    return f"""
    QWidget {{ background: {c["bg"]}; color: {c["ink"]}; font-size: 15px; }}
    QFrame#panel {{ background: {c["panel"]}; border: 1px solid {c["line"]}; border-radius: 16px; }}
    QFrame#panel QLabel, QFrame#panel QWidget#flach {{ background: transparent; }}
    QLabel#titel {{ font-size: 30px; font-weight: 700; background: transparent; }}
    QLabel#genre {{ background: {c["accent_soft"]}; color: {c["accent"]}; border-radius: 9px;
                    padding: 2px 10px; font-weight: 600; }}
    QLabel#hint {{ color: {c["muted"]}; font-size: 13px; }}
    QLabel#err {{ color: {c["bad"]}; font-weight: 600; }}
    QLabel#big {{ font-size: 26px; font-weight: 700; }}
    QLabel#clock {{ font-size: 28px; font-weight: 700; font-family: monospace; }}
    QLabel#clock[low="true"] {{ color: {c["bad"]}; }}
    QLabel#result {{ font-family: monospace; background: {c["cell"]};
                     border: 1px dashed {c["line"]};
                     border-radius: 8px; padding: 10px; }}
    QLineEdit, QPlainTextEdit {{ background: {c["cell"]}; border: 1px solid {c["line"]};
                                 border-radius: 8px; padding: 6px; }}
    QPushButton {{ background: {c["cell"]}; border: 1px solid {c["line"]}; border-radius: 10px;
                   padding: 8px 16px; }}
    QPushButton:hover {{ border-color: {c["accent"]}; }}
    QPushButton:disabled {{ color: {c["muted"]}; }}
    QPushButton#primary {{ background: {c["accent"]}; color: {c["accent_ink"]}; border: none;
                           font-weight: 700; }}
    QPushButton#linkish {{ background: transparent; border: none; color: {c["accent"]};
                           text-decoration: underline; padding: 0; }}
    QTableWidget {{ background: {c["panel"]}; gridline-color: {c["line"]}; }}
    """


def panel() -> tuple[QFrame, QVBoxLayout]:
    """Ein weißer Kasten mit runden Ecken (wie .panel im CSS)."""
    frame = QFrame()
    frame.setObjectName("panel")
    lay = QVBoxLayout(frame)
    lay.setContentsMargins(20, 16, 20, 16)
    lay.setSpacing(8)
    return frame, lay


def label(text: str = "", name: str = "", *, rich: bool = False) -> QLabel:
    lbl = QLabel(text)
    if name:
        lbl.setObjectName(name)
    lbl.setWordWrap(True)
    lbl.setTextFormat(Qt.TextFormat.RichText if rich else Qt.TextFormat.PlainText)
    return lbl


def button(text: str, name: str = "", on_click: Callable[[], None] | None = None) -> QPushButton:
    btn = QPushButton(text)
    if name:
        btn.setObjectName(name)
    btn.setCursor(Qt.CursorShape.PointingHandCursor)
    if on_click:
        btn.clicked.connect(lambda _=False: on_click())
    return btn


# ---------------------------------------------------------------- Spieler und Uhr
@dataclass
class Spieler:
    """Die laufende Runde: Name, Codewort, Zeitlimit (Minuten, 0 = ohne), Spielstärke."""

    name: str
    word: str
    limit: int
    level: int


class Uhr:
    """Uhr im Label: zählt hoch, mit Limit (Minuten) herunter und ruft bei Ablauf on_timeout.
    ``stop()`` hält an und gibt die Zeit in Zehntelsekunden zurück."""

    def __init__(self, target: QLabel, limit_min: int, on_timeout: Callable[[], None]) -> None:
        self.target, self.end_ms, self.on_timeout = target, limit_min * 60000, on_timeout
        self._t = QElapsedTimer()
        self._t.start()
        self._last = ""
        self._timer = QTimer()
        self._timer.timeout.connect(self._upd)
        self._timer.start(100)
        self._upd()

    def _elapsed(self) -> float:
        ms = float(self._t.elapsed())
        return min(ms, self.end_ms) if self.end_ms else ms

    def tenths(self) -> int:
        return kern.js_round(self._elapsed() / 100)

    def stop(self) -> int:
        self._timer.stop()
        return self.tenths()

    def _upd(self) -> None:
        ms = self._elapsed()
        left = self.end_ms - ms
        sec = -int(-left // 1000) if self.end_ms else int(ms // 1000)  # aufrunden beim Countdown
        txt = kern.fmt_sec(sec)
        if txt != self._last:
            self.target.setText(txt)
            self._last = txt
            if self.end_ms and 0 < left <= 10000:
                ton.play("tick")  # letzte 10 s ticken hörbar
        low = bool(self.end_ms) and left <= 15000
        if self.target.property("low") != low:
            self.target.setProperty("low", low)
            self.target.style().unpolish(self.target)
            self.target.style().polish(self.target)
        if self.end_ms and ms >= self.end_ms:
            self.stop()
            self.on_timeout()


# ---------------------------------------------------------------- Spielfeld (Basis der Spiele)
class Spielfeld(QWidget):
    """Basisklasse des Spielbereichs. Ein Spiel überschreibt :meth:`start` (liefert None oder
    einen Fehlertext für die Startseite) und ruft am Ende ``self.rahmen.finish(...)``."""

    def __init__(self, rahmen: SpielFenster) -> None:
        super().__init__()
        self.rahmen = rahmen

    def start(self, spieler: Spieler) -> str | None:  # pragma: no cover - überschreiben
        raise NotImplementedError

    def abbrechen(self) -> None:
        """Laufende Timer anhalten (beim Schließen oder „Nächstes Spiel“)."""


class Konfetti(QWidget):
    """Konfetti über dem Fenster (nur Bild, fällt einmal herunter)."""

    def __init__(self, parent: QWidget, colors: list[str]) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground)
        self.setGeometry(parent.rect())
        w = max(parent.width(), 1)
        self.teile = [
            {
                "x": random.uniform(0, w),
                "y": random.uniform(-80, -10),
                "vy": random.uniform(3, 7),
                "vx": random.uniform(-1, 1),
                "rot": random.uniform(0, 360),
                "vr": random.uniform(-12, 12),
                "col": QColor(colors[i % len(colors)]),
            }
            for i in range(70)
        ]
        self.frames = 0
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.timer.start(16)
        self.show()
        self.raise_()

    def _tick(self) -> None:
        self.frames += 1
        for t in self.teile:
            t["x"] += t["vx"]
            t["y"] += t["vy"]
            t["rot"] += t["vr"]
        self.update()
        if self.frames > 240:
            self.timer.stop()
            self.deleteLater()

    def paintEvent(self, _event) -> None:  # noqa: N802 - Qt-Name
        p = QPainter(self)
        p.setPen(Qt.PenStyle.NoPen)
        for t in self.teile:
            p.save()
            p.translate(QPointF(t["x"], t["y"]))
            p.rotate(t["rot"])
            p.setBrush(t["col"])
            p.drawRect(-5, -3, 10, 6)
            p.restore()


# ---------------------------------------------------------------- Fenster
class SpielFenster(QMainWindow):
    """Das Fenster eines Spiels mit den vier Seiten setup/game/done/verify."""

    def __init__(
        self,
        quelle: Quelle,
        spec: kern.Spec,
        feld_klasse: Callable[[SpielFenster], Spielfeld],
        *,
        dauer: bool = False,
    ) -> None:
        super().__init__()
        self.quelle, self.spec, self.dauer = quelle, spec, dauer
        self.spieler: Spieler | None = None
        self.farben = farben(quelle.genre)
        self.setWindowTitle(f"{quelle.title} – {quelle.sub}")
        self.setStyleSheet(stylesheet(self.farben))
        self.resize(760, 820)
        ton.vorladen("click", "start", "good", "bad", "win", "lose", "tick")

        self.seiten = QStackedWidget()
        self.setup = self._setup_seite()
        self.feld = feld_klasse(self)
        self.done = self._done_seite()
        self.verify = self._verify_seite()
        for seite in (self.setup, self._rahmen(self.feld), self.done, self.verify):
            self.seiten.addWidget(self._scroll(seite))
        self.setCentralWidget(self.seiten)
        self.name_edit.setFocus()

    # -- Aufbau --------------------------------------------------------------------------------
    def _kopf(self, lay: QVBoxLayout) -> None:
        q = self.quelle
        top = QHBoxLayout()
        top.addWidget(label(q.title, "titel"), 1)
        self.ton_btn = button("🔊", on_click=self._ton_umschalten)
        self.ton_btn.setToolTip("Ton an/aus")
        top.addWidget(self.ton_btn, 0, Qt.AlignmentFlag.AlignTop)
        lay.addLayout(top)
        sub = QHBoxLayout()
        sub.addWidget(label(q.genre, "genre"))
        sub.addWidget(label(q.sub, "hint"), 1)
        lay.addLayout(sub)

    def _scroll(self, inhalt: QWidget) -> QScrollArea:
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setFrameShape(QFrame.Shape.NoFrame)
        area.setWidget(inhalt)
        return area

    def _rahmen(self, feld: QWidget) -> QWidget:
        """Spielseite: Kopf (Titel) über dem Spielfeld."""
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(24, 16, 24, 16)
        kopf = QVBoxLayout()
        q = self.quelle
        kopf.addWidget(label(q.title, "titel"))
        lay.addLayout(kopf)
        lay.addWidget(feld, 1)
        return w

    def _setup_seite(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(24, 16, 24, 16)
        self._kopf(lay)

        box, b = panel()
        b.addWidget(label("Dein Name"))
        self.name_edit = QLineEdit()
        self.name_edit.setMaxLength(40)
        b.addWidget(self.name_edit)
        b.addWidget(label("Codewort"))
        self.word_edit = QLineEdit()
        self.word_edit.setMaxLength(40)
        b.addWidget(self.word_edit)
        b.addWidget(
            label(
                "Wird im Meeting bekanntgegeben. Gleiches Wort ergibt für alle dasselbe Spiel.",
                "hint",
            )
        )
        self.setup_err = label("", "err")
        b.addWidget(self.setup_err)
        self.start_btn = button("Start", "primary", self._start)
        b.addWidget(self.start_btn, 0, Qt.AlignmentFlag.AlignLeft)
        for edit in (self.name_edit, self.word_edit):
            edit.returnPressed.connect(self._start)
        lay.addWidget(box)

        box, b = panel()
        b.addWidget(label("<b>So geht's</b>", rich=True))
        regeln = [
            *self.quelle.rules,
            "Am Ende bekommst du eine Ergebniszeile, die du dort "
            "einfügst, wo die Ergebnisse gesammelt werden. Jeder spielt nur einmal.",
        ]
        b.addWidget(
            label(
                "<ul style='margin-left:-20px'>"
                + "".join(f"<li style='margin-bottom:4px'>{r}</li>" for r in regeln)
                + "</ul>",
                rich=True,
            )
        )
        lay.addWidget(box)
        lay.addWidget(
            button(
                "Ergebnisse prüfen und Rangliste erstellen (für die Moderation)",
                "linkish",
                lambda: self.zeige(3),
            ),
            0,
            Qt.AlignmentFlag.AlignLeft,
        )
        lay.addStretch(1)
        return w

    def _done_seite(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(24, 16, 24, 16)
        self._kopf(lay)
        box, b = panel()
        self.done_title = label("", "big")
        self.done_text = label()
        self.result = label("", "result")
        self.result.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        row = QHBoxLayout()
        row.addWidget(button("Kopieren", "primary", self._kopieren))
        self.next_btn = button("Nächstes Spiel", on_click=self._naechstes)
        row.addWidget(self.next_btn)
        row.addStretch(1)
        self.copy_hint = label("", "hint")
        self.done_extra = QVBoxLayout()
        for item in (self.done_title, self.done_text, self.result):
            b.addWidget(item)
        b.addLayout(row)
        b.addWidget(self.copy_hint)
        b.addLayout(self.done_extra)
        lay.addWidget(box)
        lay.addStretch(1)
        return w

    def _verify_seite(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(24, 16, 24, 16)
        self._kopf(lay)
        box, b = panel()
        b.addWidget(label("<b>Ergebnisse prüfen</b>", rich=True))
        b.addWidget(
            label(
                "Kopiere die gesammelten Ergebniszeilen (Tabelle, Chat oder Kommentare) "
                "hier hinein. Jede Ergebniszeile wird geprüft, gültige Ergebnisse "
                "werden je Codewort und Einstellung sortiert.",
                "hint",
            )
        )
        self.verify_in = QPlainTextEdit()
        self.verify_in.setMinimumHeight(160)
        b.addWidget(self.verify_in)
        row = QHBoxLayout()
        row.addWidget(button("Prüfen", "primary", self._pruefen))
        row.addWidget(button("Zurück", on_click=lambda: self.zeige(0)))
        row.addStretch(1)
        b.addLayout(row)
        self.verify_out = QVBoxLayout()
        b.addLayout(self.verify_out)
        lay.addWidget(box)
        lay.addStretch(1)
        return w

    # -- Ablauf --------------------------------------------------------------------------------
    def zeige(self, index: int) -> None:
        """0 = setup, 1 = game, 2 = done, 3 = verify."""
        self.seiten.setCurrentIndex(index)

    def _ton_umschalten(self) -> None:
        ton.an = not ton.an
        for b in self.findChildren(QPushButton):
            if b.text() in ("🔊", "🔇"):
                b.setText("🔊" if ton.an else "🔇")
        ton.play("tap")

    def _start(self) -> None:
        def err(text: str) -> None:
            self.setup_err.setText(text)

        name = kern.norm_name(self.name_edit.text())
        word = kern.norm_word(self.word_edit.text())
        if not name:
            return err("Bitte deinen Namen eingeben.")
        if not word:
            return err("Bitte das Codewort eingeben.")
        if not kern.valid_word(word):
            return err("Das Codewort braucht mindestens einen Buchstaben a–z – bitte prüfen.")
        code = kern.word_code(word)
        # Ohne Zeitlimit im Spiel gilt die 1. Ziffer nicht; ohne Ziffer gilt der Standard.
        limit = 0
        if self.quelle.limit_default is not None:
            limit = code.limit if code.limit is not None else self.quelle.limit_default
        level = 0
        if self.spec.levels:
            level = min(max(code.level if code.level is not None else 3, 1), self.spec.levels)
        self.spieler = Spieler(name, word, limit, level)
        err("")
        self.zeige(1)
        msg = self.feld.start(self.spieler)
        if msg:
            self.zeige(0)
            err(msg)
        else:
            ton.play("start")

    def finish(
        self,
        *,
        title: str,
        text: str,
        fields: list[str],
        ok: bool = True,
        extra: QWidget | None = None,
        delay: int = 900,
    ) -> None:
        """Ergebnisseite füllen und nach delay ms zeigen (wie UI.finish)."""
        assert self.spieler is not None
        c = self.farben
        self.done_title.setText(title)
        self.done_title.setStyleSheet(f"color: {c['ok'] if ok else c['bad']};")
        self.done_text.setText(text)
        self.result.setText(
            kern.result_line(self.spec.id, self.spieler.name, self.spieler.word, fields)
        )
        self.copy_hint.setText(
            "Füge die Zeile dort ein, wo die Ergebnisse gesammelt werden "
            "(Tabelle, Chat oder Kommentar)."
        )
        while self.done_extra.count():
            item = self.done_extra.takeAt(0)
            if item and item.widget():
                item.widget().deleteLater()
        if extra is not None:
            self.done_extra.addWidget(extra)
        self.next_btn.setVisible(self.dauer)

        def zeigen() -> None:
            self.zeige(2)
            ton.play("win" if ok else "lose")
            if ok:
                Konfetti(self, [c["accent"], c["accent_2"], c["lamp"], c["ok"], c["p2"], c["p5"]])

        QTimer.singleShot(delay, zeigen)

    def _kopieren(self) -> None:
        QApplication.clipboard().setText(self.result.text())
        self.copy_hint.setText(
            "Kopiert – jetzt dort einfügen, wo die Ergebnisse gesammelt werden (Strg+V)."
        )

    def _naechstes(self) -> None:
        """Dauerbetrieb: zurück zur Startseite, Name leer, Codewort bleibt."""
        self.feld.abbrechen()
        self.name_edit.clear()
        self.setup_err.setText("")
        self.zeige(0)
        self.name_edit.setFocus()

    def _pruefen(self) -> None:
        while self.verify_out.count():
            item = self.verify_out.takeAt(0)
            if item and item.widget():
                item.widget().deleteLater()
        results = kern.parse_results(self.verify_in.toPlainText(), self.spec)
        if not results:
            self.verify_out.addWidget(label("Keine Ergebniszeilen dieses Spiels gefunden.", "err"))
            return
        groups: dict[str, list[kern.Record]] = {}
        for r in results:
            key = f"Rätsel „{r['word']}“ · {self.spec.group(r)}"
            groups.setdefault(key, []).append(r)
        for key, rows in groups.items():
            self.verify_out.addWidget(label(f"<b>{key}</b>", rich=True))
            # gültige zuerst, darin nach der Wertung des Spiels (sort ist stabil wie in JS)
            rows.sort(key=lambda r: (not r["valid"], self.spec.sort_key(r)))
            cols = ["Platz", "Name", *self.spec.columns, "Code"]
            tbl = QTableWidget(len(rows), len(cols))
            tbl.setHorizontalHeaderLabels(cols)
            tbl.verticalHeader().setVisible(False)
            place = 0
            for i, r in enumerate(rows):
                if r["valid"]:
                    place += 1
                values = [
                    str(place) if r["valid"] else "–",
                    r["name"],
                    *self.spec.cells(r),
                    "✓ gültig" if r["valid"] else "✗ ungültig",
                ]
                for j, v in enumerate(values):
                    item = QTableWidgetItem(v)
                    if j == len(values) - 1:
                        item.setForeground(QColor(self.farben["ok" if r["valid"] else "bad"]))
                    tbl.setItem(i, j, item)
            tbl.resizeColumnsToContents()
            tbl.setMinimumHeight(min(60 + 32 * len(rows), 400))
            self.verify_out.addWidget(tbl)

    def closeEvent(self, event) -> None:  # noqa: N802 - Qt-Name
        self.feld.abbrechen()
        super().closeEvent(event)


def loesung(title: str, note: str, *inhalt: QWidget) -> QWidget:
    """Lösungsblock für die Ergebnisseite: Überschrift, Erläuterung, dann die Inhalte."""
    w = QWidget()
    w.setObjectName("flach")
    lay = QVBoxLayout(w)
    lay.setContentsMargins(0, 12, 0, 0)
    lay.addWidget(label(f"<b>{title}</b>", rich=True))
    if note:
        lay.addWidget(label(note, "hint"))
    for item in inhalt:
        lay.addWidget(item)
    return w


def fett(lbl: QLabel, size: int | None = None) -> QLabel:
    f = QFont(lbl.font())
    f.setBold(True)
    if size:
        f.setPixelSize(size)
    lbl.setFont(f)
    return lbl
