#!/usr/bin/env python3
"""Baut die Spiele aus src/ zu je einer eigenständigen HTML-Datei samt Kurzbeschreibung.

Jedes Spiel in src/games/<id>.html besteht aus Abschnitten, die mit einer Zeile
"@@name" beginnen (title, sub, known, genre, css, setup, rules, links, game, extra, js).
known (freiwillig) ist der bekannte Name des Vorbilds, z. B. Sudoku; er steht nur in der Übersicht
in Klammern hinter unserem Namen.
genre ist eines der GENRES; daraus entsteht zusätzlich die Übersicht uebersicht.txt/.html
(in der HTML-Übersicht mit dem Bild src/bilder/<id>.jpg je Spiel, erzeugt mit bilder.py).
In setup beschreiben {{levels:a|b|c}}, {{limit:Minuten}} (Standard-Zeitlimit),
{{set:Begriffe|Standardanzahl|eigene Datei}} und {{example:Wort|Erklärung}} die Ziffern im
Codewort. Sie erscheinen nicht auf der Startseite, sondern nur in <id>.txt für die Moderation.
Ergebnis: <Genre>/<id>.html und <Genre>/<id>.txt (ein Ordner je Genre, Name ohne Umlaute) – die HTML-Datei ohne
Netzwerkzugriffe. Im Projektordner liegt die Übersicht uebersicht.html/.txt.
(Die frühere Gestaltung ohne Ton – „Fassung I“ – liegt samt Quellen in alte_Fassung_I.zip.)
{{include:x.js}} fügt src/shared/x.js ein, {{text:x.txt}} den Inhalt von src/data/x.txt
als JavaScript-Zeichenkette (Fragen-, Begriffs-, Paar- und Quizdateien werden dabei geprüft).

Gestartet werden die gebauten Spiele mit start.py (siehe dort).

Aufruf: py build.py                 (Windows, alle Spiele)
        python3 build.py            (Linux, alle Spiele)
        python3 build.py kachelweg  (nur dieses, unter Windows py statt python3)
"""
import base64
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SRC = ROOT / "src"

# Genres in der Reihenfolge der Übersicht, mit kurzer Erklärung.
GENRES = {
    "Logik": "Rätsel, die man durch Nachdenken und Ausprobieren löst",
    "Wort": "Buchstaben und Begriffe",
    "Wissen": "Allgemeinwissen und Schätzen",
    "Gedächtnis": "Merken, wo was liegt",
    "Reaktion": "Schnell und richtig reagieren",
    "Geschicklichkeit": "Steuern, ausweichen, den Überblick behalten",
    "Weltraum": "Im All: schießen, ausweichen, Wellen überstehen",
}

def folder_of(genre):
    """Ordnername eines Genres: ohne Umlaute und ß (Gedächtnis → Gedaechtnis), damit es auf
    jedem Laufwerk, in Zip-Dateien und in Links ohne Probleme geht."""
    for a, b in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("Ä", "Ae"), ("Ö", "Oe"), ("Ü", "Ue"), ("ß", "ss")):
        genre = genre.replace(a, b)
    return genre


# Merkt dem Spiel das Standard-Zeitlimit; ohne dieses Element hat ein Spiel kein Zeitlimit.
LIMIT_HTML = '      <span id="limit" data-default="{0}" hidden></span>'

