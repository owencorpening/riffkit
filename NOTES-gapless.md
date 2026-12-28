# Gapless splitting: Gothenburg 1970-09-01

## Morning report

**Best: attempt 6** (attempts 1, 3, 4 and 6 together; 2 and 5 were
reverted). All 26 boundaries: **mean 1.8 s, max 12.0 s**, 24/26
within 5 s, against the baseline's mean 3.0 s, max 15.3 s, 20/26. Starts
alone: mean 1.1 s, max 3.6 s (baseline 2.0 s, 7.0 s).

**Both gapless starts are now exact (0.0 s):** Spanish Castle Magic out
of the opening solo (was -7.0) and Hey Baby out of the second solo (was
-2.0). What did it: the drums. A harmonic/percussive split of the
spectrogram (numpy only, on short clips around each boundary) gives a
"drums" level; after a solo, the song starts where the drums come in. The
same signal moves song ends back to where the drums stop, past ringing
chords and applause.

| # | Song | Start err (s) | End err (s) |
|---|---|---|---|
| 1 | Spanish Castle Magic | +0.0 | +1.9 |
| 2 | Killing Floor | -0.9 | -2.6 |
| 3 | Hear My Train A-Comin' | -3.6 | -0.5 |
| 4 | Message To Love | -1.8 | +0.0 |
| 5 | Hey Baby | +0.0 | +12.0 |
| 6 | In From The Storm | +0.3 | +1.0 |
| 7 | Hey Joe | -1.6 | -3.1 |
| 8 | Foxy Lady | +0.3 | -2.0 |
| 9 | Red House | -0.1 | +0.3 |
| 10 | Room Full Of Mirrors | -1.3 | +1.0 |
| 11 | Straight Ahead | -1.2 | +8.0 |
| 12 | Purple Haze | +1.2 | +0.0 |
| 13 | Voodoo Child (Slight Return) | -2.1 | -0.7 |

**Still off:** Hey Baby's end (+12.0) and Straight Ahead's end (+8.0):
both end in a loud feedback tail with the drums still going, and the one
signal that caught it (attempt 5) also cut a blues ending 13.5 s short.
Hear My Train A-Comin' starts 3.6 s early (the break's pre-roll).

**Caveats:** the ends threshold (5 dB) is a sharp peak on this one show
(4 and 6 dB are clearly worse), so it is fitted, not proven. No new unit
tests were written overnight; 11 tests for `refine_song_end`,
`percussive_level`, `_drum_step`, `merge_changes_into_lulls` and the two
drum rules in `split_from_features` were added afterwards (56 pass). All scoring uses the transcript
(audio-only splitting still shifts songs by one).

**Next I would try:**
1. Mark a second show by ear and run it unchanged, to see whether the
   drum rules and the 5 dB threshold hold up.
2. Use a real Demucs drum stem on the same short clips once there is
   memory to spare (only ~1 GB was free tonight), instead of the
   median-filter stand-in.
3. Tell a feedback tail from a song's own held-note ending: feedback holds
   or grows at one steady pitch, a final chord decays. That should fix
   Hey Baby and Straight Ahead without cutting Hear My Train.

---

Ground truth: `tests/fixtures/gothenburg/setlist.txt` (song order) and
`tests/fixtures/gothenburg/boundaries.txt` (start and end of each song,
marked by ear). Two songs run straight in with no pause: Spanish Castle
Magic (out of the opening solo) and Hey Baby (out of the second solo).

Scoring: `python scripts/eval_gothenburg.py`. Error = predicted minus
answer key, in seconds, for every song start and end (26 boundaries).
All runs use the faster-whisper transcript and the setlist hints, as the
CLI does. Lyric placement is out of scope.

## Attempt 0 (baseline, not counted): setlist mode as on main

No change. Breaks, tone changes and steady-beat starts as candidates;
transcript anchors pick among them.

