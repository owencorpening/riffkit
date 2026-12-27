"""How far a song is from A=440, and shifting its project to match.

`measure()` hears the distance to the nearest semitone and nothing more. A
song played a half step down sounds exactly like the same song in another key
at A=440, so what the guitar was tuned to can't be known from the sound.

The shift is REAPER's own pitch setting on each item (`riffkit --shift-pitch`,
or `riffkit shift-pitch <song folder>` later), so the stems are never changed.
"""

from __future__ import annotations

import argparse
import math
import re
import sys
from dataclasses import dataclass
from pathlib import Path

import song_key

A440 = "a440"
MAX_SHIFT = 12.0          # semitones
IN_TUNE_CENTS = 5.0       # nearer than this, there's nothing worth shifting
HALFWAY_CENTS = 45.0      # past this, sharp and flat are nearly the same answer

SAMPLE_RATE = 11025
FRAME = 8192              # 0.74 s
HOP = 4096
BLOCK_FRAMES = 14         # about 5 s: each block gives its own answer
LOW_HZ, HIGH_HZ = 80.0, 1200.0
MIN_BLOCKS = 3
MIN_NOTES = 3             # one drum can ring at one pitch; music has several
MIN_FOCUS = 0.35          # 0: notes fall anywhere between semitones, 1: all agree
SURE_FOCUS = 0.6
MAX_SPREAD, SURE_SPREAD = 12.0, 5.0  # cents


@dataclass
class Tuning:
    cents: float | None    # above (+) or below (-) the nearest semitone; None: can't tell
    sure: bool = False
    why: str = ""          # when it can't tell

    @property
    def correction(self) -> float:
        """Semitones to shift by to land on A=440."""
        return 0.0 if self.cents is None else round(-self.cents / 100, 2)


def _peaks(spectrum, np):
    """(Hz, amplitude) of the clear peaks in one frame's spectrum."""
    hz = SAMPLE_RATE / FRAME
    lo, hi = int(LOW_HZ / hz), int(HIGH_HZ / hz)
    s = spectrum
    k = np.arange(lo, hi)
    # A steady note stands far above what is around it; noise doesn't.
    floor = np.array([np.median(s[max(0, i - 40):i + 41]) for i in range(lo, hi, 20)])
    floor = np.repeat(floor, 20)[: len(k)]
    top = s[lo:hi].max(initial=0.0)
    good = (s[k] > s[k - 1]) & (s[k] >= s[k + 1]) & (s[k] > 8 * floor) & (s[k] > 0.05 * top)
    k = k[good]
    if not len(k):
        return k.astype(float), k.astype(float)
    a, b, c = (np.log(np.maximum(s[k + d], 1e-12)) for d in (-1, 0, 1))
    bend = a - 2 * b + c
    offset = np.where(bend < 0, 0.5 * (a - c) / np.where(bend < 0, bend, -1), 0.0)
    return (k + offset) * hz, s[k]


def measure_samples(samples) -> Tuning:
    """samples: mono, at SAMPLE_RATE."""
    return listen(samples)[0]


