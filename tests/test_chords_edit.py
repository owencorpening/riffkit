"""riffkit edit-chords: the text file, and what it changes."""
import json
import sys
from unittest.mock import patch

import pytest

import chords
import chords_edit as ce
import riffkit
import song_pages
import song_tuning
from chords import Chord
from test_chords import REAL_MAKE
from test_chord_pages import names, on_pages, track
from test_follow_song import make  # noqa: F401  (a fixture)

OLD = [Chord(0, 2, "N"), Chord(2, 4.1, "F#m"), Chord(4.1, 6, "Bb"), Chord(6, 8, "C"), Chord(8, 70.5, "N")]


def rows(text, end=70.5):
    return ce.parse_edit_text(text, end)


# --- the text file ---

def test_the_file_has_a_row_for_each_chord_and_reads_back_the_same():
    text = ce.to_edit_text(OLD)
    assert text.startswith("#")
    assert text.split("\n\n")[1] == "[00:00.00] N\n[00:02.00] F#m\n[00:04.10] Bb\n[00:06.00] C\n[00:08.00] N\n"
    assert rows(text) == OLD
    assert rows("\ufeff" + text.replace("\n", "\r\n")) == OLD


def test_a_gap_in_a_file_made_by_hand_becomes_no_chord():
    assert rows(ce.to_edit_text([Chord(1, 2, "G"), Chord(3, 70.5, "D")])) == [
        Chord(1, 2, "G"), Chord(2, 3, "N"), Chord(3, 70.5, "D")]


def test_rename_move_add_and_remove():
    text = ce.to_edit_text(OLD)
    assert rows(text.replace("F#m", "A/C#"))[1] == Chord(2, 4.1, "A/C#")
    assert rows(text.replace("04.10", "04.60"))[1:3] == [Chord(2, 4.6, "F#m"), Chord(4.6, 6, "Bb")]
    assert rows(text + "[00:07.00] G7")[3:5] == [Chord(6, 7, "C"), Chord(7, 8, "G7")]
    assert rows(text.replace("[00:04.10] Bb\n", ""))[1:3] == [Chord(2, 6, "F#m"), Chord(6, 8, "C")]


@pytest.mark.parametrize("name", "F#m Bb C/E Gsus4 G7sus4 Am7 Cmaj7 CM7 Bbmaj9 C6 C69 G5 Bdim Bdim7 B° Caug C+ Dadd9 Em7b5 "
                                 "E7#9 E7(#9) C(add9) AmMaj7 F#m7/C# G/Bb Bsus N".split())
def test_names_that_are_fine(name):
    assert ce.chord_name(name) == name


def test_other_ways_to_write_a_name():
    assert [ce.chord_name(n) for n in ("F♯m", "B♭", "N.C.", "n", " C / E ")] == ["F#m", "Bb", "N", "N", "C/E"]


@pytest.mark.parametrize("typed, meant", [("f#m", "F#m"), ("Fm#", "F#m"), ("bb", "Bb"), ("Gsuss4", "Gsus4"), ("C/e", "C/E"),
                                          ("Amm", "Am"), ("Cmja7", "Cmaj7"), ("H", None), ("hello", None), ("C/", None), ("G44", None)])
def test_a_likely_typing_mistake_is_named(typed, meant):
    assert ce.chord_name(typed) is None
    if meant:
        assert ce.likely(typed) == meant
    with pytest.raises(ce.EditError) as error:
        rows(f"# a comment\n[00:01.00] {typed}\n")
    assert f"line 2: {typed} isn't a chord name" in str(error.value)
    assert (f"Did you mean {meant}?" in str(error.value)) == bool(meant)


@pytest.mark.parametrize("bad, why", [("no time", "needs a time"), ("[0:12,3] C", "needs a time"), ("[01:75.0] C", "needs a time"),
                                      ("[00:12.0 C", "needs a time"), ("[00:12.0]", "needs a chord"),
                                      ("[01:10.50] C", "after the end"), ("[00:01.00] C", "same time as line 1")])
def test_a_row_that_cant_be_read_is_named_by_its_number(bad, why):
    with pytest.raises(ce.EditError, match=f"line 2 .*{why}|line 2 {why}"):
        rows("[00:01.00] G\n" + bad)


def test_every_bad_row_is_named_at_once():
    with pytest.raises(ce.EditError) as error:
        rows("[00:01.00] G\nx\n[00:02.00] H\n")
    assert "line 2 " in str(error.value) and "line 3:" in str(error.value)


def test_an_empty_file_is_an_error():
    with pytest.raises(ce.EditError, match="no chords"):
        rows(ce.HEADER)


