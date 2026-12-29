"""
`riffkit transcribe`: the transcript of a whole concert that --setlist-mode
reads.

    riffkit transcribe concert.mp3                  (writes concert.json beside it)
    riffkit transcribe concert.mp3 show.json --model small --chunk-minutes 10

Transcribing a whole concert at once runs out of memory, so faster-whisper gets
it in pieces, and the times are moved back to the concert's own. After every
piece the work so far is saved in <output>.unfinished. If the run stops, the
same command goes on after the last finished piece. The transcript itself is
written once, at the end, so it is never half a concert.

Transcripts of recordings stay on this computer: never commit or upload them.
"""

from __future__ import annotations

import argparse
import errno
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import stem_device

SR = 16000
MODEL = "small"
CHUNK_MINUTES = 10.0
# A last piece shorter than this is joined to the one before it. Whisper makes up
# words for a second of sound, and faster-whisper 1.2.1 fails on 0.01 seconds.
SHORTEST_PIECE = 60 * SR
SHORTEST_CONCERT = SR
# Measured with `small` on the computer in README's "Tested on": 51 minutes for 90.
MINUTES_PER_MINUTE = 51 / 90
# A 90-minute transcript is well under 1 MB. While saving there are two copies.
SPACE_NEEDED = 20_000_000
FULL = {errno.ENOSPC, getattr(errno, "EDQUOT", errno.ENOSPC)}


class TranscribeError(Exception):
    """Something to tell the user, in one or two lines."""


def load_audio(audio: Path):
    """The recording as 16 kHz mono samples."""
    import numpy as np

    command = ["ffmpeg", "-nostdin", "-v", "error", "-i", str(audio), "-ac", "1", "-ar", str(SR), "-f", "f32le", "-"]
    raw = bytearray()
    with tempfile.TemporaryFile() as errors:
        try:
            process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=errors)
        except FileNotFoundError:
            raise TranscribeError("ffmpeg isn't installed, or isn't on the PATH. `riffkit doctor` says how to get it.") from None
        with process:
            while block := process.stdout.read(1 << 20):
                raw += block
        errors.seek(0)
        said = errors.read().decode("utf-8", "replace").strip().splitlines()
    if process.returncode != 0:
        raise TranscribeError(f"ffmpeg can't read {audio.name}: {said[-1] if said else f'exit code {process.returncode}'}")
    samples = np.frombuffer(raw, dtype=np.float32)
    if len(samples) < SHORTEST_CONCERT:
        raise TranscribeError(f"There is less than a second of sound in {audio.name}.")
    return samples


def pieces(done: int, total: int, size: int) -> list[tuple[int, int]]:
    """Where each piece that is left starts and ends, in samples."""
    starts = list(range(done, total, size))
    if len(starts) > 1 and total - starts[-1] < SHORTEST_PIECE:
        starts.pop()
    return list(zip(starts, starts[1:] + [total]))


def clock(seconds: float) -> str:
    return f"{int(seconds // 60):02d}:{seconds % 60:06.3f}"


def minutes(seconds: float) -> str:
    n = max(1, round(seconds / 60))
    return "1 minute" if n == 1 else f"{n} minutes"


def fingerprint(audio: Path) -> str:
    digest = hashlib.sha256()
    with open(audio, "rb") as f:
        while block := f.read(1 << 20):
            digest.update(block)
    return digest.hexdigest()


def write_json(path: Path, data: dict) -> None:
    """All of it or nothing: a stop halfway leaves the file that was there."""
    part = path.with_name(f"{path.name}.{os.getpid()}.part")
    try:
        with open(part, "w", encoding="utf-8") as f:
            json.dump(data, f)
            f.flush()
            os.fsync(f.fileno())
        os.replace(part, path)
    finally:
        part.unlink(missing_ok=True)


def read_progress(path: Path, job: dict) -> dict | None:
    """The work of an earlier run on the same recording, or None."""
    try:
        saved = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except ValueError:
        saved = None
    again = "To start over, add --force."
    if not isinstance(saved, dict) or not isinstance(saved.get("segments"), list) or not isinstance(saved.get("done"), int):
        raise TranscribeError(f"{path} isn't work that Riffkit can go on with. {again}")
    if saved.get("sha256") != job["sha256"]:
        raise TranscribeError(f"{path} is unfinished work on another recording. Give this one another output file. {again}")
    if saved.get("model") != job["model"]:
        raise TranscribeError(f"{path} was made with another model. To go on with it, use --model {saved.get('model')}. {again}")
    return saved


def load_model(name: str, device: str = "cpu", compute_type: str = "int8"):
    os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")  # Windows: no symlinks without Developer Mode
    from faster_whisper import WhisperModel  # deferred: heavy import

    try:
        return WhisperModel(name, device=device, compute_type=compute_type)
    except Exception as error:
        # On the GPU, stem_device.Whisper tries again on the CPU.
        if device != "cpu" or isinstance(error, MemoryError) or getattr(error, "errno", None) in FULL:
            raise
        raise TranscribeError(f"The Whisper model \"{name}\" can't be loaded: {error}\n"
                              "The first time, it is downloaded, which needs the internet.") from error


def transcribe_piece(model, samples, start: int) -> list[dict]:
    """The segments of one piece, in the concert's own time."""
    off = start / SR
    segments, _info = model.transcribe(samples, language="en", word_timestamps=True, condition_on_previous_text=False)
    found = []
    for s in segments:
        a, b = s.start + off, s.end + off
        print(f"[{clock(a)} --> {clock(b)}] {s.text}", flush=True)
        found.append({
            "start": a, "end": b, "text": s.text,
            "words": [{"word": w.word, "start": w.start + off, "end": w.end + off} for w in (s.words or [])],
        })
    return found


