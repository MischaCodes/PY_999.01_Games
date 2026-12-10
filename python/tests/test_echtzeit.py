"""Echtzeit-Spiele: was aus dem Codewort folgt, ist wie in JavaScript (tests/js_werte.json)."""

import json
from pathlib import Path

import pytest

from spiele import kern
from spiele.games import (
    andocken,
    bergbau,
    gluehwuermchen,
    greifer,
    kometen,
    kristallbrecher,
    landung,
    lichtschlange,
    lochfahrt,
    meteore,
    murmelbahn,
    nebellabyrinth,
    orbit,
    schwarm,
    seilakt,
    stapel,
    sternenjaeger,
    wurmloch,
)
from spiele.leinwand import make_stars

JS = json.loads((Path(__file__).parent / "js_werte.json").read_text(encoding="utf-8"))


def _id(f: dict) -> str:
    return f"{f['w']}-{f['l']}"


@pytest.mark.parametrize("fall", JS["seilakt"], ids=_id)
def test_seilakt_wind_wie_js(fall):
    wind = seilakt.make_wind(fall["w"], fall["l"])
    ms = [0, 3, 6.5, 20, 100.25, 555.5, 2999]
    assert [wind(m) for m in ms] == pytest.approx(fall["v"], rel=1e-12, abs=1e-12)


@pytest.mark.parametrize("fall", JS["lochfahrt"], ids=_id)
def test_lochfahrt_reihen_wie_js(fall):
    rows = [lochfahrt.make_row(fall["w"], fall["l"], k) for k in (0, 1, 2, 3, 7, 40)]
    assert rows == fall["rows"]


@pytest.mark.parametrize("fall", JS["greifer"]["koerbe"], ids=_id)
def test_greifer_koerbe_wie_js(fall):
    assert [greifer.make_basket(fall["w"], fall["l"], k) for k in (0, 1, 2, 5, 30)] == fall["b"]


def test_greifer_punkte_wie_js():
    for args, erwartet in JS["greifer"]["punkte"]:
        assert greifer.catch_points(*args) == erwartet


@pytest.mark.parametrize("fall", JS["murmelbahn"]["bahnen"], ids=_id)
def test_murmelbahn_bahnen_wie_js(fall):
    bahnen = [murmelbahn.make_board(fall["w"], fall["l"], k) for k in (0, 1, 3)]
    assert bahnen == fall["b"]


def test_murmelbahn_abprall_wie_js():
    starts = [
        {"x": 10, "y": 3, "vx": 5, "vy": -40},
        {"x": 50, "y": 50, "vx": 30, "vy": 0},
        {"x": 0, "y": 0, "vx": 1, "vy": 1},
    ]
    for p, (r, w, hit, erwartet) in zip(starts, JS["murmelbahn"]["stoss"], strict=True):
        assert murmelbahn.collide(p, r, w) == hit
        assert p == pytest.approx(erwartet)


@pytest.mark.parametrize("fall", JS["lichtschlange"], ids=_id)
def test_lichtschlange_mauern_wie_js(fall):
    assert lichtschlange.make_walls(fall["w"], fall["l"]) == fall["g"]


@pytest.mark.parametrize("fall", JS["stapel"]["spiele"], ids=lambda f: f["w"])
def test_stapel_folgen_wie_js(fall):
    g = stapel.Spiel(fall["w"])
    assert g.grid == fall["grid"]
    assert [g.next_piece() for _ in range(25)] == fall["steine"]
    assert [g.rubble_row() for _ in range(8)] == fall["schutt"]


def test_stapel_tempo_wie_js():
    assert [stapel.fall_ms(i + 1) for i in range(20)] == JS["stapel"]["fall"]
    stufen = [(0, 1), (59999, 1), (60000, 1), (125000, 3), (31000, 5)]
    assert [stapel.level_for(ms, s) for ms, s in stufen] == JS["stapel"]["stufe"]


def test_stapel_reihen_abraeumen():
    grid = [[0] * stapel.W for _ in range(stapel.H)]
    grid[-1] = [stapel.RUBBLE] * stapel.W
    grid[-2] = [1] * stapel.W
    grid[-3] = [1] * (stapel.W - 1) + [0]
    assert stapel.clear_rows(grid) == (2, 1)
    assert grid[-1] == [1] * (stapel.W - 1) + [0]
    assert stapel.score_for(2, 1, 3) == (250 + 50) * 3


