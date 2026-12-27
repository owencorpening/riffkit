"""The grid that follows the song: the tempo map in the .RPP, read back.

The way it is read here (points hold until the next one, a time signature starts
a bar) was compared with REAPER 7.45 itself: docs/TESTING.md, "The tempo map in REAPER".
"""
from __future__ import annotations

import random
import re
from pathlib import Path

import pytest

import beats as beats_file
import riffkit
import tempo_map
from test_midi_tracks import NOTES, heard, notes_in, separate, tracks, wav  # noqa: F401  (heard is a fixture)

import reaper_project as rp


def song(bpm=120.0, meter=4, length=180.0, start=0.52, first=1, jitter=0.0):
    """Beats as beats.json has them, in steps of 20 ms. bpm can depend on the time."""
    rng = random.Random(7)
    found, time, n = [], start, first - 1
    while time < length:
        found.append((round((time + rng.gauss(0, jitter)) / 0.02) * 0.02, n % meter + 1))
        time += 60 / (bpm(time) if callable(bpm) else bpm)
        n += 1
    return found


def drifting(time):
    return 100 + 10 * time / 180


def points(text):
    """(time, bpm, beats in a bar or 0, unit) for each point in a project."""
    found = []
    for time, bpm, rest in re.findall(r"^    PT (\S+) (\S+) 1(.*)$", text, re.M):
        signature = int(rest.split()[0]) if rest else 0
        found.append((float(time), float(bpm), signature & 0xffff, signature >> 16))
    return found


def bar_lines(text, until):
    """[(time, number)] of every bar, worked out from the project's text alone."""
    rows = points(text)
    number = 1 + int(re.search(r"^  PROJOFFS 0 (-?\d+) 0$", text, re.M)[1])
    lines, left, size, unit = [], 0.0, 4, 4   # left: beats until the next bar line
    for i, (time, bpm, beats, new_unit) in enumerate(rows):
        end = rows[i + 1][0] if i + 1 < len(rows) else until
        if beats:
            assert left == pytest.approx(0, abs=1e-5), "a time signature in the middle of a bar"
            size, unit, left = beats, new_unit, 0.0
        length = 240 / unit / bpm
        at = time + left * length
        while at < end - 1e-6:
            lines.append((at, number))
            number += 1
            at += size * length
        left = (at - end) / length
        if left < 1e-5:
            left = 0.0
    return lines


def write(tmp_path, beats, **more):
    wav(tmp_path / "vocals.wav"), wav(tmp_path / "drums.wav"), wav(tmp_path / "bass.wav")
    return rp.write_reaper_project(tmp_path / "x.RPP", tmp_path, length_seconds=180.0, beats=beats, **more).read_text()


def share_in_time(text, beats, within=0.05):
    lines = [time for time, _ in bar_lines(text, 181)]
    downbeats = [time for time, number in beats if number == 1]
    return sum(min(abs(line - time) for line in lines) <= within for time in downbeats) / len(downbeats)


SONGS = {
    "steady": song(120), "odd tempo": song(97.3), "three in a bar": song(143, 3), "drifting": song(drifting),
    "drifting, played by people": song(drifting, jitter=0.01), "slowing down": song(lambda t: 140 - t / 6),
    "a jump": song(lambda t: 90 if t < 80 else 131), "pickup": song(110, first=4, start=0.1), "from the first moment": song(120, start=0.0),
    "almost at once": song(120, start=0.02), "a long intro": song(84, start=13.37), "a whole bar before": song(120, start=2.0),
}


@pytest.mark.parametrize("name", SONGS)
def test_bar_lines_follow_the_downbeats(tmp_path, name):
    beats = SONGS[name]
    text = write(tmp_path, beats)
    assert share_in_time(text, beats) >= 0.9
    assert share_in_time(text, beats, within=0.03) == 1.0
    first = next(time for time, number in beats if number == 1)
    # Bar 1 is on the first downbeat, and no extra bars come between two of them.
    lines = [(time, number) for time, number in bar_lines(text, 181) if number >= 1]
    assert lines[0] == (pytest.approx(first, abs=1e-6), 1)
    downbeats = sum(number == 1 for _, number in beats)
    last = max(time for time, number in beats if number == 1)
    assert sum(time <= last + 0.03 for time, _ in lines) == downbeats