| # | Song | Start err | End err |
|---|---|---|---|
| 1 | Spanish Castle Magic | -7.0 | +2.0 |
| 2 | Killing Floor | -0.9 | -0.7 |
| 3 | Hear My Train A-Comin' | -3.6 | +0.1 |
| 4 | Message To Love | -1.8 | +0.0 |
| 5 | Hey Baby | -2.0 | +15.3 |
| 6 | In From The Storm | +0.3 | +8.7 |
| 7 | Hey Joe | -1.6 | +0.9 |
| 8 | Foxy Lady | +0.3 | +5.9 |
| 9 | Red House | -0.1 | +0.5 |
| 10 | Room Full Of Mirrors | -1.3 | +6.3 |
| 11 | Straight Ahead | -1.2 | +6.0 |
| 12 | Purple Haze | -4.4 | +4.9 |
| 13 | Voodoo Child (Slight Return) | -2.1 | -0.7 |

All 26: **mean 3.0 s, max 15.3 s**, 20/26 within 5 s. Starts alone:
mean 2.0 s, max 7.0 s. (Without the transcript: mean 252 s; songs shift
by one, so the transcript is essential and every attempt below uses it.)

What's wrong:
- Gapless start: Spanish Castle Magic is cut 7 s early at a tone change
  (1:16); there is no candidate near the true start (1:23).
- Late ends (Foxy Lady, Room Full Of Mirrors, Straight Ahead, Purple
  Haze): the band stops and the level falls ~6-8 dB, short of the 10 dB a
  break needs, so the song "ends" only when the applause fades.
- Very late ends (Hey Baby +15, In From The Storm +9): a loud sustained
  single pitch (feedback or a held chord) rings on past the marked end.

## Attempt 1: walk song ends back through the soft drop

**Tried:** `refine_song_end()`: from a break's first deep dip, walk back
while the level stays 5 dB below the median (bridging blips up to 1 s,
at most 20 s back). Applied to every end that comes from a break or lull.

**Why:** at several ends the band stops and the level falls part way
(applause, a fading chord) before the deep dip that marks the break.

| # | Song | Start err | End err |
|---|---|---|---|
| 1 | Spanish Castle Magic | -7.0 | +1.9 |
| 2 | Killing Floor | -0.9 | -2.6 |
| 3 | Hear My Train A-Comin' | -3.6 | +0.0 |
| 4 | Message To Love | -1.8 | +0.0 |
| 5 | Hey Baby | -2.0 | +12.8 |
| 6 | In From The Storm | +0.3 | +7.8 |
| 7 | Hey Joe | -1.6 | -3.1 |
| 8 | Foxy Lady | +0.3 | -0.7 |
| 9 | Red House | -0.1 | +0.3 |
| 10 | Room Full Of Mirrors | -1.3 | +6.2 |
| 11 | Straight Ahead | -1.2 | +6.0 |
| 12 | Purple Haze | -4.4 | +4.8 |
| 13 | Voodoo Child (Slight Return) | -2.1 | -0.7 |

All 26: **mean 2.8 s, max 12.8 s**, 21/26 within 5 s.

**Result:** small gain. Foxy Lady's end is fixed (+5.9 → -0.7). Hey Joe
(+0.9 → -3.1) and Killing Floor (-0.7 → -2.6) now end slightly early:
the walk-back also crosses quiet passages at the very end of a song.
Straight Ahead → Purple Haze is untouched: that cut is a tone change at
74:30, not a break, though the key has a 10 s pause there (74:24-74:34).
Hey Baby and In From The Storm (ringing feedback) barely move.

## Attempt 2: refine no-pause cuts to the sharpest local change (reverted)

**Tried:** `refine_unpaused_cut()`: after the cuts are chosen, move each
tone-change or beat-start cut to the second within ±10 s where the 4 s
before and after differ most (notes, tone balance and beat, standardised).
On top of attempt 1.

**Why:** change and beat candidates come from coarse windows spaced 15-40 s
apart, so a gapless cut can only land near the true start, never on it.

