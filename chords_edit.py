"""
riffkit edit-chords: correct the chords Riffkit heard

    riffkit edit-chords "<song folder>"            write chords_edit.txt
    riffkit edit-chords "<song folder>" --apply    use the corrected file

chords_edit.txt has one chord per row, "[mm:ss.xx] name", and each lasts until
the next. Change a name or a time, delete a row, or add one. --apply writes
the result to chords.json, to the Chords track of the song's project, and to
its copy in REAPER's web root, which karaoke.html and remote.html read. The
steps are those of edit-lyrics (lyrics_edit.py). Stdlib only.

Names in the file are as recorded, like those in chords.json. The project and
the pages show them moved along with its pitch shift.
"""

from __future__ import annotations

import argparse
import difflib
import os
import re
import sys
from pathlib import Path

import chords
from chords import NONE, Chord

EDIT_NAME = "chords_edit.txt"
SAME = 0.002  # seconds: an item REAPER saved again is still the same item
HEADER = """\
# Fix the name or the time of a chord, then save this file.
# Each line is [minutes:seconds] chord, and lasts until the next one.
# Names are as recorded, such as F#m, Bb, C/E or Gsus4. N is no chord.
# Delete a line to remove it; add one with its own time. # lines are ignored.
"""
_ROW_RE = re.compile(r"\[(\d+):([0-5]?\d(?:\.\d{1,3})?)\]\s*(.*)")

# What can follow the root. Stricter than what chords.transposed() can move,
# so that Fm# and Gsuss4 are caught here.
_NUMBER = r"(?:2|4|5|6|69|7|9|11|13)"
_KIND_RE = re.compile(
    rf"(?:maj|min|dim|aug|[mM+\-°øΔ])?(?:[mM]aj7|M7)?{_NUMBER}?(?:sus(?:2|4|24)?)?(?:add(?:2|4|6|9|11|13))?(?:alt)?"
    r"(?:[#b+\-](?:5|9|11|13)|\((?:(?:[#b]|add)?(?:2|4|5|6|7|9|11|13)|maj7|sus[24])\))*")
_USUAL = ("", "m", "7", "m7", "maj7", "sus4", "sus2", "dim", "dim7", "aug", "add9", "m7b5", "7sus4", "maj9", "9", "m9", "6",
          "m6", "5")
_NAME_RE = re.compile(r"([A-G])([#b]?)([^/]*)(?:/([A-G][#b]?))?")


class EditError(Exception):
    """Something the user has to fix; nothing was written."""


# --- names ---

def chord_name(text: str) -> str | None:
    """The name as Riffkit writes it, or None if it isn't a chord."""
    text = "".join(text.split()).replace("♯", "#").replace("♭", "b")
    if text.upper() in ("N", "NC", "N.C.", "N.C"):
        return NONE
    m = _NAME_RE.fullmatch(text)
    return text if m and _KIND_RE.fullmatch(m[3]) else None


def likely(text: str) -> str | None:
    """The chord a mistyped name was probably meant to be."""
    text = "".join(text.split()).replace("♯", "#").replace("♭", "b")
    m = re.fullmatch(r"([A-Ga-g])([#bB]?)([^/]*)(?:/([A-Ga-g][#b]?))?", text)
    if not m:
        return None
    root, mark, kind, bass = m[1].upper(), m[2].lower(), m[3], m[4]
    if not mark and kind[-1:] in ("#", "b"):  # Fm# for F#m
        mark, kind = kind[-1], kind[:-1]
    if not _KIND_RE.fullmatch(kind):
        near = difflib.get_close_matches(kind.lower(), _USUAL, n=1, cutoff=0.6)
        if not near:
            return None
        kind = near[0]
    return chord_name(root + mark + kind + (f"/{bass[0].upper()}{bass[1:]}" if bass else ""))


# --- the text file ---

def _cs(seconds: float) -> int:
    """Hundredths of a second, the precision of chords.json and the edit file."""
    return round(seconds * 100)


def _time(cs: int) -> str:
    return f"[{cs // 6000:02d}:{cs // 100 % 60:02d}.{cs % 100:02d}]"