def transcribe(audio: Path, output: Path, model_name: str, chunk_minutes: float, force: bool = False,
               device: str = "auto") -> None:
    t0 = time.time()
    unfinished = output.with_name(output.name + ".unfinished")
    if not audio.is_file():
        raise TranscribeError(f"File not found: {audio}")
    if output.exists() and (output.is_dir() or output.samefile(audio)):
        raise TranscribeError(f"The transcript can't be written to {output}.")
    if not output.parent.is_dir():
        raise TranscribeError(f"There is no folder {output.parent}")
    free = shutil.disk_usage(output.parent).free
    if free < SPACE_NEEDED:
        raise TranscribeError(f"Too little disk space in {output.parent}: {free // 1_000_000} MB free, "
                              f"{SPACE_NEEDED // 1_000_000} MB needed.")

    # "replace": the run that was stopped had --force, so the one that goes on needn't.
    job = {"sha256": fingerprint(audio), "model": model_name, "replace": force}
    saved = None if force else read_progress(unfinished, job)
    if saved:
        job["replace"] = saved.get("replace") is True
    if output.exists() and not job["replace"]:
        raise TranscribeError(f"{output} is there already. Give another output file, or add --force to replace it.")
    samples = load_audio(audio)
    total = len(samples)
    done, result = (saved["done"], saved["segments"]) if saved else (0, [])
    todo = pieces(done, total, int(chunk_minutes * 60 * SR))
    print(f"audio loaded: {total / SR / 60:.1f} minutes", flush=True)
    if done:
        print(f"Going on after the first {minutes(done / SR)}, which an earlier run finished.", flush=True)
    left = (total - done) / SR
    print(f"This may take about {minutes(left * MINUTES_PER_MINUTE)}, going by the `small` model on a low-power laptop "
          "processor. Larger models take longer.\n"
          "The first time, the model is downloaded too (`small` is about 480 MB).\n"
          "You can stop with Ctrl+C: the same command goes on after the last finished piece.", flush=True)

    # Before the long part, so a folder that can't be written to shows up now.
    write_json(unfinished, {**job, "done": done, "segments": result})
    try:
        started, did = time.time(), done
        if done < total:
            whisper = stem_device.Whisper(device, load_model)
            whisper.run(model_name)  # loads the model, so one that can't be loaded shows up before the first piece
        for start, end in todo:
            result.extend(whisper.run(model_name, lambda model: transcribe_piece(model, samples[start:end], start)))
            write_json(unfinished, {**job, "done": end, "segments": result})
            done = end
            if done < total:
                rate = (time.time() - started) / (done - did)
                print(f"--- {done / SR / 60:.0f} of {total / SR / 60:.0f} minutes done, "
                      f"about {minutes(rate * (total - done))} left ---", flush=True)
        write_json(output, {"language": "en", "segments": result})
    except BaseException:
        if done:
            print(f"\nThe first {minutes(done / SR)} of the recording are done and kept in {unfinished}\n"
                  f"Run the same command again{', without --force,' if force else ''} to go on from there.", file=sys.stderr)
        else:
            unfinished.unlink(missing_ok=True)
        raise
    unfinished.unlink(missing_ok=True)
    if not result:
        print("No words were found: the recording is silent, or has no singing or talk that Whisper hears.")
    print(f"Wrote {output}")
    print(f"=== finished in {int(time.time() - t0)} seconds ===", flush=True)


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="riffkit transcribe",
        description="Transcribe a whole concert with Whisper, on this computer, for concert splitting with "
                    "--setlist-mode (beta). It takes about half as long as the concert. If it stops, the same "
                    "command goes on after the last finished piece.",
    )
    parser.add_argument("audio", metavar="concert", help="the recording (anything ffmpeg can read)")
    parser.add_argument("output", nargs="?", metavar="output.json",
                        help="the transcript to write (default: beside the recording, with the same name)")
    parser.add_argument("--model", default=MODEL, help=f"faster-whisper model name (default: {MODEL})")
    parser.add_argument("--chunk-minutes", type=float, default=CHUNK_MINUTES, metavar="N",
                        help=f"length of the pieces in minutes, at least 1 (default: {CHUNK_MINUTES:g})")
    parser.add_argument("--device", choices=stem_device.CHOICES, default="auto",
                        help="what runs Whisper: auto (the default) uses an NVIDIA GPU (cuda) if there is one, and "
                             "the CPU otherwise or if the GPU fails. Whisper can't use Apple Silicon's GPU (mps)")
    parser.add_argument("--force", action="store_true",
                        help="replace a transcript that is there already, and start over instead of going on")
    args = parser.parse_args(argv)
    if not 1 <= args.chunk_minutes < float("inf"):
        parser.error("--chunk-minutes must be 1 or more")
    audio = Path(args.audio).expanduser().resolve()
    output = Path(args.output).expanduser().resolve() if args.output else audio.with_suffix(".json")
    try:
        transcribe(audio, output, args.model, args.chunk_minutes, args.force, args.device)
    except KeyboardInterrupt:
        print("Stopped.", file=sys.stderr)
        return 130
    except TranscribeError as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1
    except MemoryError:
        print("Error: Not enough memory. Close other programs, or use smaller pieces: --chunk-minutes 5", file=sys.stderr)
        return 1
    except OSError as error:
        print("Error: The disk is full." if error.errno in FULL else f"Error: {error}", file=sys.stderr)
        return 1
    return 0
