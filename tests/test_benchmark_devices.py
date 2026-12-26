"""scripts/benchmark_devices.py: its rows, with a stand-in for the separation."""

import csv
import importlib
import sys
import wave
from pathlib import Path

import pytest

pytest.importorskip("numpy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
bd = importlib.import_module("benchmark_devices")


@pytest.fixture
def times(tmp_path, monkeypatch):
    """Run the script with devices that take a given time, or fail."""
    def run(devices, song=None):
        clock, calls = [0.0], []

        def separate(audio, out, model, device, used):
            calls.append((device, audio.name))
            outcome = devices[device]
            if isinstance(outcome, Exception):
                raise outcome
            seconds, report = outcome
            clock[0] += seconds if audio.name != "warm-up.wav" else 1000  # must not be counted
            used.update(report)
        monkeypatch.setattr(bd, "devices_here", lambda: (list(devices), "GeForce Test"))
        monkeypatch.setattr(bd.riffkit, "separate_stems", separate)
        monkeypatch.setattr(bd.benchmark.time, "monotonic", lambda: clock[0])
        monkeypatch.setattr(bd.reaper_project, "media_duration", lambda path: 240.0)
        log = tmp_path / "log.csv"
        code = bd.main([*([str(song)] if song else ["--seconds", "1"]), "--log", str(log)])
        with open(log, newline="") as f:
            return code, {row["device"]: row for row in csv.DictReader(f)}, calls
    return run


CPU = (600, {"device": "cpu", "fell_back": ""})


def test_a_row_for_each_device(times, capsys):
    code, rows, calls = times({"cpu": CPU, "cuda": (40, {"device": "cuda", "fell_back": "", "gpu_peak_mb": 2100})})
    assert code == 0
    assert calls == [("cpu", "warm-up.wav"), ("cpu", "test sound.wav"), ("cuda", "warm-up.wav"), ("cuda", "test sound.wav")]
    assert rows["cpu"]["seconds"] == "600.0" and rows["cpu"]["speed_vs_cpu"] == "1.0"
    assert rows["cuda"]["seconds"] == "40.0" and rows["cuda"]["speed_vs_cpu"] == "15.0"
    assert rows["cuda"]["gpu_peak_mb"] == "2100" and rows["cuda"]["gpu"] == "GeForce Test"
    assert rows["cpu"]["cpu"] == bd.benchmark.cpu_name()
    assert "15.0x" in capsys.readouterr().out


def test_a_fallback_is_never_given_as_a_gpu_time(times, capsys):
    code, rows, _ = times({"cpu": CPU, "cuda": (610, {"device": "cpu", "fell_back": "The GPU ran out of memory"})})
    assert code == 0
    assert rows["cuda"]["result"] == "fell back to the CPU: The GPU ran out of memory"
    assert rows["cuda"]["speed_vs_cpu"] == ""
    assert "fell back to the CPU" in capsys.readouterr().out


def test_a_device_that_says_nothing_is_not_trusted(times):
    _, rows, _ = times({"cpu": CPU, "mps": (50, {})})
    assert rows["mps"]["result"].startswith("fell back") and rows["mps"]["speed_vs_cpu"] == ""


def test_a_failure_is_a_row_too(times):
    code, rows, _ = times({"cpu": CPU, "cuda": RuntimeError("SCNet failed (see the error above)")})
    assert code == 1 and rows["cuda"]["result"].startswith("failed: SCNet") and rows["cuda"]["seconds"] == ""
    assert rows["cpu"]["result"] == "ok"


def test_your_own_song(times, tmp_path):
    song = tmp_path / "Mine.wav"
    song.touch()
    _, rows, calls = times({"cpu": CPU}, song=song)
    assert calls[-1] == ("cpu", "Mine.wav") and rows["cpu"]["song"] == "Mine.wav"


@pytest.mark.parametrize("seconds", [1, 2.5])
def test_the_test_sound_has_the_length_asked_for_and_sound_in_it(tmp_path, seconds):
    path = bd.write_test_sound(tmp_path / "a.wav", seconds)
    with wave.open(str(path)) as f:
        assert (f.getnchannels(), f.getframerate(), f.getnframes()) == (2, 44100, seconds * 44100)
    assert bd.benchmark.wav_has_sound(path)


def test_the_devices_of_this_computer():
    pytest.importorskip("torch")
    devices, gpu = bd.devices_here()
    assert devices[0] == "cpu" and bool(gpu) == (len(devices) > 1)
