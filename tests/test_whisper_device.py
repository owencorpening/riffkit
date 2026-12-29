"""--device for Whisper: `riffkit transcribe` and the lyrics. There is no GPU and
no model here: a stand-in for faster-whisper fails the way a GPU does."""

import errno
import importlib.util
import json
import os
import signal
import subprocess
import sys
import types
from collections import namedtuple
from pathlib import Path

import numpy as np
import pytest

import concert_transcript as ct
import riffkit
import stem_device as sd

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("transcribe_adaptive_device", ROOT / "lyrics-sync" / "transcribe_adaptive.py")
ta = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = ta
spec.loader.exec_module(ta)

sees_cuda = sd._ctranslate2_sees_cuda  # conftest.py replaces it for every test

GPU, CPU = ("cuda", "float16"), ("cpu", "int8")
NO_CUBLAS = RuntimeError("Library libcublas.so.12 is not found or cannot be loaded")
OUT_OF_MEMORY = RuntimeError("CUDA failed with error out of memory")
Word = namedtuple("Word", "start end word probability")
Segment = namedtuple("Segment", "start end text words avg_logprob compression_ratio no_speech_prob temperature")


def computer(monkeypatch, *devices, ctranslate2=True):
    """What PyTorch can use here, and whether CTranslate2 sees the NVIDIA GPU too."""
    monkeypatch.setattr(sd, "_ctranslate2_sees_cuda", lambda: ctranslate2 and "cuda" in devices)
    monkeypatch.setattr(sd, "_available_elsewhere", lambda: [*devices, "cpu"])


class FasterWhisper:
    """fail_load and fail_hear are raised on the GPU. fail_hear comes after the
    first segment was read, from transcription number fail_at (from 0) on."""

    def __init__(self):
        self.made, self.heard = [], []
        self.fail_load = self.fail_hear = None
        self.fail_at = 0

    def WhisperModel(self, name, device=None, compute_type=None):
        self.made.append((name, device, compute_type))
        if self.fail_load and device == "cuda":
            raise self.fail_load
        return types.SimpleNamespace(transcribe=lambda audio, **options: (self.segments(device), object()))

    def segments(self, device):
        n = len(self.heard)
        self.heard.append(device)
        for start in (1.0, 3.0):
            yield Segment(start, start + 1, " hey joe", [Word(start, start + 1, " hey joe", 0.9)], -0.2, 1.3, 0.02, 0.0)
            if self.fail_hear and device == "cuda" and n >= self.fail_at:
                raise self.fail_hear

    def decode_audio(self, path, sampling_rate=16000):
        return np.zeros(sampling_rate * 10, dtype=np.float32)


@pytest.fixture
def whisper(monkeypatch):
    fake = FasterWhisper()
    monkeypatch.setitem(sys.modules, "faster_whisper", fake)
    return fake


# --- Choosing ---------------------------------------------------------------

@pytest.mark.parametrize("asked, there, wanted", [
    ("auto", ["cuda"], "cuda"), ("auto", ["cuda", "mps"], "cuda"), ("auto", ["mps"], "cpu"), ("auto", [], "cpu"),
    ("cuda", ["cuda"], "cuda"), ("cpu", ["cuda"], "cpu")])
def test_the_choice(monkeypatch, asked, there, wanted):
    computer(monkeypatch, *there)
    assert sd.whisper_device(asked) == (wanted, "")


@pytest.mark.parametrize("asked, there", [("cuda", []), ("cuda", ["mps"]), ("mps", ["mps"]), ("mps", ["cuda"])])
def test_a_device_whisper_cannot_use_is_said(monkeypatch, asked, there):
    computer(monkeypatch, *there)
    device, why = sd.whisper_device(asked)
    assert device == "cpu" and sd.NAMES[asked] in why


def test_the_gpu_has_to_work_for_both_libraries(monkeypatch):
    computer(monkeypatch, "cuda", ctranslate2=False)
    assert sd.whisper_device("auto") == ("cpu", "")
    computer(monkeypatch)  # PyTorch's CPU build, on a computer with a GPU
    monkeypatch.setattr(sd, "_ctranslate2_sees_cuda", lambda: True)
    assert sd.whisper_device("auto") == ("cpu", "")


@pytest.mark.parametrize("asked, gpu", [("cpu", True), ("auto", False)])
def test_pytorch_is_not_asked_without_need(monkeypatch, asked, gpu):
    monkeypatch.setattr(sd, "_ctranslate2_sees_cuda", lambda: gpu)
    monkeypatch.setattr(sd, "_available_elsewhere", lambda: pytest.fail("asked PyTorch"))
    assert sd.whisper_device(asked) == ("cpu", "")


