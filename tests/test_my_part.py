"""--my-part: the user's own stem opens muted. Separation is a stand-in."""
import itertools
import re
from pathlib import Path
from unittest.mock import patch

import pytest

import my_part
import reaper_project as rp
import riffkit
import riffkit_batch as rb
import usage_notice

FIXTURES = Path(__file__).parent / "fixtures" / "reaper"
SIX = ("vocals", "drums", "bass", "other", "guitar", "piano")


@pytest.fixture(autouse=True)
def _notice(tmp_path_factory, monkeypatch):
    folder = tmp_path_factory.mktemp("config")
    monkeypatch.setattr(usage_notice, "config_dir", lambda *a, **k: folder)
    usage_notice._record(folder)


def mutes(project: Path) -> dict[str, bool]:
    """{track name: muted} as the .RPP has it."""
    return {name: flag == "1" for name, flag in re.findall(
        r'^    NAME "(.*)"\n    TRACKID .*\n    MUTESOLO (\d) 0 0$', project.read_text(encoding="utf-8"), re.M)}


def muted(project: Path) -> list[str]:
    return [name for name, on in mutes(project).items() if on]


def song(folder: Path, name="Song.mp3") -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / name).touch()
    return folder / name


def run(*argv, stems=("vocals", "drums", "bass", "other"), progress=None):
    """riffkit's exit code, and how often it separated."""
    def separate(audio_file, output_dir, model, device):
        folder = output_dir / model / audio_file.stem
        folder.mkdir(parents=True, exist_ok=True)
        for stem in stems:
            (folder / f"{stem}.wav").touch()
        return folder

    with patch("riffkit.separate_stems", side_effect=separate) as called, \
         patch("riffkit.tune", return_value=0.0), patch("reaper_project.media_duration", return_value=10.0):
        code = riffkit.run([str(a) for a in argv], progress)
    return code, called.call_count


def made(out: Path, name="Song", model=riffkit.STEM_MODEL) -> Path:
    return out / model / name / f"{name}.RPP"


# --- without it, nothing changes ---------------------------------------------

def golden(tmp_path, **options) -> bytes:
    """The project in the fixture, made again. The fixture was written by the
    code from before --my-part, with numbers in place of the random ids."""
    for name in ("vocals", "drums", "bass", "other", "guitar", "lead guitar", "piano"):
        (tmp_path / f"{name}.wav").touch()
    ids = itertools.count(1)
    with patch.object(rp, "_guid", lambda: "{%04d}" % next(ids)):
        project = rp.write_reaper_project(
            tmp_path / "Song.RPP", tmp_path, original=song(tmp_path), length_seconds=12.5,
            lyrics=[{"start": 1, "end": 2.5, "text": "a line"}], pitch=0.35,
            lyrics_file="Song-0123456789.json", **options)
    return project.read_bytes().replace(b"\r\n", b"\n")


def test_without_a_part_the_project_is_the_same_byte_for_byte(tmp_path):
    before = (FIXTURES / "project_without_my_part.txt").read_bytes().replace(b"\r\n", b"\n")
    assert golden(tmp_path) == before
    assert golden(tmp_path, my_part=[]) == before


def test_with_a_part_only_its_mute_changes(tmp_path):
    before, after = golden(tmp_path).split(b"\n"), golden(tmp_path, my_part=["Bass"]).split(b"\n")
    assert len(before) == len(after)
    assert [(a, b) for a, b in zip(before, after) if a != b] == [(b"    MUTESOLO 0 0 0", b"    MUTESOLO 1 0 0")]


def test_a_run_without_the_option_mutes_only_the_original(tmp_path, capsys):
    run(song(tmp_path), "--no-lyrics", "--output", tmp_path / "out")
    assert muted(made(tmp_path / "out")) == ["Original"]
    assert "Your part" not in capsys.readouterr().out


# --- the option ---------------------------------------------------------------

@pytest.mark.parametrize("option,expect", [
    ("bass", ["Bass"]), ("Vocals", ["Vocals"]), ("drums, bass", ["Drums", "Bass"]), ("bass guitar", ["Bass"]),
    ("other", ["Other"])])
