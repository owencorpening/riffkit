#!/usr/bin/env python3
"""
Write a REAPER project (.RPP) with a song's stems already on their tracks.

REAPER project files are plain text, so riffkit can write one directly
instead of copying an empty template and asking the user to import the
stems by hand. The result opens with:

    Vocals, Drums, Bass,         one stem each, at the song's start; Guitar
    Guitar, Keys, Other          and Keys only when there are such stems
                                 (htdemucs_6s, or stems from a service)
    Original                     the unseparated song, muted
    Lyrics                       one text item per sung line, if a
                                 transcript is given
    Chords                       one text item per chord, if there are any
    Bass MIDI, ...               the notes heard in a stem, right under it,
                                 with --midi (midi_tracks.py)
    Click                        a click on every beat, muted, when the song's
                                 beats are known (click_track.py)

Paths inside the project are relative to the .RPP file, so the folder can
be moved or zipped as a whole.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import uuid
from pathlib import Path

import song_pages

# Track order in the project, and the words in a stem's file name that put
# it there. Bass comes before Guitar, so "bass guitar" stays Bass. A file
# with several of these words goes by the one nearest the end of its name,
# where services put the stem ("Bass Player - vocals.wav" is Vocals).
STEM_TRACKS = [
    ("Vocals", ("vocals", "vocal", "vox", "voice", "lead vocals")),
    ("Drums", ("drums", "drum", "percussion")),
    ("Bass", ("bass", "bass guitar")),
    ("Guitar", ("guitar", "guitars", "gtr", "electric guitar", "acoustic guitar",
                "rhythm guitar", "lead guitar")),
    ("Keys", ("keys", "keyboard", "keyboards", "piano", "synth", "synths",
              "synthesizer", "organ")),
    ("Other", ("other", "melody")),
]
# Files that hold a mix without the vocals (or the whole mix). They never go
# on a stem track, least of all Vocals, whatever else their name says.
NOT_A_STEM = {
    "instrumental": "an instrumental (the mix without vocals)",
    "accompaniment": "an accompaniment (the mix without vocals)",
    "backing": "a backing track (the mix without vocals)",
    "karaoke": "a karaoke mix (the mix without vocals)",
    "original": "the original mix (riffkit puts it on the Original track)",
    "click": "a click track",
}
NO_VOCALS = {"no", "without", "minus"}  # "no_vocals.wav" and the like
AUDIO_SUFFIXES = {".wav", ".mp3", ".flac", ".aiff", ".ogg"}
MIN_LYRIC_SECONDS = 0.1
_SOURCE_TYPE = {".wav": "WAVE", ".mp3": "MP3", ".flac": "FLAC", ".aiff": "WAVE", ".ogg": "VORBIS"}

# Keep pitch when the Rate control slows the song down. These are the lines
# REAPER itself writes after "Preserve pitch in audio items when changing
# master playrate" is turned on (checked by saving a project from REAPER 7.45):
# project rate 1, preserve-pitch flag 1, Rate range 0.25 to 4; and on each
# audio item, rate 1 with its own preserve-pitch flag 1. The item line's third
# field is the pitch shift in semitones (checked the same way, with items
# shifted by 0, 1, -1, 0.35 and -0.5).
PROJECT_PLAYRATE = "  PLAYRATE 1 1 0.25 4"
ITEM_PLAYRATE = "      PLAYRATE 1 1 {pitch} -1 0 0.0025"
# REAPER's metronome, off, and set up to be only a one-bar count-in when it is
# turned on: 8 is "count-in before playback" without "run during playback" (as
# saved by REAPER 7.45; its own default is 6 and 2 bars), +1 when it is on.
COUNT_IN = """  <METRONOME 8 1
    VOL 0.25 0.125
    BEATLEN 4
    FREQ 1760 880 1
    SAMPLES "" "" "" ""
    SPLIGNORE 0 0
    SPLDEF 2 660 "" 0 ""
    SPLDEF 3 440 "" 0 ""
    PATTERN 0 169
  >"""
# MIDI items are told to keep a tempo of their own, so that notes stay on the
# audio when the project's tempo is changed (checked in REAPER 7.45).
MIDI_TEMPO = 120
MIDI_TICKS = 960  # per beat


def _guid() -> str:
    return "{" + str(uuid.uuid4()).upper() + "}"


def _quote_path(path) -> str:
    """A path for a FILE line, which has to stay exact. Like REAPER, use
    whichever quote mark the path doesn't contain."""
    for mark in "\"'`":
        if mark not in str(path):
            return f"{mark}{path}{mark}"
    return f'"{_escape(path)}"'  # all three: no way to write it


