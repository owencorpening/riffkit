"""chords.py on sounds made here, the file, a run, and scripts/score_chords.py."""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pytest

np = pytest.importorskip("numpy")

import beats
import chords
import riffkit
import song_key
import song_tuning
from chords import Chord
from song_key import Key

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import measure_chords as mc  # noqa: E402
import score_chords as sc  # noqa: E402

REAL_MAKE = chords.make  # conftest.py puts a stand-in in its place for every test
SR = song_tuning.SAMPLE_RATE


# --- the file ---

def test_the_file_is_as_the_next_jobs_expect_it(tmp_path):
    path = tmp_path / "chords.json"
    chords.write(path, [Chord(0.0, 2.1, "F#m"), Chord(2.1, 4.0, "N")])
    assert json.loads(path.read_text()) == {
        "version": 1, "chords": [{"start": 0.0, "end": 2.1, "name": "F#m"}, {"start": 2.1, "end": 4.0, "name": "N"}]}
    assert chords.read(path) == [(0.0, 2.1, "F#m"), (2.1, 4.0, "N")]
    chords.write(path, [])
    assert json.loads(path.read_text()) == {"version": 1, "chords": []} and chords.read(path) == []
    assert [p.name for p in tmp_path.iterdir()] == ["chords.json"]


@pytest.mark.parametrize("text, why", [
    ("not json", "isn't a riffkit chords file"),
    ("[]", "isn't a riffkit chords file"),
    ('{"version": 2, "chords": []}', "version 2"),
    ('{"version": 1, "chords": [{"start": 2, "end": 1, "name": "G"}]}', "doesn't end after"),
    ('{"version": 1, "chords": [{"start": 0, "end": NaN, "name": "G"}]}', "doesn't end after"),
    ('{"version": 1, "chords": [{"start": 0, "end": 1, "name": " "}]}', "without a name"),
    ('{"version": 1, "chords": [{"start": 0, "end": 2, "name": "G"}, {"start": 1, "end": 3, "name": "D"}]}', "overlap"),
])
def test_a_file_that_cannot_be_used(tmp_path, text, why):
    path = tmp_path / "chords.json"
    path.write_text(text)
    with pytest.raises(chords.ReadError, match=why):
        chords.read(path)


# --- names ---

@pytest.mark.parametrize("key, wanted", [
    (None, "C Db D Eb E F F# G Ab A Bb B"),
    (Key(0, False), "C Db D Eb E F F# G Ab A Bb B"),       # C major
    (Key(4, False), "C C# D D# E F F# G G# A Bb B"),       # E major
    (Key(6, True), "C C# D Eb E F F# G G# A Bb B"),        # F# minor
    (Key(5, False), "C Db D Eb E F Gb G Ab A Bb B"),       # F major
    (Key(0, True), "C Db D Eb E F Gb G Ab A Bb B"),        # C minor
])
def test_sharps_or_flats_follow_the_key(key, wanted):
    assert " ".join(chords.name(root, "", key) for root in range(12)) == wanted


def test_names_a_guitarist_reads():
    assert [chords.name(6, "m"), chords.name(10, ""), chords.name(7, "7"), chords.name(1, "m")] == ["F#m", "Bb", "G7", "C#m"]
    assert chords.name(6, "m", Key(1, False)) == "Gbm"  # in Db major


# --- finding them ---

def hear(x):
    tuning, _ = song_tuning.listen(x)
    return chords.find_in(x, tuning.cents or 0.0)


@pytest.mark.parametrize("home", range(12))
def test_every_key_at_its_own_tuning(home):
    x, truth = mc.song("0M 9m 5M 77", home, "strummed", home, home * 7 - 40, 1.5, mc.pluck, False, seconds=18)
    seconds = mc.compare(hear(x), truth)
    assert seconds["right"] >= 0.85 * sum(seconds.values())


def test_the_measured_offset_matters():
    x, truth = mc.song("0M 7M 9m 5M", 2, "strummed", 1, 40, 1.5, mc.pluck, False, seconds=12)
    assert song_tuning.listen(x)[0].cents == pytest.approx(40, abs=4)
    assert mc.compare(chords.find_in(x, 40), truth)["right"] > 10
    assert mc.compare(chords.find_in(x, -60), truth)["right"] < 1


