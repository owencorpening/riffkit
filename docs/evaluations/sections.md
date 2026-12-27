# Finding the parts of a song

Measured on 2026-12-26 and 2026-12-27 with `scripts/measure_sections.py`, which makes every
song itself. For [#60](https://github.com/owencorpening/riffkit/issues/60).

**In short:** on songs it had not seen, 73% of the edges it suggests are right, up from 43%
for the code before on the same songs. A twelve-bar or eight-bar cycle that goes round is now
mostly one part. **Three of the four targets are still missed, by 2 to 7 points.** None of this
says how it does on real songs, which need parts marked by hand
([how](../TESTING.md#marking-a-songs-parts)).

## How it works

`sections.py` listens in steps of half a second, and scores each step on:

- **Sound:** how loud each stem is, and the balance of low and high, in the 8 seconds before
  and after.
- **New music:** whether the notes that follow were heard in the 14 seconds before. A loop of
  chords that goes on isn't a new part.
- **Long loops:** first it looks for stretches where a cycle of 12 to 45 seconds is played
  again. There it looks one whole round back, and a change in sound counts only when it isn't
  there in the other rounds. A verse and a chorus that come back look like one long cycle too.
  They are told apart by the shorter loops that go round inside them.
- **Words:** whether a run of two or more lines that are sung twice starts or ends there.

The clearest places become edges, at least 6 seconds apart, and move to the nearest downbeat
in `beats.json`. Two parts get the same letter when their notes agree step by step and they
sound about the same. They don't when only one is sung, or when one's words come back elsewhere
and the other's don't. If no edge in the song is clear, there are no regions.

It uses numpy only.

## Results on 2026-12-27, the code as it is

Eight new forms, four songs each, written before the last change to the code and run once.
The targets were set on 2026-12-26, before the first run.

| Fresh songs | Target | Code of 2026-12-26 | Now |
| :--- | ---: | ---: | ---: |
| Edges found within 3 s | 80% | 78% | **78%, missed** |
| Our edges that are right | 80% | 43% | **73%, missed** |
| Moments given the same part, F | 80% | 71% | **74%, missed** |
| Sounds without parts that got regions | 0 | 0 of 48 | **0 of 48** |

By song, before and now:

| Fresh songs | Edges found | Ours right | Same part, F |
| :--- | ---: | ---: | ---: |
| slow blues, solo in the middle (12 bars, 40 s) | 38% → 75% | 9% → 22% | 51% → 60% |
| blues with a bridge (12 bars, 23 s) | 62% → 56% | 20% → 60% | 64% → 73% |
| minor eight, singing comes and goes (8 bars, 19 s) | 67% → 75% | 28% → 69% | 66% → 85% |
| two eight-bar tunes, second louder (22 s) | 75% → 17% | 35% → 100% | 72% → 49% |
| long verse, loop in the chorus (8 bars, 17 s) | 69% → 88% | 55% → 100% | 82% → 94% |
| short loops, quiet bridge | 100% → 100% | 100% → 100% | 97% → 97% |
| riff, verse and chorus | 90% → 95% | 82% → 86% | 86% → 87% |
| fast waltz, three tunes (8 bars, 9 s) | 94% → 94% | 94% → 94% | 71% → 79% |

**The 15 forms that were seen before this work** went from 88%, 85% and 87% to 88%, 95% and
89%. No form's F fell. In one, "with a solo and a bridge", fewer edges were found (75%, was
88%), and all of those are right.

**On all 28 seen forms:** 84%, 86% and 82%. Before: 83%, 63% and 74%.

**What counts as an edge:** in the forms written since 2026-12-27, three rounds of a cycle are
one part. The older forms still count two verses in a row as two parts, and weren't changed. That is
why "blues with solos" finds only 55% of its edges: most of the others are between two rounds
of the same blues.

### All rounds

| Fresh songs | Round 1 | Round 2 | Round 3 | Round 4 | Round 5 (now) |
| :--- | ---: | ---: | ---: | ---: | ---: |
| Edges found within 3 s | 91% | 88% | 90% | 76% | 78% |
| Our edges that are right | 82% | 67% | 55% | 57% | 73% |
| Moments given the same part, F | 88% | 80% | 63% | 69% | 74% |
| Sounds without parts that got regions | 1 of 18 | 0 of 48 | 0 of 48 | 0 of 48 | 0 of 48 |

Each round has new forms, so the rounds can't be compared with each other: 4 and 5 have many
more long loops. Each set was run once as fresh, then joined the seen songs when the code changed.
Rounds 1 to 3 are from 2026-12-26, with five forms each.

- **After round 1** the notes are compared around the song's own average, because on real
  recordings almost no two parts got the same letter. The songs also got a drifting tempo and
  later verses with an extra sound.
- **After round 2** fewer, clearer edges are kept.
- **After round 3** long loops are looked for.
- **After round 4** a cycle whose first bars come back halfway, such as a blues with a quick
  change, is still one cycle. The code before scored 68%, 43% and 67% on round 4's songs.
- **After round 5** nothing was changed.

**Tried and left out:** when the beats are known, allowing only loops of 4, 8, 12 or 16 whole
bars. It made no difference to speak of, so the loops are found the same way with beats and without.

## Where it is weak

- **Slow twelve-bar blues,** 40 seconds a round: both real edges are often found, among several
  wrong ones.
- **Two tunes that end on the same chords:** the second one's loop seems to start a few seconds
  early, and that hides the edge between them.
- **A verse whose chords don't repeat** before the chorus comes is often cut in pieces.
- **A break where only the drums stop** can be missed in the middle of a long cycle.
- **Without words** it found 74% of the edges on the seen songs, against 94% with them.
- **Two verses in a row** are often one region.
- **A last chorus in a higher key** gets a new letter.
- **Made songs are easy.** On a dozen real recordings, not checked by ear, the edges looked
  plausible and too few parts shared a letter, least of all on live ones with long solos.

**Time:** 1 to 3 seconds for a 5-minute song, on an AMD Ryzen 7 5700U.
