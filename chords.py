"""Which chords a song has, and when: chords.json, beside its lyrics.json.

    {"version": 1, "chords": [{"start": 0.0, "end": 2.1, "name": "F#m"}]}

Times are seconds from the start of the song, and each chord starts where the
one before it ends. "N" is a stretch without a chord, or one Riffkit can't
tell. Names are as recorded. The project and the pages show them moved along
with --shift-pitch, by whole semitones (transposed()).

It listens to the stems without the vocals and the drums, with the notes and
the tuning song_tuning.py hears in them, and compares the notes at each moment
with every major, minor and seventh chord. No model, nothing to download. It
is a draft to correct by ear. How often it is right: docs/evaluations/chords.md.
"""

from __future__ import annotations

import json
import math
import os
import re
from pathlib import Path
from typing import NamedTuple

import song_key
import song_tuning

FILE_NAME = "chords.json"
VERSION = 1
NONE = "N"

HOP = 1024                     # 0.09 s at song_tuning.SAMPLE_RATE
KINDS = ("", "m", "7")
# How much of each note a chord is expected to have, from its root up.
_SHAPE = {"": {0: 1.0, 4: .8, 7: .9}, "m": {0: 1.0, 3: .8, 7: .9}, "7": {0: 1.0, 4: .8, 7: .8, 10: .7}}
BASS = 0.15                    # for the root being the lowest note
NO_CHORD = 0.62                # what "N" scores: a chord has to fit better than this
CHANGE = 1.2                   # what a change of chord costs, in frames that fit perfectly
QUIET = 0.03                   # of the song's loud parts: softer than this is silence
MIN_LEAD = 0.05                # over the best chord on another root, or of the other mode
MIN_SEVENTH = 0.04             # over the same chord without its seventh
SHORTEST = 0.25                # seconds
NEAR_BEAT = 0.5                # a change moves to a beat at most this share of a beat away


class Chord(NamedTuple):
    start: float   # seconds
    end: float
    name: str      # "N": no chord, or can't tell


class ReadError(Exception):
    """A chords.json that can't be used."""


# --- the file ---

def read(path: Path) -> list[Chord]:
    try:
        doc = json.loads(path.read_text(encoding="utf-8-sig"))
        if doc["version"] != VERSION:
            raise ReadError(f"{path} is version {doc['version']}, and this Riffkit reads version {VERSION}")
        found = [Chord(float(c["start"]), float(c["end"]), c["name"]) for c in doc["chords"]]
    except OSError as error:
        raise ReadError(f"can't read {path}: {error.strerror}") from None
    except (ValueError, KeyError, TypeError):
        raise ReadError(f"{path} isn't a riffkit chords file") from None
    for c in found:
        if not (math.isfinite(c.start) and math.isfinite(c.end) and 0 <= c.start < c.end):
            raise ReadError(f"{path} has a chord that doesn't end after it starts")
        if not isinstance(c.name, str) or not c.name.strip():
            raise ReadError(f"{path} has a chord without a name")
    if any(b.start < a.end for a, b in zip(found, found[1:])):
        raise ReadError(f"{path} has chords that overlap, or aren't in time order")
    return found


def write(path: Path, found: list[Chord], corrected: bool = False) -> None:
    """corrected: the user has worked on these, with riffkit edit-chords."""
    rows = ",\n".join(f'  {{"start": {c.start:.2f}, "end": {c.end:.2f}, "name": {json.dumps(c.name, ensure_ascii=False)}}}'
                      for c in found)
    mark = '"edited": true, ' if corrected else ""
    text = f'{{"version": {VERSION}, {mark}"chords": [' + (f"\n{rows}\n" if rows else "") + "]}\n"
    part = path.with_name(f"{path.name}.{os.getpid()}.part")
    try:
        part.write_text(text, encoding="utf-8")
        part.replace(path)
    finally:
        part.unlink(missing_ok=True)


def is_corrected(path: Path) -> bool:
    """Whether these came from riffkit edit-chords. The file has been read, so it is sound."""
    return bool(json.loads(path.read_text(encoding="utf-8-sig")).get("edited"))


# --- names ---

_SHARP = ("C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B")
_FLAT = ("C", "Db", "D", "Eb", "E", "F", "Gb", "G", "Ab", "A", "Bb", "B")
_MAJOR_SCALE = (0, 2, 4, 5, 7, 9, 11)


def name(root: int, kind: str, key: song_key.Key | None = None) -> str:
    """The chord as a guitarist reads it. In a key with sharps, that key's own
    notes are sharps; in one with flats, all are flats. Otherwise, and without
    a key, whichever is usual for that chord: Bb, F#m."""
    usual = (song_key.MINOR if kind == "m" else song_key.MAJOR)[root]
    if key:
        home = (key.note + 3) % 12 if key.minor else key.note   # the major key with the same notes
        if home in (1, 3, 5, 8, 10):                            # Db Eb F Ab Bb
            usual = _FLAT[root]
        elif home and (root - home) % 12 in _MAJOR_SCALE:       # G D A E B F#
            usual = _SHARP[root]
    return usual + kind


