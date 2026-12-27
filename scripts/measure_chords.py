#!/usr/bin/env python3
"""How often chords.py is right, on songs made here in all 12 keys.

    .venv/bin/python scripts/measure_chords.py [seen|fresh] [recording ...]

THE TARGET, set on 2026-12-26 before the first run: on the fresh songs, the
right name for at least 85% of the time, for at least 75% in every key, and for
at least 90% of the time that has a name. "N" where there is a chord counts as wrong.

Each song is a loop of chords with a bass, off A=440 by up to 40 cents, played
in one of several ways. The numbers in chords.py were chosen on SEEN. FRESH has
other loops and another sound; if you change chords.py because of it, it isn't
fresh any more: make new ones. Results: docs/evaluations/chords.md.
"""
import sys
from collections import Counter, defaultdict
from multiprocessing import Pool
from pathlib import Path

import numpy as np

sys.path[:0] = [str(Path(__file__).resolve().parent.parent), str(Path(__file__).resolve().parent)]
import chords  # noqa: E402
import song_tuning as st  # noqa: E402
from measure_key import CHORDS, MAJOR, MINOR, pluck  # noqa: E402

SR = st.SAMPLE_RATE
WAYS = ("strummed", "picked", "with a tune", "bass not on the root")
# Name: minor?, seconds a chord, and the chords as semitones above home with their kind.
SEEN = {
    "I V vi IV": (0, 2.0, "0M 7M 9m 5M"), "I vi IV V7": (0, 1.5, "0M 9m 5M 77"), "12-bar blues": (0, 1.0, "07 07 07 07 57 57 07 07 77 57 07 77"),
    "i VII VI V7": (1, 2.0, "0m 10M 8M 77"), "ii V7 I": (0, 1.2, "2m 77 0M 0M"), "i iv v": (1, 1.6, "0m 5m 7m 0m"),
}
FRESH = {
    "I IV vi V": (0, 1.8, "0M 5M 9m 7M"), "I bVII IV I": (0, 1.4, "0M 10M 5M 0M"), "I iii IV iv": (0, 2.2, "0M 4m 5M 5m"),
    "i VI III VII": (1, 1.7, "0m 8M 3M 10M"), "I7 IV7 V7": (0, 1.3, "07 57 77 07"), "i iv V7 i": (1, 2.4, "0m 5m 77 0m"),
}


def reed(midi, cents, n, dull=1.0):
    """A held sound, like an organ: every overtone up to the eighth."""
    f = 440 * 2 ** ((midi - 69 + cents / 100) / 12)
    x = np.arange(n) / SR
    fade = np.minimum(1, np.minimum(x / .02, (n / SR - x) / .03))
    return fade * sum(np.sin(2 * np.pi * f * h * x + h * h) / h ** (dull + .3) for h in range(1, 9) if f * h < SR / 2)


