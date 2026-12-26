# Finding beats and bars

Measured on 2026-12-26 with `scripts/measure_beats.py`, which makes every sound
itself. For [#57](https://github.com/owencorpening/riffkit/issues/57).

**In short:** on songs made in code, every downbeat was within 50 ms. None of this
says how it does on real songs, which need bars marked by ear
([how](../TESTING.md#marking-a-songs-bars)).

## How it works

`beats.py` runs the small [Beat This!](https://github.com/CPJKU/beat_this) model on the
original mix and numbers the beats within their bars. Where the model misses a
downbeat, the count starts again anyway. It reports no steady beat when the beats
aren't evenly spaced, or when the model isn't sure where the bars are.

## Results

The target was set first: at least 9 of 10 downbeats with one of Riffkit's within
50 ms, and at least 9 of 10 of Riffkit's real. Drums, bass, chords and a tune:

| Sound | Bars | Within 50 ms | Of Riffkit's, real | Median error |
| :--- | ---: | ---: | ---: | ---: |
| Steady 4/4, 120 | 20 | 20 | 20 of 20 | +20 ms |
| Steady 3/4, 96 | 21 | 21 | 21 of 21 | +5 ms |
| 4/4 drifting from 100 to 110 | 35 | 35 | 35 of 35 | +2 ms |
| 4/4 drifting, no drums | 26 | 26 | 26 of 26 | -9 ms |
| 4/4, 84, no drums (fresh) | 14 | 14 | 14 of 14 | -3 ms |
| 4/4, 152 (fresh) | 25 | 25 | 25 of 25 | +2 ms |
| 3/4 drifting from 140 to 126 (fresh) | 29 | 29 | 29 of 29 | +5 ms |

The limits for "no steady beat" were chosen on the first four and on random notes;
the **fresh** ones were made afterwards and run once.

| No beat in it | Riffkit found |
| :--- | :--- |
| Silence, hiss, a held chord | none |
| Notes at random times, 12 fresh tries | a beat in 2 of them |

**Time:** 10 seconds for a 4-minute song, start to finish, on an AMD Ryzen 7 5700U without a
graphics card, with other work running. It took 425 MB of memory, freed before the lyrics are heard.

## Where it is weak

- **It can hear a beat that isn't there**, as in 2 of the 12 tries with random notes.
- **Without drums it can leave out a beat.** In the drifting song without them, many
  bars had 3 beats instead of 4. The downbeats were still right.
- **Times come in steps of 20 ms**, the model's own.
- **Made songs are easy.** Every hit is on time and nothing is blurred.

## The two sizes of the model

On the 23.5-second clip of "The Star-Spangled Banner", which is in 3/4, the 8 MB model
(`small0`) found 14 downbeats, all three beats apart but the first. The 78 MB one
(`final0`) put two extra ones in, and was slower (23 s against 18 s for 4 minutes, on a
busy computer). So the small one is used. One clip can't say which is better in general.
