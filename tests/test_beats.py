"""beats.py without the model: the file, the counting, and what a run says."""
from __future__ import annotations

import json
import subprocess
import sys
import types
from pathlib import Path

import numpy as np
import pytest

import beats
import riffkit

ROOT = Path(__file__).resolve().parent.parent
REAL_MAKE = beats.make  # conftest.py puts a stand-in in its place for every test


def every(length, n, start=0.5):
    return [round(start + i * length, 2) for i in range(n)]


# --- the file ---

def test_the_file_is_as_the_next_jobs_expect_it(tmp_path):
    path = tmp_path / "beats.json"
    beats.write(path, [beats.Beat(0.52, 1), beats.Beat(1.03, 2)])
    assert json.loads(path.read_text()) == {
        "version": 1, "steady": True, "beats": [{"time": 0.52, "beat": 1}, {"time": 1.03, "beat": 2}]}
    assert beats.read(path) == [(0.52, 1), (1.03, 2)]
    beats.write(path, [])
    assert json.loads(path.read_text()) == {"version": 1, "steady": False, "beats": []}
    assert beats.read(path) == []
    assert [p.name for p in tmp_path.iterdir()] == ["beats.json"]


@pytest.mark.parametrize("text, why", [
    ("not json", "isn't a riffkit beats file"),
    ("[]", "isn't a riffkit beats file"),
    ('{"version": 1, "steady": true}', "isn't a riffkit beats file"),
    ('{"version": 2, "steady": true, "beats": []}', "version 2"),
    ('{"version": 1, "steady": true, "beats": [{"time": 2, "beat": 1}, {"time": 1, "beat": 2}]}', "time order"),
    ('{"version": 1, "steady": true, "beats": [{"time": 2, "beat": 0}]}', "below 1"),
    ('{"version": 1, "steady": true, "beats": [{"time": NaN, "beat": 1}]}', "below 0"),
])
def test_a_file_that_cannot_be_used(tmp_path, text, why):
    path = tmp_path / "beats.json"
    path.write_text(text)
    with pytest.raises(beats.ReadError, match=why):
        beats.read(path)


# --- counting ---

def test_bars_are_counted_from_the_downbeats():
    times = every(0.5, 12)
    found = beats.count(times, [times[2], times[6], times[10]])
    assert [b.beat for b in found] == [3, 4, 1, 2, 3, 4, 1, 2, 3, 4, 1, 2]
    assert [b.time for b in found] == times


def test_a_missed_downbeat_is_filled_in():
    times = every(0.5, 21)
    found = beats.count(times, [times[i] for i in (0, 4, 12, 16)])  # none at 8 or 20
    assert [i for i, b in enumerate(found) if b.beat == 1] == [0, 4, 8, 12, 16, 20]


def test_a_bar_of_another_length_is_left_alone():
    times = every(0.5, 14)
    found = beats.count(times, [times[i] for i in (0, 4, 10)])
    assert [b.beat for b in found][4:10] == [1, 2, 3, 4, 5, 6]


def test_one_downbeat_is_no_bar():
    assert beats.count(every(0.5, 12), [0.5]) == []


def test_steady():
    assert beats.is_steady(every(0.5, 40))
    drifting = np.cumsum(60 / np.linspace(100, 110, 60)).tolist()
    assert beats.is_steady(drifting)
    with_a_gap = every(0.5, 20) + every(0.5, 20, start=16)
    assert beats.is_steady(with_a_gap)
    assert not beats.is_steady(every(0.5, 7))
    assert not beats.is_steady([])
    assert not beats.is_steady(np.cumsum(np.random.default_rng(1).uniform(0.2, 1.4, 60)).tolist())


def test_when_there_is_nothing_to_hear_the_model_is_not_asked(monkeypatch):
    monkeypatch.setattr(beats, "hear", lambda samples: pytest.fail("asked"))
    assert beats.find_in(np.zeros(beats.SAMPLE_RATE * 5, np.float32)) == []
    assert beats.find_in(np.ones(100, np.float32)) == []
    assert beats.find_in(np.zeros(0, np.float32)) == []


def test_the_model_has_to_be_sure(monkeypatch):
    times = every(0.5, 16)
    sound = np.ones(beats.SAMPLE_RATE * 9, np.float32)
    monkeypatch.setattr(beats, "hear", lambda samples: (times, times[::4], 0.95))
    assert [b.beat for b in beats.find_in(sound)] == [1, 2, 3, 4] * 4
    monkeypatch.setattr(beats, "hear", lambda samples: (times, times[::4], 0.7))
    assert beats.find_in(sound) == []


# --- the model file ---