| # | Song | Start err | End err |
|---|---|---|---|
| 1 | Spanish Castle Magic | -7.0 | +1.9 |
| 2 | Killing Floor | -0.9 | -2.6 |
| 3 | Hear My Train A-Comin' | -3.6 | +0.0 |
| 4 | Message To Love | -1.8 | +0.0 |
| 5 | Hey Baby | -7.0 | +12.8 |
| 6 | In From The Storm | +0.3 | +7.8 |
| 7 | Hey Joe | -1.6 | -3.1 |
| 8 | Foxy Lady | +0.3 | -0.7 |
| 9 | Red House | -0.1 | +0.3 |
| 10 | Room Full Of Mirrors | -1.3 | +6.2 |
| 11 | Straight Ahead | -1.2 | +14.0 |
| 12 | Purple Haze | +3.6 | +4.8 |
| 13 | Voodoo Child (Slight Return) | -2.1 | -0.7 |

All 26: **mean 3.3 s, max 14.0 s**, 20/26 within 5 s.

**Result:** worse. Spanish Castle Magic did not move (the sharpest change
near it is still 1:16, where the band swells, not 1:23). Hey Baby went
from -2 to -7 and Purple Haze from -4.4 to +3.6, dragging Straight Ahead's
end to +14. The biggest local change in the sound is not where a song
starts: intros swell, solos change texture. Reverted after this commit.

## Attempt 3: drums decide (percussive level from harmonic/percussive separation)

**Tried:** `percussive_level()`: harmonic/percussive separation by median
filtering the spectrogram (numpy only), giving a per-second level of the
drums and other hits with held chords and feedback removed. Computed only
on short clips around each boundary (`audio_percussion()`), so it's cheap.
On top of attempt 1:
- A song that follows a solo (a skip entry) and starts at a no-pause cut
  now starts where the percussive level steps up most (≥4 dB, 5 s either
  side) within ±12 s of the chosen cut.
- Every song's end moves back to where the percussive level steps down
  most (≥6 dB) in the 15 s before its current end, if there is one.

**Why:** in a guitar solo the drums are out; a song after a solo starts
when the drums come in. At an end, feedback or a held chord keeps the
level up, but the drums stop. (Looked at first: per-second note attacks
don't separate songs from applause; Demucs drum stems would be cleaner
but only ~1 GB of memory was free, so separation runs on clips instead.)

| # | Song | Start err | End err |
|---|---|---|---|
| 1 | Spanish Castle Magic | +0.0 | +1.9 |
| 2 | Killing Floor | -0.9 | -2.6 |
| 3 | Hear My Train A-Comin' | -3.6 | -0.5 |
| 4 | Message To Love | -1.8 | +0.0 |
| 5 | Hey Baby | +0.0 | +12.0 |
| 6 | In From The Storm | +0.3 | +7.8 |
| 7 | Hey Joe | -1.6 | -3.1 |
| 8 | Foxy Lady | +0.3 | -2.0 |
| 9 | Red House | -0.1 | +0.3 |
| 10 | Room Full Of Mirrors | -1.3 | +6.2 |
| 11 | Straight Ahead | -1.2 | +6.0 |
| 12 | Purple Haze | -4.4 | +0.0 |
| 13 | Voodoo Child (Slight Return) | -2.1 | -0.7 |

All 26: **mean 2.3 s, max 12.0 s**, 22/26 within 5 s. Starts alone: mean 1.4 s, max 4.4 s.

**Result:** best so far. Both gapless starts are exact: Spanish Castle
Magic -7.0 → 0.0, Hey Baby -2.0 → 0.0. Purple Haze's end is exact
(+4.8 → 0.0). In From The Storm (+7.8), Room Full Of Mirrors (+6.2) and
Straight Ahead (+6.0) don't move: their drum drop is real but 3-5 dB,
under the 6 dB bar. Hey Baby's end (+12.0) can't be fixed this way: the
drums keep playing through that tail. Existing tests: 45 pass.

## Attempt 4: tune the drums-stop threshold for ends

