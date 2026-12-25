"""make_sounds.py - makes the starter music and effects from arithmetic, so nobody else's sound is in them.

    python smf/video/sound_library/make_sounds.py            make every file again, and the manifest
    python smf/video/sound_library/make_sounds.py calm pop-soft-01   ...or just these

For whoever improves the library; nobody needs it to use the Factory (it wants the video tools).
Every random choice is seeded, so the same computer always makes the same sound. A different version
of the video program may pack the music into slightly different bytes: after a rebuild, put the new
checksums in smf/BINARIES.lock and have a person listen.

THE MUSIC is written below as chords, bass notes and a few melody notes, and played by simple
instruments made of sine waves. A bed loops without a seam because it is made ON a loop: a note or
an echo that runs past the end carries on at the beginning, and every filter goes round the same way.
The last chord of each bed leads back to its first.

THE EFFECTS are filtered noise and sine waves. Six short pops and clicks (KENNEY) are not made here:
they are recordings from a public-domain pack, trimmed and levelled, and this program leaves them alone.
"""
from __future__ import annotations

import json
import os
import re
import sys
import tempfile
import wave

import numpy as np
from scipy import fft, signal

HERE = os.path.dirname(os.path.abspath(__file__))
if __name__ == "__main__":
    sys.path.insert(0, os.path.abspath(os.path.join(HERE, "..", "..", "..")))

from smf.video import common                    # noqa: E402

RATE = 48000
BED_LUFS = -20.0
EFFECT_PEAK = 10 ** (-3 / 20.0)
OURS = "made for the Factory by its own code (make_sounds.py), no recordings used"
OUR_LICENCE = "the Factory's own; use it in anything you make"
CC0 = "CC0 1.0, public domain (http://creativecommons.org/publicdomain/zero/1.0/)"


