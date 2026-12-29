"""Which device splits the stems and hears the lyrics, and what to do when the GPU
can't: `--device`.

scnet_separate.py and demucs_separate.py both run their model through run():
it picks the device, and if the GPU isn't there, runs out of memory or fails
partway, it says so in one line and does the song again on the CPU. Only the
model's own work is retried. Reading the song, downloading the model and
writing the stems happen outside it, so a bad song file, a full disk or Ctrl+C
stops the run as before.

concert_transcript.py and lyrics-sync/transcribe_adaptive.py get their
faster-whisper models from Whisper, below, which makes the same choice and
falls back the same way.
"""

from __future__ import annotations

import json
import subprocess
import sys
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


# --- Whisper ----------------------------------------------------------------

COMPUTE_TYPES = {"cuda": "float16", "cpu": "int8"}


def _ctranslate2_sees_cuda() -> bool:
    """Whether the library under faster-whisper finds an NVIDIA GPU."""
    try:
        import ctranslate2

        return ctranslate2.get_cuda_device_count() > 0
    except Exception:  # not installed, or a driver it can't talk to
        return False


def _available_elsewhere() -> list[str]:
    """available(), asked in a process of its own. faster-whisper doesn't load
    PyTorch, and the two bring an OpenMP library each, which can end a process
    that has both."""
    code = "import sys; sys.path.insert(0, sys.argv[1]); import stem_device; print(*stem_device.available())"
    asked = subprocess.run([sys.executable, "-c", code, str(Path(__file__).resolve().parent)],
                           stdin=subprocess.DEVNULL, capture_output=True, text=True)
    return asked.stdout.split() if asked.returncode == 0 else ["cpu"]


def whisper_device(requested: str) -> tuple[str, str]:
    """The device for Whisper, "cuda" or "cpu", and why it isn't the one asked for, if so."""
    if requested == "cpu":
        return "cpu", ""
    if requested == "mps":
        return "cpu", f"Whisper can't use {NAMES['mps']}"
    if _ctranslate2_sees_cuda() and "cuda" in _available_elsewhere():
        return "cuda", ""
    return "cpu", f"Whisper can't use {NAMES['cuda']} on this computer" if requested == "cuda" else ""


class Whisper:
    """The faster-whisper models of one run, on one device: the NVIDIA GPU, or
    the CPU. Once the GPU fails, the rest of the run is on the CPU.

    load(name, device, compute_type) makes a model.
    """

    def __init__(self, requested: str, load, report: Report | None = None, say=_say):
        self._load, self._say, self._models = load, say, {}
        self._report = report or Report()
        self.device, fell_back = whisper_device(requested)
        if fell_back:
            say(f"{fell_back}, so it runs on the CPU.")
        self._report.write(device=self.device, fell_back=fell_back)

    def _model(self, name: str):
        if name not in self._models:
            self._models[name] = self._load(name, self.device, COMPUTE_TYPES[self.device])
            self._say(f"Whisper {name} on {NAMES[self.device]}")
        return self._models[name]

    def run(self, name: str, work=lambda model: None):
        """work(model), done again from the start on the CPU if the GPU fails. work()
        has to read all segments: faster-whisper only hears them as they are read."""
        if self.device != "cpu":
            try:
                return work(self._model(name))
            except Exception as error:  # not KeyboardInterrupt
                if isinstance(error, OSError) or _host_memory_full(error):
                    raise
                fell_back = _why(error)
            self._say(f"{fell_back}, so Whisper goes on with the CPU instead.")
            self._models.clear()
            self.device = "cpu"
            self._report.write(device="cpu", fell_back=fell_back)
        return work(self._model(name))
