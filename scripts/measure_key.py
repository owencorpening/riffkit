#!/usr/bin/env python3
"""How often song_key.py is right, on songs made here in all 24 keys.

    .venv/bin/python scripts/measure_key.py [recording ...]

Each song is a loop of chords with a bass, with and without a melody, at a
known tuning. The weights in song_key.py were set by hand; its two limits were
chosen on SEEN. FRESH was made afterwards and run once. If you change
song_key.py because of FRESH, it isn't fresh any more: make new loops.
Results and what they mean: docs/evaluations/key.md.
"""
import sys
from collections import Counter
from multiprocessing import Pool
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import song_key as sk  # noqa: E402
import song_tuning as st  # noqa: E402

SR = st.SAMPLE_RATE
CHORDS = {"M": (0, 4, 7), "m": (0, 3, 7), "7": (0, 4, 7, 10)}
MAJOR, MINOR = (0, 2, 4, 5, 7, 9, 11), (0, 2, 3, 5, 7, 8, 10)
# Name: minor?, and the chords as semitones above home with their kind.
SEEN = {
    "I IV V I": (0, "0M 5M 7M 0M"), "I V vi IV": (0, "0M 7M 9m 5M"), "I vi IV V": (0, "0M 9m 5M 7M"),
    "i iv V i": (1, "0m 5m 7M 0m"), "i VI III VII": (1, "0m 8M 3M 10M"), "i VII VI VII": (1, "0m 10M 8M 10M"),
    "12-bar blues": (0, "07 07 07 07 57 57 07 07 77 57 07 77"), "ii V I": (0, "2m 7M 0M 0M"),
    "I bVII IV I": (0, "0M 10M 5M 0M"), "I iii IV V": (0, "0M 4m 5M 7M"), "vi IV I V": (0, "9m 5M 0M 7M"),
    "i iv i v": (1, "0m 5m 0m 7m"), "i VII VI V": (1, "0m 10M 8M 7M"), "i iv VII III": (1, "0m 5m 10M 3M"),
}
FRESH = {
    "I IV I V": (0, "0M 5M 0M 7M"), "I V IV V": (0, "0M 7M 5M 7M"), "I ii IV I": (0, "0M 2m 5M 0M"),
    "I vi ii V": (0, "0M 9m 2m 7M"), "IV I V I": (0, "5M 0M 7M 0M"), "i VI iv V": (1, "0m 8M 5m 7M"),
    "i III VII iv": (1, "0m 3M 10M 5m"), "i v VI iv": (1, "0m 7m 8M 5m"), "i VI VII i": (1, "0m 8M 10M 0m"),
    "i iv i V": (1, "0m 5m 0m 7M"),
}
SCALES = {"major scale": (0, MAJOR), "natural minor scale": (1, MINOR), "harmonic minor scale": (1, (0, 2, 3, 5, 7, 8, 11))}


def pluck(midi, cents, n, dull=1.0):
    f = 440 * 2 ** ((midi - 69 + cents / 100) / 12)
    x = np.arange(n) / SR
    return sum(np.sin(2 * np.pi * f * h * np.sqrt(1 + 1e-4 * h * h) * x + h) * np.exp(-x * (1 + .4 * h)) / h ** dull
               for h in range(1, 9) if f * h < SR / 2)


def loop(chords, home, seed, cents=0, melody=None, seconds=32, dull=1.0):
    """chords, one a second, over a bass; melody: a scale to play from."""
    rng = np.random.default_rng(seed)
    chords = [(int(c[:-1]), c[-1]) for c in chords.split()]
    count = seconds - seconds % len(chords)
    out = []
    for i in range(count):
        step, kind = chords[i % len(chords)]
        root = 48 + (home + step) % 12
        x = sum(.6 * pluck(root + t + 12 * (t < rng.integers(0, 8)), cents, SR, dull) for t in CHORDS[kind])
        x = x + pluck(root - 12, cents, SR, dull)
        half = SR // 2
        for j in range(2 if melody else 0):
            note = melody[rng.integers(len(melody))] if rng.random() < .5 else (step + CHORDS[kind][rng.integers(3)]) % 12
            x[j * half:j * half + half] += .8 * pluck(60 + home + note, cents, half, dull)
        out.append(x)
    x = np.concatenate(out)
    return x / np.abs(x).max() * .5 + rng.normal(0, .02, len(x))


def scale(steps, home):
    """Up and down twice, ending at home."""
    up = [*steps, 12]
    x = np.concatenate([pluck(48 + home + s, 0, SR // 2) for s in (up + up[-2:0:-1] + [0]) * 2] + [pluck(48 + home, 0, SR)])
    return x / np.abs(x).max() * .5


def hear(samples):
    tuning, notes = st.listen(samples)
    return sk.guess(notes, tuning.cents) if tuning.cents is not None else sk.Guess(None, why=tuning.why)


def verdict(found, key):
    if found.key is None:
        return "declined"
    if found.key == key:
        return "right"
    return "relative" if found.key == sk.relative(key) else "parallel" if found.key.note == key.note else "wrong"


def _one(job):
    group, name, home, melody = job
    if group == "scales":
        minor, steps = SCALES[name]
        found = hear(scale(steps, home))
    else:
        minor, chords = (SEEN if group == "seen" else FRESH)[name]
        found = hear(loop(chords, home, home + (0 if group == "seen" else 200), cents=home * 7 % 40 - 20,
                          melody=(MINOR if minor else MAJOR) if melody else None, dull=1 + .1 * (home % 4)))
    return group, name, verdict(found, sk.Key(home, bool(minor))), found.sure


def main(recordings):
    jobs = [(group, name, home, melody) for group, loops in (("seen", SEEN), ("fresh", FRESH), ("scales", SCALES))
            for name in loops for home in range(12) for melody in ((False,) if group == "scales" else (False, True))]
    with Pool() as pool:
        results = pool.map(_one, jobs, 4)
    kinds = ("right", "relative", "parallel", "wrong", "declined")
    print("| Songs | Tried | " + " | ".join(k.capitalize() for k in kinds) + " | Said fairly sure | Of those right |\n|" + " :--- |" + " ---: |" * 8)
    for group in ("seen", "fresh", "scales"):
        rows = [r for r in results if r[0] == group]
        for name in [*dict.fromkeys(r[1] for r in rows), None]:
            part = [r for r in rows if name in (None, r[1])]
            counts, sure = Counter(r[2] for r in part), [r[2] for r in part if r[3]]
            cells = [f"**All {group}**" if name is None else name, len(part), *(counts[k] for k in kinds), len(sure), sure.count("right")]
            print("| " + " | ".join(map(str, cells)) + " |")
    if recordings:
        import setlist_split
    for path in recordings:
        print(f"\n{Path(path).name}: {sk.describe(hear(setlist_split.load_mono_audio(Path(path), SR)))}")


if __name__ == "__main__":
    main(sys.argv[1:])