def _escape(text: str) -> str:
    return text.replace('"', "'")


def _words(name: str) -> list[str]:
    """The words of a file name: "Song - Lead_Guitar (2)" -> song, lead, guitar, 2."""
    return re.findall(r"[a-z0-9]+", name.lower())


_KEYWORDS = {kw: track for track, keywords in STEM_TRACKS for kw in keywords}


def classify_stem_files(stems_dir: Path) -> tuple[dict[str, Path], list[tuple[Path, str]]]:
    """Sort the audio files in ``stems_dir`` onto tracks.

    Returns ``(tracks, skipped)``. ``tracks`` maps a track name to its file,
    in project order. When several files land on one track they each get a
    track: "Guitar", "Guitar 2", ... in file-name order. ``skipped`` lists
    each audio file left out, with why.

    Names are matched on whole words, so "Song - vocals.wav",
    "song_vocals.mp3" and "vocals.wav" are all Vocals, while "no_vocals.wav",
    "instrumental.wav" and the like are skipped.
    """
    by_track: dict[str, list[Path]] = {}
    skipped: list[tuple[Path, str]] = []
    for path in sorted(Path(stems_dir).iterdir()):
        if not path.is_file() or path.suffix.lower() not in AUDIO_SUFFIXES:
            continue
        # The word nearest the end that names a stem (or a mix) decides, so
        # words in the song's title don't: "Original Sin - vocals" is Vocals.
        track, reason = None, None
        words = _words(path.stem)
        for i in range(len(words) - 1, -1, -1):
            word, before = words[i], (words[i - 1] if i > 0 else "")
            if word in NOT_A_STEM:
                reason = NOT_A_STEM[word]
            elif word in ("vocals", "vocal", "vox", "voice") and before in NO_VOCALS:
                reason = "the mix without vocals"
            elif word in ("vocals", "vocal") and before == "backing":
                reason = "backing vocals (kept off the Vocals track)"
            else:
                track = _KEYWORDS.get(f"{before} {word}") or _KEYWORDS.get(word)
            if track or reason:
                break
        if reason is not None:
            skipped.append((path, reason))
            continue
        if track is None:
            skipped.append((path, "no stem name in it (vocals, drums, bass, guitar, keys, other ...)"))
            continue
        by_track.setdefault(track, []).append(path)

    tracks: dict[str, Path] = {}
    for track, _ in STEM_TRACKS:
        for n, path in enumerate(by_track.get(track, []), start=1):
            tracks[track if n == 1 else f"{track} {n}"] = path
    return tracks, skipped


def match_stem_files(stems_dir: Path) -> dict[str, Path]:
    """Map track names to stem files found in ``stems_dir`` (see classify_stem_files)."""
    return classify_stem_files(stems_dir)[0]


def media_duration(audio_file: Path) -> float:
    """Length in seconds via ffprobe; 0.0 if ffprobe is unavailable."""
    try:
        result = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration",
             "-of", "default=noprint_wrappers=1:nokey=1", str(audio_file)],
            capture_output=True, text=True, check=True,
        )
        return float(result.stdout.strip())
    except (OSError, subprocess.CalledProcessError, ValueError):
        return 0.0