def test_a_download_that_is_not_the_pinned_model_is_refused(tmp_path, monkeypatch):
    import io

    monkeypatch.setattr(beats, "model_file", lambda: tmp_path / "m" / "small0.ckpt")
    monkeypatch.setattr(beats.urllib.request, "urlopen", lambda request, timeout: io.BytesIO(b"something else"))
    with pytest.raises(RuntimeError, match="refusing it"):
        beats.fetch_model()
    assert not (tmp_path / "m").exists()


# --- in a run ---

@pytest.fixture
def child(monkeypatch):
    """Stands in for the process make() starts. Set .does to a function of the output path."""
    state = types.SimpleNamespace(calls=[], does=lambda out: (0, ""))

    real_run = subprocess.run

    def run(command, **kwargs):
        if not any(str(part).endswith("beats.py") for part in command):
            return real_run(command, **kwargs)
        state.calls.append(command)
        code, stderr = state.does(Path(command[-1]))
        return subprocess.CompletedProcess(command, code, None, stderr)

    monkeypatch.setattr(beats.subprocess, "run", run)
    return state


def test_a_file_that_is_there_is_kept(tmp_path, child, capsys):
    path = tmp_path / "beats.json"
    beats.write(path, [beats.Beat(1, 1), beats.Beat(2, 2)])
    before = path.read_bytes()
    REAL_MAKE(tmp_path / "song.mp3", tmp_path)
    said = capsys.readouterr().out
    assert child.calls == [] and path.read_bytes() == before
    assert "kept" in said and f"delete {path}" in said


def test_a_file_the_user_broke_is_kept_too(tmp_path, child, capsys):
    path = tmp_path / "beats.json"
    path.write_text('{"version": 1, "steady": true, "beats": [')
    REAL_MAKE(tmp_path / "song.mp3", tmp_path)
    assert child.calls == [] and path.read_text().endswith("[")
    assert "correct it, or delete it" in capsys.readouterr().out


@pytest.mark.parametrize("code, stderr, said", [
    (1, "a warning\nffmpeg could not decode song.mp3\n", "ffmpeg could not decode song.mp3"),
    (3, "", "stopped with code 3"),
    (-9, "", "out of memory"),
])
def test_a_failure_is_one_plain_line(tmp_path, child, capsys, code, stderr, said):
    child.does = lambda out: (code, stderr)
    REAL_MAKE(tmp_path / "song.mp3", tmp_path)
    out = capsys.readouterr().out
    assert out.count("\n") == 1 and said in out


def test_the_process_itself_fails_in_one_line(tmp_path):
    done = subprocess.run([sys.executable, str(ROOT / "beats.py"), str(tmp_path / "none.mp3"), str(tmp_path / "beats.json")],
                          capture_output=True, text=True)
    assert done.returncode == 1 and "Traceback" not in done.stderr and done.stderr.count("\n") == 1
    assert list(tmp_path.iterdir()) == []


def run_with_stems(tmp_path, monkeypatch, *options, make=None):
    import song_tuning
    import usage_notice

    song, stems = tmp_path / "song.wav", tmp_path / "stems"
    stems.mkdir()
    import wave
    for path in (song, stems / "vocals.wav", stems / "drums.wav"):
        with wave.open(str(path), "wb") as w:
            w.setnchannels(1), w.setsampwidth(2), w.setframerate(8000)
            w.writeframes(bytes(16000))
    monkeypatch.setattr(usage_notice, "ensure_accepted", lambda: None)
    monkeypatch.setattr(riffkit, "tune", lambda *a: 0.0)
    asked = []
    monkeypatch.setattr(beats, "make", make or (lambda audio, folder: asked.append((audio, folder))))
    assert riffkit.run([str(song), "--stems", str(stems), "--no-lyrics", *options]) == 0
    assert (stems / "song.RPP").exists()
    return asked, song, stems


def test_a_run_finds_the_beats_of_the_original(tmp_path, monkeypatch):
    asked, song, stems = run_with_stems(tmp_path, monkeypatch)
    assert asked == [(song, stems)]


def test_no_beats(tmp_path, monkeypatch):
    assert run_with_stems(tmp_path, monkeypatch, "--no-beats")[0] == []


def test_the_project_is_finished_when_the_beats_fail(tmp_path, monkeypatch, child, capsys):
    child.does = lambda out: (1, "couldn't download the Beat This! model (no network)")
    _, _, stems = run_with_stems(tmp_path, monkeypatch, make=REAL_MAKE)
    assert "Beats: not found, couldn't download" in capsys.readouterr().out
    assert not (stems / "beats.json").exists()


def test_the_wheel_has_the_module_and_the_licences():
    text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    for name in ('"beats.py"', '"third_party/beat_this/LICENSE"', '"third_party/beat_this/LICENSE-BS-RoFormer"'):
        assert name in text
        assert (ROOT / name.strip('"')).is_file()