# ============================================================================= the music, written down
# Each bed: beats a minute, beats per chord, then its chords in order as "bass | notes | melody", the
# melody as beat:note. `arp` is the order the chord's notes are picked in and `step` how many beats
# apart. `lift` is how loud the picked notes are over each quarter of the bed, so it grows and settles.
BEDS = {
    "calm": {
        "about": "slow and warm: soft held chords and a few quiet piano notes",
        "bpm": 64, "beats": 8, "arp": (0, 2, 1, 3), "step": 2, "lift": (0.5, 0.7, 0.8, 0.5), "pad": 1.0, "bass": 0.7,
        "chords": ["D2 | A3 D4 E4 F#4 | 0:F#5 3:E5 4:A4", "G2 | B3 D4 F#4 A4 | 1:D5 4:B4",
                   "B1 | A3 D4 F#4 B4 | 0:F#5 2:A5 5:E5", "G2 | A3 B3 D4 F#4 | 1:D5",
                   "E2 | G3 B3 D4 F#4 | 0:B4 3:D5 5:F#5", "A2 | A3 C#4 E4 B4 | 0:E5 4:C#5",
                   "F#2 | A3 C#4 E4 A4 | 1:A5 4:E5", "G2 | B3 D4 F#4 A4 | 0:F#5 3:D5",
                   "E2 | G3 B3 D4 F#4 | 0:D5 2:F#5 5:B4", "A2 | G3 B3 D4 E4 | 0:E5 4:D5"]},
    "hopeful": {
        "about": "gentle rolling piano over warm chords that keep opening upwards",
        "bpm": 75, "beats": 4, "arp": (0, 2, 3, 1, 2, 3, 1, 2), "step": 0.5, "lift": (0.55, 0.8, 1.0, 0.6), "pad": 0.8, "bass": 0.8,
        "chords": ["G2 | G3 B3 D4 A4 | 0:D5", "F#2 | A3 D4 F#4 A4 | 2:A4", "E2 | G3 B3 D4 F#4 | 0:B4 3:D5", "C2 | G3 C4 E4 G4 | 0:E5",
                   "G2 | G3 B3 D4 A4 | 0:D5 2:G5", "B1 | F#3 B3 D4 A4 | 0:F#5", "C2 | G3 C4 E4 B4 | 0:E5 2:D5", "D2 | A3 D4 E4 A4 | 1:A4",
                   "E2 | G3 B3 E4 G4 | 0:G5 3:F#5", "C2 | G3 C4 E4 G4 | 0:E5", "G2 | G3 B3 D4 G4 | 0:D5 2:B4", "D2 | A3 D4 F#4 A4 | 0:A5 3:F#5",
                   "E2 | G3 B3 E4 G4 | 0:G5 2:B5", "C2 | G3 C4 E4 B4 | 0:A5 2:G5", "A2 | G3 C4 E4 A4 | 0:E5", "D2 | A3 C4 F#4 A4 | 0:F#5 2:A5",
                   "C2 | G3 C4 E4 G4 | 0:G5", "D2 | A3 D4 F#4 A4 | 1:F#5", "B1 | F#3 B3 D4 A4 | 0:D5", "E2 | G3 B3 E4 G4 | 0:B4 2:E5",
                   "C2 | G3 C4 E4 G4 | 0:E5", "A2 | G3 C4 E4 A4 | 2:C5", "C2 | G3 C4 D4 G4 | 0:D5", "D2 | A3 C4 D4 G4 | 0:A4"]},
    "serious": {
        "about": "low, thoughtful piano and held strings in a minor key, never gloomy",
        "bpm": 60, "beats": 8, "arp": (0, 1, 2, 1), "step": 1, "lift": (0.55, 0.75, 0.85, 0.55), "pad": 1.0, "bass": 0.9,
        "chords": ["D2 | A3 D4 F4 | 0:A4 4:F4", "A#1 | A3 D4 F4 | 0:D5 5:C5", "F2 | A3 C4 G4 | 0:A4 4:G4", "C2 | G3 C4 E4 | 0:E4 4:G4",
                   "G2 | G3 A#3 D4 | 0:A#4 3:A4 5:G4", "D2 | A3 D4 F4 | 0:F5 4:E5", "A#1 | F3 A#3 D4 | 0:D5 4:F5", "F2 | A3 C4 F4 | 0:C5 5:A4",
                   "G2 | G3 A#3 D4 | 0:A#4 4:D5", "A1 | G3 D4 E4 | 0:E5 4:C#5"]},
    "forward": {
        "about": "spacious and steady, with a soft repeating pulse that looks ahead",
        "bpm": 80, "beats": 8, "arp": (0, 2, 1, 2, 3, 2, 1, 2), "step": 0.5, "lift": (0.5, 0.75, 0.95, 0.6), "pad": 1.0, "bass": 0.8,
        "voice": "pluck",
        "chords": ["C2 | G3 B3 E4 G4 | 0:B4", "D2 | A3 D4 F#4 A4 | 0:A4 4:D5", "E2 | G3 B3 D4 G4 | 0:G5 5:F#5", "B1 | F#3 B3 D4 A4 | 0:D5",
                   "C2 | G3 B3 E4 G4 | 0:E5 4:G5", "G2 | G3 B3 D4 A4 | 0:B5 5:A5", "D2 | A3 D4 E4 A4 | 0:F#5", "E2 | G3 B3 E4 G4 | 0:B4 4:E5",
                   "A2 | G3 C4 E4 B4 | 0:E5 4:B4", "C2 | G3 C4 E4 G4 | 0:G5", "G2 | G3 B3 D4 G4 | 0:D5 4:B4", "D2 | A3 C4 D4 G4 | 0:A4"]},
    "uplifting": {
        "about": "bright picked notes, a light shaker and chords that climb",
        "bpm": 90, "beats": 4, "arp": (0, 1, 2, 3, 2, 3, 1, 2), "step": 0.5, "lift": (0.6, 0.85, 1.0, 0.65), "pad": 0.7, "bass": 0.9,
        "shaker": 0.5, "kick": 0.35,
        "chords": ["F2 | A3 C4 E4 G4 | 0:G4", "G2 | B3 D4 G4 B4 | 0:B4 2:D5", "A2 | A3 C4 E4 G4 | 0:C5", "E2 | G3 B3 E4 G4 | 2:B4",
                   "F2 | A3 C4 E4 A4 | 0:A4 2:C5", "C2 | G3 C4 E4 G4 | 0:E5", "D2 | A3 D4 F4 A4 | 0:F5 2:E5", "G2 | G3 C4 D4 G4 | 0:D5",
                   "A2 | A3 C4 E4 A4 | 0:E5 2:A5", "F2 | A3 C4 F4 A4 | 0:G5", "C2 | G3 C4 E4 G4 | 0:E5 2:G5", "G2 | B3 D4 G4 B4 | 0:D5",
                   "A2 | A3 C4 E4 A4 | 0:C5 2:E5", "F2 | A3 C4 F4 A4 | 0:F5", "D2 | A3 D4 F4 A4 | 0:A5 2:F5", "G2 | G3 C4 D4 G4 | 0:G5",
                   "F2 | A3 C4 E4 G4 | 0:A5", "G2 | B3 D4 G4 B4 | 0:B5 2:G5", "E2 | G3 B3 E4 G4 | 0:G5", "A2 | A3 C4 E4 A4 | 0:E5 2:C5",
                   "F2 | A3 C4 E4 A4 | 0:A5 2:G5", "C2 | G3 C4 E4 G4 | 0:E5", "D2 | A3 D4 F4 A4 | 0:F5", "G2 | G3 C4 D4 G4 | 0:D5 2:G5",
                   "A2 | A3 C4 E4 A4 | 0:E5", "E2 | G3 B3 E4 G4 | 0:B4", "F2 | A3 C4 E4 G4 | 0:C5 2:A4", "C2 | G3 C4 E4 G4 | 0:G4",
                   "D2 | A3 D4 F4 A4 | 0:A4", "A2 | A3 C4 E4 G4 | 2:C5", "F2 | A3 C4 E4 G4 | 0:A4", "G2 | G3 C4 D4 F4 | 0:D5"]},
    "light-drive": {
        "about": "a soft beat and muted picking that keep things moving without shouting",
        "bpm": 100, "beats": 8, "arp": (0, 2, 3, 2, 1, 3, 2, 3), "step": 0.5, "lift": (0.65, 0.85, 1.0, 0.7), "pad": 0.6, "bass": 1.0,
        "voice": "pluck", "shaker": 0.6, "kick": 0.8, "bass_step": 1,
        "chords": ["A1 | A3 C4 E4 G4 | 0:E5", "F2 | A3 C4 E4 A4 | 0:C5 6:D5", "C2 | G3 C4 E4 B4 | 0:E5 4:G5", "G2 | G3 B3 D4 A4 | 0:D5",
                   "A1 | A3 C4 E4 G4 | 0:A5 6:G5", "F2 | A3 C4 E4 A4 | 0:E5", "D2 | A3 D4 F4 C5 | 0:F5 4:E5", "E2 | G3 B3 D4 A4 | 0:D5 4:B4",
                   "F2 | A3 C4 E4 G4 | 0:A4 4:C5", "G2 | G3 B3 D4 A4 | 0:B4 4:D5", "A1 | A3 C4 E4 B4 | 0:E5 6:G5", "C2 | G3 C4 E4 G4 | 0:C5",
                   "F2 | A3 C4 E4 A4 | 0:A5 4:G5", "C2 | G3 C4 E4 G4 | 0:E5", "D2 | A3 D4 F4 A4 | 0:F5 4:D5", "G2 | G3 C4 D4 G4 | 0:D5"]},
}

