# Instructions for AI coding agents

You are helping someone use riffkit: it turns a song file into a REAPER
practice project (stems, original mix and timed lyrics, one project per
song), and can first split a concert recording into song files (beta). Read
README.md for what it does. This file says how to run it for the user
safely.

## Before anything

- **Ask for the audio.** Get the path to the user's song or concert file.
  riffkit is only for audio the user has the right to use; never download
  music for them from streaming sites unless they say they own the rights.
- **Check the tools:** `python3 --version` (3.10 or newer), `ffmpeg -version`,
  `ffprobe -version`. If ffmpeg is missing, tell the user how to install it
  for their system and stop; don't install system packages without asking.
- **Check memory:** stem separation and transcription need several GB free.
  On Linux run `free -h`; if less than 4 GB is available, tell the user and
  suggest closing a browser before going on.
- **REAPER** must be installed to open the result. You don't need it to run
  riffkit.

## Install (once)

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

This downloads PyTorch and model files: several GB, and it can take a while.
Tell the user before you start.

## Run

**One song** (the usual case):

```bash
.venv/bin/python riffkit.py "<song file>" --output "<output folder>"
```

Prints the path of the `.RPP` to open in REAPER. Expect several minutes per
song on a CPU. Run one song first and let the user check the result in
REAPER before running a batch.

**Their own part:** if the user says which part they play, add `--my-part bass`
(or vocals, drums, other) and that stem opens muted. For guitar or piano the
default model has no stem of its own; Riffkit says so before separating. Tell
the user what `htdemucs_6s`'s licence limits are before you use it.

**Into a project they have:** `--add-to "<project>.RPP"` adds one song's tracks to a
saved project, at `--at 1:30`, `start` or the saved cursor. Ask the user to close the
project in REAPER first; for one that is open, point them to the REAPER action (README).

**Several songs:** give several files, or a folder. Each gets its own project;
if one fails the rest still run, the summary at the end says which, and the
exit code is 1. `--title`, `--artist`, `--lyrics-offset` and `--stems` are for
one song only.

**The usage notice:** never run `riffkit rights --accept` yourself. It records
that the user agreed, and is for the REAPER script, which asks them first.

**Concert splitting is beta.** Tell the user so before you run it: where
songs run together without a pause, it can miss where a song starts or ends,
so they should listen to the start and end of every file.

**A concert, split by pauses (beta)**, then each song as above:

```bash
.venv/bin/python riffkit.py "<concert file>" --split-concert --output "<songs folder>"
```

**A concert, split by setlist (beta):** needs a setlist file (format in README.md)
and a transcript of the concert (without one, titles can land on the wrong
songs, so every row is marked `CHECK`):

```bash
.venv/bin/python riffkit.py transcribe "<concert file>" "<concert>.json"
.venv/bin/python riffkit.py "<concert file>" --split-concert --setlist-mode \
    --song-list "<setlist.txt>" --transcript "<concert>.json" --output "<songs folder>"
```

Songs are written as FLAC; `--format wav` for WAV. `riffkit.py compress "<folder>"` lists
WAV songs from earlier splits that can become FLAC. Its `--apply` deletes the WAVs, so
show the user the list and ask before you add it.

**Many concerts from YouTube (beta):** `riffkit.py batch list.txt` downloads them, so
the first rule above holds: only when the user says they have the right to use the
recordings. It takes hours; the README has the command to run it overnight.

No setlist file? `riffkit.py setlist "<artist>" <YYYY-MM-DD>` gets it from
MusicBrainz, for the few shows that have one there. If it lists several shows,
ask the user which; don't pick one for them.

Transcribing takes roughly half the length of the concert. If it stops, run the
same command again: it goes on after the last finished piece. Show the user the
printed boundaries list, and point out every row marked `CHECK`: those are
the songs whose start or end they should listen to. A row that says its end was
"moved back" may be cut short: it gives the time it had before, and
`--no-trust-feedback` leaves all such ends where they were. If they correct times in
the written `boundaries.txt`, re-cut with `--boundaries <file>` instead of
`--setlist-mode`.

## Rules

- Never commit audio, stems, transcripts of recordings or REAPER projects
  to this repository, and never upload them anywhere.
- Don't change riffkit's code to get a run working. If something fails,
  show the user the error and what you think it means.
- Report what you actually ran, where the output is, and how long it took.
- Poor stems usually mean a poor recording (an audience tape, a
  low-bitrate copy). Say so plainly instead of trying model after model.

## Next steps

- Phase 2 (band practice prep): Owen unparked tempo, chords and sections on 2026-12-25, and those three have
  started. The rest of the plan is still parked until Ghost Tracker's first sale; see docs/phase2-plan.md