def without_gaps(found: list[Chord]) -> list[Chord]:
    """In hundredths of a second, and with an N where a file made by hand has
    nothing between two chords, as a row in the edit file lasts until the next."""
    out: list[Chord] = []
    for start, end, name in found:
        start, end = _cs(start) / 100, _cs(end) / 100
        if out and out[-1].end < start:
            out.append(Chord(out[-1].end, start, NONE))
        if start < end:
            out.append(Chord(start, end, name))
    return out


def to_edit_text(found: list[Chord]) -> str:
    return HEADER + "\n" + "".join(f"{_time(_cs(c.start))} {c.name}\n" for c in without_gaps(found))


def parse_edit_text(text: str, end: float, known=()) -> list[Chord]:
    """The chords, by time; the last one lasts until end. Every row that can't
    be read is named by its number, and then there is no result. known: names
    that are in chords.json already, and so are fine."""
    rows: dict[int, tuple[int, str]] = {}
    wrong = []
    for number, raw in enumerate(text.lstrip("\ufeff").splitlines(), start=1):
        raw = raw.strip()
        if not raw or raw.startswith("#"):
            continue
        m = _ROW_RE.fullmatch(raw)
        if not m:
            wrong.append(f"line {number} needs a time like [01:23.45] in front: {raw}")
            continue
        at, typed = _cs(int(m[1]) * 60 + float(m[2])), m[3]
        name = typed if typed in known else chord_name(typed)
        if not typed:
            wrong.append(f"line {number} needs a chord after the time, or N for no chord: {raw}")
        elif name is None:
            guess = likely(typed)
            wrong.append(f"line {number}: {typed} isn't a chord name Riffkit knows"
                         + (f". Did you mean {guess}?" if guess else ", such as F#m, Bb, C/E or Gsus4"))
        elif at >= _cs(end):
            wrong.append(f"line {number} is after the end of the song, {_time(_cs(end))}: {raw}")
        elif at in rows:
            wrong.append(f"line {number} has the same time as line {rows[at][0]}: {raw}")
        else:
            rows[at] = (number, name)
    if wrong:
        raise EditError("\n  ".join(wrong))
    if not rows:
        raise EditError("there are no chords in it")
    starts = sorted(rows)
    return [Chord(a / 100, b / 100, rows[a][1]) for a, b in zip(starts, [*starts[1:], _cs(end)])]


# --- the project ---

def _tracks(lines: list[str]) -> list[tuple[int, int, str]]:
    """(first line, last line, name) of each track in a .RPP."""
    found, depth, start, name = [], 0, None, ""
    for i, line in enumerate(lines):
        word = line.strip()
        if word.startswith("<"):
            depth += 1
            if word.startswith("<TRACK") and start is None:
                start, name, inside = i, "", depth
        elif start is not None and depth == inside and word.startswith("NAME ") and not name:
            name = word[5:].strip().strip("\"'`")
        elif word == ">":
            if start is not None and depth == inside:
                found.append((start, i, name))
                start = None
            depth -= 1
    return found


def _text_items(lines: list[str], first: int, last: int) -> list[tuple[int, int, Chord]]:
    """(first line, last line, what it says) of each text item on a track.
    Items that play something are left out."""
    found, depth, start = [], 0, None
    at = length = 0.0
    text: list[str] = []
    source = False
    for i in range(first + 1, last):
        word = lines[i].strip()
        if word.startswith("<"):
            depth += 1
            if depth == 1 and word.startswith("<ITEM"):
                start, at, length, text, source = i, 0.0, 0.0, [], False
            source = source or word.startswith("<SOURCE")
        elif word == ">":
            if depth == 1 and start is not None:
                if text and not source:
                    found.append((start, i, Chord(at, at + length, " ".join(" ".join(text).split()))))
                start = None
            depth -= 1
        elif start is not None and depth == 1 and word.startswith(("POSITION ", "LENGTH ")):
            value = float(word.split()[1])
            at, length = (value, length) if word.startswith("POSITION") else (at, value)
        elif start is not None and word.startswith("|"):
            text.append(word[1:])
    return found


def _same(a: Chord, b: Chord) -> bool:
    return a.name == b.name and abs(a.start - b.start) <= SAME and abs(a.end - b.end) <= SAME


