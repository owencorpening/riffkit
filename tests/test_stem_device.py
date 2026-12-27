"""--device: which device splits the stems, and the fallback to the CPU. There
is no GPU and no model here: a stand-in fails the way a GPU does."""

import errno
import json
import os
import signal
import subprocess
import sys
import types
from pathlib import Path

import numpy as np
import pytest

import demucs_separate as ds
import riffkit
import scnet_separate as sc
import stem_device as sd

torch = pytest.importorskip("torch", reason="PyTorch isn't installed, so stem separation isn't tested")

SOURCES = ["drums", "bass", "other", "vocals"]
OUT_OF_MEMORY = torch.OutOfMemoryError("CUDA out of memory. Tried to allocate 2.00 GiB")


def gpus(monkeypatch, cuda=False, mps=False):
    monkeypatch.setattr(torch.cuda, "is_available", lambda: cuda)
    monkeypatch.setattr(torch.cuda, "max_memory_allocated", lambda: 1500 * 2**20)
    monkeypatch.setattr(torch.backends.mps, "is_available", lambda: mps)


class Work:
    """Stands in for load() and compute(). fail is raised on the GPU, or on
    every device with everywhere=True."""

    def __init__(self, fail=None, everywhere=False):
        self.fail, self.everywhere, self.loads, self.tried = fail, everywhere, 0, []

    def load(self):
        self.loads += 1
        return f"model {self.loads}"

    def compute(self, model, device):
        self.tried.append((model, device))
        if self.fail and (device != "cpu" or self.everywhere):
            raise self.fail
        return f"stems from {device}"

    def run(self, requested, **kwargs):
        return sd.run(requested, "SCNet scnet", self.load, self.compute, **kwargs)


# --- Choosing ---------------------------------------------------------------

@pytest.mark.parametrize("cuda, mps, wanted", [
    (True, False, "cuda"), (False, True, "mps"), (True, True, "cuda"), (False, False, "cpu")])
def test_auto_takes_a_gpu_when_there_is_one(monkeypatch, capsys, cuda, mps, wanted):
    gpus(monkeypatch, cuda, mps)
    assert Work().run("auto") == f"stems from {wanted}"
    assert f"SCNet scnet on {sd.NAMES[wanted]}" in capsys.readouterr().out


def test_cpu_is_used_when_asked_for_even_with_a_gpu(monkeypatch):
    gpus(monkeypatch, cuda=True)
    assert Work().run("cpu") == "stems from cpu"


@pytest.mark.parametrize("asked, there", [("cuda", {}), ("mps", {}), ("mps", {"cuda": True})])
def test_a_device_that_is_not_there(monkeypatch, capsys, asked, there):
    gpus(monkeypatch, **there)
    work, report = Work(), sd.Report()
    assert work.run(asked, report=report) == "stems from cpu"
    said = [line for line in capsys.readouterr().out.splitlines() if "can't use" in line]
    assert len(said) == 1 and sd.NAMES[asked] in said[0] and "CPU" in said[0]
    assert report.facts["device"] == "cpu" and report.facts["fell_back"]
    assert work.loads == 1


# --- The GPU fails partway --------------------------------------------------

@pytest.mark.parametrize("error, says", [
    (OUT_OF_MEMORY, "The GPU ran out of memory"),
    (RuntimeError("MPS backend out of memory (MPS allocated: 7 GB)"), "The GPU ran out of memory"),
    (RuntimeError("CUDA error: device-side assert triggered\nmore\nlines"), "CUDA error: device-side assert triggered"),
    (NotImplementedError("The operator 'aten::x' is not currently implemented for the MPS device."), "aten::x"),
])
def test_a_failing_gpu_means_one_plain_line_and_the_cpu(monkeypatch, capsys, error, says):
    gpus(monkeypatch, cuda=True)
    work, report = Work(error), sd.Report()
    assert work.run("auto", report=report) == "stems from cpu"
    # A new model: the first one may be stuck on the GPU.
    assert work.tried == [("model 1", "cuda"), ("model 2", "cpu")]
    said = [line for line in capsys.readouterr().out.splitlines() if "instead" in line]
    assert len(said) == 1 and says in said[0]
    assert report.facts["device"] == "cpu" and "gpu_peak_mb" not in report.facts


