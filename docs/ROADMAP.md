# riffkit Roadmap

## Purpose

`riffkit` is a music workflow system for REAPER. Its public focus is helping small groups turn a few songs into something they can rehearse, learn, and perform with less friction.

## Core Use Case

The clearest current use case is a church band:

1. A set of songs is delivered a few days before a service.
2. Each player needs to learn their own part.
3. Lyrics may need to be shown on a large TV or monitor.
4. The finished output needs to be reusable for rehearsal and service playback.

See [docs/USE_CASES.md](docs/USE_CASES.md) for the broader set of current scenarios.

## Near-Term Goals

* Make stem separation and project setup reliable and predictable.
* Make part-learning easy by muting individual stems.
* Make lyric import and lyric display straightforward.
* Make concert splitting a normal first step when the source file contains multiple songs.
* Keep the REAPER scripts organized and easy to run.
* Avoid adding features that do not help with actual music workflows.
* Build a real fixture-based test suite with sample audio, lyric samples, and expected output data.

## Next Steps

Tracked as GitHub issues, so this list doesn't repeat them:

* [#34](https://github.com/owencorpening/riffkit/issues/34) One-step install
* [#35](https://github.com/owencorpening/riffkit/issues/35) Finish Windows, then macOS; the real pipeline in CI
* [#36](https://github.com/owencorpening/riffkit/issues/36) Test GPU and document the speed-up
* [#37](https://github.com/owencorpening/riffkit/issues/37) Label concert splitting beta
* [#38](https://github.com/owencorpening/riffkit/issues/38) Lyrics editing
* [#39](https://github.com/owencorpening/riffkit/issues/39) A 2-minute demo video

Concert splitting: [#5](https://github.com/owencorpening/riffkit/issues/5), [#6](https://github.com/owencorpening/riffkit/issues/6), [#7](https://github.com/owencorpening/riffkit/issues/7). Everything open: [issues](https://github.com/owencorpening/riffkit/issues).

## What This Is Not

* Not a general-purpose DAW replacement
* Not a commercial SaaS product
* Not a support-heavy consumer app
* Not the same project as `reaper-react-bridge`

## Longer-Term Direction

* Support more repeatable set-prep workflows
* Improve handoff quality so projects can be reused with minimal cleanup
* Add only the music-adjacent tools that directly reduce rehearsal or performance friction
