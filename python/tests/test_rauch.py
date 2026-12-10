"""Jedes umgesetzte Spiel öffnet sich, startet mit gültigem Codewort, lässt sich zeichnen
und abbrechen (Rauchtest ohne Bildschirm)."""

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["SPIELE_STUMM"] = "1"

from PySide6.QtWidgets import QApplication  # noqa: E402

from spiele import games, quellen  # noqa: E402
from spiele.rahmen import SpielFenster  # noqa: E402


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.mark.parametrize("game_id", games.UMGESETZT)
@pytest.mark.parametrize("wort", ["test", "kaf5fe2e"])
def test_spiel_startet(app, game_id, wort):
    mod = games.modul(game_id)
    w = SpielFenster(quellen.quelle(game_id), mod.SPEC, mod.Feld, dauer=True)
    w.resize(900, 700)
    w.name_edit.setText("Rauch")
    w.word_edit.setText(wort)
    w._start()
    if w.seiten.currentIndex() == 0:  # Codewort passt nicht zu diesem Spiel
        assert w.setup_err.text()
        return
    assert w.seiten.currentIndex() == 1
    w.show()
    app.processEvents()
    assert not w.grab().isNull()
    w.feld.abbrechen()
    w.close()