def _track_block(name: str, media: Path | None, project_dir: Path, length: float,
                 muted: bool = False, pitch: float = 0.0) -> str:
    """One <TRACK> block, with one item on it if ``media`` is given."""
    lines = [
        "  <TRACK " + _guid(),
        f'    NAME "{_escape(name)}"',
        "    TRACKID " + _guid(),
        f"    MUTESOLO {1 if muted else 0} 0 0",
        "    VOLPAN 1 0 -1 -1 1",
    ]
    if media is not None:
        try:
            rel = Path(os.path.relpath(media, project_dir)).as_posix()
        except ValueError:  # Windows: media and project on different drives
            rel = Path(os.path.abspath(media)).as_posix()
        source_type = _SOURCE_TYPE.get(media.suffix.lower(), "WAVE")
        lines += [
            "    <ITEM",
            "      POSITION 0",
            "      IGUID " + _guid(),
            "      GUID " + _guid(),
            f"      LENGTH {length:.6f}",
            ITEM_PLAYRATE.format(pitch=f"{round(pitch, 3) + 0.0:g}"),
            f'      NAME "{_escape(media.name)}"',
            "      VOLPAN 1 0 1 -1",
            f"      <SOURCE {source_type}",
            f"        FILE {_quote_path(rel)}",
            "      >",
            "    >",
        ]
    lines.append("  >")
    return "\n".join(lines)


def playable_original(original: Path, project_dir: Path) -> Path:
    """Return a file REAPER can play for the Original track.

    Formats REAPER reads from a project's SOURCE tag (wav, mp3, flac, aiff,
    ogg) are used where they are. Anything else (opus, m4a, ...) is decoded
    once to ``original.wav`` beside the project; given the wrong SOURCE type
    REAPER shows an empty, silent item. The copy also keeps the song folder
    self-contained.
    """
    original = Path(original)
    if original.suffix.lower() in _SOURCE_TYPE:
        return original
    converted = Path(project_dir) / "original.wav"
    if not converted.exists():
        subprocess.run(
            ["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", str(original), str(converted)],
            check=True,
        )
    return converted


def load_lyrics(transcript_file: Path) -> list[dict]:
    """Segments from a Whisper-style transcript JSON (``{"segments": [...]}``)."""
    doc = json.loads(Path(transcript_file).read_text(encoding="utf-8"))
    return list(doc.get("segments") or [])


def _lyrics_track_block(segments: list[dict]) -> str:
    """A track named Lyrics with one empty item per line, text in its notes."""
    return _text_track_block("Lyrics", [
        (float(seg["start"]), max(MIN_LYRIC_SECONDS, float(seg["end"]) - float(seg["start"])), seg.get("text", ""))
        for seg in segments if str(seg.get("text", "")).strip()])


def _text_track_block(name: str, items) -> str:
    """A track with one empty item for each (start, length, text).

    REAPER shows an empty item's notes as text on the item, so they are
    readable on the timeline with no script or extension.
    """
    lines = [
        "  <TRACK " + _guid(),
        f'    NAME "{name}"',
        "    TRACKID " + _guid(),
        "    MUTESOLO 0 0 0",
        "    VOLPAN 1 0 -1 -1 1",
    ]
    for start, length, text in items:
        text = " ".join(str(text).split())
        lines += [
            "    <ITEM",
            f"      POSITION {start:.3f}",
            f"      LENGTH {length:.3f}",
            "      IGUID " + _guid(),
            "      GUID " + _guid(),
            "      <NOTES",
            f"        |{text}",
            "      >",
            "    >",
        ]
    lines.append("  >")
    return "\n".join(lines)


def _chords_track_block(found) -> str:
    """A track named Chords with one empty item per chord, its name in its
    notes, as for the lyrics. found: (start, end, name); "N" makes no item."""
    return _text_track_block("Chords", [(start, end - start, name) for start, end, name in found if name != "N"])