NAMES = {"C": 0, "C#": 1, "D": 2, "D#": 3, "E": 4, "F": 5, "F#": 6, "G": 7, "G#": 8, "A": 9, "A#": 10, "B": 11}


def pitch(note):
    name, octave = re.match(r"([A-G]#?)(\d)$", note).groups()
    return 440.0 * 2 ** ((NAMES[name] + 12 * (int(octave) - 4) - 9) / 12.0)


# ============================================================================= instruments
def ease(n):
    """0 to 1 over n samples with no corner at either end."""
    return 0.5 - 0.5 * np.cos(np.pi * np.arange(n) / max(1, n))


def pan(mono, where):
    """where: -1 left to 1 right, never all the way to one side."""
    angle = (where * 0.6 + 1) * np.pi / 4
    return np.stack([mono * np.cos(angle), mono * np.sin(angle)])


def struck(rng, hz, loud, ring):
    """A soft hammer or a finger on a string: high partials die first. `ring` is how long it lasts."""
    last = ring * (220.0 / hz) ** 0.4
    t = np.arange(int(min(6.0, last * 4) * RATE)) / RATE
    out = np.zeros_like(t)
    for n in range(1, 13):
        partial = hz * n * np.sqrt(1 + 0.0004 * n * n)
        out += loud ** (1 + 0.12 * n) / n ** 1.05 * np.exp(-t * n ** 0.7 / last) * np.sin(2 * np.pi * partial * t + rng.uniform(0, 0.4))
    out[:384] *= ease(384)                          # 8 ms: felt, not metal
    out[-2400:] *= ease(2400)[::-1]
    return out


