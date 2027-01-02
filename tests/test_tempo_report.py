"""scripts/tempo_report.py on songs made here, at known speeds.

The songs are clicks, and a stand-in for the model finds the clicks. The last
test uses the real model on a small made-up band (RIFFKIT_TEST_WEIGHTS=1).
"""
from __future__ import annotations

import csv
import hashlib
import json
import os
import random
import shutil
import subprocess
import sys
import wave
from pathlib import Path

import numpy as np
import pytest

import beats

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import tempo_report as tr  # noqa: E402

SR = beats.SAMPLE_RATE
ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="needs ffmpeg")


def every(bpm, seconds, start=0.0):
    """Beats at bpm, or from the first to the last of a pair."""
    first, last = bpm if isinstance(bpm, tuple) else (bpm, bpm)
    times, now = [], start
    while now < start + seconds:
        times.append(now)
        now += 60 / (first + (last - first) * (now - start) / seconds)
    return times


def tempo(*parts):
    times = sorted(t for part in parts for t in part)
    return tr.measure([round(t * 50) / 50 for t in times], [0.95] * len(times))


# --- the tempo of one song ---

@pytest.mark.parametrize("bpm", [55, 84, 120, 188])
def test_a_steady_song(bpm):
    found = tempo(every(bpm, 120))
    for number in (found.bpm, found.start, found.end, found.slowest, found.fastest):
        assert number == pytest.approx(bpm, rel=0.015)
    assert found.sure == "sure" and not found.other


def test_a_song_that_speeds_up():
    found = tempo(every((100, 124), 240))
    assert found.start == pytest.approx(101, abs=2)
    assert found.bpm == pytest.approx(112, abs=2)
    assert found.end == pytest.approx(123, abs=2)
    assert found.fastest - found.slowest == pytest.approx(22, abs=3)


def test_tuning_talk_and_applause_at_the_ends_do_not_count():
    rng = random.Random(3)
    noise = [rng.uniform(0, 40) for _ in range(60)] + [rng.uniform(162, 200) for _ in range(60)]
    found = tempo(noise, every(96, 120, start=41))
    assert found.bpm == pytest.approx(96, rel=0.015)
    assert found.first == pytest.approx(41, abs=3) and found.last == pytest.approx(161, abs=3)
    assert found.sure == "sure"


def test_no_steady_beat_is_an_answer():
    rng = random.Random(1)
    assert tempo([rng.uniform(0, 200) for _ in range(400)]) is None
    assert tempo([]) is None
    assert tempo(every(120, 15)) is None  # too little to say
    steady = every(120, 120)
    assert tr.measure(steady, [0.5] * len(steady)) is None  # evenly spaced, but the model hardly hears them


def test_a_part_counted_twice_as_fast_is_left_out_and_told():
    found = tempo(every(90, 100), every(180, 30, start=100.5), every(90, 60, start=131))
    assert found.bpm == pytest.approx(90, rel=0.015) and found.fastest < 95
    assert list(found.other) == [2] and found.other[2] == pytest.approx(30, abs=3)


def test_a_long_solo_makes_it_less_sure():
    rng = random.Random(5)
    solo = [rng.uniform(61, 199) for _ in range(300)]
    assert tempo(every(120, 60), solo, every(120, 40, start=200)).sure == "unsure"


# --- names ---

@pytest.fixture
def names():
    return tr.read_titles(tr.TITLES)


def songs(*rows):
    made = []
    for date, title, bpm in rows:
        song = tr.Song(Path(f"01 - {title}.flac"), f"Band {date}", title, date[:10])
        song.tempo = tempo(every(bpm, 120)) if bpm else None
        made.append(song)
    return made


