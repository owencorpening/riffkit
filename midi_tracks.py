"""--midi: the notes of the bass, guitar and vocal stems, as MIDI tracks.

Each stem goes through Spotify's Basic Pitch model, and its notes land on a
track right under it: Bass, then Bass MIDI. It is a draft to correct by ear.

The notes are written into the .RPP itself, not into a .mid beside it. They
can be edited in REAPER at once, there is no file to lose when the folder is
moved, and no tempo to be asked about on import. The item is told to ignore the
project's tempo, so its notes stay on the audio when that is changed.

The model runs with onnxruntime, which faster-whisper needs anyway. The code
that turns its output into notes is in third_party/basic_pitch. The model
(0.2 MB) isn't in this repository: it is downloaded on first use and refused
if its SHA-256 isn't the pinned one. No separation model is needed.
"""

from __future__ import annotations

import hashlib
import os
import urllib.request
from pathlib import Path
from typing import NamedTuple

MODEL_URL = ("https://raw.githubusercontent.com/spotify/basic-pitch/9991303bba609a3b93089d13ec80d1d495083596/"
             "basic_pitch/saved_models/icassp_2022/nmp.onnx")  # v0.4.0
MODEL_SHA256 = "2c3c1d144bfa61ad236e92e169c13535c880469a12a047d4e73451f2c059a0ec"
USER_AGENT = "riffkit (https://github.com/owencorpening/riffkit)"

# The stems that get a MIDI track, and the lowest and highest note looked for
# in each, in Hz. Outside it there is only hum, bleed and overtones.
RANGES = {
    "Vocals": (65.0, 1400.0),
    "Bass": (27.5, 500.0),
    "Guitar": (60.0, 1400.0),
}
# Basic Pitch's own defaults.
ONSET_THRESHOLD = 0.5
FRAME_THRESHOLD = 0.3
MIN_NOTE_FRAMES = 11  # 128 ms
SILENCE = 1e-4        # a stem that never gets louder than this (-80 dB) has no notes
# An overtone of a note, which the model sometimes hears as a note of its own:
# it sits this many semitones above, starts with it, doesn't outlast it, and is
# much weaker. An octave that is played on purpose is about as strong.
OVERTONES = (12, 19, 24, 28, 31)
OVERTONE_STRENGTH = 0.6
OVERTONE_START, OVERTONE_END = 0.12, 0.05  # seconds
BATCH = 16            # windows of 2 seconds; more takes memory and saves little time


class Note(NamedTuple):
    start: float     # seconds
    end: float
    pitch: int       # MIDI number: 60 is middle C
    velocity: int    # 1 to 127


def track_name(stem: str) -> str:
    return f"{stem} MIDI"


def model_file() -> Path:
    base = os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache"
    return Path(base) / "riffkit" / "basic-pitch" / "nmp.onnx"