def test_a_name_that_was_there_already_is_fine():
    assert ce.parse_edit_text("[00:01.00] Weird", 5, {"Weird"}) == [Chord(1, 5, "Weird")]


# --- the command ---

@pytest.fixture
def song(make, monkeypatch, tmp_path):  # noqa: F811
    """A song Riffkit has made, on the pages, never in the user's own folders."""
    monkeypatch.setattr(chords, "make", REAL_MAKE)
    monkeypatch.setattr(chords, "find", lambda stems, original: list(OLD))
    folder = make("a", "la")
    assert names(folder / "Song.RPP") == ["F#m", "Bb", "C"]
    return folder


def run(song, *extra):
    argv = ["riffkit", "edit-chords", str(song), "--web-root", str(song_root(song)), *extra]
    with patch.object(sys, "argv", argv), pytest.raises(SystemExit) as exit_:
        riffkit.main()
    return exit_.value.code


def song_root(song):
    import riffkit_setup

    return riffkit_setup.songs_folder().parent


def edit(song, before, after):
    path = song / ce.EDIT_NAME
    with open(path, encoding="utf-8", newline="") as f:
        text = f.read()
    if "\r\n" in text:
        before, after = before.replace("\n", "\r\n"), after.replace("\n", "\r\n")
    assert before in text
    path.write_bytes(text.replace(before, after, 1).encode("utf-8"))


def on_page(make, song):  # noqa: F811
    return [c["name"] for c in on_pages(make, song)["chords"] if c["name"] != "N"]


def project(song):
    return (song / "Song.RPP").read_bytes()


def test_a_correction_is_in_the_file_the_project_and_the_pages(make, song, capsys):  # noqa: F811
    before = project(song)
    assert run(song) == 0
    assert project(song) == before
    edit(song, "] Bb", "] Bbmaj7")
    edit(song, "[00:06.00] C", "[00:06.50] C/E")
    assert run(song, "--apply") == 0
    assert track(song / "Song.RPP") == [(2, 2.1, "F#m"), (4.1, 2.4, "Bbmaj7"), (6.5, 1.5, "C/E")]
    assert on_page(make, song) == ["F#m", "Bbmaj7", "C/E"]
    assert chords.read(song / chords.FILE_NAME)[2] == Chord(4.1, 6.5, "Bbmaj7")
    assert "2 chord(s) changed" in capsys.readouterr().out
    assert on_pages(make, song)["segments"][0]["text"] == "la"

    edit(song, "[00:02.00] F#m\n", "")  # a second round, on the same file
    assert run(song, "--apply") == 0
    assert names(song / "Song.RPP") == on_page(make, song) == ["Bbmaj7", "C/E"]


def test_the_rest_of_the_project_stays(song):
    path = song / "Song.RPP"
    mine = """  <TRACK {MINE}
    NAME "My guitar"
    <ITEM
      POSITION 3
      LENGTH 2
      NAME take
      <NOTES
        |Bb
      >
      <SOURCE WAVE
        FILE "take1.wav"
      >
    >
  >
"""
    text = path.read_text(encoding="utf-8").replace("MUTESOLO 1", "MUTESOLO 0", 1)
    text = text.replace("  <TRACK ", mine + "  <TRACK ", 1).replace("|F#m\n      >\n", "|F#m\n      >\n      COLOR 99 B\n", 1)
    path.write_text(text, encoding="utf-8")
    run(song)
    edit(song, "] Bb", "] B")
    assert run(song, "--apply") == 0
    # Without the one item that changed, not a line is different.
    without = lambda text, name: ce.project_text(text, [c for c in OLD if c.name != name])  # noqa: E731
    now = path.read_text(encoding="utf-8")
    assert ce.project_text(now, [Chord(2, 4.1, "F#m"), Chord(6, 8, "C")]) == without(text, "Bb")
    assert mine in now and "COLOR 99 B" in now and names(path).count("B") == 1
    assert not list(song.glob("*.bak"))


def test_windows_line_ends_in_the_project_and_the_file(song):
    path = song / "Song.RPP"
    path.write_bytes(path.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))
    run(song)
    edit_file = song / ce.EDIT_NAME
    edit_file.write_bytes(b"\xef\xbb\xbf" + edit_file.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))
    edit(song, "] Bb", "] Eb")
    assert run(song, "--apply") == 0
    assert b"|Eb\r\n" in project(song) and project(song).count(b"\n") == project(song).count(b"\r\n")
    assert names(path) == ["F#m", "Eb", "C"]