def held(rng, hz, seconds, fade):
    """One note of a held chord: three voices a hair apart, spread left to right, breathing in and out."""
    n = int((seconds + fade) * RATE)
    t, out = np.arange(n) / RATE, np.zeros((2, n))
    for cents, side in ((-4, -0.9), (0, 0.0), (4, 0.9)):
        voice, start = hz * 2 ** (cents / 1200.0), rng.uniform(0, 2 * np.pi, 12)
        wave_ = sum(np.sin(2 * np.pi * voice * h * t + start[h - 1]) / h ** 1.5 for h in range(1, 13))
        out += pan(wave_, side)
    edge = int(fade * RATE)
    out[:, :edge] *= np.sin(np.pi / 2 * ease(edge))         # equal power, so chords melt into each other
    out[:, -edge:] *= np.cos(np.pi / 2 * ease(edge))
    return out / 3


def low(hz, seconds):
    t = np.arange(int(seconds * RATE)) / RATE
    out = (np.sin(2 * np.pi * hz * t) + 0.6 * np.sin(4 * np.pi * hz * t) + 0.35 * np.sin(6 * np.pi * hz * t)) * np.exp(-t / (seconds * 0.7))
    out[:1440] *= ease(1440)
    out[-4800:] *= ease(4800)[::-1]
    return out


def shaker(rng):
    n = int(0.07 * RATE)
    sos = signal.butter(2, [3500, 8000], btype="band", fs=RATE, output="sos")
    return signal.sosfilt(sos, rng.standard_normal(n)) * ease(n)[::-1] * np.minimum(1, np.arange(n) / 700.0)


def kick():
    t = np.arange(int(0.3 * RATE)) / RATE
    out = np.sin(2 * np.pi * (52 * t + 55 * 0.03 * (1 - np.exp(-t / 0.03)))) * np.exp(-t / 0.09)
    out[:240] *= ease(240)
    return out


# ============================================================================= a bed
def onto(loop, at, sound):
    """Add a sound to the loop at a sample; what runs past the end carries on at the beginning."""
    sound = sound if sound.ndim == 2 else np.stack([sound, sound])
    at, done = int(at) % loop.shape[1], 0
    while done < sound.shape[1]:
        n = min(sound.shape[1] - done, loop.shape[1] - at)
        loop[:, at:at + n] += sound[:, done:done + n]
        at, done = 0, done + n


