"""`riffkit transcribe`, with a stand-in for the model and real ffmpeg."""

from __future__ import annotations

import collections
import errno
import json
import os
import shutil
import subprocess
import sys
import types
import wave
from pathlib import Path

import numpy as np
import pytest

import concert_transcript as ct
import riffkit
import setlist_split

ROOT = Path(__file__).resolve().parent.parent
SR = ct.SR
needs_ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg is not installed")

Word = collections.namedtuple("Word", "start end word probability")
Segment = collections.namedtuple("Segment", "start end text words")


class Whisper:
    """Hears one line in each piece, 1 to 2 s in, or whatever `hears` returns."""

    def __init__(self):
        self.lengths, self.options, self.made = [], [], []
        self.stop_at = None       # the piece (from 0) that raises `error`
        self.error = KeyboardInterrupt()
        self.hears = lambda n: [Segment(1.0, 2.0, f" line {n}", [Word(1.0, 1.5, " line", 0.9), Word(1.5, 2.0, f" {n}", 0.9)])]

    def WhisperModel(self, name, device=None, compute_type=None):
        self.made.append((name, device, compute_type))
        return self

    def transcribe(self, samples, **options):
        n = len(self.lengths)
        self.lengths.append(len(samples) / SR)
        self.options.append(options)

        def lazily():  # like the real one: the work, and any error, comes while reading
            yield from self.hears(n)
            if n == self.stop_at:
                raise self.error
        return lazily(), object()


@pytest.fixture
def whisper(monkeypatch):
    fake = Whisper()
    monkeypatch.setitem(sys.modules, "faster_whisper", types.SimpleNamespace(WhisperModel=fake.WhisperModel))
    return fake


class Concert:
    """A recording, and how long it is once decoded."""

    def __init__(self, folder: Path):
        self.path = folder / "show.mp3"
        self.path.write_bytes(b"the recording")
        self.output = folder / "show.json"
        self.unfinished = folder / "show.json.unfinished"
        self.seconds = 300.0

    def run(self, *options, output=None) -> int:
        """In pieces of 2 minutes: 0, 2 and 4 for the 5 minutes it is."""
        return ct.main([str(self.path), str(output or self.output), "--chunk-minutes", "2", *options])

    def lines(self) -> list[tuple[float, str]]:
        return [(s["start"], s["text"]) for s in json.loads(self.output.read_text())["segments"]]

    def files(self) -> list[str]:
        return sorted(p.name for p in self.path.parent.iterdir())


@pytest.fixture
def concert(tmp_path, monkeypatch):
    show = Concert(tmp_path)
    monkeypatch.setattr(ct, "load_audio", lambda audio: np.zeros(round(show.seconds * SR), dtype=np.float32))
    return show


def test_times_run_on_across_pieces_and_the_format_is_as_before(whisper, concert, capsys):
    assert concert.run() == 0
    data = json.loads(concert.output.read_text())
    assert set(data) == {"language", "segments"} and data["language"] == "en"
    assert [s["start"] for s in data["segments"]] == [1.0, 121.0, 241.0]
    assert data["segments"][1] == {
        "start": 121.0, "end": 122.0, "text": " line 1",
        "words": [{"word": " line", "start": 121.0, "end": 121.5}, {"word": " 1", "start": 121.5, "end": 122.0}],
    }
    assert whisper.made == [("small", "cpu", "int8")]
    assert whisper.options[0] == {"language": "en", "word_timestamps": True, "condition_on_previous_text": False}
    assert "[02:01.000 --> 02:02.000]  line 1" in capsys.readouterr().out
    assert concert.files() == ["show.json", "show.mp3"]


@pytest.mark.parametrize("seconds, lengths", [
    (300, [120, 120, 60]),         # a last piece of a minute stands on its own
    (299, [120, 179]),             # a shorter one is joined to the one before
    (240.01, [120, 120.01]),       # 160 samples alone crash faster-whisper 1.2.1
    (240, [120, 120]),
    (30, [30]),                    # a recording that is one short piece
])
def test_the_last_short_piece(whisper, concert, seconds, lengths):
    concert.seconds = seconds
    assert concert.run() == 0
    assert whisper.lengths == lengths


def test_it_says_how_long_it_may_take_before_it_starts(whisper, concert, capsys):
    concert.seconds = 90 * 60
    seen = []
    whisper.hears = lambda n: seen.append(capsys.readouterr().out) or []
    assert ct.main([str(concert.path)]) == 0
    assert "about 51 minutes" in seen[0]
    assert "10 of 90 minutes done" in seen[1]