def test_what_ctranslate2_says(monkeypatch):
    def broken():
        raise RuntimeError("CUDA failed with error CUDA driver version is insufficient")
    for count, wanted in ((lambda: 1, True), (lambda: 0, False), (broken, False)):
        monkeypatch.setitem(sys.modules, "ctranslate2", types.SimpleNamespace(get_cuda_device_count=count))
        assert sees_cuda() is wanted
    monkeypatch.setitem(sys.modules, "ctranslate2", None)  # not installed
    assert sees_cuda() is False


@pytest.mark.parametrize("cuda, wanted", [("True", ["cuda", "cpu"]), ("False", ["cpu"]), ("1 / 0", ["cpu"])])
def test_pytorch_is_asked_in_another_process(monkeypatch, tmp_path, cuda, wanted):
    (tmp_path / "torch.py").write_text(
        "import types\n"
        f"cuda = types.SimpleNamespace(is_available=lambda: {cuda})\n"
        "backends = types.SimpleNamespace()\n")
    monkeypatch.setenv("PYTHONPATH", str(tmp_path))
    before = sys.modules.get("torch")
    assert sd._available_elsewhere() == wanted
    assert sys.modules.get("torch") is before


# --- riffkit transcribe -----------------------------------------------------

@pytest.fixture
def concert(tmp_path, monkeypatch):
    """5 minutes, heard in pieces of 2, 2 and 1."""
    show = tmp_path / "show.mp3"
    show.write_bytes(b"the recording")
    monkeypatch.setattr(ct, "load_audio", lambda audio: np.zeros(300 * ct.SR, dtype=np.float32))

    def run(*options):
        code = ct.main([str(show), "--chunk-minutes", "2", *options])
        output = show.with_suffix(".json")
        return code, [s["start"] for s in json.loads(output.read_text())["segments"]] if output.exists() else None
    return run


ALL = [1.0, 3.0, 121.0, 123.0, 241.0, 243.0]


@pytest.mark.parametrize("options, there, wanted", [
    ([], ["cuda"], GPU), ([], [], CPU), ([], ["mps"], CPU),
    (["--device", "cuda"], ["cuda"], GPU), (["--device", "cpu"], ["cuda"], CPU), (["--device", "cuda"], [], CPU)])
def test_a_concert_on_the_device(monkeypatch, whisper, concert, options, there, wanted):
    computer(monkeypatch, *there)
    assert concert(*options) == (0, ALL)
    assert whisper.made == [("small", *wanted)]


def test_a_concert_when_the_model_does_not_load_on_the_gpu(monkeypatch, whisper, concert, capsys):
    computer(monkeypatch, "cuda")
    whisper.fail_load = NO_CUBLAS
    assert concert() == (0, ALL)
    assert whisper.made == [("small", *GPU), ("small", *CPU)] and whisper.heard == ["cpu"] * 3
    said = [line for line in capsys.readouterr().out.splitlines() if "instead" in line]
    assert len(said) == 1 and "libcublas.so.12" in said[0]


def test_a_concert_when_the_gpu_fails_partway(monkeypatch, whisper, concert, capsys):
    computer(monkeypatch, "cuda")
    whisper.fail_hear, whisper.fail_at = OUT_OF_MEMORY, 1
    assert concert() == (0, ALL)  # nothing twice from the piece that was half heard
    assert whisper.heard == ["cuda", "cuda", "cpu", "cpu"]
    assert whisper.made == [("small", *GPU), ("small", *CPU)]
    assert "The GPU ran out of memory" in capsys.readouterr().out


@pytest.mark.parametrize("error, code", [
    (KeyboardInterrupt(), 130), (MemoryError(), 1), (OSError(errno.ENOSPC, "No space left on device"), 1)])
def test_no_second_try_when_the_gpu_is_not_to_blame(monkeypatch, whisper, concert, error, code):
    computer(monkeypatch, "cuda")
    whisper.fail_hear = error
    assert concert() == (code, None)
    assert whisper.heard == ["cuda"]


def test_an_unknown_device_is_refused(concert, capsys):
    with pytest.raises(SystemExit):
        concert("--device", "gpu")
    assert "cuda" in capsys.readouterr().err


# --- transcribe_adaptive.py -------------------------------------------------

