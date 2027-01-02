#!/usr/bin/env python3
"""How often sections.py finds the parts of a song, on songs made here with a known form.

    .venv/bin/python scripts/measure_sections.py [seen|tuning|fresh|none ...] [--each]

THE TARGET, set on 2026-12-26 before the first run: on the fresh songs, at least
80% of the edges have one of ours within 3 seconds, at least 80% of ours are
within 3 seconds of an edge, and of the pairs of moments that we or the song
call the same part, at least 80% agree (as F, the usual mean of the two shares).
Sounds without parts get no regions at all.

Each song has its form, chords, drums, singing and words. Playing is uneven, and
the stems leak into each other. The numbers in sections.py were chosen on SEEN, and
TUNING is for choosing the next ones.
FRESH has other forms, tempos and sounds; if you change sections.py because of
it, it isn't fresh any more: make new ones. Results: docs/evaluations/sections.md.
"""
import sys
from functools import lru_cache
from multiprocessing import Pool
from pathlib import Path

import numpy as np

sys.path[:0] = [str(Path(__file__).resolve().parent.parent), str(Path(__file__).resolve().parent)]
import sections  # noqa: E402
import score_sections  # noqa: E402
import song_tuning as st  # noqa: E402
from measure_chords import reed  # noqa: E402
from measure_key import CHORDS, pluck  # noqa: E402

SR = st.SAMPLE_RATE

