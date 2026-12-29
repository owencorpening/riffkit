"""Songs as FLAC: what splitting writes, what comes after it, and `riffkit compress`.
With the real ffmpeg, on a few seconds of made-up sound."""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

import flac_songs as fs
import library_tools
import reaper_project
import riffkit
import riffkit_batch

ROOT = Path(__file__).resolve().parent.parent
pytestmark = pytest.mark.skipif(not (shutil.which("ffmpeg") and shutil.which("ffprobe")), reason="needs ffmpeg")
OLD = 3600


def sound(path: Path, codec="pcm_s16le", rate=44100, seconds=4, source="anoisesrc=a=0.3:seed=7", channels=2) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"{source}:{"s" if source.startswith("aeval") else "r"}={rate}:d={seconds}",
                    "-ac", str(channels), "-c:a", codec, *(["-sample_fmt", "s16"] if codec == "flac" else []), str(path)], check=True)
    return path


def age(path: Path, seconds=OLD) -> None:
    then = path.stat().st_mtime - seconds
    os.utime(path, (then, then))


def show(folder: Path, *names, codec="pcm_s16le") -> Path:
    """A folder as a split leaves it."""
    for name in names:
        age(sound(folder / name, codec, seconds=1))
    (folder / "segments.json").write_text(json.dumps(
        [{"index": n, "file": name, "title": name[5:-4]} for n, name in enumerate(names, 1)]))
    return folder


def names(folder: Path) -> list[str]:
    return sorted(p.name for p in folder.iterdir())


CUTS = [(0.5, 2.0, "One"), (2.0, 4.0, "Two")]


# --- Splitting --------------------------------------------------------------

@pytest.mark.parametrize("name, codec, rate, bits", [
    ("show.wav", "pcm_s16le", 44100, 16), ("show.wav", "pcm_s24le", 96000, 24), ("show.flac", "flac", 48000, 16),
    ("show.wav", "pcm_f32le", 48000, 24), ("show.mp3", "libmp3lame", 44100, 16), ("show.m4a", "aac", 48000, 16)])
def test_songs_are_flac_with_the_rate_and_bits_of_the_source(tmp_path, name, codec, rate, bits):
    folder = riffkit.split_concert_into_songs(sound(tmp_path / name, codec, rate), tmp_path / "out", song_segments=CUTS)
    assert names(folder) == ["01 - One.flac", "02 - Two.flac", "segments.json"]
    found = fs.sound_format(folder / "01 - One.flac")
    assert (found["codec_name"], int(found["sample_rate"]), int(found["bits_per_raw_sample"])) == ("flac", rate, bits)
    assert riffkit.probe_duration(folder / "01 - One.flac") == pytest.approx(1.5, abs=0.05)


def test_a_24_bit_song_keeps_every_bit(tmp_path):
    concert = sound(tmp_path / "show.wav", "pcm_s24le", 48000)
    folder = riffkit.split_concert_into_songs(concert, tmp_path / "out", song_segments=[(0, 4, "All"), (1, 3, "Part")])
    assert fs.fingerprint(folder / "01 - All.flac") == fs.fingerprint(concert)


def test_flac_and_wav_songs_have_the_same_samples(tmp_path):
    concert = sound(tmp_path / "show.mp3", "libmp3lame")
    made = [riffkit.split_concert_into_songs(concert, tmp_path / kind, song_segments=CUTS, audio_format=kind)
            for kind in fs.FORMATS]
    assert names(made[1]) == ["01 - One.wav", "02 - Two.wav", "segments.json"]
    assert fs.fingerprint(made[0] / "01 - One.flac") == fs.fingerprint(made[1] / "01 - One.wav")


