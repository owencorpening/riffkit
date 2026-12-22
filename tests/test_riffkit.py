import json
import re
import shutil
import subprocess
from pathlib import Path
from unittest.mock import patch, MagicMock

import pytest

import riffkit
import library_tools

FIXTURES_DIR = Path(__file__).parent / "fixtures"
STOCKHOLM_AUDIO = FIXTURES_DIR / "audio" / "stockholm_excerpt.mp3"
STOCKHOLM_LYRICS = FIXTURES_DIR / "lyrics" / "stockholm_excerpt.txt"
STOCKHOLM_LYRICS_WITH_CHATTER = FIXTURES_DIR / "lyrics" / "stockholm_excerpt_with_chatter.txt"
STOCKHOLM_SPLIT_DIR = FIXTURES_DIR / "stockholm_split"


# ---------------------------------------------------------------------------
# separate_stems
# ---------------------------------------------------------------------------

def test_separate_stems_returns_correct_path(tmp_path):
    stems_dir = tmp_path / riffkit.STEM_MODEL / "mysong"
    stems_dir.mkdir(parents=True)
    (stems_dir / "vocals.wav").touch()

    audio = tmp_path / "mysong.mp3"
    audio.touch()

    with patch("riffkit.subprocess.run") as mock_run:
        mock_run.return_value = MagicMock(returncode=0)
        result = riffkit.separate_stems(audio, tmp_path)

    assert result == stems_dir


def test_separate_stems_raises_on_demucs_failure(tmp_path):
    audio = tmp_path / "song.mp3"
    audio.touch()

    with patch("riffkit.subprocess.run") as mock_run:
        mock_run.return_value = MagicMock(returncode=1)
        with pytest.raises(RuntimeError, match="Demucs failed"):
            riffkit.separate_stems(audio, tmp_path, model="htdemucs_ft")


def test_separate_stems_raises_when_output_missing(tmp_path):
    audio = tmp_path / "song.mp3"
    audio.touch()

    with patch("riffkit.subprocess.run") as mock_run:
        mock_run.return_value = MagicMock(returncode=0)
        # scnet-large/song/ is never created
        with pytest.raises(FileNotFoundError):
            riffkit.separate_stems(audio, tmp_path)


def test_separate_stems_passes_correct_args(tmp_path):
    stems_dir = tmp_path / "htdemucs_ft" / "song"
    stems_dir.mkdir(parents=True)

    audio = tmp_path / "song.flac"
    audio.touch()

    with patch("riffkit.subprocess.run") as mock_run:
        mock_run.return_value = MagicMock(returncode=0)
        riffkit.separate_stems(audio, tmp_path, model="htdemucs_ft")

    call_args = mock_run.call_args[0][0]
    assert "-m" in call_args
    assert "demucs" in call_args
    assert "--mp3" not in call_args          # stems are WAV now
    assert call_args[call_args.index("-n") + 1] == "htdemucs_ft"
    assert "--out" in call_args
    assert str(tmp_path) in call_args


def test_separate_stems_honours_model_choice(tmp_path):
    stems_dir = tmp_path / "htdemucs_6s" / "song"
    stems_dir.mkdir(parents=True)
    audio = tmp_path / "song.flac"
    audio.touch()

    with patch("riffkit.subprocess.run") as mock_run:
        mock_run.return_value = MagicMock(returncode=0)
        result = riffkit.separate_stems(audio, tmp_path, model="htdemucs_6s")

    call_args = mock_run.call_args[0][0]
    assert call_args[call_args.index("-n") + 1] == "htdemucs_6s"
    assert result == stems_dir
    assert str(audio) in call_args


# ---------------------------------------------------------------------------
# copy_template
# ---------------------------------------------------------------------------

def test_copy_template_copies_rpp(tmp_path):
    stems_dir = tmp_path / "htdemucs" / "song"
    stems_dir.mkdir(parents=True)

    fake_template = tmp_path / "stem_template.RPP"
    fake_template.write_text("<REAPER_PROJECT />")

    with patch.object(riffkit, "TEMPLATE_RPP", fake_template):
        dest = riffkit.copy_template(stems_dir)

    assert dest == tmp_path / "htdemucs" / "stem_template.RPP"
    assert dest.exists()
    assert dest.read_text() == "<REAPER_PROJECT />"