def test_a_mistake_changes_nothing(make, song, capsys):  # noqa: F811
    run(song)
    edit(song, "] Bb", "] Bbmaj7")
    edit(song, "] C", "] c")
    files = [song / "Song.RPP", song / chords.FILE_NAME, song / ce.EDIT_NAME]
    before = [f.read_bytes() for f in files], on_pages(make, song)
    assert run(song, "--apply") == 1
    assert ([f.read_bytes() for f in files], on_pages(make, song)) == before
    error = capsys.readouterr().err
    assert "Did you mean C?" in error and "Nothing was changed" in error and "Traceback" not in error


def test_chords_changed_in_reaper_are_replaced_but_kept_in_a_copy(song, capsys):
    path = song / "Song.RPP"
    path.write_text(path.read_text(encoding="utf-8").replace("|Bb", "|A7"), encoding="utf-8")
    before = project(song)
    run(song)
    edit(song, "] C", "] Am")
    assert run(song, "--apply") == 0
    assert names(path) == ["F#m", "Bb", "Am"]
    [copy] = song.glob("*.bak")
    assert copy.read_bytes() == before and copy.name in capsys.readouterr().out


def test_apply_again_puts_them_back_after_reaper_saved_over_them(song):
    before = project(song)
    run(song)
    edit(song, "] Bb", "] B")
    run(song, "--apply")
    (song / "Song.RPP").write_bytes(before)
    assert run(song, "--apply") == 0
    assert names(song / "Song.RPP") == ["F#m", "B", "C"]


def test_a_project_without_the_track_gets_one(make):  # noqa: F811
    song = make("a", "la", "--no-chords")
    chords.write(song / chords.FILE_NAME, OLD)
    before = project(song)
    run(song)
    assert run(song, "--apply") == 0
    assert names(song / "Song.RPP") == ["F#m", "Bb", "C"]
    order = [line.split('"')[1] for line in before.decode().splitlines() if line.startswith("    NAME ")]
    after = [line.split('"')[1] for line in project(song).decode().splitlines() if line.startswith("    NAME ")]
    assert after[after.index("Chords") - 1] == "Lyrics" and [n for n in after if n != "Chords"] == order


def test_a_correction_moves_with_the_pitch(make, song):  # noqa: F811
    assert song_tuning.main([str(song), "2"]) == 0
    run(song)
    assert "] Bb" in (song / ce.EDIT_NAME).read_text(encoding="utf-8")  # as recorded
    edit(song, "] Bb", "] B7sus4")
    assert run(song, "--apply") == 0
    assert names(song / "Song.RPP") == on_page(make, song) == ["G#m", "C#7sus4", "D"]
    assert song_tuning.main([str(song), "-2"]) == 0
    assert names(song / "Song.RPP") == on_page(make, song) == ["Em", "A7sus4", "Bb"]
    assert chords.read(song / chords.FILE_NAME)[2].name == "B7sus4"


def test_running_riffkit_again_keeps_them_and_one_option_starts_over(make, song, capsys):  # noqa: F811
    run(song)
    edit(song, "] Bb", "] Bbmaj7")
    run(song, "--apply")
    capsys.readouterr()
    make("a", "la")
    out = capsys.readouterr().out
    assert "you corrected with edit-chords" in out and "--redo-chords" in out
    assert names(song / "Song.RPP") == on_page(make, song) == ["F#m", "Bbmaj7", "C"]
    make("a", "la", "--redo-chords")
    assert names(song / "Song.RPP") == on_page(make, song) == ["F#m", "Bb", "C"]
    assert not (song / ce.EDIT_NAME).exists()
    make("a", "la")
    assert "corrected" not in [line for line in capsys.readouterr().out.splitlines() if "Chords:" in line][-1]


def test_starting_over_that_fails_loses_nothing(make, song, monkeypatch):  # noqa: F811
    run(song)
    edit(song, "] Bb", "] Bbmaj7")
    run(song, "--apply")
    files = [song / chords.FILE_NAME, song / ce.EDIT_NAME]
    before = [f.read_bytes() for f in files]
    monkeypatch.setattr(chords, "find", lambda *_: 1 / 0)
    make("a", "la", "--redo-chords")
    assert [f.read_bytes() for f in files] == before
    assert names(song / "Song.RPP") == ["F#m", "Bbmaj7", "C"]


def test_running_again_without_apply_keeps_the_edits(song, capsys):
    run(song)
    edit(song, "] Bb", "] B")
    assert run(song) == 0
    assert "] B\n" in (song / ce.EDIT_NAME).read_text(encoding="utf-8")
    assert "Kept" in capsys.readouterr().out


def test_clear_errors_without_chords_or_an_edit_file(song, capsys):
    assert run(song, "--apply") == 1
    assert "without --apply first" in capsys.readouterr().err
    (song / chords.FILE_NAME).unlink()
    assert run(song) == 1
    assert "no chords.json" in capsys.readouterr().err
