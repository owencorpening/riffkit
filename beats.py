"""Where the beats and the bars are: beats.json, beside a song's lyrics.json.

    {"version": 1, "steady": true, "beats": [{"time": 0.52, "beat": 1}, {"time": 1.03, "beat": 2}]}

Times are seconds from the start of the song. Beat 1 is a downbeat, the first
beat of a bar. When no steady beat was found, "steady" is false and the list
is empty. The project's grid follows them (tempo_map.py).

The original mix goes through the small Beat This! model, whose code is in
third_party/beat_this. The model (8 MB) isn't in this repository: it is
downloaded on first use and refused if its SHA-256 isn't the pinned one. It
runs in a process of its own, so that its memory is free again for the lyrics
and nothing that goes wrong in it can cost the project. How often it is right:
docs/evaluations/beats.md.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import subprocess
import sys
import urllib.request
from collections import Counter
from pathlib import Path
from typing import NamedTuple

FILE_NAME = "beats.json"
VERSION = 1

MODEL_URL = "https://cloud.cp.jku.at/public.php/dav/files/7ik4RrBKTS273gp/small0.ckpt"
MODEL_SHA256 = "6074be2c4d490c5f6101fcc374a1ec72ae93456e23bb6019783b849f5dc7d47b"
USER_AGENT = "riffkit (https://github.com/owencorpening/riffkit)"

SAMPLE_RATE = 22050
CHUNK, BORDER = 1500, 6     # frames the model hears at once (30 s), and what is cut off each end; the authors' own
SILENCE = 1e-4              # a song that never gets louder than this (-80 dB) has no beats
MIN_BEATS = 8
MIN_BARS = 2
NEAR = 0.15                 # a beat is steady if its length is this close to that of the ones around it
AROUND = 4                  # beats on each side
MIN_STEADY = 0.7            # share of the beats that have to be
MIN_SURE = 0.8              # how likely the model has to find the middle one of its downbeats


class Beat(NamedTuple):
    time: float   # seconds
    beat: int     # 1 is a downbeat


class ReadError(Exception):
    """A beats.json that can't be used."""


# --- the file ---

def read(path: Path) -> list[Beat]:
    """The beats in a beats.json; none when no steady beat was found."""
    try:
        doc = json.loads(path.read_text(encoding="utf-8-sig"))
        if doc["version"] != VERSION:
            raise ReadError(f"{path} is version {doc['version']}, and this Riffkit reads version {VERSION}")
        found = [Beat(float(b["time"]), int(b["beat"])) for b in doc["beats"]] if doc["steady"] else []
    except OSError as error:
        raise ReadError(f"can't read {path}: {error.strerror}") from None
    except (ValueError, KeyError, TypeError):
        raise ReadError(f"{path} isn't a riffkit beats file") from None
    if any(not math.isfinite(b.time) or b.time < 0 or b.beat < 1 for b in found):
        raise ReadError(f"{path} has a beat with a time below 0 or a number below 1")
    if any(b.time <= a.time for a, b in zip(found, found[1:])):
        raise ReadError(f"{path} has beats that aren't in time order")
    return found


def write(path: Path, found: list[Beat]) -> None:
    rows = ",\n".join(f'  {{"time": {b.time:.2f}, "beat": {b.beat}}}' for b in found)
    text = f'{{"version": {VERSION}, "steady": {"true" if found else "false"}, "beats": [' + (f"\n{rows}\n" if rows else "") + "]}\n"
    part = path.with_name(f"{path.name}.{os.getpid()}.part")
    try:
        part.write_text(text, encoding="utf-8")
        part.replace(path)
    finally:
        part.unlink(missing_ok=True)


# --- finding them ---

def model_file() -> Path:
    base = os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache"
    return Path(base) / "riffkit" / "beat-this" / "small0.ckpt"


