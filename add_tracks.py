"""Put a song's tracks into a project the user already has.

    riffkit "song.mp3" --add-to "Gig.RPP" --at 1:30

and the REAPER action "Riffkit - add stems to this project". Riffkit makes the
song's own project first, as always, and then its tracks are copied from there:
stems, MIDI, lyrics, chords, the click and the original mix, with their mutes and
pitch shift. A song that has a project already can be added without splitting it
again.

Tracks are only ever added, after the last one. No existing track, tempo, marker or
region changes, so the song's sections, its grid and the count-in stay behind. The
project also stores where the song is, for the TV and phone pages (song_pages.py).

The command writes into the saved .RPP. The action can't, as REAPER has the project
open: `riffkit --tracks DIR` gives it the text of each track, and REAPER adds them.
"""

from __future__ import annotations

import os
import re
import sys
from datetime import datetime
from pathlib import Path

import reaper_project
import song_pages

# The tracks Riffkit makes, as "Guitar 2" or "Bass MIDI". Others in the song's
# project are the user's own.
_KINDS = [name for name, _ in reaper_project.STEM_TRACKS]
_OURS = re.compile(rf"({'|'.join([*_KINDS, 'Lyrics', 'Chords', 'Original', 'Click'])})(?: \d+)?( MIDI)?")
# The phone remote takes a track named exactly "Click" to mean that REAPER's
# metronome is set up as a count-in, which only a project of Riffkit's own has.
_FIRST_NUMBER = {"Click": 2}
_FILE = re.compile(r"^(\s*FILE )(?:([\"'`])(.*?)\2|(\S+))(.*)$")
_START = re.compile(r"(?:(\d+):)?(\d+(?:\.\d+)?)")


NOT_SHOWN = "it has no lyrics or chords there. Run Riffkit on the song again to get them"


class AddError(Exception):
    """Something the user has to fix; no project was changed."""


def position(text: str):
    """--at: "start", "cursor", or a time in seconds from "90" or "1:30"."""
    text = text.strip().lower()
    if text in ("start", "cursor"):
        return 0.0 if text == "start" else text
    m = _START.fullmatch(text)
    if not m or (m[1] and float(m[2]) >= 60):
        raise ValueError(f"'{text}' isn't a place in the project: use start, cursor, or a time such as 1:30")
    return int(m[1] or 0) * 60 + float(m[2])


def show_time(seconds: float) -> str:
    whole = round(seconds, 2)
    return f"{int(whole // 60)}:{whole % 60:05.2f}"


# --- names ---

def free_names(names: list[str], existing) -> list[str]:
    """What to call the new tracks: "Vocals", or "Vocals 2" when the project has
    Vocals. That is the pattern the phone remote finds its mute buttons by, and it
    ignores case, so "vocals" counts too. "Bass MIDI" keeps the number of its Bass."""
    taken = {" ".join(name.split()).casefold() for name in existing}
    given: dict[str, str] = {}
    for name in names:
        midi = name.endswith(" MIDI")
        if midi and name in given:
            continue
        stem = name.removesuffix(" MIDI")
        kind = re.sub(r" \d+$", "", stem)
        # A stem and its MIDI get their number together.
        pair = [stem, f"{stem} MIDI"] if f"{stem} MIDI" in names else [stem]
        number = _FIRST_NUMBER.get(kind, 1)
        while True:
            new = kind if number == 1 else f"{kind} {number}"
            if not any((new + old[len(stem):]).casefold() in taken for old in pair):
                break
            number += 1
        for old in pair:
            given[old] = new + old[len(stem):]
            taken.add(given[old].casefold())
    return [given[name] for name in names]


# --- the text of the tracks ---

def _read(project: Path) -> str:
    with open(project, encoding="utf-8", errors="surrogateescape", newline="") as f:
        text = f.read()
    if not text.lstrip("\ufeff").startswith("<REAPER_PROJECT"):
        raise AddError(f"{project} isn't a REAPER project")
    return text


