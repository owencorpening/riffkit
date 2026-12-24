"""How far a song is from A=440, and the shift written into its project.

The sounds are made here with numpy: no recordings. On them the measured
error is under 1.5 cents; the tests allow 3.
"""
import re
import shutil
import wave
from pathlib import Path

import pytest

np = pytest.importorskip("numpy")

import reaper_project as rp
import riffkit
import song_tuning as st

SR = st.SAMPLE_RATE
CHORDS = [(40, 47, 52, 56, 59, 64), (45, 52, 57, 61, 64), (38, 50, 57, 62, 66), (43, 47, 50, 55, 59, 67)]
SINGLE = [(m,) for m in (52, 55, 57, 59, 62, 64, 67, 69, 71, 74)]
SECONDS = 24


def pluck(midi, cents, n):
    """A string: eight slightly stretched harmonics, dying away."""
    f = 440 * 2 ** ((midi - 69 + cents / 100) / 12)
    x = np.arange(n) / SR
    return sum(np.sin(2 * np.pi * f * h * np.sqrt(1 + 1e-4 * h * h) * x + h) * np.exp(-x * (1 + .4 * h)) / h
               for h in range(1, 9) if f * h < SR / 2)


def music(notes, cents, noise=0.02, each=0.5, seconds=SECONDS):
    n = int(each * SR)
    out = np.concatenate([sum(pluck(m, cents, n) for m in notes[i % len(notes)]) for i in range(int(seconds / each))])
    out = out / np.abs(out).max() * 0.5
    return out + np.random.default_rng(1).normal(0, noise, len(out))


def drums(tone=0.0):
    rng, n = np.random.default_rng(2), SR // 2
    a = np.arange(n) / SR
    hits = []
    for i in range(SECONDS * 2):
        hit = np.sin(2 * np.pi * 55 * a) * np.exp(-a * 8) + (i % 2) * rng.normal(0, 1, n) * np.exp(-a * 20)
        hits.append(hit + (i % 4 == 3) * np.sin(2 * np.pi * tone * a) * np.exp(-a * 6))
    return np.concatenate(hits) * 0.3


def write_wav(path, samples):
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((np.clip(samples, -1, 1) * 32767).astype("<i2").tobytes())
    return path


@pytest.mark.parametrize("notes", [CHORDS, SINGLE], ids=["chords", "single notes"])
@pytest.mark.parametrize("cents", [0, 20, -35, -50])
@pytest.mark.parametrize("noise", [0.02, 0.1])
def test_known_offsets(notes, cents, noise):
    tuning = st.measure_samples(music(notes, cents, noise))
    error = (tuning.cents - cents + 50) % 100 - 50  # 50 flat and 50 sharp are the same sound
    assert abs(error) < 3
    assert tuning.sure


@pytest.mark.parametrize("name, samples", [
    ("silence", np.zeros(SECONDS * SR)),
    ("empty", np.zeros(0)),
    ("too short", music(CHORDS, 0, seconds=4)),
    ("noise", np.random.default_rng(3).normal(0, 0.1, SECONDS * SR)),
    ("drums", drums()),
    ("a ringing tom", drums(tone=143)),
    ("two tunings", np.concatenate([music(CHORDS, 0), music(CHORDS, 50)])),
])
def test_cannot_tell(name, samples):
    tuning = st.measure_samples(samples)
    assert tuning.cents is None and tuning.why
    assert "can't tell" in st.describe(tuning)
    assert st.choose("a440", tuning) == 0


def test_words():
    assert st.describe(st.Tuning(-30.2, True)) == "Tuning: this recording is about 30 cents flat of A=440 (fairly sure)."
    assert "about 12 cents sharp of A=440 (not very sure)" in st.describe(st.Tuning(12, False))
    assert "at A=440" in st.describe(st.Tuning(-3, True))
    assert "nearly the same" in st.describe(st.Tuning(-49, True))
    offer = st.offer(st.Tuning(-30, True), Path("/x/My Song"))
    assert f'riffkit shift-pitch "{Path("/x/My Song")}" a440' in offer
    assert "can't be heard" in offer and offer.endswith("1.3")
    assert "a440" not in st.offer(st.Tuning(2, True), Path("x"))


def test_choose_and_values():
    assert st.choose("a440", st.Tuning(-30)) == 0.3
    assert st.choose("a440", st.Tuning(20)) == -0.2
    assert st.choose("a440", st.Tuning(3)) == 0
    assert st.choose(1.0, st.Tuning(-30)) == 1.0
    assert st.choose(None, st.Tuning(-30)) == 0
    assert [st.shift_value(v) for v in ("-0.5", "A440", "+1", "-0")] == [-0.5, "a440", 1.0, 0.0]
    for bad in ("nan", "inf", "13", "up"):
        with pytest.raises(Exception, match="semitones between"):
            st.shift_value(bad)


def read_wav(path, sample_rate=SR):
    with wave.open(str(path), "rb") as w:
        assert w.getframerate() == sample_rate
        return np.frombuffer(w.readframes(w.getnframes()), "<i2").astype(np.float32) / 32768