**Tried:** a sweep of the end rule from attempt 3: minimum step 3, 4, 5
or 6 dB, comparing 3, 4 or 5 s either side (12 settings). Starts unchanged.

| Step | Window | Mean | Max | Within 5 s |
|---|---|---|---|---|
| ≥6 dB | 5 s | 2.33 | 12.0 | 22/26 |
| ≥6 dB | 3 s | 2.31 | 12.0 | 22/26 |
| **≥5 dB** | **5 s** | **1.87** | **12.0** | **24/26** |
| ≥5 dB | 4 s | 2.39 | 12.8 | 22/26 |
| ≥4 dB | 5 s | 2.17 | 12.0 | 23/26 |
| ≥4 dB | 4 s | 2.19 | 12.8 | 23/26 |
| ≥3 dB | 5 s | 2.20 | 12.0 | 23/26 |
| ≥3 dB | 3 s | 2.68 | 12.0 | 21/26 |

**Why:** In From The Storm, Room Full Of Mirrors and Straight Ahead have a
real drum drop at the marked end that fell just under the 6 dB bar.

Kept: ≥5 dB over 5 s.

| # | Song | Start err | End err |
|---|---|---|---|
| 1 | Spanish Castle Magic | +0.0 | +1.9 |
| 2 | Killing Floor | -0.9 | -2.6 |
| 3 | Hear My Train A-Comin' | -3.6 | -0.5 |
| 4 | Message To Love | -1.8 | +0.0 |
| 5 | Hey Baby | +0.0 | +12.0 |
| 6 | In From The Storm | +0.3 | +1.0 |
| 7 | Hey Joe | -1.6 | -3.1 |
| 8 | Foxy Lady | +0.3 | -2.0 |
| 9 | Red House | -0.1 | +0.3 |
| 10 | Room Full Of Mirrors | -1.3 | +1.0 |
| 11 | Straight Ahead | -1.2 | +6.0 |
| 12 | Purple Haze | -4.4 | +0.0 |
| 13 | Voodoo Child (Slight Return) | -2.1 | -0.7 |

All 26: **mean 1.9 s, max 12.0 s**, 24/26 within 5 s. Starts alone: mean 1.4 s, max 4.4 s.

**Result:** best overall. In From The Storm's end +7.8 → +1, Room Full Of
Mirrors +6.2 → +1. But it is a sharp peak: at 4 dB Spanish Castle Magic's
end jumps to -8 and at 6 dB the two fixes undo, so this threshold is
fitted to one show and needs checking on another recording before it is
trusted. Straight Ahead (+6.0) still misses: its end is a tone-change cut
and the drop is only ~3 dB. Hey Baby's end (+12) is unchanged. Tests: 45 pass.

## Attempt 5: feedback takeover as an end signal (reverted)

**Tried:** `percussive_level(..., with_balance=True)` also returns the
balance of percussive against sustained sound (dB). It falls when feedback
or a held chord takes over from the band. Two variants for song ends, on
top of attempt 4:
- **5a:** use a ≥5 dB fall in that balance only where no drum drop is
  found. Result: identical to attempt 4 (mean 1.9, max 12.0); a drum drop
  is always found first, where the applause gap finally starts.
- **5b:** take the earlier of the drum drop and the balance fall. Table
  below.

**Why:** Hey Baby (+12) and Straight Ahead (+6) end with a loud
sustained tone; the drums don't stop until after it, but the sound turns
from band to sustain right at the marked end.

| # | Song | Start err | End err |
|---|---|---|---|
| 1 | Spanish Castle Magic | +0.0 | +1.9 |
| 2 | Killing Floor | -0.9 | -2.6 |
| 3 | Hear My Train A-Comin' | -3.6 | -13.5 |
| 4 | Message To Love | -1.8 | +0.0 |
| 5 | Hey Baby | +0.0 | +1.0 |
| 6 | In From The Storm | +0.3 | +0.0 |
| 7 | Hey Joe | -1.6 | -3.1 |
| 8 | Foxy Lady | +0.3 | -2.0 |
| 9 | Red House | -0.1 | +0.3 |
| 10 | Room Full Of Mirrors | -1.3 | +1.0 |
| 11 | Straight Ahead | -1.2 | +6.0 |
| 12 | Purple Haze | -4.4 | +0.0 |
| 13 | Voodoo Child (Slight Return) | -2.1 | -0.7 |

