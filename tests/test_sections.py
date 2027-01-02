"""sections.py on songs made here, the regions in the .RPP, a run, and scripts/score_sections.py."""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pytest

np = pytest.importorskip("numpy")

import reaper_project
import riffkit
import sections
from sections import Section

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import measure_sections as ms  # noqa: E402
import score_sections as ss  # noqa: E402

REAL_MAKE = sections.make  # conftest.py puts a stand-in in its place for every test
FORM = (124, 4, {"v": ("0M 5M 0M 5M", "picked", 1, True, False), "c": ("9m 7M 5M 7M", "strummed", 2, True, True)}, "v8 c8 v8 c8")


@pytest.fixture(scope="module")
def made():
    return ms.song(FORM, 4)


def starts(found):
    return [part.start for part in found]


# --- finding them ---

def test_the_parts_of_a_song(made):
    stems, lines, _, truth = made
    found = sections.find_in(stems, lines)
    assert [part.name for part in found] == ["A", "B", "A", "B"]
    assert starts(found) == pytest.approx([start for start, _, _ in truth], abs=3)
    assert all(a.end == b.start for a, b in zip(found, found[1:]))


def test_without_words_too(made):
    stems, _, _, truth = made
    assert starts(sections.find_in(stems)) == pytest.approx([start for start, _, _ in truth], abs=3)


def test_edges_are_on_downbeats(made):
    stems, lines, downbeats, _ = made
    found = sections.find_in(stems, lines, downbeats)
    assert len(found) == 4 and all(min(abs(start - d) for d in downbeats) < 0.001 for start in starts(found))


def test_an_edge_far_from_any_downbeat_stays():
    assert sections._snap(10.0, [11.9, 20.0]) == 11.9 and sections._snap(10.0, [20.0]) == 10.0 and sections._snap(10.0, []) == 10.0


BLUES = "07 07 07 07 57 57 07 07 77 57 07 07"      # twelve bars, 26 to 31 s here
QUICK = "07 57 07 07 57 57 07 07 77 57 07 77"      # its bars 5 to 8 are much like 1 to 4
EIGHT = "0M 7M 9m 9m 5M 0M 2m 7M"                 # eight bars, 23 s


def long_song(bpm, parts, order, seed):
    stems, lines, downbeats, truth = ms.song((bpm, 4, parts, order), seed)
    return stems, lines, downbeats, [start for start, _, _ in truth]


@pytest.mark.parametrize("beats_known", [True, False])
@pytest.mark.parametrize("bpm, chords, order", [(96, BLUES, "v36"), (104, QUICK, "v36"), (84, EIGHT, "v32")])
def test_a_long_cycle_played_again_is_one_part(bpm, chords, order, beats_known):
    stems, lines, downbeats, _ = long_song(bpm, {"v": (chords, "strummed", 2, False, False)}, order, 3)
    assert sections.find_in(stems, lines, downbeats if beats_known else []) == []   # one part is no regions


@pytest.mark.parametrize("beats_known", [True, False])
@pytest.mark.parametrize("bpm, parts, order, seed, names", [
    (100, {"v": (BLUES, "strummed", 2, True, False), "b": ("5M 5M 2M 7M", "picked", 1, True, True)}, "v24 b8 v24", 1, "AABAA"),   # other chords; two verses on each side
    (90, {"v": (EIGHT, "strummed", 2, True, False), "s": (EIGHT, "strummed", 2, False, False)}, "v8 s16 v8", 1, "ABA")])     # the singing stops
def test_a_change_after_a_long_cycle_is_an_edge(bpm, parts, order, seed, names, beats_known):
    stems, lines, downbeats, truth = long_song(bpm, parts, order, seed)
    found = sections.find_in(stems, lines, downbeats if beats_known else [])
    assert [part.name for part in found] == list(names)
    assert starts(found) == pytest.approx(truth, abs=3.5)


# --- a part starts where the role changes (Owen's rule, #60) ---

LOOP = "0M 7M 9m 5M"


def role(chords, drums, sung):
    return chords, "strummed", drums, sung, False


@pytest.mark.parametrize("beats_known", [True, False])
@pytest.mark.parametrize("bpm, chords", [(96, BLUES), (110, LOOP)])
def test_a_cycle_played_again_and_the_same_with_a_singer_partway(bpm, chords, beats_known):
    parts = {"s": role(chords, 2, False), "v": role(chords, 2, True)}
    stems, lines, downbeats, _ = long_song(bpm, parts, "s36", 2)
    assert sections.find_in(stems, lines, downbeats if beats_known else []) == []      # one part is no regions
    stems, lines, downbeats, truth = long_song(bpm, parts, "s24 v12", 2)
    found = sections.find_in(stems, lines, downbeats if beats_known else [])
    assert [part.name for part in found] == ["A", "B"] and starts(found) == pytest.approx(truth, abs=3)