def test_only_as_many_points_as_the_song_needs():
    def after_start(beats):
        tempo = tempo_map.make(beats)
        return sum(p.time >= tempo.start - 0.001 for p in tempo.points)

    assert [after_start(SONGS[name]) for name in ("steady", "odd tempo", "three in a bar", "a long intro")] == [1] * 4
    drift = SONGS["drifting"]
    assert 2 <= after_start(drift) <= sum(number == 1 for _, number in drift) / 5
    assert after_start(SONGS["a jump"]) <= 4


def test_beats_missing_inside_bars_change_nothing():
    whole = song(120)
    holes = [beat for i, beat in enumerate(whole) if beat[1] in (1, 2) or not 60 < i < 200]
    assert tempo_map.make(holes) == tempo_map.make(whole)


def test_a_stretch_without_beats_keeps_the_bars(tmp_path):
    whole = song(120)
    holes = whole[:41] + whole[75:]
    assert share_in_time(write(tmp_path, holes), whole) == 1.0


def test_a_bar_of_another_length_gets_its_own_time_signature(tmp_path):
    # Two bars of 4, one of 2, then 4 again.
    numbers = [1, 2, 3, 4] * 8 + [1, 2] + [1, 2, 3, 4] * 8
    beats = [(0.5 + i * 0.5, number) for i, number in enumerate(numbers)]
    text = write(tmp_path, beats)
    assert [(p[0], p[2]) for p in points(text) if p[2] and p[0] >= 0.5] == [(0.5, 4), (16.5, 2), (17.5, 4)]
    assert share_in_time(text, beats) == 1.0


@pytest.mark.parametrize("beats", [[], [(0.5, 1)], [(0.5, 1), (1.0, 2), (1.5, 3)], [(1.0, 1), (1.01, 1), (1.02, 1)]])
def test_too_little_to_go_on_is_no_map(beats):
    assert tempo_map.make(beats) is None


def without_ids(text):
    return re.sub(r"\{[0-9A-F-]{36}\}", "{}", text)


def test_the_lines_are_the_ones_reaper_writes(tmp_path):
    text = write(tmp_path, [(0.6 + i * 0.6, i % 4 + 1) for i in range(40)])
    assert """
  PROJOFFS 0 -1 0
  TEMPO 100.0000000000 1 4
""" in text
    assert """
  <TEMPOENVEX
    ACT 1 -1
    VIS 1 0 1
    LANEHEIGHT 0 0
    ARM 0
    DEFSHAPE 1 -1 -1
    PT 0.000000000000 100.0000000000 1 262145 0 1 0 "" 0 1 0 A
""" in text
    assert re.search(r'^    PT 0\.600000000000 \d+\.\d{10} 1 262148 0 1 0 "" 0 169 0 ABBB\n  >\n', text, re.M)


def test_no_beats_is_the_project_as_it_was(tmp_path):
    text = write(tmp_path, [])
    assert "  SAMPLERATE 48000 0 0\n  TEMPO 120 4 4\n  TIMELOCKMODE 0\n" in text
    assert "TEMPOENVEX" not in text and "PROJOFFS" not in text


def test_the_map_moves_nothing(tmp_path):
    """Everything but the grid is the same text, and items are locked to time."""
    more = {"midi": {"Bass": NOTES}, "lyrics": [{"start": 1.25, "end": 2.5, "text": "la"}], "pitch": 1.0, "my_part": ["Bass"]}
    plain, grid = without_ids(write(tmp_path, [], **more)), without_ids(write(tmp_path, SONGS["drifting"], **more))
    *blocks, click = grid.split("  <TRACK ")[1:]
    assert 'NAME "Click"' in click  # new with the grid, and after the rest
    assert plain.split("  <TRACK ")[1:] == [*blocks[:-1], blocks[-1] + ">\n"]
    assert "  TIMELOCKMODE 0\n" in grid
    # MIDI keeps a tempo of its own (IGNTEMPO), so its notes are in seconds whatever the grid.
    assert notes_in(tracks(tmp_path / "x.RPP")["Bass MIDI"]) == [
        (pytest.approx(n.start), pytest.approx(n.end), n.pitch, n.velocity) for n in sorted(NOTES)]


# --- in a run ---