All 26: **mean 1.9 s, max 13.5 s**, 24/26 within 5 s. Starts alone: mean 1.4 s, max 4.4 s.

**Result (5b):** trades one miss for another. Hey Baby +12.0 → +1.0 and In
From The Storm +1.0 → 0.0, but Hear My Train A-Comin' is cut 13.5 s short:
the blues ends on long held, fading notes, which look the same as a
feedback tail. Same mean (1.9 s), worse max (13.5 s). Cutting off the end
of a song is worse than keeping 12 s of feedback, so this is **reverted**
to attempt 4's end rule. Straight Ahead didn't move in either variant (its
balance fall is ~4 dB).

## Attempt 6: merge a tone change into a nearby lull

**Tried:** when a tone-change or beat-start candidate lies within 8 s of a
lull (a soft pause, 5 dB down), drop the change and give the lull the
better of the two scores (`LULL_MERGE_SECONDS`). Breaks already absorb
changes within 3 s this way. On top of attempt 4.

**Why:** at Straight Ahead → Purple Haze the key has a 10 s pause
(74:24-74:34) that feedback keeps from being a full break. A lull at
74:35.6 (quiet from 74:32) narrowly lost to a tone change at 74:30
(0.37 vs 0.40), though both are the same transition and only the lull
says where the band stopped.

| # | Song | Start err | End err |
|---|---|---|---|
| 1 | Spanish Castle Magic | +0.0 | +1.9 |
| 2 | Killing Floor | -0.9 | -2.6 |
| 3 | Hear My Train A-Comin' | -3.6 | -0.5 |
| 4 | Message To Love | -1.8 | +0.0 |
| 5 | Hey Baby | +0.0 | +12.0 |
| 6 | In From The Storm | +0.3 | +1.0 |
| 7 | Hey Joe | -1.6 | -3.1 |
| 8 | Foxy Lady | +0.3 | -2.0 |
| 9 | Red House | -0.1 | +0.3 |
| 10 | Room Full Of Mirrors | -1.3 | +1.0 |
| 11 | Straight Ahead | -1.2 | +8.0 |
| 12 | Purple Haze | +1.2 | +0.0 |
| 13 | Voodoo Child (Slight Return) | -2.1 | -0.7 |

All 26: **mean 1.8 s, max 12.0 s**, 24/26 within 5 s. Starts alone: mean 1.1 s, max 3.6 s.

**Result:** best for starts. Purple Haze -4.4 → +1.2; starts now mean
1.1 s, max 3.6 s. Straight Ahead's end gets worse, +6.0 → +8.0: the
lull's quiet begins after the feedback tail, so the end lands there.
Nothing else moved; the two gapless starts stay exact. Tests: 45 pass.

---

# Feedback tails (branch `feedback-tail`, 2026-11-28)

One question: tell a guitar feedback tail apart from a held final chord, so
Hey Baby (+12.0 s) and Straight Ahead (+8.0 s) end where the song stops.
Same answer key and scoring as above; every attempt starts from attempt 6
(mean 1.8 s, max 12.0 s). numpy only, no Demucs; each run decodes only
short clips around the ends (peak memory under 100 MB).

## Attempt 7: one steady narrow pitch (feedback) vs a fading, spread chord

