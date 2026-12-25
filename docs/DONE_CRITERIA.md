# Done criteria: concert to practice projects

From [#5](https://github.com/owencorpening/riffkit/issues/5): one REAPER project
per song, with stems, the original mix and timed lyrics, from a show with clean
breaks, playable from a phone.

**The test show** has real pauses between songs and a hand-marked answer key,
and wasn't used to tune the splitter. It passes when every row passes. Rows 2 to
6 are checked on three songs: the first, the last and the longest.

| # | What | Passes when | How to check |
|---|---|---|---|
| 1 | Split | Every song has its own file with the right title, and every start and end is within 5 s of the key | `scripts/eval_gothenburg.py` with `--audio`, `--setlist`, `--key` and `--transcript` prints PASS for DEFAULT |
| 2 | Project | Each song file gives one `.RPP` that opens in REAPER with no missing files | Open it |
| 3 | Stems | Vocals, Drums, Bass and Other are on their own tracks, each with sound, and line up with the original | `scripts/benchmark.py` checks tracks and sound; play against the original to check they line up |
| 4 | Original mix | It is on its own track, muted | Unmute it and mute the stems |
| 5 | Lyric timing | 9 of 10 sung lines appear within 1 s of being sung | `scripts/score_timing.py` prints PASS against times you mark by ear ([how](TESTING.md#marking-a-songs-lyric-times)). Wrong words don't count here |
| 6 | Phone | From a phone on the same Wi-Fi, the remote page plays, stops, mutes a part and loops a section. The sound comes from the computer running REAPER | Do it with `remote.html` |

**Not part of done:** gapless shows
([#6](https://github.com/owencorpening/riffkit/issues/6)), word-perfect lyrics,
and sound playing on the phone itself.

**Status:** not yet run on a clean-break show.