def test_a_blues_with_a_verse_a_solo_and_a_verse_is_three_parts():
    stems, lines, _, truth = long_song(104, {"v": role(BLUES, 2, True), "s": role(BLUES, 2, False)}, "v12 s24 v12", 2)
    found = sections.find_in(stems, lines)
    assert [part.name for part in found] == ["A", "B", "A"] and starts(found) == pytest.approx(truth, abs=3)


def test_new_words_on_the_next_round_are_a_new_verse_and_the_same_words_are_not():
    stems, lines, _, truth = long_song(104, {"v": role(BLUES, 2, True)}, "v24", 3)
    assert len(truth) == 2 and starts(sections.find_in(stems, lines)) == pytest.approx(truth, abs=3)
    half = [line for line in lines if line["start"] < truth[1] - 1]
    again = half + [{"start": line["start"] + truth[1] - truth[0], "end": line["end"] + truth[1] - truth[0], "text": line["text"]} for line in half]
    same = sections._repeats(again, np)
    loops = [(2, int(truth[1] * 4), int((truth[1] - truth[0]) * 2))]
    assert sections._verse_edges(again, same, loops) == [] and len(sections._verse_edges(lines, sections._repeats(lines, np), loops)) == 1


def heard(vocals, drums=None, loud=(-15.0, -20.0, -20.0)):
    power = np.column_stack([np.ones(len(vocals)), vocals, np.ones(len(vocals)) if drums is None else drums]).astype(float)
    return sections._Heard(None, None, power, ["Other", "Vocals", "Drums"], list(loud))


def test_the_singing_and_the_drums_start_and_stop():
    on = np.ones(200)
    vocals, drums = on.copy(), on.copy()
    vocals[60:100] = drums[140:170] = 0
    vocals[20:30] = drums[80:84] = 0           # five seconds without a word, a fill: not a change of role
    vocals[78:82] = 1                          # a shout in the solo
    assert sorted(sections._role_edges(heard(vocals, drums), 0, 200, [], np)) == [30.0, 50.0, 70.0, 85.0]
    assert sections._role_edges(heard(vocals, on, (-15.0, -45.0, -20.0)), 0, 200, [], np) == []   # nobody sings: only leaks


def test_a_part_ends_when_its_chords_have_come_round_not_at_the_last_word():
    on, vocals = np.ones(300), np.zeros(300)
    vocals[:92] = vocals[200:292] = 1          # sung for 46 of the 50 seconds a round takes
    assert sections._role_edges(heard(vocals, on), 0, 300, [(0, 300, 100)], np) == [50.0, 100.0, 150.0]
    vocals[80:92] = 0                          # too long a rest to be a breath
    assert sections._role_edges(heard(vocals, on), 0, 300, [(0, 300, 100)], np)[0] == 40.0
    assert sections._last_breath(0, 92, [(120, 300, 100)]) == 92      # the cycle is elsewhere in the song


def test_a_change_close_to_a_clearer_one_has_to_be_clear_itself():
    change = np.zeros(200)
    change[60], change[80], change[120] = 3.0, 1.5, 1.5      # ten seconds after it, and thirty
    assert sections._edges(change, 0, 200, np) == [60, 120]
    change[80] = 1.7
    assert sections._edges(change, 0, 200, np) == [60, 80, 120]



def test_the_answer_key_follows_the_rule():
    v, s, c = ("0M " * 12, "picked", 1, True, False), ("0M " * 12, "picked", 1, False, False), ("0M 5M", "picked", 1, True, True)
    key = lambda *plan: [(plan[n][0], sum(bars for _, bars in rounds)) for n, _, rounds in ms.by_role(plan, {"v": v, "s": s, "c": c})]  # noqa: E731
    assert key(("s", 48)) == key(("s", 24), ("s", 24)) == [("s", 48)]                     # one solo
    assert key(("v", 12), ("s", 12), ("v", 12)) == [("v", 12), ("s", 12), ("v", 12)]
    assert key(("v", 24)) == key(("v", 12), ("v", 12)) == [("v", 12), ("v", 12)]          # two verses
    assert key(("c", 8), ("c", 8), ("s", 12)) == [("c", 16), ("s", 12)]                   # the same words twice
    _, _, _, truth = ms.song((100, 4, {"v": v, "s": s}, "v24 s12 s12"), 1)
    assert [p for _, _, p in truth] == ["v", "v", "s"] and all(a[1] == pytest.approx(b[0]) for a, b in zip(truth, truth[1:]))


