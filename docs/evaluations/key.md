# Guessing a song's key

Measured on 2026-12-25 with `scripts/measure_key.py`, which makes every sound
itself. No library, model or download was added: it uses numpy, like the tuning
measurement.

**In short:** "fairly sure" has been right every time here. Without it, treat
the key as a hint. None of this says how it does on real songs.

## How it works

`song_key.py` takes the notes that `song_tuning.py` already finds in the stems
(without drums and vocals), compares how much of each there is with what is
usual in each key, and adds a little for the home note being in the bass often,
first or last. It names a key only when that one is clearly ahead of the next.

## Results

A plucked sound with a bass, 32 seconds, in 12 keys, each with and without a
melody, up to 20 cents off A=440. "Relative" is the key with the same notes (G major for
E minor); "parallel" is the same home note (G major for G minor).

| Songs | Tried | Right | Relative | Parallel | Wrong | Declined | Said fairly sure | Of those right |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| I IV V I | 24 | 24 | 0 | 0 | 0 | 0 | 16 | 16 |
| I V vi IV | 24 | 16 | 0 | 0 | 0 | 8 | 0 | 0 |
| I vi IV V | 24 | 23 | 0 | 0 | 0 | 1 | 1 | 1 |
| i iv V i | 24 | 24 | 0 | 0 | 0 | 0 | 24 | 24 |
| i VI III VII | 24 | 2 | 6 | 0 | 0 | 16 | 0 | 0 |
| i VII VI VII | 24 | 0 | 0 | 0 | 11 | 13 | 0 | 0 |
| 12-bar blues | 24 | 14 | 0 | 0 | 0 | 10 | 1 | 1 |
| ii V I | 24 | 24 | 0 | 0 | 0 | 0 | 11 | 11 |
| I bVII IV I | 24 | 16 | 0 | 0 | 0 | 8 | 0 | 0 |
| I iii IV V | 24 | 24 | 0 | 0 | 0 | 0 | 22 | 22 |
| vi IV I V | 24 | 6 | 1 | 0 | 0 | 17 | 0 | 0 |
| i iv i v | 24 | 24 | 0 | 0 | 0 | 0 | 24 | 24 |
| i VII VI V | 24 | 24 | 0 | 0 | 0 | 0 | 14 | 14 |
| i iv VII III | 24 | 0 | 12 | 0 | 0 | 12 | 0 | 0 |
| **All seen** | 336 | 221 | 19 | 0 | 11 | 85 | 113 | 113 |
| I IV I V | 24 | 24 | 0 | 0 | 0 | 0 | 14 | 14 |
| I V IV V | 24 | 10 | 0 | 0 | 0 | 14 | 0 | 0 |
| I ii IV I | 24 | 24 | 0 | 0 | 0 | 0 | 13 | 13 |
| I vi ii V | 24 | 21 | 0 | 0 | 0 | 3 | 0 | 0 |
| IV I V I | 24 | 24 | 0 | 0 | 0 | 0 | 16 | 16 |
| i VI iv V | 24 | 16 | 0 | 0 | 0 | 8 | 2 | 2 |
| i III VII iv | 24 | 3 | 4 | 0 | 0 | 17 | 0 | 0 |
| i v VI iv | 24 | 3 | 0 | 0 | 6 | 15 | 0 | 0 |
| i VI VII i | 24 | 24 | 0 | 0 | 0 | 0 | 18 | 18 |
| i iv i V | 24 | 24 | 0 | 0 | 0 | 0 | 24 | 24 |
| **All fresh** | 240 | 173 | 4 | 0 | 6 | 57 | 87 | 87 |
| major scale | 12 | 12 | 0 | 0 | 0 | 0 | 10 | 10 |
| natural minor scale | 12 | 12 | 0 | 0 | 0 | 0 | 7 | 7 |
| harmonic minor scale | 12 | 12 | 0 | 0 | 0 | 0 | 12 | 12 |
| **All scales** | 36 | 36 | 0 | 0 | 0 | 0 | 29 | 29 |

- **Seen** loops were looked at while choosing the method and its two limits.
  **Fresh** ones were made before the last change and run only after it, so they are the fair
  number: 173 of 240 right (72%), 4 relative, 0 parallel, 6 other wrong keys,
  57 declined (24%).
- Tuning the weights automatically on some of the loops made the others worse,
  so the weights are set by hand.

## Where it is weak

- **Loops that never settle.** Am-G-F-G was never right, and Am-Dm-G-C never either: they contain
  the same chords as songs in other keys, and people disagree about some.
- **Songs that change key** get one answer, or none.
- **The fixed list of sounds.** Real guitars, fuzz and leaking stems are messier.

## A real recording

The only one in the tests is 23.5 seconds of "The Star-Spangled Banner". It is
in **A major**, worked out from the notes: each line starts on an A chord, and
"early light" turns to E. Riffkit declined both on the mix and on stems made
with SCNet-large: "A major and E major fit about equally well". The excerpt of
Owen's concert isn't in the repo, and its key isn't written down, so it
wasn't used.
