import os
import re
from pathlib import Path

import pytest
from unittest.mock import patch

import reaper_project as rp


def _stems(tmp_path, names=("vocals", "drums", "bass", "other"), suffix=".wav"):
    stems_dir = tmp_path / "htdemucs_ft" / "song"
    stems_dir.mkdir(parents=True)
    for name in names:
        (stems_dir / f"{name}{suffix}").write_bytes(b"\0")
    return stems_dir


def test_match_stem_files_maps_demucs_names_to_tracks(tmp_path):
    stems_dir = _stems(tmp_path)
    found = rp.match_stem_files(stems_dir)
    assert {k: v.name for k, v in found.items()} == {
        "Vocals": "vocals.wav", "Drums": "drums.wav", "Bass": "bass.wav", "Other": "other.wav",
    }


def test_match_stem_files_ignores_non_audio_and_unknown(tmp_path):
    stems_dir = _stems(tmp_path, names=("vocals", "notes"))
    (stems_dir / "readme.txt").write_text("x")
    assert list(rp.match_stem_files(stems_dir)) == ["Vocals"]


def test_write_project_puts_each_stem_on_its_track(tmp_path):
    stems_dir = _stems(tmp_path)
    project = rp.write_reaper_project(stems_dir / "song.RPP", stems_dir, length_seconds=185.5)
    text = project.read_text()

    assert text.startswith("<REAPER_PROJECT")
    assert text.rstrip().endswith(">")
    names = re.findall(r'^\s*NAME "([^"]+)"$', text, re.M)
    assert names == ["Vocals", "vocals.wav", "Drums", "drums.wav", "Bass", "bass.wav", "Other", "other.wav"]
    assert text.count("<ITEM") == 4
    assert "LENGTH 185.500000" in text
    assert '<SOURCE WAVE\n        FILE "vocals.wav"' in text


def test_write_project_uses_paths_relative_to_the_project_file(tmp_path):
    stems_dir = _stems(tmp_path)
    original = tmp_path / "song.mp3"
    original.write_bytes(b"\0")
    project = rp.write_reaper_project(stems_dir / "song.RPP", stems_dir, original=original, length_seconds=10)
    text = project.read_text()
    assert 'FILE "../../song.mp3"' in text
    assert "<SOURCE MP3" in text


def test_write_project_falls_back_to_absolute_path_across_drives(tmp_path):
    stems_dir = _stems(tmp_path)
    original = tmp_path / "song.mp3"
    original.write_bytes(b"\0")
    # os.path.relpath raises ValueError on Windows when the paths are on different drives.
    with patch("reaper_project.os.path.relpath", side_effect=ValueError("path is on mount 'D:'")):
        project = rp.write_reaper_project(stems_dir / "song.RPP", stems_dir, original=original, length_seconds=10)
    text = project.read_text()
    absolute = Path(os.path.abspath(original)).as_posix()
    assert "\\" not in absolute
    assert f'FILE "{absolute}"' in text


def test_project_preserves_pitch_when_the_rate_changes(tmp_path):
    stems_dir = _stems(tmp_path)
    original = tmp_path / "song.mp3"
    original.write_bytes(b"\0")
    lyrics = [{"start": 1.0, "end": 2.0, "text": " la la"}]
    project = rp.write_reaper_project(stems_dir / "song.RPP", stems_dir, original=original,
                                      length_seconds=10, lyrics=lyrics)
    text = project.read_text()
    # Project: rate 1, preserve pitch on, Rate range 0.25-4 (as REAPER writes it).
    header = text.split("<TRACK", 1)[0]
    assert "\n  PLAYRATE 1 1 0.25 4\n" in header
    # Every audio item (4 stems + original) keeps its own preserve-pitch flag on.
    assert text.count("\n      PLAYRATE 1 1 0 -1 0 0.0025\n") == 5
    assert text.count("<SOURCE") == 5


def test_original_track_is_muted_and_last(tmp_path):
    stems_dir = _stems(tmp_path)
    original = tmp_path / "song.mp3"
    original.write_bytes(b"\0")
    project = rp.write_reaper_project(stems_dir / "song.RPP", stems_dir, original=original, length_seconds=10)
    tracks = project.read_text().split("<TRACK")[1:]
    assert len(tracks) == 5
    assert 'NAME "Original"' in tracks[-1]
    assert "MUTESOLO 1 0 0" in tracks[-1]
    assert all("MUTESOLO 0 0 0" in t for t in tracks[:-1])


