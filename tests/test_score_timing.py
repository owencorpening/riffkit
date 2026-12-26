"""scripts/score_timing.py, on made-up songs and times. No real lyrics here."""
import importlib.util
import json
import re
import sys
from pathlib import Path

import pytest

import reaper_project
import song_pages

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("score_timing", ROOT / "scripts" / "score_timing.py")
st = importlib.util.module_from_spec(spec)
sys.modules["score_timing"] = st  # dataclasses look the module up here
spec.loader.exec_module(st)

CHORUS = ["ring the copper bell again", "ring it till the harbour wakes"]
SONG = [
    "the blue kettle sings at noon", "seven spoons are on the shelf", "nobody has swept the stair",
    *CHORUS,
    "a grey goose walked to market", "carrying a paper lamp", "rain came over the orchard wall",
    *CHORUS,
    "now the kettle has gone quiet", "all the spoons are put away",
]
MARKS = [(10.0 + 6 * i, text) for i, text in enumerate(SONG)]


def seg(start, text, length=4.0, words=True):
    said = text.split()
    step = length / len(said)
    return {"start": start, "end": start + length, "text": " " + text, "words": [
        {"word": " " + w, "start": start + k * step, "end": start + (k + 1) * step} for k, w in enumerate(said)
    ] if words else []}


def lines_of(segments):
    path_free = json.dumps({"segments": segments})
    return st.read_lyrics(FakePath(path_free))


class FakePath:
    def __init__(self, text):
        self.text = text

    def read_text(self, encoding=None):
        return self.text


def run(segments, marks=MARKS):
    results, extra = st.score(marks, lines_of(segments))
    text, passed = st.report(results, extra)
    return results, extra, text, passed


def moved(by):
    """The song with every line moved by by(time)."""
    return [seg(t + by(t), text) for t, text in MARKS]


# ── The three kinds of wrong ───────────────────────────────────────────────

def test_times_that_are_right_pass():
    results, extra, text, passed = run(moved(lambda t: 0.3))
    assert passed and not extra
    assert [round(r.error, 3) for r in results] == [0.3] * len(MARKS)
    assert "no delay or drift. No line is far off" in text
    assert "PASS: 12 of 12" in text and "Median distance: 0.3 s" in text


@pytest.mark.parametrize("delay, says", [(2.5, "2.5 s late"), (-1.5, "1.5 s early"), (14.0, "14.0 s late")])
def test_a_constant_delay(delay, says):
    results, extra, text, passed = run(moved(lambda t: delay))
    assert not passed and not extra
    assert all(r.error == pytest.approx(delay) for r in results)
    assert f"a constant delay. Lines are about {says} throughout" in text
    assert f"--lyrics-offset {-delay:+.1f}" in text
    assert "drift" not in text and "on their own" not in text


def test_a_slow_drift():
    results, _, text, passed = run(moved(lambda t: (t - 10) * 0.05))
    assert not passed
    assert "a drift. Lines go from 0.0 s at 0:10.0 to 3.3 s late at 1:16.0." in text
    assert "constant" not in text and "on their own" not in text


def test_one_badly_placed_line():
    segments = moved(lambda t: 0.1)
    segments[6] = seg(MARKS[6][0] + 4.0, SONG[6], 1.5)
    results, _, text, passed = run(segments)
    assert passed  # 11 of 12
    assert "no delay or drift. Off on their own: 0:46.0 (4.0 s late)." in text
    assert "Worst: 4.0 s late at 0:46.0" in text


def test_one_bad_line_on_top_of_a_delay():
    segments = moved(lambda t: 2.0)
    segments[2] = seg(MARKS[2][0] - 3.0, SONG[2], 1.0)
    text = run(segments)[2]
    assert "a constant delay. Lines are about 2.0 s late" in text
    assert "Off on their own: 0:22.0 (3.0 s early)" in text


def test_errors_with_no_shape():
    wobble = iter([0, 3, -2, 4, 1.5, -3, 2.5, -1, 4, 0, -2.5, 3.5])
    assert "Pattern: none found" in run(moved(lambda t: next(wobble)))[2]


def test_too_few_lines_for_a_pattern():
    assert "too few matched lines" in run([seg(12, SONG[0])], MARKS[:1])[2]


# ── Matching ───────────────────────────────────────────────────────────────

