"""riffkit edit-lyrics, on made-up lyrics (fixtures/lyrics/teapot_heard.json)."""
import json
import shutil
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

import lyrics_edit as le
import riffkit

FIXTURE = Path(__file__).parent / "fixtures" / "lyrics" / "teapot_heard.json"


@pytest.fixture
def old():
    return json.loads(FIXTURE.read_text(encoding="utf-8"))["segments"]


@pytest.fixture
def song(tmp_path):
    """A song folder and a REAPER web root, never the user's own."""
    folder = tmp_path / "Teapot Song"
    folder.mkdir()
    shutil.copy(FIXTURE, folder / "lyrics.json")
    (folder / "Teapot Song.RPP").write_text("project")
    (tmp_path / "www" / "songs").mkdir(parents=True)
    return folder


def run(song, *extra):
    argv = ["riffkit", "edit-lyrics", str(song), "--web-root", str(song.parent / "www"), *extra]
    with patch.object(sys, "argv", argv), pytest.raises(SystemExit) as exit_:
        riffkit.main()
    return exit_.value.code


def edit(song, before, after):
    path = song / le.EDIT_NAME
    text = path.read_text(encoding="utf-8")
    assert before in text
    path.write_text(text.replace(before, after, 1), encoding="utf-8")


def segments(path):
    return json.loads(path.read_text(encoding="utf-8"))["segments"]


def test_untouched_file_changes_nothing(old):
    new, changed = le.apply_rows(le.parse_edit_text(le.to_edit_text(old)), old)
    assert changed == 0 and new == old


def test_wrong_word_keeps_the_line_and_word_times(old):
    text = le.to_edit_text(old).replace("cattle", "kettle")
    new, changed = le.apply_rows(le.parse_edit_text(text), old)
    assert changed == 1
    assert (new[0]["start"], new[0]["end"]) == (2.004, 5.0)
    assert [w["word"] for w in new[0]["words"]] == [" The", " blue", " kettle", " sings", " at", " noon"]
    starts = [w["start"] for w in new[0]["words"]]
    assert starts[:2] == [2.004, 2.4] and starts[3:] == [3.4, 4.0, 4.3] and 2.4 < starts[2] < 3.4
    assert new[1:] == old[1:]


def test_moved_line_takes_its_end_and_words_along(old):
    text = le.to_edit_text(old).replace("[00:06.00]", "[00:07.50]")
    new, changed = le.apply_rows(le.parse_edit_text(text), old)
    assert changed == 1
    assert (new[1]["start"], new[1]["end"]) == (7.5, 10.0)
    assert [w["start"] for w in new[1]["words"]] == [7.5, 7.9, 8.4, 8.6, 9.1, 9.5]
    assert new[2] == old[2]  # the same words later in the song stay put


def test_line_moved_into_the_one_before_ends_it(old):
    text = le.to_edit_text(old).replace("[00:06.00]", "[00:04.50]")
    new, _ = le.apply_rows(le.parse_edit_text(text), old)
    assert new[0]["end"] == new[1]["start"] == 4.5


def test_delete_add_and_split_lines(old):
    text = """\
[00:02.00] The blue cattle
[00:03.40] sings at noon
[00:14.00] We walk the long road home
[00:20.00] Goodnight
"""
    new, changed = le.apply_rows(le.parse_edit_text(text), old)
    assert changed == 3
    assert [(s["start"], s["end"]) for s in new] == [(2.004, 3.4), (3.4, 5.0), (14.0, 16.5), (20.0, 24.0)]
    assert [w["start"] for w in new[1]["words"]] == [3.4, 4.0, 4.3]
    assert [s["id"] for s in new] == [0, 1, 2, 3]


def test_lyrics_with_line_times_only_stay_that_way(old):
    plain = [{**s, "words": []} for s in old]
    new, _ = le.apply_rows(le.parse_edit_text(le.to_edit_text(plain).replace("cattle", "kettle")), plain)
    assert "kettle" in new[0]["text"] and new[0]["words"] == []


def test_time_rounding_never_gives_sixty_seconds():
    text = le.to_edit_text([{"start": 59.999, "end": 61, "text": " [Music]"}])
    assert "[01:00.00] [Music]" in text
    assert le.parse_edit_text(text) == [(60.0, "[Music]")]


@pytest.mark.parametrize("bad", ["no time here", "[0:12,3] comma", "[01:75.0] too many seconds",
                                 "[00:12.0 no bracket", "[00:12.0] [0:1x] typo"])
def test_unreadable_row_is_an_error_with_its_line_number(bad):
    with pytest.raises(le.EditError, match="line 2 needs a time"):
        le.parse_edit_text("[00:01.00] fine\n" + bad)


def test_command_puts_a_fix_on_the_tv_page(song, capsys):
    www = song.parent / "www" / "songs"
    assert run(song) == 0
    assert list(www.iterdir()) == []  # nothing reaches the TV before --apply
    edit(song, "cattle", "kettle")
    assert run(song, "--apply") == 0
    tv = www / "Teapot Song.json"
    assert "kettle" in segments(tv)[0]["text"]
    assert tv.read_bytes() == (song / "lyrics.json").read_bytes()
    assert "cattle" not in tv.read_text(encoding="utf-8")
    assert "karaoke.html?src=songs/Teapot%20Song.json" in capsys.readouterr().out
    assert (song / "Teapot Song.RPP").read_text() == "project"

    edit(song, "kettle", "teapot")  # a second round, on the same file
    assert run(song, "--apply") == 0
    assert "teapot" in segments(tv)[0]["text"]


def test_copy_under_another_name_is_updated_and_other_songs_are_not(song):
    www = song.parent / "www" / "songs"
    shutil.copy(FIXTURE, www / "teapot.json")
    (www / "Teapot Song.json").write_text('{"segments": []}')
    run(song)
    edit(song, "cattle", "kettle")
    run(song, "--apply")
    assert "kettle" in segments(www / "teapot.json")[0]["text"]
    assert (www / "Teapot Song.json").read_text() == '{"segments": []}'


def test_name_taken_by_other_lyrics_is_reported_not_overwritten(song, capsys):
    other = song.parent / "www" / "songs" / "Teapot Song.json"
    other.write_text('{"segments": []}')
    run(song)
    run(song, "--apply")
    assert other.read_text() == '{"segments": []}'
    assert "Not on the TV page yet" in capsys.readouterr().out


def test_typo_writes_nothing(song, capsys):
    run(song)
    edit(song, "[00:06.00]", "[00:06,00]")
    assert run(song, "--apply") == 1
    assert (song / "lyrics.json").read_bytes() == FIXTURE.read_bytes()
    assert "[00:06,00]" in capsys.readouterr().err


def test_running_again_without_apply_keeps_the_edits(song, capsys):
    run(song)
    edit(song, "cattle", "kettle")
    assert run(song) == 0
    assert "kettle" in (song / le.EDIT_NAME).read_text(encoding="utf-8")
    assert "Kept" in capsys.readouterr().out


def test_clear_errors_without_lyrics_or_an_edit_file(song, capsys):
    assert run(song, "--apply") == 1
    assert "without --apply first" in capsys.readouterr().err
    (song / "lyrics.json").unlink()
    assert run(song) == 1
    assert "no lyrics.json" in capsys.readouterr().err