def listen(samples) -> tuple[Tuning, list]:
    """The tuning, and the notes it was measured from: each steady stretch's
    time in seconds, and its notes in semitones from A=440 with their weights."""
    import numpy as np

    samples = np.asarray(samples, dtype=np.float64)
    loudest = float(np.abs(samples).max(initial=0.0))
    if loudest < 1e-4:
        return Tuning(None, why="there is no sound to measure"), []
    window = np.hanning(FRAME)
    levels = []
    vectors = []
    notes = []
    for start in range(0, len(samples) - FRAME + 1, HOP):
        frame = samples[start:start + FRAME]
        level = float(np.sqrt(np.mean(frame ** 2)))
        levels.append(level)
        freqs, amps = _peaks(np.abs(np.fft.rfft(frame * window)), np)
        semitones = 12 * np.log2(np.maximum(freqs, 1.0) / 440.0)
        # Where each note sits between two semitones, as an angle, so that 49
        # cents sharp and 49 cents flat come out as neighbours. Square roots
        # keep one loud note from deciding alone.
        weight = np.sqrt(amps)
        notes.append((semitones, weight))
        vectors.append((complex((weight * np.exp(2j * np.pi * semitones)).sum()), float(weight.sum())))
    if not levels:
        return Tuning(None, why="it is too short to measure"), []
    quiet = 0.05 * max(levels)
    blocks, total, heard = [], 0j, 0.0
    for i in range(0, len(vectors), BLOCK_FRAMES):
        part = [v for v, level in zip(vectors[i:i + BLOCK_FRAMES], levels[i:i + BLOCK_FRAMES]) if level > quiet and v[1] > 0]
        if len(part) < 3:
            continue
        v, w = sum(p[0] for p in part), sum(p[1] for p in part)
        blocks.append(v / w)
        total += v
        heard += w
    if len(blocks) < MIN_BLOCKS:
        return Tuning(None, why="there are too few steady notes in it"), []
    focus = abs(total) / heard
    middle = total / abs(total) if total else 1
    away = np.abs(np.angle(np.array(blocks) / middle)) * 100 / (2 * np.pi)
    spread = float(np.median(away))
    if focus < MIN_FOCUS or spread > MAX_SPREAD:
        return Tuning(None, why="its notes don't agree on one tuning"), []
    cents = float(np.angle(total) * 100 / (2 * np.pi))
    names = np.round(np.concatenate([n[0] for n in notes]) - cents / 100).astype(int) % 12
    shares = np.bincount(names, np.concatenate([n[1] for n in notes]), minlength=12)
    if (shares > 0.05 * shares.sum()).sum() < MIN_NOTES:
        return Tuning(None, why="there are too few different notes in it"), []
    heard_notes = [(i * HOP / SAMPLE_RATE, *n) for i, (n, level) in enumerate(zip(notes, levels)) if level > quiet]
    return Tuning(cents, sure=focus >= SURE_FOCUS and spread <= SURE_SPREAD), heard_notes


def _is_recording(path: Path) -> bool:
    """A take the user recorded in REAPER (02-Guitar-261224_1010.wav), not a stem."""
    return re.search(r"\d{6}_\d{4}", path.stem) is not None


def song_stems(stems_dir: Path) -> dict[str, Path]:
    import reaper_project

    return {name: path for name, path in reaper_project.match_stem_files(stems_dir).items()
            if not _is_recording(path)}


def measure(stems_dir: Path, original: Path | None = None) -> Tuning:
    return hear(stems_dir, original)[0]


def hear(stems_dir: Path, original: Path | None = None) -> tuple[Tuning, song_key.Guess]:
    """The tuning and the key, from the stems in stems_dir without the drums
    and the vocals. With no other stem, from the original mix."""
    tuning, notes = _hear(stems_dir, original)
    if tuning.cents is None:
        return tuning, song_key.Guess(None, why=tuning.why)
    return tuning, song_key.guess(notes, tuning.cents)


def _hear(stems_dir: Path, original: Path | None) -> tuple[Tuning, list]:
    try:
        mix = without_drums_and_vocals(stems_dir, original)
    except Exception as error:  # nothing here is worth stopping a run for
        return Tuning(None, why=" ".join(str(error).split()) or "the audio couldn't be read"), []
    if mix is None:
        return Tuning(None, why="there are only drums and vocals"), []
    return listen(mix)


def without_drums_and_vocals(stems_dir: Path, original: Path | None):
    """The other stems together, mono, at SAMPLE_RATE. With no other stem, the
    original mix; None without that too."""
    import setlist_split

    files = [path for name, path in song_stems(stems_dir).items()
             if name.split(" ")[0] not in ("Drums", "Vocals")]
    if not files and original is not None:
        files = [original]
    mix = None
    for path in files:
        samples = setlist_split.load_mono_audio(path, SAMPLE_RATE)
        if mix is None:
            mix = samples.copy()
        else:
            if len(samples) > len(mix):
                mix, samples = samples.copy(), mix
            mix[:len(samples)] += samples
    return mix


# --- in words ---

