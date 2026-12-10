"""Texte und Daten der Spiele aus ``src/`` – dieselbe Quelle wie für die HTML-Fassung.

Jedes Spiel steht in ``src/games/<id>.html`` in Abschnitten, die mit ``@@name`` beginnen
(siehe build.py). Die Python-Fassung liest daraus Titel, Untertitel, Genre, Regeln,
die Namen der Spielstärken (``{{levels:…}}``) und das Standard-Zeitlimit (``{{limit:…}}``).
So gibt es jeden Text nur einmal. Frage- und Wortsätze kommen aus ``src/data/``.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path

SPIELE = Path(__file__).resolve().parent.parent.parent  # PY_999.01_Games
SRC = SPIELE / "src"

GENRES = ["Logik", "Wort", "Wissen", "Gedächtnis", "Reaktion", "Geschicklichkeit", "Weltraum"]


def sections(text: str) -> dict[str, str]:
    """Abschnitte „@@name“ einer Spieldatei (wie sections in build.py)."""
    parts: dict[str, list[str]] = {}
    key = None
    for line in text.splitlines():
        m = re.match(r"^@@(\w+)\s*(.*)$", line)
        if m:
            key = m[1]
            parts[key] = [m[2]] if m[2] else []
        elif key:
            parts[key].append(line)
    return {k: "\n".join(v).strip("\n") for k, v in parts.items()}


@dataclass
class Quelle:
    """Was ein Spiel über sich erzählt (aus src/games/<id>.html)."""

    id: str
    title: str
    sub: str
    genre: str
    known: str = ""
    rules: list[str] = field(default_factory=list)  # einzelne Regeln als Rich Text
    level_names: list[str] = field(default_factory=list)  # Index 0 = Stärke 1
    limit_default: int | None = None  # Minuten; None = Spiel ohne Zeitlimit

    @property
    def html_datei(self) -> Path:
        """Die gebaute Browser-Fassung (<Genre-Ordner>/<id>.html)."""
        return SPIELE / folder_of(self.genre) / f"{self.id}.html"


def folder_of(genre: str) -> str:
    """Ordnername eines Genres ohne Umlaute (wie folder_of in build.py)."""
    for a, b in (
        ("ä", "ae"),
        ("ö", "oe"),
        ("ü", "ue"),
        ("Ä", "Ae"),
        ("Ö", "Oe"),
        ("Ü", "Ue"),
        ("ß", "ss"),
    ):
        genre = genre.replace(a, b)
    return genre


def _rules(html: str) -> list[str]:
    """Die <li>-Punkte der Regeln als Rich Text für QLabel (<b>, <kbd> → fett)."""
    items = re.findall(r"<li>(.*?)</li>", html, re.S)
    return [
        re.sub(
            r"\s+", " ", re.sub(r"</?kbd>", "", i.replace("<kbd>", "<b>").replace("</kbd>", "</b>"))
        ).strip()
        for i in items
    ]


@cache
def quelle(game_id: str) -> Quelle:
    g = sections((SRC / "games" / f"{game_id}.html").read_text(encoding="utf-8"))
    setup = g.get("setup", "")
    levels = re.search(r"\{\{levels:(.*?)\}\}", setup)
    limit = re.search(r"\{\{limit:(\d+)\}\}", setup)
    return Quelle(
        id=game_id,
        title=g["title"],
        sub=g["sub"],
        genre=g.get("genre", ""),
        known=g.get("known", ""),
        rules=_rules(g.get("rules", "")),
        level_names=levels[1].split("|") if levels else [],
        limit_default=int(limit[1]) if limit else None,
    )


def alle() -> list[Quelle]:
    """Alle Spiele aus src/games, sortiert nach Genre und Titel."""
    out = [quelle(p.stem) for p in sorted((SRC / "games").glob("*.html"))]
    out = [q for q in out if q.genre in GENRES]
    return sorted(out, key=lambda q: (GENRES.index(q.genre), q.title))


def daten(name: str) -> str:
    """Inhalt einer Datei aus src/data/ (leer, wenn es sie nicht gibt)."""
    path = SRC / "data" / name
    return path.read_text(encoding="utf-8") if path.exists() else ""
