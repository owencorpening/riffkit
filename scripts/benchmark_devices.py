#!/usr/bin/env python3
"""
Time splitting one song into stems on every device this computer has: the CPU,
an NVIDIA GPU (CUDA) or Apple Silicon's GPU (MPS).

    python scripts/benchmark_devices.py                 # a 4-minute test sound
    python scripts/benchmark_devices.py "<song file>"   # your own song

Without a song it makes a 4-minute test sound, so no recording is needed. What
is in the song makes no difference to the time; its length does.

Each device first splits a few seconds that aren't timed, so that downloading
the model and setting up the GPU for the first time don't count. The time is
for the whole step, as `riffkit --device` runs it: starting PyTorch, loading
the model, splitting, and writing the stems. If a device fell back to the CPU,
its row says so, and the time is not given as the GPU's.

One line per device is added to data/device_benchmarks.csv. Close other
programs first: anything else that is busy makes the CPU look slower.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import subprocess
import sys
import tempfile
import wave
from pathlib import Path

import benchmark  # the script beside this one; it puts the repository on sys.path
import reaper_project
import riffkit

FIELDS = ["date", "commit", "cpu", "gpu", "song", "song_seconds", "stem_model", "device", "result",
          "seconds", "speed_vs_cpu", "peak_mb", "gpu_peak_mb"]


def devices_here() -> tuple[list[str], str]:
    """The devices to time, the CPU first, and the GPU's name. Asked in a
    process of its own, so PyTorch isn't in the memory measured here."""
    code = "import json, riffkit_setup; print(json.dumps(riffkit_setup.torch_info()))"
    answer = subprocess.run([sys.executable, "-c", code], cwd=benchmark.REPO, capture_output=True, text=True)
    info = json.loads(answer.stdout.strip().splitlines()[-1]) if answer.stdout.strip() else {"error": answer.stderr}
    if "error" in info:
        sys.exit(f"Error: PyTorch won't load ({info['error']}). `riffkit doctor` can help.")
    if info["cuda_available"]:
        return ["cpu", "cuda"], info["device_name"] or "NVIDIA GPU"
    if info["mps_available"]:
        return ["cpu", "mps"], f"{benchmark.cpu_name() or 'Apple Silicon'} (GPU)"
    return ["cpu"], ""


def write_test_sound(path: Path, seconds: float) -> Path:
    """A chord, a bass note and a beat of noise, 16-bit stereo at 44.1 kHz."""
    import numpy as np

    rate = 44100
    t = np.arange(rate) / rate  # one second, repeated: every tone is a whole number of Hz
    chord = sum(np.sin(2 * np.pi * hz * t) for hz in (220, 277, 330)) * 0.08
    bass = np.sin(2 * np.pi * 55 * t) * 0.2
    beat = np.random.default_rng(0).normal(0, 0.2, rate) * np.exp(-12 * (t % 0.5))
    second = np.stack([chord + bass + beat, chord * 0.7 + bass + beat])
    pcm = (np.clip(second, -1, 1) * 32767).astype("<i2").T.tobytes()
    with wave.open(str(path), "wb") as f:
        f.setnchannels(2), f.setsampwidth(2), f.setframerate(rate)
        for _ in range(int(seconds)):
            f.writeframes(pcm)
        f.writeframes(pcm[:round(seconds % 1 * rate) * 4])
    return path


def time_device(device: str, song: Path, warm_up: Path, folder: Path, model: str) -> dict:
    """The parts of a row that depend on the device."""
    used: dict = {}

    def split(audio):
        used.clear()
        riffkit.separate_stems(audio, folder / device, model=model, device=device, used=used)

    try:
        benchmark._timed(f"{device}: a few seconds first, not timed", lambda: split(warm_up))
        _, seconds, sampler = benchmark._timed(f"{device}: {song.name}", lambda: split(song))
    except (RuntimeError, OSError) as error:
        return {"result": f"failed: {error}"}
    fell_back = used.get("fell_back")
    if not fell_back and used.get("device") != device:
        fell_back = "it did not say which device it used"
    return {"result": f"fell back to the CPU: {fell_back}" if fell_back else "ok",
            "seconds": round(seconds, 1), "peak_mb": sampler.peak_mb, "gpu_peak_mb": used.get("gpu_peak_mb")}


def compare(rows: list[dict]) -> None:
    """Fill in speed_vs_cpu, for devices that did the work themselves."""
    cpu = next((r["seconds"] for r in rows if r["device"] == "cpu" and r["result"] == "ok"), None)
    for row in rows:
        if cpu and row["result"] == "ok" and row["seconds"]:
            row["speed_vs_cpu"] = round(cpu / row["seconds"], 1)


def table(rows: list[dict]) -> str:
    lines = [f"{'device':8}{'time':>10}{'speed':>9}{'memory':>10}{'GPU memory':>13}  result"]
    for r in rows:
        speed = f"{r['speed_vs_cpu']}x" if r.get("speed_vs_cpu") else "-"
        memory, gpu = (f"{r[k]} MB" if r.get(k) else "-" for k in ("peak_mb", "gpu_peak_mb"))
        lines.append(f"{r['device']:8}{benchmark._minutes(r.get('seconds')):>10}{speed:>9}{memory:>10}{gpu:>13}  {r['result']}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Time stem separation on every device this computer has.")
    parser.add_argument("song", nargs="?", help="a song file (default: a test sound made here)")
    parser.add_argument("--seconds", type=float, default=240, help="length of the test sound (default: 240)")
    parser.add_argument("--stem-model", default=riffkit.STEM_MODEL)
    parser.add_argument("--log", default=str(benchmark.REPO / "data" / "device_benchmarks.csv"),
                        help="CSV log to append to (default: data/device_benchmarks.csv)")
    args = parser.parse_args(argv)

    devices, gpu = devices_here()
    rows = []
    with tempfile.TemporaryDirectory(prefix="riffkit-devices-") as folder:
        folder = Path(folder)
        if args.song:
            song = Path(args.song).expanduser().resolve()
            if not song.is_file():
                print(f"Song not found: {song}", file=sys.stderr)
                return 2
        else:
            song = write_test_sound(folder / "test sound.wav", args.seconds)
        shared = {"date": dt.datetime.now().isoformat(timespec="seconds"), "commit": benchmark.git_commit(),
                  "cpu": benchmark.cpu_name(), "gpu": gpu, "song": song.name,
                  "song_seconds": round(reaper_project.media_duration(song), 1), "stem_model": args.stem_model}
        warm_up = write_test_sound(folder / "warm-up.wav", 5)
        for device in devices:
            rows.append({**shared, "device": device, **time_device(device, song, warm_up, folder, args.stem_model)})
    compare(rows)
    for row in rows:
        benchmark.append_log(Path(args.log).expanduser(), row, FIELDS)

    print(f"\n=== {song.name}, {benchmark._minutes(shared['song_seconds'])} long, {args.stem_model} ===\n"
          f"CPU: {shared['cpu'] or 'unknown'}\nGPU: {gpu or 'none that PyTorch can use'}\n\n{table(rows)}\n\nLogged to {args.log}")
    return 1 if any(r["result"].startswith("failed") for r in rows) else 0


if __name__ == "__main__":
    sys.exit(main())
