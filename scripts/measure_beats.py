#!/usr/bin/env python3
"""How close beats.py gets, on songs made here whose downbeats are known.

    .venv/bin/python scripts/measure_beats.py [recording ...]

The target was set before the first result was seen: in each song, at least 9
of 10 downbeats have one of Riffkit's within 50 ms, and at least 9 of 10 of
Riffkit's are real. Then things with no beat, where Riffkit should find none;
notes at random times are only counted, no target was set for them.
Results and what they mean: docs/evaluations/beats.md.
"""
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "scripts")]
import beats  # noqa: E402
import score_beats  # noqa: E402

SR = beats.SAMPLE_RATE
CHORDS = ((45, 52, 57, 61), (50, 57, 62, 66), (52, 59, 64, 68), (45, 52, 57, 61))  # A D E A
SCALE = (69, 71, 73, 76, 78)


def _note(midi, seconds, fade):
    x = np.arange(int(seconds * SR)) / SR
    f = 440 * 2 ** ((midi - 69) / 12)
    return sum(np.sin(2 * np.pi * f * h * x) * np.exp(-x * fade * h) / h for h in range(1, 6))


def _kick():
    x = np.arange(int(.25 * SR)) / SR
    return np.sin(2 * np.pi * (45 * x + 6 * (1 - np.exp(-x * 30)))) * np.exp(-x * 14)


def _noise(rng, seconds, fade):
    x = np.arange(int(seconds * SR)) / SR
    return rng.normal(0, 1, len(x)) * np.exp(-x * fade)


def song(per_bar, bpm, seconds=40.0, start=0.7, seed=1, drums=True):
    """A small band: drums, bass, chords and a tune. bpm: a number, or a
    (first, last) pair for one that drifts. Returns the sound and its downbeats."""
    rng = np.random.default_rng(seed)
    first, last = bpm if isinstance(bpm, tuple) else (bpm, bpm)
    times, now = [], start
    while now < seconds - 1:
        times.append(now)
        now += 60 / (first + (last - first) * now / seconds)
    out = np.zeros(int((seconds + 2) * SR))

    def add(at, sound, level):
        i = int(at * SR)
        out[i:i + len(sound)] += level * sound[:len(out) - i]

    for n, at in enumerate(times):
        place, chord = n % per_bar, CHORDS[n // per_bar % len(CHORDS)]
        length = (times[n + 1] if n + 1 < len(times) else now) - at
        if drums:
            if place in ((0, 2) if per_bar == 4 else (0,)):
                add(at, _kick(), .9)
            else:
                add(at, _noise(rng, .15, 28), .22)
            for half in (0, .5):
                add(at + half * length, _noise(rng, .04, 90), .08)
        if place == 0:
            for midi in chord[1:]:
                add(at, _note(midi, length * per_bar * .95, 1.2), .10)
        if place in (0, 2):
            add(at, _note(chord[0] - 12, length * .9, 2), .35)
        if rng.random() < .7:
            add(at + rng.choice((0, .5)) * length, _note(rng.choice(SCALE), length * .5, 3), .12)
    out = out[:int(seconds * SR)]
    return (out / np.abs(out).max() * .7).astype(np.float32), times[::per_bar]


def _drone():
    x = np.arange(30 * SR) / SR
    swell = 1 + .3 * np.sin(2 * np.pi * x / 11)
    return (.1 * swell * sum(np.sin(2 * np.pi * f * x) for f in (110, 164.8, 220, 277.2))).astype(np.float32)


def _loose_notes(seed):
    """Notes at random times, as someone tuning up."""
    rng, out, now = np.random.default_rng(seed), np.zeros(32 * SR), .5
    while now < 29:
        sound = _note(rng.choice(SCALE), 1, 3)
        out[int(now * SR):int(now * SR) + len(sound)] += .2 * sound
        now += rng.uniform(.15, 1.6)
    return out.astype(np.float32)


SONGS = {
    "Steady 4/4, 120": lambda: song(4, 120),
    "Steady 3/4, 96": lambda: song(3, 96, seed=2),
    "4/4 drifting from 100 to 110": lambda: song(4, (100, 110), seconds=80, seed=3),
    "4/4 drifting, no drums": lambda: song(4, (100, 110), seconds=60, seed=4, drums=False),
}
BEATLESS = {
    "Silence": lambda: np.zeros(20 * SR, np.float32),
    "Hiss": lambda: np.random.default_rng(6).normal(0, .1, 30 * SR).astype(np.float32),
    "A held chord": _drone,
}
# The two limits in beats.py were chosen on the songs above and on random notes
# made with seeds 5 to 12. These were made afterwards and run once.
FRESH = {
    "4/4, 84, no drums": lambda: song(4, 84, seed=21, drums=False),
    "4/4, 152": lambda: song(4, 152, seed=22),
    "3/4 drifting from 140 to 126": lambda: song(3, (140, 126), seed=23),
}
RANDOM_NOTES = range(30, 42)


def main(recordings):
    print("| Sound | Bars | Within 50 ms | Of Riffkit's, real | Median error | |\n| :--- | ---: | ---: | ---: | ---: | :--- |")
    ok = True
    for name, make in {**SONGS, **FRESH}.items():
        samples, marks = make()
        score = score_beats.compare(marks, [b.time for b in beats.find_in(samples) if b.beat == 1])
        ok &= score.passed
        middle = "" if score.median is None else f"{1000 * score.median:+.0f} ms"
        print(f"| {name} | {len(marks)} | {score.hit} of {score.marked} | {score.real} of {score.ours} | {middle} | "
              f"{'PASS' if score.passed else 'FAIL'} |", flush=True)
    print("\n| No beat in it | Found |\n| :--- | :--- |")
    for name, make in BEATLESS.items():
        found = beats.find_in(make())
        ok &= not found
        print(f"| {name} | {len(found) or 'none'} |", flush=True)
    fooled = sum(bool(beats.find_in(_loose_notes(seed))) for seed in RANDOM_NOTES)
    print(f"| Notes at random times, {len(RANDOM_NOTES)} tries | {f'in {fooled} of them' if fooled else 'none'} |", flush=True)
    long_song = song(4, (100, 110), seconds=240)[0]
    began = time.perf_counter()
    beats.find_in(long_song)
    print(f"\nA 4-minute song: {time.perf_counter() - began:.0f} s, once PyTorch is loaded")
    for path in recordings:
        print(f"\n{Path(path).name}: {beats.describe(beats.find(Path(path)))}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