@pytest.mark.parametrize("error, code, says", [
    (KeyboardInterrupt(), 130, "Stopped."),
    (OSError(errno.ENOSPC, "No space left on device"), 1, "The disk is full."),
    (MemoryError(), 1, "Not enough memory"),
])
def test_it_goes_on_after_a_stop(whisper, concert, capsys, error, code, says):
    whisper.stop_at, whisper.error = 1, error
    assert concert.run() == code
    err = capsys.readouterr().err
    assert says in err and "first 2 minutes" in err and "same command again" in err
    assert concert.files() == ["show.json.unfinished", "show.mp3"], "no transcript of half a concert"
    whisper.stop_at = None
    assert concert.run() == 0
    # The line heard in the piece that was stopped isn't in it twice.
    assert concert.lines() == [(1.0, " line 0"), (121.0, " line 2"), (241.0, " line 3")]
    assert whisper.lengths == [120, 120, 120, 60]
    assert "Going on after the first 2 minutes" in capsys.readouterr().out
    assert concert.files() == ["show.json", "show.mp3"]


def test_going_on_works_after_a_rename_and_with_other_pieces(whisper, concert):
    whisper.stop_at = 1
    concert.run()
    concert.path = concert.path.rename(concert.path.with_name("renamed.mp3"))
    assert ct.main([str(concert.path), str(concert.output), "--chunk-minutes", "1"]) == 0
    assert [start for start, _ in concert.lines()] == [1.0, 121.0, 181.0, 241.0]


def test_a_stop_before_the_first_piece_is_done_leaves_nothing(whisper, concert, capsys):
    whisper.stop_at = 0
    assert concert.run() == 130
    assert concert.files() == ["show.mp3"]
    assert "go on" not in capsys.readouterr().err


def test_unfinished_work_is_only_used_for_the_same_recording_and_model(whisper, concert, capsys):
    whisper.stop_at = 1
    concert.run()
    before = concert.unfinished.read_bytes()
    assert concert.run("--model", "medium") == 1
    assert "--model small" in capsys.readouterr().err
    concert.path.write_bytes(b"another recording")
    assert concert.run() == 1
    assert "another recording" in capsys.readouterr().err
    assert concert.unfinished.read_bytes() == before and not concert.output.exists()
    whisper.stop_at = None
    assert concert.run("--force") == 0
    assert len(concert.lines()) == 3


@pytest.mark.parametrize("broken", ["", "{", "[]", '{"segments": []}'])
def test_unfinished_work_that_is_damaged_is_reported(whisper, concert, capsys, broken):
    concert.unfinished.write_text(broken)
    assert concert.run() == 1
    assert "--force" in capsys.readouterr().err
    assert concert.unfinished.read_text() == broken


def test_a_transcript_is_only_replaced_with_force_and_only_when_done(whisper, concert, capsys):
    concert.output.write_text("mine")
    assert concert.run() == 1
    assert "there already" in capsys.readouterr().err and whisper.made == []
    whisper.stop_at = 1
    assert concert.run("--force") == 130
    assert "without --force" in capsys.readouterr().err
    assert concert.output.read_text() == "mine"
    whisper.stop_at = None
    assert concert.run() == 0
    assert len(concert.lines()) == 3 and whisper.lengths == [120, 120, 120, 60]


@pytest.mark.parametrize("full_after", [1, 2, 3])
def test_a_disk_that_fills_up_never_leaves_a_broken_file(whisper, concert, monkeypatch, capsys, full_after):
    """The first write is before the model starts, then one after each piece."""
    dump, writes = json.dump, []

    def dump_until_full(data, f):
        writes.append(1)
        if len(writes) > full_after:
            f.write('{"half":')
            raise OSError(errno.ENOSPC, "No space left on device")
        dump(data, f)
    monkeypatch.setattr(ct.json, "dump", dump_until_full)
    assert concert.run() == 1
    assert "The disk is full." in capsys.readouterr().err
    assert not concert.output.exists() and not list(concert.path.parent.glob("*.part"))
    if full_after > 1:
        assert json.loads(concert.unfinished.read_text())["done"] == (full_after - 1) * 120 * SR
    monkeypatch.setattr(ct.json, "dump", dump)
    assert concert.run() == 0
    assert [start for start, _ in concert.lines()] == [1.0, 121.0, 241.0]


def test_too_little_disk_space_stops_it_before_it_starts(whisper, concert, monkeypatch, capsys):
    monkeypatch.setattr(ct.shutil, "disk_usage", lambda folder: types.SimpleNamespace(free=5_000_000))
    assert concert.run() == 1
    assert "5 MB free, 20 MB needed" in capsys.readouterr().err
    assert whisper.made == [] and concert.files() == ["show.mp3"]


def test_a_recording_without_words_gives_an_empty_transcript_that_setlist_mode_reads(whisper, concert, capsys):
    whisper.hears = lambda n: []
    assert concert.run() == 0
    assert "No words were found" in capsys.readouterr().out
    transcript = setlist_split.load_transcript(concert.output)
    assert transcript == {"language": "en", "segments": []}


