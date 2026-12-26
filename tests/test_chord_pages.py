"""Chords in the project, on the TV and phone pages, and in a shifted song."""
import json
import re
import subprocess
from pathlib import Path

import pytest

import chords
import reaper_project as rp
import song_pages as sp
import song_tuning
from test_follow_song import NODE, PAGES, make, needs_node  # noqa: F401  (make is a fixture)

FOUND = [chords.Chord(*c) for c in [(0, 2, "N"), (2, 4, "F#m"), (4, 6, "Bb"), (6, 8, "C/E"), (8, 9, "N")]]


def track(rpp: Path, name="Chords"):
    """(start, length, text) for each item on that track, None without the track."""
    blocks = [b for b in rpp.read_text(encoding="utf-8").split("  <TRACK ")[1:] if f'NAME "{name}"' in b]
    if not blocks:
        return None
    [block] = blocks
    return [(float(a), float(b), c) for a, b, c in re.findall(r"POSITION (\S+)\n +LENGTH (\S+)\n(?:.*\n)*? +\|(.*)\n", block)]


def names(rpp):
    return [text for _, _, text in track(rpp)]


# --- the track ---------------------------------------------------------------

@pytest.fixture
def stems(tmp_path):
    for name in ("vocals", "drums", "bass"):
        (tmp_path / f"{name}.wav").touch()
    return tmp_path


def write(stems, **more):
    return rp.write_reaper_project(stems / "S.RPP", stems, length_seconds=9, **more)


def test_one_text_item_for_each_chord(stems):
    rpp = write(stems, chords=FOUND, lyrics=[{"start": 1, "end": 2, "text": "la"}])
    assert track(rpp) == [(2, 2, "F#m"), (4, 2, "Bb"), (6, 2, "C/E")]
    order = re.findall(r'^    NAME "(.*)"', rpp.read_text(), re.M)
    assert order == ["Vocals", "Lyrics", "Chords", "Drums", "Bass"]


def test_without_a_vocals_stem_it_comes_first(stems):
    (stems / "vocals.wav").unlink()
    rpp = write(stems, chords=FOUND, lyrics=[{"start": 1, "end": 2, "text": "la"}])
    assert re.findall(r'^    NAME "(.*)"', rpp.read_text(), re.M) == ["Lyrics", "Chords", "Drums", "Bass"]


@pytest.mark.parametrize("none", [(), [], [chords.Chord(0, 9, "N")]])
def test_without_a_chord_the_project_is_as_before(stems, none):
    ids = lambda rpp: re.sub(r"\{[0-9A-F-]{36}\}", "", rpp.read_text())
    assert ids(write(stems, chords=none)) == ids(write(stems))


# --- names in another key ----------------------------------------------------

@pytest.mark.parametrize("before, up, after", [
    ("G D/F# Em7 C", 2, "A E/G# F#m7 D"),
    ("G D/F# Em7 C", -2, "F C/E Dm7 Bb"),
    ("E B C#m A", 1, "F C Dm Bb"),
    ("F C Dm Bb", 1, "F# C# D#m B"),            # one key's names, not F# next to Db
    ("C F G", 1, "Db Gb Ab"),
    ("Am Dm E7 N", 3, "Cm Fm G7 N"),
    ("Cmaj7 Fsus4 Gdim Bbadd9", 12, "Cmaj7 Fsus4 Gdim Bbadd9"),
    ("Cmaj7 Fsus4 Gm7b5 C7#9", 2, "Dmaj7 Gsus4 Am7b5 D7#9"),
    ("Db C#m", 0, "Db C#m"),
    ("Break <b>G</b> ? G", 2, "Break <b>G</b> ? A"),   # only whole names
    ("", 2, ""),
])
def test_transposed(before, up, after):
    assert " ".join(chords.transposed(before.split(), up)) == after


@pytest.mark.parametrize("pitch, wanted", [(0, "F#m Bb C/E"), (0.4, "F#m Bb C/E"), (-0.4, "F#m Bb C/E"), (2.3, "G#m C D/F#")])
def test_a_shifted_project_has_the_names_you_hear(stems, pitch, wanted):
    assert " ".join(names(write(stems, chords=FOUND, pitch=pitch))) == wanted


# --- a run, and riffkit shift-pitch afterwards -------------------------------

def on_pages(make, folder):  # noqa: F811
    return json.loads((make.songs / sp.stored_lyrics_file(folder / "Song.RPP")).read_text(encoding="utf-8"))


@pytest.fixture
def found(monkeypatch):
    monkeypatch.setattr(chords, "make", lambda audio, stems, again=False: (chords.write(stems / "chords.json", FOUND), FOUND)[1])


def test_a_run_puts_them_everywhere(make, found):  # noqa: F811
    song = make("a", "la")
    assert names(song / "Song.RPP") == ["F#m", "Bb", "C/E"] and track(song / "Song.RPP", "Lyrics")
    doc = on_pages(make, song)
    assert [c["name"] for c in doc["chords"]] == ["N", "F#m", "Bb", "C/E", "N"] and doc["segments"][0]["text"] == "la"
    assert [c.name for c in chords.read(song / "chords.json")][1] == "F#m"