def test_copy_template_raises_when_template_missing(tmp_path):
    stems_dir = tmp_path / "stems"
    stems_dir.mkdir()

    missing = tmp_path / "nonexistent.RPP"

    with patch.object(riffkit, "TEMPLATE_RPP", missing):
        with pytest.raises(FileNotFoundError, match="Template not found"):
            riffkit.copy_template(stems_dir)


# ---------------------------------------------------------------------------
# concert splitting
# ---------------------------------------------------------------------------

def test_build_song_segments_from_silences():
    segments = riffkit.build_song_segments(
        300.0,
        [(55.0, 70.0), (150.0, 168.0), (240.0, 252.0)],
    )

    assert segments == [
        (0.0, 55.0),
        (70.0, 150.0),
        (168.0, 240.0),
        (252.0, 300.0),
    ]


def test_parse_song_titles_from_sidecar(tmp_path):
    song_list = tmp_path / "concert.txt"
    song_list.write_text(
        "Jimi Hendrix - Live\n"
        "Date: September 03, 1970\n"
        "\n"
        "Songs:\n"
        "Stone Free\n"
        "Foxy Lady\n"
        "1. Hey Baby\n"
        "02) All Along The Watchtower\n",
        encoding="utf-8",
    )

    assert riffkit.parse_song_titles(song_list) == [
        "Stone Free",
        "Foxy Lady",
        "Hey Baby",
        "All Along The Watchtower",
    ]


def test_parse_song_titles_from_leading_block(tmp_path):
    song_list = tmp_path / "concert.txt"
    song_list.write_text(
        "Fire\n"
        "Spanish Castle Magic\n"
        "Machine Gun\n"
        "\n"
        "Jimi Hendrix - Live in Stockholm (1970)\n"
        "Date: April 26, 1970.\n",
        encoding="utf-8",
    )

    assert riffkit.parse_song_titles(song_list) == [
        "Fire",
        "Spanish Castle Magic",
        "Machine Gun",
    ]


def test_parse_song_cues_from_timestamped_sidecar(tmp_path):
    assert riffkit.parse_song_cues(STOCKHOLM_LYRICS) == [
        (0.0, "Introduction"),
        (70.0, "Fire Part 1"),
        (212.0, "Drum Solo"),
        (422.0, "Fire Part 2"),
        (536.0, "Spanish Castle Magic"),
    ]


def test_parse_song_cues_ignores_noncue_chatter(tmp_path):
    song_list = tmp_path / "concert.txt"
    song_list.write_text(
        "Timestamps\n"
        "0:00 Introduction\n"
        "yay\n"
        "1:10 Fire Part 1\n"
        "purple haze\n"
        "3:32 Drum Solo\n"
        "\n"
        "Artist: Jimi Hendrix\n"
        "Location: Live in Sacramento\n",
        encoding="utf-8",
    )

    assert riffkit.parse_song_cues(song_list) == [
        (0.0, "Introduction"),
        (70.0, "Fire Part 1"),
        (212.0, "Drum Solo"),
    ]


def test_parse_song_cues_ignores_chatter_fixture():
    assert riffkit.parse_song_cues(STOCKHOLM_LYRICS_WITH_CHATTER) == [
        (0.0, "Introduction"),
        (70.0, "Fire Part 1"),
        (212.0, "Drum Solo"),
        (422.0, "Fire Part 2"),
        (536.0, "Spanish Castle Magic"),
    ]


def test_sanitize_filename_replaces_bad_chars():
    assert riffkit.sanitize_filename("A/B:C*D?E\"F<G>H|I") == "A_B_C_D_E_F_G_H_I"


def test_main_split_concert_invokes_splitter(tmp_path):
    audio = tmp_path / "concert.mp3"
    audio.touch()

    out_dir = tmp_path / "out"

    with patch("sys.argv", ["riffkit.py", str(audio), "--output", str(out_dir), "--split-concert"]), \
         patch.object(riffkit, "split_concert_into_songs") as mock_split:
        riffkit.main()

    mock_split.assert_called_once()
    called_audio, called_output = mock_split.call_args.args[:2]
    assert called_audio == audio.resolve()
    assert called_output == out_dir.resolve()


