#!/usr/bin/env python3
"""
riffkit: MP3 to practice-ready REAPER project

Usage:
    ./riffkit.py <song.mp3>
    ./riffkit.py <song.mp3> --output ~/music/projects
    ./riffkit.py <song.mp3> --no-lyrics
    ./riffkit.py <song.mp3> --no-beats
    ./riffkit.py <song.mp3> --no-chords
    ./riffkit.py <song.mp3> --no-sections
    ./riffkit.py <song.mp3> --my-part bass         (opens with the bass muted)
    ./riffkit.py <song.mp3> --midi                 (the notes, as MIDI tracks to correct)
    ./riffkit.py <song.mp3> <song2.mp3> ...        (one project per song)
    ./riffkit.py <folder>                          (every song in the folder)
    ./riffkit.py <song.mp3> --stems ~/stems/song   (stems you already have)
    ./riffkit.py <concert.mp3> --split-concert     (concert splitting is beta)
    ./riffkit.py <concert.mp3> --split-concert --setlist-mode \
        --song-list setlist.txt --transcript whisper.json
    ./riffkit.py <concert.mp3> --split-concert --boundaries boundaries.txt
    riffkit doctor          (check Python, ffmpeg, REAPER, memory, GPU)
    riffkit setup-reaper    (karaoke, phone remote and make-projects action)
    riffkit setup-menu      (the page of `riffkit app` in the Linux applications menu)
    riffkit edit-lyrics <song folder>    (fix wrong words or line times)
    riffkit edit-chords <song folder>    (fix wrong chords)
    riffkit shift-pitch <song folder> 1  (shift a project to match your guitar)
    riffkit setlist "<artist>" <date>    (a show's song order, from MusicBrainz)
    riffkit transcribe <concert.mp3>     (a concert's transcript, for --setlist-mode)

Steps:
    1. Separate stems with SCNet-large (vocals, drums, bass, other); Demucs
       models are still selectable with --stem-model. With --stems DIR,
       use the stems already in DIR instead (from Moises, LALAL.AI, ...)
    2. Write a REAPER project with the stems and the original on tracks
    3. Find the beats and bars, save them as beats.json, and make REAPER's
       grid follow them
    4. Find the chords and save them as chords.json
    5. Lyrics: a .lrc file next to the song, else LRCLIB, else transcribe
       the vocals with Whisper (medium) and clean the transcript
    6. Insert lyrics into REAPER project on a Lyrics track
    7. Find the song's parts and suggest them as regions, named A, B ...

Requires:
    pip install -r requirements.txt

Author: Owen Corpening
License: MIT
"""

import sys
import argparse
import subprocess
import shutil
import tempfile
import json
import os
import re
import signal
from pathlib import Path

# Windows consoles and redirected output often default to cp1252, which can't
# encode the arrows and other symbols in our progress lines. Substitute "?"
# instead of crashing a run that has already done minutes of work.
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(errors="replace")
    except (AttributeError, ValueError):
        pass


# Concert splitting stays beta until issues #5, #6 and #7 close.
SPLIT_BETA_NOTICE = "Concert splitting is beta."
SPLIT_EDGES_NOTICE = (
    "Where songs run together without a pause, it can miss where a song starts\n"
    "or ends. Listen to the start and end of each file. To fix one, put your own\n"
    "times in a boundaries file and rerun with --split-concert --boundaries <file>."
)

SCNET_SCRIPT = Path(__file__).parent / "scnet_separate.py"
DEMUCS_SCRIPT = Path(__file__).parent / "demucs_separate.py"
# SCNet (code and weights MIT, see THIRD_PARTY.md): vocals, drums, bass, other.
# scnet-large is the default; scnet is the fast mode.
SCNET_MODELS = ("scnet-large", "scnet")
STEM_MODEL = "scnet-large"
# Demucs stays selectable, but its pretrained weights have no clear license, so
# we treat them as for research and personal use only (see THIRD_PARTY.md), and
# it is never the default.
DEMUCS_MODEL = "htdemucs_ft"  # fine-tuned 4-stem model: vocals, drums, bass, other (about 4x slower than htdemucs)
DEMUCS_MODELS = ("htdemucs", "htdemucs_ft", "htdemucs_6s")
DEMUCS_NOTICE = "Demucs weights are for research and personal use only."

SILENCE_START_RE = re.compile(r"silence_start:\s*([0-9.]+)")
SILENCE_END_RE = re.compile(
    r"silence_end:\s*([0-9.]+)\s*\|\s*silence_duration:\s*([0-9.]+)"
)
TIMESTAMP_LINE_RE = re.compile(
    r"""^\s*\[?
    (?P<timestamp>(?:\d+:)?\d{1,2}:\d{2}(?:[.,]\d{1,3})?)
    \]?
    (?:\s*[-–—:|]\s*|\s+)?
    (?P<title>.*\S)?
    \s*$""",
    re.VERBOSE,
)


def require_tool(name: str) -> None:
    if shutil.which(name) is None:
        raise RuntimeError(f"{name} is required but was not found on PATH")


def sanitize_filename(name: str) -> str:
    """Return a filesystem-safe filename fragment."""
    cleaned = re.sub(r"[\\/:*?\"<>|]", "_", name).strip()
    cleaned = re.sub(r"\s+", " ", cleaned)
    return cleaned or "untitled"


def parse_song_titles(song_list_file: Path) -> list[str]:
    """Parse a sidecar text file that contains one song title per line."""
    import setlist_split

    lines = song_list_file.read_text(encoding="utf-8").splitlines()
    escapes = setlist_split.has_escapes(lines)  # only in a file `riffkit setlist` wrote
    titles: list[str] = []
    has_explicit_songs_section = any(line.strip().lower() == "songs:" for line in lines)
    in_songs_section = False
    in_leading_title_block = not has_explicit_songs_section

    for raw_line in lines:
        line = raw_line.strip()
        if not line:
            if not titles:
                continue
            in_leading_title_block = False
            continue
        if line.lower() == "songs:":
            in_songs_section = True
            in_leading_title_block = False
            continue
        if line.lower().startswith(("date:", "venue:", "setlist:", "concert:")):
            in_leading_title_block = False
            continue
        if has_explicit_songs_section and not in_songs_section:
            continue
        if not has_explicit_songs_section and not in_leading_title_block:
            continue
        line = re.sub(r"^\d+[\).\-\:]?\s*", "", line)
        if escapes:
            line = setlist_split.split_escaped_hints(line)[0]
        if line:
            titles.append(line)

    return titles


def parse_timestamp(timestamp_text: str) -> float:
    """Convert a timestamp like mm:ss, hh:mm:ss, or mm:ss.mmm to seconds."""
    normalized = timestamp_text.strip().replace(",", ".")
    parts = normalized.split(":")
    if len(parts) not in (2, 3):
        raise ValueError(f"Unsupported timestamp format: {timestamp_text!r}")

    seconds = float(parts[-1])
    minutes = int(parts[-2])
    hours = int(parts[-3]) if len(parts) == 3 else 0
    return hours * 3600 + minutes * 60 + seconds


