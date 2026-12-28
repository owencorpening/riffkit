"""The link between a project and the TV and phone pages.

Each project riffkit makes stores the name of its lyrics file, which sits in
REAPER's web root under songs/. karaoke.html and remote.html ask REAPER for
that value (GET/PROJEXTSTATE/riffkit/lyrics) and so follow the open project.

A project that songs were added to (add_tracks.py) also stores which, as riffkit /
added: for each its lyrics file, where it starts, how long it is and its tracks. The
pages show a song while the project still has one of those tracks, so one that was
undone or deleted goes by itself. It is stored where the song was put: a song that is
moved in REAPER later isn't followed, as REAPER doesn't tell the pages about items.
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
import os
import re
import unicodedata
from pathlib import Path

# Only names like this are ever stored, and the pages refuse anything else, so
# a project from someone else can't point them at another path or address.
LYRICS_FILE_RE = re.compile(r"[A-Za-z0-9-]+\.json")
# The way REAPER 7.45 writes SetProjExtState(0, "riffkit", "lyrics", ...).
_STORED_RE = re.compile(r'^\s*<EXTSTATE\s*$.*?^\s*<RIFFKIT\s*$.*?^\s*LYRICS\s+"?([^"\r\n]*?)"?\s*$', re.M | re.S | re.I)


def lyrics_file_name(project_file: Path) -> str:
    """This project's file in songs/: its title in plain letters, then a code
    from its full path. Two songs with one title get different files, and
    making the same song again gets the same one."""
    path = Path(project_file).resolve()
    plain = unicodedata.normalize("NFKD", path.stem).encode("ascii", "ignore").decode()
    title = re.sub(r"[^A-Za-z0-9]+", "-", plain).strip("-")[:60] or "song"
    code = hashlib.sha256(os.path.normcase(path).encode("utf-8", "surrogateescape")).hexdigest()[:10]
    return f"{title}-{code}.json"


def project_block(lyrics_file: str) -> str:
    """The lines that store lyrics_file in a .RPP."""
    if not LYRICS_FILE_RE.fullmatch(lyrics_file):
        raise ValueError(f"not a lyrics file name: {lyrics_file!r}")
    return f'  <EXTSTATE\n    <RIFFKIT\n      LYRICS "{lyrics_file}"\n    >\n  >'


def stored_lyrics_file(project_file: Path) -> str | None:
    """The name stored in a project, or None (an older project, or not ours)."""
    try:
        text = Path(project_file).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    found = _STORED_RE.search(text)
    return found.group(1) if found and LYRICS_FILE_RE.fullmatch(found.group(1)) else None


@dataclasses.dataclass(frozen=True)
class Added:
    """A song that was added to a project, for the pages."""
    file: str            # its lyrics file in songs/, which its own project names
    at: float            # where it starts in this project, in seconds
    length: float
    tracks: tuple[str, ...]  # the ones to look for: while one is there, so is the song


# "Song-0123456789.json 90.5 201.25 Vocals 2,Lyrics 2". The pages read it the same way.
_ADDED_RE = re.compile(rf"({LYRICS_FILE_RE.pattern}) (\d+(?:\.\d+)?) (\d+(?:\.\d+)?) ([^;\"\r\n]+)")


# REAPER 7.45 loses a line of a project that is longer than 4096 characters or so.
MOST = 4000


def added_songs(value: str) -> list[Added]:
    """The songs in a stored value. What isn't one is left out."""
    found = (_ADDED_RE.fullmatch(entry) for entry in value.split(";"))
    return [Added(m[1], float(m[2]), float(m[3]), tuple(m[4].split(","))) for m in found if m]