@pytest.mark.parametrize("extra, sidecar, splitter, detects", [
    ([], None, "split_concert_into_songs", True),
    ([], "Stone Free\nFoxy Lady\n", "split_concert_into_songs", True),
    ([], "00:00 Intro\n00:45 Stone Free\n", "split_concert_into_songs", False),
    (["--setlist-mode"], None, "split_concert_by_setlist", True),
    (["--boundaries", "b.txt"], None, "split_concert_by_boundaries", False),
])
def test_split_concert_says_it_is_beta(tmp_path, capsys, extra, sidecar, splitter, detects):
    audio = tmp_path / "concert.mp3"
    audio.touch()
    if sidecar:
        (tmp_path / "concert.txt").write_text(sidecar, encoding="utf-8")
    argv = ["riffkit.py", str(audio), "--output", str(tmp_path / "out"), "--split-concert", *extra]

    with patch("sys.argv", argv), patch.object(riffkit, splitter) as mock_split:
        riffkit.main()

    mock_split.assert_called_once()
    out = capsys.readouterr().out
    assert riffkit.SPLIT_BETA_NOTICE in out
    # The missed-edges warning is only for modes that detect the edges.
    assert (riffkit.SPLIT_EDGES_NOTICE in out) == detects


def test_split_concert_is_beta_in_help(capsys):
    with patch("sys.argv", ["riffkit.py", "--help"]), pytest.raises(SystemExit):
        riffkit.main()
    help_text = " ".join(capsys.readouterr().out.split())
    assert "(beta) Split a long concert recording" in help_text
    assert "without a pause can get song starts and ends wrong" in help_text


@pytest.mark.parametrize("titles, warns", [(["One", "Two"], False), (["One", "Two", "Three"], True), ([], False)])
def test_pause_split_warns_when_pieces_and_titles_differ(tmp_path, capsys, titles, warns):
    audio = tmp_path / "concert.mp3"
    audio.touch()
    with patch("riffkit.probe_duration", return_value=400.0), \
            patch("riffkit.detect_silence_intervals", return_value=[(190.0, 200.0)]), \
            patch("riffkit.export_segment"):
        riffkit.split_concert_into_songs(audio, tmp_path, song_titles=titles)
    out = capsys.readouterr().out
    assert ("found 2 pieces but the song list has 3 titles" in out) == warns
    assert ("WARNING" in out) == warns


def test_split_concert_into_songs_writes_manifest(tmp_path):
    audio = tmp_path / "concert.mp3"
    audio.touch()
    out_dir = tmp_path / "out"

    with patch.object(riffkit, "probe_duration", return_value=300.0), \
         patch.object(riffkit, "detect_silence_intervals", return_value=[(55.0, 70.0), (150.0, 168.0)]), \
         patch.object(riffkit, "export_segment") as mock_export:
        split_dir = riffkit.split_concert_into_songs(audio, out_dir)

    assert split_dir == out_dir / "concert_songs"
    manifest = json.loads((split_dir / "segments.json").read_text())
    assert manifest == [
        {"index": 1, "file": "01 - song_01.mp3", "title": "song_01", "start_seconds": 0.0, "end_seconds": 55.0},
        {"index": 2, "file": "02 - song_02.mp3", "title": "song_02", "start_seconds": 70.0, "end_seconds": 150.0},
        {"index": 3, "file": "03 - song_03.mp3", "title": "song_03", "start_seconds": 168.0, "end_seconds": 300.0},
    ]
    assert mock_export.call_count == 3