def project_text(text: str, wanted: list[Chord]) -> str:
    """The .RPP text with these chords, named as they are played, on its Chords
    track. An item that is right already stays as it is, with its colour, and
    every line outside the track's chords stays too. A project without the
    track gets one, under the lyrics or else the vocals."""
    import reaper_project

    newline = "\r\n" if "\r\n" in text else "\n"
    wanted = [c for c in wanted if c.name != NONE]
    lines = text.splitlines(keepends=True)
    tracks = _tracks(lines)
    chord_track = next(((a, b) for a, b, name in tracks if name == "Chords"), None)
    if chord_track is None and not wanted:
        return text
    block = [line + newline for line in reaper_project._chords_track_block(wanted).split("\n")]
    if chord_track is None:
        under = [b + 1 for name in ("Lyrics", "Vocals") for _, b, track in tracks if track == name]
        at = under[0] if under else tracks[0][0] if tracks else None
        if at is None:
            raise EditError("the project has no tracks")
        return "".join(lines[:at] + block + lines[at:])
    first, last = chord_track
    there = _text_items(lines, first, last)
    keep, missing, taken = set(), [], set()
    for c in wanted:
        k = next((k for k, (_, _, item) in enumerate(there) if k not in taken and _same(item, c)), None)
        if k is None:
            missing.append(c)
        else:
            taken.add(k)
            keep.add(there[k][0])
    # Each new item goes before the first later one, so that the track stays in time order.
    before: dict[int, list[str]] = {}
    for a, b, item in _text_items(block, 0, len(block) - 1):
        if any(_same(item, c) for c in missing):
            at = next((first for first, _, other in there if first in keep and other.start > item.start), last)
            before.setdefault(at, []).extend(block[a:b + 1])
    drop = {i for a, b, _ in there if a not in keep for i in range(a, b + 1)}
    out = []
    for i, line in enumerate(lines):
        out += before.get(i, [])
        if i not in drop:
            out.append(line)
    return "".join(out)


def _projects(folder: Path) -> list[Path]:
    """The song's projects, the one named after its folder last."""
    return sorted((p for p in folder.iterdir() if p.is_file() and p.suffix.lower() == ".rpp"),
                  key=lambda p: (p.stem == folder.name, p.name))


def _read_project(project: Path) -> str:
    with open(project, encoding="utf-8", errors="surrogateescape", newline="") as f:
        return f.read()


def _write_project(project: Path, text: str) -> None:
    part = project.with_name(f"{project.name}.{os.getpid()}.part")
    try:
        with open(part, "w", encoding="utf-8", errors="surrogateescape", newline="") as f:
            f.write(text)
        part.replace(project)
    finally:
        part.unlink(missing_ok=True)


# --- the command ---

def _song(path: Path) -> tuple[Path, list[Chord]]:
    """chords.json for a song's folder or a file in it, and what it says."""
    path = path.expanduser().resolve()
    folder = path if path.is_dir() else path.parent
    chords_json = folder / chords.FILE_NAME
    if not chords_json.is_file():
        raise EditError(f"no {chords.FILE_NAME} in {folder}. Give the song's folder, the one with its .RPP. "
                        "If it is, run Riffkit on the song again to find its chords")
    try:
        found = chords.read(chords_json)
    except chords.ReadError as error:
        raise EditError(str(error)) from None
    if not found:
        raise EditError(f"{chords_json} has no chords in it. Delete it and run Riffkit on the song again to find them")
    return chords_json, found


def write_edit_file(path: Path, out=print) -> Path:
    chords_json, found = _song(path)
    edit_file = chords_json.with_name(EDIT_NAME)
    text = to_edit_text(found)
    if edit_file.exists() and edit_file.read_text(encoding="utf-8-sig", errors="replace") != text:
        out(f"Kept {edit_file}: it differs from the current chords.\n"
            "Add --apply to use it, or delete it to start again from the current chords.")
        return edit_file
    edit_file.write_text(text, encoding="utf-8")
    out(f"Wrote {edit_file}\n"
        "Fix the names or times in any text editor and save. Then run the same command with --apply.")
    return edit_file


def _new_projects(folder: Path, new: list[Chord], out) -> list[tuple[Path, str, str, float]]:
    """(project, its text now, its text with these chords, its pitch shift).
    Nothing is written here. Of several projects, those without a Chords track
    are left alone."""
    import song_tuning

    projects = [(p, _read_project(p)) for p in _projects(folder)]
    if len(projects) > 1:
        projects = [(p, text) for p, text in projects if any(name == "Chords" for *_, name in _tracks(text.splitlines()))]
        if not projects:
            out("Projects: several in this folder, and none has a Chords track, so they were left alone.")
    found = []
    for project, text in projects:
        pitch = song_tuning._project_shift(text, folder)
        found.append((project, text, project_text(text, _as_played(new, pitch)), pitch))
    return found