def song(chord_list, home, way, seed, cents, seconds_each, sound, minor, seconds=30):
    rng = np.random.default_rng(seed)
    parts = [(int(c[:-1]), c[-1]) for c in chord_list.split()]
    n = int(seconds_each * SR)
    out, truth = [], []
    for i in range(int(seconds / seconds_each)):
        step, kind = parts[i % len(parts)]
        notes, root = CHORDS[kind], 48 + (home + step) % 12
        x = np.zeros(n)
        low = root - 12 + (notes[1 + i % 2] if way == WAYS[3] and i % 3 == 2 else 0)
        x += sound(low, cents, n)
        if way == "picked":
            each = n // 6
            for j in range(6):
                x[j * each:] += .7 * sound(root + (notes * 3)[j] + 12 * (j >= len(notes)), cents, n - j * each)
        else:
            for hit in (0, n // 2):
                for t in notes:
                    x[hit:] += .5 * sound(root + t + 12 * int(t < rng.integers(0, 8)), cents, n - hit)
        if way == "with a tune":
            scale, half = MINOR if minor else MAJOR, n // 4
            for j in range(4):
                note = scale[rng.integers(7)] if rng.random() < .5 else (step + notes[rng.integers(3)]) % 12
                x[j * half:j * half + half] += .7 * sound(60 + home + note, cents, half)
        out.append(x)
        truth.append((i * n / SR, (i + 1) * n / SR, (home + step) % 12 + {"M": 0, "m": 12, "7": 24}[kind]))
    x = np.concatenate(out)
    return x / np.abs(x).max() * .5 + rng.normal(0, .01, len(x)), truth


def nothing(which, seed):
    """Sounds with no chord in them."""
    rng = np.random.default_rng(seed)
    n = 12 * SR
    if which == "silence":
        return np.zeros(n)
    if which == "hiss":
        return rng.normal(0, .1, n)
    if which == "one note":
        return np.concatenate([pluck(45 + seed % 12, 0, SR) for _ in range(12)]) * .2
    if which == "root and fifth only":
        return np.concatenate([sum(pluck(45 + seed % 12 + t, 0, SR) for t in (0, 7, 12)) for _ in range(12)]) * .1
    return np.concatenate([sum(pluck(48 + seed % 12 + t, 0, 2 * SR) for t in (0, 1, 2, 3, 4)) for _ in range(6)]) * .1


def kind_of(found, true):
    if found == true:
        return "right"
    if found is None:
        return "N"
    if found % 12 == true % 12:
        return "major for minor, or back" if (found // 12 == 1) != (true // 12 == 1) else "seventh missed or added"
    shared = [{(c % 12 + t) % 12 for t in ((0, 3, 7) if c // 12 == 1 else (0, 4, 7))} for c in (found, true)]
    return "another chord with two of its notes" if len(shared[0] & shared[1]) == 2 else "another chord"


def compare(found, truth):
    """Seconds of each kind of answer, in steps of 10 ms."""
    seconds = Counter()
    for t in np.arange(0.005, truth[-1][1], 0.01):
        true = next(c for a, b, c in truth if a <= t < b)
        seconds[kind_of(next((c for a, b, c in found if a <= t < b), None), true)] += 0.01
    return seconds


def _one(job):
    group, name, home, way = job
    if group == "none":
        x = nothing(name, home)
        tuning, _ = st.listen(x)
        found = chords.find_in(x, tuning.cents or 0.0)
        return group, name, home, way, Counter({"N": sum(b - a for a, b, c in found if c is None), "named": sum(b - a for a, b, c in found if c is not None)})
    minor, each, loop = (SEEN if group == "seen" else FRESH)[name]
    sound = pluck if (group == "seen") or home % 2 else reed
    x, truth = song(loop, home, way, home + 50 * WAYS.index(way) + (0 if group == "seen" else 900), home * 17 % 80 - 40, each, sound, minor)
    tuning, _ = st.listen(x)
    return group, name, home, way, compare(chords.find_in(x, tuning.cents) if tuning.cents is not None else [], truth)


NAMES = ("right", "seventh missed or added", "major for minor, or back", "another chord with two of its notes", "another chord", "N")


def main(args):
    groups = [a for a in args if a in ("seen", "fresh")] or ["seen", "fresh"]
    jobs = [(g, name, home, way) for g in groups for name in (SEEN if g == "seen" else FRESH) for home in range(12) for way in WAYS]
    jobs += [("none", name, home, "") for name in ("silence", "hiss", "one note", "root and fifth only", "five notes in a row") for home in range(0, 12, 3)]
    with Pool(6) as pool:
        results = pool.map(_one, jobs, 4)
    print("| Songs | " + " | ".join(n[0].upper() + n[1:] for n in NAMES) + " |\n| :--- |" + " ---: |" * len(NAMES))
    for group in groups:
        rows = [r for r in results if r[0] == group]
        by = defaultdict(Counter)
        for _, name, home, way, seconds in rows:
            for key in ((0, name), (1, way), (2, f"**All {group}**")):
                by[key].update(seconds)
        for (_, label), seconds in sorted(by.items(), key=lambda kv: kv[0][0]):
            total = sum(seconds.values())
            print(f"| {label} | " + " | ".join(f"{100 * seconds[n] / total:.0f}%" for n in NAMES) + " |")
        everything = by[(2, f"**All {group}**")]
        keys = []
        for home in range(12):
            part = sum((r[4] for r in rows if r[2] == home), Counter())
            keys.append(100 * part["right"] / sum(part.values()))
        total, named = sum(everything.values()), sum(everything.values()) - everything["N"]
        print(f"\n{group}: right {100 * everything['right'] / total:.1f}% of the time; worst key {min(keys):.0f}%; "
              f"of the time with a name, right {100 * everything['right'] / named:.1f}%\n")
    print("| No chord in it | Given a name |\n| :--- | ---: |")
    for name in dict.fromkeys(r[1] for r in results if r[0] == "none"):
        part = sum((r[4] for r in results if r[:2] == ("none", name)), Counter())
        print(f"| {name} | {100 * part['named'] / sum(part.values()):.0f}% |")
    for path in (a for a in args if a not in ("seen", "fresh")):
        import setlist_split
        x = setlist_split.load_mono_audio(Path(path), SR)
        tuning, _ = st.listen(x)
        print(f"\n{Path(path).name}: " + ", ".join(f"{a:.1f} {'N' if c is None else chords.name(c % 12, chords.KINDS[c // 12])}"
                                                     for a, b, c in chords.find_in(x, tuning.cents or 0.0)))


if __name__ == "__main__":
    main(sys.argv[1:])
