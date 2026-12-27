"""--midi with the real Basic Pitch model, on tones whose notes are known.

The sounds are made here with numpy. The model (0.2 MB) is downloaded if it
isn't on this computer yet, so this runs only with RIFFKIT_TEST_WEIGHTS=1: in
pipeline.yml, not in tests.yml. Needs ffmpeg.

The tolerance was set before the first result was seen:
    pitch   exact
    start   within 50 ms, what music transcription is usually scored with
    end     within 120 ms; a dying string has no sharp end
    notes   in each passage at most 1 missing and 1 extra
"""
from __future__ import annotations

import os
import re
import subprocess
import sys
import wave
from pathlib import Path

import numpy as np
import pytest

import midi_tracks

ROOT = Path(__file__).resolve().parent.parent
RATE = 44100
START, END, MISSING, EXTRA = 0.050, 0.120, 1, 1

pytestmark = pytest.mark.needs_weights

# (start, end, MIDI notes), in seconds
BASS = [(0.5, 0.9, [40]), (1.0, 1.4, [40]), (1.5, 1.9, [43]), (2.0, 2.4, [45]), (2.5, 2.9, [47]),
        (3.0, 3.4, [45]), (3.5, 3.9, [43]), (4.0, 4.8, [33]), (5.0, 5.8, [38])]
VOCALS = [(0.6, 1.1, [57]), (1.2, 1.6, [60]), (1.7, 2.1, [62]), (2.2, 3.0, [64]), (3.3, 3.7, [67]),
          (3.8, 4.2, [69]), (4.3, 4.8, [72]), (5.0, 6.0, [64])]
CHORDS = [(0.5, 1.2, [52, 59]), (1.4, 2.1, [57, 64]), (2.3, 3.0, [55, 59]), (3.2, 4.4, [50, 57])]
# Written after the three above, to check the rule that drops overtones: octaves
# that are really played must stay, and it must work on notes it wasn't made on.
# SLAP goes down to a bass guitar's lowest string with notes of 0.3 s. There the
# model gets the pitches, but 2 of the 6 notes were 60 to 80 ms off, outside the
# tolerance above, so only the pitches are checked.
OCTAVES = [(0.5, 1.2, [45, 57]), (1.4, 2.1, [50, 62]), (2.3, 3.0, [48, 60]), (3.2, 4.4, [43, 55])]
SLAP = [(0.5, 0.8, [28]), (0.9, 1.2, [40]), (1.3, 1.6, [31]), (1.7, 2.0, [43]), (2.1, 2.7, [36]), (2.8, 3.4, [48])]


def play(passage, plucked, at=0.0, seconds=7.0):
    """Each note with six harmonics: dying away like a string, or held like a voice."""
    out = np.zeros(int((at + seconds) * RATE))
    for start, end, pitches in passage:
        x = np.arange(int((end - start) * RATE)) / RATE
        shape = np.minimum(1, np.minimum(x / 0.005 if plucked else x / 0.02, (x[-1] - x) / 0.02))
        for pitch in pitches:
            f = 440 * 2 ** ((pitch - 69) / 12)
            tone = sum(np.sin(2 * np.pi * f * h * x) * (np.exp(-x * (0.8 + 0.4 * h)) if plucked else 1) / h
                       for h in range(1, 7))
            i = int((at + start) * RATE)
            out[i:i + len(x)] += 0.2 * tone * shape
    return out


def write_wav(path, samples):
    with wave.open(str(path), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(np.repeat((np.clip(samples, -1, 1) * 32767).astype("<i2"), 2).tobytes())
    return path


def compare(found, passage, at=0.0):
    """How many notes are missing and extra, after pairing each with one that fits."""
    left = list(found)
    missing = []
    for start, end, pitches in passage:
        for pitch in pitches:
            fits = [n for n in left if n.pitch == pitch and abs(n.start - at - start) <= START and abs(n.end - at - end) <= END]
            if fits:
                left.remove(fits[0])
            else:
                missing.append((start, end, pitch))
    print("found:", [(round(n.start - at, 3), round(n.end - at, 3), n.pitch) for n in found])
    print("missing:", missing, "extra:", left)
    return len(missing), len(left)


@pytest.mark.parametrize("kind, passage, plucked, at", [
    ("Bass", BASS, True, 0.0),
    ("Vocals", VOCALS, False, 0.0),
    ("Guitar", CHORDS, True, 0.0),
    ("Guitar", OCTAVES, True, 0.0),
    ("Bass", BASS, True, 240.0),  # four minutes in, so times that drift would show
], ids=["bass line", "single notes in the vocal range", "two-note chords", "played octaves", "bass line 4 minutes in"])
def test_known_notes_come_back(tmp_path, kind, passage, plucked, at):
    stem = write_wav(tmp_path / "stem.wav", play(passage, plucked, at))
    missing, extra = compare(midi_tracks.listen(stem, kind), passage, at)
    assert missing <= MISSING and extra <= EXTRA


def test_octaves_on_the_lowest_strings_are_kept(tmp_path):
    found = midi_tracks.listen(write_wav(tmp_path / "stem.wav", play(SLAP, True)), "Bass")
    compare(found, SLAP)
    for start, end, (pitch,) in SLAP:
        assert any(n.pitch == pitch and n.start < end and n.end > start for n in found), pitch


def test_silence_has_no_notes(tmp_path):
    assert midi_tracks.listen(write_wav(tmp_path / "stem.wav", np.zeros(RATE * 5)), "Bass") == []


def test_stems_from_a_folder_end_to_end(tmp_path):
    """The command itself, with --stems: no separation model is touched."""
    import beats

    stems = tmp_path / "my stems"
    stems.mkdir()
    write_wav(stems / "bass.wav", play(BASS, True))
    write_wav(stems / "vocals.wav", play(VOCALS, False))
    write_wav(stems / "guitar.wav", play(CHORDS, True))
    song = write_wav(tmp_path / "Tones.wav", play(BASS, True))
    home = tmp_path / "no models here"
    env = {**os.environ, "TORCH_HOME": str(home), "HF_HOME": str(home)}
    subprocess.run([sys.executable, str(ROOT / "riffkit.py"), str(song), "--stems", str(stems), "--midi", "--no-lyrics"],
                   env=env, cwd=tmp_path, stdin=subprocess.DEVNULL, check=True, timeout=300)
    assert not home.exists()
    text = (stems / "Tones.RPP").read_text(encoding="utf-8")
    assert re.findall(r'^    NAME "(.*)"', text, re.M) == [
        "Vocals", "Vocals MIDI", "Bass", "Bass MIDI", "Guitar", "Guitar MIDI", "Original",
        *(["Click"] if beats.read(stems / "beats.json") else [])]
    assert len(re.findall(r"^ +E \d+ 90 ", text, re.M)) >= 20