def adaptive(monkeypatch, tmp_path, *options):
    vocals, output, report = tmp_path / "vocals.wav", tmp_path / "vocals.json", tmp_path / "report.json"
    vocals.touch()
    monkeypatch.setattr(sys, "argv", ["transcribe_adaptive.py", str(vocals), "--output", str(output), "--no-clean",
                                      "--report", str(report), *options])
    assert ta.main() == 0
    return [s["start"] for s in json.loads(output.read_text())["segments"]], json.loads(report.read_text())


@pytest.mark.parametrize("options, there, wanted", [
    ([], ["cuda"], GPU), ([], [], CPU), (["--device", "cuda"], ["cuda"], GPU),
    (["--device", "cpu"], ["cuda"], CPU), (["--device", "mps"], ["mps"], CPU)])
def test_lyrics_on_the_device(monkeypatch, tmp_path, whisper, options, there, wanted):
    computer(monkeypatch, *there)
    heard, report = adaptive(monkeypatch, tmp_path, *options)
    assert heard == [1.0, 3.0] and whisper.made == [("small", *wanted)]
    assert report["device"] == wanted[0]


@pytest.mark.parametrize("where", ["fail_load", "fail_hear"])
def test_lyrics_when_the_gpu_fails(monkeypatch, tmp_path, whisper, capsys, where):
    computer(monkeypatch, "cuda")
    setattr(whisper, where, NO_CUBLAS)
    heard, report = adaptive(monkeypatch, tmp_path)
    assert heard == [1.0, 3.0]
    assert whisper.made == [("small", *GPU), ("small", *CPU)]
    assert report["device"] == "cpu" and "libcublas" in report["fell_back"]
    assert "goes on with the CPU instead" in capsys.readouterr().err


def test_after_a_failure_the_second_model_is_on_the_cpu_too(monkeypatch, whisper):
    computer(monkeypatch, "cuda")
    whisper.fail_hear, whisper.fail_at = OUT_OF_MEMORY, 1
    monkeypatch.setattr(ta, "merge_suspect_spans", lambda segments: [(1.0, 2.0, [0])])
    ta.AdaptiveTranscriber("small", "medium", "en").transcribe(Path("vocals.wav"))
    ta_models = [("small", *GPU), ("medium", *GPU), ("medium", *CPU)]
    assert whisper.made == ta_models and whisper.heard == ["cuda", "cuda", "cpu"]


# --- The riffkit command ----------------------------------------------------

def child(monkeypatch, output, *results):
    """Stands in for the lyrics process: (exit status, device it reports), one per run."""
    devices, left = [], list(results)

    def run(command, **kwargs):
        devices.append(command[command.index("--device") + 1])
        status, device = left.pop(0)
        Path(command[command.index("--report") + 1]).write_text(json.dumps({"device": device}))
        if status == 0:
            output.write_text("{}")
        return subprocess.CompletedProcess(command, status)
    monkeypatch.setattr(riffkit.subprocess, "run", run)
    return devices


CRASH = 0xC0000005 if os.name == "nt" else -signal.SIGABRT


@pytest.mark.parametrize("results, tried, worked", [
    ([(0, "cuda")], ["auto"], True),
    ([(CRASH, "cuda"), (0, "cpu")], ["auto", "cpu"], True),
    ([(CRASH, "cpu")], ["auto"], False),
    ([(1, "cuda")], ["auto"], False)])
def test_a_gpu_driver_that_crashes_means_the_cpu(monkeypatch, tmp_path, results, tried, worked):
    output = tmp_path / "lyrics.json"
    devices = child(monkeypatch, output, *results)
    assert riffkit.transcribe_vocals(tmp_path / "vocals.wav", output) is worked
    assert devices == tried


@pytest.mark.parametrize("options, wanted", [([], "auto"), (["--device", "cuda"], "cuda"), (["--device", "cpu"], "cpu")])
def test_the_option_reaches_the_lyrics_also_with_stems(monkeypatch, tmp_path, capsys, options, wanted):
    song, stems, asked = tmp_path / "one.wav", tmp_path / "stems", []
    song.touch(), stems.mkdir()
    (stems / "vocals.wav").touch()
    monkeypatch.setattr(riffkit, "tune", lambda *a, **k: 0.0)
    monkeypatch.setattr("reaper_project.media_duration", lambda *a, **k: 10.0)
    monkeypatch.setattr(riffkit, "transcribe_vocals",
                        lambda vocals, output, model="medium", device="auto": asked.append(device) or False)
    assert riffkit.run([str(song), "--stems", str(stems), "--lyrics-from", "hear", *options]) == 0
    assert asked == [wanted]
    assert "is ignored" not in capsys.readouterr().out
