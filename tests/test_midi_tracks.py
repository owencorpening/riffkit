"""--midi: the tracks in the .RPP, for both ways in, with a stand-in for the
model. The real one is in tests/test_midi_real_model.py."""
from __future__ import annotations

import hashlib
import io
import re
import sys
import wave
from pathlib import Path

import pytest

np = pytest.importorskip("numpy")

import midi_tracks
import reaper_project as rp
import riffkit
import song_tuning
from midi_tracks import Note

NOTES = [Note(0.5, 1.0, 40, 90), Note(1.0, 1.25, 43, 80), Note(1.0, 2.0, 47, 70)]
SECONDS = 3


def wav(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(8000)
        w.writeframes(b"\x00\x10" * 8000 * SECONDS)
    return path


@pytest.fixture
def heard(monkeypatch):
    """Stand in for the model, ffmpeg, the tuning and the usage notice."""
    import setlist_split
    import usage_notice

    calls = []

    def listen(path, kind):
        calls.append((Path(path).name, kind))
        return list(NOTES)

    def no_ffmpeg(*args, **kwargs):
        raise RuntimeError("no ffmpeg in this test")

    monkeypatch.setattr(midi_tracks, "listen", listen)
    monkeypatch.setattr(setlist_split, "load_mono_audio", no_ffmpeg)
    monkeypatch.setattr(rp, "media_duration", lambda path: float(SECONDS))
    monkeypatch.setattr(usage_notice, "ensure_accepted", lambda: None)
    return calls


def separate(names):
    """A stand-in for the separation that writes these stems."""
    def run(audio_file, output_dir, model=riffkit.STEM_MODEL, device="auto"):
        folder = output_dir / model / audio_file.stem
        for name in names:
            wav(folder / f"{name}.wav")
        return folder
    return run


def tracks(rpp: Path) -> dict[str, str]:
    blocks = rpp.read_text(encoding="utf-8").split("  <TRACK ")[1:]
    return {re.search(r'NAME "(.*)"', b)[1]: b for b in blocks}


def notes_in(block: str) -> list[tuple[float, float, int, int]]:
    """The notes of a MIDI item, read back from its lines, in seconds."""
    ticks_per_second = int(re.search(r"HASDATA 1 (\d+) QN", block)[1]) * int(re.search(r"IGNTEMPO 1 (\d+) 4 4", block)[1]) / 60
    now, on, found = 0, {}, []
    for step, status, pitch, velocity in re.findall(r"^ +E (\d+) (\w\w) (\w\w) (\w\w)$", block, re.M):
        now += int(step)
        if status == "90":
            assert int(pitch, 16) not in on
            on[int(pitch, 16)] = (now, int(velocity, 16))
        elif status == "80":
            start, strength = on.pop(int(pitch, 16))
            found.append((start / ticks_per_second, now / ticks_per_second, int(pitch, 16), strength))
    assert not on
    return sorted(found)


def test_after_separation_each_midi_track_is_right_under_its_stem(tmp_path, monkeypatch, heard, capsys):
    monkeypatch.setattr(riffkit, "separate_stems", separate(["vocals", "drums", "bass", "other"]))
    song = wav(tmp_path / "Song.wav")
    assert riffkit.run([str(song), "--output", str(tmp_path / "out"), "--midi", "--no-lyrics"]) == 0
    found = tracks(tmp_path / "out" / "scnet-large" / "Song" / "Song.RPP")
    assert list(found) == ["Vocals", "Vocals MIDI", "Drums", "Bass", "Bass MIDI", "Other", "Original"]
    assert heard == [("vocals.wav", "Vocals"), ("bass.wav", "Bass")]  # not Other, and not Drums
    # The default model has no guitar stem: one line says so.
    lines = [line for line in capsys.readouterr().out.splitlines() if "Guitar MIDI" in line]
    assert len(lines) == 1 and "scnet-large makes no guitar stem" in lines[0] and "Other" in lines[0]


def test_with_stems_no_separation_code_is_loaded(tmp_path, monkeypatch, heard, capsys):
    def never(*args, **kwargs):
        raise AssertionError("separated a song that has stems")

    monkeypatch.setattr(riffkit, "separate_stems", never)
    for name in ("scnet_separate", "demucs", "third_party.scnet", "third_party.scnet.SCNet"):
        monkeypatch.setitem(sys.modules, name, None)  # importing it fails
    song = wav(tmp_path / "Song.wav")
    stems = tmp_path / "my stems"
    for name in ("Song - vocals", "Song - bass", "Song - lead guitar", "Song - rhythm guitar", "Song - drums"):
        wav(stems / f"{name}.wav")
    assert riffkit.run([str(song), "--stems", str(stems), "--midi", "--no-lyrics"]) == 0
    assert list(tracks(stems / "Song.RPP")) == [
        "Vocals", "Vocals MIDI", "Drums", "Bass", "Bass MIDI", "Guitar", "Guitar MIDI", "Guitar 2", "Guitar 2 MIDI", "Original"]
    assert "Guitar MIDI: none" not in capsys.readouterr().out


def test_stems_without_a_guitar_say_so(tmp_path, heard, capsys):
    song = wav(tmp_path / "Song.wav")
    wav(tmp_path / "stems" / "bass.wav")
    riffkit.run([str(song), "--stems", str(tmp_path / "stems"), "--midi", "--no-lyrics"])
    assert "Guitar MIDI: none, because there is no guitar stem in that folder" in capsys.readouterr().out


def test_several_songs(tmp_path, monkeypatch, heard):
    monkeypatch.setattr(riffkit, "separate_stems", separate(["vocals", "bass"]))
    songs = [wav(tmp_path / f"{name}.wav") for name in ("One", "Two")]
    assert riffkit.run([*map(str, songs), "--output", str(tmp_path / "out"), "--midi", "--no-lyrics"]) == 0
    for name in ("One", "Two"):
        assert list(tracks(tmp_path / "out" / "scnet-large" / name / f"{name}.RPP")) == [
            "Vocals", "Vocals MIDI", "Bass", "Bass MIDI", "Original"]


def test_lyrics_stay_and_come_after_the_vocals_midi(tmp_path, heard):
    song = wav(tmp_path / "Song.wav")
    song.with_suffix(".lrc").write_text("[00:01.00]one line\n", encoding="utf-8")
    stems = tmp_path / "stems"
    wav(stems / "vocals.wav")
    riffkit.run([str(song), "--stems", str(stems), "--midi", "--lyrics-from", "lrc", "--no-word-times", "--lyrics-offset", "0"])
    found = tracks(stems / "Song.RPP")
    assert list(found) == ["Vocals", "Vocals MIDI", "Lyrics", "Original"]
    assert "|one line" in found["Lyrics"]


def test_the_notes_and_the_item_line_up_with_the_stem(tmp_path, heard):
    wav(tmp_path / "bass.wav")
    rpp = rp.write_reaper_project(tmp_path / "Song.RPP", tmp_path, midi={"Bass": NOTES})
    found = tracks(rpp)
    for line in (r"POSITION .*", r"LENGTH .*"):
        assert re.search(line, found["Bass"])[0] == re.search(line, found["Bass MIDI"])[0]
    assert notes_in(found["Bass MIDI"]) == [tuple(n) for n in NOTES]
    # The item's content is as long as the item, or REAPER would repeat it.
    steps = [int(n) for n in re.findall(r"^ +E (\d+) ", found["Bass MIDI"], re.M)]
    assert sum(steps) == SECONDS * 1920
    text = rpp.read_text(encoding="utf-8")
    assert len(re.findall(r"^ *<", text, re.M)) == len(re.findall(r"^ *>$", text, re.M))


def test_the_project_sounds_the_same(tmp_path, heard):
    """No instrument on the MIDI tracks, and every other track as without --midi."""
    for name in ("vocals", "bass", "drums"):
        wav(tmp_path / f"{name}.wav")

    def write(**options):
        text = rp.write_reaper_project(tmp_path / "Song.RPP", tmp_path, original=tmp_path / "drums.wav",
                                       my_part=["Bass"], **options).read_text(encoding="utf-8")
        return re.sub(r"\{[0-9A-F-]{36}\}", "{id}", text)

    plain, with_midi = write(), write(midi={"Bass": NOTES, "Vocals": NOTES})
    assert "FXCHAIN" not in with_midi and "MIDIOUT" not in with_midi
    parts = re.split(r"(?=^  <TRACK )", with_midi, flags=re.M)
    midi = [p for p in parts if ' MIDI"' in p]
    assert len(midi) == 2 and all("MUTESOLO 0 0 0" in p and "FILE" not in p for p in midi)
    assert "".join(p for p in parts if p not in midi) == plain
    assert write(midi={}) == plain and write(midi=None) == plain


def test_a_stem_with_no_notes_or_a_failure_leaves_a_finished_project(tmp_path, monkeypatch, heard, capsys):
    def listen(path, kind):
        if kind == "Bass":
            raise RuntimeError("couldn't download the Basic Pitch model (no network)")
        return []

    monkeypatch.setattr(midi_tracks, "listen", listen)
    song = wav(tmp_path / "Song.wav")
    for name in ("vocals", "bass"):
        wav(tmp_path / "stems" / f"{name}.wav")
    assert riffkit.run([str(song), "--stems", str(tmp_path / "stems"), "--midi", "--no-lyrics"]) == 0
    assert list(tracks(tmp_path / "stems" / "Song.RPP")) == ["Vocals", "Bass", "Original"]
    out = capsys.readouterr().out
    assert "Vocals MIDI: left out, no notes heard in vocals.wav" in out
    assert "Bass MIDI: left out, couldn't download the Basic Pitch model (no network)" in out


def test_off_by_default_and_not_for_splitting(tmp_path, heard, capsys):
    song = wav(tmp_path / "Song.wav")
    wav(tmp_path / "stems" / "bass.wav")
    riffkit.run([str(song), "--stems", str(tmp_path / "stems"), "--no-lyrics"])
    assert list(tracks(tmp_path / "stems" / "Song.RPP")) == ["Bass", "Original"]
    assert "MIDI" not in capsys.readouterr().out and not heard
    with pytest.raises(SystemExit):
        riffkit.run([str(song), "--split-concert", "--midi"])


@pytest.mark.parametrize("shift, midi", [(2, "2"), (1.35, "1"), (-0.3, "0"), (-1.8, "-2")])
def test_a_pitch_shift_moves_the_midi_by_whole_semitones(tmp_path, heard, shift, midi):
    """REAPER adds an item's pitch setting to its MIDI notes (checked in 7.45)."""
    def pitches(rpp):
        return {name: re.search(r"^ +PLAYRATE 1 1 (\S+)", block, re.M)[1] for name, block in tracks(rpp).items()}

    wav(tmp_path / "bass.wav")
    wav(tmp_path / "drums.wav")
    expected = {"Drums": "0", "Bass": f"{shift:g}", "Bass MIDI": midi}
    rpp = rp.write_reaper_project(tmp_path / "Song.RPP", tmp_path, midi={"Bass": NOTES}, pitch=shift)
    assert pitches(rpp) == expected
    # And later, with riffkit shift-pitch, there and back.
    rp.write_reaper_project(rpp, tmp_path, midi={"Bass": NOTES})
    before = rpp.read_text(encoding="utf-8")
    assert song_tuning.main([str(tmp_path), str(shift)]) == 0
    assert pitches(rpp) == expected
    assert song_tuning.main([str(tmp_path), "0"]) == 0
    assert rpp.read_text(encoding="utf-8") == before


def test_shift_pitch_leaves_the_users_own_midi_alone(tmp_path, heard):
    wav(tmp_path / "bass.wav")
    rpp = rp.write_reaper_project(tmp_path / "Song.RPP", tmp_path, midi={"Bass": NOTES})
    text = rpp.read_text(encoding="utf-8").replace("Bass MIDI", "My synth")
    rpp.write_text(text, encoding="utf-8")
    song_tuning.main([str(tmp_path), "2"])
    assert re.search(r"PLAYRATE 1 1 (\S+)", tracks(rpp)["My synth"])[1] == "0"


def test_overtones_are_dropped_and_played_octaves_stay():
    low = Note(1.0, 2.0, 40, 90)
    overtone = Note(1.02, 1.3, 52, 45)
    played = [Note(1.0, 2.0, 52, 80),    # as strong
              Note(1.5, 1.8, 52, 45),    # starts later
              Note(1.0, 2.5, 52, 45),    # rings on
              Note(1.0, 1.3, 47, 45)]    # a fifth, which isn't an overtone's place
    assert midi_tracks.without_overtones([low, overtone]) == [low]
    for note in played:
        assert midi_tracks.without_overtones([low, note]) == [low, note]


def test_the_model_is_refused_unless_its_hash_matches(tmp_path, monkeypatch):
    good = b"a model"
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path))
    monkeypatch.setattr(midi_tracks, "MODEL_SHA256", hashlib.sha256(good).hexdigest())
    served = [b"something else"]
    monkeypatch.setattr(midi_tracks.urllib.request, "urlopen", lambda *a, **k: io.BytesIO(served[0]))
    with pytest.raises(RuntimeError, match="not the pinned one"):
        midi_tracks.fetch_model()
    assert not list(tmp_path.rglob("*.onnx*"))
    served[0] = good
    path = midi_tracks.fetch_model()
    assert path.read_bytes() == good
    path.write_bytes(b"damaged")
    assert midi_tracks.fetch_model().read_bytes() == good
    served[0] = b"not asked for again"
    assert midi_tracks.fetch_model().read_bytes() == good


def test_the_wheel_has_the_module_and_the_licences():
    text = (Path(riffkit.__file__).parent / "pyproject.toml").read_text(encoding="utf-8")
    for name in ('"midi_tracks.py"', '"third_party/basic_pitch/LICENSE"', '"third_party/basic_pitch/NOTICE"'):
        assert name in text