def fetch_model() -> Path:
    """The model's path, downloaded first if it isn't there."""
    path = model_file()
    if path.exists() and hashlib.sha256(path.read_bytes()).hexdigest() == MODEL_SHA256:
        return path
    print("  Downloading the Beat This! model (8 MB)", flush=True)
    request = urllib.request.Request(MODEL_URL, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            data = response.read()
    except OSError as error:
        raise RuntimeError(f"couldn't download the Beat This! model ({error})") from None
    digest = hashlib.sha256(data).hexdigest()
    if digest != MODEL_SHA256:
        raise RuntimeError(f"the Beat This! model that was downloaded has SHA-256 {digest}, not the pinned one; refusing it")
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(f"{path.name}.{os.getpid()}.part")
    part.write_bytes(data)
    part.replace(path)
    return path


class Heard(NamedTuple):
    beats: list[float]            # seconds
    beat_chances: list[float]     # how likely the model finds each, from 0 to 1
    downbeats: list[float]
    downbeat_chances: list[float]


def hear_each(samples) -> Heard:
    """Every beat and downbeat the model finds, and how likely it finds each.
    samples: mono, at 22050 Hz."""
    import torch

    from third_party.beat_this import inference

    model = inference.load_model(fetch_model())
    with torch.inference_mode():
        spect = inference.log_mel_spect(torch.tensor(samples))
        found = inference.split_predict_aggregate(spect, CHUNK, BORDER, "keep_first", model)

    def seconds_and_chances(frames, kind):
        return ([float(frame) / inference.FPS for frame in frames],
                [float(torch.sigmoid(found[kind][round(float(frame))])) for frame in frames])

    frames, downbeats = inference.pick_peaks(found["beat"], found["downbeat"])
    return Heard(*seconds_and_chances(frames, "beat"), *seconds_and_chances(downbeats, "downbeat"))


def hear(samples) -> tuple[list[float], list[float], float]:
    """The times of the beats, those of the downbeats, and how sure the model
    is of the downbeats, from 0 to 1. samples: mono, at 22050 Hz."""
    heard = hear_each(samples)
    chances = sorted(heard.downbeat_chances)
    return heard.beats, heard.downbeats, chances[len(chances) // 2] if chances else 0.0


def is_steady(times: list[float]) -> bool:
    """Whether most beats are about as long as the ones around them. The tempo
    may drift, and a few gaps or stray beats are fine."""
    lengths = [b - a for a, b in zip(times, times[1:])]
    if len(times) < MIN_BEATS:
        return False
    good = 0
    for i, length in enumerate(lengths):
        near = sorted(lengths[max(0, i - AROUND):i + AROUND + 1])
        good += abs(length / near[len(near) // 2] - 1) <= NEAR
    return good >= MIN_STEADY * len(lengths)


def count(times: list[float], downbeats: list[float]) -> list[Beat]:
    """Number the beats within their bars. Where the model missed a downbeat,
    so that a bar seems two or more bars long, the count starts again at 1."""
    starts = [i for i, time in enumerate(times) if time in set(downbeats)]
    if len(starts) < MIN_BARS:
        return []
    sizes = [b - a for a, b in zip(starts, starts[1:])]
    usual = Counter(sizes).most_common(1)[0][0]
    numbers = [(i - starts[0]) % usual + 1 for i in range(starts[0])]  # the pickup
    for size in sizes:
        numbers += [i % usual + 1 if size % usual == 0 else i + 1 for i in range(size)]
    numbers += [i % usual + 1 for i in range(len(times) - starts[-1])]
    return [Beat(round(time, 2), number) for time, number in zip(times, numbers)]


def find_in(samples) -> list[Beat]:
    """The beats in a sound; none when it has no steady beat. samples: as for hear()."""
    import numpy as np

    if len(samples) < SAMPLE_RATE or float(np.abs(samples).max()) < SILENCE:
        return []
    times, downbeats, sure = hear(samples)
    # With no beat to hear, the model still makes one up, but it isn't sure of the bars.
    return count(times, downbeats) if sure >= MIN_SURE and is_steady(times) else []


def find(audio_file: Path) -> list[Beat]:
    import setlist_split

    return find_in(setlist_split.load_mono_audio(audio_file, SAMPLE_RATE).copy())


# --- in a run ---

def describe(found: list[Beat]) -> str:
    if not found:
        return "Beats: no steady beat found"
    lengths = sorted(b.time - a.time for a, b in zip(found, found[1:]))
    bars = sum(b.beat == 1 for b in found)
    usual = Counter(b.beat for a, b in zip(found[1:], found) if a.beat == 1).most_common(1)[0][0]
    return (f"Beats: {len(found)} beats in {bars} bars, mostly {usual} to the bar, "
            f"about {60 / lengths[len(lengths) // 2]:.0f} a minute")


def make(audio_file: Path, stems_dir: Path) -> None:
    """Write beats.json into stems_dir, and say in one line how that went. It
    never raises: the project is worth more than the beats. A file that is
    there already is kept, because the user may have corrected it."""
    path = stems_dir / FILE_NAME
    if path.exists():
        try:
            kept = "kept the ones" if read(path) else "kept \"no steady beat\" as it stands"
            print(f"  Beats: {kept} in {FILE_NAME}. To find them again, delete {path}")
        except ReadError as error:
            print(f"  Beats: {error}. It was left as it is; correct it, or delete it to find them again")
        return
    sys.stdout.flush()
    try:
        result = subprocess.run([sys.executable, str(Path(__file__).resolve()), str(audio_file), str(path)],
                                stdin=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True,
                                encoding="utf-8", errors="replace")
    except OSError as error:
        print(f"  Beats: not found, {error}")
        return
    if result.returncode == -9:  # SIGKILL: Linux does this, with no message, when memory runs out
        print("  Beats: not found, the system stopped it, most likely out of memory")
    elif result.returncode:
        reason = (result.stderr.strip().splitlines() or [f"it stopped with code {result.returncode}"])[-1]
        print(f"  Beats: not found, {reason}")


def main(argv: list[str]) -> int:
    """beats.py <song> <beats.json>, from make()."""
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")
    try:
        found = find(Path(argv[0]))
        write(Path(argv[1]), found)
    except Exception as error:
        print(" ".join(str(error).split()) or type(error).__name__, file=sys.stderr)
        return 1
    print("  " + describe(found), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