def parse_song_cues(song_list_file: Path) -> list[tuple[float, str]]:
    """Parse a sidecar text file that contains timestamped song starts."""
    lines = song_list_file.read_text(encoding="utf-8").splitlines()
    cues: list[tuple[float, str]] = []

    for raw_line in lines:
        line = raw_line.strip()
        if not line or line.lower() == "songs:":
            continue

        match = TIMESTAMP_LINE_RE.match(line)
        if not match:
            continue

        timestamp = parse_timestamp(match.group("timestamp"))
        title = (match.group("title") or "").strip()
        title = re.sub(r"^[\s\-–—:|]+", "", title)
        title = re.sub(r"^[\[(]+", "", title)
        if not title:
            title = f"song_{len(cues) + 1:02d}"
        cues.append((timestamp, title))

    return cues


LYRICS_MODEL = "medium"


def transcribe_vocals(vocals: Path, output: Path, model: str = LYRICS_MODEL, device: str = "auto") -> bool:
    """Transcribe a vocals stem to ``output`` (cleaned riffkit-transcript JSON).

    Runs lyrics-sync/transcribe_adaptive.py as a separate process so the
    Whisper model's memory (about 5 GB for medium) is freed when it ends.
    A single medium pass with beam search gave the best lyrics on the
    Winterland 1968 test set; the small+medium two-stage pass missed lines.
    The child falls back to the CPU if the GPU fails (stem_device.py).
    Returns True if the transcript was written.
    """
    script = Path(__file__).resolve().parent / "lyrics-sync" / "transcribe_adaptive.py"
    print(f"Transcribing lyrics ({model} model; on CPU this takes roughly 2-10x "
          f"the song's length)...")
    command = [sys.executable, str(script), str(vocals), "--output", str(output),
               "--base-model", model, "--no-escalation"]
    status, report = _run_on_device(command, device, stdin=subprocess.DEVNULL)
    if _crashed(status) and report.get("device", "cpu") != "cpu":
        print("  The GPU driver stopped Whisper, so the lyrics are heard on the CPU instead.", flush=True)
        status, report = _run_on_device(command, "cpu", stdin=subprocess.DEVNULL)
    return status == 0 and Path(output).exists()


def _crashed(returncode: int) -> bool:
    """The child process was taken down by an error in native code, such as a
    GPU driver's. Not Ctrl+C, and not the system ending it for lack of memory."""
    if os.name == "nt":
        return returncode & 0xFFFFFFFF in (0xC0000005, 0xC0000409, 0xC000001D, 0xC0000374)
    return -returncode in (signal.SIGSEGV, signal.SIGABRT, signal.SIGBUS, signal.SIGILL, signal.SIGFPE)


def _run_on_device(command: list[str], device: str, **options) -> tuple[int, dict]:
    """Run the child that splits the song or hears the lyrics. Returns its exit status and what it
    reported: the device it used, and why it fell back to the CPU if it did."""
    with tempfile.TemporaryDirectory(prefix="riffkit-") as folder:
        report = Path(folder) / "report.json"
        status = subprocess.run([*command, "--device", device, "--report", str(report)],
                                text=True, **options).returncode
        try:
            return status, json.loads(report.read_text(encoding="utf-8"))
        except (OSError, ValueError):  # it stopped before choosing a device
            return status, {}


def separate_stems(audio_file: Path, output_dir: Path, model: str = STEM_MODEL, device: str = "auto",
                   used: dict | None = None) -> Path:
    """Separate audio_file into stems; return the folder containing the stem files.

    SCNet models run scnet_separate.py, anything else runs Demucs; both are
    child processes that write <output_dir>/<model>/<song>/*.wav. Stems are
    written as WAV so nothing is lost between separation and REAPER. The child
    falls back to the CPU if the GPU fails (stem_device.py). ``used``, if given,
    gets the device that made the stems and why it fell back.
    """
    print(f"Separating stems: {audio_file.name}  (model: {model})")

    if model in SCNET_MODELS:
        command = [sys.executable, str(SCNET_SCRIPT), "-n", model, "--out", str(output_dir), str(audio_file)]
        failure = "SCNet failed (see the error above)"
    else:
        print(DEMUCS_NOTICE)
        command = [sys.executable, str(DEMUCS_SCRIPT), "-n", model, "--out", str(output_dir), str(audio_file)]
        failure = "Demucs failed (see the error above)"
    status, report = _run_on_device(command, device)
    if _crashed(status) and report.get("device", "cpu") != "cpu":
        why = "The GPU driver stopped the separation"
        print(f"  {why}, so this song is split on the CPU instead.", flush=True)
        status, report = _run_on_device(command, "cpu")
        report["fell_back"] = why
    if used is not None:
        used.update(report)
    if status == -9:  # SIGKILL: Linux does this, with no message, when memory runs out
        raise RuntimeError("The system stopped the separation, most likely out of memory. "
                           "Close other programs, or use the smaller model: --stem-model scnet")
    if status != 0:
        raise RuntimeError(failure)

    stems_dir = output_dir / model / audio_file.stem
    if not stems_dir.exists():
        raise FileNotFoundError(
            f"Expected stems at {stems_dir} but it was not created."
        )

    stem_files = [
        path
        for path in stems_dir.iterdir()
        if path.suffix.lower() in {".wav", ".mp3", ".flac"}
    ]
    print(f"  Stems -> {stems_dir}")
    for f in sorted(stem_files):
        print(f"    {f.name}")

    return stems_dir


def use_existing_stems(stems_dir: Path) -> Path:
    """Check a folder of stems the user already has and report what goes where.

    Raises SystemExit with a clear message if the folder is missing, holds
    no audio files, or holds none riffkit can put on a stem track. Nothing in
    the folder is changed here.
    """
    import reaper_project

    stems_dir = Path(stems_dir).expanduser().resolve()
    if not stems_dir.is_dir():
        sys.exit(f"Error: --stems folder not found: {stems_dir}")
    audio = [p for p in stems_dir.iterdir()
             if p.is_file() and p.suffix.lower() in reaper_project.AUDIO_SUFFIXES]
    if not audio:
        sys.exit(f"Error: no audio files in {stems_dir} "
                 f"(looked for {', '.join(sorted(reaper_project.AUDIO_SUFFIXES))})")
    tracks, skipped = reaper_project.classify_stem_files(stems_dir)
    print(f"Using stems from: {stems_dir}  (no separation)")
    for name, path in tracks.items():
        print(f"    {path.name}  ->  {name}")
    for path, why in skipped:
        print(f"    skipped {path.name}: {why}")
    if not tracks:
        sys.exit(f"Error: none of the audio files in {stems_dir} is named like a stem "
                 "(vocals, drums, bass, guitar, keys, other ...)")
    return stems_dir


