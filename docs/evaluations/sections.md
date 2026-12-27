# Finding the parts of a song

Measured on 2026-12-26 with `scripts/measure_sections.py`, which makes every song
itself. For [#60](https://github.com/owencorpening/riffkit/issues/60).

**In short:** it finds most places where a part changes, but **it missed two of its four
targets**: on songs whose chords take longer than about 14 seconds to come round, it makes too
many parts. None of this says how it does on real songs, which need parts marked by hand
([how](../TESTING.md#marking-a-songs-parts)).

## How it works

`sections.py` listens in steps of half a second, and scores each step on:

- **Sound:** how loud each stem is, and the balance of low and high, in the 8 seconds before
  and after.
- **New music:** whether the notes that follow were heard in the 14 seconds before. A loop of
  chords that goes on isn't a new part.
- **Words:** whether a run of two or more lines that are sung twice starts or ends there.

The clearest places become edges, at least 6 seconds apart, and move to the nearest downbeat
in `beats.json`. Two parts get the same letter when their notes agree step by step and they
sound about the same. They don't when only one is sung, or when one's words come back elsewhere
and the other's don't. If no edge in the song is clear, there are no regions.

It uses numpy only.

## Results

The targets were written in the script before the first run.

| Fresh songs | Target | Round 1 | Round 2 | Round 3 (the code as it is) |
| :--- | ---: | ---: | ---: | ---: |
| Edges found within 3 s | 80% | 91% | 88% | **90%** |
| Our edges that are right | 80% | 82% | 67%, missed | **55%, missed** |
| Moments given the same part, F | 80% | 88% | 80% | **63%, missed** |
| Sounds without parts that got regions | 0 | 1 of 18, missed | 0 of 48 | **0 of 48** |

Each round is five new forms, four songs each, half with beats and half with words. Each set was
run once as fresh, then joined the seen songs when the code changed:

- **After round 1** the notes are compared around the song's own average, because on real
  recordings almost no two parts got the same letter. The songs also got a drifting tempo and
  later verses with an extra sound.
- **After round 2** fewer, clearer edges are kept.
- **After round 3** nothing was changed.

Round 3 by song. The first, second and fourth have the long loops:

| Songs | Edges found | Ours right | Same part, F |
| :--- | ---: | ---: | ---: |
| blues in minor with a break (12 bars, 31 s) | 90% | 34% | 45% |
| slow song, long lines (8 bars, 27 s) | 62% | 26% | 56% |
| fast, short parts | 100% | 93% | 90% |
| two tunes, no words (8 bars, 17 s) | 92% | 48% | 59% |
| chorus that lifts | 96% | 100% | 88% |

On all 15 seen forms, 88% of the edges were found, 85% of ours were right, and F was 87%.

## Where it is weak

- **Long loops,** as above. Looking further back than 14 seconds was tried, and lost more real
  edges than it saved: a verse and a chorus then look like one long loop.
- **Without words** it found 79% of the edges on the seen songs, against 97% with them.
- **Two verses in a row** are often one region.
- **A last chorus in a higher key** gets a new letter.
- **Made songs are easy.** On a dozen real recordings, not checked by ear, the edges looked
  plausible and too few parts shared a letter, least of all on live ones with long solos.

**Time:** 1 to 3 seconds for a 5-minute song, on an AMD Ryzen 7 5700U.
