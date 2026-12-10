#!/usr/bin/env python3
"""Macht von jedem Spiel ein Bild mitten im Spiel für die Übersicht (src/bilder/<id>.jpg).

Öffnet die gebaute Datei <Genre>/<id>.html in Google Chrome ohne Fenster (Hellmodus),
trägt Name und Codewort ein, klickt „Start“, lässt das Spiel kurz laufen und
fotografiert den Kasten des Spielfelds (Bild im Format 4:3, aufgefüllt mit der Kastenfarbe). build.py bettet die Bilder danach in
uebersicht.html ein. Nur nötig, wenn ein Spiel neu ist oder anders aussieht.

Aufruf: python3 build.py && python3 bilder.py            (alle Spiele)
        python3 bilder.py kachelweg && python3 build.py   (nur dieses)
Unter Windows py statt python3 (in Windows PowerShell 5.1 ; statt &&).
Benötigt: Google Chrome, Python-Pakete websockets und Pillow.
"""
import asyncio
import base64
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

import websockets
from PIL import Image

from build import GENRES, ROOT, SRC, folder_of, read, sections

OUT = SRC / "bilder"
WIDTH = 480          # Breite der gespeicherten Bilder in Pixeln
WORD = "bild3"       # Codewort für die Bilder (Spielstärke 3, wo es eine gibt)
PORT = 9333
WAIT = 2.5           # so lange läuft das Spiel vor dem Bild (Sekunden)
# Spiele, die nach dem Start erst später etwas zeigen: Bedingung in JavaScript, auf die
# (höchstens 10 s) gewartet wird; das Bild entsteht kurz danach.
READY = {"reaktion": '!document.getElementById("target").hidden',
         "ampel": '!!document.querySelector(".lamp.on")',
         "farbwort": 'document.getElementById("fword").textContent.length > 1'}


async def shoot(ws_url, page, ready):
    async with websockets.connect(ws_url, max_size=None) as ws:
        msg_id = 0

        async def call(method, **params):
            nonlocal msg_id
            msg_id += 1
            await ws.send(json.dumps({"id": msg_id, "method": method, "params": params}))
            while True:
                m = json.loads(await ws.recv())
                if m.get("id") == msg_id:
                    if "error" in m:
                        raise RuntimeError(m["error"])
                    return m.get("result", {})

        async def js(expr):
            r = await call("Runtime.evaluate", expression=expr, awaitPromise=True, returnByValue=True)
            return r.get("result", {}).get("value")

        await call("Emulation.setDeviceMetricsOverride", width=600, height=1000, deviceScaleFactor=1, mobile=False)
        await call("Emulation.setEmulatedMedia", features=[{"name": "prefers-color-scheme", "value": "light"}])
        await call("Page.enable")
        await call("Page.navigate", url=page.as_uri())
        await asyncio.sleep(1.0)
        await js(f"""(() => {{
            document.getElementById("name").value = "Bild";
            document.getElementById("word").value = "{WORD}";
            document.getElementById("startBtn").click();
        }})()""")
        if ready:
            for _ in range(100):
                if await js(ready):
                    break
                await asyncio.sleep(0.1)
            await asyncio.sleep(0.3)
        else:
            await asyncio.sleep(WAIT)
        box = await js("""(() => {
            const el = document.querySelector("#game .panel") || document.getElementById("game");
            const r = el.getBoundingClientRect();   // 1 px Rand des Kastens weglassen
            return [r.left + 1, r.top + scrollY + 1, r.width - 2, r.height - 2];
        })()""")
        if not box or box[3] < 10:
            raise RuntimeError("Spielfeld nicht sichtbar – Start hat nicht geklappt")
        x, y, w, h = box
        h = min(h, w * 1.3)   # sehr hohe Spielseiten (lange Listen) oben ausschneiden
        shot = await call("Page.captureScreenshot", format="png", captureBeyondViewport=True,
                          clip={"x": x, "y": y, "width": w, "height": h, "scale": 1})
        return base64.b64decode(shot["data"])


def find_chrome():
    """Programmdatei von Google Chrome: google-chrome bzw. chrome im PATH, unter Windows
    sonst chrome.exe an den üblichen Installationsorten."""
    for name in ("google-chrome", "chrome"):
        if found := shutil.which(name):
            return found
    if sys.platform == "win32":
        for base in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA"):
            if os.environ.get(base):
                exe = Path(os.environ[base]) / "Google" / "Chrome" / "Application" / "chrome.exe"
                if exe.exists():
                    return str(exe)
    sys.exit("Google Chrome nicht gefunden (Linux: google-chrome, Windows: chrome.exe).")


def main():
    names = set(sys.argv[1:])
    games = []
    for f in sorted((SRC / "games").glob("*.html")):
        if names and f.stem not in names:
            continue
        g = sections(read(f))
        if g.get("genre") in GENRES:
            games.append((f.stem, ROOT / folder_of(g["genre"]) / f"{f.stem}.html"))
    OUT.mkdir(exist_ok=True)
    profile = tempfile.mkdtemp()
    chrome = subprocess.Popen([find_chrome(), "--headless=new", f"--remote-debugging-port={PORT}",
                               f"--user-data-dir={profile}", "--no-first-run", "--mute-audio",
                               "--allow-file-access-from-files", "about:blank"],
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(50):
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{PORT}/json/version")
                break
            except OSError:
                time.sleep(0.2)
        for gid, page in games:
            if not page.exists():
                sys.exit(f"{page.relative_to(ROOT)} fehlt – zuerst python3 build.py aufrufen")
            req = urllib.request.Request(f"http://127.0.0.1:{PORT}/json/new?about:blank", method="PUT")
            tab = json.load(urllib.request.urlopen(req))
            try:
                png = asyncio.run(shoot(tab["webSocketDebuggerUrl"], page, READY.get(gid)))
            finally:
                urllib.request.urlopen(f"http://127.0.0.1:{PORT}/json/close/{tab['id']}")
            img = Image.open(io.BytesIO(png)).convert("RGB")
            # Alle Bilder im Format 4:3: flache Spielseiten unten, hohe links und rechts
            # mit der Farbe des Kastens auffüllen (das Spielfeld bleibt ganz sichtbar).
            fill = img.getpixel((img.width // 2, img.height - 1))
            w, h = max(img.width, round(img.height * 4 / 3)), max(img.height, round(img.width * 3 / 4))
            full = Image.new("RGB", (w, h), fill)
            full.paste(img, ((w - img.width) // 2, 0))
            img = full
            img = img.resize((WIDTH, round(img.height * WIDTH / img.width)), Image.LANCZOS)
            out = OUT / f"{gid}.jpg"
            img.save(out, quality=80, optimize=True)
            print(f"{out.relative_to(ROOT)}: {out.stat().st_size // 1024} KB")
    finally:
        chrome.terminate()
        chrome.wait()
        shutil.rmtree(profile, ignore_errors=True)


if __name__ == "__main__":
    main()