def test_a_missing_stem_writes_no_empty_track(tmp_path):
    stems_dir = _stems(tmp_path, names=("vocals", "drums", "other"))
    project = rp.write_reaper_project(stems_dir / "song.RPP", stems_dir, length_seconds=10)
    names = re.findall(r'^\s{4}NAME "([^"]+)"', project.read_text(), flags=re.MULTILINE)
    assert names == ["Vocals", "Drums", "Other"]


def test_write_project_fails_with_no_stems(tmp_path):
    empty = tmp_path / "empty"
    empty.mkdir()
    with pytest.raises(FileNotFoundError):
        rp.write_reaper_project(empty / "song.RPP", empty, length_seconds=10)


def test_project_uses_time_timebase(tmp_path):
    # Time timebase: a tempo change moves only the grid, never the stems or lyrics.
    stems_dir = _stems(tmp_path)
    text = rp.write_reaper_project(stems_dir / "song.RPP", stems_dir, length_seconds=10).read_text()
    lines = [line.strip() for line in text.splitlines()]
    assert "TIMELOCKMODE 0" in lines
    assert "TIMELOCKMODE 1" not in lines


def test_blocks_are_balanced(tmp_path):
    stems_dir = _stems(tmp_path)
    original = tmp_path / "song.wav"
    original.write_bytes(b"\0")
    text = rp.write_reaper_project(stems_dir / "song.RPP", stems_dir, original=original, length_seconds=10).read_text()
    opens = sum(1 for line in text.splitlines() if line.lstrip().startswith("<"))
    closes = sum(1 for line in text.splitlines() if line.strip() == ">")
    assert opens == closes


def test_lyrics_go_on_the_second_track_as_text_items(tmp_path):
    stems_dir = _stems(tmp_path)
    lyrics = [
        {"start": 36.1, "end": 40.3, "text": " Purple haze all in my brain."},
        {"start": 41.0, "end": 41.0, "text": " Lately things"},
        {"start": 50.0, "end": 51.0, "text": "  "},
    ]
    original = tmp_path / "song.mp3"
    original.write_bytes(b"\0")
    text = rp.write_reaper_project(stems_dir / "song.RPP", stems_dir, original=original,
                                   length_seconds=10, lyrics=lyrics).read_text()
    names = re.findall(r'^    NAME "([^"]+)"', text, flags=re.M)
    assert names == ["Vocals", "Lyrics", "Drums", "Bass", "Other", "Original"]
    lyrics_track = text.split("<TRACK")[2]
    assert 'NAME "Lyrics"' in lyrics_track
    assert "|Purple haze all in my brain." in lyrics_track
    assert "POSITION 36.100" in lyrics_track and "LENGTH 4.200" in lyrics_track
    assert "LENGTH 0.100" in lyrics_track  # zero-length line still visible
    assert lyrics_track.count("<ITEM") == 2  # blank line skipped
    assert "<SOURCE" not in lyrics_track  # empty items, so REAPER shows the notes
    opens = sum(1 for line in text.splitlines() if line.lstrip().startswith("<"))
    closes = sum(1 for line in text.splitlines() if line.strip() == ">")
    assert opens == closes


def test_no_lyrics_means_no_lyrics_track(tmp_path):
    stems_dir = _stems(tmp_path)
    text = rp.write_reaper_project(stems_dir / "song.RPP", stems_dir, length_seconds=10).read_text()
    assert "Lyrics" not in text


def test_load_lyrics_reads_segments(tmp_path):
    path = tmp_path / "t.json"
    path.write_text('{"segments": [{"start": 1, "end": 2, "text": "hi"}]}')
    assert rp.load_lyrics(path) == [{"start": 1, "end": 2, "text": "hi"}]


