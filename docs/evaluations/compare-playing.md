# Comparing a player's recording with the guitar stem

Checked 2026-12-24, for issue #8. Research only: nothing was built.

## What it does

The player records along with the song. Riffkit compares that recording with the guitar stem and says which notes were early, late, wrong or missing. All of it can run on the player's own computer, in three steps:

1. **Find note starts** in both recordings.
2. **Line them up.** Measure the constant gap between the two (the input delay), subtract it, then pair each stem note with the nearest played one. What is left over is early or late.
3. **Compare pitch** for each pair. One note at a time only.

**Input delay needs its own measurement.** A player who is always 30 ms late looks exactly like a 30 ms delay, so taking the average gap out hides that fault. A one-time loopback test (a cable from output to input) settles it, and REAPER can then [correct recordings by that amount](https://reaper.blog/2018/11/rec_latency_offset/).

## Licence

Riffkit is MIT, so GPL and AGPL code can't simply be added to it.

| Tool | For | Code | Model weights | Size | Last release |
|---|---|---|---|---|---|
| [librosa](https://github.com/librosa/librosa) | Timing, and pitch with pYIN | ISC | None | 0.4 MB, plus SciPy, Numba and scikit-learn | Dec 2026 |
| [SwiftF0](https://github.com/lars76/swift-f0) | Pitch, single notes | MIT | MIT, with a caveat below | 0.1 MB, plus ONNX Runtime | Sep 2026 |
| [Basic Pitch](https://github.com/spotify/basic-pitch) | Notes, chords and bends | Apache-2.0 | In the same package | 0.8 MB, plus TensorFlow below 2.15.1 on Linux with Python 3.11+ | Aug 2024 |
| [CREPE](https://github.com/marl/crepe) / [torchcrepe](https://github.com/maxrmorrison/torchcrepe) | Pitch, single notes | MIT | Not checked | torchcrepe 72 MB | Aug 2024 / May 2025 |
| [PESTO](https://github.com/SonyCSLParis/pesto) | Pitch, single notes | LGPL-3.0 | Not checked | 0.6 MB, plus PyTorch | Feb 2025 |
| [aubio](https://github.com/aubio/aubio) | Timing and pitch | **GPL-3.0** | None | 0.5 MB, source only | Feb 2019 |

**SwiftF0's caveat:** its [author says](https://github.com/lars76/swift-f0#readme) part of the training data doesn't allow commercial use, and that whether the weights inherit that is unsettled law. For a free tool that's a small risk. For anything paid, use pYIN, which has no trained weights.

## Cost

Free, no accounts. The test environment (librosa and SwiftF0) took 586 MB of disk. SwiftF0 runs on an ordinary processor.

## Fit for this repo

It suits riffkit's purpose, learning a part from muted stems, but no learning feature like it is in `docs/ROADMAP.md`, and the issue puts it after the clean-break version and the Gothenburg session.

**The test.** I made ten 40-note plucked-string lines, each with a copy containing 4 late notes (50 to 120 ms), 3 early (50 to 80 ms), 5 wrong pitches and 1 missing note, plus 45 ms of input delay and a small natural wobble. A note counted as early or late beyond 35 ms.

| librosa + SwiftF0, ten lines | Clean | Fuzz | Notes ringing into each other |
|---|---|---|---|
| Late notes caught | 39 of 40 | 39 of 40 | 39 of 40 |
| Early notes caught | 29 of 30 | 29 of 30 | 30 of 30 |
| Good timing wrongly flagged | 6 | 0 | 10 |
| Wrong pitches caught | 50 of 50 | 50 of 50 | 41 of 50 |
| **Good pitches wrongly flagged** | 0 | 11 | **73** |

- The input delay was measured to within 5 ms every time.
- pYIN, on six of the lines, caught 26 of 30 wrong pitches in the clean case and flagged 4 good ones. Ringing notes broke it too: 60 good ones flagged.

**Timing holds up. Pitch fails as soon as notes overlap**, by telling the player that right notes are wrong, roughly one in five here. That is worse than saying nothing, and real guitar rings.

These lines were computer-made, and the "stem" was as clean as the copy. A real separated stem has bleed and artefacts, and a real player bends and slides. Expect worse.

**What I ran:** librosa 1.1.0 and SwiftF0 0.3.0 from PyPI. **What I only read:** the other tools. Basic Pitch is the one to try for chords, but its TensorFlow limit makes it awkward to install beside riffkit. (Since 2026-12-26 riffkit runs its model without TensorFlow, for `--midi`; whether it is good enough to judge someone's playing hasn't been tested.) Current librosa needs Python 3.13, and riffkit supports 3.10 and up, so older Pythons would get an older librosa.

## Recommendation

**Later.** Timing alone is feasible with librosa, and worth building first, on its own. Leave pitch out of the first version.

What would change the answer:

- **To yes, for timing:** the two conditions in the issue are met, and the same test works on one real recording of Owen playing against a real separated stem.
- **To yes, for pitch:** a method that flags almost no good notes when strings ring. Basic Pitch is the first to try.