def test_without_an_output_file_it_goes_beside_the_recording(whisper, concert, monkeypatch, tmp_path_factory):
    monkeypatch.chdir(tmp_path_factory.mktemp("elsewhere"))
    assert ct.main([str(concert.path)]) == 0
    assert concert.output.exists() and not os.listdir()


def test_a_model_that_cannot_be_loaded(whisper, concert, monkeypatch, capsys):
    def fails(*args, **options):
        raise ValueError("Invalid model size 'smal'")
    monkeypatch.setitem(sys.modules, "faster_whisper", types.SimpleNamespace(WhisperModel=fails))
    assert concert.run("--model", "smal") == 1
    assert "smal" in capsys.readouterr().err
    assert concert.files() == ["show.mp3"]


@pytest.mark.parametrize("arguments, says", [
    (["none.mp3"], "File not found"),
    (["show.mp3", "show.mp3", "--force"], "can't be written"),
    (["show.mp3", "nowhere/show.json"], "There is no folder"),
])
def test_wrong_files(whisper, concert, monkeypatch, capsys, arguments, says):
    monkeypatch.chdir(concert.path.parent)
    assert ct.main(arguments) == 1
    assert says in capsys.readouterr().err
    assert concert.path.read_bytes() == b"the recording"


@pytest.mark.parametrize("minutes", ["0", "-1", "0.5", "nan", "inf"])
def test_pieces_are_at_least_a_minute(concert, minutes):
    with pytest.raises(SystemExit) as stop:
        ct.main([str(concert.path), "--chunk-minutes", minutes])
    assert stop.value.code == 2


# ---- With real ffmpeg ----

def write_wav(path: Path, samples) -> Path:
    with wave.open(str(path), "wb") as f:
        f.setnchannels(2)
        f.setsampwidth(2)
        f.setframerate(44100)
        f.writeframes(np.repeat(samples.astype("<i2"), 2).tobytes())
    return path


@needs_ffmpeg
def test_a_recording_is_decoded_to_16_khz_mono(tmp_path):
    # A colon and a dash: ffmpeg would take such names for an address and an option.
    name = "-a b.wav" if os.name == "nt" else "-12:30 a b.wav"
    samples = ct.load_audio(write_wav(tmp_path / name, np.full(3 * 44100, 8192)))
    assert samples.dtype == np.float32 and len(samples) == 3 * SR
    assert 0.2 < samples[SR] < 0.4


@needs_ffmpeg
def test_a_silent_file(whisper, tmp_path, capsys):
    whisper.hears = lambda n: []
    path = write_wav(tmp_path / "silent.wav", np.zeros(5 * 44100))
    assert ct.main([str(path)]) == 0
    assert "No words were found" in capsys.readouterr().out
    assert json.loads((tmp_path / "silent.json").read_text()) == {"language": "en", "segments": []}


@needs_ffmpeg
@pytest.mark.parametrize("make, says", [
    (lambda p: p.write_text("not music"), "ffmpeg can't read show.wav"),
    (lambda p: p.write_bytes(b""), "ffmpeg can't read show.wav"),
    (lambda p: write_wav(p, np.zeros(441)), "less than a second"),
])
def test_a_file_ffmpeg_cannot_read(whisper, tmp_path, capsys, make, says):
    make(tmp_path / "show.wav")
    assert ct.main([str(tmp_path / "show.wav")]) == 1
    assert says in capsys.readouterr().err
    assert whisper.made == [] and [p.name for p in tmp_path.iterdir()] == ["show.wav"]


def test_without_ffmpeg(tmp_path, monkeypatch, capsys):
    (tmp_path / "show.mp3").write_bytes(b"x")

    def missing(command, **options):
        raise FileNotFoundError(2, "No such file", command[0])
    monkeypatch.setattr(ct.subprocess, "Popen", missing)
    assert ct.main([str(tmp_path / "show.mp3")]) == 1
    assert "ffmpeg isn't installed" in capsys.readouterr().err


# ---- The command and the script ----

def test_riffkit_transcribe_runs_it(whisper, concert, monkeypatch):
    monkeypatch.setattr(sys, "argv", ["riffkit", "transcribe", str(concert.path)])
    with pytest.raises(SystemExit) as stop:
        riffkit.main()
    assert stop.value.code == 0
    assert concert.output.exists()


def test_the_script_runs_the_same_code(tmp_path):
    script = ROOT / "scripts" / "transcribe_concert.py"
    done = subprocess.run([sys.executable, str(script), str(tmp_path / "none.mp3"), "x.json"], capture_output=True, text=True, cwd=tmp_path)
    assert done.returncode == 1
    assert "Error: File not found" in done.stderr


def test_an_installed_riffkit_has_it():
    assert '"concert_transcript.py"' in (ROOT / "pyproject.toml").read_text(encoding="utf-8")