def test_the_part_opens_muted_and_the_rest_play(tmp_path, capsys, option, expect):
    assert run(song(tmp_path), "--no-lyrics", "--my-part", option, "--output", tmp_path / "out") == (0, 1)
    assert muted(made(tmp_path / "out")) == expect + ["Original"]
    assert f"Your part: {', '.join(expect)} (muted" in capsys.readouterr().out


def test_guitar_and_piano_with_the_six_stem_model(tmp_path):
    run(song(tmp_path), "--no-lyrics", "--my-part", "guitar,piano", "--stem-model", "htdemucs_6s",
        "--output", tmp_path / "out", stems=SIX)
    assert muted(made(tmp_path / "out", model="htdemucs_6s")) == ["Guitar", "Keys", "Original"]


@pytest.mark.parametrize("part", ["guitar", "piano", "bass,guitar"])
@pytest.mark.parametrize("model", [m for m, tracks in my_part.MODEL_TRACKS.items() if len(tracks) == 4])
def test_a_part_the_model_lacks_stops_before_separation(tmp_path, part, model):
    with patch("riffkit.separate_stems") as separate, pytest.raises(SystemExit) as exc:
        riffkit.run([str(song(tmp_path)), "--my-part", part, "--stem-model", model, "--output", str(tmp_path / "out")])
    message = str(exc.value.code)
    assert "Parts it makes: vocals, drums, bass, other." in message
    assert "--stem-model htdemucs_6s" in message and "research and personal use only" in message
    assert not separate.called and not (tmp_path / "out").exists()


@pytest.mark.parametrize("part", ["trombone", "lead guitar", "original", "", ",", "bass 0", "none,bass"])
def test_a_name_that_is_no_part_is_refused(tmp_path, part):
    with patch("riffkit.separate_stems") as separate, pytest.raises(SystemExit) as exc:
        riffkit.run([str(song(tmp_path)), f"--my-part={part}"])
    assert "Parts: vocals, drums, bass, guitar, keys, other" in str(exc.value.code) and not separate.called


def test_every_model_riffkit_offers_is_listed():
    assert set(my_part.MODEL_TRACKS) == {*riffkit.SCNET_MODELS, *riffkit.DEMUCS_MODELS}


def test_a_model_riffkit_does_not_know_still_gives_a_project(tmp_path, capsys):
    run(song(tmp_path), "--no-lyrics", "--my-part", "guitar,bass", "--stem-model", "mdx", "--output", tmp_path / "out")
    assert muted(made(tmp_path / "out", model="mdx")) == ["Bass", "Original"]
    assert "there is no Guitar stem" in capsys.readouterr().out


def test_the_part_stays_muted_when_the_lyrics_are_added(tmp_path):
    song(tmp_path).with_suffix(".lrc").write_text("[00:01.00] a line\n", encoding="utf-8")
    run(tmp_path / "Song.mp3", "--my-part", "vocals", "--lyrics-from", "lrc", "--lyrics-offset", "0",
        "--no-word-times", "--output", tmp_path / "out")
    assert mutes(made(tmp_path / "out")) == {
        "Vocals": True, "Lyrics": False, "Drums": False, "Bass": False, "Other": False, "Original": True}


def test_not_with_concert_splitting(tmp_path, capsys):
    with pytest.raises(SystemExit) as exc:
        riffkit.run([str(song(tmp_path)), "--split-concert", "--my-part", "bass"])
    assert exc.value.code == 2 and "--my-part" in capsys.readouterr().err


# --- with --stems ---------------------------------------------------------------

def own_stems(folder: Path) -> Path:
    for name in ("Song - vocals", "Song - lead guitar", "Song - rhythm guitar", "Song - bass"):
        song(folder, f"{name}.wav")
    return folder


@pytest.mark.parametrize("option,expect", [
    ("guitar", ["Guitar", "Guitar 2"]), ("guitar 1", ["Guitar"]), ("guitar 2", ["Guitar 2"]), ("bass", ["Bass"])])
def test_with_stems(tmp_path, option, expect):
    folder = own_stems(tmp_path / "stems")
    assert run(song(tmp_path), "--no-lyrics", "--stems", folder, "--my-part", option) == (0, 0)
    assert muted(folder / "Song.RPP") == expect + ["Original"]


