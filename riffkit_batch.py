"""Several songs in one run, and runs started by the REAPER action or the page.

`riffkit a.mp3 b.mp3` and `riffkit <folder>` make one project per song, one
after the other. A song that fails doesn't stop the rest; a summary at the end
lists what worked and what didn't.

`riffkit --job DIR` is the same thing for a script that can't read our output
(scripts/reaper/riffkit_make_practice_projects.lua, riffkit_app.py). See read_request() and
Progress for the two small files they share.
"""

from __future__ import annotations

import os
import sys
import traceback
from pathlib import Path

# What a folder is searched for. A file named on the command line can be
# anything ffmpeg reads.
SONG_SUFFIXES = {".wav", ".mp3", ".flac", ".aif", ".aiff", ".ogg", ".opus", ".m4a", ".aac", ".wma"}
# The files riffkit writes in a song's folder: SCNet and Demucs stems, and the
# copy of a mix REAPER can't read.
RIFFKIT_WAVS = {"vocals", "drums", "bass", "other", "guitar", "piano", "original"}

# Options about one song or one concert: argparse name -> what to call it.
ONE_SONG_OPTIONS = {
    "title": "--title",
    "artist": "--artist",
    "lyrics_offset": "--lyrics-offset",
    "stems": "--stems",
    "split_concert": "--split-concert",
    "setlist_mode": "--setlist-mode",
    "boundaries": "--boundaries",
    "song_list": "--song-list",
    "transcript": "--transcript",
    "trust_feedback": "--trust-feedback",
}


def one_song_options(args) -> list[str]:
    """The options in args that only make sense for one song."""
    return [flag for name, flag in ONE_SONG_OPTIONS.items()
            if getattr(args, name) is not None and getattr(args, name) is not False]  # 0 counts


def songs_in_folder(folder: Path) -> list[Path]:
    """The audio files directly in folder, in name order. Subfolders aren't
    searched, and in a folder of stems riffkit made, the stems are left out."""
    files = [p for p in folder.iterdir()
             if p.is_file() and p.suffix.lower() in SONG_SUFFIXES and not p.name.startswith(".")]
    made = [p for p in files if p.suffix.lower() == ".wav" and p.stem in RIFFKIT_WAVS]
    if len(made) > 1:  # one alone could be a song called "drums"
        files = [p for p in files if p not in made]
    return sorted(files, key=lambda p: (p.name.casefold(), p.name))


def expand_inputs(inputs: list[Path]) -> list[Path]:
    """Folders replaced by their songs, and a file given twice kept once."""
    songs: dict[Path, None] = {}
    for path in inputs:
        for song in songs_in_folder(path) if path.is_dir() else [path]:
            songs.setdefault(song)
    return list(songs)


def output_dirs(songs: list[Path], output_dir: Path) -> list[Path]:
    """Where each song goes. A song's folder is named after its file, so a
    second song of the same name gets its own output folder: "Song (2)".
    Names that differ only in case are the same folder on Windows and macOS."""
    seen: dict[str, int] = {}
    dirs = []
    for song in songs:
        key = song.stem.casefold()
        seen[key] = seen.get(key, 0) + 1
        dirs.append(output_dir if seen[key] == 1 else output_dir / f"{song.stem} ({seen[key]})")
    return dirs


def _reason(error: BaseException) -> str:
    if isinstance(error, SystemExit):
        text = str(error.code)
    else:
        text = str(error) or type(error).__name__
    return " ".join(text.removeprefix("Error: ").split())


def make_projects(songs: list[Path], output_dir: Path, make_one, progress=None) -> int:
    """Run make_one(song, output_dir, step) for every song and print a
    summary. Returns the exit code: 1 if any song failed."""
    progress = progress or Progress(None)
    results = []
    for number, (song, out) in enumerate(zip(songs, output_dirs(songs, output_dir)), 1):
        print(f"\n[{number}/{len(songs)}] {song.name}", flush=True)
        progress.write("song", number, len(songs), song.name)
        try:
            if not song.is_file():
                raise FileNotFoundError(f"file not found: {song}")
            project = make_one(song, out, lambda text: progress.write("step", text))
        except (Exception, SystemExit) as error:
            if not isinstance(error, (SystemExit, RuntimeError, OSError)):
                traceback.print_exc()  # not one of our own messages: show where
            reason = _reason(error)
            print(f"Failed: {song.name}: {reason}", file=sys.stderr, flush=True)
            progress.write("failed", number, song.name, reason)
            results.append((song, None, reason))
        else:
            progress.write("done", number, project)
            results.append((song, project, ""))

    failed = [r for r in results if r[1] is None]
    print(f"\n{len(results) - len(failed)} of {len(results)} songs worked.")
    for song, project, reason in results:
        print(f"  ok      {song.name}  ->  {project}" if project else f"  FAILED  {song.name}: {reason}")
    return 1 if failed else 0