def probe_duration(audio_file: Path) -> float:
    """Return the duration of audio_file in seconds using ffprobe."""
    require_tool("ffprobe")
    result = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            str(audio_file),
        ],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        raise RuntimeError(f"ffprobe failed for {audio_file.name}: {result.stderr.strip()}")
    try:
        return float(result.stdout.strip())
    except ValueError as exc:
        raise RuntimeError(f"Could not read duration for {audio_file.name}") from exc


def detect_silence_intervals(
    audio_file: Path,
    silence_threshold_db: float,
    min_silence_seconds: float,
) -> list[tuple[float, float]]:
    """Return (start, end) pairs for detected silences."""
    require_tool("ffmpeg")
    result = subprocess.run(
        [
            "ffmpeg",
            "-hide_banner",
            "-nostats",
            "-i",
            str(audio_file),
            "-af",
            f"silencedetect=noise={silence_threshold_db}dB:d={min_silence_seconds}",
            "-f",
            "null",
            "-",
        ],
        capture_output=True,
        text=True,
    )
    stderr = result.stderr or ""
    silences: list[tuple[float, float]] = []
    current_start = None
    for line in stderr.splitlines():
        start_match = SILENCE_START_RE.search(line)
        if start_match:
            current_start = float(start_match.group(1))
            continue

        end_match = SILENCE_END_RE.search(line)
        if end_match:
            end = float(end_match.group(1))
            if current_start is None:
                duration = float(end_match.group(2))
                current_start = end - duration
            silences.append((current_start, end))
            current_start = None

    return silences


def build_song_segments(
    duration: float,
    silence_intervals: list[tuple[float, float]],
) -> list[tuple[float, float]]:
    """Convert silence intervals into song segments."""
    segments: list[tuple[float, float]] = []
    cursor = 0.0

    for silence_start, silence_end in silence_intervals:
        if silence_start > cursor:
            segments.append((cursor, silence_start))
        cursor = max(cursor, silence_end)

    if duration > cursor:
        segments.append((cursor, duration))

    return [(start, end) for start, end in segments if end - start > 1.0]


def build_song_segments_from_cues(
    duration: float,
    song_cues: list[tuple[float, str]],
) -> list[tuple[float, float, str]]:
    """Convert timestamped song cues into (start, end, title) segments."""
    seen_starts: set[float] = set()
    cues: list[tuple[float, str]] = []
    for start, title in sorted(song_cues, key=lambda item: item[0]):
        if start < 0 or start > duration:
            continue
        if start in seen_starts:
            continue
        seen_starts.add(start)
        cues.append((start, title))

    segments: list[tuple[float, float, str]] = []
    for i, (start, title) in enumerate(cues):
        end = cues[i + 1][0] if i + 1 < len(cues) else duration
        if end - start > 1.0:
            segments.append((start, end, title))

    return segments