@pytest.mark.parametrize("error", [
    KeyboardInterrupt(),
    OSError(errno.ENOSPC, "No space left on device"),
    MemoryError(),
    RuntimeError("[enforce fail at alloc_cpu.cpp:124] DefaultCPUAllocator: can't allocate memory"),
])
def test_no_second_try_when_the_gpu_is_not_to_blame(monkeypatch, error):
    gpus(monkeypatch, cuda=True)
    work = Work(error)
    with pytest.raises(type(error)):
        work.run("auto")
    assert work.tried == [("model 1", "cuda")]


def test_a_cpu_that_fails_is_not_tried_twice(monkeypatch):
    gpus(monkeypatch)
    work = Work(RuntimeError("no"), everywhere=True)
    with pytest.raises(RuntimeError):
        work.run("auto")
    assert len(work.tried) == 1


# --- In the two scripts riffkit starts --------------------------------------

@pytest.fixture
def scnet(tmp_path, monkeypatch):
    """scnet_separate.py with a stand-in network and a CUDA GPU that isn't there."""
    gpus(monkeypatch, cuda=True)
    tried = []

    class Net:
        sources = SOURCES

    def apply_model(net, mix, device=None, **kwargs):
        tried.append(device)
        fail = scnet_state.fail.get(device)
        if fail is not None:
            if isinstance(fail, BaseException):
                raise fail
            return torch.full((1, 4, *mix.shape[1:]), fail)
        return mix[:, None].repeat(1, 4, 1, 1)

    scnet_state = types.SimpleNamespace(fail={}, tried=tried, out=tmp_path / "out", song=tmp_path / "Song.wav")
    monkeypatch.setattr(sc, "read_audio", lambda path: np.ones((2, 4000), np.float32) * [[0.1], [0.2]])
    monkeypatch.setattr(sc, "load_model", lambda model, device: Net())
    import third_party.scnet.apply
    monkeypatch.setattr(third_party.scnet.apply, "apply_model", apply_model)
    return scnet_state


def stems_in(folder: Path):
    return sorted(p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file()) if folder.exists() else []


@pytest.mark.parametrize("fail", [OUT_OF_MEMORY, float("nan")])  # some GPUs return rubbish and no error
def test_scnet_out_of_memory_partway_then_the_cpu(scnet, tmp_path, fail):
    scnet.fail["cuda"] = fail
    report = tmp_path / "report.json"
    assert sc.main([str(scnet.song), "--out", str(scnet.out), "--report", str(report)]) == 0
    assert scnet.tried == ["cuda", "cpu"]
    assert stems_in(scnet.out) == [f"scnet-large/Song/{n}.wav" for n in ("bass", "drums", "other", "vocals")]
    assert json.loads(report.read_text())["device"] == "cpu"


def test_scnet_reports_the_gpu_it_used(scnet, tmp_path):
    report = tmp_path / "report.json"
    assert sc.main([str(scnet.song), "--out", str(scnet.out), "--device", "cuda", "--report", str(report)]) == 0
    assert json.loads(report.read_text()) == {"device": "cuda", "fell_back": "", "gpu_peak_mb": 1500}


def test_scnet_ctrl_c_on_the_gpu_stops(scnet):
    scnet.fail["cuda"] = KeyboardInterrupt()
    assert sc.main([str(scnet.song), "--out", str(scnet.out)]) == 130
    assert scnet.tried == ["cuda"] and stems_in(scnet.out) == []