@pytest.mark.parametrize("options, suffix", [([], "flac"), (["--format", "flac"], "flac"), (["--format", "wav"], "wav")])
@pytest.mark.parametrize("how", ["boundaries", "cues", "pauses"])
def test_the_command(tmp_path, options, suffix, how):
    concert = sound(tmp_path / "show.wav", seconds=6, source="aevalsrc='if(between(t,2,4),0,0.3*sin(2000*t))'")
    extra = []
    if how == "boundaries":
        (tmp_path / "b.txt").write_text("1   0:00.0   0:02.0   ok   One\n2   0:04.0   0:06.0   ok   Two\n")
        extra = ["--boundaries", str(tmp_path / "b.txt")]
    elif how == "cues":
        concert.with_suffix(".txt").write_text("0:00 One\n0:04 Two\n")
    else:
        concert.with_suffix(".txt").write_text("One\nTwo\n")
        extra = ["--min-silence-seconds", "1"]
    assert riffkit.run([str(concert), "--split-concert", "--output", str(tmp_path / "out"), *extra, *options]) == 0
    assert names(tmp_path / "out" / "show_songs") == [f"01 - One.{suffix}", f"02 - Two.{suffix}", "segments.json"]


def test_format_is_for_splitting(tmp_path, capsys):
    with pytest.raises(SystemExit):
        riffkit.run([str(sound(tmp_path / "a.wav")), "--format", "wav"])
    assert "--split-concert" in capsys.readouterr().err


def test_cutting_again_replaces_the_song_in_the_other_format(tmp_path):
    concert = sound(tmp_path / "show.wav")
    folder = riffkit.split_concert_into_songs(concert, tmp_path, song_segments=CUTS, audio_format="wav")
    (folder / "03 - Mine.wav").write_bytes(b"mine")
    assert riffkit.split_concert_into_songs(concert, tmp_path, song_segments=CUTS) == folder
    assert names(folder) == ["01 - One.flac", "02 - Two.flac", "03 - Mine.wav", "segments.json"]


# --- What comes after -------------------------------------------------------

def test_a_folder_of_flac_songs_and_a_project_of_one(tmp_path):
    folder = riffkit.split_concert_into_songs(sound(tmp_path / "show.wav"), tmp_path, song_segments=CUTS)
    song = folder / "01 - One.flac"
    assert [p.name for p in riffkit_batch.songs_in_folder(folder)] == ["01 - One.flac", "02 - Two.flac"]
    stems = tmp_path / "stems"
    for stem in ("vocals", "drums", "bass", "other"):
        sound(stems / f"{stem}.flac", "flac", seconds=1)
    assert set(reaper_project.match_stem_files(stems)) == {"Vocals", "Drums", "Bass", "Other"}
    project = reaper_project.write_reaper_project(stems / "One.RPP", stems, original=song)
    text = project.read_text(encoding="utf-8")
    assert text.count("<SOURCE FLAC") == 5 and "<SOURCE WAVE" not in text and not (stems / "original.wav").exists()
    assert fs.songs_in_projects(tmp_path) >= {song.resolve(), (stems / "vocals.flac").resolve()}


def test_the_stem_and_whisper_steps_read_flac_as_they_read_wav(tmp_path):
    np = pytest.importorskip("numpy")
    import concert_transcript
    import scnet_separate
    import setlist_split
    wav = sound(tmp_path / "a.wav", "pcm_s16le")
    flac = riffkit.split_concert_into_songs(wav, tmp_path, song_segments=[(0, 4, "All"), (0, 2, "x")]) / "01 - All.flac"
    for read in (scnet_separate.read_audio, concert_transcript.load_audio, setlist_split.load_mono_audio):
        assert np.array_equal(read(wav), read(flac)), read


def test_the_library_keeps_the_kind_of_file(tmp_path):
    folder = riffkit.split_concert_into_songs(sound(tmp_path / "show.wav"), tmp_path, song_segments=CUTS)
    concert = library_tools.import_split_concert_to_library(
        split_dir=folder, library_root=tmp_path / "library", artist="A", concert_title="B")
    assert (concert / "songs" / "01 - One" / "audio.flac").read_bytes() == (folder / "01 - One.flac").read_bytes()