def added_value(before: str, existing, song: Added | None) -> str:
    """What to store once song is added to a project with these tracks. Songs
    whose tracks are all gone are dropped, as a new track may take their name. song
    itself is left out when there is no room for it."""
    there = {name.casefold() for name in existing}
    songs = [dataclasses.replace(old, tracks=tuple(t for t in old.tracks if t.casefold() in there))
             for old in added_songs(before)]
    songs = [old for old in songs if old.tracks] + ([song] if song else [])
    number = lambda seconds: f"{seconds:.3f}".rstrip("0").rstrip(".")
    value = ";".join(f"{s.file} {number(s.at)} {number(s.length)} {','.join(s.tracks)}" for s in songs)
    return added_value(before, existing, None) if song and len(value) > MOST else value


def _riffkit_lines(lines: list[str]) -> tuple[int, int, int] | None:
    """Where a project's text has <EXTSTATE and, in it, <RIFFKIT and its ">". The
    last two are -1 when only other scripts have stored something."""
    depth, state, ours = 0, -1, -1
    for i, line in enumerate(lines):
        word = line.strip()
        if word.startswith("<"):
            depth += 1
            if depth == 2 and word.upper() == "<EXTSTATE":
                state = i
            elif depth == 3 and state >= 0 and word.upper() == "<RIFFKIT":
                ours = i
        elif word == ">":
            if depth == 3 and ours >= 0:
                return state, ours, i
            if depth == 2 and state >= 0:
                return state, -1, -1
            depth -= 1
    return None


def stored_added(text: str) -> str:
    """The value a project's text has for the songs added to it, "" without."""
    lines = text.splitlines()
    at = _riffkit_lines(lines)
    for line in lines[at[1] + 1:at[2]] if at else []:
        key, _, value = line.strip().partition(" ")
        if key.upper() == "ADDED":
            return value.strip().strip("\"'`")
    return ""


def store_added(text: str, value: str) -> str:
    """The project's text with this value. No other line changes."""
    newline = "\r\n" if "\r\n" in text else "\n"
    lines = text.splitlines(keepends=True)
    ours = f'      ADDED "{value}"{newline}'
    at = _riffkit_lines(lines)
    if at and at[1] >= 0:
        kept = [line for line in lines[at[1] + 1:at[2]] if line.strip().split(" ")[0].upper() != "ADDED"]
        lines[at[1] + 1:at[2]] = kept + [ours]
    elif at:
        lines[at[0] + 1:at[0] + 1] = [f"    <RIFFKIT{newline}", ours, f"    >{newline}"]
    else:
        end = next(i for i in range(len(lines) - 1, -1, -1) if lines[i].strip() == ">")
        lines[end:end] = [f"  <EXTSTATE{newline}", f"    <RIFFKIT{newline}", ours, f"    >{newline}", f"  >{newline}"]
    return "".join(lines)


def put_on_pages(lyrics_json: Path | None, songs_dir: Path, name: str, title: str, chords=None) -> Path:
    """Write the song's lyrics, with its title and chords, to songs_dir/name.

    lyrics_json None is a song without lyrics. chords are (start, end, name), named as
    they are played now; None keeps the ones the pages have."""
    doc = json.loads(Path(lyrics_json).read_text(encoding="utf-8")) if lyrics_json else {"segments": []}
    if chords is None:
        chords = _on_pages(songs_dir / name).get("chords") or []
    else:
        chords = [{"start": start, "end": end, "name": text} for start, end, text in chords]
    return _swap_in(songs_dir / name, {**doc, "title": title, **({"chords": chords} if chords else {})})


def change_chords(songs_dir: Path, name: str, chords) -> bool:
    """Put these chords in a song the pages already have. False if they don't."""
    doc = _on_pages(songs_dir / name)
    if not doc:
        return False
    _swap_in(songs_dir / name, {**doc, "chords": [{"start": start, "end": end, "name": text} for start, end, text in chords]})
    return True


def _on_pages(path: Path) -> dict:
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return doc if isinstance(doc, dict) else {}


def _swap_in(target: Path, doc: dict) -> Path:
    """Write the file whole, so a page never reads half of one."""
    part = target.with_name(f".{target.name}.{os.getpid()}.part")
    try:
        part.write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(part, target)
    finally:
        part.unlink(missing_ok=True)
    return target