@pytest.mark.parametrize("fall", JS["nebellabyrinth"], ids=_id)
def test_nebellabyrinth_wie_js(fall):
    mod = nebellabyrinth
    assert [mod.make_maze(fall["w"], fall["l"], r) for r in (1, 3, 6)] == fall["m"]
    assert mod.round_time(mod.size_of(fall["l"], 6)) == fall["zeit"]


@pytest.mark.parametrize("fall", JS["gluehwuermchen"]["m"], ids=lambda f: f"{f['w']}-{f['r']}")
def test_gluehwuermchen_labyrinth_wie_js(fall):
    assert gluehwuermchen.make_maze(fall["w"], fall["r"]) == fall["m"]


def test_gluehwuermchen_tempo_wie_js():
    mod = gluehwuermchen
    tempo = [mod.guard_speed(mod.LEVELS[lv], r) for lv in range(1, 6) for r in (1, 3, 9)]
    erwartet = [v for zeile in JS["gluehwuermchen"]["tempo"] for v in zeile]
    assert tempo == pytest.approx(erwartet)


@pytest.mark.parametrize("fall", JS["landung"], ids=_id)
def test_landung_gelaende_wie_js(fall):
    w, lv = fall["w"], fall["l"]
    assert [landung.make_terrain(w, lv, r) for r in (1, 4)] == fall["t"]
    t2 = landung.make_terrain(w, lv, 2)
    boden = [landung.ground_at(t2, x) for x in (0, 13.5, 200, 399.9, 400)]
    assert boden == pytest.approx(fall["boden"])
    sterne = make_stars(kern.seeded("landung", w, "sterne"), 60, landung.VW, 300)
    assert sterne == fall["sterne"]


@pytest.mark.parametrize("fall", JS["bergbau"], ids=_id)
def test_bergbau_schichten_wie_js(fall):
    m = [bergbau.make_shift(fall["w"], fall["l"], s) for s in (0, 2, 5)]
    assert m == fall["m"]
    winde = [bergbau.reel_speed(r) for r in [None, *m[1]["rocks"][:4]]]
    assert winde == pytest.approx(fall["winde"])


@pytest.mark.parametrize("fall", JS["andocken"], ids=_id)
def test_andocken_anfluege_wie_js(fall):
    a = [andocken.make_approach(fall["w"], fall["l"], k) for k in (0, 1, 2, 5, 9)]
    assert a == fall["a"]
    assert [andocken.port(x, 7.5) for x in a] == fall["port"]


@pytest.mark.parametrize("fall", JS["orbit"], ids=_id)
def test_orbit_aufgaben_wie_js(fall):
    a = [orbit.make_task(fall["w"], fall["l"], k) for k in (1, 2, 4)]
    assert a == fall["a"]
    schuesse = [(-0.2, 150, 9), (0.3, 200, 9), (-0.6, 90, 1.4), (0.05, 260, 0.45)]
    for (aim, pw, up), (res, n, last) in zip(schuesse, fall["flug"], strict=True):
        f = orbit.simulate(a[0], aim, pw, up)
        assert (f["result"], len(f["pts"])) == (res, n)
        assert f["pts"][-1] == pytest.approx(last)


def _flach(c: dict) -> list[float]:
    return [c["x"], c["y"], c["vx"], c["vy"], c["rot"], c["spin"], *c["shape"]]


@pytest.mark.parametrize("fall", JS["kometen"], ids=_id)
def test_kometen_wellen_wie_js(fall):
    ship = {"x": kometen.VW / 2, "y": kometen.VH / 2}
    for wave, (js_wave, js_k) in zip((1, 3), fall["wellen"], strict=True):
        comets, rnd = kometen.new_wave(fall["w"], fall["l"], wave, ship)
        assert len(comets) == len(js_wave)
        for c, j in zip(comets, js_wave, strict=True):
            assert _flach(c) == pytest.approx(_flach(j))
        assert _flach(kometen.make_comet(rnd, 10, 20, 2, 50)) == pytest.approx(_flach(js_k))
    sterne = make_stars(kern.seeded("kometen", fall["w"], "sterne"), 70, kometen.VW, kometen.VH)
    assert sterne == fall["sterne"]


@pytest.mark.parametrize("fall", JS["kristallbrecher"], ids=_id)
def test_kristallbrecher_waende_wie_js(fall):
    m = [kristallbrecher.make_wall(fall["w"], fall["l"], wave) for wave in (1, 2, 6)]
    assert m == fall["m"]


def test_meteore_wolken_wie_js():
    js = JS["meteore"]
    ages = [0, 0.2, 0.45, 0.6, 0.8, 1.04, 1.1]
    got = [x for a in ages for x in (meteore.cloud_radius(a), meteore.chain_radius(a))]
    assert got == pytest.approx([x for pair in js["wolke"] for x in pair])
    assert [[meteore.wave_count(w, s) for s in (1, 5)] for w in (1, 4)] == js["anzahl"]