**Tried:** `peak_track()` follows the strongest spectral peak between 100 Hz
and 4 kHz every 0.25 s, with how far it stands above the median of its own
third-octave neighbourhood (narrowness, dB). `feedback_runs()` keeps runs
where one narrow peak (≥20 dB) holds one pitch (within 3%) for ≥2 s and
falls no faster than 1.5 dB/s. `feedback_tail_start()` finds such a run that
reaches a song's current end, and `split_from_features(..., feedback=)`
moves the end back to where the run starts (looking 20 s back, after the
drum rule). Unit tests: a steady tone after noise is found; a fading
four-note chord, a single fading note, a wandering pitch and a short tone
are not.

**Why:** feedback is one pitch that holds or grows; a final chord spreads its
energy over several notes and fades. That should catch the tails without
cutting Hear My Train A-Comin', whose held notes fade (the problem with
attempt 5b).

| # | Song | Start err | End err |
|---|---|---|---|
| 1 | Spanish Castle Magic | +0.0 | +1.9 |
| 2 | Killing Floor | -0.9 | -2.6 |
| 3 | Hear My Train A-Comin' | -3.6 | -0.5 |
| 4 | Message To Love | -1.8 | +0.0 |
| 5 | Hey Baby | +0.0 | +12.0 |
| 6 | In From The Storm | +0.3 | +1.0 |
| 7 | Hey Joe | -1.6 | -3.1 |
| 8 | Foxy Lady | +0.3 | -2.0 |
| 9 | Red House | -0.1 | +0.3 |
| 10 | Room Full Of Mirrors | -1.3 | +1.0 |
| 11 | Straight Ahead | -1.2 | +8.0 |
| 12 | Purple Haze | +1.2 | +0.0 |
| 13 | Voodoo Child (Slight Return) | -2.1 | -0.7 |

All 26: **mean 1.8 s, max 12.0 s**, 24/26 within 5 s (unchanged).

**Result:** no change: the detector never fires at a song end. The two
tails are not one steady narrow pitch. In Hey Baby's tail (40:48-41:00) no
run reaches 20 dB for 2 s; loosened to 10 dB and 1 s, the longest run is
3.5 s at 158 Hz, and Killing Floor has a longer one (3.75 s) in the body of
the song. Straight Ahead's tail has one 2.0 s run at 183 Hz (bass register,
74:26.4-74:28.4) that stops 3.6 s before the current end. The median
narrowness in the tails (16.8 and 21.9 dB) is barely above the 4 s before
the key end (15.8 and 19.5 dB). Kept in the code (it changes nothing here
and is tested); the next attempts look at what does change at the key end.
Tests: 62 pass in tests/test_setlist_split.py, 272 overall.

## Attempt 8: feedback takes over and one note rings on

**Tried:** `feedback_takeover()`: attempt 5's balance signal (percussive
minus sustained level, from `percussive_level(..., with_balance=True)`),
gated by a new `top_note_share()`: per second, the share of the sound
(100 Hz-2.5 kHz, octaves and harmonics folded onto the twelve notes) in its
strongest note. An end moves back to the second in the 20 s before it where
the balance falls the most (≥4.5 dB, 5 s either side), but only if one note
then holds ≥70% of the sound over the next 5 s. Runs inside
`audio_feedback()` on a clip around each end, after the drum rule; the
earlier of this and attempt 7's tail wins (attempt 7 never fires here).
Unit tests for both functions.

**Why:** attempt 7 showed the tails aren't one narrow steady peak per
quarter second, and checking decay doesn't help either: after its fall,
Hear My Train A-Comin's sustained level holds (+0.14 dB/s) just like Hey
Baby's (-0.07 dB/s), so a decay gate would still cut it 12 s short. Folding
pitch onto notes does separate them. In the 5 s after each balance fall the
top note holds 72% (Hey Baby) and 78% (Straight Ahead) of the sound, but
55% at Hear My Train's held notes and 58% at Purple Haze, where moving the
end would be wrong. (In From The Storm 64% and Message To Love 59% would
move by only ~1 s.) So it's the steady-pitch idea, measured per note
rather than per spectral peak.