@pytest.fixture
def song(tmp_path, monkeypatch):
    if shutil.which("ffmpeg") is None:  # the pytest job in CI
        import setlist_split
        monkeypatch.setattr(setlist_split, "load_mono_audio", read_wav)
    folder = tmp_path / "My Song"
    folder.mkdir()
    for name in ("vocals", "bass"):
        write_wav(folder / f"{name}.wav", np.zeros(SECONDS * SR))
    write_wav(folder / "other.wav", music(CHORDS, -35))
    write_wav(folder / "drums.wav", drums(tone=143))
    original = write_wav(tmp_path / "My Song.wav", music(CHORDS, -35))
    return folder, original


def pitches(rpp):
    """Track name -> the third field of its item's PLAYRATE."""
    found, track = {}, None
    for line in Path(rpp).read_text().splitlines():
        if m := re.match(r'    NAME "?([^"]*)"?$', line):
            track = m[1]
        elif line.startswith("      PLAYRATE"):
            found[track] = line.split()[3]
    return found


def test_measure_uses_the_stems_without_drums_and_vocals(song):
    folder, original = song
    assert st.measure(folder).cents == pytest.approx(-35, abs=3)
    write_wav(folder / "drums.wav", music(CHORDS, 20))
    write_wav(folder / "vocals.wav", music(CHORDS, 20))
    assert st.measure(folder).cents == pytest.approx(-35, abs=3)
    (folder / "other.wav").unlink()
    (folder / "bass.wav").unlink()
    assert st.measure(folder, original).cents == pytest.approx(-35, abs=3)
    assert st.measure(folder).cents is None


def test_unreadable_audio_is_cannot_tell(tmp_path):
    (tmp_path / "other.wav").write_text("not audio")
    assert st.measure(tmp_path).cents is None


@pytest.mark.parametrize("option, expected", [([], 0), (["--shift-pitch", "a440"], 0.35),
                                              (["--shift-pitch", "1"], 1), (["--shift-pitch", "-0.5"], -0.5)])
def test_run(song, monkeypatch, capsys, option, expected):
    import usage_notice
    monkeypatch.setattr(usage_notice, "ensure_accepted", lambda: None)
    folder, original = song
    (original.with_suffix(".lrc")).write_text("[00:05.00] The blue kettle\n[00:09.00] sings at noon\n")
    before = {p.name: p.read_bytes() for p in folder.glob("*.wav")}
    assert riffkit.run([str(original), "--stems", str(folder), "--lyrics-from", "lrc", "--no-word-times",
                        "--lyrics-offset", "0", *option]) == 0
    out = capsys.readouterr().out
    assert re.search(r"about 3[3-7] cents flat of A=440", out)
    assert ("riffkit shift-pitch" in out) == (not option)
    rpp = folder / "My Song.RPP"
    got = {k: float(v) for k, v in pitches(rpp).items()}
    assert got.pop("Drums") == 0
    assert set(got) == {"Vocals", "Bass", "Other", "Original"}
    assert all(v == pytest.approx(expected, abs=0.03) for v in got.values())
    text = rpp.read_text()
    assert "POSITION 5.000" in text and "POSITION 9.000" in text  # lyrics stay put
    assert "\n  PLAYRATE 1 1 0.25 4\n" in text
    assert {p.name: p.read_bytes() for p in folder.glob("*.wav")} == before


def test_shift_later_changes_only_the_songs_items(song, capsys):
    folder, original = song
    rpp = rp.write_reaper_project(folder / "My Song.RPP", folder, original=original, length_seconds=10,
                                  lyrics=[{"start": 1, "end": 2, "text": "PLAYRATE 1 1 0"}])
    write_wav(folder / "02-Guitar-261224_1010.wav", np.zeros(10))
    take = ('  <TRACK\n    NAME Guitar\n    <ITEM\n      POSITION 3\n      PLAYRATE 1 1 0 -1 0 0.0025\n'
            '      <SOURCE WAVE\n        FILE "02-Guitar-261224_1010.wav"\n      >\n    >\n  >\n>\n')
    before = (rpp.read_text().rstrip()[:-1] + take).replace("\n", "\r\n")
    rpp.write_bytes(before.encode())
    assert st.main([str(folder), "1"]) == 0
    assert pitches(rpp) == {"Vocals": "1", "Bass": "1", "Other": "1", "Drums": "0", "Original": "1", "Guitar": "0"}
    assert st.main([str(rpp), "-0.5"]) == 0
    assert pitches(rpp)["Other"] == "-0.5"
    assert st.main([str(folder), "a440"]) == 0
    assert float(pitches(rpp)["Other"]) == pytest.approx(0.35, abs=0.03)
    assert st.main([str(folder), "0"]) == 0
    assert rpp.read_bytes() == before.encode()
    assert st.main([str(folder)]) == 0  # only measures
    assert rpp.read_bytes() == before.encode()


def test_shift_later_says_when_it_cannot(tmp_path, capsys):
    assert st.main([str(tmp_path), "1"]) == 1
    assert "no .RPP projects" in capsys.readouterr().err
    (tmp_path / "x.RPP").write_text("<REAPER_PROJECT\n>\n")
    assert st.main([str(tmp_path), "1"]) == 1
    assert "nothing was changed" in capsys.readouterr().err
    assert st.main([str(tmp_path), "a440"]) == 1