def test_a_verse_and_a_chorus_are_not_one_long_cycle(made):
    """Together they come back every 31 seconds, as a slow twelve-bar blues does."""
    heard = sections._hear(made[0], np)
    assert sections._find_loops(sections._patterns(heard.notes, np), np)[0] == []


@pytest.mark.parametrize("which", ms.NONE)
def test_nothing_clear_is_no_parts(which):
    assert sections.find_in(*ms.nothing(which, 1)) == []


def test_too_short_or_empty():
    noise = np.random.default_rng(0).normal(0, .1, 5 * ms.SR)
    assert sections.find_in({"Other": noise}) == sections.find_in({"Other": np.zeros(0)}) == sections.find_in({}) == []


def test_repeated_lines_show_where_a_part_starts():
    text = ["one two three four", "five six seven eight", "nine ten eleven twelve", "red blue green black",
            "One, two, three four", "five six seven eight!", "all new words here"]
    lines = [{"start": 10.0 * i, "end": 10.0 * i + 5, "text": t} for i, t in enumerate(text)]
    same = sections._repeats(lines, np)
    assert sorted(set(sections._word_edges(lines, same))) == [0.0, 20.0, 40.0, 60.0]
    assert not sections._repeats([{"text": "Oh yeah"}, {"text": "oh yeah"}], np).any()  # too short to say anything


def test_letters_are_neutral():
    assert [sections.letter(n) for n in (0, 1, 25, 26, 27, 52)] == ["A", "B", "Z", "AA", "AB", "BA"]


# --- in the project ---

@pytest.fixture
def stems(tmp_path, monkeypatch, made):
    """A folder of stems, with a stand-in for ffmpeg that gives the made song."""
    import setlist_split
    import song_tuning
    import usage_notice

    folder = tmp_path / "stems"
    folder.mkdir()
    for name in ("vocals", "drums", "other"):
        (folder / f"{name}.wav").write_bytes(b"")
    (tmp_path / "Song.wav").write_bytes(b"")
    (folder / "lyrics.json").write_text(json.dumps({"segments": made[1]}))
    monkeypatch.setattr(setlist_split, "load_mono_audio", lambda path, rate=None: made[0][Path(path).stem.capitalize()])
    monkeypatch.setattr(song_tuning, "hear", lambda *a, **k: (song_tuning.Tuning(None, why="test"), song_tuning.song_key.Guess(None, why="test")))
    monkeypatch.setattr(usage_notice, "ensure_accepted", lambda: None)
    monkeypatch.setattr(reaper_project, "media_duration", lambda path: 64.0)
    monkeypatch.setattr(sections, "make", REAL_MAKE)
    return folder


def run(stems, *options):
    return riffkit.run([str(stems.parent / "Song.wav"), "--stems", str(stems), "--no-lyrics", *options])


def names(stems):
    return [part.name for part in sections.regions_in(stems / "Song.RPP")]


def test_a_run_puts_regions_in_the_project(stems, capsys):
    assert run(stems) == 0
    assert names(stems) == ["A", "B", "A", "B"] and "Sections: 4 regions, A B A B. A suggestion" in capsys.readouterr().out
    assert [p.name for p in stems.glob("*.part")] == []


def test_regions_are_written_as_reaper_writes_them(stems):
    run(stems)
    lines = (stems / "Song.RPP").read_text().splitlines()
    rows = [i for i, line in enumerate(lines) if line.startswith("  MARKER ")]
    assert len(rows) == 8 and rows == list(range(rows[0], rows[0] + 8)) and lines[rows[-1] + 1].startswith("  <TRACK ")
    assert re.fullmatch(r"  MARKER 1 \d+\.\d{3} A 1 0 1 B \{[0-9A-F-]{36}\} 0", lines[rows[0]])
    assert re.fullmatch(r'  MARKER 1 \d+\.\d{3} "" 1', lines[rows[1]])


def test_the_rest_of_the_project_is_the_same(stems):
    def lines():
        return [re.sub(r"\{[0-9A-F-]{36}\}", "", line) for line in (stems / "Song.RPP").read_text().splitlines()
                if not line.startswith("  MARKER ")]

    run(stems, "--no-sections")
    without = lines()
    (stems / "Song.RPP").unlink()
    run(stems)
    assert lines() == without and names(stems)


def test_no_sections(stems, capsys):
    assert run(stems, "--no-sections") == 0
    assert names(stems) == [] and "Sections:" not in capsys.readouterr().out


def test_the_beats_are_used_when_they_are_there(stems, made):
    (stems / "beats.json").write_text(json.dumps({"version": 1, "steady": True, "beats": [
        {"time": round(d, 2), "beat": 1} for d in made[2]]}))
    run(stems)
    found = sections.regions_in(stems / "Song.RPP")
    assert found and all(min(abs(start - round(d, 2)) for d in made[2]) < 0.001 for start in starts(found))