def _file_line(line: str, folder: Path, target: Path | None) -> str:
    """A FILE line of the song's project, for a project in target. None: the
    whole path, for a project that is open and may not be saved."""
    m = _FILE.match(line)
    if not m:
        return line
    path = os.path.normpath(folder / (m[3] if m[2] else m[4]))
    if target is not None:
        try:
            path = os.path.relpath(path, target)
        except ValueError:  # Windows: another drive
            pass
    return m[1] + reaper_project._quote_path(Path(path).as_posix()) + m[5]


def _track(block: list[str], name: str, at: float, folder: Path, target: Path | None) -> str:
    """One track of the song's project, under a new name and with its items moved
    to at. From a project REAPER saved, effects, sends, folders and envelopes stay
    behind: they can point at other tracks there."""
    out = ["  <TRACK " + reaper_project._guid(),
           f'    NAME "{reaper_project._escape(name)}"',
           "    BEAT 0",  # stay at these times when the project's tempo changes
           "    TRACKID " + reaper_project._guid()]
    depth, item = 0, False
    for line in block[1:-1]:
        word = line.strip()
        key = word.split(" ")[0]
        if word.startswith("<"):
            depth += 1
            item = item or (depth == 1 and key == "<ITEM")
        if not item:
            if depth == 0 and key in ("MUTESOLO", "VOLPAN"):
                # Its own mute, but not its solo: that would silence the user's tracks.
                out.append(f"    MUTESOLO {word.split()[1]} 0 0" if key == "MUTESOLO" else line)
        elif key == "POSITION" and depth == 1:
            out.append(f"      POSITION {float(word.split()[1]) + at:.6f}")
        elif key in ("GUID", "IGUID"):
            out.append(f"      {key} {reaper_project._guid()}")
        elif key not in ("GROUP", "POOLEDEVTS", "IID", "BEAT"):  # shared with other items, or set above
            out.append(_file_line(line, folder, target))
        if word == ">":
            depth -= 1
            item = item and depth > 0
    return "\n".join([*out, "  >"])


def song_tracks(song: Path, existing, at: float, target: Path | None = None) -> list[tuple[str, str]]:
    """(name, text) of each track to add, from the song's own project."""
    import chords_edit

    lines = _read(song).splitlines()
    ours = [(a, b, name) for a, b, name in chords_edit._tracks(lines) if _OURS.fullmatch(name)]
    if not ours:
        raise AddError(f"{song} has no tracks made by Riffkit")
    names = free_names([name for *_, name in ours], existing)
    return [(new, _track(lines[a:b + 1], new, at, song.parent.resolve(), target))
            for (a, b, _), new in zip(ours, names)]


def song_length(song: Path) -> float:
    """Where the last item of the song's own project ends, on the tracks Riffkit made."""
    import chords_edit

    lines, end, start = _read(song).splitlines(), 0.0, 0.0
    for a, b, name in chords_edit._tracks(lines):
        for word in (line.split() for line in lines[a:b] if _OURS.fullmatch(name)):
            if word[:1] == ["POSITION"]:
                start = float(word[1])
            elif word[:1] == ["LENGTH"]:
                end = max(end, start + float(word[1]))
    return end


def for_pages(song: Path, tracks: list[tuple[str, str]], at: float) -> song_pages.Added | None:
    """What the TV and phone pages need to show the added song. None: it has nothing
    to show, or an older Riffkit made it, which didn't store its lyrics file."""
    file = song_pages.stored_lyrics_file(song)
    names = [name for name, _ in tracks]
    # What the pages show, and a stem: they look for these to see that the song is still there.
    looked_for = dict.fromkeys([names[0], *(n for n in names if n.startswith(("Lyrics", "Chords")))])
    return song_pages.Added(file, round(at, 3), round(song_length(song), 3), tuple(looked_for)) if file else None


def project_text(text: str, tracks: list[tuple[str, str]]) -> str:
    """The user's .RPP text with these tracks after its last one. Every line that
    was there stays as it is."""
    import chords_edit

    newline = "\r\n" if "\r\n" in text else "\n"
    lines = text.splitlines(keepends=True)
    there = chords_edit._tracks(lines)
    end = next((i for i in range(len(lines) - 1, 0, -1) if lines[i].strip() == ">"), None)
    if end is None:
        raise AddError("the project file is cut short: its last line is missing")
    at = there[-1][1] + 1 if there else end
    block = [line + newline for _, track in tracks for line in track.split("\n")]
    return "".join(lines[:at] + block + lines[at:])