def test_a_song_without_lyrics_still_shows_its_chords(make, found):  # noqa: F811
    song = make("a", "la", "--no-lyrics")
    doc = on_pages(make, song)
    assert doc["segments"] == [] and doc["title"] == "Song" and len(doc["chords"]) == 5
    assert track(song / "Song.RPP", "Lyrics") is None


def test_a_song_without_chords_is_as_before(make):  # noqa: F811
    song = make("a", "la")
    assert track(song / "Song.RPP") is None and set(on_pages(make, song)) == {"segments", "title"}
    song = make("b", "la", "--no-lyrics")
    assert sp.stored_lyrics_file(song / "Song.RPP") is None


def test_no_chords_leaves_out_the_ones_from_an_earlier_run(make, found):  # noqa: F811
    make("a", "la")
    song = make("a", "la", "--no-chords")
    assert track(song / "Song.RPP") is None and "chords" not in on_pages(make, song)


def test_correcting_the_lyrics_keeps_the_chords_on_the_pages(make, found, tmp_path):  # noqa: F811
    import lyrics_edit

    song = make("a", "one", "--shift-pitch", "2")
    (song / lyrics_edit.EDIT_NAME).write_text("[00:01.00] two\n", encoding="utf-8")
    lyrics_edit.apply_edit_file(song, tmp_path / "www", 8080)
    doc = on_pages(make, song)
    assert doc["segments"][0]["text"].strip() == "two" and doc["chords"][1]["name"] == "G#m"


def test_shift_pitch_moves_the_names(make, found):  # noqa: F811
    song = make("a", "la", "--shift-pitch", "1")
    rpp = song / "Song.RPP"

    def shifted(by):
        if by is not None:
            assert song_tuning.main([str(song), by]) == 0
        on_page = [c["name"] for c in on_pages(make, song)["chords"] if c["name"] != "N"]
        assert on_page == names(rpp)
        return " ".join(on_page)

    assert shifted(None) == "Gm B C#/F"
    assert shifted("2") == "G#m C D/F#"     # counted from the recording
    assert shifted("0.4") == "F#m Bb C/E"   # less than half a semitone: the names stay
    assert shifted("0") == "F#m Bb C/E"
    assert [c.name for c in chords.read(song / "chords.json")] == [c.name for c in FOUND]  # as recorded


def test_names_changed_in_reaper_are_moved_from_there(make, found):  # noqa: F811
    song = make("a", "la")
    rpp = song / "Song.RPP"
    rpp.write_text(rpp.read_text(encoding="utf-8").replace("|Bb", "|A7").replace("|C/E", "|tacet"), encoding="utf-8")
    assert song_tuning.main([str(song), "2"]) == 0
    assert names(rpp) == ["G#m", "B7", "tacet"]
    assert track(rpp, "Lyrics")[0][2] == "la"


def test_lyrics_that_look_like_a_chord_are_left_alone(make, found):  # noqa: F811
    song = make("a", "A")
    song_tuning.main([str(song), "2"])
    assert track(song / "Song.RPP", "Lyrics")[0][2] == "A"


# --- the pages' logic --------------------------------------------------------

def chord_script(page):
    m = re.search(r'<script id="chord-math">(.*?)</script>', (PAGES / page).read_text(encoding="utf-8"), re.S)
    assert m, f"{page} has no <script id=\"chord-math\">"
    return m.group(1)


def js(expression):
    result = subprocess.run([NODE], input=chord_script("karaoke.html") + f"\nprocess.stdout.write(JSON.stringify({expression}));",
                            capture_output=True, text=True, timeout=30, encoding="utf-8")
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def test_both_pages_have_the_same_chord_script():
    assert chord_script("karaoke.html") == chord_script("remote.html")


@needs_node
def test_the_chord_now_and_the_next_one():
    doc = json.dumps({"chords": [{"start": c.start, "end": c.end, "name": c.name} for c in reversed(FOUND)]})
    at = js(f"[0, 2, 3.9, 4, 7, 8.5, 99].map((t) => chordsAt(chordsFromDoc({doc}), t))")
    assert [(a["now"], a["next"]) for a in at] == [
        ("", "F#m"), ("F#m", "Bb"), ("F#m", "Bb"), ("Bb", "C/E"), ("C/E", ""), ("", ""), ("", "")]


@needs_node
def test_a_file_without_chords_or_with_odd_ones():
    odd = [None, 3, {"start": 1, "end": 2}, {"start": 1, "end": 2, "name": 5}, {"start": 2, "end": 1, "name": "G"}, {"start": 1, "end": 2, "name": " "}]
    assert js(f"[{{}}, {{chords: null}}, {{chords: 'G'}}, {{chords: {json.dumps(odd)}}}].map(chordsFromDoc)") == [[], [], [], []]
    assert js("chordsAt([], 3)") == {"now": "", "next": ""}


@pytest.mark.parametrize("page", ["karaoke.html", "remote.html"])
def test_names_are_only_ever_shown_as_text(page):
    text = (PAGES / page).read_text(encoding="utf-8")
    assert all(re.search(r"innerHTML = \"\"", line) for line in text.splitlines() if "innerHTML" in line)
    assert "insertAdjacentHTML" not in text and "outerHTML" not in text
