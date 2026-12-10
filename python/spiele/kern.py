"""Gemeinsame Logik aller Spiele ohne Oberfläche – Python-Gegenstück zu src/common.js (Teil 1).

Alles hier rechnet **genau wie die Browser-Fassung**: gleiches Codewort ergibt dieselben Rätsel,
und eine Ergebniszeile aus der Python-Fassung hat denselben Prüfcode wie aus dem Browser.
Dafür bildet das Modul die 32-Bit-Ganzzahlarithmetik von JavaScript nach:

- ``Math.imul(a, b)``  → :func:`imul` (Produkt, auf 32 Bit mit Vorzeichen gekürzt)
- ``x >>> n``          → ``(x & 0xFFFFFFFF) >> n`` (vorzeichenlos schieben)
- ``x | 0``            → :func:`i32` (auf 32 Bit mit Vorzeichen kürzen)
- ``Math.round(x)``    → :func:`js_round` (rundet .5 immer nach oben, Pythons ``round`` nicht)
- ``str.charCodeAt``   → UTF-16-Codeeinheiten (:func:`utf16_units`), wichtig für Emoji
"""

from __future__ import annotations

import json
import math
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Any

# ---------------------------------------------------------------- 32-Bit-Arithmetik wie in JS
MASK32 = 0xFFFFFFFF


def i32(x: int) -> int:
    """``x | 0`` in JavaScript: auf 32 Bit kürzen, mit Vorzeichen (-2^31 … 2^31-1)."""
    x &= MASK32
    return x - 0x100000000 if x & 0x80000000 else x


def imul(a: int, b: int) -> int:
    """``Math.imul(a, b)``: 32-Bit-Multiplikation mit Vorzeichen."""
    return i32((a & MASK32) * (b & MASK32))


def u32(x: int) -> int:
    """``x >>> 0``: dieselben 32 Bit, aber als vorzeichenlose Zahl (0 … 2^32-1)."""
    return x & MASK32


def js_round(x: float) -> int:
    """``Math.round``: .5 wird immer aufgerundet (auch bei negativen Zahlen Richtung +∞)."""
    return math.floor(x + 0.5)


def utf16_units(s: str) -> list[int]:
    """Die Zeichen von ``s`` so, wie JavaScript sie zählt (``charCodeAt``): Zeichen außerhalb
    der Basisebene (z. B. Emoji) sind zwei Einheiten (Surrogate)."""
    data = s.encode("utf-16-le")
    return [int.from_bytes(data[i : i + 2], "little") for i in range(0, len(data), 2)]


# ---------------------------------------------------------------- Zufall
SECRET = 0x2C71E4B9  # geheimer Startwert für den Prüfcode (wie in common.js)


def cyrb53(text: str, seed: int = 0) -> int:
    """53-Bit-Hash (cyrb53) – gleiche Eingabe ergibt immer dieselbe Zahl."""
    h1 = i32(0xDEADBEEF ^ seed)
    h2 = i32(0x41C6CE57 ^ seed)
    for ch in utf16_units(text):
        h1 = imul(h1 ^ ch, 2654435761)
        h2 = imul(h2 ^ ch, 1597334677)
    h1 = imul(h1 ^ (u32(h1) >> 16), 2246822507) ^ imul(h2 ^ (u32(h2) >> 13), 3266489909)
    h2 = imul(h2 ^ (u32(h2) >> 16), 2246822507) ^ imul(h1 ^ (u32(h1) >> 13), 3266489909)
    return 4294967296 * (2097151 & h2) + u32(h1)


def mulberry32(a: int) -> Callable[[], float]:
    """Zufallszahlengenerator mit festem Startwert: liefert eine Funktion, die bei jedem
    Aufruf die nächste Zahl in [0, 1) zurückgibt – immer dieselbe Folge."""
    state = i32(a)

    def rnd() -> float:
        nonlocal state
        state = i32(state + 0x6D2B79F5)
        t = imul(state ^ (u32(state) >> 15), 1 | state)
        t = i32(t + imul(t ^ (u32(t) >> 7), 61 | t)) ^ t
        return u32(t ^ (u32(t) >> 14)) / 4294967296

    return rnd


Rnd = Callable[[], float]