def test_split_concert_into_songs_uses_titles(tmp_path):
    audio = tmp_path / "concert.mp3"
    audio.touch()
    out_dir = tmp_path / "out"
    titles = ["Stone Free", "Foxy Lady", "Hey Baby"]

    with patch.object(riffkit, "probe_duration", return_value=300.0), \
         patch.object(riffkit, "detect_silence_intervals", return_value=[(55.0, 70.0), (150.0, 168.0)]), \
         patch.object(riffkit, "export_segment"):
        split_dir = riffkit.split_concert_into_songs(audio, out_dir, song_titles=titles)

    manifest = json.loads((split_dir / "segments.json").read_text())
    assert manifest[0]["file"] == "01 - Stone Free.mp3"
    assert manifest[0]["title"] == "Stone Free"
    assert manifest[2]["file"] == "03 - Hey Baby.mp3"


def test_split_concert_into_songs_uses_timestamp_cues(tmp_path):
    audio = tmp_path / "concert.mp3"
    audio.touch()
    out_dir = tmp_path / "out"
    cues = [(12.0, "Intro"), (55.0, "Stone Free"), (150.0, "Foxy Lady")]

    with patch.object(riffkit, "probe_duration", return_value=300.0), \
         patch.object(riffkit, "export_segment") as mock_export:
        split_dir = riffkit.split_concert_into_songs(audio, out_dir, song_cues=cues)

    assert split_dir == out_dir / "concert_songs"
    manifest = json.loads((split_dir / "segments.json").read_text())
    assert manifest == [
        {"index": 1, "file": "01 - Intro.mp3", "title": "Intro", "start_seconds": 12.0, "end_seconds": 55.0},
        {"index": 2, "file": "02 - Stone Free.mp3", "title": "Stone Free", "start_seconds": 55.0, "end_seconds": 150.0},
        {"index": 3, "file": "03 - Foxy Lady.mp3", "title": "Foxy Lady", "start_seconds": 150.0, "end_seconds": 300.0},
    ]
    assert mock_export.call_count == 3


def test_build_song_segments_from_cues_dedupes_and_skips_out_of_range():
    segments = riffkit.build_song_segments_from_cues(
        120.0,
        [
            (55.0, "Stone Free"),
            (5.0, "Intro"),
            (55.0, "yay"),
            (-10.0, "bad"),
            (180.0, "too late"),
            (100.0, "Foxy Lady"),
        ],
    )

    assert segments == [
        (5.0, 55.0, "Intro"),
        (55.0, 100.0, "Stone Free"),
        (100.0, 120.0, "Foxy Lady"),
    ]


def test_main_split_concert_prefers_timestamp_cues(tmp_path):
    audio = tmp_path / "concert.mp3"
    audio.touch()
    song_list = tmp_path / "concert.txt"
    song_list.write_text("00:00 Intro\n00:45 Stone Free\n", encoding="utf-8")

    out_dir = tmp_path / "out"

    with patch("sys.argv", ["riffkit.py", str(audio), "--output", str(out_dir), "--split-concert"]), \
         patch.object(riffkit, "split_concert_into_songs") as mock_split:
        riffkit.main()

    mock_split.assert_called_once()
    kwargs = mock_split.call_args.kwargs
    assert kwargs["song_cues"] == [(0.0, "Intro"), (45.0, "Stone Free")]
    assert kwargs["song_titles"] == []


def test_stockholm_fixture_pair_is_parseable():
    if shutil.which("ffprobe") is None:
        pytest.skip("ffprobe is required for the Stockholm fixture smoke test")
    if not STOCKHOLM_AUDIO.exists():
        pytest.skip(f"local fixture missing: {STOCKHOLM_AUDIO} (audio is not in the repo)")

    cues = riffkit.parse_song_cues(STOCKHOLM_LYRICS)
    duration = riffkit.probe_duration(STOCKHOLM_AUDIO)

    assert len(cues) == 5
    assert duration > 590.0
    assert cues[0] == (0.0, "Introduction")
    assert cues[-1] == (536.0, "Spanish Castle Magic")