def midi_pitch(pitch: float) -> int:
    """The pitch setting of a MIDI item whose audio is shifted by that much.
    REAPER moves MIDI notes by it too, but a note can only be a whole semitone.
    Chord names move by it as well."""
    return round(pitch)


def _midi_track_block(stem: str, notes, length: float, pitch: float = 0.0) -> str:
    """The track for the notes heard in a stem, with one MIDI item as long as
    the stem's. There is no instrument on it, so it is silent."""
    import midi_tracks

    ticks = MIDI_TEMPO * MIDI_TICKS / 60
    events = []
    for note in notes:
        start = round(note.start * ticks)
        end = max(start + 1, round(note.end * ticks))
        # At one moment, notes end before others start.
        events += [(start, 1, note.pitch, f"90 {note.pitch:02x} {note.velocity:02x}"),
                   (end, 0, note.pitch, f"80 {note.pitch:02x} 00")]
    lines = [
        "  <TRACK " + _guid(),
        f'    NAME "{midi_tracks.track_name(stem)}"',
        "    TRACKID " + _guid(),
        "    MUTESOLO 0 0 0",
        "    VOLPAN 1 0 -1 -1 1",
        "    <ITEM",
        "      POSITION 0",
        "      IGUID " + _guid(),
        "      GUID " + _guid(),
        f"      LENGTH {length:.6f}",
        ITEM_PLAYRATE.format(pitch=midi_pitch(pitch)),
        f'      NAME "{midi_tracks.track_name(stem)}"',
        "      VOLPAN 1 0 1 -1",
        "      <SOURCE MIDI",
        f"        HASDATA 1 {MIDI_TICKS} QN",
    ]
    now = 0
    for at, _, _, event in sorted(events):
        lines.append(f"        E {at - now} {event}")
        now = at
    lines += [
        f"        E {max(0, round(length * ticks) - now)} b0 7b 00",  # where the item's content ends
        f"        IGNTEMPO 1 {MIDI_TEMPO} 4 4",
        "      >",
        "    >",
        "  >",
    ]
    return "\n".join(lines)


def chords_at(chords, pitch: float) -> list[tuple[float, float, str]]:
    """The chords with the names they have in a project shifted by that much.
    None when there isn't a single chord."""
    if not any(name != "N" for _, _, name in chords or ()):
        return []
    from chords import transposed

    names = transposed([name for _, _, name in chords], midi_pitch(pitch))
    return [(start, end, name) for (start, end, _), name in zip(chords, names)]


def _my_tracks(parts, tracks) -> set[str]:
    import my_part  # it uses this module's track names

    return {track for part in parts for track in my_part.muted(part, tracks)}


def marker_lines(project_file: Path) -> list[str]:
    """The lines of a saved project that hold its markers and regions, as they are."""
    try:
        text = Path(project_file).read_text(encoding="utf-8", errors="surrogateescape")
    except FileNotFoundError:
        return []
    return [line for line in text.splitlines() if line.startswith("  MARKER ")]