# ---------------------------------------------------------------------------
# --job DIR: a run started by a script
# ---------------------------------------------------------------------------
# Both files are UTF-8, one record per line, fields separated by tabs, so song
# paths never go through a command line. In a field, a backslash, tab, newline
# or carriage return is written \\ \t \n \r.

_ESCAPES = {"\\": "\\\\", "\t": "\\t", "\n": "\\n", "\r": "\\r"}


def join_fields(fields) -> str:
    return "\t".join("".join(_ESCAPES.get(c, c) for c in str(f)) for f in fields)


def split_fields(line: str) -> list[str]:
    back = {"\\": "\\", "t": "\t", "n": "\n", "r": "\r"}
    fields = []
    for raw in line.split("\t"):
        out, chars = [], iter(raw)
        for c in chars:
            if c == "\\":
                c = back.get(next(chars, ""), "")
            out.append(c)
        fields.append("".join(out))
    return fields


class Progress:
    """DIR/progress.txt, added to as the run goes on:

        song    <number> <how many> <file name>
        step    <what it is doing now>
        done    <number> <project file>
        failed  <number> <file name> <reason>
        error   <why the whole run stopped>
        end     <exit code>                      always the last line
    """

    def __init__(self, path: Path | None):
        self.path = path

    def write(self, *fields) -> None:
        if self.path:
            with open(self.path, "a", encoding="utf-8", errors="surrogateescape", newline="\n") as f:
                f.write(join_fields(fields) + "\n")


# What an `option` line can ask for, and the command-line option it is.
JOB_OPTIONS = {"my-part": "--my-part={}", "no-lyrics": "--no-lyrics"}


def read_request(job: Path) -> tuple[list[str], str, list[str]]:
    """DIR/request.txt: an `output <folder>` line, a `song <path>` line each,
    and any `option <name> <value>` lines (JOB_OPTIONS)."""
    songs, output, options = [], "", []
    text = (job / "request.txt").read_bytes().decode("utf-8", errors="surrogateescape")
    for line in text.split("\n"):
        kind, *rest = split_fields(line.removesuffix("\r"))
        if kind == "output" and rest:
            output = rest[0]
        elif kind == "song" and rest:
            songs.append(rest[0])
        elif kind == "option" and rest:
            if rest[0] not in JOB_OPTIONS:
                raise ValueError(f"unknown option in {job / 'request.txt'}: {rest[0]}")
            options.append(JOB_OPTIONS[rest[0]].format(*rest[1:]))
    if not songs or not output:
        raise ValueError(f"no songs or no output folder in {job / 'request.txt'}")
    return songs, output, options


def _log_to(path: Path) -> None:
    """Send everything printed from here on, by child programs too, to path."""
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o644)
    for stream, number in ((sys.stdout, 1), (sys.stderr, 2)):
        if stream is not None:
            stream.flush()
        os.dup2(fd, number)
    os.close(fd)


def run_job(job: Path, run, redirect: bool = True) -> int:
    """Do the run described in DIR. run(argv, progress) is riffkit's own."""
    import usage_notice

    progress = Progress(job / "progress.txt")
    code = 1
    try:
        if redirect:
            _log_to(job / "log.txt")
        songs, output, options = read_request(job)
        if not usage_notice.accepted(usage_notice.config_dir()):
            raise PermissionError("Riffkit's usage notice hasn't been accepted yet")
        code = run(["--output=" + output, *options, *songs], progress)
    except SystemExit as error:
        code = error.code if isinstance(error.code, int) else 1
        if code:
            progress.write("error", _reason(error) if isinstance(error.code, str) else "see the log")
    except Exception as error:
        traceback.print_exc()
        progress.write("error", _reason(error))
    finally:
        progress.write("end", code)
    return code