_NAMED = re.compile(r"([A-G])([#b\u266f\u266d]?)((?:maj|min|dim|aug|sus|add|alt|[mM0-9+\-#b\u266f\u266d\u00b0\u00f8\u0394()])*)"
                    r"(?:/([A-G])([#b\u266f\u266d]?))?")
_MARK = {"": 0, "#": 1, "\u266f": 1, "b": -1, "\u266d": -1}


def _root(letter: str, mark: str) -> int:
    return ("C D EF G A B".index(letter) + _MARK[mark]) % 12


def _home(roots: list[tuple[int, bool]]) -> song_key.Key | None:
    """The major key that most of these (root, minor?) belong to; None when two do equally."""
    fits = [sum(((root - home) % 12, minor) in ((0, False), (2, True), (4, True), (5, False), (7, False), (9, True))
                for root, minor in roots) for home in range(12)]
    best = max(fits, default=0)
    return song_key.Key(fits.index(best), False) if fits.count(best) == 1 else None


def transposed(names: list[str], semitones: int) -> list[str]:
    """A song's chord names moved by whole semitones: C/E up 2 is D/F#. All of
    the song's names together, so that they get sharps or flats alike. What
    isn't a chord name stays, and so does everything with 0."""
    found = [_NAMED.fullmatch(text.strip()) for text in names]
    if not semitones % 12 or not any(found):
        return list(names)
    roots = [((_root(m[1], m[2]) + semitones) % 12, m[3].startswith("m") and not m[3].startswith("maj")) for m in found if m]
    key = _home(roots)
    out, each = [], iter(roots)
    for text, m in zip(names, found):
        if m:
            root, minor = next(each)
            text = name(root, "m" if minor else "", key).removesuffix("m") + m[3]
            if m[4]:
                text += "/" + name((_root(m[4], m[5]) + semitones) % 12, "", key)
        out.append(text)
    return out


# --- finding them ---

def _shapes(np):
    """Every chord's shape, 36 rows of 12, ready to correlate with."""
    rows = np.zeros((36, 12))
    for k, kind in enumerate(KINDS):
        for root in range(12):
            for step, share in _SHAPE[kind].items():
                rows[k * 12 + root, (root + step) % 12] = share
    rows -= rows.mean(1, keepdims=True)
    return rows / np.linalg.norm(rows, axis=1, keepdims=True)


def _fits(shares, bass, shapes, np):
    """How well each chord fits, for each row of notes. bass: per row, how
    much each note is the lowest."""
    centred = shares - shares.mean(1, keepdims=True)
    size = np.linalg.norm(centred, axis=1, keepdims=True)
    return centred / np.where(size > 0, size, 1) @ shapes.T + BASS * np.tile(bass, 3)


def _best_path(scores, np):
    """The state at each frame, when every change costs CHANGE."""
    total, came = scores[0].copy(), np.zeros(scores.shape, dtype=np.int16)
    stay = np.arange(scores.shape[1])
    for i in range(1, len(scores)):
        top = int(np.argmax(total))
        change = total[top] - CHANGE > total
        came[i] = np.where(change, top, stay)
        total = np.where(change, total[top] - CHANGE, total) + scores[i]
    path = [int(np.argmax(total))]
    for i in range(len(scores) - 1, 0, -1):
        path.append(int(came[i][path[-1]]))
    return path[::-1]


def _settle(shares, bass, shapes, np) -> int | None:
    """The chord of a whole stretch: None when another one fits about as well."""
    fit = _fits(shares.mean(0, keepdims=True), bass.mean(0, keepdims=True), shapes, np)[0]
    best = int(np.argmax(fit))
    if best >= 24 and fit[best] - fit[best - 24] < MIN_SEVENTH:
        best -= 24
    root, minor = best % 12, 12 <= best < 24
    rivals = [i for i in range(36) if i % 12 != root or (12 <= i < 24) != minor]
    return best if fit[best] >= NO_CHORD and fit[best] - fit[rivals].max() >= MIN_LEAD else None