# As REAPER 7.45 saved them, with a marker, quote marks, and a region without a name.
SAVED = """\
  MARKER 1 1.5 A 1 0 1 B {9FE8DB6F-8FC7-6CCB-8729-C810EF11F269} 0
  MARKER 1 12.25 "" 1
  MARKER 1 5 mark 0 0 1 B {5330FF1F-D212-07BF-93E7-A0AE53F556F7} 0
  MARKER 3 30 "My chorus" 1 0 1 B {E0C1C519-090F-F424-A516-AEB03C0AFD81} 0
  MARKER 3 41.123456789 "" 1
  MARKER 4 41.2 "" 1 0 1 B {CF7609B8-49F9-1412-2AF2-96BD0FF9192A} 0
  MARKER 4 50 "" 1
  MARKER 5 50 'say "hi"' 1 0 1 B {D886D6A9-6A2D-AE22-F3B7-DC89984246EF} 0
  MARKER 5 60 "" 1
"""


@pytest.mark.parametrize("newline", ["\n", "\r\n"])
def test_a_rerun_keeps_what_the_user_changed(stems, capsys, newline):
    (stems / "Song.RPP").write_bytes(f"<REAPER_PROJECT 0.1\n{SAVED}  <TRACK\n  >\n>\n".replace("\n", newline).encode())
    for options in ([], ["--no-sections"]):
        run(stems, *options)
        text = (stems / "Song.RPP").read_text()
        assert SAVED in text and text.count("MARKER") == 9 and "kept the regions" in capsys.readouterr().out
    assert sections.regions_in(stems / "Song.RPP") == [
        (1.5, 12.25, "A"), (30, 41.123456789, "My chorus"), (41.2, 50, ""), (50, 60, 'say "hi"')]


def test_a_marker_is_kept_and_isnt_a_region(stems):
    marker = "  MARKER 1 5 mark 0 0 1 B {5330FF1F-D212-07BF-93E7-A0AE53F556F7} 0\n"
    (stems / "Song.RPP").write_text(f"<REAPER_PROJECT 0.1\n{marker}  <TRACK\n  >\n>\n")
    run(stems)
    assert marker in (stems / "Song.RPP").read_text() and names(stems) == ["A", "B", "A", "B"]


def test_a_failure_leaves_a_finished_project(stems, monkeypatch, capsys):
    monkeypatch.setattr(sections, "find_in", lambda *a: 1 / 0)
    assert run(stems) == 0
    assert "<TRACK" in (stems / "Song.RPP").read_text() and "Sections: not found, division by zero" in capsys.readouterr().out


def test_unusable_lyrics_and_beats_are_left_out(stems):
    (stems / "lyrics.json").write_text('{"segments": [{"text": "no times"}]}')
    (stems / "beats.json").write_text("oops")
    run(stems)
    assert len(names(stems)) >= 2


def test_the_wheel_has_the_module():
    assert '"sections.py"' in (ROOT / "pyproject.toml").read_text(encoding="utf-8")


# --- scripts/score_sections.py ---

def test_edges_leave_out_the_ends_of_the_song():
    assert ss.edges([(1, 10), (10.4, 20), (25, 30)]) == [10, 20, 25] and ss.edges([(1, 10)]) == []


def test_each_edge_counts_once():
    score = ss.compare([10, 14, 40], [12, 13, 44, 60])
    assert (score.marked, score.ours, score.near) == (3, 4, 2) and score.rows == [(10, 12), (14, 13), (40, None)]


def test_the_score(stems, capsys):
    marks = [Section(1, 17, "verse"), Section(17, 40, "x"), Section(40, 48, "y"), Section(48, 64, "z")]
    text = "\n".join(sections.region_lines(marks))
    (stems / "Song.RPP").write_text(f"<REAPER_PROJECT 0.1\n{text}\n  <TRACK\n  >\n>\n")
    before = (stems / "Song.RPP").read_bytes()
    assert ss.main([str(stems)]) == 0
    out = capsys.readouterr().out
    assert "2 of your 3 edges (67%)" in out and "2 of Riffkit's 3 edges (67%)" in out and "0:40.0  Riffkit: none near" in out
    assert (stems / "Song.RPP").read_bytes() == before


def test_it_refuses_to_score_riffkits_own_regions(stems, capsys):
    run(stems)
    assert ss.main([str(stems)]) == 2 and "Riffkit's own suggestions" in capsys.readouterr().err


def test_no_regions_to_score(stems, tmp_path, capsys):
    run(stems, "--no-sections")
    assert ss.main([str(stems)]) == 2 and "no two regions" in capsys.readouterr().err
    assert ss.main([str(tmp_path / "gone.RPP")]) == 2