def test_stockholm_split_fixture_matches_manifest():
    manifest = json.loads((STOCKHOLM_SPLIT_DIR / "segments.json").read_text())

    assert manifest[:3] == [
        {
            "index": 1,
            "file": "01 - Introduction.mp3",
            "title": "Introduction",
            "start_seconds": 0.0,
            "end_seconds": 70.0,
        },
        {
            "index": 2,
            "file": "02 - Fire Part 1.mp3",
            "title": "Fire Part 1",
            "start_seconds": 70.0,
            "end_seconds": 212.0,
        },
        {
            "index": 3,
            "file": "03 - Drum Solo.mp3",
            "title": "Drum Solo",
            "start_seconds": 212.0,
            "end_seconds": 422.0,
        },
    ]

    # The split MP3s are local-only (*.mp3 is gitignored); the manifest check
    # above still runs everywhere.
    first = STOCKHOLM_SPLIT_DIR / manifest[0]["file"]
    if not first.exists():
        pytest.skip(f"local fixture missing: {first} (audio is not in the repo)")

    for entry in manifest[:3]:
        assert (STOCKHOLM_SPLIT_DIR / entry["file"]).is_file()
        assert (STOCKHOLM_SPLIT_DIR / entry["file"]).stat().st_size > 0


# ---------------------------------------------------------------------------
# library layout
# ---------------------------------------------------------------------------

def test_build_concert_folder_name_is_sortable():
    name = library_tools.build_concert_folder_name(
        "Jimi Hendrix",
        "Live in Stockholm (1970)",
        "1970-04-26",
    )

    assert name == "1970-04-26 - Jimi Hendrix - Live in Stockholm (1970)"


def test_build_provenance_record_hashes_source_files(tmp_path):
    audio = tmp_path / "concert.mp3"
    text = tmp_path / "concert.txt"
    segments = tmp_path / "segments.json"
    audio.write_bytes(b"audio-bytes")
    text.write_text("00:00 Intro\n", encoding="utf-8")
    segments.write_text("[]", encoding="utf-8")

    record = library_tools.build_provenance_record(
        artist="Jimi Hendrix",
        concert_title="Live in Stockholm (1970)",
        concert_date="1970-04-26",
        source_title="Jimi Hendrix - Live in Stockholm (1970) - Full Album",
        source_url="https://www.youtube.com/watch?v=example",
        source_audio=audio,
        source_text=text,
        source_segments=segments,
    )

    assert record["schema"] == "riffkit.library.provenance.v1"
    assert record["folder_name"] == "1970-04-26 - Jimi Hendrix - Live in Stockholm (1970)"
    assert record["source"]["url"] == "https://www.youtube.com/watch?v=example"
    assert record["assets"]["audio"]["file"] == "concert.mp3"
    assert len(record["assets"]["audio"]["sha256"]) == 64


def test_import_split_concert_to_library_creates_song_folders(tmp_path):
    split_dir = tmp_path / "split"
    split_dir.mkdir()
    (split_dir / "segments.json").write_text(
        json.dumps([
            {"index": 1, "file": "01 - Intro.mp3", "title": "Intro", "start_seconds": 0.0, "end_seconds": 45.0},
            {"index": 2, "file": "02 - Song Two.mp3", "title": "Song Two", "start_seconds": 45.0, "end_seconds": 90.0},
        ]),
        encoding="utf-8",
    )
    (split_dir / "01 - Intro.mp3").write_bytes(b"one")
    (split_dir / "02 - Song Two.mp3").write_bytes(b"two")

    source_text = tmp_path / "source.txt"
    source_text.write_text("00:00 Intro\n00:45 Song Two\n", encoding="utf-8")

    library_root = tmp_path / "music"
    concert_dir = library_tools.import_split_concert_to_library(
        split_dir=split_dir,
        library_root=library_root,
        artist="Test Artist",
        concert_title="Test Concert",
        concert_date="2026-06-21",
        source_title="Test Artist - Test Concert",
        source_url="https://www.youtube.com/watch?v=test",
        source_text=source_text,
    )

    assert concert_dir == library_root / "concerts" / "2026-06-21 - Test Artist - Test Concert"
    assert (concert_dir / "provenance.json").exists()
    assert (concert_dir / "source" / "segments.json").exists()
    assert (concert_dir / "source" / "source.txt").exists()
    assert (concert_dir / "songs" / "01 - Intro" / "audio.mp3").read_bytes() == b"one"
    assert (concert_dir / "songs" / "02 - Song Two" / "audio.mp3").read_bytes() == b"two"