def test_opus_original_is_converted_to_wav_beside_the_project(tmp_path):
    stems_dir = _stems(tmp_path)
    original = tmp_path / "song.opus"
    original.write_bytes(b"\0")

    def fake_ffmpeg(cmd, **kwargs):
        Path(cmd[-1]).write_bytes(b"\0")

    with patch("reaper_project.subprocess.run", side_effect=fake_ffmpeg) as run:
        text = rp.write_reaper_project(stems_dir / "song.RPP", stems_dir, original=original,
                                       length_seconds=10).read_text()
    assert run.call_args[0][0][-1] == str(stems_dir / "original.wav")
    original_track = text.rsplit("<TRACK", 1)[1]
    assert 'FILE "original.wav"' in original_track
    assert "<SOURCE WAVE" in original_track
    assert ".opus" not in text
    assert rp.match_stem_files(stems_dir).keys() == {"Vocals", "Drums", "Bass", "Other"}


def test_wav_original_is_used_in_place(tmp_path):
    stems_dir = _stems(tmp_path)
    original = tmp_path / "song.wav"
    original.write_bytes(b"\0")
    with patch("reaper_project.subprocess.run") as run:
        rp.write_reaper_project(stems_dir / "song.RPP", stems_dir, original=original, length_seconds=10)
    run.assert_not_called()
    assert not (stems_dir / "original.wav").exists()


# ---------------------------------------------------------------------------
# Stems from other models and services: Guitar and Keys, names, skips
# ---------------------------------------------------------------------------

def _names(project):
    return re.findall(r'^\s{4}NAME "([^"]+)"', Path(project).read_text(), flags=re.MULTILINE)


def _tracks(stems_dir):
    return {k: v.name for k, v in rp.match_stem_files(stems_dir).items()}


def test_six_stem_folder_gets_guitar_and_keys_tracks(tmp_path):
    # htdemucs_6s output: guitar and piano used to collapse onto Other.
    stems_dir = _stems(tmp_path, names=("vocals", "drums", "bass", "guitar", "piano", "other"))
    assert _tracks(stems_dir) == {
        "Vocals": "vocals.wav", "Drums": "drums.wav", "Bass": "bass.wav",
        "Guitar": "guitar.wav", "Keys": "piano.wav", "Other": "other.wav",
    }
    original = tmp_path / "song.wav"
    original.write_bytes(b"\0")
    project = rp.write_reaper_project(stems_dir / "song.RPP", stems_dir, original=original,
                                      length_seconds=10, lyrics=[{"start": 1, "end": 2, "text": "la"}])
    assert _names(project) == ["Vocals", "Lyrics", "Drums", "Bass", "Guitar", "Keys", "Other", "Original"]
    assert project.read_text().count("<ITEM") == 6 + 1 + 1  # six stems, one lyric, the original


def test_four_stem_project_is_unchanged(tmp_path):
    stems_dir = _stems(tmp_path)
    project = rp.write_reaper_project(stems_dir / "song.RPP", stems_dir, length_seconds=10)
    assert _names(project) == ["Vocals", "Drums", "Bass", "Other"]
    assert "Guitar" not in project.read_text() and "Keys" not in project.read_text()


def test_moises_style_names(tmp_path):
    stems_dir = _stems(tmp_path, names=(
        "Purple Haze - vocals", "Purple Haze - drums", "Purple Haze - bass",
        "Purple Haze - guitar", "Purple Haze - keys", "Purple Haze - other"))
    assert list(_tracks(stems_dir)) == ["Vocals", "Drums", "Bass", "Guitar", "Keys", "Other"]
    assert _tracks(stems_dir)["Guitar"] == "Purple Haze - guitar.wav"


def test_lalal_style_names(tmp_path):
    stems_dir = _stems(tmp_path, suffix=".mp3", names=(
        "song_vocals", "song_drum", "song_bass", "song_electric_guitar",
        "song_acoustic_guitar", "song_piano", "song_synthesizer", "song_instrumental"))
    tracks = _tracks(stems_dir)
    assert list(tracks) == ["Vocals", "Drums", "Bass", "Guitar", "Guitar 2", "Keys", "Keys 2"]
    assert list(tracks.values()) == [
        "song_vocals.mp3", "song_drum.mp3", "song_bass.mp3", "song_acoustic_guitar.mp3",
        "song_electric_guitar.mp3", "song_piano.mp3", "song_synthesizer.mp3",
    ]


@pytest.mark.parametrize("name", [
    "no_vocals", "song_no_vocals", "instrumental", "Song - Instrumental", "accompaniment",
    "song_accompaniment", "backing", "Song - Backing Track", "backing_vocals", "without vocals",
    "minus_vocals", "karaoke",
])
def test_mixes_without_vocals_never_land_on_vocals(tmp_path, name):
    stems_dir = _stems(tmp_path, names=("drums", name))
    tracks, skipped = rp.classify_stem_files(stems_dir)
    assert list(tracks) == ["Drums"]
    assert [p.name for p, _ in skipped] == [f"{name}.wav"]