def find_in(samples, cents: float) -> list[tuple[float, float, int | None]]:
    """(start, end, chord) from 0 to the end of the sound. samples: mono, at
    song_tuning.SAMPLE_RATE; cents: how far they are from A=440. A chord is its
    root, plus 12 when it is minor or 24 when it is a seventh; None is no chord."""
    import numpy as np

    rate, size = song_tuning.SAMPLE_RATE, song_tuning.FRAME
    length = len(samples) / rate
    padded = np.pad(np.asarray(samples, dtype=np.float64), size // 2)
    window = np.hanning(size)
    count = len(samples) // HOP + 1
    shares, bass, levels = np.zeros((count, 12)), np.zeros((count, 12)), np.zeros(count)
    for i in range(count):
        frame = padded[i * HOP:i * HOP + size] * window
        levels[i] = np.sqrt(np.mean(frame ** 2))
        freqs, amps = song_tuning._peaks(np.abs(np.fft.rfft(frame)), np)
        if len(freqs):
            shares[i], lowest = song_key.note_shares(12 * np.log2(freqs / 440.0), np.sqrt(amps), cents, np)
            if lowest is not None:
                bass[i, lowest] = 1
    quiet = levels <= max(1e-5, QUIET * float(np.quantile(levels, 0.95)))
    shares[quiet], bass[quiet] = 0, 0
    shapes = _shapes(np)
    fits = _fits(shares, bass, shapes, np)
    path = np.array(_best_path(np.column_stack([fits, np.full(count, NO_CHORD)]), np))
    edges = [0, *(np.flatnonzero(np.diff(path)) + 1).tolist(), count]
    found: list[tuple[float, float, int | None]] = []
    for a, b in zip(edges, edges[1:]):
        chord = None if path[a] == 36 else _settle(shares[a:b], bass[a:b], shapes, np)
        start = found[-1][1] if found else 0.0
        end = length if b == count else (b - 0.5) * HOP / rate
        found.append((start, end, chord))
    return join(found)


def join(found):
    """Neighbours with the same chord become one, and a stretch too short to
    play goes to the one before it."""
    out = []
    for start, end, chord in found:
        if end <= start:
            continue
        if out and (chord == out[-1][2] or end - start < SHORTEST):
            out[-1] = (out[-1][0], end, out[-1][2])
        else:
            out.append((start, end, chord))
    return out


def snap(found, beats: list[float]):
    """Each change moved to the nearest beat, if one is near."""
    if len(beats) < 2 or not found:
        return found
    changes = []
    for start, _, _ in found[1:]:
        i = min(range(len(beats)), key=lambda k: abs(beats[k] - start))
        around = beats[max(0, i - 1):i + 2]
        beat = (around[-1] - around[0]) / (len(around) - 1)
        changes.append(beats[i] if abs(beats[i] - start) <= NEAR_BEAT * beat else start)
    edges = [found[0][0], *changes, found[-1][1]]
    return join([(a, b, chord) for a, b, (_, _, chord) in zip(edges, edges[1:], found)])


def find(stems_dir: Path, original: Path | None) -> list[Chord]:
    """The song's chords, from the stems in stems_dir, or from the original
    mix when there are only drums and vocals."""
    mix = song_tuning.without_drums_and_vocals(stems_dir, original)
    if mix is None or not len(mix):
        return []
    tuning, notes = song_tuning.listen(mix)
    if tuning.cents is None:
        return [Chord(0.0, round(len(mix) / song_tuning.SAMPLE_RATE, 2), NONE)]
    key = song_key.guess(notes, tuning.cents)
    sure = key.key if key.sure else None
    found = snap(find_in(mix, tuning.cents), _beat_times(stems_dir))
    return [Chord(round(a, 2), round(b, 2), NONE if c is None else name(c % 12, KINDS[c // 12], sure)) for a, b, c in found]


def _beat_times(stems_dir: Path) -> list[float]:
    import beats

    path = stems_dir / beats.FILE_NAME
    try:
        return [b.time for b in beats.read(path)] if path.exists() else []
    except beats.ReadError:  # beats.make has said so
        return []


# --- in a run ---

def describe(found: list[Chord]) -> str:
    named = [c for c in found if c.name != NONE]
    if not named:
        return "Chords: can't tell any in this song"
    most: dict[str, float] = {}
    for c in named:
        most[c.name] = most.get(c.name, 0) + c.end - c.start
    top = sorted(most, key=lambda n: -most[n])
    unknown = sum(c.end - c.start for c in found if c.name == NONE) / sum(c.end - c.start for c in found)
    return (f"Chords: {len(named)} chords, mostly {', '.join(top[:4])}; no chord, or can't tell, for "
            f"{100 * unknown:.0f}% of the song. A draft: check it by ear")


def make(audio_file: Path, stems_dir: Path, again: bool = False) -> list[Chord]:
    """Write chords.json into stems_dir, say in one line how that went, and
    return the chords, none if it failed. It never raises: the project is worth
    more than the chords. A file that is there already is kept, because the user
    may have corrected it, unless they ask to find them again. Then it goes, and
    the text file of riffkit edit-chords with it, once there are new ones."""
    import chords_edit

    path = stems_dir / FILE_NAME
    kept: list[Chord] = []
    try:
        if path.exists() and not again:
            found = read(path)
            whose = "you corrected with edit-chords" if is_corrected(path) else f"in {FILE_NAME}"
            print(f"  Chords: kept the ones {whose}. To find them again, add --redo-chords")
            return found
        if path.exists():
            try:
                kept = read(path)
            except ReadError:
                pass  # it is about to be replaced
        found = find(stems_dir, audio_file)
        if kept and not found:
            print("  Chords: none found this time, so the ones from before were kept")
            return kept
        write(path, found)
        path.with_name(chords_edit.EDIT_NAME).unlink(missing_ok=True)
        print("  " + describe(found))
        return found
    except ReadError as error:
        print(f"  Chords: {error}. It was left as it is; correct it, or add --redo-chords to find them again")
    except Exception as error:
        print(f"  Chords: not found, {' '.join(str(error).split()) or type(error).__name__}"
              + ("; the ones from before were kept" if kept else ""))
    return kept
