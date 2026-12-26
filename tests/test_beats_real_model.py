"""Finding beats with the real Beat This! model, on songs made in code.

The model (8 MB) is downloaded if it isn't on this computer yet, so this runs
only with RIFFKIT_TEST_WEIGHTS=1: in pipeline.yml, not in tests.yml. Needs
ffmpeg. The target, set before the first result: at least 9 of 10 downbeats
within 50 ms. scripts/measure_beats.py measures more songs.
"""
from __future__ import annotations

import sys
import wave
from pathlib import Path

import numpy as np
import pytest

import beats

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import measure_beats  # noqa: E402
import score_beats  # noqa: E402

REAL_MAKE = beats.make
CLIP = ROOT / "tests" / "fixtures" / "audio" / "star-spangled-banner-clip.mp3"

pytestmark = pytest.mark.needs_weights


def save(path, samples):
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1), w.setsampwidth(2), w.setframerate(measure_beats.SR)
        w.writeframes((samples * 32767).astype("<i2").tobytes())


@pytest.mark.parametrize("name", ["Steady 4/4, 120", "Steady 3/4, 96", "4/4 drifting from 100 to 110"])
def test_downbeats_are_within_50_ms(name, tmp_path, capfd):
    samples, marks = measure_beats.SONGS[name]()
    save(tmp_path / "song.wav", samples)
    REAL_MAKE(tmp_path / "song.wav", tmp_path)
    found = beats.read(tmp_path / "beats.json")
    score = score_beats.compare(marks, [b.time for b in found if b.beat == 1])
    assert score.passed, score
    assert f"mostly {3 if '3/4' in name else 4} to the bar" in capfd.readouterr().out


@pytest.mark.parametrize("name", list(measure_beats.BEATLESS))
def test_no_beat_is_said_and_saved(name, tmp_path, capfd):
    save(tmp_path / "song.wav", np.asarray(measure_beats.BEATLESS[name]()))
    REAL_MAKE(tmp_path / "song.wav", tmp_path)
    assert beats.read(tmp_path / "beats.json") == []
    assert "Beats: no steady beat found" in capfd.readouterr().out


def test_a_real_song_in_three():
    """23.5 seconds: about 14 bars. The first, with the pickup, may be miscounted."""
    numbers = [b.beat for b in beats.find(CLIP)]
    assert numbers.count(1) >= 12
    assert numbers.count(3) >= 12 and numbers.count(4) <= 1
