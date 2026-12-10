"""generate(wort, stärke) jedes Spiels ergibt dasselbe wie in JavaScript (tests/js_werte.json).

UMFORMEN bringt das Python-Ergebnis in dieselbe JSON-Form wie der Ausdruck in
werkzeug/js_abgleich.py (stufen(...))."""

import json
from pathlib import Path

import pytest

from spiele import games
from spiele.games import begriffe, paarsuche, reihenfolge, schaetzen, vergleich, wortsuche
from spiele.texte import parse_num, value_text

JS = json.loads((Path(__file__).parent / "js_werte.json").read_text(encoding="utf-8"))


def _paare(d: dict) -> list:
    return [[k, v] for k, v in d.items()]


UMFORMEN = {
    "waage": lambda g: dict(zip(("weights", "targets", "solution"), g, strict=True)),
    "schiebe": lambda g: {"n": g[0], "board": g[1]},
    "rohrnetz": lambda g: g,
    "lichtstrahl": lambda g: {**g, "sol": _paare(g["sol"]), "start": _paare(g["start"])},
    "farbfluten": lambda g: g,
    "zahlenmauer": lambda g: g,
    "bruecken": lambda g: g,
    "kachelweg": lambda g: g,
    "ziffernsumme": lambda g: g,
    "neunerfeld": lambda g: g,
    "fadenlauf": lambda g: {**g, "wp": _paare(g["wp"])},
    "buchstabensalat": lambda g: g,
    "wortleiter": lambda g: g,
    "lueckentext": lambda g: g,
    "silbenbau": lambda g: g,
    "zeitstrahl": lambda g: g,
    "karte": lambda g: g,
    "blitzbild": lambda g: [{"at": _paare(r["at"]), "order": r["order"]} for r in g],
    "tonfolge": lambda g: g,
    "wegweiser": lambda g: g,
    "einkauf": lambda g: g,
    "farbwort": lambda g: g,
    "ampel": lambda g: g,
    "sortierband": lambda g: g,
}
MODULE = {spiel: games.modul(spiel) for spiel in UMFORMEN}

FAELLE = [(spiel, fall) for spiel in UMFORMEN for fall in JS[spiel]]


@pytest.mark.parametrize(
    ("spiel", "fall"), FAELLE, ids=[f"{s}-{f['w']}-{f['l']}" for s, f in FAELLE]
)
def test_generate_wie_js(spiel, fall):
    g = MODULE[spiel].generate(fall["w"], fall["l"])
    assert json.loads(json.dumps(UMFORMEN[spiel](g))) == fall["g"]


# ---------------------------------------------------------------- Spiele mit Fragen-/Begriffssatz
def _satz_fall(fall: dict, g: object) -> None:
    assert json.loads(json.dumps(g)) == fall["g"]


@pytest.mark.parametrize("fall", JS["begriffe"], ids=lambda f: f["w"])
def test_begriffe_wie_js(fall):
    s = begriffe.term_source(fall["w"])
    _satz_fall(fall, s if isinstance(s, str) else begriffe.generate(fall["w"], s))


@pytest.mark.parametrize("fall", JS["wortsuche"], ids=lambda f: f"{f['w']}-{f['l']}")
def test_wortsuche_wie_js(fall):
    s = wortsuche.word_set_source(fall["w"], fall["l"])
    _satz_fall(fall, s if isinstance(s, str) else wortsuche.generate(fall["w"], fall["l"], s))


def _satz_test(quelle, generate, mit_stufe: bool):
    def pruefen(fall):
        args = (fall["w"], fall["l"]) if mit_stufe else (fall["w"],)
        s = quelle(*args)
        _satz_fall(fall, s if isinstance(s, str) else generate(*args, s))

    return pruefen


SATZ = {
    "schaetzen": _satz_test(schaetzen.question_source, schaetzen.generate, False),
    "vergleich": _satz_test(vergleich.compare_source, vergleich.generate, False),
    "reihenfolge": _satz_test(reihenfolge.order_source, reihenfolge.generate, True),
    "paarsuche": _satz_test(paarsuche.pair_source, paarsuche.generate, False),
}
SATZ_FAELLE = [
    (spiel, fall)
    for spiel in SATZ
    for fall in (JS[spiel]["runden"] if spiel == "vergleich" else JS[spiel])
]


@pytest.mark.parametrize(
    ("spiel", "fall"),
    SATZ_FAELLE,
    ids=[f"{s}-{f['w']}-{f.get('l', '')}" for s, f in SATZ_FAELLE],
)
def test_satz_wie_js(spiel, fall):
    SATZ[spiel](fall)


def test_zahlen_wie_js():
    for s, v in JS["vergleich"]["zahlen"]:
        assert parse_num(s) == v, s
    for v, unit, t in JS["vergleich"]["texte"]:
        assert value_text(v, unit) == t, (v, unit)
