"""The sounds the cursor makes: synthesized, written once to WAV files in the cache."""

import math
import struct
import wave

from .config import SOUND_DIR


def _click(t):
    return math.exp(-t * 140) * (0.6 * math.sin(2 * math.pi * 1500 * t) + 0.4 * math.sin(2 * math.pi * 2300 * t))


def _tick(t):
    return math.exp(-t * 450) * math.sin(2 * math.pi * 4200 * t)


def _pop(t):  # a quick drop in pitch, like a bubble bursting
    phase = 2 * math.pi * (900 * t - 9000 * t * t)
    return math.exp(-t * 70) * math.sin(phase) * min(1, t * 2000)


def _blip(t):  # retro console: a soft square wave
    sq = math.copysign(1, math.sin(2 * math.pi * 880 * t)) * 0.65 + 0.3 * math.sin(2 * math.pi * 1760 * t)
    return sq * min(1, t * 1500) * max(0.0, 1 - t / 0.05)


def _knock(t):  # wood block
    return math.exp(-t * 90) * (0.7 * math.sin(2 * math.pi * 620 * t) + 0.3 * math.sin(2 * math.pi * 1340 * t))


def _bubble(t):  # pitch going up
    phase = 2 * math.pi * (450 * t + 9000 * t * t)
    return math.sin(phase) * min(1, t * 1000) * max(0.0, 1 - t / 0.06) ** 2


# name: (synth, length in ms); bump SOUND_VERSION when one changes so the cached file is rebuilt
SOUNDS = {"click": (_click, 40), "tick": (_tick, 20), "pop": (_pop, 70), "blip": (_blip, 50),
          "knock": (_knock, 70), "bubble": (_bubble, 60)}
SOUND_VERSION = 1


def sound_file(name):
    """The WAV for one sound, written on first use."""
    path = SOUND_DIR / f"{name}-v{SOUND_VERSION}.wav"
    if path.is_file():
        return path
    synth, ms = SOUNDS[name]
    rate = 44100
    frames = bytearray()
    for i in range(rate * ms // 1000):
        frames += struct.pack("<h", int(max(-1.0, min(1.0, synth(i / rate))) * 12000))
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(bytes(frames))
    return path
