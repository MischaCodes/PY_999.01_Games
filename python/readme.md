# Spiele in Python

Python-Fassung der Spiele aus `PY_999.01_Games` mit PySide6. Sie läuft unter Windows 11 und
Linux. Die HTML-Fassung (`../<Genre>/<id>.html`, gebaut mit `../build.py`) bleibt
unverändert daneben bestehen.

Gleiches Codewort ergibt in beiden Fassungen dasselbe Rätsel, und die Prüfcodes stimmen
überein. Ergebniszeilen aus Browser und Python lassen sich deshalb auf derselben Prüfseite
gemeinsam werten.

Stand: alle 52 Spiele umgesetzt, auch die Echtzeit-Spiele (Geschick und Weltraum). Was dort
aus dem Codewort folgt (Wände, Labyrinthe, Flugpläne, Sterne), ist dasselbe wie im Browser.
Funken und andere reine Bildeffekte würfelt jede Fassung für sich, wie `Math.random` im
Browser.

## Einrichten

Windows (PowerShell):

```powershell
py -m venv .venv
.venv\Scripts\pip install PySide6 pytest ruff
```

Linux:

```bash
python3 -m venv .venv
.venv/bin/pip install PySide6 pytest ruff
```

## Starten

```powershell
.venv\Scripts\python main.py               # Windows: Spielauswahl
.venv\Scripts\python main.py quiz          # ein Spiel direkt
.venv\Scripts\python main.py quiz --dauer  # Dauerbetrieb mit „Nächstes Spiel“
```

Unter Linux `.venv/bin/python` statt `.venv\Scripts\python`.

## Aufbau

| Datei | Inhalt | Gegenstück in der HTML-Fassung |
| --- | --- | --- |
| `spiele/kern.py` | Zufall, Codewort, Ergebniszeile, Prüfcode (ohne Oberfläche) | `src/common.js`, Teil 1 |
| `spiele/rahmen.py` | Fenster mit Start-, Spiel-, Ergebnis- und Prüfseite, Uhr, Farben | `src/common.js` (UI), `src/common.css`, `src/template.html` |
| `spiele/ton.py` | Klänge als berechnete WAV-Daten | `SFX` in `src/common.js` |
| `spiele/bausteine.py` | `Raetsel` (Spielfeld mit Kopfzeile und Uhr), Lösungstabelle, Standard-Wertungen, `Leinwand`, `Fluss`, `SortierListe` | gemeinsame Teile der Spiele |
| `spiele/leinwand.py` | Echtzeit-Spiele: `EchtzeitFeld` (Spielschleife, gehaltene Tasten und Knöpfe, Werte-Zeile), `Spielflaeche` (skaliert die Einheiten auf das Fenster), Zeichenhilfen, Sterne, Funken | `src/shared/canvas.js` |
| `spiele/texte.py` | Begriffe, Wortlisten und Vergleichsreihen aus `src/data/`, deutscher Sortierschlüssel | `src/shared/terms.js`, `words.js`, `compare.js` |
| `spiele/quellen.py` | Titel, Regeln, Stärken aus `src/games/<id>.html`, Daten aus `src/data/` | `build.py` |
| `spiele/games/<id>.py` | ein Spiel, oben Logik, unten Oberfläche | `src/games/<id>.html` |
| `main.py` | Spielauswahl und Direktstart | `uebersicht.html`, `start.py` |
| `werkzeug/js_abgleich.py` | rechnet Sollwerte mit dem echten JavaScript in Chrome aus | |
| `tests/test_kern.py` | Kern gegen die Sollwerte | |
| `tests/test_stufen.py` | `generate(wort, stärke)` jedes Rätsels gegen die Sollwerte | |
| `tests/test_spiele.py` | weitere Logik gegen die Sollwerte, einmal durchspielen | |
| `tests/test_echtzeit.py` | Echtzeit-Spiele: Wände, Labyrinthe, Flugpläne usw. gegen die Sollwerte | |
| `tests/test_rauch.py` | jedes Spiel öffnen, starten, zeichnen, abbrechen | |

Texte (Titel, Regeln, Namen der Stärken) gibt es nur einmal, in `src/games/<id>.html`.

### Was beim Übertragen aus JavaScript zu beachten ist

- **32-Bit-Rechnung:** `Math.imul`, `>>>` und `| 0` rechnen in JavaScript mit 32 Bit,
  Python-Ganzzahlen sind unbegrenzt. `kern.imul`, `kern.u32` und `kern.i32` bilden das nach.
- **Runden:** `Math.round(2.5)` ist 3, Pythons `round(2.5)` ist 2. Deshalb `kern.js_round`.
- **Zeichen zählen:** `charCodeAt` zählt UTF-16-Einheiten, ein Emoji zählt dort doppelt.
  Deshalb `kern.utf16_units`.
- **Reihenfolge der Zufallszahlen:** Jeder `rnd()`-Aufruf muss in derselben Reihenfolge
  stehen wie im JavaScript, sonst entsteht ein anderes Rätsel.
- **Sortieren:** `compare(a, b)` in JavaScript wird in Python ein Sortierschlüssel
  (`sort_key`). Beide Sortierungen sind stabil.
- **Objektliterale:** In `{ a: rnd(), b: rnd() }` wertet JavaScript die Felder von links nach
  rechts aus. In Python die Werte vorher in dieser Reihenfolge in Variablen holen.
- **Rest bei negativen Zahlen:** `%` in JavaScript behält das Vorzeichen des Dividenden,
  Pythons `%` das des Divisors. Wo das zählt, `math.fmod` nehmen.
- **Set und Map:** Beide merken sich die Einfügereihenfolge. In Python entspricht das einem
  `dict` (z. B. `dict.fromkeys(...)` als geordnete Menge), nicht `set`.

## Ein Spiel hinzufügen

1. `spiele/games/<id>.py` anlegen. Muster für ein Rätsel ist `bruecken.py`
   (`class Feld(Raetsel)`), für ein Echtzeit-Spiel `kometen.py` (`class Feld(EchtzeitFeld)`).
   Oben stehen die Logik und `SPEC` (Ergebniszeile und Rangliste), unten die Oberfläche.
2. `<id>` in `UMGESETZT` in `spiele/games/__init__.py` eintragen.
3. In `werkzeug/js_abgleich.py` unter `FAELLE` einen Ausdruck für das Spiel ergänzen, dann
   `python werkzeug/js_abgleich.py` aufrufen. Das braucht Google Chrome.
4. Tests ergänzen. Rätsel kommen in `tests/test_stufen.py` oder `tests/test_spiele.py`,
   Echtzeit-Spiele in `tests/test_echtzeit.py`. Den Rauchtest bekommt jedes Spiel in
   `UMGESETZT` von selbst.

## Prüfen

```powershell
.venv\Scripts\ruff check .
.venv\Scripts\pytest
```

Unter Linux mit `.venv/bin/` statt `.venv\Scripts\`.