| # | Song | Start err | End err |
|---|---|---|---|
| 1 | Spanish Castle Magic | +0.0 | +1.9 |
| 2 | Killing Floor | -0.9 | -2.6 |
| 3 | Hear My Train A-Comin' | -3.6 | -0.5 |
| 4 | Message To Love | -1.8 | +0.0 |
| 5 | Hey Baby | +0.0 | +2.0 |
| 6 | In From The Storm | +0.3 | +1.0 |
| 7 | Hey Joe | -1.6 | -3.1 |
| 8 | Foxy Lady | +0.3 | -2.0 |
| 9 | Red House | -0.1 | +0.3 |
| 10 | Room Full Of Mirrors | -1.3 | +1.0 |
| 11 | Straight Ahead | -1.2 | -1.0 |
| 12 | Purple Haze | +1.2 | +0.0 |
| 13 | Voodoo Child (Slight Return) | -2.1 | -0.7 |

All 26: **mean 1.2 s, max 3.6 s**, 26/26 within 5 s. Starts alone: mean 1.1 s, max 3.6 s.

**Result:** best so far, and both targets fixed: Hey Baby +12.0 → +2.0,
Straight Ahead +8.0 → -1.0. No other boundary moved. The max is now Hear My
Train A-Comin's start (-3.6, left alone).

How fragile it is (every other boundary was unchanged in all 20 settings
except where noted):

| Fall | Note share | Mean | Max | Hey Baby | Straight Ahead | |
|---|---|---|---|---|---|---|
| 4.0-4.5 dB | 0.60 | 1.63 | 13.5 | +2.0 | -1.0 | Hear My Train end cut 13 s short |
| 4.0-4.5 dB | **0.65-0.70** | **1.17** | **3.6** | **+2.0** | **-1.0** | |
| 4.0-4.5 dB | 0.75 | 1.56 | 12.0 | +12.0 | -1.0 | |
| 5.0 dB | 0.65-0.70 | 1.44 | 8.0 | +2.0 | +8.0 | |
| ≥5.5 dB or share 0.80 | | 1.44-1.83 | 8.0-12.0 | | | one or both missed |

It works in a pocket of 4 of the 20 settings: the note share has to sit
between Hear My Train's held notes and Hey Baby (0.65-0.72), and the fall
has to stay under Straight Ahead's 4.8 dB. Like attempt 4's 5 dB, this is
fitted to one show and needs a second hand-marked show before it's trusted.
Tests: 64 pass in tests/test_setlist_split.py, 274 overall.

---

# A setlist of titles only (branch `setlist-opening`, 2026-12-27)

Everything above uses the setlist with its two `(solo)` lines and its hints.
Most people only have titles. `scripts/eval_gothenburg.py --titles-only` drops
both and scores that.

| Titles only, with transcript | Mean | Max | Within 5 s | Spanish Castle Magic start | Hey Baby start |
|---|---|---|---|---|---|
| Before | 11.8 s | 211.0 s | 24/26 | -65.4 | -211.0 |
| **Attempt 9** | **1.2 s** | **3.6 s** | **26/26** | **+0.0** | **+0.0** |

The other 24 marks are the same in both, and the normal setlist gives the same
numbers as before.

## Attempt 9: a start with no singing and no drums is a solo

**Tried:** `solo_before_song()`: from 60 to 300 s after a song's start, and no
later than its first sung word, find the second where the percussive level steps
up the most (at least 4 dB, 5 s either side). It counts only if the median of the
next 60 s is also at least 2 dB above the median of everything since the start.

**Why these:** steps in the drums alone are common. In the first four minutes,
Hear My Train A-Comin', Foxy Lady and Red House each have at least one of 3 dB
or more. What tells the solos apart, by what each limit keeps out:

| | Drums step | Louder after | Time from the start | Words heard before it |
|---|---|---|---|---|
| Solo before Spanish Castle Magic | 5.6 dB | 2.7 dB | 65 s | no |
| Solo before Hey Baby | 5.1 dB | 4.8 dB | 211 s | no |
| Foxy Lady (its own feedback opening) | 8.5 dB | 12.5 dB | **50 s** | **yes** |
| Hear My Train A-Comin' | 4.8 dB | **1.6 dB** | 85 s | **yes** |
| Red House | **3.5 dB** | **0.7 dB** | 190 s | **yes** |

