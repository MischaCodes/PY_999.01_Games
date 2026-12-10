#!/usr/bin/env python3
"""Startet die Übersicht oder ein Spiel im Browser – unter Windows 11 und Linux gleich.

Aufruf (im Projektordner PY_999.01_Games, unter Windows py statt python3):
    python3 start.py                  Übersicht (uebersicht.html)
    python3 start.py quiz             Spiel quiz im Standardbrowser
    python3 start.py quiz --dauer     Spiel quiz im Dauerbetrieb (Adresse mit „?dauer“)
    python3 start.py --liste          alle Spiele mit Genre-Ordner auflisten

Ohne „--dauer“ öffnet der Standardbrowser die Datei. Den Zusatz „?dauer“ geben Windows
(Doppelklick, start) und xdg-open nicht weiter, darum startet start.py dafür einen
Browser direkt: unter Windows Edge, Chrome oder Firefox, unter Linux Firefox, Chromium
oder Chrome (der erste, der gefunden wird). Nur Standardbibliothek.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent
OVERVIEW = ROOT / "uebersicht.html"
WINDOWS = sys.platform == "win32"


def games() -> dict[str, Path]:
    """Gebaute Spiele: Name → <Genre-Ordner>/<name>.html (ohne die Übersicht)."""
    return {
        html.stem: html
        for html in sorted(ROOT.glob("*/*.html"))
        if html.parent.name not in ("src", "__pycache__")
    }


def browser_candidates() -> list[str]:
    """Browser, die eine file://-Adresse samt „?dauer“ als Argument annehmen."""
    if WINDOWS:
        found = [shutil.which(n) for n in ("msedge", "chrome", "firefox")]
        bases = [os.environ.get(v) for v in ("PROGRAMFILES(X86)", "PROGRAMFILES", "LOCALAPPDATA")]
        for base in filter(None, bases):
            for rel in (
                ("Microsoft", "Edge", "Application", "msedge.exe"),
                ("Google", "Chrome", "Application", "chrome.exe"),
                ("Mozilla Firefox", "firefox.exe"),
            ):
                exe = Path(base, *rel)
                found.append(str(exe) if exe.exists() else None)
        return [f for f in found if f]
    # google-chrome stürzt unter Ubuntu 26.04/GNOME 50 beim Start ab, darum zuletzt
    names = ("firefox", "chromium", "chromium-browser", "google-chrome")
    return [f for f in (shutil.which(n) for n in names) if f]


def open_url(page: Path, dauer: bool) -> None:
    url = page.as_uri() + ("?dauer" if dauer else "")
    if not dauer:
        webbrowser.open(url)
        return
    candidates = browser_candidates()
    if not candidates:
        sys.exit("Kein Browser für den Dauerbetrieb gefunden (Edge, Chrome, Firefox).")
    kwargs: dict = {"stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
    if WINDOWS:
        kwargs["creationflags"] = 0x00000200  # CREATE_NEW_PROCESS_GROUP
    else:
        kwargs["start_new_session"] = True
    subprocess.Popen([candidates[0], url], **kwargs)


def main(argv: list[str]) -> int:
    dauer = "--dauer" in argv
    names = [a for a in argv if not a.startswith("-")]
    known = games()
    if "--liste" in argv:
        for name, path in known.items():
            print(f"{name:<16} {path.relative_to(ROOT).as_posix()}")
        return 0
    if not names:
        if not OVERVIEW.exists():
            sys.exit("uebersicht.html fehlt - zuerst build.py ausführen.")
        open_url(OVERVIEW, dauer=False)
        return 0
    if len(names) > 1:
        sys.exit("Bitte nur ein Spiel angeben, z. B.: start.py quiz --dauer")
    page = known.get(names[0])
    if page is None:
        sys.exit(f"Spiel „{names[0]}“ nicht gefunden. Alle Spiele: start.py --liste")
    open_url(page, dauer)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