def describe(tuning: Tuning) -> str:
    if tuning.cents is None:
        return f"Tuning: can't tell how far this recording is from A=440 ({tuning.why})."
    cents = round(tuning.cents)
    sure = "fairly sure" if tuning.sure else "not very sure"
    if abs(cents) <= IN_TUNE_CENTS:
        return f"Tuning: this recording is at A=440, give or take {IN_TUNE_CENTS:.0f} cents ({sure})."
    if abs(cents) >= HALFWAY_CENTS:
        return (f"Tuning: this recording is about halfway between two semitones, {abs(cents)} cents "
                f"{'sharp' if cents > 0 else 'flat'} of A=440 ({sure}). Sharp and flat are nearly the same here.")
    return f"Tuning: this recording is about {abs(cents)} cents {'sharp' if cents > 0 else 'flat'} of A=440 ({sure})."


def offer(tuning: Tuning, folder: Path, key: song_key.Key | None = None) -> str:
    """What the user can do about it. Printed only; nothing is shifted."""
    command = f'riffkit shift-pitch "{folder}"'
    lines = []
    off = tuning.cents is not None and abs(round(tuning.cents)) > IN_TUNE_CENTS
    if off:
        lines.append(f"  To match a guitar tuned to A=440:  {command} {A440}")
    lines.append(f"  If you know the guitar was tuned down a half step (it can't be heard):  "
                 f"{command} {number(1 + (tuning.correction if off else 0))}")
    if key:
        example = song_key.Key(9 if key.note != 9 else 7, key.minor)
        lines.append(f"  To play it in another key, such as {example}:  {command} to {example.name}")
    return "\n".join(lines)


def number(semitones: float) -> str:
    return f"{round(semitones, 3) + 0.0:g}"


def shifted_text(semitones: float) -> str:
    if not semitones:
        return "Pitch: not shifted; the song plays as recorded."
    unit = "semitone" if abs(semitones) == 1 else "semitones"
    return (f"Pitch: the project plays {number(abs(semitones))} {unit} {'higher' if semitones > 0 else 'lower'} than the "
            "recording. Drums aren't shifted, and the stem files are unchanged.")


def shift_value(text: str) -> float | str:
    """The value of --shift-pitch: semitones, or a440."""
    if text.strip().lower() == A440:
        return A440
    try:
        value = float(text)
    except ValueError:
        value = math.nan
    if not abs(value) <= MAX_SHIFT:
        raise argparse.ArgumentTypeError(
            f"{text!r}: give semitones between -{MAX_SHIFT:g} and {MAX_SHIFT:g} (0.5 is half of one), or {A440}")
    return round(value, 3) + 0.0


def choose(value: float | str | None, tuning: Tuning) -> float:
    """The shift in semitones for a --shift-pitch value."""
    if value is None:
        return 0.0
    if value == A440:
        return tuning.correction if tuning.cents is not None and abs(round(tuning.cents)) > IN_TUNE_CENTS else 0.0
    return float(value)


# --- riffkit shift-pitch: change a project that is already made ---

_FILE_LINE = re.compile(r"\s*FILE\s+(?:([\"'`])(.*?)\1|(\S+))")


def _item_file(item: list[str], folder: Path) -> list[Path]:
    found = [m.group(2) or m.group(3) for m in map(_FILE_LINE.match, item) if m]
    return [(folder / name.replace("\\", "/")).resolve() for name in found]


def shift_project_text(text: str, folder: Path, semitones: float) -> tuple[str, int]:
    """The .RPP text with that shift on every item that plays one of the
    song's stems (not drums) or sits on the Original track. Everything else,
    the user's own recordings too, stays. Returns the text and how many items.
    MIDI on the tracks --midi made goes along, by whole semitones."""
    import midi_tracks
    import reaper_project

    stems = song_stems(folder)
    shift = {p.resolve() for name, p in stems.items() if name.split(" ")[0] != "Drums"}
    leave = {p.resolve() for name, p in stems.items() if name.split(" ")[0] == "Drums"}
    midi_names = {midi_tracks.track_name(name) for name in stems if name.split(" ")[0] in midi_tracks.RANGES}
    lines = text.splitlines(keepends=True)
    track, item_at, depth, changed, i = "", None, 0, 0, 0
    for i, line in enumerate(lines):
        word = line.strip()
        if word.startswith("<"):
            depth += 1
            if word.startswith("<TRACK"):
                track = ""
            elif word.startswith("<ITEM"):
                item_at = (i, depth)
        elif word.startswith("NAME ") and item_at is None:
            track = word[5:].strip("\"'`")
        elif word == ">":
            if item_at and depth == item_at[1]:
                files = _item_file(lines[item_at[0]:i], folder)
                original = track == "Original" and files and not any(f in leave or _is_recording(f) for f in files)
                midi = track in midi_names and not files and any(
                    line.split()[:2] == ["<SOURCE", "MIDI"] for line in lines[item_at[0]:i])
                if midi or original or (files and all(f in shift for f in files)):
                    new = reaper_project.midi_pitch(semitones) if midi else semitones
                    for k in range(item_at[0], i):
                        fields = lines[k].split()
                        if len(fields) >= 4 and fields[0] == "PLAYRATE":
                            lines[k] = re.sub(r"^(\s*PLAYRATE\s+\S+\s+\S+\s+)\S+", lambda m: m.group(1) + number(new), lines[k])
                    changed += not midi
                item_at = None
            depth -= 1
    return "".join(lines), changed


