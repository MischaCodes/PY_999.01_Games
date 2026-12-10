"""Töne ohne Sounddateien – Python-Gegenstück zu SFX in src/common.js.

Der Browser erzeugt die Klänge mit Web Audio (Oszillatoren und gefiltertes Rauschen).
Hier rechnet Python dieselben Klänge als Abtastwerte aus, schreibt sie einmal als WAV in
einen temporären Ordner und spielt sie mit ``QSoundEffect`` ab.

Aufruf wie im Browser: ``ton.play("good")``, mit Tonhöhe ``ton.play("coin", 1.5)``.
``ton.an = False`` schaltet ab. Ohne Audiogerät (oder mit ``SPIELE_STUMM=1``) bleibt es still.
"""

from __future__ import annotations

import io
import math
import os
import random
import struct
import tempfile
import time
import wave
from collections.abc import Callable
from pathlib import Path

RATE = 22050  # Abtastrate in Hz – genügt für diese Klänge
MASTER = 0.32  # Gesamtlautstärke wie im Browser

_noise_rng = random.Random(1)


def _osc(kind: str, phase: float) -> float:
    """Eine Schwingung bei Phase 0…1 (Wellenformen wie in Web Audio)."""
    if kind == "square":
        return 1.0 if phase < 0.5 else -1.0
    if kind == "sawtooth":
        return 2.0 * phase - 1.0
    if kind == "triangle":
        return 4.0 * phase - 1.0 if phase < 0.5 else 3.0 - 4.0 * phase
    return math.sin(2 * math.pi * phase)


def _env(t: float, dur: float, vol: float, attack: float) -> float:
    """Hüllkurve: schnell exponentiell auf vol, dann exponentiell auf fast 0 am Ende."""
    if t < attack:
        return 0.0001 * (vol / 0.0001) ** (t / attack)
    if t >= dur:
        return 0.0
    return vol * (0.0001 / vol) ** ((t - attack) / max(dur - attack, 1e-6))


class _Mix:
    """Sammelt Töne und Rauschen in einem Puffer (Liste von Abtastwerten)."""

    def __init__(self) -> None:
        self.buf: list[float] = []

    def _ensure(self, n: int) -> None:
        if len(self.buf) < n:
            self.buf.extend([0.0] * (n - len(self.buf)))

    def tone(
        self,
        f: float,
        dur: float,
        *,
        type: str = "sine",
        to: float | None = None,
        vol: float = 0.4,
        attack: float = 0.006,
        at: float = 0.0,
    ) -> None:
        start, n = int(at * RATE), int((dur + 0.03) * RATE)
        self._ensure(start + n)
        phase = 0.0
        for i in range(n):
            t = i / RATE
            freq = f * (to / f) ** min(t / dur, 1.0) if to else f  # exponentielles Gleiten
            phase = (phase + freq / RATE) % 1.0
            self.buf[start + i] += _osc(type, phase) * _env(t, dur, vol, attack)

    def noise(
        self,
        dur: float,
        *,
        filter: str = "lowpass",
        f: float = 2000,
        to: float | None = None,
        vol: float = 0.4,
        q: float = 1.0,
        at: float = 0.0,
    ) -> None:
        """Rauschen durch einen Biquad-Filter (Formeln wie BiquadFilterNode)."""
        start, n = int(at * RATE), int((dur + 0.03) * RATE)
        self._ensure(start + n)
        x1 = x2 = y1 = y2 = 0.0
        for i in range(n):
            t = i / RATE
            freq = min(f * (to / f) ** min(t / dur, 1.0) if to else f, RATE * 0.45)
            w0 = 2 * math.pi * freq / RATE
            alpha = math.sin(w0) / (2 * q)
            cw = math.cos(w0)
            if filter == "bandpass":
                b0, b1, b2 = alpha, 0.0, -alpha
            elif filter == "highpass":
                b0, b1, b2 = (1 + cw) / 2, -(1 + cw), (1 + cw) / 2
            else:
                b0, b1, b2 = (1 - cw) / 2, 1 - cw, (1 - cw) / 2
            a0, a1, a2 = 1 + alpha, -2 * cw, 1 - alpha
            x = _noise_rng.uniform(-1, 1)
            y = (b0 * x + b1 * x1 + b2 * x2 - a1 * y1 - a2 * y2) / a0
            x2, x1, y2, y1 = x1, x, y1, y
            env = vol * (0.0001 / vol) ** min(t / dur, 1.0) if t < dur else 0.0
            self.buf[start + i] += y * env

    def run(self, fs: list[float], step: float, dur: float, **o: float | str) -> None:
        """Tonfolge im Abstand step."""
        at = float(o.pop("at", 0.0))
        for i, f in enumerate(fs):
            self.tone(f, dur, at=at + i * step, **o)  # type: ignore[arg-type]