# A part: chords, one a bar, as semitones above home with their kind; how it is
# played; drums 0 to 2; sung or not; whether its words are the same each time.
# A form: beats a minute, beats a bar, the parts, and their order with the bars of each.
SEEN = {
    "verse and chorus": (112, 4, {
        "i": ("0M 5M", "picked", 0, False, False), "v": ("0M 7M 9m 5M", "picked", 1, True, False),
        "c": ("5M 7M 0M 9m", "strummed", 2, True, True)}, "i4 v16 c8 v16 c8 c8 i4"),
    "with a solo and a bridge": (126, 4, {
        "v": ("9m 5M 0M 7M", "strummed", 2, True, False), "c": ("5M 0M 7M 7M", "strummed", 2, True, True),
        "s": ("9m 5M 0M 7M", "strummed", 2, False, False), "b": ("2m 9m 2m 7M", "held", 1, True, False)},
        "v8 c8 v8 c8 s8 b8 c8"),
    "same chords, louder chorus": (96, 4, {
        "v": ("0M 9m 5M 7M", "picked", 1, True, False), "c": ("0M 9m 5M 7M", "strummed", 2, True, True)},
        "v8 c8 v8 c8 v8 c8"),
    "same band, other chords": (120, 4, {
        "v": ("0m 10M 8M 7M", "strummed", 2, True, False), "c": ("3M 10M 5m 0m", "strummed", 2, True, True)},
        "v12 c8 v12 c8 c8"),
    "waltz, no singing": (140, 3, {
        "a": ("0M 0M 5M 7M", "picked", 1, False, False), "b": ("9m 2m 7M 0M", "strummed", 1, False, False)},
        "a16 b16 a16 b16 a16"),
    # These ten were FRESH once; see docs/evaluations/sections.md.
    "chorus first": (104, 4, {
        "c": ("0M 5M 9m 7M", "strummed", 2, True, True), "v": ("9m 9m 5M 5M", "picked", 1, True, False),
        "b": ("4m 5M 4m 7M", "held", 0, True, False)}, "c8 v12 c8 v12 c8 b8 c8"),
    "minor, long solo": (88, 4, {
        "i": ("0m 0m", "picked", 0, False, False), "v": ("0m 8M 3M 10M", "picked", 2, True, False),
        "c": ("8M 10M 0m 0m", "strummed", 2, True, True), "s": ("0m 5m 0m 7M", "strummed", 2, False, False)},
        "i4 v8 c8 v8 c8 s12 c8"),
    "riff and song": (132, 4, {
        "r": ("0M 10M", "strummed", 2, False, False), "v": ("0M 0M 5M 5M", "strummed", 1, True, False)},
        "r8 v16 r8 v16 r8 v16 r8"),
    "slow waltz": (96, 3, {
        "v": ("0M 4m 5M 0M", "picked", 1, True, False), "c": ("7M 5M 9m 7M", "held", 2, True, True)},
        "v16 c12 v16 c12 c12"),
    "same band, same words nowhere": (116, 4, {
        "a": ("0M 2m 7M 0M", "strummed", 2, True, False), "b": ("9m 4m 5M 7M", "strummed", 2, True, False),
        "s": ("0M 2m 7M 0M", "strummed", 2, False, False)}, "a16 b8 a16 s16 b8 a16"),
    "two choruses alike, one not": (100, 4, {
        "v": ("0M 5M 0M 5M", "picked", 1, True, False), "p": ("2m 2m 7M 7M", "strummed", 1, True, True),
        "c": ("0M 7M 5M 5M", "strummed", 2, True, True)}, "v8 p4 c8 v8 p4 c8 c8"),
    "blues with solos": (118, 4, {
        "v": ("07 07 07 07 57 57 07 07 77 57 07 77", "strummed", 2, True, False),
        "s": ("07 07 07 07 57 57 07 07 77 57 07 77", "strummed", 2, False, False),
        "i": ("77 57 07 77", "picked", 0, False, False)}, "i4 v12 v12 s12 s12 v12"),
    "slow, bridge once": (76, 4, {
        "v": ("0M 4m 9m 5M", "picked", 1, True, False), "c": ("5M 7M 4m 9m", "held", 2, True, True),
        "b": ("10M 5M 10M 7M", "strummed", 1, True, False)}, "v8 c8 v8 c8 b4 c8"),
    "jig, no words": (150, 3, {
        "a": ("0M 0M 7M 0M 5M 0M 7M 0M", "picked", 1, False, False), "b": ("9m 4m 5M 0M 9m 4m 7M 7M", "picked", 1, False, False),
        "c": ("5M 7M 0M 9m 2m 7M 0M 0M", "strummed", 2, False, False)}, "a16 b16 a16 c16 b16 a16"),
    "minor, quiet middle": (108, 4, {
        "v": ("0m 0m 5m 7m", "strummed", 2, True, False), "c": ("3M 10M 8M 7M", "strummed", 2, True, True),
        "q": ("8M 3M 8M 7M", "held", 0, False, False)}, "v8 c8 v8 c8 q8 c8"),
    # These five were FRESH on 2026-12-26.
    "blues in minor with a break": (92, 4, {
        "v": ("0m 0m 0m 0m 5m 5m 0m 0m 8M 7M 0m 0m", "strummed", 2, True, False),
        "b": ("5m 5m 0m 0m 5m 5m 7M 7M", "strummed", 1, True, True)}, "v12 v12 b8 v12 b8 v12"),
    "slow song, long lines": (70, 4, {
        "v": ("0M 0M 5M 5M 9m 9m 7M 7M", "picked", 1, True, False), "c": ("0M 7M 9m 5M", "strummed", 2, True, True)},
        "v8 c8 v8 c8 c8"),
    "fast, short parts": (160, 4, {
        "i": ("0M 0M", "strummed", 1, False, False), "v": ("0M 5M 0M 7M", "strummed", 2, True, False),
        "c": ("9m 5M 7M 0M", "strummed", 2, True, True), "s": ("9m 5M 7M 0M", "picked", 2, False, False)},
        "i8 v16 c8 v16 c8 s16 v16 c16"),
    "two tunes, no words": (110, 4, {
        "a": ("0m 0m 10M 10M 0m 0m 7m 0m", "picked", 1, False, False), "b": ("3M 3M 10M 10M 3M 3M 7m 0m", "picked", 1, False, False)},
        "a16 b16 a16 b16"),
    "chorus that lifts": (124, 4, {
        "v": ("0M 0M 4m 5M", "picked", 1, True, False), "p": ("2m 5M 2m 7M", "picked", 1, True, True),
        "c": ("0M 7M 5M 7M", "strummed", 2, True, True), "b": ("8M 10M 8M 10M", "strummed", 2, True, False)},
        "v8 p8 c8 v8 p8 c8 b8 c8"),
    # These eight were FRESH for the first round of 2026-12-27.
    "twelve-bar blues, sung and played": (104, 4, {
        "v": ("07 57 07 07 57 57 07 07 77 57 07 77", "strummed", 2, True, False),
        "s": ("07 57 07 07 57 57 07 07 77 57 07 77", "picked", 2, False, False)}, "v36 s24 v24"),
    "minor twelve with a middle": (98, 4, {
        "v": ("0m 5m 0m 0m 5m 5m 0m 0m 8M 7M 0m 7M", "picked", 1, True, False),
        "b": ("3M 10M 3M 10M 8M 8M 7M 7M", "strummed", 2, True, True)}, "v24 b8 v24 b8 v12"),
    "eight-bar loop, chorus louder": (82, 4, {
        "v": ("0M 7M 9m 4m 5M 0M 5M 7M", "picked", 1, True, False),
        "c": ("0M 7M 9m 4m 5M 0M 5M 7M", "strummed", 2, True, True)}, "v16 c16 v16 c16"),
    "eight-bar tune in two halves": (94, 4, {
        "a": ("0M 0M 5M 0M 9m 2m 7M 7M", "picked", 1, False, False),
        "b": ("9m 4m 9m 4m 5M 0M 2m 7M", "picked", 1, False, False)}, "a16 b16 a16 b16 a8"),
    "eight-bar verse, short chorus loop": (78, 4, {
        "v": ("9m 7M 5M 5M 9m 4m 7M 7M", "picked", 1, True, False),
        "c": ("5M 0M 7M 9m", "strummed", 2, True, True)}, "v8 c8 v8 c8 v8 c8"),
    "short loops": (118, 4, {
        "i": ("9m 5M", "picked", 0, False, False), "v": ("9m 5M 0M 7M", "strummed", 1, True, False),
        "c": ("5M 7M 9m 0M", "strummed", 2, True, True)}, "i4 v16 c8 v16 c16"),
    "same band, short loops, bridge": (134, 4, {
        "v": ("0m 0m 10M 10M", "strummed", 2, True, False), "c": ("8M 3M 10M 0m", "strummed", 2, True, True),
        "b": ("5m 7m 5m 7m", "held", 1, False, False)}, "v16 c8 v16 c8 b8 c8"),
    "waltz song, lift before the chorus": (132, 3, {
        "v": ("0M 9m 5M 7M", "picked", 1, True, False), "p": ("2m 7M 4m 9m", "picked", 1, True, True),
        "c": ("5M 5M 0M 7M", "strummed", 2, True, True)}, "v16 p8 c16 v16 p8 c16"),
    # These eight were FRESH for the second round of 2026-12-27.
    "slow blues, solo in the middle": (72, 4, {
        "v": ("07 57 07 07 57 57 07 07 77 57 07 77", "picked", 1, True, False),
        "s": ("07 57 07 07 57 57 07 07 77 57 07 77", "strummed", 2, False, False)}, "v24 s12 v12"),
    "blues with a bridge": (126, 4, {
        "v": ("07 07 07 07 57 57 07 07 27 77 07 77", "strummed", 2, True, False),
        "b": ("57 57 07 07 27 27 77 77", "strummed", 1, True, True)}, "v36 b8 v24 b8 v12"),
    "minor eight, singing comes and goes": (100, 4, {
        "v": ("0m 7m 8M 3M 5m 0m 7M 7M", "strummed", 1, True, False),
        "s": ("0m 7m 8M 3M 5m 0m 7M 7M", "strummed", 1, False, False)}, "s8 v24 s16 v16"),
    "two eight-bar tunes, second louder": (88, 4, {
        "a": ("0M 4m 5M 5M 2m 2m 7M 7M", "picked", 1, False, False),
        "b": ("9m 9m 5M 5M 0M 0M 7M 7M", "strummed", 2, False, False)}, "a16 b16 a16 b16"),
    "long verse, loop in the chorus": (112, 4, {
        "v": ("0M 0M 4m 4m 5M 5M 2m 7M", "picked", 1, True, False),
        "c": ("9m 5M 0M 7M", "strummed", 2, True, True)}, "v16 c8 v16 c8 c8"),
    "short loops, quiet bridge": (128, 4, {
        "v": ("0M 9m 2m 7M", "strummed", 1, True, False), "c": ("5M 0M 5M 7M", "strummed", 2, True, True),
        "b": ("9m 4m 9m 4m", "held", 0, True, False)}, "v16 c8 v16 c8 b8 c8"),
    "riff, verse and chorus": (106, 4, {
        "r": ("0m 3M", "strummed", 2, False, False), "v": ("0m 8M 0m 10M", "picked", 1, True, False),
        "c": ("8M 10M 3M 0m", "strummed", 2, True, True)}, "r4 v16 c8 r4 v16 c16"),
    "fast waltz, three tunes": (168, 3, {
        "a": ("0M 0M 7M 7M 7M 7M 0M 0M", "picked", 1, False, False),
        "b": ("5M 5M 0M 0M 2M 2M 7M 7M", "picked", 1, False, False),
        "c": ("9m 9m 4m 4m 5M 5M 7M 7M", "strummed", 2, False, False)}, "a32 b16 a16 c32 a16"),
    # These eight were FRESH for the third round of 2026-12-27, the first for "split where the role changes".
    "slow blues, one long solo": (68, 4, {
        "v": ("07 57 07 07 57 57 07 07 77 57 07 77", "strummed", 1, True, False),
        "s": ("07 57 07 07 57 57 07 07 77 57 07 77", "strummed", 1, False, False)}, "v12 s36 v12"),
    "blues, two verses and a break": (112, 4, {
        "v": ("07 07 07 07 57 57 07 07 77 77 07 07", "strummed", 2, True, False),
        "k": ("07 07 07 07 57 57 07 07 77 77 07 07", "strummed", 0, False, False),
        "s": ("07 07 07 07 57 57 07 07 77 77 07 07", "strummed", 2, False, False)}, "v24 k12 v12 s24"),
    "one loop, singing comes and goes": (116, 4, {
        "i": ("0M 5M 9m 7M", "strummed", 2, False, False), "v": ("0M 5M 9m 7M", "strummed", 2, True, False)},
        "i8 v16 i8 v16"),
    "one loop, the drums drop out": (102, 4, {
        "v": ("9m 7M 5M 7M", "strummed", 2, True, False), "k": ("9m 7M 5M 7M", "strummed", 0, True, False),
        "c": ("0M 7M 5M 5M", "strummed", 2, True, True)}, "v16 k8 v8 c8 c8"),
    "verse, chorus twice at the end": (122, 4, {
        "v": ("0m 5m 0m 7m", "picked", 1, True, False), "c": ("8M 3M 10M 10M", "strummed", 2, True, True),
        "b": ("5m 5m 7M 7M", "held", 1, True, False)}, "v16 c8 v16 c8 b8 c8 c8"),
    "eight bars, verses and a solo": (90, 4, {
        "v": ("0M 9m 2m 7M 4m 9m 5M 7M", "picked", 1, True, False), "s": ("0M 9m 2m 7M 4m 9m 5M 7M", "picked", 1, False, False),
        "c": ("5M 7M 0M 0M", "strummed", 2, True, True)}, "v16 c8 s16 v8 c8"),
    "no words, a break in the tune": (126, 4, {
        "a": ("0m 0m 8M 8M 3M 3M 10M 10M", "strummed", 2, False, False), "k": ("0m 0m 8M 8M 3M 3M 10M 10M", "held", 0, False, False),
        "b": ("5m 5m 0m 0m 7m 7m 0m 0m", "strummed", 2, False, False)}, "a16 b16 a16 k8 a8"),
    "waltz, solo over the verse": (138, 3, {
        "v": ("0M 5M 0M 7M", "picked", 1, True, False), "s": ("0M 5M 0M 7M", "picked", 1, False, False),
        "c": ("9m 5M 2m 7M", "strummed", 2, True, True)}, "v16 c16 s16 v16 c16"),
}
# Played with louder drums and more leaking than SEEN.
TUNING = {
    # These eight were FRESH for the fourth round of 2026-12-27.
    # From here on the drums are as loud as a band's, so that a stop can be heard in their stem.
    "very slow blues, a solo and a verse": (62, 4, {
        "v": ("07 07 07 07 57 57 07 07 77 57 07 77", "picked", 1, True, False),
        "s": ("07 07 07 07 57 57 07 07 77 57 07 77", "picked", 1, False, False)}, "v12 s24 v12"),
    "quick blues, solo, break, verses": (132, 4, {
        "v": ("07 57 07 07 57 57 07 07 77 57 07 07", "strummed", 2, True, False),
        "s": ("07 57 07 07 57 57 07 07 77 57 07 07", "strummed", 2, False, False),
        "k": ("07 57 07 07 57 57 07 07 77 57 07 07", "strummed", 0, False, False)}, "v24 s24 k12 v24"),
    "one loop, drums stop and return": (108, 4, {
        "a": ("0m 8M 3M 10M", "strummed", 2, True, False), "k": ("0m 8M 3M 10M", "strummed", 0, True, False),
        "i": ("0m 8M 3M 10M", "strummed", 2, False, False)}, "i8 a16 k8 a16"),
    "loop with two solos": (120, 4, {
        "v": ("0M 0M 5M 7M", "strummed", 2, True, False), "s": ("0M 0M 5M 7M", "strummed", 2, False, False),
        "c": ("9m 5M 2m 7M", "strummed", 2, True, True)}, "v16 s16 v16 c8 s16 c8"),
    "eight-bar verses, no chorus": (96, 4, {
        "v": ("0M 7M 9m 9m 5M 2m 7M 7M", "picked", 1, True, False), "s": ("0M 7M 9m 9m 5M 2m 7M 7M", "picked", 1, False, False)},
        "v16 s8 v16 s16"),
    "chorus, bridge, chorus twice": (114, 4, {
        "v": ("9m 4m 5M 0M", "picked", 1, True, False), "c": ("5M 7M 0M 0M", "strummed", 2, True, True),
        "b": ("2m 2m 4m 4m", "held", 0, True, False)}, "v16 c8 v16 c8 b8 c8 c8"),
    "tune with a drum break": (100, 4, {
        "a": ("0M 5M 0M 7M 0M 5M 7M 0M", "strummed", 2, False, False), "k": ("0M 5M 0M 7M 0M 5M 7M 0M", "strummed", 0, False, False),
        "b": ("9m 9m 5M 5M 2m 2m 7M 7M", "strummed", 2, False, False)}, "a16 k8 a8 b16 a16"),
    "waltz, one loop, voice in and out": (150, 3, {
        "i": ("0M 9m 2m 7M", "picked", 1, False, False), "v": ("0M 9m 2m 7M", "picked", 1, True, False)},
        "i16 v32 i16 v16"),
    # Written on 2027-01-01 for tuning.
    "very slow minor blues, verse and solo in turn": (58, 4, {
        "v": ("0m 0m 0m 0m 5m 5m 0m 0m 8M 7M 0m 0m", "strummed", 1, True, False),
        "s": ("0m 0m 0m 0m 5m 5m 0m 0m 8M 7M 0m 0m", "strummed", 2, False, False)}, "v12 s12 v12 s12"),
    "slow blues, quick change, long solo": (70, 4, {
        "v": ("07 57 07 07 57 57 07 07 77 57 07 77", "picked", 1, True, False),
        "s": ("07 57 07 07 57 57 07 07 77 57 07 77", "picked", 1, False, False)}, "v24 s24 v12"),
    "twelve-bar verse that never repeats": (92, 4, {
        "v": ("0M 4m 5M 2m 9m 5M 2m 7M 3M 10M 5M 7M", "picked", 1, True, False),
        "c": ("0M 5M 9m 7M", "strummed", 2, True, True)}, "v12 c8 v12 c8 c8"),
    "ballad, sixteen-bar verse": (72, 4, {
        "v": ("0M 0M 9m 9m 5M 5M 7M 7M 4m 4m 9m 9m 2m 2m 7M 7M", "picked", 1, True, False),
        "c": ("5M 7M 4m 9m", "strummed", 2, True, True)}, "v16 c8 v16 c8"),
    "rock song with a solo": (130, 4, {
        "i": ("0m 10M", "strummed", 2, False, False), "v": ("0m 0m 8M 10M", "strummed", 2, True, False),
        "c": ("3M 10M 8M 8M", "strummed", 2, True, True), "s": ("0m 0m 8M 10M", "strummed", 2, False, False)},
        "i8 v16 c8 v16 c8 s16 c8 c8"),
    "one loop, band drops out": (110, 4, {
        "i": ("9m 5M 0M 7M", "strummed", 2, False, False), "v": ("9m 5M 0M 7M", "strummed", 2, True, False),
        "k": ("9m 5M 0M 7M", "held", 0, True, False)}, "i8 v16 i8 k8 v16"),
    "two tunes with one ending": (96, 4, {
        "a": ("0M 9m 0M 9m 2m 7M 0M 7M", "picked", 1, False, False),
        "b": ("5M 5M 4m 4m 2m 7M 0M 7M", "strummed", 1, False, False)}, "a16 b16 a16 b16"),
    "slow waltz, no words": (90, 3, {
        "a": ("0M 0M 5M 5M 9m 9m 7M 7M", "picked", 1, False, False),
        "b": ("2m 2m 4m 4m 5M 5M 7M 7M", "held", 1, False, False)}, "a32 b16 a16"),
    "verse, lift and chorus": (104, 4, {
        "v": ("0M 0M 9m 9m", "picked", 1, True, False), "p": ("5M 5M 7M 7M", "picked", 1, True, True),
        "c": ("0M 7M 9m 5M", "strummed", 2, True, True), "s": ("0M 0M 9m 9m", "strummed", 2, False, False)},
        "v8 p8 c8 v8 p8 c8 s8 c8"),
    "fast blues with a break": (144, 4, {
        "v": ("07 07 07 07 57 57 07 07 77 57 07 77", "strummed", 2, True, False),
        "s": ("07 07 07 07 57 57 07 07 77 57 07 77", "strummed", 2, False, False),
        "k": ("07 07 07 07 57 57 07 07 77 57 07 77", "picked", 0, True, False)}, "v24 s36 v12 k12 v12"),
}
FRESH = {
    # Written on 2027-01-01 and run once that day, with the code as it was and with the change tried then.
    # Nothing was chosen on them. For the next change, move them to TUNING and write new ones.
    "very slow blues, solo first and last": (60, 4, {
        "v": ("07 57 07 07 57 57 07 07 77 57 07 77", "picked", 1, True, False),
        "s": ("07 57 07 07 57 57 07 07 77 57 07 77", "strummed", 1, False, False)}, "s12 v24 s12"),
    "slow minor blues, two verses and a solo": (74, 4, {
        "v": ("0m 0m 0m 0m 5m 5m 0m 0m 5m 7m 0m 7m", "strummed", 2, True, False),
        "s": ("0m 0m 0m 0m 5m 5m 0m 0m 5m 7m 0m 7m", "strummed", 2, False, False)}, "v24 s24 v12"),
    "ten-bar verse that never repeats": (84, 4, {
        "v": ("9m 2m 7M 0M 5M 2m 4M 4M 9m 7M", "picked", 1, True, False),
        "c": ("0M 0M 5M 7M", "strummed", 2, True, True)}, "v10 c8 v10 c8 c8"),
    "slow song, sixteen bars and a chorus": (76, 4, {
        "v": ("0M 4m 5M 0M 9m 5M 2m 7M 0M 4m 9m 9m 5M 5M 7M 7M", "picked", 1, True, False),
        "c": ("9m 7M 5M 7M", "strummed", 2, True, True)}, "v16 c8 v16 c8"),
    "song with a middle and a solo": (116, 4, {
        "v": ("0M 5M 9m 5M", "strummed", 1, True, False), "c": ("5M 0M 7M 9m", "strummed", 2, True, True),
        "b": ("4m 4m 5M 7M", "held", 1, True, False), "s": ("0M 5M 9m 5M", "strummed", 2, False, False)},
        "v16 c8 v16 c8 b8 s16 c8"),
    "one loop, voice and drums in turn": (122, 4, {
        "i": ("0m 3M 10M 5M", "strummed", 2, False, False), "v": ("0m 3M 10M 5M", "strummed", 2, True, False),
        "k": ("0m 3M 10M 5M", "strummed", 0, False, False)}, "v16 i8 v16 k8 i8 v16"),
    "two halves that end alike": (106, 4, {
        "a": ("0m 0m 5m 5m 8M 8M 7M 0m", "picked", 1, False, False),
        "b": ("3M 3M 10M 10M 8M 8M 7M 0m", "strummed", 2, False, False)}, "a16 b16 a16 b8 a8"),
    "waltz with a tune between verses": (126, 3, {
        "v": ("0M 0M 4m 4m 5M 5M 7M 7M", "picked", 1, True, False),
        "s": ("9m 9m 2m 2m 5M 5M 7M 7M", "strummed", 1, False, False)}, "v32 s16 v16 s16"),
    "lift, chorus and a quiet verse": (98, 4, {
        "v": ("9m 9m 7M 7M", "picked", 1, True, False), "q": ("9m 9m 7M 7M", "held", 0, True, False),
        "p": ("5M 5M 2m 7M", "picked", 1, True, True), "c": ("0M 4m 5M 7M", "strummed", 2, True, True)},
        "v8 p8 c8 v8 p8 c8 q8 c8 c8"),
    "twelve-bar shuffle, solo and stop": (128, 4, {
        "v": ("07 57 07 07 57 57 07 07 27 77 07 77", "strummed", 2, True, False),
        "s": ("07 57 07 07 57 57 07 07 27 77 07 77", "strummed", 2, False, False),
        "k": ("07 57 07 07 57 57 07 07 27 77 07 77", "strummed", 0, False, False)}, "v24 k12 s24 v24"),
}
FORMS = {"seen": SEEN, "tuning": TUNING, "fresh": FRESH}
NONE = ("silence", "hiss", "one chord", "one loop", "one loop, sung", "drums only")
WORDS = ("river morning silver window falling water never summer letter shadow engine paper garden winter "
         "mountain candle station yellow thunder corner highway mirror number sailor button copper hollow "
         "lantern meadow orange pocket quiet ribbon saddle timber velvet wagon anchor basket cotton").split()