DESCRIPTION = """{title} – {sub}
Genre: {genre}
Datei: {folder}/{id}.html

Codewort
  Alle Zeichen erlaubt (z. B. „K@f-2!fe#5e“); gezählt werden nur Buchstaben a–z und Ziffern,
  alle anderen Zeichen (auch Leerzeichen, Umlaute, ß) fallen weg. Groß- und Kleinschreibung ist egal.
  Gleiches Codewort = gleiches Spiel für alle, also für jede Runde ein neues Wort nehmen.
  Die Ziffern legen die Einstellungen fest. Sie dürfen irgendwo im Wort stehen
  und werden der Reihe nach gelesen:

{digits}
Beispiel
  {example} = {example_text}

Dauerbetrieb
  Aufruf mit „?dauer“, z. B. {id}.html?dauer – nach dem Ergebnis führt der Knopf
  „Nächstes Spiel“ zurück zur Startseite (Name geleert, Codewort bleibt).
  Ohne „?dauer“ endet das Spiel wie gewohnt mit dem Ergebnis.

Aufruf aus dem Terminal (im Projektordner PY_999.01_Games)
  Windows und Linux mit Python (unter Linux python3 statt py):
    py start.py {id}
    py start.py {id} --dauer
  Linux mit Bash, im Standardbrowser öffnen:
    xdg-open {folder}/{id}.html
  Linux mit Bash, Dauerbetrieb (xdg-open kennt kein „?dauer“, darum den Browser direkt mit file://-Adresse):
    firefox "file://$PWD/{folder}/{id}.html?dauer"
  (google-chrome stürzt unter Ubuntu 26.04/GNOME 50 beim Start ab – fehlende GNOME-Einstellung
  „antialiasing“ –, unabhängig vom Spiel; darum hier Firefox.)
"""


def read(path):
    return path.read_text(encoding="utf-8").strip("\n")


def sections(text):
    parts, key = {}, None
    for line in text.splitlines():
        m = re.match(r"^@@(\w+)\s*(.*)$", line)
        if m:
            key = m.group(1)
            parts[key] = [m.group(2)] if m.group(2) else []
        elif key:
            parts[key].append(line)
    return {k: "\n".join(v).strip("\n") for k, v in parts.items()}


def parse_num(s):
    """Zahl in deutscher Schreibweise wie im Spiel (parseNum); None, wenn keine Zahl."""
    s = re.sub(r"[\s'’]", "", s)
    if not re.fullmatch(r"-?[\d.,]+", s):
        return None
    if "," in s:
        s = s.replace(".", "").replace(",", ".", 1)
    elif re.fullmatch(r"-?\d{1,3}(\.\d{3})+", s):
        s = s.replace(".", "")
    try:
        return float(s)
    except ValueError:
        return None


