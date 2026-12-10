"""Textdateien aus src/data/ einlesen, wie die gemeinsamen JS-Teile in src/shared/:
terms.js (Begriffe), words.js (Wortlisten), compare.js (Vergleichsreihen).

Außerdem :func:`de_key`, ein Sortierschlüssel wie ``localeCompare(…, "de")``."""

from __future__ import annotations

import re
from decimal import ROUND_HALF_UP, Decimal

# ---------------------------------------------------------------- Hilfen


def zeilen(text: str) -> list[str]:
    """Nicht leere Zeilen ohne Kommentarzeilen (#), Leerraum am Rand entfernt."""
    return [z for z in (line.strip() for line in text.split("\n")) if z and not z.startswith("#")]


_BASIS = str.maketrans("ÄÖÜäöü", "AOUaou")


def de_key(s: str) -> tuple:
    """Sortierschlüssel wie ``a.localeCompare(b, "de")`` für Wörter aus Buchstaben:
    zuerst ohne Umlautpunkte und Groß/Klein (Ä wie A), dann Umlaut nach Grundbuchstabe,
    dann klein vor groß."""
    basis = s.translate(_BASIS)
    return (
        basis.casefold(),
        tuple(ch in "ÄÖÜäöü" for ch in s),
        tuple(ch.isupper() for ch in s),
    )


# ---------------------------------------------------------------- terms.js


def norm_term(s: str) -> str:
    """Begriff vereinheitlichen: Großbuchstaben, ß → SS, Leerraum zusammengefasst."""
    return re.sub(r"\s+", " ", s.strip().upper().replace("ß", "SS"))


def parse_term_text(text: str) -> list[tuple[str, str]]:
    """„Thema: Begriff, Begriff, …“ je Zeile (ohne Thema: „Allgemein“) → [(Thema, Begriff), …]."""
    out = []
    for line in zeilen(text):
        k = line.find(":")
        topic = line[:k].strip() if k >= 0 else "Allgemein"
        for t in (line[k + 1 :] if k >= 0 else line).split(","):
            term = norm_term(t)
            if term:
                out.append((topic, term))
    return out


# ---------------------------------------------------------------- words.js


def parse_word_list(text: str) -> list[str]:
    """Wörter durch Leerzeichen oder Kommas getrennt → Großbuchstaben, ß als SS, ohne Doppelte."""
    out: dict[str, None] = {}
    for line in zeilen(text):
        for w in re.split(r"[\s,]+", line):
            if w:
                out[w.upper().replace("ß", "SS")] = None
    return list(out)


def one_apart(a: str, b: str) -> bool:
    """Unterscheiden sich zwei gleich lange Wörter an genau einer Stelle?"""
    return len(a) == len(b) and sum(x != y for x, y in zip(a, b, strict=True)) == 1


# ---------------------------------------------------------------- compare.js


def parse_num(s: str) -> float | int | None:
    """Zahl in deutscher Schreibweise („12.500“, „3,5“); None, wenn keine Zahl."""
    s = re.sub(r"[\s'’]", "", s.strip())
    if not re.fullmatch(r"-?[\d.,]+", s):
        return None
    if "," in s:
        s = s.replace(".", "").replace(",", ".", 1)
    elif re.fullmatch(r"-?\d{1,3}(\.\d{3})+", s):
        s = s.replace(".", "")
    try:
        v = float(s)
    except ValueError:
        return None
    if v != v or v in (float("inf"), float("-inf")):
        return None
    return int(v) if v.is_integer() else v


def parse_compare_text(text: str) -> list[dict]:
    """„Frage | Sortierung | Einheit | Ding = Zahl; …“ → [{ask, sort, unit, items}, …]."""
    out = []
    for line in zeilen(text):
        teile = [x.strip() for x in line.split("|")]
        teile += [""] * (4 - len(teile))
        ask, sort, unit, liste = teile[:4]
        items = []
        for p in liste.split(";"):
            pair = [x.strip() for x in p.split("=")]
            if len(pair) == 2 and pair[0] and parse_num(pair[1]) is not None:
                items.append([pair[0], parse_num(pair[1])])
        if ask and len(items) >= 3:
            out.append(
                {
                    "ask": ask,
                    "sort": sort or "von der größten zur kleinsten Zahl",
                    "unit": unit,
                    "items": items,
                }
            )
    return out


def zahl_de(v: float, stellen: int = 3) -> str:
    """Wie ``v.toLocaleString("de-DE", { maximumFractionDigits: stellen })``."""
    d = Decimal(repr(v)).quantize(Decimal(1).scaleb(-stellen), rounding=ROUND_HALF_UP)
    minus = d < 0
    ganz, _, rest = f"{abs(d):f}".partition(".")
    rest = rest.rstrip("0")
    gruppen = f"{int(ganz):,}".replace(",", ".")
    s = gruppen + ("," + rest if rest else "")
    return ("-" if minus and s.strip("0.,") else "") + s


def value_text(v: float, unit: str) -> str:
    """Wert mit Einheit: „8.849 m“, „3,7 Mio. Einwohner“, bei „Jahr“ ohne Tausenderpunkt."""
    if unit == "Jahr":
        return str(v)
    return zahl_de(v) + (" " + unit if unit else "")