def test_scnet_a_full_disk_is_not_the_gpus_fault(scnet, monkeypatch, capsys):
    def full(path, audio):
        raise OSError(errno.ENOSPC, "No space left on device")
    monkeypatch.setattr(sc, "write_wav", full)
    assert sc.main([str(scnet.song), "--out", str(scnet.out)]) == 1
    assert scnet.tried == ["cuda"] and stems_in(scnet.out) == []
    assert "disk is full" in capsys.readouterr().err


def test_scnet_a_bad_song_file_never_reaches_the_gpu(scnet, monkeypatch, capsys):
    def bad(path):
        raise RuntimeError("ffmpeg couldn't read Song.wav")
    monkeypatch.setattr(sc, "read_audio", bad)
    assert sc.main([str(scnet.song), "--out", str(scnet.out)]) == 1
    assert scnet.tried == [] and "couldn't read" in capsys.readouterr().err


class LoadAudioError(Exception):
    pass


@pytest.fixture
def demucs(tmp_path, monkeypatch):
    """demucs_separate.py with a stand-in for the demucs package."""
    gpus(monkeypatch, cuda=True)
    state = types.SimpleNamespace(fail={}, tried=[], out=tmp_path / "out", song=tmp_path / "Song.wav", saved=[])
    state.song.touch()

    class Separator:
        samplerate, model = 44100, types.SimpleNamespace(models=[1, 2, 3, 4])

        def __init__(self, model, device, progress):
            assert device == "cpu"

        def update_parameter(self, device):
            self.device = device

        def separate_audio_file(self, path):
            state.tried.append(self.device)
            if self.device in state.fail:
                raise state.fail[self.device]
            return None, {name: torch.zeros(2, 10) for name in SOURCES}

    def save_audio(audio, path, samplerate):
        if len(state.saved) == state.fail.get("save after", 99):
            raise OSError(errno.ENOSPC, "No space left on device")
        state.saved.append(path)
        Path(path).write_bytes(b"stem")

    package = types.ModuleType("demucs")
    package.__path__ = []
    monkeypatch.setitem(sys.modules, "demucs", package)
    for name, contents in {"api": {"Separator": Separator, "LoadAudioError": LoadAudioError},
                           "audio": {"save_audio": save_audio}}.items():
        module = types.ModuleType(f"demucs.{name}")
        module.__dict__.update(contents)
        monkeypatch.setitem(sys.modules, f"demucs.{name}", module)
    state.run = lambda *more: ds.main([str(state.song), "-n", "htdemucs_ft", "--out", str(state.out), *more])
    return state


def test_demucs_out_of_memory_partway_then_the_cpu(demucs, capsys):
    demucs.fail["cuda"] = OUT_OF_MEMORY
    assert demucs.run() == 0
    assert demucs.tried == ["cuda", "cpu"]
    assert stems_in(demucs.out) == [f"htdemucs_ft/Song/{n}.wav" for n in ("bass", "drums", "other", "vocals")]
    assert "The GPU ran out of memory" in capsys.readouterr().out


def test_demucs_uses_the_device_it_is_given(demucs):
    assert demucs.run("--device", "cpu") == 0 and demucs.tried == ["cpu"]
    assert demucs.run("--device", "cuda") == 0 and demucs.tried == ["cpu", "cuda"]


@pytest.mark.parametrize("fail, status, says", [
    ({"cuda": KeyboardInterrupt()}, 130, "Stopped"),
    ({"cuda": LoadAudioError("ffmpeg could not\nread the file")}, 1, "Couldn't read Song.wav: ffmpeg could not read"),
    ({"save after": 2}, 1, "disk is full"),
])
def test_demucs_no_second_try_and_no_half_written_stems(demucs, capsys, fail, status, says):
    demucs.fail.update(fail)
    assert demucs.run() == status
    assert demucs.tried == ["cuda"] and stems_in(demucs.out) == []
    assert says in capsys.readouterr().err


# --- The option of the riffkit command --------------------------------------

