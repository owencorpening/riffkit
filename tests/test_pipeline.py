"""The whole pipeline on one short real song, with the real models.

Runs riffkit the way a user does: stems with SCNet (the fast model), lyrics
heard by Whisper (medium), REAPER project written. Then checks the files.

Skipped unless RIFFKIT_TEST_WEIGHTS=1, and the weights must already be on
this computer (tests/conftest.py turns Hugging Face downloads off); see
.github/workflows/pipeline.yml for how to fetch them.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import wave
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
CLIP = ROOT / "tests" / "fixtures" / "audio" / "star-spangled-banner-clip.mp3"
CLIP_SECONDS = 23.5
# Spaces and an accent, as in real song files: both have to survive the child
# processes, the console and the paths inside the project.
SONG = "Star-Spangled Banner (Café)"
SUNG = """oh say can you see by the dawn's early light what so proudly we hailed
at the twilight's last gleaming whose broad stripes and bright stars through
the perilous fight""".split()
RATE = 44100

pytestmark = pytest.mark.needs_weights


@pytest.fixture(scope="module")
def song(tmp_path_factory) -> dict:
    """Run riffkit once; the tests below look at what it wrote."""
    base = tmp_path_factory.mktemp("pipeline run")
    audio = base / "songs" / f"{SONG}.mp3"
    audio.parent.mkdir()
    shutil.copy(CLIP, audio)
    # The installed command if there is one (CI), else this checkout.
    installed = shutil.which("riffkit")
    command = [installed] if installed else [sys.executable, str(ROOT / "riffkit.py")]
    env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
    subprocess.run(
        [*command, str(audio), "--output", str(base / "projects"),
         "--stem-model", "scnet", "--lyrics-from", "hear"],
        cwd=base, env=env, stdin=subprocess.DEVNULL, check=True, timeout=1200,
    )
    return {"audio": audio, "dir": base / "projects" / "scnet" / SONG}


def read_wav(path: Path) -> np.ndarray:
    with wave.open(str(path), "rb") as w:
        assert (w.getframerate(), w.getnchannels(), w.getsampwidth()) == (RATE, 2, 2), path.name
        return np.frombuffer(w.readframes(w.getnframes()), "<i2").reshape(-1, 2) / 32768


def level_db(audio: np.ndarray) -> float:
    return 20 * np.log10(np.sqrt((audio ** 2).mean()) + 1e-9)


def test_stems_are_the_song_taken_apart(song):
    stems = {p.stem: read_wav(p) for p in song["dir"].glob("*.wav") if p.name != "riffkit-click.wav"}
    assert set(stems) == {"vocals", "drums", "bass", "other"}
    for name, audio in stems.items():
        assert abs(len(audio) / RATE - CLIP_SECONDS) < 0.2, name

    # The song is guitars and singing with no drum kit.
    levels = {name: round(level_db(a), 1) for name, a in stems.items()}
    print("stem levels, dB:", levels)
    assert levels["vocals"] > -35 and levels["other"] > -45
    assert levels["drums"] < levels["vocals"] - 10

    # Added together, the stems give the song back.
    decoded = subprocess.run(
        ["ffmpeg", "-v", "error", "-nostdin", "-i", str(song["audio"]), "-f", "s16le",
         "-ac", "2", "-ar", str(RATE), "-"], capture_output=True, check=True).stdout
    mix = np.frombuffer(decoded, "<i2").reshape(-1, 2) / 32768
    total = sum(stems.values())
    n = min(len(mix), len(total))
    match = np.corrcoef(mix[:n].ravel(), total[:n].ravel())[0, 1]
    print("stems added together vs the song, correlation:", round(match, 4))
    assert match > 0.95


def test_lyrics_are_the_words_sung(song):
    doc = json.loads((song["dir"] / "lyrics.json").read_text(encoding="utf-8"))
    assert doc["schema"] == "riffkit-transcript-v1"
    segments = doc["segments"]
    print("heard:", [(s["start"], s["text"]) for s in segments])
    starts = [s["start"] for s in segments]
    assert starts == sorted(starts)
    assert all(0 <= s["start"] < s["end"] <= CLIP_SECONDS + 0.5 for s in segments)

    words = [(re.sub(r"[^a-z']", "", w["word"].lower()), w["start"])
             for s in segments for w in s["words"]]
    heard = {w for w, _ in words}
    # Not every word: Whisper mishears a few, and not the same ones everywhere.
    assert len(heard & set(SUNG)) >= 0.7 * len(set(SUNG)), sorted(set(SUNG) - heard)
    # "twilight's" is sung 14.5 s in.
    assert any(w.startswith("twilight") and abs(t - 14.5) < 1.5 for w, t in words)


def test_beats_are_in_three(song):
    import beats

    numbers = [b.beat for b in beats.read(song["dir"] / "beats.json")]
    # The first bar, with the pickup, may be miscounted.
    assert numbers.count(1) >= 12 and numbers.count(3) >= 12 and numbers.count(4) <= 1


def test_lines_are_timed_as_sung(song):
    """Against times read off the clip itself, not taken from riffkit."""
    marks = ROOT / "tests" / "fixtures" / "lyrics" / "star_spangled_marks.txt"
    done = subprocess.run([sys.executable, str(ROOT / "scripts" / "score_timing.py"), str(marks), str(song["dir"])],
                          capture_output=True, text=True, encoding="utf-8",
                          env={**os.environ, "PYTHONIOENCODING": "utf-8"})
    print(done.stdout, done.stderr)
    assert done.returncode in (0, 1), done.stderr
    # Whisper differs a little between computers, so one line may be off.
    assert int(re.search(r"(\d) of 6 sung lines", done.stdout)[1]) >= 5
    assert "disagrees" not in done.stdout


def test_looked_up_lines_end_as_sung(song, tmp_path):
    """The marked lines as a .lrc file: riffkit works out where each one ends."""
    fixtures = ROOT / "tests" / "fixtures" / "lyrics"
    marks = re.findall(r"^0:([\d.]+) (.*)$", (fixtures / "star_spangled_marks.txt").read_text(encoding="utf-8"), re.M)
    assert len(marks) == 6
    audio, stems = tmp_path / "clip.mp3", tmp_path / "stems"
    shutil.copy(CLIP, audio)
    stems.mkdir()
    for wav in song["dir"].glob("*.wav"):
        shutil.copy(wav, stems)
    audio.with_suffix(".lrc").write_text("".join(f"[00:{float(t):05.2f}]{w}\n" for t, w in marks), encoding="utf-8")
    env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
    subprocess.run([sys.executable, str(ROOT / "riffkit.py"), str(audio), "--stems", str(stems), "--lyrics-from", "lrc"],
                   cwd=tmp_path, env=env, stdin=subprocess.DEVNULL, check=True, timeout=1200)
    lines = json.loads((stems / "lyrics.json").read_text(encoding="utf-8"))["segments"]
    print("lines:", [(s["start"], s["end"]) for s in lines])
    assert [s["start"] for s in lines] == [float(t) for t, _ in marks]
    assert all(s["start"] < s["end"] for s in lines)
    assert all(a["end"] <= b["start"] for a, b in zip(lines, lines[1:]))
    # Whisper differs a little between computers, so not a count of all six.
    assert sum(a["end"] < b["start"] for a, b in zip(lines, lines[1:])) >= 2
    ends = re.findall(r"^0:[\d.]+-0:([\d.]+) ", (fixtures / "star_spangled_marks_ends.txt").read_text(encoding="utf-8"), re.M)
    # No later than before (0.6 s at most), and never cutting the last word by more than the marks can tell.
    assert all(-0.4 < s["end"] - float(e) < 0.7 for s, e in zip(lines, ends))


def test_reaper_project_opens_onto_the_files(song):
    rpp = song["dir"] / f"{SONG}.RPP"
    text = rpp.read_text(encoding="utf-8")
    assert text.startswith("<REAPER_PROJECT") and text.rstrip().endswith(">")
    blocks = text.split("  <TRACK ")[1:]
    tracks = {re.search(r'NAME "(.*)"', b)[1]: b for b in blocks}
    found = [c["name"] for c in json.loads((song["dir"] / "chords.json").read_text(encoding="utf-8"))["chords"] if c["name"] != "N"]
    # Which chords it hears can differ a little between computers, so also whether there are any.
    assert list(tracks) == ["Vocals", "Lyrics", *(["Chords"] if found else []), "Drums", "Bass", "Other", "Original", "Click"]
    assert "MUTESOLO 1" in tracks["Click"] and (song["dir"] / "riffkit-click.wav").is_file()
    assert not found or re.findall(r"^ +\|(.*)$", tracks["Chords"], re.M) == found

    expected = {"Vocals": "vocals.wav", "Drums": "drums.wav", "Bass": "bass.wav",
                "Other": "other.wav", "Original": song["audio"].name}
    for name, file_name in expected.items():
        written = re.search(r'FILE "(.*)"', tracks[name])[1]
        assert "\\" not in written, written
        media = (rpp.parent / written).resolve()
        assert media.is_file() and media.name == file_name, written
        assert abs(float(re.search(r"\bLENGTH ([\d.]+)", tracks[name])[1]) - CLIP_SECONDS) < 0.2
        assert ("MUTESOLO 1" in tracks[name]) == (name == "Original")

    lines = [s["text"].strip() for s in
             json.loads((song["dir"] / "lyrics.json").read_text(encoding="utf-8"))["segments"]]
    assert lines and re.findall(r"^ +\|(.*)$", tracks["Lyrics"], re.M) == lines
