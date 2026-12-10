#!/usr/bin/env python3
"""Python-Fassung der Spiele aus PY_999.01_Games – Windows 11 und Linux.

Aufruf (im Ordner PY_999.01_Games/python, mit dem venv):
    Windows:  .venv\\Scripts\\python main.py              Spielauswahl
              .venv\\Scripts\\python main.py quiz         ein Spiel direkt
              .venv\\Scripts\\python main.py quiz --dauer Dauerbetrieb („Nächstes Spiel“)
    Linux:    .venv/bin/python main.py …                 (gleiche Argumente)

Spiele, die es noch nicht in Python gibt, öffnet die Auswahl im Browser (HTML-Fassung).
"""

from __future__ import annotations

import sys
import webbrowser

from PySide6.QtWidgets import (
    QApplication,
    QGridLayout,
    QMainWindow,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from spiele import games, quellen
from spiele.rahmen import SpielFenster, farben, label, panel, stylesheet


def spiel_fenster(game_id: str, *, dauer: bool = False) -> SpielFenster:
    mod = games.modul(game_id)
    return SpielFenster(quellen.quelle(game_id), mod.SPEC, mod.Feld, dauer=dauer)


class Auswahl(QMainWindow):
    """Alle Spiele nach Genre; in Python umgesetzte starten hier, die anderen im Browser."""

    def __init__(self, *, dauer: bool) -> None:
        super().__init__()
        self.dauer = dauer
        self.offen: list[QMainWindow] = []
        self.setWindowTitle("Spiele nach Genre")
        self.setStyleSheet(stylesheet(farben("Wissen")))
        self.resize(900, 800)
        inhalt = QWidget()
        lay = QVBoxLayout(inhalt)
        lay.setContentsMargins(24, 16, 24, 16)
        lay.addWidget(label("Spiele nach Genre", "titel"))
        alle = quellen.alle()
        fertig = sum(q.id in games.UMGESETZT for q in alle)
        if fertig == len(alle):
            hinweis = f"Alle {fertig} Spiele laufen in Python."
        else:
            hinweis = (
                f"{fertig} von {len(alle)} Spielen gibt es schon in Python. Die "
                "anderen öffnen sich im Browser (HTML-Fassung)."
            )
        lay.addWidget(label(hinweis, "hint"))
        for genre in quellen.GENRES:
            liste = [q for q in alle if q.genre == genre]
            if not liste:
                continue
            box, b = panel()
            c = farben(genre)
            b.addWidget(
                label(f"<b style='color:{c['accent']}'>{genre}</b> · {len(liste)}", rich=True)
            )
            grid = QGridLayout()
            for i, q in enumerate(liste):
                py = q.id in games.UMGESETZT
                btn = QPushButton(("▶ " if py else "🌐 ") + q.title)
                btn.setToolTip(
                    q.sub + ("" if py else "\n(noch nicht in Python – öffnet den Browser)")
                )
                if py:
                    btn.setStyleSheet(f"border: 2px solid {c['accent']}; font-weight: 600;")
                btn.clicked.connect(lambda _=False, q=q: self._oeffnen(q))
                grid.addWidget(btn, i // 3, i % 3)
            b.addLayout(grid)
            lay.addWidget(box)
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setWidget(inhalt)
        self.setCentralWidget(area)

    def _oeffnen(self, q: quellen.Quelle) -> None:
        if q.id in games.UMGESETZT:
            w = spiel_fenster(q.id, dauer=self.dauer)
            w.show()
            self.offen.append(w)
        else:
            webbrowser.open(q.html_datei.as_uri())


def main(argv: list[str]) -> int:
    dauer = "--dauer" in argv
    namen = [a for a in argv if not a.startswith("-")]
    app = QApplication(sys.argv[:1])
    if namen:
        if namen[0] not in games.UMGESETZT:
            print(
                f"„{namen[0]}“ gibt es (noch) nicht in Python. Umgesetzt: "
                + ", ".join(games.UMGESETZT),
                file=sys.stderr,
            )
            return 1
        w = spiel_fenster(namen[0], dauer=dauer)
    else:
        w = Auswahl(dauer=dauer)
    w.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