def export_segment(
    audio_file: Path,
    dest_file: Path,
    start: float,
    end: float,
) -> None:
    """Export one segment using ffmpeg."""
    require_tool("ffmpeg")
    codec_args = []
    suffix = dest_file.suffix.lower()
    if suffix == ".mp3":
        codec_args = ["-c:a", "libmp3lame", "-q:a", "2"]
    elif suffix == ".wav":
        codec_args = ["-c:a", "pcm_s16le"]
    elif suffix == ".flac":
        import flac_songs
        codec_args = ["-vn", *flac_songs.codec_arguments(flac_songs.source_bits(audio_file))]

    result = subprocess.run(
        [
            "ffmpeg",
            "-hide_banner",
            "-nostats",
            "-y",
            "-ss",
            f"{start:.3f}",
            "-to",
            f"{end:.3f}",
            "-i",
            str(audio_file),
            *codec_args,
            str(dest_file),
        ],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        raise RuntimeError(f"ffmpeg failed while exporting {dest_file.name}: {result.stderr.strip()}")


def split_concert_into_songs(
    audio_file: Path,
    output_dir: Path,
    silence_threshold_db: float = -35.0,
    min_silence_seconds: float = 8.0,
    song_cues: list[tuple[float, str]] | None = None,
    song_titles: list[str] | None = None,
    end_time: float | None = None,
    song_segments: list[tuple[float, float, str]] | None = None,
    audio_format: str = "flac",
) -> Path:
    """Split a concert file into numbered song files using silence gaps.

    ``end_time`` only applies when ``song_cues`` are given: the last song
    stops there instead of running to the end of the file.

    ``song_segments`` gives (start, end, title) for each song outright. Used
    as given, so songs need not be back to back: whatever lies between one
    song's end and the next song's start is left out.

    ``audio_format`` is what the songs are written as, "flac" or "wav".
    """
    duration = probe_duration(audio_file)
    cue_limit = min(duration, end_time) if end_time else duration
    if song_segments:
        cue_segments = [
            (max(0.0, start), min(duration, end), title)
            for start, end, title in song_segments
            if min(duration, end) - max(0.0, start) > 1.0
        ]
    else:
        cue_segments = build_song_segments_from_cues(cue_limit, song_cues or [])
    if cue_segments:
        segments = cue_segments
        use_cues = True
    else:
        silences = detect_silence_intervals(audio_file, silence_threshold_db, min_silence_seconds)
        segments = build_song_segments(duration, silences)
        use_cues = False

    if use_cues:
        if len(segments) < 1:
            raise RuntimeError(
                "Could not find any valid timestamp cues in the sidecar text file."
            )
    elif len(segments) < 2:
        raise RuntimeError(
            "Could not find enough silence gaps to split the concert into songs. "
            "Try a higher --silence-threshold-db (such as -30) or a shorter "
            "--min-silence-seconds. If the show has no real pauses, use --setlist-mode "
            "or your own times with --boundaries."
        )

    split_dir = output_dir / f"{audio_file.stem}_songs"
    split_dir.mkdir(parents=True, exist_ok=True)

    import flac_songs
    earlier = {entry["file"] for entry in flac_songs.read_manifest(split_dir)}
    manifest = []
    output_suffix = f".{audio_format}"
    titles = song_titles or []

    print(f"Splitting concert: {audio_file.name}")
    print(f"  Output -> {split_dir}")
    if not use_cues and titles and len(titles) != len(segments):
        print(f"  WARNING: found {len(segments)} pieces but the song list has {len(titles)} titles.\n"
              f"  Titles are given in order, so they may be on the wrong songs. Check every file,\n"
              f"  or use --setlist-mode or your own times with --boundaries.")
    for i, segment in enumerate(segments, start=1):
        if use_cues:
            start, end, title = segment
        else:
            start, end = segment
            title = titles[i - 1] if i - 1 < len(titles) else f"song_{i:02d}"
        file_stem = f"{i:02d} - {sanitize_filename(title)}"
        song_name = f"{file_stem}{output_suffix}"
        dest_file = split_dir / song_name
        export_segment(audio_file, dest_file, start, end)
        manifest.append(
            {
                "index": i,
                "file": song_name,
                "title": title,
                "start_seconds": round(start, 3),
                "end_seconds": round(end, 3),
            }
        )
        print(f"  {song_name}  [{start:.1f}s -> {end:.1f}s]")

    (split_dir / "segments.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    # Cut before in another format: replaced, as it is in the same format.
    # Left there, a run on this folder would make two projects of the song.
    songs = {Path(entry["file"]).stem: entry["file"] for entry in manifest}
    for name in earlier:
        if Path(name).name == name and songs.get(Path(name).stem, name) != name:
            (split_dir / name).unlink(missing_ok=True)
    return split_dir


def split_concert_by_setlist(
    audio_file: Path,
    output_dir: Path,
    song_list_file: Path,
    transcript_file: Path | None = None,
    trust_feedback: bool | None = None,
    audio_format: str = "flac",
) -> Path:
    """Split a concert using the setlist to decide where each song starts.

    Unlike pause detection this places exactly one boundary per setlist song,
    so it copes with noisy breaks and songs that run into each other.
    ``trust_feedback`` None is the default, setlist_split.TRUST_FEEDBACK.
    """
    import setlist_split  # deferred: needs numpy

    if not song_list_file.exists():
        raise RuntimeError(f"Setlist mode needs a setlist file; not found: {song_list_file}")
    titles = setlist_split.parse_setlist(song_list_file)
    hints = setlist_split.parse_setlist_hints(song_list_file)
    if sum(1 for title in titles if not setlist_split.is_skip_entry(title)) < 2:
        raise RuntimeError(f"Setlist mode needs at least two song titles in {song_list_file}")

    transcript = None
    if transcript_file is not None:
        if not transcript_file.exists():
            raise RuntimeError(f"Transcript not found: {transcript_file}")
        transcript = setlist_split.load_transcript(transcript_file)
        print(f"Using transcript: {transcript_file}")
    else:
        print(
            "No --transcript given. Boundaries come from the audio only, so a quiet "
            "passage inside a song can be mistaken for a song break.\n"
            "  `riffkit transcribe <concert>` makes one."
        )

    skips = sum(1 for title in titles if setlist_split.is_skip_entry(title))
    skip_note = f" (+{skips} skip entries, no file written)" if skips else ""
    print(f"Setlist mode: {len(titles) - skips} songs{skip_note} from {song_list_file}")
    if trust_feedback is None:
        trust_feedback = setlist_split.TRUST_FEEDBACK
    split = setlist_split.detect_setlist_boundaries(audio_file, titles, transcript, hints=hints,
                                                    trust_feedback=trust_feedback)
    boundaries_text = setlist_split.format_boundaries(split)
    print("\nBoundaries:")
    print(boundaries_text)
    for note in split.notes:
        print(f"Note: {note}")
    print()

    split_dir = split_concert_into_songs(
        audio_file,
        output_dir,
        song_segments=split.segments(),
        audio_format=audio_format,
    )
    (split_dir / "boundaries.txt").write_text(boundaries_text + "\n", encoding="utf-8")
    print(f"\nTo change a time: edit {split_dir / 'boundaries.txt'} and rerun with\n"
          f"  --split-concert --boundaries <that file>")
    return split_dir


def split_concert_by_boundaries(audio_file: Path, output_dir: Path, boundaries_file: Path,
                                audio_format: str = "flac") -> Path:
    """Export song files straight from a boundaries file. No detection is run."""
    import setlist_split

    if not boundaries_file.exists():
        raise RuntimeError(f"Boundaries file not found: {boundaries_file}")
    segments = setlist_split.read_boundaries_file(boundaries_file)
    if not segments:
        raise RuntimeError(
            f"No song lines found in {boundaries_file}. Expected lines like: "
            "'1   0:17.7    5:21.7    ok     Song Title'"
        )
    print(f"Exporting {len(segments)} songs from {boundaries_file} (no detection)")
    return split_concert_into_songs(audio_file, output_dir, song_segments=segments, audio_format=audio_format)


def add_word_times(lyrics_json: Path, stems_dir: Path, device: str = "auto") -> None:
    """Give text lyrics (line times only) word times heard in the vocals stem."""
    import lyrics_source
    import reaper_project

    vocals = reaper_project.match_stem_files(stems_dir).get("Vocals")
    heard_json = stems_dir / "lyrics_heard.json"
    print("  Word times: hearing the vocals stem for word timing")
    if vocals is None or not transcribe_vocals(vocals, heard_json, device=device):
        print("  Word times: could not hear the vocals; lyrics have line times only")
        return
    heard_doc = json.loads(heard_json.read_text(encoding="utf-8"))
    heard = lyrics_source.heard_words(heard_doc)
    doc = json.loads(lyrics_json.read_text(encoding="utf-8"))
    doc["segments"], matched, spread = lyrics_source.add_word_times(doc.get("segments") or [], heard)
    levels = lyrics_source.vocal_levels(vocals)
    ended = 0
    if levels is not None:
        doc["segments"], ended = lyrics_source.end_lines_with_last_word(doc["segments"], heard_doc, levels)
    lyrics_json.write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")
    total = matched + spread
    print(f"  Word times: {matched} of {total} words took heard times, {spread} spread "
          f"between them")
    print(f"  Line ends: {ended} of {len(doc['segments'])} lines end with their last word, "
          "not at the next line")


def add_lyrics(audio_file: Path, stems_dir: Path, rpp_path: Path, args, extras: dict) -> Path | None:
    """Find or hear the lyrics, write lyrics.json and add a Lyrics track. extras:
    what else is in the project, for write_reaper_project. Returns lyrics.json,
    None when there are no lyrics."""
    import lyrics_edit
    import lyrics_source
    import reaper_project

    lyrics_json = stems_dir / "lyrics.json"
    if lyrics_edit.is_corrected(lyrics_json):
        print(f"  Lyrics: kept the ones you corrected with edit-lyrics. To start again, delete {lyrics_json}")
        finish_lyrics(audio_file, stems_dir, rpp_path, lyrics_json, extras)
        return lyrics_json
    segments, note = None, ""
    if args.lyrics_from != "hear":
        artist, title = args.artist, args.title
        if not (artist and title):
            tag_artist, tag_title = lyrics_source.read_tags(audio_file)
            artist, title = artist or tag_artist, title or tag_title
        try:
            duration = probe_duration(audio_file)
        except RuntimeError:
            duration = None
        segments, note = lyrics_source.find_lyrics(
            audio_file, args.lyrics_from, artist=artist, title=title, duration=duration
        )

    if segments:
        print(f"  Lyrics source: {note}")
        lyrics_json.write_text(json.dumps(
            {"schema": "riffkit-transcript-v1", "source": note, "segments": segments},
            ensure_ascii=False, indent=2), encoding="utf-8")
    elif args.lyrics_from in ("lrc", "lrclib"):
        print(f"  Lyrics: {note}; the project has no Lyrics track.")
        return None
    else:
        if note:
            print(f"  {note}")
        print("  Lyrics source: heard (transcribing the vocals stem)")
        vocals = reaper_project.match_stem_files(stems_dir).get("Vocals")
        if vocals is None:
            print("  No vocals stem found; skipping lyrics.")
            return None
        if not transcribe_vocals(vocals, lyrics_json, device=args.device):
            print("  Lyrics transcription failed; the project has no Lyrics track.")
            return None

    offset = args.lyrics_offset
    if offset is None and segments:
        # Looked-up lyrics: measure how far off this copy of the song is.
        vocals = reaper_project.match_stem_files(stems_dir).get("Vocals")
        if vocals is not None:
            offset, why = lyrics_source.measure_offset_from_audio(vocals, segments)
            print(f"  Lyrics offset: {why}" + ("; applied" if offset else "; none applied"))
    if offset:
        doc = json.loads(lyrics_json.read_text(encoding="utf-8"))
        doc["segments"] = lyrics_source.shift_segments(doc.get("segments") or [], offset)
        lyrics_json.write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"  Lyrics shifted by {offset:+g} s")

    if segments and not args.no_word_times:
        add_word_times(lyrics_json, stems_dir, args.device)
    finish_lyrics(audio_file, stems_dir, rpp_path, lyrics_json, extras)
    return lyrics_json


def finish_lyrics(audio_file: Path, stems_dir: Path, rpp_path: Path, lyrics_json: Path,
                  extras: dict) -> None:
    """Put lyrics.json on the project's Lyrics track."""
    import reaper_project
    import song_pages

    reaper_project.write_reaper_project(
        rpp_path, stems_dir, original=audio_file,
        lyrics=reaper_project.load_lyrics(lyrics_json), lyrics_file=song_pages.lyrics_file_name(rpp_path), **extras,
    )
    print(f"  Lyrics  -> {lyrics_json} (on the Lyrics track)")


def tell_pages(audio_file: Path, rpp_path: Path, lyrics_json: Path | None, chords) -> None:
    """Put the song's lyrics and chords on the TV and phone pages."""
    import riffkit_setup
    import song_pages

    songs_dir = riffkit_setup.songs_folder()
    if songs_dir is None:
        print("  TV and phone pages: not set up (riffkit setup-reaper)")
        return
    try:
        song_pages.put_on_pages(lyrics_json, songs_dir, song_pages.lyrics_file_name(rpp_path), audio_file.stem, chords)
        print("  TV and phone pages: ready; they show this song when its project is open")
    except OSError as error:
        print(f"  TV and phone pages: couldn't write to {songs_dir} ({error})")


def tune(audio_file: Path, stems_dir: Path, shift) -> float:
    """Say how far the song is from A=440, and return the shift asked for (0
    without --shift-pitch)."""
    import song_key
    import song_tuning

    tuning, found = song_tuning.hear(stems_dir, original=audio_file)
    print("  " + song_tuning.describe(tuning))
    print("  " + song_key.describe(found))
    if shift is None:
        print("\n".join("  " + line for line in song_tuning.offer(tuning, stems_dir, found.key).split("\n")))
        return 0.0
    pitch = song_tuning.choose(shift, tuning)
    print("  " + song_tuning.shifted_text(pitch))
    return pitch


def choose_my_part(args) -> list[str]:
    """The parts to mute, from --my-part or else the settings file. Stops the
    run, before anything slow, if they can't be muted."""
    import my_part
    import reaper_project

    where = "--my-part"
    try:
        if args.my_part is not None:
            parts = my_part.parse(args.my_part)
        else:
            parts = my_part.from_settings(my_part.settings_file())
            where = f"my_part in {my_part.settings_file()}"
    except ValueError as error:
        sys.exit(f"Error: {'--my-part: ' if args.my_part is not None else ''}{error}")
    stems = None
    if parts and args.stems:
        folder = Path(args.stems).expanduser()
        stems = reaper_project.match_stem_files(folder) if folder.is_dir() else None
        if not stems:
            return parts  # use_existing_stems says what is wrong with the folder
    problem = my_part.why_not(parts, model=args.stem_model, stems=stems)
    if problem:
        names = ", ".join(part.lower() for part in parts)
        sys.exit(f"Error: {where} ({names}): {problem}"
                 + ("" if args.my_part is not None else " To leave it out this time, add --my-part none."))
    return parts


def tell_my_part(parts, stems_dir: Path) -> list[str]:
    """Say which tracks open muted. A part the stems turn out not to have (a
    model Riffkit doesn't know) is left out: the slow work is already done."""
    import my_part
    import reaper_project

    tracks = reaper_project.match_stem_files(stems_dir)
    lost = my_part.missing(parts, tracks)
    if lost:
        print(f"  Your part: there is no {' or '.join(lost)} stem, so that isn't muted")
    parts = [part for part in parts if part not in lost]
    if parts:
        names = [track for track in tracks if any(track in my_part.muted(part, tracks) for part in parts)]
        print(f"  Your part: {', '.join(names)} (muted; press M on the track to hear it)")
    return parts


SETUP_COMMANDS = ("doctor", "setup-reaper")


def process_song(audio_file: Path, output_dir: Path, args, step=lambda text: None) -> Path:
    """One song to one REAPER project; returns the project's path. step() is
    told what is being done, for progress shown somewhere else."""
    # Step 1: Stem separation, or the stems the user already has
    if args.stems:
        stems_dir = use_existing_stems(Path(args.stems))
    else:
        step("Separating stems")
        output_dir.mkdir(parents=True, exist_ok=True)
        stems_dir = separate_stems(audio_file, output_dir, model=args.stem_model, device=args.device)

    # Step 2: Write a REAPER project with the stems and the original on tracks
    import reaper_project
    import song_pages
    import tempo_map

    step("Writing the project")
    rpp_path = stems_dir / f"{audio_file.stem}.RPP"
    muted = tell_my_part(args.my_part, stems_dir)
    pitch = tune(audio_file, stems_dir, args.shift_pitch)
    reaper_project.write_reaper_project(rpp_path, stems_dir, original=audio_file, pitch=pitch, my_part=muted)
    print(f"  Project -> {rpp_path}")

    # The project is finished by now, so nothing that goes wrong here can cost it.
    if not args.no_beats:
        import beats

        step("Finding the beats")
        beats.make(audio_file, stems_dir)
    grid = tempo_map.for_song(stems_dir, wanted=not args.no_beats)
    print("  Click: a muted Click track, and a one-bar count-in, off" if grid else
          "  Click: no Click track or count-in, because they need the song's beats (see Grid)")

    found_chords = []
    if not args.no_chords:
        import chords

        step("Finding the chords")
        found_chords = chords.make(audio_file, stems_dir, again=args.redo_chords)

    midi = None
    if args.midi:
        import midi_tracks

        step("Finding the notes")
        midi = midi_tracks.make(stems_dir, None if args.stems else args.stem_model)
    # What each project this run writes has beside the stems.
    extras = {"pitch": pitch, "my_part": muted, "midi": midi, "beats": grid, "chords": found_chords}
    shown = reaper_project.chords_at(found_chords, pitch)
    if midi or grid or shown:
        reaper_project.write_reaper_project(rpp_path, stems_dir, original=audio_file, **extras,
                                            lyrics_file=song_pages.lyrics_file_name(rpp_path) if shown else None)

    # Step 3: Lyrics (.lrc next to the song, LRCLIB, or heard from the vocals)
    #         on a Lyrics track
    lyrics_json = None
    if not args.no_lyrics:
        step("Finding and timing the lyrics")
        lyrics_json = add_lyrics(audio_file, stems_dir, rpp_path, args, extras)
    if lyrics_json or shown:
        tell_pages(audio_file, rpp_path, lyrics_json, shown)

    # Last, because it uses the lyrics, and puts regions in the finished project.
    import sections

    if not args.no_sections:
        step("Finding the sections")
    sections.make(stems_dir, rpp_path, wanted=not args.no_sections)
    return rpp_path


def add_to_project(parser, args, inputs: list[Path]) -> int:
    """--add-to: one song, made now or before, into a project the user has."""
    import add_tracks
    import usage_notice

    if len(inputs) > 1:
        parser.error("--add-to takes one song at a time")
    try:
        at = add_tracks.position(args.at or "cursor")
    except ValueError as error:
        parser.error(f"--at: {error}")
    audio_file, target = inputs[0], Path(args.add_to).expanduser().resolve()
    if not audio_file.exists():
        sys.exit(f"Error: file not found: {audio_file}")
    try:
        song = add_tracks.existing_song(audio_file)
        if song:
            add_tracks.check_target(target, song)
        else:
            output_dir = Path(args.output).expanduser().resolve() if args.output else target.parent / "Riffkit"
            folder = Path(args.stems).expanduser().resolve() if args.stems else output_dir / args.stem_model / audio_file.stem
            add_tracks.check_target(target, folder / f"{audio_file.stem}.RPP")
            args.my_part = choose_my_part(args)
            usage_notice.ensure_accepted()
            print(f"\nProcessing: {audio_file.name}\n")
            song = process_song(audio_file, output_dir, args)
        add_tracks.add(song, target, at)
    except add_tracks.AddError as error:
        sys.exit(f"Error: {error}")
    return 0


def main():
    # `riffkit doctor` and `riffkit setup-reaper` (riffkit_setup.py), and
    # `riffkit edit-lyrics` (lyrics_edit.py), `riffkit edit-chords`
    # (chords_edit.py), `riffkit shift-pitch`
    # (song_tuning.py), `riffkit rights` (usage_notice.py),
    # `riffkit setlist` (musicbrainz_setlist.py),
    # `riffkit transcribe` (concert_transcript.py), `riffkit batch` (concert_batch.py),
    # `riffkit compress` (flac_songs.py),
    # `riffkit app` (riffkit_app.py), `riffkit setup-menu` and
    # `riffkit remove-menu` (riffkit_menu.py); anything else is a song or
    # concert file, as before.
    if len(sys.argv) > 1 and sys.argv[1] in SETUP_COMMANDS:
        import riffkit_setup
        sys.exit(riffkit_setup.main(sys.argv[1:]))
    if len(sys.argv) > 1 and sys.argv[1] == "edit-lyrics":
        import lyrics_edit
        sys.exit(lyrics_edit.main(sys.argv[2:]))
    if len(sys.argv) > 1 and sys.argv[1] == "edit-chords":
        import chords_edit
        sys.exit(chords_edit.main(sys.argv[2:]))
    if len(sys.argv) > 1 and sys.argv[1] == "shift-pitch":
        import song_tuning
        sys.exit(song_tuning.main(sys.argv[2:]))
    if len(sys.argv) > 1 and sys.argv[1] == "rights":
        import usage_notice
        sys.exit(usage_notice.main(sys.argv[2:]))
    if len(sys.argv) > 1 and sys.argv[1] == "setlist":
        import musicbrainz_setlist
        sys.exit(musicbrainz_setlist.main(sys.argv[2:]))
    if len(sys.argv) > 1 and sys.argv[1] == "transcribe":
        import concert_transcript
        sys.exit(concert_transcript.main(sys.argv[2:]))
    if len(sys.argv) > 1 and sys.argv[1] == "batch":
        import concert_batch
        sys.exit(concert_batch.main(sys.argv[2:]))
    if len(sys.argv) > 1 and sys.argv[1] == "compress":
        import flac_songs
        sys.exit(flac_songs.main(sys.argv[2:]))
    if len(sys.argv) > 1 and sys.argv[1] == "app":
        import riffkit_app
        sys.exit(riffkit_app.main(sys.argv[2:]))
    if len(sys.argv) > 1 and sys.argv[1] in ("setup-menu", "remove-menu"):
        import riffkit_menu
        sys.exit(riffkit_menu.main(sys.argv[1:]))
    if len(sys.argv) == 3 and sys.argv[1] == "--job":  # from the REAPER action or the page
        import riffkit_batch
        sys.exit(riffkit_batch.run_job(Path(sys.argv[2]), run))
    if len(sys.argv) == 3 and sys.argv[1] == "--tracks":  # from the REAPER action
        import add_tracks
        sys.exit(add_tracks.give_tracks(Path(sys.argv[2])))
    code = run(sys.argv[1:])
    if code:
        sys.exit(code)


def _version() -> str:
    import musicbrainz_setlist
    return musicbrainz_setlist.version()


def run(argv: list[str], progress=None) -> int:
    """Everything but the subcommands. Returns the exit code. progress is a
    riffkit_batch.Progress when a script started the run."""
    import riffkit_batch
    import song_tuning
    import stem_device
    import usage_notice

    parser = argparse.ArgumentParser(
        description="Process one or more songs into practice-ready REAPER projects, one per song",
        epilog="`riffkit app` opens a page in your browser to do this without typing; "
               "`riffkit setup-menu` puts it in the applications menu (Linux). "
               "Setup: `riffkit doctor` checks this computer; `riffkit setup-reaper` "
               "puts the karaoke and phone-remote pages and the make-projects action into REAPER. "
               "`riffkit edit-lyrics <song folder>` fixes wrong words or line times. "
               "`riffkit edit-chords <song folder>` fixes wrong chords. "
               "`riffkit shift-pitch <song folder> SHIFT` changes the pitch shift later. "
               "`riffkit setlist \"<artist>\" <date>` gets a show's song order from MusicBrainz. "
               "`riffkit transcribe <concert>` makes the transcript for --setlist-mode. "
               "`riffkit batch <list.txt>` splits a list of concerts on YouTube, overnight (beta). "
               "`riffkit compress <folder>` turns WAV songs from earlier splits into FLAC. "
               f"{usage_notice.SHORT} `riffkit rights` shows the whole notice.",
    )
    parser.add_argument("--version", action="version", version=f"riffkit {_version()}")
    parser.add_argument(
        "audio_file", nargs="+",
        help="Song file (MP3, WAV, FLAC, …), several of them, or a folder of songs. "
             "With several, each gets its own project; if one fails the rest still run",
    )
    parser.add_argument(
        "--output", help="Output directory (default: ./projects, or with --add-to a folder "
                         "named Riffkit beside that project)",
    )
    parser.add_argument(
        "--add-to",
        metavar="PROJECT.RPP",
        help="Also put the song's tracks in a project you have, after its last track. Nothing in it "
             "is changed, and a copy of it is kept. For one song: a song file, or the folder or .RPP of "
             "a song Riffkit has done already, which isn't split again. For a project that is open, "
             "use the action in REAPER instead (see the README)",
    )
    parser.add_argument(
        "--at",
        metavar="PLACE",
        help="With --add-to: where the song starts in that project. start, cursor (the edit cursor "
             "when the project was last saved) or a time such as 1:30. Default: cursor",
    )
    parser.add_argument(
        "--no-lyrics", action="store_true", help="Skip lyrics entirely"
    )
    parser.add_argument(
        "--no-beats", action="store_true",
        help="Skip finding the song's beats and bars, which are saved as beats.json beside the stems. "
             "REAPER's grid then stays at 120 BPM instead of following the song, "
             "and there is no Click track or count-in",
    )
    parser.add_argument(
        "--no-chords", action="store_true",
        help="Skip finding the song's chords, which are saved as chords.json beside the stems",
    )
    parser.add_argument(
        "--no-sections", action="store_true",
        help="Don't suggest the song's parts as regions in the project, named A, B ... Regions that "
             "are in the project already stay",
    )
    parser.add_argument(
        "--redo-chords", action="store_true",
        help="Find the song's chords again, instead of keeping the ones from an earlier run. What you "
             "corrected with `riffkit edit-chords` is lost",
    )
    parser.add_argument(
        "--no-word-times", action="store_true",
        help="For looked-up lyrics, keep line times only (skip hearing the vocals "
             "for word-by-word timing)",
    )
    parser.add_argument(
        "--lyrics-from",
        choices=["auto", "lrc", "lrclib", "hear"],
        default="auto",
        help="Where lyrics come from: auto (a .lrc next to the song, else LRCLIB, "
             "else hear them), lrc, lrclib, or hear (transcribe the vocals). "
             "Default: auto",
    )
    parser.add_argument("--artist", help="Artist for the LRCLIB lookup (default: the file's tags)")
    parser.add_argument("--title", help="Song title for the LRCLIB lookup (default: the file's tags)")
    parser.add_argument(
        "--lyrics-offset",
        type=float,
        default=None,
        metavar="SECONDS",
        help="Shift every lyrics line by this many seconds (negative = earlier). "
             "Default: for looked-up lyrics, measured against the vocals; "
             "0 turns that off",
    )
    parser.add_argument(
        "--shift-pitch",
        type=song_tuning.shift_value,
        metavar="SHIFT",
        help="Play the project higher or lower than the recording, to match your guitar: "
             "a number of semitones (1 for a song played a half step down, -0.5 for half a "
             "semitone lower), or a440 to correct the offset from A=440 that Riffkit "
             "measures. Drums aren't shifted and the stem files don't change. Default: no "
             "shift. Change it later with `riffkit shift-pitch`",
    )
    parser.add_argument(
        "--stems",
        metavar="DIR",
        help="Use the stems already in DIR (from Moises, LALAL.AI, Music.AI, an earlier "
             "run ...) instead of separating the song. audio_file is still the original "
             "mix (the Original track, lyrics lookup and tags). Files are matched by name "
             "(vocals, drums, bass, guitar, keys/piano, other); instrumental, no_vocals "
             "and similar mixes are skipped. riffkit writes into DIR only what it writes "
             "next to stems anyway: the .RPP project, the beats (beats.json), the chords (chords.json), the lyrics files "
             "(lyrics.json, lyrics_heard.json) and, if the mix isn't a format REAPER reads, original.wav. "
             "Not with --split-concert",
    )
    parser.add_argument(
        "--my-part",
        metavar="PART",
        help="The part you play: its stem is muted when the project opens, and the rest play. "
             "vocals, drums, bass or other; guitar and keys (piano) too when there are such "
             "stems. Several: bass,vocals. To set it once, put a line like `my_part: bass` in "
             "config.yaml in Riffkit's settings folder (see the README); then `--my-part none` "
             "leaves it out for one run. Default: only the original mix is muted",
    )
    parser.add_argument(
        "--midi",
        action="store_true",
        help="Also write the notes heard in the vocals, bass and guitar stems, each on a MIDI track "
             "right under its stem. They are a draft to correct by ear, and silent until you put an "
             "instrument on the track. Works with --stems too. The default stem model makes no guitar "
             "stem, so then there is no Guitar MIDI. Default: off",
    )
    parser.add_argument(
        "--stem-model",
        default=None,
        help=f"Stem separation model (default: {STEM_MODEL}). scnet is the faster SCNet. "
             "htdemucs_6s adds guitar and piano stems (on Guitar and Keys tracks). "
             "Demucs models (htdemucs, htdemucs_ft, htdemucs_6s) are still available; "
             "their weights are for research and personal use only",
    )
    parser.add_argument(
        "--device",
        choices=stem_device.CHOICES,
        default=None,
        help="What splits the stems and hears the lyrics: auto (the default) uses an NVIDIA GPU "
             "(cuda) or Apple Silicon's (mps) if PyTorch finds one, and the CPU otherwise. If the "
             "GPU fails, the CPU does it. Lyrics can't use Apple Silicon's GPU",
    )
    parser.add_argument(
        "--split-concert",
        action="store_true",
        help="(beta) Split a long concert recording into separate song files, then stop; "
             "run riffkit on each song file afterwards. Finds songs by the silent pauses "
             "between them, or see --setlist-mode and --boundaries. Shows where songs run "
             "together without a pause can get song starts and ends wrong, so listen to "
             "each file",
    )
    parser.add_argument(
        "--format",
        choices=("flac", "wav"),
        default=None,
        help="With --split-concert: what the song files are written as. flac (the default) sounds "
             "the same as wav and is smaller",
    )
    parser.add_argument(
        "--silence-threshold-db",
        type=float,
        default=-35.0,
        help="Silence threshold in dB for concert splitting (beta; default: -35.0)",
    )
    parser.add_argument(
        "--min-silence-seconds",
        type=float,
        default=8.0,
        help="Minimum silence length in seconds for concert splitting (beta; default: 8.0)",
    )
    parser.add_argument(
        "--song-list",
        help="Sidecar text file with one song title per line, in order. "
             "`riffkit setlist` can make one for some shows",
    )
    parser.add_argument(
        "--setlist-mode",
        action="store_true",
        help="(beta) With --split-concert and --song-list: find one boundary per setlist "
             "song from the audio itself, instead of relying on silent gaps. Give it a "
             "--transcript too: without one, titles can land on the wrong songs",
    )
    parser.add_argument(
        "--boundaries",
        help="(beta) With --split-concert: export songs straight from a boundaries file "
             "(start and end per song), without running any detection",
    )
    parser.add_argument(
        "--transcript",
        help="(beta) Whisper JSON transcript of the concert (word timestamps), used by "
             "--setlist-mode to keep each title on the right song",
    )
    parser.add_argument(
        "--trust-feedback",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="(beta) With --setlist-mode: end a song where guitar feedback seems to take over, "
             "and mark it CHECK. This is the default. It was fitted to one concert, and on another "
             "it could cut a song short; --no-trust-feedback leaves the end where it was and only "
             "marks the song CHECK",
    )

    args = parser.parse_intermixed_args(argv)  # songs may come before and after options
    if args.stems and (args.split_concert or args.setlist_mode or args.boundaries):
        parser.error("--stems builds one song from stems you already have; "
                     "it can't be combined with concert splitting (--split-concert, "
                     "--setlist-mode, --boundaries)")
    if args.trust_feedback is not None and not (args.split_concert and args.setlist_mode and not args.boundaries):
        parser.error(f"--{'' if args.trust_feedback else 'no-'}trust-feedback only works with "
                     "--split-concert --setlist-mode")
    if args.format is not None and not args.split_concert:
        parser.error("--format only works with --split-concert")
    args.format = args.format or "flac"
    if args.my_part is not None and args.split_concert:
        parser.error("--my-part is for making projects; --split-concert only cuts the concert into "
                     "song files. Give it when you run riffkit on those")
    if args.midi and args.split_concert:
        parser.error("--midi is for making projects; --split-concert only cuts the concert into "
                     "song files. Give it when you run riffkit on those")
    if args.stems and args.stem_model:
        print("Note: --stem-model is ignored with --stems (nothing is separated).")
    if args.device and args.split_concert:
        print("Note: --device is ignored with --split-concert (nothing is separated).")
    elif args.device and args.stems and args.no_lyrics:
        print("Note: --device is ignored with --stems and --no-lyrics (nothing is separated or heard).")
    if args.at is not None and args.add_to is None:
        parser.error("--at only works with --add-to")
    if args.add_to is not None and args.split_concert:
        parser.error("--add-to is for one song; --split-concert only cuts the concert into song files")
    args.stem_model = args.stem_model or STEM_MODEL
    args.device = args.device or "auto"

    inputs = [Path(name).expanduser().resolve() for name in args.audio_file]
    if args.add_to is not None:
        return add_to_project(parser, args, inputs)
    args.output = args.output or "./projects"
    several = progress is not None or len(inputs) > 1 or inputs[0].is_dir()
    if several:
        refused = riffkit_batch.one_song_options(args)
        if refused:
            parser.error(f"{', '.join(refused)}: for one song (or one concert) at a time, "
                         "not several songs or a folder")
        songs = riffkit_batch.expand_inputs(inputs)
        if not songs:
            sys.exit(f"Error: no songs found in {', '.join(str(p) for p in inputs)}")
    elif not inputs[0].exists():
        print(f"Error: file not found: {inputs[0]}", file=sys.stderr)
        sys.exit(1)

    args.my_part = [] if args.split_concert else choose_my_part(args)

    usage_notice.ensure_accepted()

    output_dir = Path(args.output).expanduser().resolve()
    if several:
        print(f"\nSongs:  {len(songs)}\nOutput: {output_dir}")
        return riffkit_batch.make_projects(
            songs, output_dir, lambda song, out, step: process_song(song, out, args, step), progress)

    audio_file = inputs[0]
    print(f"\nProcessing: {audio_file.name}")
    if args.stems:
        # Everything goes beside the given stems; --output isn't used.
        print(f"Output:     beside the stems in {Path(args.stems).expanduser().resolve()}\n")
    else:
        output_dir.mkdir(parents=True, exist_ok=True)
        print(f"Output:     {output_dir}\n")

    if args.split_concert:
        print(SPLIT_BETA_NOTICE)
        song_list_file = Path(args.song_list).expanduser().resolve() if args.song_list else audio_file.with_suffix(".txt")
        if args.boundaries:
            split_concert_by_boundaries(
                audio_file, output_dir, Path(args.boundaries).expanduser().resolve(),
                audio_format=args.format,
            )
            return 0
        if args.setlist_mode:
            print(SPLIT_EDGES_NOTICE + "\n")
            split_concert_by_setlist(
                audio_file,
                output_dir,
                song_list_file,
                Path(args.transcript).expanduser().resolve() if args.transcript else None,
                trust_feedback=args.trust_feedback,
                audio_format=args.format,
            )
            return 0
        song_cues = parse_song_cues(song_list_file) if song_list_file.exists() else []
        song_titles = parse_song_titles(song_list_file) if song_list_file.exists() and not song_cues else []
        if song_cues:
            print(f"Using timestamp cues from: {song_list_file}")
        else:
            print(SPLIT_EDGES_NOTICE + "\n")
            if song_titles:
                print(f"Using song titles from: {song_list_file}")
        split_concert_into_songs(
            audio_file,
            output_dir,
            silence_threshold_db=args.silence_threshold_db,
            min_silence_seconds=args.min_silence_seconds,
            song_cues=song_cues,
            song_titles=song_titles,
            audio_format=args.format,
        )
        return 0

    rpp_path = process_song(audio_file, output_dir, args)
    print(f"""
Done!
  Stems:    {rpp_path.parent}
  Project:  {rpp_path}

Open {rpp_path.name} in REAPER. Each stem is on its own track, the lyrics
are on the Lyrics track under Vocals, and the original mix is on a muted
last track.
""")
    return 0


if __name__ == "__main__":
    main()
