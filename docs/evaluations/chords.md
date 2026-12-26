# Finding a song's chords

Measured on 2026-12-26 with `scripts/measure_chords.py`, which makes every sound
itself. For [#56](https://github.com/owencorpening/riffkit/issues/56).

**In short:** on songs made in code the name was right for 92% of the time. None of
this says how it does on real songs, which need a chart typed by hand
([how](../TESTING.md#typing-a-songs-chords)).

## How it works

`chords.py` takes the stems without vocals and drums and hears their notes and
tuning the way `song_tuning.py` does, every 0.09 seconds. It compares the twelve notes with the
shape of every major, minor and seventh chord, gives a little extra when the root is in
the bass, and makes each change of chord cost something, so that a passing note isn't a
chord. A stretch where nothing fits, or where two chords fit about equally well, is `N`.
Changes then move to the nearest beat in `beats.json`, if there is one. The songs here
were scored without beats.

It uses numpy only. Why no model: [THIRD_PARTY.md](../../THIRD_PARTY.md#madmom-not-used).

## Results

The target was written in the script before the first run: on the fresh songs, right for at
least **85%** of the time, for at least **75%** in every key, and for at least **90%** of the time that has a name.

| | Target | Fresh | Seen |
| :--- | ---: | ---: | ---: |
| Right, of all the time | 85% | **92.2%** | 90.7% |
| Right, in the worst key | 75% | **90%** | 87% |
| Right, of the time with a name | 90% | **92.7%** | 91.0% |

Each set is six loops of 30 seconds, in 12 keys and played four ways: 288 songs, up to 40
cents off A=440. The seen set was run first and the fresh one after it, with other loops and,
in half the keys, another sound. **Nothing in `chords.py` was changed in between or since,** so
both are first tries.

## The common mistakes

Share of the time, on the fresh songs:

| Songs | Right | Seventh missed or added | Major for minor, or back | Another chord with two of its notes | Another chord | N |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| I IV vi V | 94% | 0% | 0% | 2% | 3% | 1% |
| I bVII IV I | 96% | 0% | 0% | 0% | 3% | 1% |
| I iii IV iv | 95% | 0% | 1% | 2% | 2% | 0% |
| i VI III VII | 94% | 0% | 0% | 2% | 3% | 1% |
| I7 IV7 V7 | 82% | 15% | 0% | 0% | 3% | 0% |
| i iv V7 i | 92% | 5% | 0% | 0% | 3% | 0% |
| strummed | 96% | 0% | 0% | 1% | 3% | 0% |
| picked | 84% | 12% | 0% | 1% | 3% | 0% |
| with a tune | 95% | 1% | 0% | 1% | 3% | 0% |
| bass not on the root | 94% | 0% | 0% | 1% | 3% | 2% |
| **All fresh** | 92% | 3% | 0% | 1% | 3% | 1% |

- **Sevenths in picked chords** are the weak spot: the seventh rings for a short time only, so
  G7 comes out as G.
- **"Another chord"** is about 3% in every kind of song, whatever the chords are. That fits changes heard a little
  early or late.

**No chord in it:** silence, hiss, one repeated note, a root with only its fifth, and five
notes in a row were never given a name.

## Where it is weak

- **Made songs are easy.** Nothing is distorted, no vocals leak in, and every chord is played whole.
- **It has three kinds of chord.** Suspended, diminished and augmented chords get the
  nearest name or `N`, and power chords `N`.
- **Beats can move a change the wrong way,** by up to half a beat, if it falls between two.

## A real recording

The only one in the tests is 23.5 seconds of "The Star-Spangled Banner", in A major. On
the full mix, with beats, it gave mostly A, F#m, E and D, which belong to that key. 17% was `N`, and two
chords of half a second near the end (G#m and Db) are doubtful. There is no chart to score it against.

**Time:** about 5 seconds for a 4-minute song, on an AMD Ryzen 7 5700U with other work running.
