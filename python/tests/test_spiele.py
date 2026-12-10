"""Die Spiele erzeugen für jedes Codewort dasselbe wie die Browser-Fassung und lassen sich
ohne Bildschirm einmal durchspielen."""

import json
import os
from dataclasses import asdict
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["SPIELE_STUMM"] = "1"

from PySide6.QtWidgets import QApplication  # noqa: E402

from spiele import games, kern, quellen  # noqa: E402
from spiele.games import lichter, quiz, reaktion  # noqa: E402
from spiele.rahmen import SpielFenster  # noqa: E402

JS = json.loads((Path(__file__).parent / "js_werte.json").read_text(encoding="utf-8"))


# ---------------------------------------------------------------- Logik gleich wie in JS
@pytest.mark.parametrize("fall", JS["lichter"], ids=lambda f: f"{f['w']}-{f['l']}")
def test_lichter_wie_js(fall):
    n, board = lichter.generate(fall["w"], fall["l"])
    assert (n, board) == (fall["n"], fall["board"])
    assert len(lichter.solutions(board, n)) == fall["sols"]


def test_quiz_wie_js():
    soll = JS["quiz"]
    std, own = quiz.saetze()
    assert (len(std), len(own)) == (soll["std"], soll["own"])
    assert kern.content_tag([list(f) for f in own]) == soll["tagOwn"]
    for runde in soll["runden"]:
        src = quiz.quiz_source(runde["w"])
        if isinstance(runde["s"], str):
            assert src == runde["s"]
            continue
        assert not isinstance(src, str)
        assert {"tag": src.tag, "count": src.count} == runde["s"]
        assert [asdict(r) for r in quiz.generate(runde["w"], src)] == runde["g"]
    punkte = [0, 1000, 9999, 10000, 15000, 20000, 25000]
    assert [quiz.answer_points(ms) for ms in punkte] == soll["punkte"]


@pytest.mark.parametrize("fall", JS["reaktion"], ids=lambda f: f"{f['w']}-{f['l']}")
def test_reaktion_wie_js(fall):
    show, ziele = reaktion.generate(fall["w"], fall["l"])
    assert {"show": show, "list": [asdict(z) for z in ziele]} == fall["g"]


# ---------------------------------------------------------------- Quellen
def test_quellen_lesen():
    q = quellen.quelle("lichter")
    assert (q.title, q.genre, q.limit_default) == ("Lichterfeld", "Logik", 3)
    assert len(q.level_names) == 5 and q.rules
    assert len(quellen.alle()) == 52
    assert quellen.quelle("reaktion").limit_default is None


# ---------------------------------------------------------------- Durchspielen ohne Bildschirm
@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def fenster(game_id: str) -> SpielFenster:
    mod = games.modul(game_id)
    return SpielFenster(quellen.quelle(game_id), mod.SPEC, mod.Feld, dauer=True)


def starten(w: SpielFenster, name: str, wort: str) -> None:
    w.name_edit.setText(name)
    w.word_edit.setText(wort)
    w._start()


def zeile_pruefen(w: SpielFenster, spec: kern.Spec) -> kern.Record:
    gefunden = kern.parse_results(w.result.text(), spec)
    assert len(gefunden) == 1 and gefunden[0]["valid"]
    return gefunden[0]


def test_startseite_prueft_eingaben(app):
    w = fenster("lichter")
    starten(w, "", "abc")
    assert "Namen" in w.setup_err.text()
    starten(w, "Anna", "123")
    assert "Buchstaben" in w.setup_err.text()
    assert w.seiten.currentIndex() == 0


def test_lichter_loesen(app):
    w = fenster("lichter")
    starten(w, "Anna", "Kaf5fe2e")  # 5 Minuten, Stärke 2
    feld = w.feld
    assert w.seiten.currentIndex() == 1 and feld.n == 5
    for i in lichter.solutions(feld.start_board, feld.n)[0]:
        feld.cells[i].click()
    assert not feld.playing
    r = zeile_pruefen(w, lichter.SPEC)
    assert (r["level"], r["limit"], r["solved"], r["backs"]) == (2, 5, True, 0)


def test_quiz_beantworten(app):
    w = fenster("quiz")
    starten(w, "Bo", "q0003")
    feld = w.feld
    for runde in feld.qs:
        feld._pick(runde.answers.index(runde.right))
        feld._weiter()
    r = zeile_pruefen(w, quiz.SPEC)
    assert (r["right"], r["total"], r["count"], r["set"]) == (3, 3, 3, "Standard")
    assert r["points"] > 150


def test_quiz_falsches_codewort(app):
    w = fenster("quiz")
    starten(w, "Bo", "q002")  # 3. Ziffer 2: diesen Satz gibt es nicht
    assert w.seiten.currentIndex() == 0 and "passt nicht" in w.setup_err.text()


def test_reaktion_durchlaufen(app):
    w = fenster("reaktion")
    starten(w, "Cy", "x0100")  # Stärke 1
    feld = w.feld
    for _ in range(3):
        feld._countdown()
    assert feld.playing
    while feld.playing:
        feld._appear()
        feld.treffer()
    r = zeile_pruefen(w, reaktion.SPEC)
    assert (r["level"], r["hits"], r["total"]) == (1, 25, 25)


def test_pruefseite_rangliste(app):
    w = fenster("lichter")
    zeilen = [
        kern.result_line(
            "lichter",
            "Anna",
            "x",
            ["Stärke 2", "ohne Limit", "gelöst 1:00,0", "9 Schaltungen", "0 Rücksetzer"],
        ),
        kern.result_line(
            "lichter",
            "Bo",
            "x",
            ["Stärke 2", "ohne Limit", "gelöst 0:50,0", "12 Schaltungen", "1 Rücksetzer"],
        ),
        "Mo | Rätsel x | Stärke 2 | ohne Limit | gelöst 0:10,0 | 1 Schaltungen | 0 Rücksetzer"
        " | AAAA-AAAA",
    ]
    w.verify_in.setPlainText("\n".join(zeilen))
    w._pruefen()
    from PySide6.QtWidgets import QTableWidget

    tbl = w.verify.findChildren(QTableWidget)[0]
    namen = [tbl.item(i, 1).text() for i in range(tbl.rowCount())]
    plaetze = [tbl.item(i, 0).text() for i in range(tbl.rowCount())]
    assert namen == ["Bo", "Anna", "Mo"] and plaetze == ["1", "2", "–"]