# ---------------------------------------------------------------------------
# main (integration-level argument handling)
# ---------------------------------------------------------------------------

def test_main_exits_on_missing_audio(tmp_path, capsys):
    with pytest.raises(SystemExit) as exc:
        with patch("sys.argv", ["riffkit.py", str(tmp_path / "ghost.mp3")]):
            riffkit.main()
    assert exc.value.code == 1


def test_main_runs_full_flow(tmp_path):
    audio = tmp_path / "song.mp3"
    audio.touch()

    stems_dir = tmp_path / "out" / riffkit.STEM_MODEL / "song"
    stems_dir.mkdir(parents=True)
    for name in ("vocals", "drums", "bass", "other"):
        (stems_dir / f"{name}.wav").touch()

    with patch("sys.argv", ["riffkit.py", str(audio), "--output", str(tmp_path / "out"), "--no-lyrics"]), \
         patch("riffkit.subprocess.run", return_value=MagicMock(returncode=0)), \
         patch("reaper_project.media_duration", return_value=180.0):
        riffkit.main()

    project = stems_dir / "song.RPP"
    assert project.exists()
    text = project.read_text()
    assert text.count("<TRACK") == 5
    assert 'NAME "Original"' in text


def test_main_puts_transcribed_lyrics_on_a_lyrics_track(tmp_path):
    audio = tmp_path / "song.mp3"
    audio.touch()
    stems_dir = tmp_path / "out" / riffkit.STEM_MODEL / "song"
    stems_dir.mkdir(parents=True)
    for name in ("vocals", "drums", "bass", "other"):
        (stems_dir / f"{name}.wav").touch()

    def fake_transcribe(vocals, output, model="medium"):
        assert vocals.name == "vocals.wav"
        Path(output).write_text('{"segments": [{"start": 12.5, "end": 15.0, "text": " Hey Joe"}]}')
        return True

    with patch("sys.argv", ["riffkit.py", str(audio), "--output", str(tmp_path / "out")]), \
         patch("riffkit.subprocess.run", return_value=MagicMock(returncode=0)), \
         patch("riffkit.transcribe_vocals", side_effect=fake_transcribe), \
         patch("reaper_project.media_duration", return_value=180.0):
        riffkit.main()

    text = (stems_dir / "song.RPP").read_text()
    assert text.count("<TRACK") == 6
    lyrics_track = text.split("<TRACK")[2]  # second track, right after Vocals
    assert 'NAME "Lyrics"' in lyrics_track and "|Hey Joe" in lyrics_track


def test_transcribe_vocals_runs_medium_single_pass(tmp_path):
    out = tmp_path / "lyrics.json"

    def fake_run(cmd, **kwargs):
        out.write_text("{}")
        return MagicMock(returncode=0)

    with patch("riffkit.subprocess.run", side_effect=fake_run) as run:
        assert riffkit.transcribe_vocals(tmp_path / "vocals.wav", out)
    cmd = run.call_args[0][0]
    assert cmd[cmd.index("--base-model") + 1] == "medium"
    assert "--no-escalation" in cmd


# ---------------------------------------------------------------------------
# --stems: build the project from stems the user already has
# ---------------------------------------------------------------------------

def _stem_folder(path, names):
    path.mkdir(parents=True)
    for name in names:
        (path / name).write_bytes(b"\0")
    return path


