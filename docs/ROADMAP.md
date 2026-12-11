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

Already in place: `pipx` install, `riffkit setup-reaper` (copies the lyrics
and remote pages into REAPER's web root), `riffkit doctor`, and a faster
stem mode (`--stem-model scnet`). Concert-splitting work is tracked in
issues #5, #6 and #7; Windows and macOS memory checks in #20.

* **Easier install:** a packaged app, or ffmpeg bundled, so setup is one step.
* **Windows, then macOS:** finish Windows, then test macOS. CI runs the fast
  tests on all three but never the real pipeline with model weights.
* **GPU:** riffkit picks CUDA or Apple Silicon when present, but this has not
  been tried. Test it and document the speed-up over about 11 minutes a song
  on a processor.
* **Label concert splitting beta** until #5, #6 and #7 close; gapless
  shows still fail.
* **Lyrics editing:** a simple way to fix a line before it reaches the TV.
  Whisper lyrics are often wrong on live recordings.
* **A 2-minute demo video:** song in, REAPER project out, phone remote,
  lyrics on the TV.

## What This Is Not

* Not a general-purpose DAW replacement
* Not a commercial SaaS product
* Not a support-heavy consumer app
* Not the same project as `reaper-react-bridge`

## Longer-Term Direction

* Support more repeatable set-prep workflows
* Improve handoff quality so projects can be reused with minimal cleanup
* Add only the music-adjacent tools that directly reduce rehearsal or performance friction