def room(rng, size, seconds=2.4):
    """The echo of a soft room: noise that dies away and loses its brightness."""
    n = int(seconds * RATE)
    both = rng.standard_normal(n)                   # part of the echo is the same on both sides: phones play one speaker
    tail = (rng.standard_normal((2, n)) + both) * np.exp(-np.arange(n) / RATE / (seconds / 5.0))
    tail = signal.sosfilt(signal.butter(1, 2500, fs=RATE, output="sos"), tail)
    out = np.zeros((2, size))
    out[:, :n] = tail / np.sqrt((tail ** 2).sum(axis=1, keepdims=True))
    return out


def tone_curve(size):
    """Rumble out, a soft top, and a dip where consonants live, so a voice stays easy to follow."""
    hz = np.maximum(fft.rfftfreq(size, 1.0 / RATE), 1e-3)
    dip = 10 ** (-4 / 20.0 * np.exp(-(np.log2(hz / 2800.0) / 0.8) ** 2))
    return dip / np.sqrt(1 + (38.0 / hz) ** 6) / np.sqrt(1 + (hz / 9000.0) ** 4)


def make_bed(name):
    bed = BEDS[name]
    rng = np.random.default_rng(sum(ord(c) * 31 ** i for i, c in enumerate(name)) % 2 ** 32)
    beat = RATE * 60 // bed["bpm"]
    size = beat * bed["beats"] * len(bed["chords"])
    dry, wet = np.zeros((2, size)), np.zeros((2, size))
    corners = np.array(list(bed["lift"]) + [bed["lift"][0]])

    def lift(at):
        return float(np.interp(at / size * 4, range(5), corners))
    ring = 0.35 if bed.get("voice") == "pluck" else 1.5
    for c, chord in enumerate(bed["chords"]):
        bass, notes, tune = [part.split() for part in chord.split("|")]
        start, seconds = c * bed["beats"] * beat, bed["beats"] * beat / RATE
        fade = min(1.6, seconds * 0.45)
        for i, note in enumerate(notes):
            onto(wet, start - fade / 2 * RATE, held(rng, pitch(note), seconds, fade) * 0.085 * bed["pad"])
        each = bed.get("bass_step") or bed["beats"]
        for b in np.arange(0, bed["beats"], each):
            onto(dry, start + b * beat, low(pitch(bass[0]), each * beat / RATE * 1.02) * 0.075 * bed["bass"] * (1.0 if b % 4 == 0 else 0.75))
        for k in range(int(bed["beats"] / bed["step"])):
            at = start + k * bed["step"] * beat + rng.normal(0, 0.004) * RATE       # nobody plays like a clock
            i = bed["arp"][k % len(bed["arp"])] % len(notes)
            loud = lift(start) * (1.0 if k % 4 == 0 else 0.78) * rng.uniform(0.88, 1.0)
            onto(wet, at, pan(struck(rng, pitch(notes[i]), loud, ring) * 0.13, i / 1.5 - 1))
        for item in tune:
            b, note = item.split(":")
            at = start + float(b) * beat + rng.normal(0, 0.006) * RATE
            onto(wet, at, pan(struck(rng, pitch(note), 0.6 + 0.3 * lift(start), 1.7) * 0.15, 0.25))
        for b in range(bed["beats"]):
            if bed.get("kick") and b % 2 == 0:
                onto(dry, start + b * beat, kick() * 0.16 * bed["kick"] * lift(start))
            for half in ((0.5,) if not bed.get("shaker") else (0, 0.5)):
                if bed.get("shaker"):
                    onto(wet, start + (b + half) * beat, shaker(rng) * 0.03 * bed["shaker"] * lift(start) * (1.0 if half else 0.5))
    spectrum = fft.rfft(wet, axis=1)
    mixed = fft.rfft(dry, axis=1) + spectrum * (0.75 + 0.5 * fft.rfft(room(rng, size), axis=1))
    mixed *= tone_curve(size)
    mixed[:, 0] = 0
    out = fft.irfft(mixed, n=size, axis=1)
    # A tenth of a second of the old ending goes in front, so the first notes start inside the file
    # and not on its edge, where packing the sound could dull them.
    return np.roll(out, RATE // 10, axis=1) / np.abs(out).max() * 0.5


# ============================================================================= effects
def glide(rng, seconds, start, end, width, top, curve=2.0):
    """Noise through a filter that slides from one pitch to another, swelling to its loudest at `top`."""
    n, block = int(seconds * RATE), 256
    noise, out, memory = rng.standard_normal(n), np.zeros(n), np.zeros((2, 2))
    for i, hz in enumerate(np.geomspace(start, end, n // block + 1)):
        part = slice(i * block, min(n, (i + 1) * block))
        edges = [max(40, hz - hz / width / 2), min(RATE / 2 - 100, hz + hz / width / 2)]
        sos = signal.butter(2, edges, btype="band", fs=RATE, output="sos")
        if noise[part].size:
            out[part], memory = signal.sosfilt(sos, noise[part], zi=memory)
    return out * swell(n, top, curve)


def swell(n, top, curve=2.0):
    x = np.linspace(0, 1, n)
    return np.where(x < top, (x / top).clip(0, 1) ** curve, ((1 - x) / (1 - top)).clip(0, 1) ** curve)


def sung(hz):
    """A sine that follows a changing pitch."""
    return np.sin(2 * np.pi * np.cumsum(hz) / RATE)


def whoosh(rng, seconds, start, end, width, top):
    return glide(rng, seconds, start, end, width, top) + 0.5 * glide(rng, seconds, start * 0.6, end * 0.6, width * 0.5, top)


def swipe(rng, seconds, start, end, width):
    out = glide(rng, seconds, start, end, width, 0.35, 1.5)
    return out + 0.15 * sung(np.geomspace(start / 2, end / 2, len(out))) * swell(len(out), 0.3)


def riser(rng, seconds, start, end, tone):
    out = glide(rng, seconds, start, end, 1.5, 0.98, 2.5)
    return out + 0.5 * sung(np.geomspace(tone, tone * 4, len(out))) * np.linspace(0, 1, len(out)) ** 2


def shimmer(rng, seconds, base, ratios, flutter, decay):
    t = np.arange(int(seconds * RATE)) / RATE
    out = np.zeros_like(t)
    for k, ratio in enumerate(ratios):
        late = t - k * 0.045
        fall = np.where(late >= 0, np.exp(-late * decay * (1 + 0.15 * k)), 0)
        shake = 0.6 + 0.4 * np.sin(2 * np.pi * (flutter + k) * t + rng.uniform(0, 6.28))
        out += np.sin(2 * np.pi * base * ratio * t + rng.uniform(0, 6.28)) * fall * shake / (1 + 0.25 * k)
    return out


def flash(rng):
    t = np.arange(int(0.42 * RATE)) / RATE
    bright = signal.sosfilt(signal.butter(2, 2500, btype="high", fs=RATE, output="sos"), rng.standard_normal(len(t)))
    return (bright * np.exp(-t * 11) + 0.6 * glide(rng, 0.42, 9000, 1500, 1.2, 0.05, 1.5)
            + 0.25 * np.sin(2 * np.pi * 3200 * t) * np.exp(-t * 18))


def grit(rng, seconds, crowd, low_hz, high_hz, grain_ms):
    """A handful of small dry grains, thick at first and thinning out."""
    n = int(seconds * RATE)
    out = np.zeros(n)
    sos = signal.butter(2, [low_hz, high_hz], btype="band", fs=RATE, output="sos")
    for at in (rng.random(int(crowd * seconds)) ** 1.8 * n * 0.95).astype(int):
        size = int(rng.uniform(0.4, 1.0) * grain_ms * RATE / 1000)
        grain = signal.sosfilt(sos, rng.standard_normal(size)) * np.hanning(size)
        grain *= rng.uniform(0.2, 1.0) * np.exp(-at / n * 3)
        out[at:at + size] += grain[:n - at]
    return out


def thud(rng, seconds, top_hz, end_hz, felt):
    """Something soft set down: a low tone that drops, a little body above it so a phone can play it,
    and a puff of dull noise at the start."""
    t = np.arange(int(seconds * RATE)) / RATE
    fall = end_hz + (top_hz - end_hz) * np.exp(-t / 0.03)
    puff = signal.sosfilt(signal.butter(2, [90, 700], btype="band", fs=RATE, output="sos"), rng.standard_normal(len(t)))
    return (sung(fall) + 0.45 * sung(fall * 2.3) * np.exp(-t / 0.04)) * np.exp(-t / (seconds / 5.0)) + felt * puff * np.exp(-t / 0.025)


def paper(rng, seconds, flaps, low_hz, high_hz):
    """A page: a dry rustle that swells, made uneven by the sheet bending, then the flap as it lands."""
    n = int(seconds * RATE)
    sos = signal.butter(2, [low_hz, high_hz], btype="band", fs=RATE, output="sos")
    rustle = signal.sosfilt(sos, rng.standard_normal(n)) * swell(n, 0.55, 1.4)
    bend = np.interp(np.arange(n), np.linspace(0, n, flaps), rng.uniform(0.15, 1.0, flaps) ** 1.6)
    land = int(n * 0.72)
    t = np.arange(n - land) / RATE
    slap = signal.sosfilt(signal.butter(2, [300, 2600], btype="band", fs=RATE, output="sos"), rng.standard_normal(n - land))
    out = rustle * bend
    out[land:] += 0.8 * slap * np.exp(-t / 0.018) * np.minimum(1, t / 0.002)
    return out


# name: (kind, moods, seed, how it is made)
EFFECTS = {
    "whoosh-soft-01": ("whoosh", "gentle", 1, lambda r: whoosh(r, 0.65, 400, 2200, 1.0, 0.45)),
    "whoosh-soft-02": ("whoosh", "gentle", 2, lambda r: whoosh(r, 0.8, 300, 1600, 0.8, 0.5)),
    "whoosh-fast-01": ("whoosh", "punchy", 3, lambda r: whoosh(r, 0.28, 1200, 7000, 1.6, 0.4)),
    "whoosh-fast-02": ("whoosh", "punchy", 4, lambda r: whoosh(r, 0.22, 7500, 900, 1.8, 0.35)),
    "swipe-slide-01": ("swipe", "gentle", 5, lambda r: swipe(r, 0.30, 700, 3500, 1.4)),
    "swipe-slide-02": ("swipe", "punchy", 6, lambda r: swipe(r, 0.2, 5000, 1200, 2.0)),
    "shimmer-sparkle-01": ("shimmer", "gentle", 7, lambda r: shimmer(r, 1.6, 1568, [1, 1.26, 1.5, 2, 2.52, 3], 6, 2.6)),
    "shimmer-sparkle-02": ("shimmer", "punchy", 8, lambda r: shimmer(r, 1.1, 2349, [1, 1.5, 2, 2.67, 3.0, 4], 9, 4.2)),
    "riser-short-01": ("riser", "gentle", 9, lambda r: riser(r, 0.8, 300, 5000, 220)),
    "riser-short-02": ("riser", "punchy", 10, lambda r: riser(r, 0.55, 800, 8000, 400)),
    "grit-soil-01": ("grit", "gentle", 11, lambda r: grit(r, 0.55, 260, 250, 3500, 12)),
    "grit-soil-02": ("grit", "gentle punchy", 12, lambda r: grit(r, 0.4, 340, 400, 5000, 7)),
    "flash-whoosh-white-01": ("flash", "punchy", 13, flash),
    "thud-soft-01": ("thud", "gentle punchy", 14, lambda r: thud(r, 0.5, 130, 62, 0.5)),
    "thud-soft-02": ("thud", "gentle", 15, lambda r: thud(r, 0.26, 190, 95, 0.35)),
    "paper-page-01": ("paper", "gentle", 16, lambda r: paper(r, 0.62, 16, 900, 7000)),
    "paper-page-02": ("paper", "gentle punchy", 17, lambda r: paper(r, 0.28, 9, 1400, 9000)),
}
KENNEY = {
    "pop-soft-01": ("pop", "gentle", "drop_001"), "pop-soft-02": ("pop", "gentle punchy", "drop_002"),
    "pop-soft-03": ("pop", "gentle", "drop_003"), "click-tick-01": ("click", "punchy", "click_002"),
    "click-tick-02": ("click", "punchy", "click_004"), "click-tick-03": ("click", "gentle punchy", "tick_002"),
}


def make_effect(name):
    """The sound, cut to where it is heard, with soft edges and its loudest point at -3 dB."""
    kind, _moods, seed, how = EFFECTS[name]
    out = how(np.random.default_rng(seed))
    out = out - out.mean()
    heard = np.where(np.abs(out) > np.abs(out).max() * 10 ** (-50 / 20.0))[0]
    out = out[heard[0]:heard[-1] + 1].copy()
    into, away = int((0.002 if kind in ("grit", "flash", "thud") else 0.004) * RATE), min(int(0.03 * RATE), len(out) // 2)
    out[:into] *= np.linspace(0, 1, into)
    out[-away:] *= np.linspace(1, 0, away)
    return out / np.abs(out).max() * EFFECT_PEAK


# ============================================================================= files
def save_wav(path, sound):
    """`sound`: one row of samples, or two for left and right."""
    rows = np.atleast_2d(sound)
    with wave.open(path, "wb") as f:
        f.setnchannels(rows.shape[0])
        f.setsampwidth(2)
        f.setframerate(RATE)
        f.writeframes(np.rint(rows.T * 32767).clip(-32768, 32767).astype("<i2").tobytes())


def main(only=()):
    from smf.video import sounds
    unknown = set(only) - set(BEDS) - set(EFFECTS)
    if unknown:
        raise SystemExit("There is nothing here to make called: %s." % ", ".join(sorted(unknown)))
    rows = []
    for name, bed in BEDS.items():
        path = os.path.join(HERE, "music", name + ".mp3")
        if not only or name in only:
            with tempfile.TemporaryDirectory() as scratch:
                plain = os.path.join(scratch, name + ".wav")
                save_wav(plain, make_bed(name))
                sounds.level_music(plain, path, bitrate="96k")
        rows.append({"name": name, "file": "music/%s.mp3" % name, "kind": "music", "mood": [name], "about": bed["about"],
                     "source": OURS, "licence": OUR_LICENCE})
    for name, (kind, moods, _seed, _how) in EFFECTS.items():
        if not only or name in only:
            save_wav(os.path.join(HERE, "effects", name + ".wav"), make_effect(name))
        rows.append({"name": name, "file": "effects/%s.wav" % name, "kind": kind, "mood": moods.split(),
                     "source": OURS, "licence": OUR_LICENCE})
    for name, (kind, moods, original) in KENNEY.items():
        rows.append({"name": name, "file": "effects/%s.wav" % name, "kind": kind, "mood": moods.split(),
                     "source": "Kenney, Interface Sounds 1.0 (%s), trimmed and levelled: https://kenney.nl/assets/interface-sounds"
                               % original, "licence": CC0})
    for row in rows:
        row["seconds"] = round(common.probe_duration(os.path.join(HERE, *row["file"].split("/"))), 3)
    common.write_json_atomic(os.path.join(HERE, "manifest.json"), {
        "about": "The starter sounds every brand gets. Written by make_sounds.py. Levels are volumes against a voice "
                 "levelled to about -17 LUFS: beds are about -20 LUFS as files, effects peak at -3 dB.",
        "levels": {"music": 0.12, "effect_least": 0.05, "effect_most": 0.11, "finished_lufs": -14},
        "sounds": rows})
    print("%d sounds in the library." % len(rows))


if __name__ == "__main__":
    main(sys.argv[1:])