@pytest.mark.parametrize("fall", JS["meteore"]["m"], ids=_id)
def test_meteore_anflug_wie_js(fall):
    cfg, wave = meteore.LEVELS[fall["l"]], 2
    rnd = kern.seeded("meteore", fall["w"], fall["l"], wave)
    d = [True, True, False, True, False, True]
    for sp, m in fall["s"]:
        got_sp, got = meteore.spawn(rnd, cfg, wave, d)
        assert got_sp == pytest.approx(sp)
        assert _werte(got) == pytest.approx(_werte(m))
    v = cfg["speed"] * meteore.wave_speed(wave)
    leer = [meteore.launch(rnd, 50, 200, None, [False] * 6, v) for _ in range(3)]
    assert [_werte(m) for m in leer] == [pytest.approx(_werte(m)) for m in fall["leer"]]


def _werte(m: dict) -> list[float]:
    """Meteor als flache Zahlenliste (split None → -1)."""
    return [-1 if m[k] is None else m[k] for k in ("x0", "y0", "x", "y", "vx", "vy", "split")]


def test_wurmloch_sperren_wie_js():
    js = JS["wurmloch"]
    faelle = [(0.3, 0.05, 0.2, 0.1), (2.1, -0.15, -0.3, 0.4), (4, 0.25, 0.9, 0.9)]
    assert [wurmloch.blocked({"a": a, "d": d}, x, y) for a, d, x, y in faelle] == js["sperre"]
    got = [[wurmloch.section_count(s), wurmloch.section_speed(s)] for s in (1, 2, 7)]
    assert [x for p in got for x in p] == pytest.approx([x for p in js["anzahl"] for x in p])


@pytest.mark.parametrize("fall", JS["wurmloch"]["m"], ids=_id)
def test_wurmloch_dinge_wie_js(fall):
    cfg, sec = wurmloch.LEVELS[fall["l"]], 3
    rnd = kern.seeded("wurmloch", fall["w"], fall["l"], sec)
    last_wall = 9.0
    for i, (sp, o) in enumerate(fall["s"]):
        last_wall += 0.4 + (i % 3) * 0.3
        got_sp, got = wurmloch.spawn_thing(rnd, cfg, sec, last_wall)
        if got["kind"] == "wall":
            last_wall = 0
        assert got["kind"] == o["kind"]
        keys = ("x", "y", "z", "a", "d")
        assert [got_sp, *(got[k] for k in keys)] == pytest.approx([sp, *(o[k] for k in keys)])


def test_schwarm_formation_wie_js():
    js = JS["schwarm"]
    assert [[e["kind"] for e in schwarm.make_swarm(r)] for r in (3, 4, 5)] == js["reihen"]
    plaetze = [(0, 0, 0, 0), (7, 2, -12.5, 28)]
    got = [schwarm.slot_of({"col": c, "row": r}, fx, fy) for c, r, fx, fy in plaetze]
    assert [list(x) for x in got] == js["platz"]
    assert [schwarm.wave_mode(w) for w in (1, 2, 3, 4)] == js["art"]


@pytest.mark.parametrize("fall", JS["schwarm"]["m"], ids=_id)
def test_schwarm_schuetzen_wie_js(fall):
    rnd = kern.seeded("schwarm", fall["w"], fall["l"], 2)
    swarm = schwarm.make_swarm(schwarm.LEVELS[fall["l"]]["rows"])
    for i, e in enumerate(swarm):
        if i % 3 == 1:
            e["alive"] = False
        if i % 7 == 0:
            e["dive"] = {"x": 0}
    got = []
    for _ in fall["s"]:
        low = schwarm.pick_shooter(rnd, swarm)
        got.append([low["col"], low["row"]])
    assert got == fall["s"]


@pytest.mark.parametrize("fall", JS["sternenjaeger"], ids=_id)
def test_sternenjaeger_sektoren_wie_js(fall):
    plan = [sternenjaeger.make_sector(fall["w"], fall["l"], k) for k in (1, 3, 8)]
    assert plan == fall["plan"]
    near, far = sternenjaeger.make_sky(fall["w"])
    assert (near, far) == (fall["near"], fall["far"])
    pos = [sternenjaeger.enemy_pos(e, 0.3 + i * 0.7, 1.07) for i, e in enumerate(plan[0][:12])]
    assert [x for p in pos for x in p] == pytest.approx([x for p in fall["pos"] for x in p])