def test_wrong_words_do_not_count_against_a_line():
    segments = moved(lambda t: 0.0)
    segments[0] = seg(10.0, "the new cattle sings at moon")
    segments[5] = seg(MARKS[5][0], "agreed who swalled tomorrow kit")  # nothing right
    results, extra, _, passed = run(segments)
    assert passed and not extra
    assert results[0].on_time and results[5].on_time
    assert results[5].note.startswith("other words")


def test_a_missing_line_is_listed_and_not_on_time():
    segments = moved(lambda t: 0.0)
    del segments[6]
    results, _, text, _ = run(segments)
    assert results[6].error is None and not results[6].on_time
    assert [r.on_time for r in results].count(False) == 1
    assert "NOT FOUND" in text and "Not found in riffkit's lyrics: 1" in text


def test_two_missing_lines_fail_the_song():
    segments = moved(lambda t: 0.0)
    del segments[5:7]
    _, _, text, passed = run(segments)
    assert not passed and "FAIL: 10 of 12" in text


@pytest.mark.parametrize("delay", [0.0, 5.0, 14.0])
@pytest.mark.parametrize("gone, kept", [(3, 8), (8, 3)])
def test_a_missing_chorus_is_not_mixed_up_with_the_other_one(gone, kept, delay):
    segments = moved(lambda t: delay)
    del segments[gone:gone + 2]
    results, extra, _, _ = run(segments)
    assert [r.error for r in results[gone:gone + 2]] == [None, None]
    assert [r.error for r in results[kept:kept + 2]] == [delay, delay]
    assert not extra


def test_a_line_riffkit_repeats_is_extra():
    segments = moved(lambda t: 0.0) + [seg(27.0, SONG[2], 0.9)]
    results, extra, text, passed = run(segments)
    assert passed and all(r.error == 0 for r in results)
    assert [line.start for line in extra] == [27.0]
    assert "In riffkit's lyrics but not in your file" in text


def test_a_line_put_after_the_next_one():
    segments = moved(lambda t: 0.0)
    segments[1] = seg(MARKS[2][0] + 5.0, SONG[1], 0.5)
    results, extra, _, _ = run(segments)
    assert results[1].error == pytest.approx(11.0) and results[1].note == "out of order"
    assert results[2].error == 0 and not extra


def test_two_sung_lines_on_one_riffkit_line():
    joined = seg(10.0, SONG[0] + " " + SONG[1], 12.0)
    results, extra, _, passed = run([joined, *moved(lambda t: 0.0)[2:]])
    assert results[0].error == 0
    assert abs(results[1].error) <= 1 and "longer line" in results[1].note
    assert passed and not extra
    # With no word times, both words show when the riffkit line does.
    joined["words"] = []
    results = run([joined, *moved(lambda t: 0.0)[2:]])[0]
    assert results[1].error == -6.0


def test_one_sung_line_cut_in_two():
    segments = moved(lambda t: 0.0)
    segments[0:1] = [seg(10.0, "the blue kettle", 2), seg(12.0, "sings at noon", 2)]
    results, extra, _, _ = run(segments)
    assert results[0].error == 0 and not extra
    assert results[0].note == "goes on in the line at 0:12.0"


def test_riffkit_lines_that_break_in_other_places():
    # As on the clip: the end of one sung line and all of the next share a line.
    segments = moved(lambda t: 0.0)
    segments[0:2] = [seg(10.0, "the blue kettle sings", 3),
                     {**seg(14.8, "at noon", 1), "text": " at noon " + SONG[1], "end": 19.0}]
    segments[1]["words"] += seg(16.0, SONG[1], 3)["words"]
    results, extra, text, _ = run(segments)
    assert [r.error for r in results[:2]] == [0, 0] and not extra
    assert results[0].note == "goes on in the line at 0:14.8"
    assert results[1].note == "starts inside a longer line"
    assert "Start inside a longer riffkit line: 1." in text


def test_nothing_matches():
    results, extra, text, passed = run([seg(500.0, "entirely other things")])
    assert not passed and "FAIL: 0 of 12" in text and len(extra) == 1


def test_one_second_is_on_time_and_nine_of_ten_is_enough():
    marks = MARKS[:10]
    segments = [seg(t + 1.0, text) for t, text in marks]
    assert run(segments, marks)[3]
    segments[4] = seg(marks[4][0] + 1.1, marks[4][1])
    assert run(segments, marks)[3]
    segments[5] = seg(marks[5][0] + 1.1, marks[5][1])
    assert not run(segments, marks)[3]


# ── Reading files ──────────────────────────────────────────────────────────