@pytest.mark.parametrize("what", ["silence", "hiss", "one note", "root and fifth only", "five notes in a row"])
def test_what_it_cannot_tell_has_no_name(what):
    x = mc.nothing(what, 3)
    assert [c for _, _, c in hear(x)] == [None]


def test_a_silence_inside_a_song_has_no_name():
    x, _ = mc.song("0M 5M", 0, "strummed", 1, 0, 2.0, mc.pluck, False, seconds=8)
    found = hear(np.concatenate([x, np.zeros(4 * SR), x]))
    assert [c for a, b, c in found if a < 10 < b] == [None]
    assert found[0][0] == 0 and found[-1][1] == pytest.approx(20, abs=0.01)
    assert all(a[1] == b[0] for a, b in zip(found, found[1:]))  # no gaps


def test_nothing_or_next_to_nothing():
    assert all(c is None for _, _, c in chords.find_in(np.zeros(10), 0.0))
    assert chords.find_in(np.zeros(0), 0.0) == []


def test_changes_snap_to_the_nearest_beat():
    found = [(0.0, 1.9, 0), (1.9, 4.2, 7), (4.2, 9.0, 5), (9.0, 12.0, 0)]
    every_half = [i * 0.5 for i in range(11)]  # to 5.0; the last change is far from any beat
    assert chords.snap(found, every_half) == [(0.0, 2.0, 0), (2.0, 4.0, 7), (4.0, 9.0, 5), (9.0, 12.0, 0)]
    assert chords.snap(found, []) == found


def test_two_changes_at_one_beat_leave_no_empty_chord():
    assert chords.snap([(0.0, 1.9, 0), (1.9, 2.1, 7), (2.1, 4.0, 5)], [0.0, 1.0, 2.0, 3.0, 4.0]) == [(0.0, 2.0, 0), (2.0, 4.0, 5)]


# --- in a run ---

@pytest.fixture
def stems(tmp_path, monkeypatch):
    """A folder of stems, with a stand-in for ffmpeg that gives this song for
    "other" and fails on the vocals and the drums."""
    import setlist_split
    import usage_notice

    x, _ = mc.song("0m 5m 0m 77", 9, "strummed", 1, 0, 2.0, mc.pluck, True, seconds=24)  # Am Dm Am E7
    folder = tmp_path / "stems"
    folder.mkdir()
    for name in ("vocals", "drums", "other"):
        (folder / f"{name}.wav").write_bytes(b"")
    (tmp_path / "Song.wav").write_bytes(b"")

    def load(path, rate=None):
        assert Path(path).name == "other.wav", f"listened to {path}"
        return x.astype(np.float32)

    monkeypatch.setattr(setlist_split, "load_mono_audio", load)
    monkeypatch.setattr(usage_notice, "ensure_accepted", lambda: None)
    monkeypatch.setattr(chords, "make", REAL_MAKE)
    import reaper_project

    monkeypatch.setattr(reaper_project, "media_duration", lambda path: 24.0)
    return folder


def run(stems, *options):
    return riffkit.run([str(stems.parent / "Song.wav"), "--stems", str(stems), "--no-lyrics", *options])


def names(folder):
    return [c.name for c in chords.read(folder / "chords.json")]


def test_a_run_writes_the_chords(stems, capsys):
    assert run(stems) == 0
    assert names(stems) == ["Am", "Dm", "Am", "E7"] * 3
    assert "Chords: 12 chords, mostly Am" in capsys.readouterr().out


def test_after_separation_too(stems, monkeypatch, tmp_path):
    monkeypatch.setattr(riffkit, "separate_stems", lambda audio, out, model=None, device="auto": stems)
    assert riffkit.run([str(tmp_path / "Song.wav"), "--output", str(tmp_path / "out"), "--no-lyrics"]) == 0
    assert names(stems)[:2] == ["Am", "Dm"]