def test_the_list_joins_the_names_it_has_and_punctuation_never_matters(names):
    groups = tr.group(songs(*[("1970-01-01", t, 100) for t in (
        "Foxy Lady", "Foxey Lady", "Machine Gun", "Machie Gun", "Hey Baby", "New Rising Sun", "Hey Baby (New Rising Sun)",
        "Voodoo Child", "Voodoo Child (Slight Return)", "Like A Rolling Stone", "Like a Rolling Stone",
        "Are You Experienced?", "Are You Experienced_", "Sgt Pepper's", "Sgt. Pepper's")]), names)
    assert {t: len(v) for t, v in groups.items()} == {
        "Foxy Lady": 2, "Machine Gun": 2, "Hey Baby (New Rising Sun)": 3, "Voodoo Child (Slight Return)": 2,
        "Like A Rolling Stone": 2, "Are You Experienced?": 2, "Sgt Pepper's": 2}


def test_what_looks_alike_is_listed_and_not_joined(names):
    groups = tr.group(songs(*[("1970-01-01", t, 100) for t in (
        "Hear My Train", "Hear My Train A-Comin'", "Rock Me Baby", "Rock Me Baby (Lover Man)", "Fire", "Red House")]), names)
    assert len(groups) == 6
    assert {frozenset(p) for p in tr.look_alike(list(groups))} == {
        frozenset(("Hear My Train", "Hear My Train A-Comin'")), frozenset(("Rock Me Baby", "Rock Me Baby (Lover Man)"))}


@pytest.mark.parametrize("text", ["Fire", "Fire =", "= Fire", "A = B\nC = B"])
def test_a_wrong_line_in_the_list_is_named(tmp_path, text):
    path = tmp_path / "titles.txt"
    path.write_text("# a comment\n\n" + text, encoding="utf-8")
    with pytest.raises(ValueError, match="line [34]"):
        tr.read_titles(path)


# --- counted another way ---

def test_half_double_and_triple_are_marked_and_both_numbers_kept():
    versions = songs(("1967-01-01", "Fire", 100), ("1968-01-01", "Fire", 104), ("1969-01-01", "Fire", 206),
                     ("1970-01-01", "Fire", 51), ("1970-02-01", "Fire", 318), ("1970-03-01", "Fire", 130), ("1970-04-01", "Fire", None))
    assert tr.mark_counts(versions)
    assert [v.count for v in versions] == [None, None, 2, 0.5, 3, None, None]
    assert versions[2].tempo.bpm == pytest.approx(206, rel=0.015) and versions[2].compare == pytest.approx(103, rel=0.015)
    assert any("found 20" in n and "twice as fast as 103" in n for n in tr.notes(versions[2], {}))
    slowest, fastest = tr.extremes(versions)
    assert (slowest.date, fastest.date) == ("1967-01-01", "1970-03-01")


def test_when_as_many_are_counted_each_way_it_says_so():
    assert not tr.mark_counts(songs(("1967-01-01", "Fire", 90), ("1968-01-01", "Fire", 180)))
    assert tr.mark_counts(songs(("1967-01-01", "Fire", 90), ("1968-01-01", "Fire", 94)))


# --- a whole folder ---

def clicks(bpm, seconds=50, before=0.0):
    out = np.zeros(int((before + seconds + 1) * SR), np.float32)
    for at in every(bpm, seconds, before + 0.5) if bpm else []:
        out[int(at * SR):int(at * SR) + 200] = 0.8
    return out


def save(path, samples):
    with wave.open(str(path.with_suffix(".wav")), "wb") as w:
        w.setnchannels(1), w.setsampwidth(2), w.setframerate(SR)
        w.writeframes((samples * 32767).astype("<i2").tobytes())
    if path.suffix == ".flac":
        subprocess.run(["ffmpeg", "-v", "error", "-i", path.with_suffix(".wav"), path], check=True)
        path.with_suffix(".wav").unlink()