def test_marks_file():
    assert st.parse_marks("# my song\n\n0:12.4  the blue kettle\n[01:02,55] it's noon\n") == [
        (12.4, "the blue kettle"), (62.55, "it's noon")]


@pytest.mark.parametrize("text, says", [
    ("the blue kettle", "line 1 needs a time"), ("0:12", "line 1 needs a time"),
    ("0:75 the kettle", "line 1 needs a time"), ("0:12 ...", "line 1 needs a time"),
    ("0:20 one\n0:12 two", "line 2 is earlier"), ("# nothing", "no marked lines")])
def test_marks_file_with_a_mistake(text, says):
    with pytest.raises(st.ReadError, match=says):
        st.parse_marks(text)


@pytest.fixture
def song(tmp_path):
    """A song folder and TV page copy, written by riffkit's own code."""
    folder, root = tmp_path / "My Song", tmp_path / "www"
    folder.mkdir()
    (root / "songs").mkdir(parents=True)
    segments = moved(lambda t: 0.2)
    (folder / "vocals.wav").write_bytes(b"")
    lyrics, project = folder / "lyrics.json", folder / "My Song.RPP"
    lyrics.write_text(json.dumps({"segments": segments}), encoding="utf-8")
    name = song_pages.lyrics_file_name(project)
    reaper_project.write_reaper_project(project, folder, length_seconds=90, lyrics=segments, lyrics_file=name)
    song_pages.put_on_pages(lyrics, root / "songs", name, "My Song")
    marks = tmp_path / "marks.txt"
    marks.write_text("".join(f"{int(t) // 60}:{t % 60:04.1f} {x}\n" for t, x in MARKS), encoding="utf-8")
    return {"folder": folder, "root": root, "marks": marks, "project": project, "lyrics": lyrics,
            "page": root / "songs" / name}


def score_song(song, target=None):
    return st.main([str(song["marks"]), str(target or song["folder"]), "--web-root", str(song["root"])])


def test_the_command(song, capsys):
    before = {p: p.read_bytes() for p in song["folder"].iterdir()}
    assert score_song(song) == 0
    out = capsys.readouterr().out
    assert "Times from lyrics.json" in out and "PASS: 12 of 12" in out
    assert "My Song.RPP has the same lines and times." in out
    assert "the TV page's copy" in out and "WARNING" not in out
    assert "Note: every marked time is a whole second" in out
    assert {p: p.read_bytes() for p in song["folder"].iterdir()} == before


def test_the_project_alone_scores_the_same(song, capsys):
    assert score_song(song, song["project"]) == 0
    assert "Times from My Song.RPP" in capsys.readouterr().out


def test_a_project_and_lyrics_file_that_disagree(song, capsys):
    text = song["project"].read_text(encoding="utf-8")
    assert text.count("POSITION 16.200") == 1
    song["project"].write_text(text.replace("POSITION 16.200", "POSITION 19.200"), encoding="utf-8")
    page = json.loads(song["page"].read_text(encoding="utf-8"))
    del page["segments"][0]
    song["page"].write_text(json.dumps(page), encoding="utf-8")
    assert score_song(song) == 0
    out = capsys.readouterr().out
    assert "WARNING: My Song.RPP disagrees with lyrics.json" in out
    assert "16.20 s in lyrics.json, 19.20 s in My Song.RPP: seven spoons" in out
    assert "only in lyrics.json: 0:10.2 the blue kettle" in out


def test_a_project_saved_by_reaper():
    """REAPER drops quotes it doesn't need and adds lines of its own."""
    lines = st.read_project(FakePath("""<REAPER_PROJECT 0.1 "7.45/linux-x86_64" 1766
  <TRACK {A}
    NAME Vocals
    <ITEM
      POSITION 1
      <NOTES
        |not a lyric
      >
    >
  >
  <TRACK {B}
    NAME Lyrics
    <ITEM
      POSITION 12.5
      SNAPOFFS 0
      LENGTH 3
      <NOTES
        |> odd <words
        |on two rows
      >
      IMGRESOURCEFLAGS 0
    >
  >
>
"""))
    assert [(x.start, x.text) for x in lines] == [(12.5, "> odd <words on two rows")]