def test_no_chords(stems, capsys):
    assert run(stems, "--no-chords") == 0
    assert not (stems / "chords.json").exists() and "Chords:" not in capsys.readouterr().out


def test_the_beats_are_used_when_they_are_there(stems):
    (stems / "beats.json").write_text(json.dumps(
        {"version": 1, "steady": True, "beats": [{"time": 0.1 + i / 2, "beat": i % 4 + 1} for i in range(48)]}))
    run(stems)
    assert [c.start for c in chords.read(stems / "chords.json")][1:4] == [2.1, 4.1, 6.1]


def test_corrections_are_kept(stems, capsys):
    chords.write(stems / "chords.json", [Chord(0, 24, "Gsus4")])
    run(stems)
    assert names(stems) == ["Gsus4"] and "kept the ones" in capsys.readouterr().out
    (stems / "chords.json").write_text("oops")
    assert run(stems) == 0
    assert (stems / "chords.json").read_text() == "oops" and "left as it is" in capsys.readouterr().out


def test_a_failure_leaves_a_finished_project(stems, monkeypatch, capsys):
    monkeypatch.setattr(chords, "find_in", lambda *a: 1 / 0)
    assert run(stems) == 0
    assert "TRACK" in (stems / "Song.RPP").read_text() and not (stems / "chords.json").exists()
    assert "Chords: not found, division by zero" in capsys.readouterr().out


def test_no_tuning_is_no_chord(stems, monkeypatch):
    monkeypatch.setattr(song_tuning, "listen", lambda x: (song_tuning.Tuning(None, why="test"), []))
    run(stems)
    assert chords.read(stems / "chords.json") == [(0.0, 24.0, "N")]


def test_the_wheel_has_the_module():
    assert '"chords.py"' in (ROOT / "pyproject.toml").read_text(encoding="utf-8")


# --- scripts/score_chords.py ---

CHART = "# my song\n0:00.0 G\n0:04 D/F#  first verse\n0:06 Em7\n0:08 Asus4\n0:10 A9\n0:12 N\n0:14 end\n"


def test_the_score(tmp_path, capsys):
    chart = tmp_path / "chart.txt"
    chart.write_text(CHART)
    chords.write(tmp_path / "chords.json", [Chord(0, 3, "G"), Chord(3, 6, "D"), Chord(6, 8, "Em"), Chord(8, 12, "A"), Chord(12, 14, "N")])
    assert sc.main([str(chart), str(tmp_path)]) == 0
    out = capsys.readouterr().out
    # 3 of G, 2 of D, 2 of Em and 2 of nothing, out of 12; A for A9 is right but for the seventh.
    assert "Right for 75% of the 12 seconds" in out and "Another 17% is right but for a seventh; 0% has no name" in out
    assert "2 seconds more were left out" in out and re.search(r"0:00\.0  G +Riffkit: G D", out)


def test_names_mean_the_same_however_they_are_spelled():
    assert sc.simplify("Db") == sc.simplify("C#") == (1, "") and sc.simplify("Cb") == (11, "")
    assert [sc.simplify(n) for n in ("Bbm7", "Fmaj7", "G/B", "E7#9", "B5", "Bdim", "NC")] == [(10, "m"), (5, ""), (7, ""), (4, "7"), "other", "other", "N"]


@pytest.mark.parametrize("text, why", [
    ("0:00 G\n", "last row"), ("0:00 G\n0:04 D\n", "last row"), ("G\n0:04 end", "line 1 needs a time"),
    ("0:04 G\n0:02 D\n0:06 end", "line 2 isn't later"), ("0:00 H\n0:04 end", "line 1: 'H' isn't a chord"),
    ("0:00 G\n0:02 end\n0:04 D\n0:05 end", "comes after"),
])
def test_a_chart_that_cannot_be_used(tmp_path, capsys, text, why):
    chart = tmp_path / "chart.txt"
    chart.write_text(text)
    chords.write(tmp_path / "chords.json", [Chord(0, 14, "G")])
    assert sc.main([str(chart), str(tmp_path)]) == 2
    assert why in capsys.readouterr().err
