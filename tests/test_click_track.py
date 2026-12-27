"""The Click track and the count-in: the sound file and the project text.

How REAPER plays them was measured in REAPER itself: docs/TESTING.md, "The click
and the count-in in REAPER".
"""
from __future__ import annotations

import array
import re
import sys
import wave
from pathlib import Path

import pytest

import beats as beats_file
import click_track
import reaper_project as rp
import riffkit
from test_midi_tracks import heard, tracks, wav  # noqa: F401  (heard is a fixture)
from test_tempo_map import drifting, found, run, song, without_ids  # noqa: F401  (found is a fixture)


def clicks(path):
    """[(time, loudest sample from 0 to 1)] of every sound in the file, and its length."""
    with wave.open(str(path)) as f:
        rate, samples = f.getframerate(), array.array("h", f.readframes(f.getnframes()))
    if sys.byteorder == "big":
        samples.byteswap()
    sounds, i = [], 0
    longest = round(click_track.SECONDS * rate)
    while i < len(samples):
        if samples[i]:
            sounds.append((i / rate, max(map(abs, samples[i:i + longest])) / 32767))
            i += longest
        else:
            i += 1
    return sounds, len(samples) / rate


@pytest.mark.parametrize("beats", [
    song(120, length=20), song(drifting, length=30), song(150, meter=3, length=20, start=1.4, first=3),
], ids=["steady", "drifting", "3/4 with a pickup"])
def test_a_click_on_every_beat_louder_on_the_first(tmp_path, beats):
    sounds, length = clicks(click_track.write(tmp_path / "c.wav", beats, 31.0))
    assert length == pytest.approx(31.0, abs=0.001)
    assert len(sounds) == len(beats)
    for (time, loudness), (beat, number) in zip(sounds, beats):
        assert time == pytest.approx(beat, abs=0.0001)
        assert loudness == pytest.approx(0.7 if number == 1 else 0.35, abs=0.01)


def test_a_click_at_either_end_of_the_song(tmp_path):
    sounds, _ = clicks(click_track.write(tmp_path / "c.wav", [(0.0, 1), (1.99, 2)], 2.0))
    assert [time for time, _ in sounds] == pytest.approx([0.0, 1.99], abs=0.0001)
    # A length that couldn't be measured is 0: the file goes on to the last beat.
    assert clicks(click_track.write(tmp_path / "c.wav", [(0.0, 1), (1.99, 2)], 0))[1] > 1.99


def project(tmp_path, beats=(), **more):
    for name in ("vocals", "drums"):
        (tmp_path / f"{name}.wav").write_bytes(b"\0")
    return rp.write_reaper_project(tmp_path / "s.RPP", tmp_path, length_seconds=20, beats=beats, **more).read_text()


def test_click_and_count_in_are_there_and_off(tmp_path):
    text = project(tmp_path, song(length=20))
    block = text.split("<TRACK")[-1]
    assert 'NAME "Click"' in block and "MUTESOLO 1 0 0" in block and "POSITION 0\n" in block
    assert 'FILE "riffkit-click.wav"' in block and (tmp_path / "riffkit-click.wav").exists()
    # 8: count in before playback, and nothing else; odd would be on. 1 bar.
    assert re.findall(r"^  <METRONOME (\d+) (\d+)$", text, re.M) == [("8", "1")]


def test_nothing_else_in_the_project_changes(tmp_path):
    beats = song(length=20)
    lyrics = [{"start": 1.5, "end": 3.0, "text": "la"}]
    text = without_ids(project(tmp_path, beats, lyrics=lyrics))
    before = without_ids(project(tmp_path, lyrics=lyrics))
    *blocks, click = text.split("  <TRACK ")[1:]
    assert "".join(blocks) + ">\n" == "".join(before.split("  <TRACK ")[1:]) and 'NAME "Click"' in click


@pytest.mark.parametrize("beats", [(), [(1.0, 1)]], ids=["none", "one bar"])
def test_no_beats_no_click_and_no_count_in(tmp_path, beats):
    text = project(tmp_path, beats)
    assert "Click" not in text and "METRONOME" not in text
    assert not (tmp_path / "riffkit-click.wav").exists()


def test_the_file_is_never_taken_for_a_stem(tmp_path):
    project(tmp_path, song(length=20))
    names, skipped = rp.classify_stem_files(tmp_path)
    assert list(names) == ["Vocals", "Drums"]
    assert [(path.name, why) for path, why in skipped] == [("riffkit-click.wav", "a click track")]


def test_my_part_midi_and_both_shifts_leave_the_click_alone(tmp_path, found):  # noqa: F811
    import song_tuning

    [rpp] = run(tmp_path, "--midi", "--my-part", "bass", "--shift-pitch", "1")
    block = tracks(rpp)["Click"]
    sound = (rpp.parent / "riffkit-click.wav").read_bytes()
    assert "PLAYRATE 1 1 0 " in block and "MUTESOLO 1" in block
    assert "PLAYRATE 1 1 1 " in tracks(rpp)["Vocals"]
    assert song_tuning.main([str(rpp.parent), "2"]) == 0
    assert tracks(rpp)["Click"] == block and "PLAYRATE 1 1 2 " in tracks(rpp)["Vocals"]
    assert (rpp.parent / "riffkit-click.wav").read_bytes() == sound


def test_a_run_says_what_it_made(tmp_path, found, capsys):  # noqa: F811
    [rpp] = run(tmp_path)
    assert "Click" in tracks(rpp)
    assert "  Click: a muted Click track, and a one-bar count-in, off\n" in capsys.readouterr().out


def test_a_run_without_a_steady_beat_says_why(tmp_path, found, monkeypatch, capsys):  # noqa: F811
    monkeypatch.setattr(beats_file, "make", lambda audio, stems: beats_file.write(stems / "beats.json", []))
    [rpp] = run(tmp_path)
    assert "Click" not in tracks(rpp)
    out = capsys.readouterr().out
    assert "beats.json has no steady beat" in out and "Click: no Click track or count-in" in out


def test_the_wheel_has_the_module():
    assert '"click_track.py"' in (Path(riffkit.__file__).parent / "pyproject.toml").read_text(encoding="utf-8")
