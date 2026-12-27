"""The Click track: a click on every beat in beats.json, as one sound file.

The first beat of a bar is higher and twice as loud. The clicks are made here,
with no recording behind them.

Each click starts at full loudness and is over in about 12 ms. At half speed
REAPER stretches that to 26 ms, but it still starts sharply and on the beat
(measured in REAPER: docs/TESTING.md, "The click and the count-in in REAPER").
"""

from __future__ import annotations

import array
import math
import sys
import wave
from pathlib import Path

TRACK = "Click"
FILE_NAME = "riffkit-click.wav"  # not a name a stem from elsewhere would have
RATE = 22050
SECONDS = 0.04
FIRST = (2000, 0.7)   # Hz and loudness on beat 1
OTHER = (1500, 0.35)


def _sound(hz: float, loudness: float) -> array.array:
    """A short tone that starts at once and dies away to nothing."""
    count = round(SECONDS * RATE)
    return array.array("h", (
        round(32767 * loudness * math.cos(2 * math.pi * hz * i / RATE)
              * math.exp(-8 * i / count) * (1 - i / count)) for i in range(count)))


def write(path: Path, beats, length: float) -> Path:
    """The clicks for (time, number in the bar) beats, in a file as long as the song."""
    first, other = _sound(*FIRST), _sound(*OTHER)
    beats = sorted((float(time), int(number)) for time, number in beats)
    count = round(max(length, beats[-1][0] + SECONDS) * RATE)
    samples = array.array("h", bytes(2 * count))
    for time, number in beats:
        at = round(time * RATE)
        sound = first if number == 1 else other
        room = min(len(sound), count - at)
        if at >= 0 and room > 0:
            samples[at:at + room] = sound[:room]
    if sys.byteorder == "big":
        samples.byteswap()
    with wave.open(str(path), "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(RATE)
        out.writeframes(samples.tobytes())
    return path