def _sounds() -> dict[str, Callable[[_Mix, float], None]]:
    """Die Klänge aus common.js; k = Tonhöhenfaktor."""

    def bad(m: _Mix, k: float) -> None:
        m.tone(220 * k, 0.28, type="sawtooth", to=110 * k, vol=0.18)
        m.tone(233 * k, 0.28, type="square", to=116 * k, vol=0.08)

    def win(m: _Mix, k: float) -> None:
        m.run([f * k for f in (523, 659, 784, 1047)], 0.11, 0.3, type="triangle", vol=0.32)
        m.run([1047 * k, 1319 * k], 0.12, 0.5, type="sine", vol=0.2)

    def coin(m: _Mix, k: float) -> None:
        m.tone(988 * k, 0.08, type="square", vol=0.13)
        m.tone(1319 * k, 0.25, type="square", vol=0.13, at=0.07)

    def boom(m: _Mix, k: float) -> None:
        m.noise(0.6, f=1400 * k, to=60, vol=0.55)
        m.tone(110 * k, 0.4, to=40, vol=0.4)

    def hit(m: _Mix, k: float) -> None:
        m.noise(0.14, filter="bandpass", f=1800 * k, to=400, vol=0.4, q=2)
        m.tone(240 * k, 0.1, type="square", to=120, vol=0.12)

    def thud(m: _Mix, k: float) -> None:
        m.tone(140 * k, 0.18, to=50 * k, vol=0.5)
        m.noise(0.08, f=600, vol=0.2)

    def note(m: _Mix, k: float) -> None:
        m.tone(440 * k, 0.45, type="triangle", vol=0.32)
        m.tone(880 * k, 0.3, type="sine", vol=0.08)

    return {
        "click": lambda m, k: m.tone(900 * k, 0.04, type="triangle", vol=0.12),
        "tap": lambda m, k: m.tone(520 * k, 0.09, to=780 * k, vol=0.3),
        "start": lambda m, k: m.run(
            [f * k for f in (392, 523, 659, 784)], 0.07, 0.16, type="triangle", vol=0.3
        ),
        "good": lambda m, k: m.run([660 * k, 990 * k], 0.08, 0.16, type="triangle", vol=0.35),
        "bad": bad,
        "win": win,
        "lose": lambda m, k: m.run(
            [f * k for f in (392, 330, 262, 196)], 0.16, 0.3, type="triangle", vol=0.28
        ),
        "coin": coin,
        "level": lambda m, k: m.run(
            [f * k for f in (523, 659, 784, 1047, 1319)], 0.06, 0.18, type="square", vol=0.12
        ),
        "tick": lambda m, k: m.tone(1500 * k, 0.03, vol=0.25),
        "shoot": lambda m, k: m.tone(1100 * k, 0.12, type="square", to=260 * k, vol=0.1),
        "laser": lambda m, k: m.tone(1600 * k, 0.18, type="sawtooth", to=300 * k, vol=0.09),
        "boom": boom,
        "hit": hit,
        "thud": thud,
        "bounce": lambda m, k: m.tone(300 * k, 0.12, to=620 * k, vol=0.3),
        "whoosh": lambda m, k: m.noise(
            0.35, filter="bandpass", f=400 * k, to=2600 * k, vol=0.25, q=3
        ),
        "pop": lambda m, k: m.tone(700 * k, 0.07, to=1400 * k, vol=0.3),
        "drop": lambda m, k: m.tone(800 * k, 0.15, to=300 * k, vol=0.25),
        "note": note,
        # Feldton für Tonfolge: k ist hier die Frequenz in Hz
        "pad": lambda m, k: m.tone(k, 0.4, type="triangle", vol=0.3, attack=0.02),
    }


SOUNDS = _sounds()


def render(name: str, k: float = 1.0) -> bytes:
    """Klang als WAV-Datei (16 Bit, mono) – auch ohne Qt nutzbar, z. B. für Tests."""
    mix = _Mix()
    SOUNDS[name](mix, k)
    frames = b"".join(
        struct.pack("<h", int(32767 * math.tanh(MASTER * 2.2 * s) / math.tanh(2.2)))
        for s in mix.buf
    )  # tanh = weicher Begrenzer statt Kompressor
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(frames)
    return buf.getvalue()


class Ton:
    """Spielt die Klänge mit QSoundEffect ab; jede Kombination aus Klang und Tonhöhe wird
    einmal berechnet und als WAV zwischengespeichert."""

    def __init__(self) -> None:
        self.an = os.environ.get("SPIELE_STUMM") != "1"
        self._dir = Path(tempfile.mkdtemp(prefix="spiele_ton_"))
        self._effects: dict[tuple[str, float], object] = {}
        self._last: dict[str, float] = {}

    def vorladen(self, *names: str) -> None:
        """Klänge vorab berechnen – QSoundEffect lädt sonst beim ersten Abspielen und bleibt
        dabei stumm."""
        if self.an:
            for name in names:
                self._effect(name, 1.0)

    def play(self, name: str, k: float = 1.0) -> None:
        if not self.an or name not in SOUNDS:
            return
        now = time.monotonic()
        if now - self._last.get(name, -1.0) < 0.03:  # dieselbe Art höchstens alle 30 ms
            return
        self._last[name] = now
        try:
            self._effect(name, round(k, 2)).play()  # type: ignore[attr-defined]
        except Exception:  # noqa: BLE001 - Ton ist Beiwerk, nie das Spiel stören
            pass

    def _effect(self, name: str, k: float) -> object:
        key = (name, k)
        if key not in self._effects:
            from PySide6.QtCore import QUrl
            from PySide6.QtMultimedia import QSoundEffect

            path = self._dir / f"{name}_{k}.wav"
            path.write_bytes(render(name, k))
            fx = QSoundEffect()
            fx.setSource(QUrl.fromLocalFile(str(path)))
            fx.setVolume(1.0)
            self._effects[key] = fx
        return self._effects[key]


ton = Ton()