def child(monkeypatch, *results):
    """Stands in for the separation process: (exit status, what it reports), one per run."""
    commands, left = [], list(results)

    def run(command, **kwargs):
        commands.append(command)
        status, report = left.pop(0)
        if report:
            Path(command[command.index("--report") + 1]).write_text(json.dumps(report))
        return subprocess.CompletedProcess(command, status)
    monkeypatch.setattr(riffkit.subprocess, "run", run)
    return commands


def separate(tmp_path, model="scnet-large", **kwargs):
    (tmp_path / model / "song").mkdir(parents=True, exist_ok=True)
    return riffkit.separate_stems(tmp_path / "song.wav", tmp_path, model=model, **kwargs)


def device_of(command):
    return command[command.index("--device") + 1]


@pytest.mark.parametrize("model, script", [("scnet-large", "scnet_separate.py"), ("htdemucs_6s", "demucs_separate.py")])
def test_the_device_reaches_both_scripts(tmp_path, monkeypatch, model, script):
    commands = child(monkeypatch, (0, {"device": "cuda", "fell_back": ""}))
    used = {}
    separate(tmp_path, model, device="cuda", used=used)
    assert Path(commands[0][1]).name == script and device_of(commands[0]) == "cuda"
    assert used["device"] == "cuda"


CRASH = 0xC0000005 if os.name == "nt" else -signal.SIGSEGV


def test_a_gpu_driver_that_crashes_means_the_cpu(tmp_path, monkeypatch, capsys):
    commands = child(monkeypatch, (CRASH, {"device": "cuda", "fell_back": ""}), (0, {"device": "cpu", "fell_back": ""}))
    used = {}
    separate(tmp_path, used=used)
    assert [device_of(c) for c in commands] == ["auto", "cpu"]
    assert used["device"] == "cpu" and "driver" in used["fell_back"]
    assert "split on the CPU instead" in capsys.readouterr().out


@pytest.mark.parametrize("status, report", [
    (CRASH, {"device": "cpu"}), (CRASH, {}), (1, {"device": "cuda"}), (130, {"device": "cuda"}), (-9, {"device": "cuda"})])
def test_other_ways_to_stop_are_not_tried_again(tmp_path, monkeypatch, status, report):
    commands = child(monkeypatch, (status, report))
    with pytest.raises(RuntimeError):
        separate(tmp_path)
    assert len(commands) == 1


def riffkit_run(monkeypatch, tmp_path, *argv):
    asked = []

    def fake(audio, out, model, device):
        asked.append(device)
        folder = out / model / audio.stem
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "vocals.wav").touch()
        return folder
    monkeypatch.setattr(riffkit, "separate_stems", fake)
    monkeypatch.setattr(riffkit, "tune", lambda *a, **k: 0.0)
    monkeypatch.setattr("reaper_project.media_duration", lambda *a, **k: 10.0)
    assert riffkit.run([*map(str, argv), "--no-lyrics", "--output", str(tmp_path / "out")]) == 0
    return asked


def test_the_option_for_one_song_and_for_several(tmp_path, monkeypatch):
    one, two = tmp_path / "one.wav", tmp_path / "two.wav"
    one.touch(), two.touch()
    assert riffkit_run(monkeypatch, tmp_path, one) == ["auto"]
    assert riffkit_run(monkeypatch, tmp_path, one, "--device", "cuda") == ["cuda"]
    assert riffkit_run(monkeypatch, tmp_path, one, two, "--device", "cpu") == ["cpu", "cpu"]


def test_with_stems_the_option_is_ignored_and_says_so(tmp_path, monkeypatch, capsys):
    song, stems = tmp_path / "one.wav", tmp_path / "stems"
    song.touch(), stems.mkdir()
    (stems / "vocals.wav").touch()
    assert riffkit_run(monkeypatch, tmp_path, song, "--stems", stems, "--device", "cuda") == []
    assert "--device is ignored with --stems" in capsys.readouterr().out


def test_an_unknown_device_is_refused(tmp_path, capsys):
    with pytest.raises(SystemExit):
        riffkit.run([str(tmp_path / "one.wav"), "--device", "gpu"])
    assert "cuda" in capsys.readouterr().err
