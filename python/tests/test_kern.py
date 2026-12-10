"""Der Python-Kern muss genau wie common.js rechnen (Sollwerte: werkzeug/js_abgleich.py)."""

import json
from pathlib import Path

import pytest

from spiele import kern

JS = json.loads((Path(__file__).parent / "js_werte.json").read_text(encoding="utf-8"))
GRUND = JS["_grund"]
W = ["kaf5fe2e", "test", "bild3", "x1y2", "abc0123", "zz"]


@pytest.mark.parametrize(("text", "ohne", "mit"), GRUND["cyrb"])
def test_cyrb53(text, ohne, mit):
    assert kern.cyrb53(text) == ohne
    assert kern.cyrb53(text, kern.SECRET) == mit


@pytest.mark.parametrize(("teile", "folge"), GRUND["zufall"])
def test_seeded(teile, folge):
    rnd = kern.seeded(*teile)
    assert [rnd() for _ in range(5)] == folge


def test_shuffle():
    assert [kern.shuffle(list(range(12)), kern.seeded("m", w)) for w in W] == GRUND["misch"]


@pytest.mark.parametrize(("args", "code", "zeile"), GRUND["codes"])
def test_pruefcode(args, code, zeile):
    assert kern.make_code(*args) == code
    assert kern.result_line(*args) == zeile


@pytest.mark.parametrize(("liste", "tag"), GRUND["tags"])
def test_content_tag(liste, tag):
    assert kern.content_tag(liste) == tag


@pytest.mark.parametrize(("wort", "soll"), GRUND["wortcode"])
def test_word_code(wort, soll):
    wc = kern.word_code(wort)
    assert [wc.limit, wc.level, wc.set, wc.count] == [
        soll.get("limit"),
        soll.get("level"),
        soll.get("set"),
        soll.get("count"),
    ]


def test_runden_wie_js():
    assert [kern.js_round(x) for x in (0.5, 1.5, 2.5, -0.5, -1.5)] == GRUND["runden"]


def test_zeiten():
    assert kern.fmt_tenths(754) == "1:15,4"
    assert kern.parse_tenths("1:15,4") == 754
    assert kern.parse_tenths("1:75,4") is None
    assert kern.fmt_sec(65) == "1:05"


def test_ergebniszeilen_finden():
    spec = kern.Spec(
        id="quiz",
        parse=lambda f: {"f": f} if f == ["x"] else None,
        group=lambda r: "",
        sort_key=lambda r: 0,
        columns=[],
        cells=lambda r: [],
    )
    text = "Chat:\nBö Ü | Rätsel zz | x | 8XH6-SJIZ\nBö Ü | Rätsel zz | x | 8XH6-SJIA\n"
    gefunden = kern.parse_results(text, spec)
    assert [(r["name"], r["word"], r["valid"]) for r in gefunden] == [
        ("Bö Ü", "zz", True),
        ("Bö Ü", "zz", False),
    ]