def test_the_stem_import_shows_every_kind_of_file():
    text = (ROOT / "stem-separation" / "import_stems.lua").read_text(encoding="utf-8")
    assert 'from your stems folder", "")' in text and "flac = true" in text


# --- riffkit compress -------------------------------------------------------

def test_a_dry_run_changes_nothing(tmp_path, capsys):
    folder = show(tmp_path / "Show 1970-05-30", "01 - One.wav", "02 - Two.wav")
    before = {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in folder.iterdir()}
    assert fs.main([str(tmp_path)]) == 0
    assert {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in folder.iterdir()} == before
    out = capsys.readouterr().out
    assert "2 WAV songs" in out and "Nothing was changed" in out and "--apply" in out


@pytest.mark.parametrize("codec, bits", [("pcm_s16le", "16"), ("pcm_s24le", "24")])
def test_apply(tmp_path, capsys, codec, bits):
    folder = show(tmp_path / "Show", "01 - St. One.wav", "02 - Två.wav", codec=codec)
    samples = fs.fingerprint(folder / "01 - St. One.wav")
    assert fs.main([str(tmp_path), "--apply"]) == 0
    assert names(folder) == ["01 - St. One.flac", "02 - Två.flac", "segments.json"]
    assert fs.fingerprint(folder / "01 - St. One.flac") == samples
    assert fs.sound_format(folder / "02 - Två.flac")["bits_per_raw_sample"] == bits
    assert [e["file"] for e in fs.read_manifest(folder)] == ["01 - St. One.flac", "02 - Två.flac"]
    assert "2 songs are FLAC now" in capsys.readouterr().out
    assert fs.main([str(tmp_path), "--apply"]) == 0  # nothing left to do


def test_only_split_songs_count(tmp_path):
    folder = show(tmp_path / "Show", "01 - One.wav")
    others = [folder / "vocals.wav", folder / "take 1.wav", tmp_path / "Song" / "original.wav"]
    for path in others:
        age(sound(path, seconds=1))
    (tmp_path / "bad").mkdir()
    (tmp_path / "bad" / "segments.json").write_text('[{"file": "../Show/vocals.wav"}, {"file": 3}, 4]')
    assert fs.main([str(tmp_path), "--apply"]) == 0
    assert all(path.exists() for path in others) and not (folder / "01 - One.wav").exists()


def test_a_recent_file_is_left_alone(tmp_path, capsys):
    folder = show(tmp_path / "Show", "01 - One.wav", "02 - Two.wav")
    os.utime(folder / "02 - Two.wav")
    assert fs.main([str(tmp_path), "--apply"]) == 0
    assert names(folder) == ["01 - One.flac", "02 - Two.wav", "segments.json"]
    assert "last 10 minutes" in capsys.readouterr().out


def test_an_open_file_is_left_alone(tmp_path, capsys):
    if sys.platform == "darwin" and not shutil.which("lsof"):
        pytest.skip("needs lsof")
    folder = show(tmp_path / "Show", "01 - One.wav", "02 - Two.wav")
    with open(folder / "01 - One.wav", "rb"):
        assert fs.main([str(tmp_path), "--apply"]) == 0
    assert names(folder) == ["01 - One.wav", "02 - Two.flac", "segments.json"]
    assert "open in another program" in capsys.readouterr().out


def test_a_song_a_project_plays_is_left_alone(tmp_path, capsys):
    folder = show(tmp_path / "Show", "01 - One.wav", "02 - Two.wav")
    sound(tmp_path / "projects" / "vocals.wav", seconds=1)
    reaper_project.write_reaper_project(tmp_path / "projects" / "One.RPP", tmp_path / "projects",
                                        original=folder / "01 - One.wav", length_seconds=1)
    assert fs.main([str(tmp_path), "--apply"]) == 0
    assert names(folder) == ["01 - One.wav", "02 - Two.flac", "segments.json"]
    assert "REAPER project" in capsys.readouterr().out