@lru_cache(maxsize=4000)
def note(sound, midi, cents, n):
    return {"pluck": pluck, "reed": reed}[sound](midi, cents, n).astype(np.float32)


def _add(track, at, x, gain):
    at = max(0, at)
    x = x[:max(0, len(track) - at)]
    track[at:at + len(x)] += gain * x


def by_role(plan, parts):
    """The answer key: [(which of the plan, first bar, bars)] for each part.

    Owen's rule of 2026-12-27, "split where role changes". Rounds of the same
    music with nothing new are one part, and so is a chorus sung twice with the same
    words. A verse with new words is a new part. Long chords, 8 bars or more, are
    one verse long, so each sung round of them with new words is one."""
    found = []
    for n, (part, bars) in enumerate(plan):
        chords, _, _, sung, same = parts[part]
        new_words, cycle = sung and not same, len(chords.split())
        if found and plan[n - 1][0] == part and not new_words:
            found[-1][2].append((n, bars))
        elif new_words and cycle >= 8:
            found += [(n, first, [(n, min(cycle, bars - first))]) for first in range(0, bars, cycle)]
        else:
            found.append((n, 0, [(n, bars)]))
    return found


def song(form, seed, sound="pluck", leak=0.05, drums_gain=1.0):
    """(stems, lines, downbeats, [(start, end, part)]) of a song made from a form."""
    bpm, meter, parts, order = form
    rng = np.random.default_rng(seed)
    bpm, home, cents = bpm * (1 + rng.uniform(-.06, .06)), int(rng.integers(12)), float(rng.integers(-30, 31))
    beat = 60 / bpm
    bar = meter * beat
    plan = [(p[0], int(p[1:])) for p in order.split()]
    lead = 0.6 + rng.uniform(0, 1)
    paces = [1 + rng.uniform(-.025, .025) for _ in plan]   # each part a little faster or slower
    size = int((lead + bar * sum(p * bars for p, (_, bars) in zip(paces, plan)) + 2.5) * SR)
    other, vocals, drums = (np.zeros(size, dtype=np.float32) for _ in range(3))
    tunes = {p: rng.integers(0, 3, 64) for p in parts}
    fixed = {p: [" ".join(rng.choice(WORDS, 5)) for _ in range(8)] for p in parts}
    lines, downbeats, begun, now = [], [], [], lead
    times: dict[str, int] = {}
    steady = beat
    for (part, bars), pace in zip(plan, paces):
        beat, bar = steady * pace, steady * pace * meter
        times[part] = times.get(part, 0) + 1
        grown = rng.random() < .3 and times[part] > 1      # a held sound joins in, now and then
        chord_list, way, beats_loud, sung, same = parts[part]
        chords = [(int(c[:-1]), CHORDS[c[-1]]) for c in chord_list.split()]
        begun.append((now, bar))
        tune = tunes[part] if same else np.concatenate([tunes[part][:32], rng.integers(0, 3, 32)])
        for b in range(bars):
            at = now + b * bar
            downbeats.append(at)
            step, notes = chords[b % len(chords)]
            root = 48 + (home + step) % 12
            when = lambda beats: int((at + beats * beat + rng.normal(0, .008)) * SR)  # noqa: B023,E731
            hit = lambda: rng.uniform(.75, 1.25)  # noqa: E731
            _add(other, when(0), note(sound, root - 12, cents, int(bar * SR)), hit())
            if grown:
                for t in notes:
                    _add(other, when(0), note("reed", root + 12 + t, cents, int(bar * SR)), .15)
            if way == "picked":
                for j in range(2 * meter):
                    _add(other, when(j / 2), note(sound, root + notes[j % 3] + 12 * (j % 4 == 3), cents, int(beat * SR)), .5 * hit())
            else:
                for j in range(1 if way == "held" else meter):
                    for t in notes:
                        _add(other, when(j), note(sound if way != "held" else "reed", root + t, cents,
                                                  int((bar if way == "held" else beat) * SR)), .45 * hit())
            for j in range(meter * 2 if beats_loud else 0):
                n = int(.09 * SR)
                x = rng.normal(0, 1, n).astype(np.float32) * np.exp(-np.arange(n) / (.02 * SR)).astype(np.float32)
                _add(drums, when(j / 2), x, (.5 if j % 2 == 0 else .2) * beats_loud / 2 * hit())
            if beats_loud and b % 4 == 3:       # a fill
                for j in range(4):
                    _add(drums, when(meter - 1 + j / 4), rng.normal(0, 1, 800).astype(np.float32), .3 * hit())
            if sung and not (b % 4 == 3):       # a breath in every fourth bar
                for j in range(meter):
                    _add(vocals, when(j), note("reed", root + 12 + notes[tune[(b * meter + j) % 64]], cents, int(beat * .9 * SR)), .8 * hit())
            if sung and b % 2 == 0:
                words = fixed[part][b // 2 % 8] if same else " ".join(rng.choice(WORDS, 5))
                if same and rng.random() < .15:  # a word heard wrong
                    words = words.rsplit(" ", 1)[0] + " " + str(rng.choice(WORDS))
                lines.append({"start": at, "end": at + 1.7 * bar, "text": " " + words})
        now += bars * bar
    truth = []
    for n, first, rounds in by_role(plan, parts):
        (start, bar), (last, last_bar) = begun[n], begun[rounds[-1][0]]
        truth.append((start + first * bar, last + (rounds[-1][1] + (first if rounds[-1][0] == n else 0)) * last_bar, plan[n][0]))
    stems = {"Other": other, "Vocals": vocals, "Drums": drums_gain * drums}
    total = sum(stems.values())
    top = float(np.abs(total).max())
    stems = {k: (x + leak * total + rng.normal(0, .002, size).astype(np.float32)) / top * .7 for k, x in stems.items()}
    return stems, lines, downbeats, truth


def nothing(which, seed):
    rng = np.random.default_rng(seed)
    n = 100 * SR
    if which in ("silence", "hiss"):
        x = np.zeros(n) if which == "silence" else rng.normal(0, .1, n)
        return {"Other": x.astype(np.float32)}, []
    if which == "drums only":
        stems, _, _, _ = song((110, 4, {"a": ("0M", "picked", 2, False, False)}, "a48"), seed)
        return {"Drums": stems["Drums"]}, []
    part = ("0M", "strummed", 2, False, False) if which == "one chord" else ("0M 7M 9m 5M", "strummed", 2, which.endswith("sung"), False)
    stems, lines, _, _ = song((110, 4, {"a": part}, "a48"), seed)
    return stems, lines


def agreement(ours, truth):
    """(pairs of moments both call the same, those the song does, those we do)."""
    times = np.arange(truth[0][0] + .5, truth[-1][1], 1.0)
    label = lambda parts: np.array([next((hash(c) for a, b, c in parts if a <= t < b), 10_000_000 + i) for i, t in enumerate(times)])  # noqa: E731
    a, b = label(ours), label(truth)
    same_a, same_b = (np.triu(x[:, None] == x[None, :], 1) for x in (a, b))
    return int((same_a & same_b).sum()), int(same_b.sum()), int(same_a.sum())


def _one(job):
    group, name, seed, beats_known, words_known = job
    if group == "none":
        stems, lines = nothing(name, seed)
        found = sections.find_in(stems, lines)
        return job, len(found), None, None
    stems, lines, downbeats, truth = song(FORMS[group][name], seed, "reed" if seed % 2 else "pluck",
                                          *((0.05, 1.0) if group == "seen" else (0.08, 4.0)))
    found = sections.find_in(stems, lines if words_known else [], [round(d, 2) for d in downbeats] if beats_known else [])
    marks = [(a, b) for a, b, _ in truth]
    score = score_sections.compare(score_sections.edges(marks), score_sections.edges([(s.start, s.end) for s in found]))
    return job, score, agreement(found, truth), (found, truth)


def main(args):
    groups = [a for a in args if not a.startswith("-")] or ["seen", "tuning", "fresh", "none"]
    jobs = []
    for group in groups:
        if group == "none":
            jobs += [("none", name, seed, False, True) for name in NONE for seed in range(8)]
        else:
            first = {"seen": 0, "tuning": 900, "fresh": 2000}[group]
            jobs += [(group, name, first + 10 * i + s, s < 2, s in (0, 3)) for i, name in enumerate(FORMS[group]) for s in range(4)]
    with Pool(6) as pool:
        results = pool.map(_one, jobs, 1)
    for group in [g for g in groups if g != "none"]:
        print(f"\n| Songs, {group} | Edges | Found within 3 s | Ours | Ours right | Same part, F |\n| :--- | ---: | ---: | ---: | ---: | ---: |")
        rows = [r for r in results if r[0][0] == group]
        table = [(name, [r for r in rows if r[0][1] == name]) for name in dict.fromkeys(r[0][1] for r in rows)]
        table += [("with beats", [r for r in rows if r[0][3]]), ("without beats", [r for r in rows if not r[0][3]]),
                  ("with words", [r for r in rows if r[0][4]]), ("without words", [r for r in rows if not r[0][4]]), (f"**All {group}**", rows)]
        for label, part in table:
            marked, near, ours = (sum(getattr(r[1], k) for r in part) for k in ("marked", "near", "ours"))
            both, theirs, called = (sum(r[2][k] for r in part) for k in range(3))
            print(f"| {label} | {marked} | {100 * near / marked:.0f}% | {ours} | {100 * near / max(1, ours):.0f}% | {200 * both / max(1, theirs + called):.0f}% |")
        if "--each" in args:
            for job, _, _, (found, truth) in rows:
                print("\n", *job[1:], "\n  song: " + " ".join(f"{a:.0f}{c}" for a, _, c in truth) + "\n  ours: " + " ".join(f"{s.start:.1f}{s.name}" for s in found))
    if "none" in groups:
        print("\n| No parts in it | Tries | Given regions |\n| :--- | ---: | ---: |")
        for name in NONE:
            part = [r for r in results if r[0][:2] == ("none", name)]
            print(f"| {name} | {len(part)} | {sum(r[1] > 0 for r in part)} |")


if __name__ == "__main__":
    main(sys.argv[1:])