def check_questions(path, text):
    """Bricht mit Zeilennummer ab, wenn eine Fragezeile nicht dem Format entspricht."""
    count = 0
    for no, line in enumerate(text.splitlines(), 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = [x.strip() for x in line.split("|")]
        ans = parse_num(parts[1]) if len(parts) > 1 else None
        rng = parse_num(parts[2]) if len(parts) > 2 else abs(ans or 0) or 1
        if len(parts) > 3 or not parts[0] or ans is None or rng is None or rng <= 0:
            sys.exit(f"{path.relative_to(ROOT)}:{no}: ungültige Frage: {line}")
        count += 1
    return count


def check_terms(path, text):
    """Bricht mit Zeilennummer ab, wenn ein Begriff nicht erlaubt ist (wie parseTermText im Spiel)."""
    count = 0
    for no, line in enumerate(text.splitlines(), 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        for t in line.split(":", 1)[-1].split(","):
            term = re.sub(r"\s+", " ", t.strip().upper().replace("ß", "SS"))
            if not term:
                continue
            if len(term) > 30 or not re.fullmatch(r"[A-ZÄÖÜ]+(?:[ -][A-ZÄÖÜ]+)*", term):
                sys.exit(f"{path.relative_to(ROOT)}:{no}: ungültiger Begriff: {t.strip()}")
            count += 1
    return count


def data_lines(text):
    for no, line in enumerate(text.splitlines(), 1):
        line = line.strip()
        if line and not line.startswith("#"):
            yield no, line


def check_pairs(path, text):
    """Paarzeilen „Thema: A = B; C = D“ (wie parsePairText im Spiel)."""
    count = 0
    for no, line in data_lines(text):
        for p in line.split(":", 1)[-1].split(";"):
            if not p.strip():
                continue
            ab = [x.strip() for x in p.split("=")]
            if len(ab) != 2 or not all(ab) or max(map(len, ab)) > 40:
                sys.exit(f"{path.relative_to(ROOT)}:{no}: ungültiges Paar: {p.strip()}")
            count += 1
    return count


def check_quiz(path, text):
    """Quizzeilen „Frage | richtig | falsch …“ mit 1 bis 4 verschiedenen falschen Antworten."""
    count = 0
    for no, line in data_lines(text):
        parts = [x.strip() for x in line.split("|")]
        if not 3 <= len(parts) <= 6 or not all(parts) or len(set(parts[1:])) != len(parts) - 1:
            sys.exit(f"{path.relative_to(ROOT)}:{no}: ungültige Quizfrage: {line}")
        count += 1
    return count


def check_events(path, text):
    """Zeitstrahl: Zeilen „Ereignis | Jahr“ (Jahr ganzzahlig, vor Christus negativ)."""
    count = 0
    for no, line in data_lines(text):
        parts = [x.strip() for x in line.split("|")]
        if len(parts) != 2 or not parts[0] or not re.fullmatch(r"-?\d{1,4}", parts[1]):
            sys.exit(f"{path.relative_to(ROOT)}:{no}: ungültiges Ereignis: {line}")
        count += 1
    return count


def check_words(path, text):
    """Wortliste: nur Wörter aus Buchstaben (Umlaute erlaubt), mindestens 3 lang (wie parseWordList im Spiel)."""
    count = 0
    for no, line in data_lines(text):
        for w in re.split(r"[\s,]+", line):
            if not w:
                continue
            if not re.fullmatch(r"[A-ZÄÖÜa-zäöüß]{3,}", w):
                sys.exit(f"{path.relative_to(ROOT)}:{no}: ungültiges Wort: {w}")
            count += 1
    return count


def check_compare(path, text):
    """Vergleichsreihen „Frage | Sortierung | Einheit | Ding = Zahl; …“ mit mindestens 3 Dingen (wie parseCompareText im Spiel)."""
    count = 0
    for no, line in data_lines(text):
        parts = [x.strip() for x in line.split("|")]
        if len(parts) != 4 or not parts[0] or not parts[1]:
            sys.exit(f"{path.relative_to(ROOT)}:{no}: ungültige Reihe (4 Teile mit „|“ nötig): {line}")
        items = [p for p in parts[3].split(";") if p.strip()]
        for p in items:
            ab = [x.strip() for x in p.split("=")]
            if len(ab) != 2 or not ab[0] or len(ab[0]) > 40 or parse_num(ab[1]) is None:
                sys.exit(f"{path.relative_to(ROOT)}:{no}: ungültiger Eintrag: {p.strip()}")
        if len(items) < 3:
            sys.exit(f"{path.relative_to(ROOT)}:{no}: mindestens 3 Dinge je Reihe nötig: {line}")
        count += 1
    return count


def check_syllables(path, text):
    """Silbenwörter wie FENS-TER: 2 bis 4 Silben aus Großbuchstaben (wie parseSyllables im Spiel)."""
    count = 0
    for no, line in data_lines(text):
        for w in re.split(r"[\s,]+", line):
            if w and not re.fullmatch(r"[A-ZÄÖÜ]+(-[A-ZÄÖÜ]+){1,3}", w):
                sys.exit(f"{path.relative_to(ROOT)}:{no}: ungültiges Silbenwort: {w}")
            count += bool(w)
    return count


def check_proverbs(path, text):
    """Sprichwörter: höchstens 80 Zeichen, mindestens ein Wort mit 4 Buchstaben (für eine Lücke)."""
    count = 0
    for no, line in data_lines(text):
        if len(line) > 80 or not re.search(r"[A-Za-zÄÖÜäöüß]{4,}", line):
            sys.exit(f"{path.relative_to(ROOT)}:{no}: ungültiges Sprichwort: {line}")
        count += 1
    return count


def embed_text(name):
    path = SRC / "data" / name
    text = read(path)
    if name.startswith("schaetzfragen"):
        print(f"  {name}: {check_questions(path, text)} Fragen")
    elif name.startswith("begriffe"):
        print(f"  {name}: {check_terms(path, text)} Begriffe")
    elif name.startswith("paare"):
        print(f"  {name}: {check_pairs(path, text)} Paare")
    elif name.startswith("zeitstrahl"):
        print(f"  {name}: {check_events(path, text)} Ereignisse")
    elif name.startswith("woerter"):
        print(f"  {name}: {check_words(path, text)} Wörter")
    elif name.startswith("quiz"):
        print(f"  {name}: {check_quiz(path, text)} Fragen")
    elif name.startswith("vergleich"):
        print(f"  {name}: {check_compare(path, text)} Reihen")
    elif name.startswith("silben"):
        print(f"  {name}: {check_syllables(path, text)} Wörter")
    elif name.startswith("sprichwoerter"):
        print(f"  {name}: {check_proverbs(path, text)} Sprichwörter")
    return json.dumps(text, ensure_ascii=False).replace("</", "<\\/")


def includes(text):
    text = re.sub(r"\{\{include:([\w.]+)\}\}", lambda m: read(SRC / "shared" / m.group(1)), text)
    return re.sub(r"\{\{text:([\w.]+)\}\}", lambda m: embed_text(m.group(1)), text)


def describe(game_id, g, setup):
    """Kurzbeschreibung <id>.txt: welche Ziffer im Codewort was bedeutet."""
    levels = re.search(r"\{\{levels:([^}]*)\}\}", setup)
    limit = re.search(r"\{\{limit:(\d+)\}\}", setup)
    sets = re.search(r"\{\{set:([^}|]*)\|([^}|]*)\|([^}]*)\}\}", setup)
    example = re.search(r"\{\{example:([^}|]*)\|([^}]*)\}\}", setup)
    rows = []
    if limit:
        rows.append(("Zeitlimit in Minuten", ["0 = ohne Zeitlimit", "1–9 = so viele Minuten", f"ohne Ziffer: {limit.group(1)} Minuten"]))
    else:
        rows.append(("ohne Bedeutung", ["(dieses Spiel hat kein Zeitlimit; trotzdem eine Ziffer setzen,",
                                        " wenn danach noch eine folgt)"]))
    if levels:
        names = [x.strip() for x in levels.group(1).split("|")]
        rows.append(("Spielstärke", [f"{i} = {n}" for i, n in enumerate(names, 1)]
                     + ["0 = 1", f"größere Ziffer: {len(names)}", f"ohne Ziffer: {min(3, len(names))}"]))
    elif sets:
        rows.append(("ohne Bedeutung", ["(dieses Spiel hat keine Spielstärke; trotzdem eine Ziffer setzen)"]))
    if sets:
        noun, default, own = sets.groups()
        rows.append(("Satz", [f"0 = Standard-{noun}", f"1 = eigene {noun} aus src/data/{own}", "ohne Ziffer: Standard"]))
        rows.append(("Anzahl", [f"ohne Ziffern: {default}"]))
    digits = ""
    for no, (what, lines) in enumerate(rows, 1):
        head = f"{no}. Ziffer und folgende" if what == "Anzahl" else f"{no}. Ziffer"
        digits += f"  {head}: {what}\n" + "".join(f"       {x}\n" for x in lines)
    if not sets:
        digits += "  Weitere Ziffern werden nicht ausgewertet.\n"
    return DESCRIPTION.format(id=game_id, title=g["title"], sub=g["sub"], genre=g["genre"], folder=folder_of(g["genre"]), digits=digits,
                              example=example.group(1), example_text=example.group(2))


def build(game_file):
    g = sections(read(game_file))
    if g.get("genre") not in GENRES:
        sys.exit(f"{game_file.relative_to(ROOT)}: @@genre fehlt oder unbekannt (erlaubt: {', '.join(GENRES)})")
    setup = re.sub(r"\{\{limit:(\d+)\}\}", lambda m: LIMIT_HTML.format(m.group(1)), g.get("setup", ""))
    setup = re.sub(r"\s*\{\{(levels|set|example):[^}]*\}\}", "", setup).strip("\n")
    values = {
        "id": game_file.stem,
        "title": g["title"], "sub": g["sub"], "genre": g["genre"],
        "common_css": read(SRC / "common.css"), "css": g.get("css", ""),
        "setup": setup, "rules": g.get("rules", ""), "links": g.get("links", ""),
        "game": g.get("game", ""), "extra": g.get("extra", ""),
        "common_js": read(SRC / "common.js"), "js": includes(g.get("js", "")),
    }
    html = re.sub(r"\{\{(\w+)\}\}", lambda m: values[m.group(1)], read(SRC / "template.html"))
    # Ausgabe in den Ordner des Genres; alte Kopien (im Projektordner, in einem anderen Genre-Ordner,
    # falls das Genre geändert wurde, und frühere Dateien <id>_I.html/<id>_II.html) werden entfernt.
    folder = ROOT / folder_of(g["genre"])
    folder.mkdir(exist_ok=True)
    for old in [ROOT, *(ROOT / folder_of(x) for x in GENRES)]:
        for name in (f"{game_file.stem}_I.html", f"{game_file.stem}_II.html"):
            (old / name).unlink(missing_ok=True)
        if old != folder:
            for ext in (".html", ".txt"):
                (old / f"{game_file.stem}{ext}").unlink(missing_ok=True)
    out = folder / f"{game_file.stem}.html"
    out.write_text(html + "\n", encoding="utf-8")
    print(f"{out.relative_to(ROOT)}: {len(html.encode('utf-8')) // 1024} KB")
    (folder / f"{game_file.stem}.txt").write_text(describe(game_file.stem, g, g.get("setup", "")), encoding="utf-8")


OVERVIEW_HTML = """<!doctype html>
<html lang="de">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Spiele nach Genre</title>
<!-- Übersicht aller Spiele nach Genre. Erzeugt mit build.py – Änderungen dort bzw. in src/games/ machen.
     Jeder Abschnitt trägt data-genre und bekommt so die Farbe seines Genres (siehe src/common.css). -->
<style>
{css}
  main {{ max-width: 920px; }}  /* breiter als ein Spiel, damit drei Kacheln nebeneinander passen */
  h1 {{ font-size: 2.3rem; }}
  /* Sprungleiste zu den Genres */
  .nav {{ display: flex; flex-wrap: wrap; gap: 8px; margin: 0 0 22px; }}
  .nav a {{ text-decoration: none; }}
  .nav .genre {{ font-size: .9rem; padding: 5px 14px; transition: transform .15s; }}
  .nav a:hover .genre {{ transform: translateY(-2px); }}
  /* Ein Kasten je Genre mit farbigem Rand oben */
  .panel[data-genre] {{ border-top: 4px solid var(--accent); padding-top: 16px; scroll-margin-top: 12px; }}
  .head {{ display: flex; align-items: baseline; gap: 10px; flex-wrap: wrap; }}
  .head h2 {{ margin: 0; font-size: 1.3rem; color: var(--accent); }}
  .head .hint {{ margin: 0; }}
  /* Spiele als Kacheln mit Bild aus dem Spiel; beim Überfahren hebt sich die Kachel und das Bild zoomt.
     Oben der Link zum Spiel, unten der Link zum Dauerbetrieb (?dauer). */
  .games {{ display: grid; grid-template-columns: repeat(auto-fill, minmax(220px, 1fr)); gap: 14px; margin-top: 14px; }}
  .game {{ display: block; border: 1px solid var(--line); border-radius: 14px; overflow: hidden;
    background: var(--cell); color: var(--ink); text-decoration: none; box-shadow: 0 2px 6px rgba(20, 30, 60, .06);
    transition: transform .18s, box-shadow .18s, border-color .18s; }}
  .game:hover, .game:focus-within {{ transform: translateY(-4px); border-color: var(--accent);
    box-shadow: 0 12px 26px color-mix(in srgb, var(--accent) 28%, transparent); outline: none; }}
  .game .pic {{ overflow: hidden; aspect-ratio: 4 / 3; border-bottom: 1px solid var(--line); background: var(--well); }}
  .game img {{ display: block; width: 100%; height: 100%; object-fit: cover; object-position: top; transition: transform .35s; }}
  .game:hover img {{ transform: scale(1.06); }}
  .game b {{ display: block; padding: 10px 12px 0; color: var(--accent); font-size: 1.05rem; }}
  .game b small {{ color: var(--muted); font-size: .85rem; font-weight: 600; }}  /* bekannter Name des Vorbilds */
  .game span {{ display: block; padding: 0 12px 10px; color: var(--muted); font-size: .9rem; }}
  .game a {{ display: block; color: inherit; text-decoration: none; outline: none; }}
  .game a.dauer {{ border-top: 1px solid var(--line); padding: 8px 12px; color: var(--accent); font-size: .9rem; font-weight: 600; }}
  .game a.dauer::before {{ content: "↻ "; }}
  .game a.dauer:hover, .game a.dauer:focus-visible {{ background: color-mix(in srgb, var(--accent) 12%, transparent); }}
  .info {{ margin: 0 0 22px; }}
  .info code {{ font-size: .85rem; }}
</style>
</head>
<body>
<main>
  <h1>Spiele nach Genre</h1>
  <p class="sub">{count} Spiele – mit Ton (🔊 oben rechts im Spiel).</p>
  <div class="info">
    <p class="hint">„… · Dauer“ unten in jeder Kachel öffnet das Spiel im Dauerbetrieb (Aufruf mit „?dauer“). Dann führt der Knopf „Nächstes Spiel“ nach dem Ergebnis zurück zur Startseite
      (Name geleert, Codewort bleibt), z. B. für einen Stand, an dem nacheinander gespielt wird.
      Ohne „?dauer“ endet das Spiel wie gewohnt mit dem Ergebnis.</p>
    <p class="hint">Aus dem Terminal (im Projektordner PY_999.01_Games) mit Python, unter Windows
      und Linux gleich (unter Linux <code>python3</code> statt <code>py</code>):
      Übersicht <code>py start.py</code>,
      ein Spiel <code>py start.py quiz</code>,
      im Dauerbetrieb <code>py start.py quiz --dauer</code>,
      alle Spiele <code>py start.py --liste</code>.</p>
    <p class="hint">Unter Linux auch mit Bash und Firefox:
      Übersicht <code>firefox "file://$PWD/uebersicht.html"</code>,
      ein Spiel <code>firefox "file://$PWD/Wissen/quiz.html"</code>,
      im Dauerbetrieb <code>firefox "file://$PWD/Wissen/quiz.html?dauer"</code>.</p>
  </div>
  <nav class="nav">
{nav}
  </nav>
{groups}
</main>
</body>
</html>
"""


def picture(game_id, title):
    """Bild aus dem Spiel (src/bilder/<id>.jpg) als eingebettetes <img>, damit die Übersicht
    eine einzige Datei bleibt; fehlt das Bild, nur ein Hinweis (Kachel ohne Bild)."""
    path = SRC / "bilder" / f"{game_id}.jpg"
    if not path.exists():
        print(f"  Hinweis: {path.relative_to(ROOT)} fehlt – mit python3 bilder.py {game_id} erzeugen")
        return ""
    data = base64.b64encode(path.read_bytes()).decode("ascii")
    return f'<div class="pic"><img src="data:image/jpeg;base64,{data}" alt="{title} im Spiel" loading="lazy"></div>'


def overview():
    """uebersicht.txt und uebersicht.html: alle Spiele nach Genre geordnet."""
    games = []
    for f in sorted((SRC / "games").glob("*.html")):
        g = sections(read(f))
        # Titel mit bekanntem Namen des Vorbilds: für die Textfassung und für die Kachel
        known = f' ({g["known"]})' if g.get("known") else ""
        tile = f'{g["title"]} <small>({g["known"]})</small>' if known else g["title"]
        games.append((f.stem, g["title"], g["sub"], g.get("genre"), g["title"] + known, tile))
    txt, html, nav = ["Spiele nach Genre", "================="], [], []
    for genre, about in GENRES.items():
        mine = sorted((x for x in games if x[3] == genre), key=lambda x: x[1])
        if not mine:
            continue
        txt += ["", f"{genre} – {about}"] + [f"  {full:<44} {folder_of(genre)}/{gid}.html  ({s})" for gid, t, s, _, full, _ in mine]
        links = "\n".join(f'      <div class="game"><a href="{folder_of(genre)}/{gid}.html">{picture(gid, t)}<b>{tile}</b><span>{s}</span></a>'
                          f'<a class="dauer" href="{folder_of(genre)}/{gid}.html?dauer"'
                          f' title="Terminal: py start.py {gid} --dauer&#10;'
                          f'Linux mit Bash: firefox &quot;file://$PWD/{folder_of(genre)}/{gid}.html?dauer&quot;">{t} · Dauer</a></div>'
                          for gid, t, s, _, _, tile in mine)
        anchor = folder_of(genre).lower()
        nav.append(f'    <a href="#{anchor}" data-genre="{genre}"><span class="genre">{genre} · {len(mine)}</span></a>')
        html.append(f'  <section class="panel" id="{anchor}" data-genre="{genre}">\n'
                    f'    <div class="head"><h2>{genre}</h2><p class="hint">{about}</p></div>\n'
                    f'    <div class="games">\n{links}\n    </div>\n  </section>')
    txt += ["", "Dauerbetrieb",
            "  Aufruf mit „?dauer“, z. B. Wissen/quiz.html?dauer – nach dem Ergebnis führt der Knopf",
            "  „Nächstes Spiel“ zurück zur Startseite (Name geleert, Codewort bleibt).",
            "  Ohne „?dauer“ endet das Spiel wie gewohnt mit dem Ergebnis.",
            "  In uebersicht.html führt dahin der Link „… · Dauer“ unten in jeder Kachel.",
            "", "Aufruf aus dem Terminal (im Projektordner PY_999.01_Games)",
            "  Windows und Linux mit Python (unter Linux python3 statt py):",
            "    py start.py                Übersicht",
            "    py start.py quiz           ein Spiel",
            "    py start.py quiz --dauer   Dauerbetrieb",
            "    py start.py --liste        alle Spiele",
            "  Linux mit Bash, Übersicht mit Firefox öffnen:",
            "    firefox \"file://$PWD/uebersicht.html\"",
            "  Ein Spiel:",
            "    firefox \"file://$PWD/Wissen/quiz.html\"",
            "  Dauerbetrieb:",
            "    firefox \"file://$PWD/Wissen/quiz.html?dauer\"",
            "  (google-chrome stürzt unter Ubuntu 26.04/GNOME 50 beim Start ab – fehlende GNOME-Einstellung",
            "  „antialiasing“ –, unabhängig vom Spiel; darum hier Firefox.)"]
    (ROOT / "uebersicht.txt").write_text("\n".join(txt) + "\n", encoding="utf-8")
    (ROOT / "uebersicht.html").write_text(OVERVIEW_HTML.format(css=read(SRC / "common.css"), count=len(games),
                                                               nav="\n".join(nav), groups="\n".join(html)), encoding="utf-8")
    print("uebersicht.html, uebersicht.txt")


def main():
    names = sys.argv[1:]
    files = [SRC / "games" / f"{n}.html" for n in names] if names else sorted((SRC / "games").glob("*.html"))
    for f in files:
        if not f.exists():
            sys.exit(f"{f.relative_to(ROOT)} gibt es nicht")
        build(f)
    overview()


if __name__ == "__main__":
    main()