def fetch_model() -> Path:
    """The model's path, downloaded first if it isn't there."""
    path = model_file()
    if path.exists() and hashlib.sha256(path.read_bytes()).hexdigest() == MODEL_SHA256:
        return path
    print("  Downloading the Basic Pitch model (0.2 MB)", flush=True)
    request = urllib.request.Request(MODEL_URL, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            data = response.read()
    except OSError as error:
        raise RuntimeError(f"couldn't download the Basic Pitch model ({error})") from None
    digest = hashlib.sha256(data).hexdigest()
    if digest != MODEL_SHA256:
        raise RuntimeError(f"the Basic Pitch model that was downloaded has SHA-256 {digest}, not the pinned one; refusing it")
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(f"{path.name}.{os.getpid()}.part")
    part.write_bytes(data)
    part.replace(path)
    return path


def _run_model(samples):
    """The model's note and onset strengths, one row per 12 ms and one column per piano key."""
    import numpy as np
    import onnxruntime

    from third_party.basic_pitch import inference

    session = onnxruntime.InferenceSession(str(fetch_model()), providers=["CPUExecutionProvider"])
    padded = np.concatenate([np.zeros(inference.OVERLAP_LEN // 2, dtype=np.float32), samples])
    windows = [window for window, _ in inference.window_audio_file(padded, inference.HOP_SIZE)]
    notes, onsets = [], []
    for i in range(0, len(windows), BATCH):
        found = session.run(["StatefulPartitionedCall:1", "StatefulPartitionedCall:2"],
                            {"serving_default_input_2:0": np.stack(windows[i:i + BATCH]).astype(np.float32)})
        notes.append(found[0])
        onsets.append(found[1])
    return tuple(inference.unwrap_output(np.concatenate(part), len(samples), inference.OVERLAPPING_FRAMES,
                                         inference.HOP_SIZE) for part in (notes, onsets))


def without_overtones(notes: list[Note]) -> list[Note]:
    def is_overtone(note: Note) -> bool:
        return any(note.pitch - low.pitch in OVERTONES
                   and note.velocity <= OVERTONE_STRENGTH * low.velocity
                   and abs(note.start - low.start) <= OVERTONE_START
                   and note.end <= low.end + OVERTONE_END for low in notes)

    return [note for note in notes if not is_overtone(note)]


def listen(audio_file: Path, kind: str) -> list[Note]:
    """The notes in one stem, in time order. kind is Vocals, Bass or Guitar."""
    import numpy as np

    import setlist_split
    from third_party.basic_pitch import note_creation
    from third_party.basic_pitch.constants import AUDIO_SAMPLE_RATE

    samples = setlist_split.load_mono_audio(audio_file, AUDIO_SAMPLE_RATE)
    if float(np.abs(samples).max(initial=0.0)) < SILENCE:
        return []
    frames, onsets = _run_model(samples)
    if len(frames) < 3:
        return []
    low, high = RANGES[kind]
    found = note_creation.output_to_notes_polyphonic(
        frames, onsets, onset_thresh=ONSET_THRESHOLD, frame_thresh=FRAME_THRESHOLD, min_note_len=MIN_NOTE_FRAMES,
        infer_onsets=True, min_freq=low, max_freq=high)
    times = note_creation.model_frames_to_time(len(frames) + 1)
    notes = sorted(Note(max(0.0, float(times[start])), float(times[end]), int(pitch),
                        min(127, max(1, round(127 * float(strength)))))
                   for start, end, pitch, strength in found)
    return without_overtones(notes)


def _why_no_guitar(stems, model: str | None) -> str:
    if model is None:
        return "there is no guitar stem in that folder"
    if "Other" in stems:
        return f"{model} makes no guitar stem; the guitar is in Other, mixed with everything else there"
    return f"{model} made no guitar stem"


def make(stems_dir: Path, model: str | None = None) -> dict[str, list[Note]]:
    """The notes of each stem that has any, by stem track name, and says what
    it did. model is the one that separated the song; None for stems the user
    already had. A stem that fails is reported and left out."""
    import reaper_project

    stems = reaper_project.match_stem_files(stems_dir)
    chosen = {name: path for name, path in stems.items() if name.split(" ")[0] in RANGES}
    tracks: dict[str, list[Note]] = {}
    for name, path in chosen.items():
        try:
            notes = listen(path, name.split(" ")[0])
        except Exception as error:  # a draft of the notes isn't worth losing the project for
            reason = " ".join(str(error).split()) or type(error).__name__
            print(f"  {track_name(name)}: left out, {reason}")
            continue
        if notes:
            tracks[name] = notes
            print(f"  {track_name(name)}: {len(notes)} note{'' if len(notes) == 1 else 's'} (a draft: correct it by ear)")
        else:
            print(f"  {track_name(name)}: left out, no notes heard in {path.name}")
    if not any(name.split(" ")[0] == "Guitar" for name in chosen):
        print(f"  Guitar MIDI: none, because {_why_no_guitar(stems, model)}")
    return tracks
