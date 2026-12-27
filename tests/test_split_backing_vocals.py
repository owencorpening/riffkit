"""scripts/split_backing_vocals.py, with a stand-in for the model."""
import importlib.util
import shutil
import wave
from pathlib import Path

import pytest

np = pytest.importorskip("numpy")

import reaper_project  # noqa: E402
import scnet_separate  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("split_backing_vocals", ROOT / "scripts" / "split_backing_vocals.py")
sbv = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sbv)

SECONDS = 13  # more than one window
needs_ffmpeg = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs ffmpeg")


@pytest.fixture(autouse=True)
def model(monkeypatch):
    """A stand-in that puts a quarter of the sound in the backing; nothing is downloaded."""
    fetched = []
    monkeypatch.setattr(sbv.mbv, "fetch", lambda cache, wanted: fetched.extend(filter(wanted, sbv.mbv.FILES)))
    monkeypatch.setattr(sbv.mbv, "model", lambda cache, threads: lambda mix, parts: {n: (x * .25, x * .75) for n, x in parts.items()})
    return fetched


def _sound(path):
    noise = np.random.default_rng(1).uniform(-.5, .5, (2, SECONDS * sbv.mbv.SR))
    scnet_separate.write_wav(path, noise)


def _read(path):
    with wave.open(str(path)) as w:
        assert (w.getnchannels(), w.getframerate()) == (2, sbv.mbv.SR)
        return np.frombuffer(w.readframes(w.getnframes()), "<i2").reshape(-1, 2).T / 32767


def _contents(folder):
    return {p.name: (p.read_bytes(), p.stat().st_mtime_ns) for p in folder.iterdir()}


@pytest.fixture
def song_folder(tmp_path):
    folder = tmp_path / "scnet-large" / "My Song"
    folder.mkdir(parents=True)
    _sound(folder / "vocals.wav")
    for name in ("drums.wav", "My Song.RPP", "lyrics.json"):
        (folder / name).write_text(name)
    return folder


def _check(folder, before, sound, lead, backing):
    after = _contents(folder)
    assert after.keys() - before.keys() == {lead, backing}
    assert {name: after[name] for name in before} == before
    whole = _read(sound)
    for name, share in ((lead, .75), (backing, .25)):
        assert _read(folder / name).shape == whole.shape
        assert np.allclose(_read(folder / name), whole * share, atol=1e-3)


@needs_ffmpeg
def test_a_song_folder_gets_two_files_and_nothing_else_changes(song_folder, capsys, model):
    before, tracks = _contents(song_folder), reaper_project.match_stem_files(song_folder)
    sbv.main([str(song_folder)])
    _check(song_folder, before, song_folder / "vocals.wav", f"{sbv.LEAD}.wav", f"{sbv.BACKING}.wav")
    assert [p.name for p in song_folder.parent.iterdir()] == ["My Song"]
    # Running Riffkit on the song again must not put them in the project.
    assert reaper_project.match_stem_files(song_folder) == tracks
    said = capsys.readouterr().out
    assert said.index("0:13 long, so expect about 1 minute") < said.index("1 of 2 pieces")
    assert "model.safetensors" in model and "choir.mp3" not in model


@needs_ffmpeg
def test_a_song_file_gets_them_beside_it_with_its_name(tmp_path):
    folder = tmp_path / "music"
    folder.mkdir()
    song = folder / "Lead Guitar Blues.wav"
    _sound(song)
    before = _contents(folder)
    sbv.main([str(song)])
    lead, backing = (f"Lead Guitar Blues - {name}.wav" for name in (sbv.LEAD, sbv.BACKING))
    _check(folder, before, song, lead, backing)
    assert set(reaper_project.match_stem_files(folder).values()) == {song}


def test_a_folder_without_a_vocals_stem_is_refused(song_folder, model):
    (song_folder / "vocals.wav").unlink()
    before = _contents(song_folder)
    with pytest.raises(SystemExit, match="No vocals stem in .*My Song"):
        sbv.main([str(song_folder)])
    assert _contents(song_folder) == before and not model


def test_a_file_that_is_there_is_never_written_over(song_folder, model):
    (song_folder / f"{sbv.BACKING}.wav").write_text("from somewhere else")
    before = _contents(song_folder)
    with pytest.raises(SystemExit, match="is there already"):
        sbv.main([str(song_folder)])
    assert _contents(song_folder) == before and not model


def test_the_time_it_says_is_the_measured_speed():
    assert sbv.expected(4 * 60) == "7 to 14 minutes"
    assert sbv.expected(5) == "about 1 minute"