# --- the command ---

def add(song: Path, target: Path, at, out=print) -> list[str]:
    """Add the song's tracks to a saved project; returns their names."""
    import chords_edit

    text = _read(target)
    if at == "cursor":
        found = re.search(r"^  CURSOR (\S+)", text, re.M)
        at = max(0.0, float(found[1])) if found else 0.0
    existing = [name for *_, name in chords_edit._tracks(text.splitlines())]
    tracks = song_tracks(song, existing, at, target.parent.resolve())
    shown = for_pages(song, tracks, at)
    new = project_text(text, tracks)
    before = song_pages.stored_added(text)
    value = song_pages.added_value(before, existing, shown)
    if shown and shown not in song_pages.added_songs(value):
        said = "this project has too many added songs for them to show this one"
    else:
        said = "they show this song while it plays" if shown else NOT_SHOWN
    if value != before:
        new = song_pages.store_added(new, value)
    copy = target.with_name(f"{target.name}.{datetime.now():%Y%m%d-%H%M%S}.bak")
    chords_edit._write_project(copy, text)
    chords_edit._write_project(target, new)
    names = [name for name, _ in tracks]
    out(f"""
Added to {target.name} at {show_time(at)}: {', '.join(names)}
  Your own tracks, tempo and markers are unchanged.
  TV and phone pages: {said}
  The song's files: {song.parent}  (keep them: the project plays them from there)
  The project as it was: {copy}
  If it's open in REAPER, close it without saving and open it again to see the new
  tracks. Saving it there first undoes this.""")
    return names


def existing_song(path: Path) -> Path | None:
    """The project of a song Riffkit has done already, from its folder or its .RPP."""
    if path.is_dir():
        import song_tuning

        try:
            return song_tuning.find_project(path)
        except RuntimeError as error:
            raise AddError(str(error)) from None
    return path if path.suffix.lower() == ".rpp" else None


def check_target(target: Path, song: Path) -> None:
    """Before any work: the project is there, and isn't the song's own, which
    Riffkit writes anew."""
    if not target.is_file():
        raise AddError(f"project not found: {target}. Save it in REAPER first")
    _read(target)
    if song.exists() and song.samefile(target):
        raise AddError(f"{target} is this song's own project, so its tracks are there already")


# --- for the action ---

def give_tracks(job: Path) -> int:
    """`riffkit --tracks DIR`. DIR/add.txt has a `project <song's .RPP>` line, an
    `at <seconds>` line and a `name <track>` line for each track the open project has.
    `added <value>` is what the project has stored for the pages. DIR/tracks.txt gets a
    `track <name> <text>` line for each one to add, and DIR/added.txt what to store now:
    a file of its own, as an older action takes every line of tracks.txt for a track.
    What goes wrong is printed, for the action to show. Fields are as in riffkit_batch.py."""
    from riffkit_batch import join_fields, split_fields

    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    try:
        song, at, existing, before = "", 0.0, [], ""
        text = (job / "add.txt").read_bytes().decode("utf-8", errors="surrogateescape")
        for line in text.split("\n"):
            kind, *rest = split_fields(line)
            if kind == "project" and rest:
                song = rest[0]
            elif kind == "at" and rest:
                at = float(rest[0])
            elif kind == "name" and rest:
                existing.append(rest[0])
            elif kind == "added" and rest:
                before = rest[0]
        tracks = song_tracks(Path(song), existing, at)
        (job / "tracks.txt").write_bytes("".join(
            join_fields(["track", name, track]) + "\n" for name, track in tracks
        ).encode("utf-8", errors="surrogateescape"))
        value = song_pages.added_value(before, existing, for_pages(Path(song), tracks, at))
        (job / "added.txt").write_text(value, encoding="utf-8")
    except (AddError, OSError, ValueError) as error:
        print(error)
        return 1
    return 0