def test_stems_skips_separation_and_builds_the_project_in_the_folder(tmp_path, capsys):
    audio = tmp_path / "Purple Haze.mp3"
    audio.touch()
    stems = _stem_folder(tmp_path / "moises", [
        "Purple Haze - vocals.wav", "Purple Haze - drums.wav", "Purple Haze - bass.wav",
        "Purple Haze - guitar.wav", "Purple Haze - other.wav", "Purple Haze - instrumental.wav"])
    before = sorted(p.name for p in stems.iterdir())
    out = tmp_path / "out"

    with patch("sys.argv", ["riffkit.py", str(audio), "--stems", str(stems), "--output", str(out),
                            "--no-lyrics"]), \
         patch("riffkit.separate_stems") as separate, \
         patch("reaper_project.media_duration", return_value=180.0):
        riffkit.main()

    separate.assert_not_called()
    project = stems / "Purple Haze.RPP"
    assert sorted(p.name for p in stems.iterdir()) == sorted(before + ["Purple Haze.RPP"])
    assert not out.exists()  # --output isn't used with --stems
    names = re.findall(r'^\s{4}NAME "([^"]+)"', project.read_text(), flags=re.MULTILINE)
    assert names == ["Vocals", "Drums", "Bass", "Guitar", "Other", "Original"]
    printed = capsys.readouterr().out
    assert "Purple Haze - guitar.wav  ->  Guitar" in printed
    assert "skipped Purple Haze - instrumental.wav: an instrumental" in printed


def test_stems_puts_lyrics_files_beside_the_stems(tmp_path):
    audio = tmp_path / "song.mp3"
    audio.touch()
    stems = _stem_folder(tmp_path / "stems", ["song_vocals.mp3", "song_drums.mp3"])

    def fake_transcribe(vocals, output, model="medium"):
        assert vocals.name == "song_vocals.mp3"
        Path(output).write_text('{"segments": [{"start": 1.0, "end": 2.0, "text": "Hey"}]}')
        return True

    with patch("sys.argv", ["riffkit.py", str(audio), "--stems", str(stems), "--lyrics-from", "hear"]), \
         patch("riffkit.separate_stems") as separate, \
         patch("riffkit.transcribe_vocals", side_effect=fake_transcribe), \
         patch("reaper_project.media_duration", return_value=10.0):
        riffkit.main()

    separate.assert_not_called()
    assert sorted(p.name for p in stems.iterdir()) == ["lyrics.json", "song.RPP", "song_drums.mp3", "song_vocals.mp3"]
    assert 'NAME "Lyrics"' in (stems / "song.RPP").read_text()


@pytest.mark.parametrize("setup, message", [
    ("missing", "--stems folder not found"),
    ("empty", "no audio files in"),
    ("unnamed", "none of the audio files"),
])
def test_stems_errors_clearly(tmp_path, setup, message):
    audio = tmp_path / "song.mp3"
    audio.touch()
    stems = tmp_path / "stems"
    if setup == "empty":
        _stem_folder(stems, ["notes.txt"])
    elif setup == "unnamed":
        _stem_folder(stems, ["mix.wav", "no_vocals.wav"])
    with patch("sys.argv", ["riffkit.py", str(audio), "--stems", str(stems)]), \
         patch("riffkit.separate_stems") as separate, \
         pytest.raises(SystemExit) as exc:
        riffkit.main()
    assert message in str(exc.value.code)
    separate.assert_not_called()
    if setup != "missing":  # nothing was written into the folder
        expected = ["notes.txt"] if setup == "empty" else ["mix.wav", "no_vocals.wav"]
        assert sorted(p.name for p in stems.iterdir()) == expected


@pytest.mark.parametrize("extra", [["--split-concert"], ["--setlist-mode"], ["--boundaries", "b.txt"]])
def test_stems_cannot_be_combined_with_concert_splitting(tmp_path, capsys, extra):
    audio = tmp_path / "concert.mp3"
    audio.touch()
    stems = _stem_folder(tmp_path / "stems", ["vocals.wav"])
    with patch("sys.argv", ["riffkit.py", str(audio), "--stems", str(stems), *extra]), \
         patch("riffkit.separate_stems") as separate, \
         patch("riffkit.split_concert_into_songs") as split, \
         pytest.raises(SystemExit) as exc:
        riffkit.main()
    assert exc.value.code == 2
    assert "can't be combined with concert splitting" in capsys.readouterr().err
    separate.assert_not_called()
    split.assert_not_called()


def test_stems_is_explained_in_help(capsys):
    with patch("sys.argv", ["riffkit.py", "--help"]), pytest.raises(SystemExit):
        riffkit.main()
    help_text = " ".join(capsys.readouterr().out.split())
    assert "--stems DIR" in help_text
    assert "riffkit writes into DIR only what it writes next to stems anyway" in help_text