def write_reaper_project(
    project_file: Path,
    stems_dir: Path,
    original: Path | None = None,
    length_seconds: float | None = None,
    lyrics: list[dict] | None = None,
    pitch: float = 0.0,
    lyrics_file: str | None = None,
    my_part=(),
    midi: dict | None = None,
    beats=(),
    chords=(),
) -> Path:
    """Write ``project_file`` with the stems in ``stems_dir`` on named tracks.

    ``original`` is the unseparated song; it goes on a muted last track.
    ``length_seconds`` is the item length; measured from the first stem when
    not given. ``lyrics`` is a list of transcript segments (start, end,
    text); they go on a track named Lyrics, right after the Vocals track(s).
    ``pitch`` shifts the stems and the original by that many semitones when
    played; drums stay as they are, and the files aren't changed.
    ``lyrics_file`` is the song's file for the TV and phone pages; its name is
    stored in the project (see song_pages.py). ``my_part`` lists the parts the
    user plays, whose tracks open muted (see my_part.py). ``midi`` maps a stem's
    track name to the notes heard in it, which go on a track right under it
    (see midi_tracks.py). ``beats`` are the song's beats as (time, number in
    the bar); the grid follows them (see tempo_map.py), a muted Click track plays
    them, and REAPER's metronome is set up as a one-bar count-in, off. Without
    them the grid is 120 BPM and there is neither. ``chords`` are
    the song's chords as (start, end, name) with their names as recorded; they
    go on a track named Chords, after the lyrics, moved along with ``pitch``.
    Markers and regions in a ``project_file`` that is there already are kept,
    because the user may have made or changed them (see sections.py).
    Only tracks with a stem file are written. Raises FileNotFoundError if no
    stem files are found.
    """
    project_file = Path(project_file)
    stems_dir = Path(stems_dir)
    stems = match_stem_files(stems_dir)
    if not stems:
        raise FileNotFoundError(f"No stem files found in {stems_dir}")

    if length_seconds is None:
        length_seconds = media_duration(next(iter(stems.values())))
    project_dir = project_file.parent.resolve()

    # One track per stem file, in STEM_TRACKS order; a track with no file
    # isn't written, so a 4-stem song gets exactly Vocals, Drums, Bass, Other.
    blocks = []
    shown = chords_at(chords, pitch)
    muted = _my_tracks(my_part, stems)
    vocals = [name for name in stems if name.split(" ")[0] == "Vocals"]
    for name, path in stems.items():
        blocks.append(_track_block(name, path, project_dir, length_seconds, muted=name in muted,
                                   pitch=0.0 if name.split(" ")[0] == "Drums" else pitch))
        if midi and midi.get(name):
            blocks.append(_midi_track_block(name, midi[name], length_seconds, pitch))
        if lyrics and vocals and name == vocals[-1]:
            # Lyrics right under the vocals they belong to.
            blocks.append(_lyrics_track_block(lyrics))
        if shown and vocals and name == vocals[-1]:
            blocks.append(_chords_track_block(shown))
    if shown and not vocals:
        blocks.insert(0, _chords_track_block(shown))
    if lyrics and not vocals:
        blocks.insert(0, _lyrics_track_block(lyrics))
    if original is not None:
        original = playable_original(Path(original).resolve(), project_dir)
        blocks.append(_track_block("Original", original, project_dir,
                                   length_seconds, muted=True, pitch=pitch))

    import tempo_map

    tempo = tempo_map.make(beats)
    if tempo:
        import click_track

        project_dir.mkdir(parents=True, exist_ok=True)
        clicks = click_track.write(project_dir / click_track.FILE_NAME, beats, length_seconds)
        blocks.append(_track_block(click_track.TRACK, clicks, project_dir, length_seconds, muted=True))
    settings, tempo_envelope = tempo_map.project_lines(tempo)
    text = "\n".join([
        "<REAPER_PROJECT 0.1 \"7.0\" 0",
        "  RIPPLE 0",
        "  GROUPOVERRIDE 0 0 0",
        "  AUTOXFADE 129",
        "  SAMPLERATE 48000 0 0",
        *settings,
        "  TIMELOCKMODE 0",
        PROJECT_PLAYRATE,
        "  CURSOR 0",
        "  ZOOM 100 0 0",
        *([COUNT_IN] if tempo else []),
        *tempo_envelope,
        *marker_lines(project_file),
        *blocks,
        *([song_pages.project_block(lyrics_file)] if lyrics_file else []),
        ">",
        "",
    ])
    project_file.parent.mkdir(parents=True, exist_ok=True)
    project_file.write_text(text, encoding="utf-8", errors="surrogateescape")
    return project_file