@pytest.mark.parametrize("option", ["drums", "guitar 3", "keys"])
def test_a_part_the_stems_lack_is_refused(tmp_path, option):
    folder = own_stems(tmp_path / "stems")
    with pytest.raises(SystemExit) as exc:
        run(song(tmp_path), "--no-lyrics", "--stems", folder, "--my-part", option)
    assert "Parts there: vocals, bass, guitar, guitar 2." in str(exc.value.code)
    assert not (folder / "Song.RPP").exists()


def test_a_missing_stems_folder_keeps_its_own_message(tmp_path):
    with pytest.raises(SystemExit) as exc:
        run(song(tmp_path), "--stems", tmp_path / "nope", "--my-part", "bass")
    assert "--stems folder not found" in str(exc.value.code)


# --- set once -------------------------------------------------------------------

@pytest.mark.parametrize("line,expect", [
    ("my_part: bass", ["Bass"]), ("my_part: bass, vocals", ["Vocals", "Bass"]), ("my_part: [drums, bass]", ["Drums", "Bass"]),
    ("my_part:", []), ("# nothing", []), ("other_setting: 1", []), ("my_part: none", [])])
def test_the_settings_file(tmp_path, _own_settings_file, line, expect):
    _own_settings_file.write_text(line + "\n", encoding="utf-8")
    run(song(tmp_path), "--no-lyrics", "--output", tmp_path / "out")
    assert muted(made(tmp_path / "out")) == expect + ["Original"]


@pytest.mark.parametrize("option,expect", [("drums", ["Drums"]), ("none", [])])
def test_the_option_wins_over_the_settings_file(tmp_path, _own_settings_file, option, expect):
    _own_settings_file.write_text("my_part: guitar\n", encoding="utf-8")  # which would stop the run
    run(song(tmp_path), "--no-lyrics", "--my-part", option, "--output", tmp_path / "out")
    assert muted(made(tmp_path / "out")) == expect + ["Original"]


@pytest.mark.parametrize("text", ["my_part: trombone", "my_part: [bass", "bass", "my_part: guitar"])
def test_a_wrong_setting_names_the_file(tmp_path, _own_settings_file, text):
    _own_settings_file.write_text(text, encoding="utf-8")
    with pytest.raises(SystemExit) as exc:
        run(song(tmp_path), "--output", tmp_path / "out")
    assert str(_own_settings_file) in str(exc.value.code)
    if text == "my_part: guitar":
        assert "--my-part none" in str(exc.value.code)


def test_the_example_settings_file_works():
    example = Path(riffkit.__file__).parent / "config.example.yaml"
    assert my_part.from_settings(example) == ["Bass"]


# --- several songs and the REAPER action --------------------------------------

def test_several_songs(tmp_path):
    a, b = song(tmp_path, "a.mp3"), song(tmp_path, "b.mp3")
    assert run(a, b, "--no-lyrics", "--my-part", "drums", "--output", tmp_path / "out") == (0, 2)
    assert [muted(made(tmp_path / "out", n)) for n in "ab"] == [["Drums", "Original"]] * 2


@pytest.mark.parametrize("setting,code", [("bass", 0), ("guitar", 1)])
def test_a_run_from_the_reaper_action_uses_the_settings_file(tmp_path, _own_settings_file, setting, code):
    _own_settings_file.write_text(f"my_part: {setting}\n", encoding="utf-8")
    job = tmp_path / "job"
    job.mkdir()
    (job / "request.txt").write_text(
        rb.join_fields(("output", tmp_path / "out")) + "\n" + rb.join_fields(("song", song(tmp_path))) + "\n",
        encoding="utf-8")
    with patch("riffkit.add_lyrics"):
        assert rb.run_job(job, lambda argv, progress: run(*argv, progress=progress)[0], redirect=False) == code
    lines = (job / "progress.txt").read_text(encoding="utf-8")
    if code:
        assert "error\t" in lines and "htdemucs_6s" in lines and "step" not in lines
    else:
        assert muted(made(tmp_path / "out")) == ["Bass", "Original"]