def _as_played(found: list[Chord], pitch: float) -> list[Chord]:
    import reaper_project

    return [Chord(*c) for c in reaper_project.chords_at(found, pitch)]


def _others(text: str, known: list[Chord]) -> int:
    """How many chords on the Chords track are none of these: renamed or added in REAPER."""
    lines = text.splitlines()
    return sum(not any(_same(item, c) for c in known) for a, b, name in _tracks(lines) if name == "Chords"
               for _, _, item in _text_items(lines, a, b))


def apply_edit_file(path: Path, web_root: Path, out=print) -> None:
    import song_pages
    from datetime import datetime

    chords_json, found = _song(path)
    folder = chords_json.parent
    edit_file = chords_json.with_name(EDIT_NAME)
    if not edit_file.exists():
        raise EditError(f"no {EDIT_NAME} yet. Run the command without --apply first")
    old = without_gaps(found)
    try:
        new = parse_edit_text(edit_file.read_text(encoding="utf-8"), old[-1].end, {c.name for c in old})
    except UnicodeDecodeError:
        raise EditError(f"{edit_file} isn't UTF-8 text. Save it as UTF-8") from None
    except EditError as error:
        raise EditError(f"{edit_file}:\n  {error}\nNothing was changed") from None
    projects = _new_projects(folder, new, out)

    rows = {(_cs(c.start), c.name) for c in old}
    changed = sum((_cs(c.start), c.name) not in rows for c in new)
    if new != old:
        chords.write(chords_json, new, corrected=True)
        edit_file.write_text(to_edit_text(new), encoding="utf-8")
    out(f"{changed} chord(s) changed or added; {len(new)} rows now (was {len(old)}): {chords_json}")

    for project, before, after, pitch in projects:
        if after == before:
            out(f"Project: already has these chords: {project}")
            continue
        others = _others(before, _as_played(old, pitch) + _as_played(new, pitch))
        if others:
            copy = project.with_name(f"{project.name}.{datetime.now():%Y%m%d-%H%M%S}.bak")
            _write_project(copy, before)
            out(f"Project: {others} chord(s) on its Chords track weren't in {chords.FILE_NAME}, and were replaced. "
                f"The project as it was: {copy}")
        _write_project(project, after)
        out(f"Project: Chords track updated: {project}\n"
            "  If it's open in REAPER, close and reopen it to see this. Saving it there first undoes it; "
            "then run --apply again.")

    songs_dir = web_root / "songs"
    shown = {}
    for project, _, _, pitch in projects:
        name = song_pages.stored_lyrics_file(project)
        if name:
            shown[name] = _as_played(new, pitch)
    if not songs_dir.is_dir():
        out(f"Not on the TV page yet: {songs_dir} doesn't exist. Run riffkit setup-reaper, then --apply again.")
    elif any([song_pages.change_chords(songs_dir, name, found) for name, found in shown.items()]):
        out("TV and phone pages updated. Reload them if they are open.")
    else:
        out("Not on the TV page yet: run Riffkit on the song again to put it there. It keeps these chords.")


def main(argv=None) -> int:
    import riffkit_setup

    ap = argparse.ArgumentParser(
        prog="riffkit edit-chords",
        description="Fix wrong chords or their times: writes the chords to a text file to correct, then --apply "
                    "puts them in the project and on the TV and phone pages. Close the project in REAPER first.")
    ap.add_argument("song", type=Path, help="the song's folder (the one with its .RPP and chords.json)")
    ap.add_argument("--apply", action="store_true", help=f"use the corrected {EDIT_NAME}")
    ap.add_argument("--web-root", type=Path, help="REAPER's web root, if not the usual place "
                                                  "(as for setup-reaper)")
    args = ap.parse_args(argv)
    try:
        if args.apply:
            apply_edit_file(args.song, args.web_root or riffkit_setup.web_root_in_use())
        else:
            write_edit_file(args.song)
    except (EditError, OSError) as err:
        print(f"Error: {err}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
