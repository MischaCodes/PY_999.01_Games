"""Die Spiele, die es schon in Python gibt (Name → Modul).

Jedes Modul hat ``SPEC`` (kern.Spec: Ergebniszeile einlesen, Rangliste) und ``Feld``
(Unterklasse von rahmen.Spielfeld). Neue Spiele hier eintragen.
"""

from __future__ import annotations

import importlib
from types import ModuleType

UMGESETZT = [
    "lichter",
    "quiz",
    "reaktion",
    "waage",
    "schiebe",
    "rohrnetz",
    "lichtstrahl",
    "farbfluten",
    "zahlenmauer",
    "bruecken",
    "kachelweg",
    "ziffernsumme",
    "neunerfeld",
    "fadenlauf",
    "buchstabensalat",
    "wortleiter",
    "lueckentext",
    "silbenbau",
    "begriffe",
    "wortsuche",
    "schaetzen",
    "vergleich",
    "reihenfolge",
    "zeitstrahl",
    "karte",
    "blitzbild",
    "tonfolge",
    "wegweiser",
    "einkauf",
    "paarsuche",
    "farbwort",
    "ampel",
    "sortierband",
    "stapelturm",
    "seilakt",
    "lochfahrt",
    "greifer",
    "murmelbahn",
    "lichtschlange",
    "stapel",
    "nebellabyrinth",
    "gluehwuermchen",
    "landung",
    "bergbau",
    "andocken",
    "orbit",
    "kometen",
    "kristallbrecher",
    "meteore",
    "wurmloch",
    "schwarm",
    "sternenjaeger",
]


def modul(game_id: str) -> ModuleType:
    return importlib.import_module(f"spiele.games.{game_id}")
