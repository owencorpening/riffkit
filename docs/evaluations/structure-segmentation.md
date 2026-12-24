# Structure segmentation (librosa, Essentia) for gapless boundaries

Checked 2026-12-24 for [issue #29](https://github.com/owencorpening/riffkit/issues/29).
The question: would cutting a show where its key, timbre or texture changes
find song boundaries that the attempts in [NOTES-gapless.md](../../NOTES-gapless.md)
miss?

## What it does

Structure segmentation compares each moment of a recording with the moments
around it and cuts where the sound changes most. I tried three kinds:

- **Novelty curve** (librosa's
  [`recurrence_novelty`](https://librosa.org/doc/latest/api/generated/librosa.segment.recurrence_novelty.html)):
  peaks where the seconds before and after differ most.
- **Clustering** (librosa's `agglomerative`): divides the show into a chosen
  number of sections.
- **SBic** (Essentia): cuts where a statistical test says the sound has changed.

Riffkit already has a simple version: `find_changes()` in `setlist_split.py`
looks for shifts in tone balance.

## Licence

- **librosa:** [ISC](https://github.com/librosa/librosa/blob/main/LICENSE.md),
  which is compatible with riffkit's MIT licence.
- **Essentia:** [AGPL-3.0](https://github.com/MTG/essentia/blob/master/doc/sphinxdoc/licensing_information.rst),
  or a paid licence from its makers. Riffkit's own code could stay MIT, but a
  version built on Essentia and shared with others would, as a whole, have to
  follow the [AGPL](https://www.gnu.org/licenses/agpl-3.0.txt), including its
  source-code rules. If people used a modified version over a network, they
  would have to be offered the source too.
- **Essentia's models:** a separate licence,
  [CC BY-NC-SA 4.0](https://github.com/MTG/essentia/blob/master/doc/sphinxdoc/licensing_information.rst),
  so non-commercial only unless you buy one. I didn't use any models.

This is not legal advice.

## Cost

Both are free and install from PyPI with no account. On this laptop, with three
processes, measuring the 90-minute show took 11 s with librosa and 7 s with
Essentia. The splitter needs only numpy; librosa would add scipy, scikit-learn,
numba and others. The two together took 548 MB of disk.

## Fit for this repo

I scored them on the Gothenburg show (13 songs, 26 marked starts and ends) with
`scripts/eval_gothenburg.py`'s measure. Today's splitter gets 24 of 26 within
5 s. It misses two song ends that run on into loud feedback: Hey Baby
(+12 s) and Straight Ahead (+8 s).

**On its own, segmentation is much worse.** The best runs:

| Cuts made | Marks within 5 s | Wrong cuts |
|---|---|---|
| 26 | 12 of 26 | 14 |
| 60 | 16 of 26 | 43 |

These cuts carry no song names either. Solos, intros and applause change the
sound as much as a new song does.

**Inside riffkit's splitter, it never helps.** I fed in 12 sets of cuts (six
novelty, two clustering, four Essentia), with everything else unchanged:

| How the cuts were used | Mean error | Max error | Within 5 s |
|---|---|---|---|
| Riffkit today | 1.8 s | 12.0 s | 24 of 26 |
| Added to riffkit's own cuts | 1.8–2.4 s | 12.0–14.0 s | 23–24 |
| Replacing its tone-change cuts | 1.8–4.4 s | 12.0–35.4 s | 22–24 |
| Moving song ends back to a nearby cut | 2.3–4.2 s | 12.0–17.4 s | 19–23 |

- **The two misses:** no set fixed both. One (clustering on key) fixed Hey
  Baby's end, but made the average worse by moving ends that were right.
- **The two gapless starts:** riffkit already gets both exactly, so there was
  nothing to gain.
- **Without a transcript:** still unusable, with a mean error of 199–256 s
  against 252 s today.

This matches attempt 2 in the notes: the biggest change in the sound is usually
not where a song starts or ends.

## Recommendation

**No**, for both libraries. Segmentation found nothing that improves the
splitter on this show, and Essentia's licence is a poor match for an MIT tool.

One show is not proof. It is also the show riffkit's rules were tuned on, which
favours riffkit. What would reopen this: a second hand-marked show where
riffkit misses gapless starts. Marking that show is already the next step in
NOTES-gapless.md, and it is worth more than another algorithm on this one.

**What I ran:** librosa 1.1.0 and Essentia 2.1b6.dev1438 in a throwaway
environment, with throwaway scripts; riffkit's code is unchanged. I tried a
range of window lengths, not every setting. **What I only read:** the licences.
Essentia's website didn't respond, so its links go to the same documentation in
its GitHub repository.
