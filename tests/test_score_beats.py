"""scripts/score_beats.py: Riffkit's bars against downbeats marked by hand."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import beats  # noqa: E402
import score_beats  # noqa: E402

MARKS = [10.0 + 2 * i for i in range(20)]


def test_reading_marks():
    assert score_beats.parse_marks("# mine\n0:12.43\n\n[1:02,5] chorus\n1:00:03.0\n") == [12.43, 62.5, 3603.0]


@pytest.mark.parametrize("text, why", [
    ("0:10\nchorus\n", "line 2 needs a time"), ("0:10\n0:09\n", "line 2 isn't later"),
    ("0:10\n0:10\n", "line 2 isn't later"), ("0:10\n", "at least two"), ("", "at least two")])
def test_marks_that_cannot_be_read(text, why):
    with pytest.raises(beats.ReadError, match=why):
        score_beats.parse_marks(text)


def test_exactly_fifty_ms_counts():
    score = score_beats.compare(MARKS, [m + 0.05 for m in MARKS])
    assert score.hit == 20 and score.real == 20 and score.passed
    assert score.median == pytest.approx(0.05)
    assert not score_beats.compare(MARKS, [m - 0.06 for m in MARKS]).passed


def test_nine_of_ten():
    late = [m + (0.2 if i < 2 else 0) for i, m in enumerate(MARKS)]
    assert score_beats.compare(MARKS, late).passed
    late[5] += 0.2
    assert not score_beats.compare(MARKS, late).passed


def test_twice_too_many_bars_fail():
    score = score_beats.compare(MARKS, [m + d for m in MARKS for d in (0, 1)])
    assert score.hit == 20 and score.real < score.ours and not score.passed


def test_half_the_bars_fail():
    score = score_beats.compare(MARKS, MARKS[::2])
    assert score.hit == 10 and score.errors[1] is None and not score.passed


def test_only_the_marked_stretch_counts():
    assert score_beats.compare(MARKS, [m for m in range(0, 200, 2)]).passed


def test_a_run(tmp_path, capsys):
    marks = tmp_path / "marks.txt"
    marks.write_text("".join(f"0:{m:05.2f}\n" for m in MARKS))
    beats.write(tmp_path / "beats.json", [beats.Beat(m + 0.03 + d, 1 + 2 * int(d)) for m in MARKS for d in (0, 1)])
    assert score_beats.main([str(marks), str(tmp_path)]) == 0
    said = capsys.readouterr().out
    assert "20 of 20 marked downbeats" in said and "30 ms late in the middle case" in said and said.endswith("PASS\n")
    beats.write(tmp_path / "beats.json", [])
    assert score_beats.main([str(marks), str(tmp_path / "beats.json")]) == 1
    assert score_beats.main([str(marks), str(tmp_path / "nowhere")]) == 2
    assert score_beats.main([str(tmp_path / "nothing.txt"), str(tmp_path)]) == 2