def test_files_that_cannot_be_read(song, tmp_path, capsys):
    (tmp_path / "empty").mkdir()
    (tmp_path / "bad.json").write_text("{}", encoding="utf-8")
    for target, says in [(tmp_path / "empty", "no lyrics.json or .RPP"), (tmp_path / "gone", "doesn't exist"),
                         (tmp_path / "bad.json", "isn't a riffkit lyrics file")]:
        assert score_song(song, target) == 2
        assert says in capsys.readouterr().err
    song["marks"].write_text("0:12 a kettle\nno time\n", encoding="utf-8")
    assert score_song(song) == 2
    assert "marks.txt: line 2 needs a time" in capsys.readouterr().err


# ── Line ends ──────────────────────────────────────────────────────────────

def ends_of(segments, marks, ends):
    results, _ = st.score(marks, lines_of(segments), ends)
    return [None if r.end_error is None else round(r.end_error, 2) for r in results]


def test_a_mark_can_have_an_end():
    text = "0:12.4-0:16.1 the blue kettle\n[0:20 - 1:02,5] seven spoons\n1:10 no end - here\n"
    assert st.parse_marks(text) == [(12.4, "the blue kettle"), (20.0, "seven spoons"), (70.0, "no end - here")]
    assert st.parse_ends(text) == [16.1, 62.5, None]
    with pytest.raises(st.ReadError, match="ends before it starts"):
        st.parse_marks("0:12.4-0:12.1 the blue kettle")


def test_how_far_off_the_ends_are():
    marks = MARKS[:3]
    segments = [seg(t, text) for t, text in marks]
    segments[1]["end"] += 2      # runs on into the gap
    assert ends_of(segments, marks, [t + 4 for t, _ in marks]) == [0.0, 2.0, 0.0]
    assert ends_of(segments, marks, [marks[0][0] + 4.5, None, None]) == [-0.5, None, None]
    text = st.report_ends(st.score(marks, lines_of(segments), [t + 4 for t, _ in marks])[0])
    assert "Median distance: 0.0 s   Worst: 2.0 s late at 0:20.0   2 of 3 within 1 s" in text


def test_the_end_of_a_line_that_ends_inside_a_longer_one():
    marks = [(10.0, "the blue kettle"), (13.0, "sings at noon")]
    whole = seg(10.0, "the blue kettle sings at noon", 6.0)
    assert ends_of([whole], marks, [13.0, 16.0]) == [0.0, 0.0]
    for w in whole["words"]:     # looked-up lyrics have only word starts
        del w["end"]
    assert ends_of([whole], marks, [12.5, 16.0]) == [0.5, 0.0]


def test_the_end_of_a_line_cut_in_two_is_the_second_half_s():
    halves = [seg(10.0, "the blue kettle sings", 3.0), seg(14.0, "noon", 1.0)]
    assert ends_of(halves, [(10.0, "the blue kettle sings noon")], [15.0]) == [0.0]


def test_a_missing_line_has_no_end():
    marks = MARKS[:2]
    assert ends_of([seg(*marks[0])], marks, [14.0, 20.0]) == [0.0, None]
    text = st.report_ends(st.score(marks, lines_of([seg(*marks[0])]), [14.0, 20.0])[0])
    assert "NOT FOUND" in text and "1 of 2 within 1 s" in text


def test_ends_on_the_command_line_and_in_the_project(song, capsys):
    song["marks"].write_text("".join(
        f"{int(t) // 60}:{t % 60:04.1f}-{int(t + 4) // 60}:{(t + 4) % 60:04.1f} {x}\n" for t, x in MARKS), encoding="utf-8")
    for target in (None, song["project"]):
        assert score_song(song, target) == 0
        assert re.search(r"Line ends:\n(.*0\.2 s late.*\n){12}Median distance: 0\.2 s .*12 of 12 within 1 s",
                         capsys.readouterr().out)
    # A project whose lines end elsewhere is a disagreement too.
    text = song["project"].read_text(encoding="utf-8")
    song["project"].write_text(text.replace("LENGTH 4.000", "LENGTH 5.500", 1), encoding="utf-8")
    score_song(song)
    assert "ends at 14.20 s in lyrics.json, 15.70 s in My Song.RPP: the blue" in capsys.readouterr().out


def test_the_marks_with_ends_have_the_starts_of_the_ones_without():
    folder = ROOT / "tests" / "fixtures" / "lyrics"
    for name in ("star_spangled_marks", "star_spangled_marks_split"):
        plain, both = ((folder / f"{name}{x}.txt").read_text(encoding="utf-8") for x in ("", "_ends"))
        assert st.parse_marks(both) == st.parse_marks(plain)
        assert all(st.parse_ends(both))