@pytest.fixture
def found(monkeypatch, heard):  # noqa: F811
    """Stand in for the beat finder: it writes these beats for every song."""
    beats = [beats_file.Beat(*beat) for beat in song(100, length=20)]
    monkeypatch.setattr(beats_file, "make", lambda audio, stems: beats_file.write(stems / "beats.json", beats))
    monkeypatch.setattr(riffkit, "separate_stems", separate(["vocals", "drums", "bass"]))
    return beats


def run(tmp_path, *options, songs=("Song",)):
    files = [str(wav(tmp_path / f"{name}.wav")) for name in songs]
    assert riffkit.run([*files, "--output", str(tmp_path / "out"), "--no-lyrics", *options]) == 0
    return [tmp_path / "out" / "scnet-large" / name / f"{name}.RPP" for name in songs]


def test_a_run_gives_the_project_the_grid(tmp_path, found, capsys):
    [rpp] = run(tmp_path)
    assert share_in_time(rpp.read_text(), found) == 1.0
    assert "Grid: bar 1 at 0.52 s, 4 beats a bar, 100.0 BPM, 1 tempo point\n" in capsys.readouterr().out


def test_with_lyrics_midi_my_part_and_a_shift(tmp_path, found):
    song_file = wav(tmp_path / "Song.wav")
    (tmp_path / "Song.lrc").write_text("[00:00.50]la la\n[00:01.50]la\n", encoding="utf-8")
    assert riffkit.run([str(song_file), "--output", str(tmp_path / "out"), "--midi", "--my-part", "bass",
                        "--shift-pitch", "1", "--no-word-times", "--lyrics-offset", "0"]) == 0
    rpp = tmp_path / "out" / "scnet-large" / "Song" / "Song.RPP"
    blocks = tracks(rpp)
    assert share_in_time(rpp.read_text(), found) == 1.0
    assert {"Lyrics", "Bass MIDI"} <= set(blocks)
    assert "MUTESOLO 1" in blocks["Bass"] and "PLAYRATE 1 1 1 " in blocks["Vocals"]


def test_shift_pitch_later_keeps_the_grid(tmp_path, found):
    import song_tuning

    [rpp] = run(tmp_path)
    before = points(rpp.read_text())
    assert song_tuning.main([str(rpp.parent), "2"]) == 0
    assert points(rpp.read_text()) == before and "PLAYRATE 1 1 2 " in rpp.read_text()


def test_several_songs_each_get_their_own(tmp_path, found, monkeypatch):
    tempos = {"One": 90, "Two": 140}
    monkeypatch.setattr(beats_file, "make", lambda audio, stems: beats_file.write(
        stems / "beats.json", [beats_file.Beat(*b) for b in song(tempos[audio.stem], length=30)]))
    one, two = run(tmp_path, songs=("One", "Two"))
    assert [round(points(rpp.read_text())[-1][1]) for rpp in (one, two)] == [90, 140]


@pytest.mark.parametrize("options, text, why", [
    ((), '{"version": 1, "steady": false, "beats": []}', "beats.json has no steady beat"),
    ((), None, "there is no beats.json"),
    ((), "not json", "beats.json can't be used"),
    ((), '{"version": 1, "steady": true, "beats": [{"time": 1, "beat": 1}]}', "doesn't have two bars"),
    (("--no-beats",), '{"version": 1, "steady": true, "beats": [{"time": 1, "beat": 1}, {"time": 2, "beat": 1}]}', "--no-beats"),
])
def test_otherwise_it_is_120_bpm_and_says_so(tmp_path, found, monkeypatch, capsys, options, text, why):
    def make(audio, stems):
        if text is not None:
            (stems / "beats.json").write_text(text)

    monkeypatch.setattr(beats_file, "make", make)
    if options:  # a file from an earlier run
        folder = tmp_path / "out" / "scnet-large" / "Song"
        folder.mkdir(parents=True)
        make(None, folder)
    [rpp] = run(tmp_path, *options)
    assert "  TEMPO 120 4 4\n" in rpp.read_text() and "TEMPOENVEX" not in rpp.read_text()
    [line] = [line for line in capsys.readouterr().out.splitlines() if "Grid:" in line]
    assert "120 BPM" in line and why in line


def test_the_wheel_has_the_module():
    assert '"tempo_map.py"' in (Path(tempo_map.__file__).parent / "pyproject.toml").read_text(encoding="utf-8")