def test_a_flac_that_differs_never_costs_the_wav(tmp_path, monkeypatch, capsys):
    folder = show(tmp_path / "Show", "01 - One.wav")
    before = (folder / "01 - One.wav").read_bytes()
    real = fs._run

    def spoil(command):
        said = real(command)
        if str(command[-1]).endswith(".part"):
            sound(folder / "other.flac", "flac", seconds=1, source="sine=300")
            os.replace(folder / "other.flac", command[-1])
        return said
    monkeypatch.setattr(fs, "_run", spoil)
    assert fs.main([str(tmp_path), "--apply"]) == 1
    assert names(folder) == ["01 - One.wav", "segments.json"] and (folder / "01 - One.wav").read_bytes() == before
    assert "same samples" in capsys.readouterr().err


def test_a_wav_that_changes_meanwhile_is_kept(tmp_path, monkeypatch):
    folder = show(tmp_path / "Show", "01 - One.wav")
    real = fs.fingerprint

    def touched(path):
        if path.suffix == ".part":
            os.utime(folder / "01 - One.wav")
        return real(path)
    monkeypatch.setattr(fs, "fingerprint", touched)
    assert fs.main([str(tmp_path), "--apply"]) == 1
    assert (folder / "01 - One.wav").exists()


@pytest.mark.parametrize("codec", ["pcm_f32le", "pcm_s32le"])
def test_a_wav_flac_cannot_hold_is_kept(tmp_path, capsys, codec):
    folder = show(tmp_path / "Show", "01 - One.wav", codec=codec)
    assert fs.main([str(tmp_path), "--apply"]) == 1
    assert names(folder) == ["01 - One.wav", "segments.json"]
    assert "not a 16-bit or 24-bit WAV" in capsys.readouterr().err


def test_a_broken_wav_does_not_stop_the_rest(tmp_path):
    folder = show(tmp_path / "Show", "01 - One.wav", "02 - Two.wav")
    (folder / "01 - One.wav").write_bytes(b"RIFF")
    age(folder / "01 - One.wav")
    assert fs.main([str(tmp_path), "--apply"]) == 1
    assert names(folder) == ["01 - One.wav", "02 - Two.flac", "segments.json"]


@pytest.mark.parametrize("step", ["_list_as_flac", "fingerprint"])
def test_stopped_and_run_again(tmp_path, monkeypatch, step):
    folder = show(tmp_path / "Show", "01 - One.wav", "02 - Two.wav")
    real = getattr(fs, step)

    def stop(path):
        if step == "_list_as_flac":
            real(path)  # stopped just before the WAV goes
            raise KeyboardInterrupt
        if path.suffix == ".part":
            raise KeyboardInterrupt
        return real(path)
    with monkeypatch.context() as m:
        m.setattr(fs, step, stop)
        assert fs.main([str(tmp_path), "--apply"]) == 130
    assert (folder / "01 - One.wav").exists() and not list(folder.glob("*.part"))
    assert fs.main([str(tmp_path), "--apply"]) == 0
    assert names(folder) == ["01 - One.flac", "02 - Two.flac", "segments.json"]


def test_a_different_flac_of_that_name_is_kept(tmp_path):
    folder = show(tmp_path / "Show", "01 - One.wav")
    other = sound(folder / "01 - One.flac", "flac", seconds=1, source="sine=300").read_bytes()
    assert fs.main([str(tmp_path), "--apply"]) == 1
    assert (folder / "01 - One.wav").exists() and (folder / "01 - One.flac").read_bytes() == other


def test_the_riffkit_command_has_compress(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["riffkit", "compress", str(tmp_path / "nowhere")])
    with pytest.raises(SystemExit) as end:
        riffkit.main()
    assert end.value.code == 1 and "no such folder" in capsys.readouterr().err
    assert '"flac_songs.py"' in (ROOT / "pyproject.toml").read_text(encoding="utf-8")
