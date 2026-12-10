#!/usr/bin/env python3
"""Rechnet Sollwerte mit dem echten JavaScript der Browser-Fassung aus (für die Tests).

Die Python-Fassung soll für jedes Codewort genau dieselben Rätsel und Prüfcodes liefern
wie die HTML-Spiele. Dieses Werkzeug lädt den Skriptteil der gebauten Spiele
(``<Genre>/<id>.html``) in Google Chrome ohne Fenster, ruft dort die Funktionen auf
(``generate``, ``makeCode`` …) und schreibt die Ergebnisse nach ``tests/js_werte.json``.
Die Tests vergleichen die Python-Funktionen dann mit diesen Werten.

Aufruf (nach ``build.py`` und nach jedem neuen Spiel, das in FAELLE steht):
    python3 werkzeug/js_abgleich.py        (Windows: py werkzeug\\js_abgleich.py)
Benötigt: Google Chrome (Linux google-chrome, Windows chrome.exe).
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HIER = Path(__file__).resolve().parent.parent  # PY_999.01_Games/python
SPIELE = HIER.parent  # PY_999.01_Games
ZIEL = HIER / "tests" / "js_werte.json"

WOERTER = ["kaf5fe2e", "test", "bild3", "x1y2", "abc0123", "zz"]
# Codewörter mit Satz und Anzahl (3. Ziffer 0 = Standard, 1 = eigene Datei, 2 = ungültig)
SATZ_WOERTER = WOERTER + ["kaf8fe0e010", "a001", "a0013", "a0103", "a0099", "a02"]

# Je Spiel: JavaScript-Ausdruck, dessen Wert (als JSON) gespeichert wird. Im Ausdruck
# stehen alle Funktionen des Spiels zur Verfügung (generate, GAME, …) und W = WOERTER.
FAELLE = {
    "lichter": "W.flatMap((w) => [1, 2, 3, 4, 5].map((l) => { const g = generate(w, l);"
    " return { w, l, n: g.n, board: g.board, sols: solutions(g.board, g.n).length }; }))",
    "quiz": "({ std: STD_QUIZ.length, own: OWN_QUIZ.length, tagOwn: contentTag(OWN_QUIZ),"
    " runden: ['kaf5fe0e010', 'test', 'abc0003', 'q0007'].map((w) => { const s = quizSource(w);"
    " return { w, s: typeof s === 'string' ? s : { tag: s.tag, count: s.count },"
    " g: typeof s === 'string' ? null : generate(w, s) }; }),"
    " punkte: [0, 1000, 9999, 10000, 15000, 20000, 25000].map(answerPoints) })",
    "reaktion": "W.flatMap((w) => [1, 3, 5].map((l) => ({ w, l, g: generate(w, l) })))",
}


def stufen(levels: int, umformen: str = "g") -> str:
    """generate(w, l) für alle Wörter und Stärken 1 … levels; umformen wandelt das Ergebnis
    g in JSON-taugliche Form (Map/Set → Liste)."""
    return (
        f"W.flatMap((w) => [...Array({levels}).keys()].map((i) => {{ const l = i + 1, "
        f"g = generate(w, l); return {{ w, l, g: {umformen} }}; }}))"
    )


def satz(quelle: str, stufen: bool = False) -> str:
    """Spiele mit Fragen-/Begriffssatz: quelle(w[, l]) liefert den Satz oder einen Fehlertext,
    generate(w[, l], s) die Runde."""
    if stufen:
        return (
            "SW.flatMap((w) => [1, 2, 3, 4, 5].map((l) => { const s = "
            f"{quelle}(w, l); return {{ w, l, g: typeof s === 'string' ? s : generate(w, l, s) }};"
            " }))"
        )
    return (
        f"SW.map((w) => {{ const s = {quelle}(w);"
        " return { w, g: typeof s === 'string' ? s : generate(w, s) }; })"
    )


FAELLE.update(
    {
        "waage": stufen(5),
        "schiebe": stufen(5),
        "rohrnetz": stufen(5),
        "lichtstrahl": stufen(
            5, "({ ...g, goals: [...g.goals], sol: [...g.sol], start: [...g.start] })"
        ),
        "farbfluten": stufen(5),
        "zahlenmauer": stufen(5, "({ ...g, given: [...g.given] })"),
        "bruecken": stufen(5),
        "kachelweg": stufen(5, "({ ...g, path: [...g.path] })"),
        "ziffernsumme": stufen(5),
        "neunerfeld": stufen(5),
        "fadenlauf": stufen(5, "({ ...g, wp: [...g.wp] })"),
        "buchstabensalat": stufen(5),
        "wortleiter": stufen(5),
        "lueckentext": stufen(5),
        "silbenbau": stufen(5),
        "begriffe": "SW.map((w) => { const s = termSource(w);"
        " return { w, g: typeof s === 'string' ? s : generate(w, s) }; })",
        "wortsuche": "SW.flatMap((w) => [1, 2, 3, 4, 5].map((l) => {"
        " const s = wordSetSource(w, l);"
        " return { w, l, g: typeof s === 'string' ? s : generate(w, l, s) }; }))",
        "schaetzen": satz("questionSource"),
        "vergleich": "({ runden: " + satz("compareSource") + ","
        " zahlen: ['12.500', '3,5', '1.234,56', '-7', '1 234', \"1'000\", '1.2', '1.23', 'x', '',"
        " '1.234.567', '0,0001', '-0,5'].map((s) => [s, parseNum(s)]),"
        " texte: [[8849, 'm'], [3.7, 'Mio. Einwohner'], [1989, 'Jahr'], [-12.3456, ''],"
        " [1234567.891, 'km'], [0.0005, ''], [1000, ''], [999.9995, '']]"
        ".map(([v, u]) => [v, u, valueText(v, u)]) })",
        "reihenfolge": satz("orderSource", stufen=True),
        "zeitstrahl": stufen(5),
        "karte": stufen(5),
        "blitzbild": stufen(5, "g.map((r) => ({ at: [...r.at], order: r.order }))"),
        "tonfolge": stufen(5),
        "wegweiser": stufen(5),
        "einkauf": stufen(5),
        "paarsuche": satz("pairSource"),
        "farbwort": stufen(5),
        "ampel": stufen(5),
        "sortierband": stufen(5),
    }
)

# Echtzeit-Spiele: nur die Teile, die aus dem Codewort folgen (Wind, Bahnen, Wellen …)
FAELLE.update(
    {
        "seilakt": "W.flatMap((w) => [1, 2, 3, 4, 5].map((l) => { const f = makeWind(w, l);"
        " return { w, l, v: [0, 3, 6.5, 20, 100.25, 555.5, 2999].map(f) }; }))",
        "lochfahrt": "W.flatMap((w) => [1, 2, 3, 4, 5].map((l) =>"
        " ({ w, l, rows: [0, 1, 2, 3, 7, 40].map((k) => makeRow(w, l, k)) })))",
        # stapel: dort ist W die Schachtbreite, daher die Wörter ausgeschrieben
        "stapel": "({ spiele: " + json.dumps(WOERTER) + ".map((w) => { const g = makeGame(w);"
        " return { w, grid: g.grid, steine: Array.from({ length: 25 }, g.nextPiece),"
        " schutt: Array.from({ length: 8 }, g.rubbleRow) }; }),"
        " fall: Array.from({ length: 20 }, (_, i) => fallMs(i + 1)),"
        " stufe: [[0, 1], [59999, 1], [60000, 1], [125000, 3], [31000, 5]]"
        ".map(([ms, s]) => levelFor(ms, s)) })",
        "landung": "W.flatMap((w) => [1, 2, 3, 4, 5].map((l) => ({ w, l,"
        " t: [1, 4].map((r) => makeTerrain(w, l, r)),"
        " boden: [0, 13.5, 200, 399.9, 400].map((x) => groundAt(makeTerrain(w, l, 2), x)),"
        " sterne: makeStars(seeded('landung', w, 'sterne'), 60, VW, 300) })))",
        "bergbau": "W.flatMap((w) => [1, 2, 3, 4, 5].map((l) => { const m = [0, 2, 5].map((s) =>"
        " makeShift(w, l, s)); return { w, l, m,"
        " winde: [null, ...m[1].rocks.slice(0, 4)].map(reelSpeed) }; }))",
        "andocken": "W.flatMap((w) => [1, 2, 3, 4, 5].map((l) => {"
        " const a = [0, 1, 2, 5, 9].map((k) => makeApproach(w, l, k));"
        " return { w, l, a, port: a.map((x) => port(x, 7.5)) }; }))",
        "kometen": "W.flatMap((w) => [1, 2, 3, 4, 5].map((l) => ({ w, l,"
        " wellen: [1, 3].map((wave) => { const rnd = seeded('kometen', w, l, wave);"
        " const ship = { x: VW / 2, y: VH / 2 }; const out = [];"
        " const n = LEVELS[l].count + wave - 1, v = LEVELS[l].speed * waveSpeed(wave);"
        " while (out.length < n) { const c = makeComet(rnd, rnd() * VW, rnd() * VH, 3, v);"
        " if (wrapDist(c, ship) > 130) out.push(c); }"
        " const k = makeComet(rnd, 10, 20, 2, 50); return [out, k]; }),"
        " sterne: makeStars(seeded('kometen', w, 'sterne'), 70, VW, VH) })))",
        "kristallbrecher": "W.flatMap((w) => [1, 2, 3, 4, 5].map((l) => ({ w, l,"
        " m: [1, 2, 6].map((wave) => makeWall(w, l, wave)) })))",
        "meteore": "({ wolke: [0, 0.2, 0.45, 0.6, 0.8, 1.04, 1.1].map((a) => [cloudRadius(a),"
        " chainRadius(a)]), anzahl: [1, 4].map((w) => [1, 5].map((l) => waveCount(w, l))),"
        " m: W.flatMap((w) => [1, 2, 3, 4, 5].map((l) => { const cfg = LEVELS[l], wave = 2,"
        " rnd = seeded('meteore', w, l, wave), v = cfg.speed * waveSpeed(wave);"
        " const launch = (x, y, split, domes) => { const standing = DOMES.filter((_, i) =>"
        " domes[i]); const tx = standing.length && rnd() < 0.85 ? standing[randInt(rnd,"
        " standing.length)] : 10 + rnd() * (VW - 20); const dx = tx - x, dy = GROUND - y,"
        " len = Math.hypot(dx, dy); return { x0: x, y0: y, x, y, vx: (dx / len) * v,"
        " vy: (dy / len) * v, split }; }; const d = [true, true, false, true, false, true];"
        " const s = Array.from({ length: 12 }, () => { const sp = (0.6 + rnd() * 1.1) /"
        " waveSpeed(wave); const split = rnd() < cfg.split ? 120 + rnd() * 140 : null;"
        " return [sp, launch(10 + rnd() * (VW - 20), -8, split, d)]; });"
        " const leer = [0, 1, 2].map(() => launch(50, 200, null, DOMES.map(() => false)));"
        " return { w, l, s, leer }; })) })",
        "wurmloch": "({ sperre: [[0.3, 0.05, 0.2, 0.1], [2.1, -0.15, -0.3, 0.4],"
        " [4, 0.25, 0.9, 0.9]].map(([a, d, x, y]) => blocked({ a, d }, x, y)),"
        " anzahl: [1, 2, 7].map((s) => [sectionCount(s), sectionSpeed(s)]),"
        " m: W.flatMap((w) => [1, 2, 3, 4, 5].map((l) => { const cfg = LEVELS[l], sec = 3,"
        " rnd = seeded('wurmloch', w, l, sec); let lastWall = 9;"
        " const s = Array.from({ length: 16 }, (_, i) => { lastWall += 0.4 + (i % 3) * 0.3;"
        " const spawnIn = cfg.every / sectionSpeed(sec) * (0.7 + rnd() * 0.6); const x = rnd();"
        " let kind = x < cfg.wall ? 'wall' : x < cfg.wall + cfg.mine ? 'mine' : 'target';"
        " if (kind === 'wall' && lastWall < 0.9) kind = 'target';"
        " const ang = rnd() * 2 * Math.PI, rad = Math.sqrt(rnd()) * 0.7;"
        " const o = { kind, x: Math.cos(ang) * rad, y: Math.sin(ang) * rad, z: FAR, pz: FAR,"
        " a: rnd() * 2 * Math.PI, d: cfg.open + (rnd() - 0.5) * 0.2, spin: 0 };"
        " if (kind === 'wall') lastWall = 0; return [spawnIn, o]; });"
        " return { w, l, s }; })) })",
        "schwarm": "({ reihen: [3, 4, 5].map((rows) => makeSwarm(rows).map((e) => e.kind)),"
        " platz: [[0, 0, 0, 0], [7, 2, -12.5, 28]].map(([col, row, fx, fy]) =>"
        " slotOf({ col, row }, fx, fy)), art: [1, 2, 3, 4].map(waveMode),"
        " m: W.flatMap((w) => [1, 2, 3, 4, 5].map((l) => {"
        " const rnd = seeded('schwarm', w, l, 2), swarm = makeSwarm(LEVELS[l].rows);"
        " swarm.forEach((e, i) => { if (i % 3 === 1) e.alive = false; if (i % 7 === 0)"
        " e.dive = {}; }); const s = Array.from({ length: 12 }, () => {"
        " const cols = [...new Set(swarm.filter((e) => e.alive && !e.dive).map((e) => e.col))];"
        " const col = cols[randInt(rnd, cols.length)]; const low = swarm.filter((e) =>"
        " e.alive && !e.dive && e.col === col).reduce((a, b) => (b.row > a.row ? b : a));"
        " return [low.col, low.row]; }); return { w, l, s }; })) })",
        "sternenjaeger": "W.flatMap((w) => [1, 2, 3, 4, 5].map((l) => {"
        " const plan = [1, 3, 8].map((k) =>"
        " makeSector(w, l, k)); const sr = seeded('sternenjaeger', w, 'sterne');"
        " const near = makeStars(sr, 70, VW, VH), far = makeStars(sr, 50, VW, VH).map((s) =>"
        " ({ ...s, r: s.r * 0.6 })); return { w, l, plan, near, far,"
        " pos: plan[0].slice(0, 12).map((e, i) => enemyPos(e, 0.3 + i * 0.7, 1.07)) }; }))",
        "orbit": "W.flatMap((w) => [1, 2, 3, 4, 5].map((l) => { const a = [1, 2, 4].map((k) =>"
        " makeTask(w, l, k)); return { w, l, a, flug: [[-0.2, 150, 9], [0.3, 200, 9],"
        " [-0.6, 90, 1.4], [0.05, 260, 0.45]].map(([aim, pw, up]) => { const f = simulate(a[0],"
        " aim, pw, up); return [f.result, f.pts.length, f.pts[f.pts.length - 1]]; }) }; }))",
        "gluehwuermchen": "({ m: W.flatMap((w) => [1, 2, 5].map((r) =>"
        " ({ w, r, m: makeMaze(w, r) }))),"
        " tempo: [1, 2, 3, 4, 5].map((l) => [1, 3, 9].map((r) => guardSpeed(LEVELS[l], r))) })",
        "nebellabyrinth": "W.flatMap((w) => [1, 2, 3, 4, 5].map((l) =>"
        " ({ w, l, m: [1, 3, 6].map((r) => makeMaze(w, l, r)), zeit: roundTime(sizeOf(l, 6)) })))",
        "lichtschlange": stufen(5).replace("generate(w, l)", "[...makeWalls(w, l)]"),
        "murmelbahn": "({ bahnen: W.flatMap((w) => [1, 2, 3, 4, 5].map((l) =>"
        " ({ w, l, b: [0, 1, 3].map((k) => makeBoard(w, l, k)) }))),"
        " stoss: [[{ x: 10, y: 3, vx: 5, vy: -40 }, 4, [0, 0, 100, 0]],"
        " [{ x: 50, y: 50, vx: 30, vy: 0 }, 6, [55, 0, 55, 100]],"
        " [{ x: 0, y: 0, vx: 1, vy: 1 }, 6, [20, 20, 20, 20]]]"
        ".map(([p, r, w]) => { const hit = collide(p, r, w); return [r, w, hit, p]; }) })",
        "greifer": "({ koerbe: W.flatMap((w) => [1, 2, 3, 4, 5].map((l) =>"
        " ({ w, l, b: [0, 1, 2, 5, 30].map((k) => makeBasket(w, l, k)) }))),"
        " punkte: [[0, 72, false], [5.5, 72, true], [-20, 60, false], [17.9, 58, true],"
        " [30, 70, false], [12.5, 84, false]].map((a) => [a, catchPoints(...a)]) })",
    }
)

# Grundfunktionen aus common.js (stehen in jedem Spiel)
GRUND = (
    "({ cyrb: ['', 'a', 'Rätsel', 'Ö😀x', 'lichter|kaf5fe2e|2'].map((s) => [s, cyrb53(s), "
    "cyrb53(s, SECRET)]),"
    " zufall: [['a'], ['lichter', 'kaf5fe2e', 2], ['quiz', 'x', 'Standard']].map((p) => {"
    " const r = seeded(...p); return [p, [r(), r(), r(), r(), r()]]; }),"
    " misch: W.map((w) => shuffle([...Array(12).keys()], seeded('m', w))),"
    " codes: [['lichter', 'Anna', 'kaf5fe2e', ['Stärke 2', 'Limit 5 Min', 'gelöst 1:15,4',"
    " '12 Schaltungen', '0 Rücksetzer']], ['quiz', 'Bö Ü', 'zz', ['x']]].map((a) =>"
    " [a, makeCode(...a), resultLine(...a)]),"
    " tags: [[['a', 'b', ['c']]], [['Wie \"so\"?', 'ja/nein', ['ä\\\\b']]]]"
    ".map((l) => [l, contentTag(l)]),"
    " wortcode: ['kaf5fe2e012', 'abc', 'a1', 'a12', 'a1234'].map((w) => [w, wordCode(w)]),"
    " runden: [0.5, 1.5, 2.5, -0.5, -1.5].map(Math.round) })"
)


def chrome() -> str:
    for name in ("google-chrome", "chrome", "chromium"):
        if found := shutil.which(name):
            return found
    for base in (Path("C:/Program Files"), Path("C:/Program Files (x86)")):
        exe = base / "Google" / "Chrome" / "Application" / "chrome.exe"
        if exe.exists():
            return str(exe)
    sys.exit("Google Chrome nicht gefunden.")


def skript(spiel: str) -> str:
    """Skriptteil der gebauten HTML-Datei, ohne die Oberfläche (UI = null)."""
    datei = next(SPIELE.glob(f"*/{spiel}.html"))
    text = datei.read_text(encoding="utf-8")
    js = text[text.rindex("<script>") + len("<script>") : text.rindex("</script>")]
    js, n = re.subn(
        r"const UI = typeof document === \"undefined\" \? null :", "const UI = null &&", js
    )
    if n != 1:
        sys.exit(f"{datei}: Zeile „const UI = …“ nicht gefunden")
    return js


def seite() -> str:
    teile = [
        f"const W = {json.dumps(WOERTER)};",
        f"const SW = {json.dumps(SATZ_WOERTER)};",
        "const OUT = {};",
    ]
    for spiel, ausdruck in {"_grund": GRUND, **FAELLE}.items():
        quelle = skript("quiz" if spiel == "_grund" else spiel)
        teile.append(
            f"try {{ OUT[{json.dumps(spiel)}] = (function () {{\n{quelle}\nreturn {ausdruck};\n"
            f"}})(); }}"
            f" catch (e) {{ OUT[{json.dumps(spiel)}] = {{ FEHLER: String(e) + ' ' + e.stack }}; }}"
        )
    teile.append("document.body.textContent = JSON.stringify(OUT);")
    return (
        "<!doctype html><meta charset='utf-8'><body><script>\n" + "\n".join(teile) + "\n</script>"
    )


def main() -> int:
    with tempfile.TemporaryDirectory() as tmp:
        page = Path(tmp) / "abgleich.html"
        page.write_text(seite(), encoding="utf-8")
        out = subprocess.run(
            [
                chrome(),
                "--headless=new",
                "--disable-gpu",
                f"--user-data-dir={tmp}/profil",
                "--no-first-run",
                "--dump-dom",
                page.as_uri(),
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=120,
            check=False,
        ).stdout
    m = re.search(r"<body>(.*)</body>", out, re.S)
    if not m or not m[1].startswith("{"):
        sys.exit("Chrome hat kein Ergebnis geliefert:\n" + out[:2000])
    import html

    werte = json.loads(html.unescape(m[1]))
    fehler = {k: v["FEHLER"] for k, v in werte.items() if isinstance(v, dict) and "FEHLER" in v}
    if fehler:
        sys.exit("Fehler im JavaScript:\n" + "\n".join(f"{k}: {v}" for k, v in fehler.items()))
    ZIEL.parent.mkdir(exist_ok=True)
    ZIEL.write_text(json.dumps(werte, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"{ZIEL.relative_to(HIER)}: {', '.join(werte)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
