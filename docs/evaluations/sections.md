# Finding the parts of a song

Measured on 2026-12-26, 2026-12-27 and 2027-01-01 with `scripts/measure_sections.py`, which makes every
song itself. For [#60](https://github.com/owencorpening/riffkit/issues/60).

**In short:** a part now starts where somebody's role changes (Owen's rule of 2026-12-27). On
new songs it finds 93% of the edges, up from 83% for the code before, and 64% of the edges it
suggests are right, up from 56%. **Two of the four targets are still missed: right edges and
the same letter.** None of this says how it does on real songs, which need parts marked by hand
([how](../TESTING.md#marking-a-songs-parts)).

**On 2027-01-01 a stricter version was tried.** On ten new songs 70% of its edges are right, up
from 51%, but it finds 75% of the edges, and the rule for keeping it was 80%. It isn't in the
code: [what was tried](#a-stricter-version-tried-on-2027-01-01).

## The rule

"Split where role changes." Rounds of the same chords are one part while nothing changes. A new
part starts where a verse turns into a solo, a new verse's words begin, a chorus turns into a
bridge, or a break begins or ends.

The answer key of the made-up songs follows it (`by_role` in `scripts/measure_sections.py`):

- A solo or a tune that goes round again is one part.
- A chorus sung twice in a row with the same words is one part.
- A verse with new words is a new part. When the chords take 8 bars or more to come round, each
  sung round with new words counts as a verse. **This is a choice made for the made-up songs:**
  a real 16-bar verse can go over the same 8 bars twice.

## How it works

`sections.py` listens in steps of half a second, and scores each step on:

- **Sound:** how loud each stem is, and the balance of low and high, in the 8 seconds before
  and after.
- **New music:** whether the notes that follow were heard in the 14 seconds before. A loop of
  chords that goes on isn't a new part.
- **Long loops:** first it looks for stretches where a cycle of 12 to 45 seconds is played
  again. There it looks one whole round back, and a change in sound counts only when it isn't
  there in the other rounds. A verse and a chorus that come back look like one long cycle too.
  They are told apart by the shorter loops that go round inside them. Inside a long cycle a
  shift between low and high counts for less, because the next chord makes one too.
- **Words:** whether a run of two or more lines that are sung twice starts or ends there.
- **Roles:** whether the singing or the drums start or stop there, for 8 seconds or more, and
  whether a long cycle goes round again with new words, which is the next verse. That needs
  `lyrics.json`.

The clearest places become edges, at least 6 seconds apart, and move to the nearest downbeat
in `beats.json`. Two parts get the same letter when their notes agree step by step and they
sound about the same. They don't when only one is sung, or when one's words come back elsewhere
and the other's don't. If no edge in the song is clear, there are no regions.

It uses numpy only.

## Results on 2026-12-27, the code as it is

Eight new forms, four songs each, all with drums as loud as a band's. The targets were set on
2026-12-26, before the first run.

| Fresh songs | Target | Code before | Now |
| :--- | ---: | ---: | ---: |
| Edges found within 3 s | 80% | 83% | **93%** |
| Our edges that are right | 80% | 56% | **64%, missed** |
| Moments given the same part, F | 80% | 75% | **77%, missed** |
| Sounds without parts that got regions | 0 | 0 of 48 | **0 of 48** |

**This was the second look at these songs.** The first, before the last change to the code, gave
93%, 63% and 76%. That change was chosen on the songs already seen.

| Fresh songs | Edges found | Ours right | Same part, F |
| :--- | ---: | ---: | ---: |
| very slow blues, a solo and a verse (12 bars, 46 s) | 0% → 50% | 0% → 8% | 35% → 44% |
| quick blues, solo, break, verses (12 bars, 22 s) | 75% → 75% | 62% → 62% | 74% → 73% |
| one loop, drums stop and return | 75% → 100% | 75% → 100% | 93% → 100% |
| loop with two solos | 90% → 100% | 90% → 100% | 91% → 95% |
| eight-bar verses, no chorus (20 s) | 90% → 100% | 69% → 80% | 76% → 84% |
| chorus, bridge, chorus twice | 100% → 100% | 80% → 80% | 86% → 86% |
| tune with a drum break (8 bars, 19 s) | 100% → 100% | 100% → 100% | 82% → 79% |
| waltz, one loop, voice in and out | 83% → 100% | 83% → 100% | 73% → 79% |

The very slow blues alone gives 47 of the 66 wrong edges. Without it, 86% of ours are right.

**On the 44 forms seen before,** by the new rule: 83%, 84% and 81%.

### What the rule changed in the answers

The songs sound the same; only the answers are different.

| Song | Before | Now | Why |
| :--- | :--- | :--- | :--- |
| verse and chorus; same band, other chords; slow waltz; two choruses alike; slow song | last chorus twice: 2 parts | 1 | same words again |
| blues with solos | 2 solos in a row | 1 | one solo |
| long verse, loop in the chorus | verse of 16 bars: 1; last chorus twice: 2 | 2; 1 | new words on the second round; same words again |
| twelve-bar blues, sung and played; blues with a bridge | 36 sung bars: 1, 24: 1 | 3, 2 | new words on each round |
| minor twelve with a middle; slow blues, solo in the middle | 24 sung bars: 1 | 2 | the same |
| eight-bar loop, chorus louder | 16 sung bars: 1 | 2 | the same |
| minor eight, singing comes and goes | 24 sung bars: 1, 16: 1 | 3, 2 | the same |

The code before scored 84%, 86% and 82% by the old answers, on the 28 forms seen by then. By the
new answers, on those and round 5's eight, it scored 78%, 83% and 80%.

### All rounds

| Fresh songs | Round 1 | Round 2 | Round 3 | Round 4 | Round 5 | Round 6 | Round 7 (now) |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Edges found within 3 s | 91% | 88% | 90% | 76% | 78% | 88% | 93% |
| Our edges that are right | 82% | 67% | 55% | 57% | 73% | 73% | 64% |
| Moments given the same part, F | 88% | 80% | 63% | 69% | 74% | 81% | 77% |
| Sounds without parts that got regions | 1 of 18 | 0 of 48 | 0 of 48 | 0 of 48 | 0 of 48 | 0 of 48 | 0 of 48 |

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
- **After round 5** the rule above came in: new answers, and the code listens for roles. Rounds 1
  to 5 are by the old answers.
- **After round 6** the drums count as stopped at 10 dB below their loud parts, not 15, and a
  shift between low and high counts for less inside a long cycle. On round 6's songs the code
  before scored 81%, 67% and 79%.

**Tried and left out:** looking for cycles up to 55 seconds instead of 45. The very slow blues
gained little, and a verse and a chorus that come back together were taken for one cycle.

Also left out: when the beats are known, allowing only loops of 4, 8, 12 or 16 whole
bars. It made no difference to speak of, so the loops are found the same way with beats and without.

## A stricter version, tried on 2027-01-01

The aim was fewer edges that shouldn't be there. It was to be kept only if more of our edges were
right, at least 80% of the edges were still found, and sounds without parts still got no regions.

It was chosen on the 44 seen songs, the eight above and ten new ones (`TUNING`). Ten others were
set aside before the work began (`FRESH`) and run once, at the end, with both versions. Four of
those have long verses or very slow blues, so they are harder than the eight above.

| Songs set aside | Target | Code as it is | Stricter |
| :--- | ---: | ---: | ---: |
| Edges found within 3 s | 80% | 76%, missed | **75%, missed** |
| Our edges that are right | 80% | 51%, missed | **70%, missed** |
| Moments given the same part, F | 80% | 73%, missed | **79%, missed** |
| Sounds without parts that got regions | 0 | 0 of 48 | **0 of 48** |

It missed the 80% for edges found, and so did the code as it is, so these songs don't settle it.
The stricter one finds 2 edges fewer of 184 and suggests 60 wrong ones instead of 133.

| Songs set aside | Edges found | Ours right | Same part, F |
| :--- | ---: | ---: | ---: |
| very slow blues, solo first and last (12 bars, 48 s) | 42% → 67% | 12% → 67% | 58% → 93% |
| slow minor blues, two verses and a solo (12 bars, 39 s) | 67% → 67% | 35% → 50% | 73% → 78% |
| ten-bar verse that never repeats | 75% → 67% | 38% → 67% | 69% → 78% |
| slow song, sixteen bars and a chorus | 67% → 67% | 33% → 36% | 58% → 57% |
| song with a middle and a solo | 100% → 100% | 92% → 92% | 96% → 96% |
| one loop, voice and drums in turn | 100% → 100% | 100% → 100% | 92% → 92% |
| two halves that end alike | 56% → 31% | 64% → 56% | 70% → 64% |
| waltz with a tune between verses | 50% → 46% | 82% → 93% | 76% → 78% |
| lift, chorus and a quiet verse | 100% → 100% | 64% → 82% | 86% → 86% |
| twelve-bar shuffle, solo and stop | 75% → 80% | 37% → 48% | 62% → 66% |

On the songs it was chosen on, which flatter it (found, right, same part):

| Songs | Code as it is | Stricter |
| :--- | ---: | ---: |
| 44 seen forms | 83%, 84%, 81% | 80%, 91%, 80% |
| the eight of 2026-12-27 | 93%, 64%, 77% | 92%, 86%, 87% |
| ten new ones for tuning | 80%, 51%, 68% | 81%, 76%, 81% |

**What it changes:**

- **The last breath.** The last bar of a verse is often not sung. In a slow song that is 4 seconds,
  so the edge came too early and counted as wrong and as missed. In a long cycle the edge now goes
  where the chords have come round. This helped most, and lost nothing.
- **Usual movement.** Where no short loop goes round, each new chord moves the sound a little. Most
  of what is usual in that song is taken off.
- **Longer cycles,** up to 55 seconds instead of 45.
- **Close edges.** An edge less than 12 seconds from a clearer one has to be clear itself.

**Tried and left out of it:** a threshold that rises with the song's clearest edges, which lost
real ones; taking usual movement off in every song, which lost verses and choruses on one loop;
not taking a verse and a chorus for one cycle when the sound shifts at the same place in each
round, which brought wrong edges back.

## Where it is weak

- **Slow twelve-bar blues.** Around 40 seconds a round, half of ours or more are wrong. Over 45
  seconds the cycle isn't recognised at all, and the song is cut in pieces.
- **Two tunes that end on the same chords:** the second one's loop seems to start a few seconds
  early, and that hides the edge between them.
- **A verse whose chords don't repeat** before the chorus comes is often cut in pieces.
- **A new lead instrument** that takes over from another isn't listened for by itself. It shows only
  if the sound or the level changes enough.
- **A break shorter than 8 seconds** doesn't count as one.
- **Without words** a second verse right after the first can't be told from it. It found 73% of the
  edges on the seen songs, against 92% with them.
- **A last chorus in a higher key** gets a new letter.
- **Made songs are easy.** On a dozen real recordings, not checked by ear, the edges looked
  plausible and too few parts shared a letter, least of all on live ones with long solos.

**Time:** 1 to 3 seconds for a 5-minute song, on an AMD Ryzen 7 5700U.