def find_clicks(samples):
    loud = np.flatnonzero(np.abs(samples) > 0.3)
    starts = loud[np.diff(loud, prepend=-SR) > SR // 20]
    return beats.Heard([float(s) / SR for s in starts], [0.99] * len(starts), [], [])


def snapshot(folder):
    return {str(p.relative_to(folder)): (p.stat().st_mode, p.stat().st_mtime_ns, p.stat().st_size,
                                         hashlib.sha256(p.read_bytes()).hexdigest() if p.is_file() else "")
            for p in [folder, *folder.rglob("*")]}


@pytest.fixture
def shows(tmp_path):
    """A folder as `riffkit batch` leaves it, that nobody can write in."""
    folder = tmp_path / "shows"

    def show(name, songs, video, done=True):
        (folder / name).mkdir(parents=True)
        for n, (title, samples) in enumerate(songs, 1):
            save(folder / name / f"{n:02d} - {title}.flac", samples)
        work = folder / "_work" / video
        work.mkdir(parents=True)
        (work / "concert.info.json").write_text(json.dumps({"title": f"{name} - Full Album"}))
        if done:
            (work / "done.json").write_text(json.dumps({"folder": name, "status": "ok"}))

    show("Band 1968-05-01", [("Fire", clicks(100)), ("Talk", clicks(None))], "aaa")
    show("Band 1970-04-26", [("Fire", clicks(110, before=5)), ("Foxey Lady", clicks(90))], "bbb")
    show("Band 1970-04-26 (2)", [("Fire", clicks(220)), ("Foxy Lady", clicks(96))], "ccc")
    show("Some title", [("song_01", clicks(100))], "ddd")
    show("Band 1970-09-09", [("Fire", clicks(100))], "eee", done=False)
    for path in [*folder.rglob("*"), folder]:
        path.chmod(0o555 if path.is_dir() else 0o444)
    yield folder
    for path in [folder, *folder.rglob("*")]:
        path.chmod(0o755 if path.is_dir() else 0o644)


@pytest.fixture
def heard(monkeypatch):
    calls = []
    monkeypatch.setattr(beats, "hear_each", lambda samples: calls.append(len(samples)) or find_clicks(samples))
    monkeypatch.setattr(tr.os, "nice", lambda n: 0, raising=False)
    return calls


def rows(output):
    with open(output / "tempo.csv", encoding="utf-8", newline="") as file:
        return list(csv.DictReader(file))


@ffmpeg
def test_it_only_reads_the_shows_and_keeps_what_it_heard(shows, heard, tmp_path, capsys):
    before, out = snapshot(shows), tmp_path / "out"
    assert tr.main([str(shows), "--output", str(out)]) == 0
    assert snapshot(shows) == before
    assert len(heard) == 5  # the silent one never reaches the model

    found = {(r["show"], r["song"]): r for r in rows(out)}
    assert len(found) == 6
    fire = found["Band 1970-04-26", "Fire"]
    assert float(fire["bpm"]) == pytest.approx(110, rel=0.015) and float(fire["steady_from_s"]) == pytest.approx(5.5, abs=0.1)
    assert found["Band 1968-05-01", "Talk"]["steady_beat"] == "no" and not found["Band 1968-05-01", "Talk"]["bpm"]
    twice = found["Band 1970-04-26 (2)", "Fire"]
    assert float(twice["bpm"]) == pytest.approx(220, rel=0.015) and float(twice["bpm_as_others_count"]) == pytest.approx(110, rel=0.015)
    assert "another way" in twice["notes"] and "maybe the same show" in twice["notes"]
    assert found["Band 1970-04-26", "Foxy Lady"]["title_in_show"] == "Foxey Lady"

    page = (out / "tempo.html").read_text(encoding="utf-8")
    assert "http" not in page and "<script" not in page  # opens offline
    assert page.index("1968-05-01") < page.index(">1970-04-26<") < page.index(">1970-04-26 (2)<")
    assert "Slowest: 100 BPM, Band 1968-05-01 (01 - Fire.flac)" in page
    assert "Band 1970-09-09 - Full Album: the batch hasn" in page and "split by pauses" in page
    assert "Skipped: Band 1970-09-09" in capsys.readouterr().out

    assert tr.main([str(shows), "--output", str(out)]) == 0
    assert len(heard) == 5 and snapshot(shows) == before  # nothing was heard twice


@ffmpeg
def test_an_edited_list_and_a_changed_file_count_on_the_next_run(shows, heard, tmp_path):
    out = tmp_path / "out"
    tr.main([str(shows), "--output", str(out)])
    (out / "titles.txt").write_text("Talk And Fire = Talk | Fire\n", encoding="utf-8")
    song = shows / "Band 1968-05-01" / "01 - Fire.flac"
    song.chmod(0o644)
    os.utime(song, ns=(1, 1))
    tr.main([str(shows), "--output", str(out)])
    assert len(heard) == 6
    assert sum(r["song"] == "Talk And Fire" for r in rows(out)) == 4 and {"Foxy Lady", "Foxey Lady"} <= {r["song"] for r in rows(out)}


@ffmpeg
def test_one_broken_file_does_not_stop_the_rest(shows, heard, tmp_path):
    song = shows / "Band 1968-05-01" / "01 - Fire.flac"
    song.chmod(0o644)
    song.write_bytes(b"not a song")
    assert tr.main([str(shows), "--output", str(tmp_path / "out")]) == 1
    found = rows(tmp_path / "out")
    assert len(found) == 6 and sum("couldn't be read" in r["notes"] for r in found) == 1


@ffmpeg
def test_only_some_shows_or_songs(shows, heard, tmp_path):
    tr.main([str(shows), "--output", str(tmp_path / "a"), "--show", "1970-04-26", "--title", "foxey lady"])
    assert [(r["song"], r["show"]) for r in rows(tmp_path / "a")] == [("Foxy Lady", "Band 1970-04-26"), ("Foxy Lady", "Band 1970-04-26 (2)")]


@ffmpeg
def test_it_refuses_to_write_among_the_songs_or_in_music(shows, tmp_path, monkeypatch, capsys):
    before = snapshot(shows)
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    outputs = [shows, shows / "report", tmp_path / "Music" / "tempo"]
    if os.name != "nt":  # Windows needs a special right for links
        (tmp_path / "link").symlink_to(shows)
        outputs.append(tmp_path / "link" / "report")
    for output in outputs:
        assert tr.main([str(shows), "--output", str(output)]) == 1
        assert "nothing is written" in capsys.readouterr().err
    assert snapshot(shows) == before and not (tmp_path / "Music").exists()


@pytest.mark.needs_weights
@ffmpeg
def test_the_real_model_on_a_made_up_band(tmp_path, monkeypatch):
    import measure_beats

    monkeypatch.setattr(tr.os, "nice", lambda n: 0, raising=False)
    folder = tmp_path / "shows" / "Band 1970-01-01"
    folder.mkdir(parents=True)
    speeds = {"Slow": 84, "Middle": 120, "Fast": 152, "Drift": (100, 110)}
    for n, (title, bpm) in enumerate(speeds.items(), 1):
        save(folder / f"{n:02d} - {title}.wav", measure_beats.song(4, bpm, seconds=70.0)[0])
    save(folder / "05 - Hiss.wav", np.random.default_rng(1).normal(0, .1, 60 * SR).clip(-1, 1))
    assert tr.main([str(folder.parent), "--output", str(tmp_path / "out")]) == 0
    found = {r["song"]: r for r in rows(tmp_path / "out")}
    for title, bpm in speeds.items():
        first, last = bpm if isinstance(bpm, tuple) else (bpm, bpm)
        assert float(found[title]["bpm"]) == pytest.approx((first + last) / 2, rel=0.02), title
    assert float(found["Drift"]["bpm_end"]) - float(found["Drift"]["bpm_start"]) == pytest.approx(7, abs=3)
    assert found["Hiss"]["steady_beat"] == "no"