_CHORD_ITEM = re.compile(r"^(\s*\|)(.*?)(\r?\n?)$")


def _project_shift(text: str, folder: Path) -> float:
    """How far the project's stems are shifted now."""
    stems = {p.resolve() for name, p in song_stems(folder).items() if name.split(" ")[0] != "Drums"}
    item: list[str] = []
    for line in text.splitlines():
        if line.strip().startswith("<ITEM"):
            item = []
        item.append(line)
        files = _item_file([line], folder)
        if files and files[0] in stems:
            for fields in map(str.split, item):
                if len(fields) >= 4 and fields[0] == "PLAYRATE":
                    return float(fields[3])
    return 0.0


def _recorded_chords(folder: Path) -> list:
    import chords

    try:
        return chords.read(folder / chords.FILE_NAME)
    except chords.ReadError:
        return []


def shift_chords_text(text: str, folder: Path, semitones: float) -> str:
    """The .RPP text with the names on its Chords track moved along: from what
    was recorded, or, if they were changed in REAPER, from what they are now."""
    import chords
    import reaper_project

    old, new = (reaper_project.midi_pitch(s) for s in (_project_shift(text, folder), semitones))
    lines = text.splitlines(keepends=True)
    at, track, in_notes = [], "", False
    for i, line in enumerate(lines):
        word = line.strip()
        if word.startswith("<TRACK"):
            track = ""
        elif word.startswith("NAME ") and not track:
            track = word[5:].strip("\"'`")
        elif word.startswith("<NOTES"):
            in_notes = track == "Chords"
        elif word == ">":
            in_notes = False
        elif in_notes and _CHORD_ITEM.match(line):
            at.append(i)
    now = [_CHORD_ITEM.match(lines[i])[2] for i in at]
    recorded = [c.name for c in _recorded_chords(folder) if c.name != chords.NONE]
    names = (chords.transposed(recorded, new) if now == chords.transposed(recorded, old)
             else chords.transposed(now, new - old))
    for i, name in zip(at, names):
        lines[i] = _CHORD_ITEM.sub(lambda m: m[1] + name + m[3], lines[i])
    return "".join(lines)


def _shift_pages(project: Path, semitones: float) -> None:
    """The same names on the TV and phone pages, if they have this song."""
    import reaper_project
    import riffkit_setup
    import song_pages

    found, name, songs = _recorded_chords(project.parent), song_pages.stored_lyrics_file(project), riffkit_setup.songs_folder()
    if found and name and songs:
        try:
            if song_pages._on_pages(songs / name).get("chords"):
                song_pages.change_chords(songs, name, reaper_project.chords_at(found, semitones))
        except OSError as error:
            print(f"  TV and phone pages: the chords there weren't changed ({error})")


def find_project(folder: Path) -> Path:
    projects = sorted(p for p in folder.iterdir() if p.is_file() and p.suffix.lower() == ".rpp")
    named = [p for p in projects if p.stem == folder.name]
    if len(projects) > 1 and named:
        projects = named
    if len(projects) != 1:
        raise RuntimeError(f"{'several' if projects else 'no'} .RPP projects in {folder}; give the project file itself")
    return projects[0]