def seeded(*parts: object) -> Rnd:
    """Zufallsquelle aus Spiel, Codewort usw., z. B. ``seeded("lichter", "kaf5fe2e", 2)``.
    Zahlen werden wie in JavaScript zu Text (``2`` → ``"2"``)."""
    return mulberry32(cyrb53("|".join(js_str(p) for p in parts)) % 4294967296)


def js_str(value: object) -> str:
    """Text eines Werts wie in ``[…].join("|")`` in JavaScript (``2.0`` → ``"2"``,
    ``None`` → ``""``)."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


def rand_int(rnd: Rnd, n: int) -> int:
    """Ganze Zufallszahl 0 … n-1."""
    return math.floor(rnd() * n)


def shuffle[T](items: list[T], rnd: Rnd) -> list[T]:
    """Fisher-Yates-Mischen an Ort und Stelle (dieselbe Reihenfolge der Zufallszahlen wie in JS)."""
    for i in range(len(items) - 1, 0, -1):
        j = rand_int(rnd, i + 1)
        items[i], items[j] = items[j], items[i]
    return items


# ---------------------------------------------------------------- Codewort, Name, Zeiten
def norm_word(word: str) -> str:
    """Codewort: nur a–z und Ziffern zählen („Kaf-5fe 2e“ = „kaf5fe2e“)."""
    return re.sub(r"[^a-z0-9]", "", word.lower())


def norm_name(name: str) -> str:
    """Name: Leerraum zusammenfassen, „|“ entfernen (Trennzeichen der Ergebniszeile)."""
    return re.sub(r"\s+", " ", name.strip()).replace("|", "")


def norm_field(text: str) -> str:
    return re.sub(r"\s+", " ", text.strip())


def valid_word(word: str) -> bool:
    """Ein Codewort braucht mindestens einen Buchstaben."""
    return re.search(r"[a-z]", word) is not None


@dataclass(frozen=True)
class WordCode:
    """Die Ziffern im Codewort: 1. Zeitlimit, 2. Spielstärke, 3. Satz, Rest = Anzahl."""

    limit: int | None
    level: int | None
    set: int | None
    count: int | None


def word_code(word: str) -> WordCode:
    d = [int(c) for c in re.findall(r"\d", word)]
    return WordCode(
        limit=d[0] if len(d) > 0 else None,
        level=d[1] if len(d) > 1 else None,
        set=d[2] if len(d) > 2 else None,
        count=int("".join(map(str, d[3:]))) if len(d) > 3 else None,
    )


def fmt_tenths(t: int) -> str:
    """Zehntelsekunden als „m:ss,z“ (754 → „1:15,4“)."""
    return f"{t // 600}:{(t // 10) % 60:02d},{t % 10}"


def parse_tenths(s: str) -> int | None:
    m = re.fullmatch(r"(\d+):([0-5]\d),(\d)", s)
    return int(m[1]) * 600 + int(m[2]) * 10 + int(m[3]) if m else None


def fmt_sec(sec: int) -> str:
    """Sekunden als „m:ss“ für die Uhr."""
    return f"{sec // 60}:{sec % 60:02d}"


# ---------------------------------------------------------------- Felder der Ergebniszeile
def level_text(level: int) -> str:
    return f"Stärke {level}"


def parse_level(s: str, max_level: int) -> int | None:
    m = re.fullmatch(r"St(?:ä|ae)rke ([1-9])", s)
    return int(m[1]) if m and int(m[1]) <= max_level else None


def limit_text(minutes: int) -> str:
    return f"Limit {minutes} Min" if minutes else "ohne Limit"


def parse_limit(s: str) -> int | None:
    if s == "ohne Limit":
        return 0
    m = re.fullmatch(r"Limit (\d+) Min", s)
    return int(m[1]) if m else None


def solved_text(solved: bool, tenths: int) -> str:
    return f"gelöst {fmt_tenths(tenths)}" if solved else "nicht gelöst"


def parse_solved(s: str) -> tuple[bool, int | None] | None:
    """(gelöst, Zehntel) oder None, wenn der Text nicht passt."""
    if s == "nicht gelöst":
        return False, None
    m = re.fullmatch(r"gelöst (.+)", s)
    t = parse_tenths(m[1]) if m else None
    return None if t is None else (True, t)


def parse_count(s: str, unit: str) -> int | None:
    m = re.fullmatch(rf"(-?\d+) {re.escape(unit)}", s)
    return int(m[1]) if m else None


def parse_ratio(s: str, unit: str) -> tuple[int, int] | None:
    m = re.fullmatch(rf"(\d+)/(\d+) {re.escape(unit)}", s)
    return (int(m[1]), int(m[2])) if m else None


# ---------------------------------------------------------------- Prüfcode und Ergebniszeile
def to_base36(n: int) -> str:
    digits = "0123456789abcdefghijklmnopqrstuvwxyz"
    out = ""
    while True:
        n, r = divmod(n, 36)
        out = digits[r] + out
        if n == 0:
            return out


def make_code(game_id: str, name: str, word: str, fields: Sequence[str]) -> str:
    """Prüfcode „XXXX-XXXX“ über Spiel, Name, Codewort und alle Felder."""
    h = cyrb53("|".join([game_id, name, word, *fields]), SECRET)
    s = to_base36(h).upper().rjust(11, "0")[-8:]
    return f"{s[:4]}-{s[4:]}"


def result_line(game_id: str, name: str, word: str, fields: Sequence[str]) -> str:
    """„Name | Rätsel <wort> | Felder … | Prüfcode“."""
    return " | ".join([name, f"Rätsel {word}", *fields, make_code(game_id, name, word, fields)])


LINE_RE = re.compile(
    r"([^|\n\t]+?)\s*\|\s*R(?:ä|ae)tsel\s+([^|\n\t]+?)((?:\s*\|\s*[^|\n\t]+?)+?)"
    r"\s*\|\s*([0-9A-Z]{4}-[0-9A-Z]{4})(?![0-9A-Z])"
)


# ---------------------------------------------------------------- Beschreibung eines Spiels
Record = dict[str, Any]


@dataclass
class Spec:
    """Was der Rahmen über ein Spiel wissen muss (entspricht dem Objekt GAME in JS).

    - ``levels``: 0 = keine Spielstärke, sonst die höchste Stärke (JS ``true`` = 3)
    - ``parse``: Felder einer Ergebniszeile → Datensatz (dict) oder None
    - ``group``: Datensatz → Text der Gruppe auf der Prüfseite
    - ``sort_key``: Datensatz → Sortierschlüssel, Bester zuerst (statt ``compare`` in JS)
    - ``columns``/``cells``: Spalten der Rangliste
    """

    id: str
    parse: Callable[[list[str]], Record | None]
    group: Callable[[Record], str]
    sort_key: Callable[[Record], Any]
    columns: list[str]
    cells: Callable[[Record], list[str]]
    levels: int = 0
    has_limit: bool = field(default=False)


def parse_results(text: str, spec: Spec) -> list[Record]:
    """Ergebniszeilen dieses Spiels in beliebigem Text finden und ihren Prüfcode prüfen."""
    out = []
    for m in LINE_RE.finditer(text):
        name, word = norm_name(m[1]), norm_word(m[2])
        fields = [norm_field(f) for f in m[3].split("|")[1:]]
        rec = spec.parse(fields)
        if rec is not None:
            valid = make_code(spec.id, name, word, fields) == m[4]
            out.append({**rec, "name": name, "word": word, "valid": valid})
    return out


# ---------------------------------------------------------------- Sätze aus Dateien
def word_source(
    word: str, std_len: int, own_len: int, default_count: int, noun: str, own_file: str
) -> tuple[bool, int] | str:
    """Satz und Anzahl aus dem Codewort (wie wordSource in shared/wordsource.js):
    (eigener Satz?, Anzahl) oder ein Fehlertext."""
    code = word_code(word)
    if code.set is not None and code.set > 1:
        return "Das Codewort passt nicht zu diesem Spiel – bitte prüfen."
    own = code.set == 1
    count = code.count if code.count is not None else default_count
    length = own_len if own else std_len
    if own and not length:
        return f"Für eigene {noun} fehlt der Inhalt von {own_file}."
    if count < 1 or count > length:
        kind = " eigene " if own else " Standard-"
        return f"Es gibt 1 bis {length}{kind}{noun} – bitte das Codewort prüfen."
    return own, count


def content_tag(items: object) -> str:
    """Kürzel eines eigenen Satzes („Datei 3KQ7“), wie contentTag in JS über JSON.stringify."""
    text = json.dumps(items, ensure_ascii=False, separators=(",", ":"))
    return "Datei " + to_base36(cyrb53(text)).upper()[-4:]
