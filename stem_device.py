"""Which device splits the stems, and what to do when the GPU can't: `--device`.

scnet_separate.py and demucs_separate.py both run their model through run():
it picks the device, and if the GPU isn't there, runs out of memory or fails
partway, it says so in one line and does the song again on the CPU. Only the
model's own work is retried. Reading the song, downloading the model and
writing the stems happen outside it, so a bad song file, a full disk or Ctrl+C
stops the run as before.
"""

from __future__ import annotations

import json
from pathlib import Path

CHOICES = ("auto", "cpu", "cuda", "mps")
NAMES = {"cpu": "the CPU", "cuda": "the NVIDIA GPU (CUDA)", "mps": "Apple Silicon's GPU (MPS)"}


def available() -> list[str]:
    """The devices PyTorch can use here, the one auto picks first."""
    import torch

    found = ["cuda"] if torch.cuda.is_available() else []
    mps = getattr(torch.backends, "mps", None)
    if mps is not None and mps.is_available():
        found.append("mps")
    return [*found, "cpu"]


def _say(line: str) -> None:
    print(f"  {line}", flush=True)


def _host_memory_full(error: Exception) -> bool:
    """The computer's own memory ran out, not the GPU's: the CPU needs more of it, not less."""
    text = str(error)
    return isinstance(error, MemoryError) or "DefaultCPUAllocator" in text or "can't allocate memory" in text


def _why(error: Exception) -> str:
    text = str(error).strip()
    if type(error).__name__ == "OutOfMemoryError" or "out of memory" in text:
        return "The GPU ran out of memory"
    first = text.splitlines()[0][:150].rstrip(". ") if text else type(error).__name__
    return f"The GPU stopped with an error ({first})"


class Report:
    """What happened, in a small JSON file for the program that started this
    one. Written before the GPU is used, so it is there if the GPU driver takes
    the whole process down."""

    def __init__(self, path: Path | None = None):
        self.path, self.facts = path, {}

    def write(self, **facts) -> None:
        self.facts.update(facts)
        if self.path:
            Path(self.path).write_text(json.dumps(self.facts), encoding="utf-8")


def _gpu_peak_mb(device: str) -> int | None:
    if device != "cuda":
        return None  # PyTorch keeps no peak for MPS, which uses the computer's own memory
    import torch

    return torch.cuda.max_memory_allocated() // 2**20


def run(requested: str, what: str, load, compute, report: Report | None = None, never_retry: tuple = ()):
    """compute(load(), device) on the requested device, or on the CPU if that fails.

    load() gives a fresh model on the CPU; it runs again for the second try,
    because a model can't always be moved off a GPU that failed.
    """
    report = report or Report()
    devices = available()
    device, fell_back = (devices[0] if requested == "auto" else requested), ""
    if device not in devices:
        fell_back = f"PyTorch can't use {NAMES[device]} on this computer"
        _say(f"{fell_back}, so this song is split on the CPU. `riffkit doctor` says what it can use.")
        device = "cpu"
    report.write(device=device, fell_back=fell_back)
    model = load()
    _say(f"{what} on {NAMES[device]}")
    if device != "cpu":
        try:
            result = compute(model, device)
            report.write(gpu_peak_mb=_gpu_peak_mb(device))
            return result
        except Exception as error:  # not KeyboardInterrupt
            if isinstance(error, (OSError, *never_retry)) or _host_memory_full(error):
                raise
            fell_back = _why(error)
        _say(f"{fell_back}, so this song is split on the CPU instead.")
        report.write(device="cpu", fell_back=fell_back)
        del model
        model = load()
        _say(f"{what} on {NAMES['cpu']}")
    return compute(model, "cpu")