def _key(text: str) -> tuple[int, bool | None]:
    try:
        return song_key.parse(text)
    except ValueError as error:
        raise argparse.ArgumentTypeError(str(error)) from None


def _shift_to(wanted, given, found: song_key.Guess, tuning: Tuning, folder: Path) -> float:
    """The shift for `to KEY`, said before anything is changed."""
    if given:
        note, minor = given
        home = song_key.Key(note, bool(minor) if minor is not None else bool(wanted[1]))
    elif found.key:
        home = found.key
    else:
        raise RuntimeError("Riffkit can't tell which key it is in. If you know, add it, for example: "
                           f'riffkit shift-pitch "{folder}" to {song_key.Key(wanted[0], bool(wanted[1])).name} --from Em')
    goal = song_key.target(home, wanted)
    correction = choose(A440, tuning)
    semitones = song_key.shift(home, goal, correction)
    size = f"{number(abs(semitones))} semitone{'' if abs(semitones) == 1 else 's'}"
    tuned = f", {number(correction)} of it to reach A=440" if correction else ""
    print(f"From {home} to {goal}: " + (f"{size} {'up' if semitones > 0 else 'down'}{tuned}." if semitones else "nothing to shift."))
    return semitones


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="riffkit shift-pitch",
        description="Shift the pitch of a project Riffkit made. It changes the pitch setting of the song's items "
                    "in the .RPP; the stem files, the lyrics and the rest of your project stay as they are. "
                    "Drums aren't shifted. Close the project in REAPER first.",
    )
    parser.add_argument("song", help="The song's folder (with its .RPP), or the .RPP itself")
    parser.add_argument("shift", nargs="*", metavar="SHIFT",
                        help=f"Semitones from the recording, such as 1 or -0.5; {A440} to measure the song and shift "
                             "it to A=440; to G to play it in G; 0 for as recorded. Leave it out to measure only")
    parser.add_argument("--from", dest="home", type=_key, metavar="KEY",
                        help="With to KEY: the key the recording is in, if you know it, such as Em")
    args = parser.parse_intermixed_args(argv)
    words, wanted = args.shift, None
    try:
        if words and words[0].lower() == "to":
            wanted, args.shift = _key(" ".join(words[1:])), None
        elif len(words) > 1:
            parser.error(f"one shift at a time, not {' '.join(words)!r}; for a key, write to G")
        else:
            args.shift = shift_value(words[0]) if words else None
    except argparse.ArgumentTypeError as error:
        parser.error(str(error) if words[0].lower() == "to" else f"{error}. For a key, put \"to\" before it: to G")
    if args.home and not wanted:
        parser.error("--from goes with a key to play it in, such as: to G --from Em")
    path = Path(args.song).expanduser().resolve()
    try:
        project = find_project(path) if path.is_dir() else path
        folder = project.parent
        with open(project, encoding="utf-8", errors="surrogateescape", newline="") as f:
            text = f.read()
        tuning = Tuning(None)
        semitones = None
        if args.shift in (None, A440):
            tuning, found = hear(folder)
            print(describe(tuning))
            if args.shift is None:
                if not args.home:
                    print(song_key.describe(found))
                if not wanted:
                    print(offer(tuning, folder, found.key))
                    return 0
                semitones = _shift_to(wanted, args.home, found, tuning, folder)
            if tuning.cents is None and semitones is None:
                print("Nothing was changed.")
                return 1
        if semitones is None:
            semitones = choose(args.shift, tuning)
        text = shift_chords_text(text, folder, semitones)
        text, changed = shift_project_text(text, folder, semitones)
        if not changed:
            raise RuntimeError(f"no stems or original mix found in {project.name}; nothing was changed")
        part = project.with_name(project.name + ".part")
        with open(part, "w", encoding="utf-8", errors="surrogateescape", newline="") as f:
            f.write(text)
        part.replace(project)
        _shift_pages(project, semitones)
    except (OSError, RuntimeError, ValueError) as error:
        print(f"Error: {error}. Nothing was changed." if wanted else f"Error: {error}", file=sys.stderr)
        return 1
    print(shifted_text(semitones))
    print(f"  {project}\n  If it's open in REAPER, close and reopen it to hear this. Saving it there first undoes the shift.")
    return 0