**How fragile:** both solos and nothing else are found for a step of 3 to 5 dB
and a rise of 1.5 to 2.7 dB (all 20 settings tried). At a rise of 3 dB, or a step
of 5.5 dB, one is lost. The 60 s is only 10 s above Foxy Lady's opening.

**On two shows without a key** (Madison 1970-05-02, 12 songs; Aarhus
1970-09-02, 4): one more hit, Machine Gun at Madison, 112 s in. It follows a
clear pause, and that song has a sparse guitar opening of its own, so moving it
would probably cut it. Both Gothenburg solos run on with no pause before them.
So a start is moved only where the song has no pause before it, or is the first
in the recording. After a pause it is marked `CHECK` with the later time, and
stays. No other start moved or was marked. Nobody has marked these two by ear.

**Not covered:** a solo with drums, or with talk or singing in it; one under a
minute; any of this without a transcript. A `(solo)` line does all of those, and
the `CHECK` note says to add one.

---

# What the command does with this (2026-12-22)

Attempts 7 and 8 were merged in PR #12, but only `scripts/eval_gothenburg.py`
used them: `--setlist-mode` never ran the feedback detector (#48). Now it does,
and marks the song `CHECK` with the suggested end instead of moving it, because
the thresholds are fitted to this one show. `TRUST_FEEDBACK` in
`setlist_split.py` is the switch.

**Since 2026-12-27 the detector moves the ends by default** (Owen's decision,
#48), without waiting for a second show. Every end it moves is marked `CHECK`
with the time it had before. `--no-trust-feedback` only marks them, as before;
`--trust-feedback`, which asked for this from 2026-12-25, now changes nothing.
The command and the eval take their detectors from the same function,
`detectors()`, and the eval always scores both ways.

| Gothenburg, with transcript | Mean | Max | Within 5 s | Misses marked `ok` | Verdict |
|---|---|---|---|---|---|
| The command by default | 1.2 s | 3.6 s | 26/26 | none | PASS |
| The command with `--no-trust-feedback` (feedback only marked) | 1.8 s | 12.0 s | 24/26 | none | FAIL |

Gapless splitting stays parked here (#6) until a second show is marked.

## Marking the second show

**Which show:** a different recording, with at least two songs that run straight
in with no pause, one song that ends in guitar feedback and one that ends on a
held chord or notes. The last two are what the detector has to tell apart.

**What to mark:** the start and end of every song, by ear, to about half a second.
- **Start:** the first note or count-in of the song, not the talk or tuning before it.
- **End:** where the band stops playing the song. Leave out feedback left ringing
  and applause. Keep a final chord that belongs to the song.
- **Gap?** is `Y` for a real pause before the song, `N` if it runs straight in.
- Say in the notes which songs end in feedback and which on a held chord.

**Format:** `boundaries.txt`, as in `tests/fixtures/gothenburg/`. Times are
`mm:ss.s` in the audio file, and minutes count past 59:

```text
#   Start     End       Gap?  Song
1   1:23.0    5:21.7    N     First Song
2   5:36.0    9:58.6    Y     Second Song

Notes: 1 ends in feedback from 5:21.7. 2 ends on a held chord.
```

Also a `setlist.txt` with the same titles in the same order, and `(solo)` on its
own line wherever a solo or jam between songs gets no file. Don't look at
Riffkit's own times first, or the key will lean towards them.

**Then**, with no tuning in between:

```bash
python riffkit.py transcribe show.mp3 show.json
python scripts/eval_gothenburg.py --audio show.mp3 --setlist setlist.txt --key boundaries.txt --transcript show.json
```

It scores both ways. Turn `TRUST_FEEDBACK` off again if the default cuts a song short there.