def test_skipped_files_say_why(tmp_path):
    stems_dir = _stems(tmp_path, names=("vocals", "no_vocals", "instrumental", "original", "mix"))
    _, skipped = rp.classify_stem_files(stems_dir)
    why = {p.name: reason for p, reason in skipped}
    assert why["no_vocals.wav"] == "the mix without vocals"
    assert "instrumental" in why["instrumental.wav"]
    assert "Original track" in why["original.wav"]
    assert why["mix.wav"].startswith("no stem name")


def test_words_in_the_song_title_dont_decide_the_track(tmp_path):
    stems_dir = _stems(tmp_path, names=(
        "Bass Player Blues - vocals", "Original Sin - drums", "Instrumental Man - guitar"))
    assert _tracks(stems_dir) == {
        "Vocals": "Bass Player Blues - vocals.wav", "Drums": "Original Sin - drums.wav",
        "Guitar": "Instrumental Man - guitar.wav",
    }


def test_bass_guitar_stays_bass_and_words_match_whole(tmp_path):
    stems_dir = _stems(tmp_path, names=("song_bass_guitar", "vocalsandmore", "drumstick", "gtr"))
    tracks, skipped = rp.classify_stem_files(stems_dir)
    assert {k: v.name for k, v in tracks.items()} == {"Bass": "song_bass_guitar.wav", "Guitar": "gtr.wav"}
    assert sorted(p.name for p, _ in skipped) == ["drumstick.wav", "vocalsandmore.wav"]


def test_two_guitar_files_each_get_a_track(tmp_path):
    stems_dir = _stems(tmp_path, names=("vocals", "rhythm guitar", "lead guitar", "bass"))
    assert _tracks(stems_dir) == {
        "Vocals": "vocals.wav", "Bass": "bass.wav",
        "Guitar": "lead guitar.wav", "Guitar 2": "rhythm guitar.wav",
    }
    project = rp.write_reaper_project(stems_dir / "song.RPP", stems_dir, length_seconds=10)
    assert _names(project) == ["Vocals", "Bass", "Guitar", "Guitar 2"]
    guitars = project.read_text().split("<TRACK")[3:5]
    assert 'FILE "lead guitar.wav"' in guitars[0] and 'FILE "rhythm guitar.wav"' in guitars[1]


def test_lyrics_go_after_the_last_vocals_track(tmp_path):
    stems_dir = _stems(tmp_path, names=("lead vocals", "vocals", "drums"))
    project = rp.write_reaper_project(stems_dir / "song.RPP", stems_dir, length_seconds=10,
                                      lyrics=[{"start": 1, "end": 2, "text": "la"}])
    assert _names(project) == ["Vocals", "Vocals 2", "Lyrics", "Drums"]


def test_import_stems_lua_uses_the_same_words():
    """stem-separation/import_stems.lua keeps its own copy of the word lists."""
    lua = (Path(__file__).resolve().parent.parent / "stem-separation" / "import_stems.lua").read_text()
    for track, keywords in rp.STEM_TRACKS:
        m = re.search(r'\{ track = "' + track + r'",\s*keywords = \{([^}]*)\} \}', lua)
        assert m, f"no {track} entry in import_stems.lua"
        assert re.findall(r'"([^"]+)"', m.group(1)) == list(keywords)
    order = re.findall(r'\{ track = "(\w+)"', lua)
    assert order == [t for t, _ in rp.STEM_TRACKS]
    for word in rp.NOT_A_STEM:
        assert re.search(rf"^\s+{word} = ", lua, re.MULTILINE), f"{word} missing from NOT_A_STEM in the Lua"


@pytest.mark.parametrize("name, quoted", [
    ("plain.wav", '"plain.wav"'), ("it's.wav", '"it\'s.wav"'), ('say "hi".wav', "'say \"hi\".wav'"),
    ('it\'s "hi".wav', '`it\'s "hi".wav`')])
def test_media_paths_with_quotes_stay_exact(name, quoted):
    assert rp._quote_path(name) == quoted
