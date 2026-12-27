"""The TV and phone pages follow the project open in REAPER: the value stored
in the .RPP, the files in songs/, and the pages' own logic, run with Node."""
import json
import re
import shutil
import subprocess
from pathlib import Path
from unittest.mock import patch

import pytest

import lyrics_edit
import reaper_project
import riffkit
import riffkit_setup
import song_pages as sp
import usage_notice

PAGES = Path(__file__).resolve().parent.parent / "karaoke-display"
NODE = shutil.which("node")
needs_node = pytest.mark.skipif(NODE is None, reason="Node is needed to run the page's JavaScript")


# --- names and the stored value ----------------------------------------------

def test_same_title_different_files_and_the_same_song_keeps_its_own(tmp_path):
    a, b = tmp_path / "one" / "Hey Joe.RPP", tmp_path / "two" / "Hey Joe.RPP"
    assert sp.lyrics_file_name(a) != sp.lyrics_file_name(b)
    assert sp.lyrics_file_name(a) == sp.lyrics_file_name(tmp_path / "x" / ".." / "one" / "Hey Joe.RPP")
    assert sp.lyrics_file_name(a).startswith("Hey-Joe-")


@pytest.mark.parametrize("title", ["../../etc/x", "夜", 'a"b\tc', "Ünï", "x" * 300, "..", "a;b,c?d#e%2f"])
def test_names_are_always_plain(title, tmp_path):
    name = sp.lyrics_file_name(tmp_path / (title.replace("/", "_") + ".RPP"))
    assert sp.LYRICS_FILE_RE.fullmatch(name) and len(name) < 90


def test_the_project_stores_the_name_the_way_reaper_does(tmp_path):
    (tmp_path / "vocals.wav").touch()
    rpp = tmp_path / "S.RPP"
    reaper_project.write_reaper_project(rpp, tmp_path, length_seconds=5, lyrics_file="S-0123456789.json")
    text = rpp.read_text(encoding="utf-8")
    assert text.endswith('  <EXTSTATE\n    <RIFFKIT\n      LYRICS "S-0123456789.json"\n    >\n  >\n>\n')
    assert sp.stored_lyrics_file(rpp) == "S-0123456789.json"
    reaper_project.write_reaper_project(rpp, tmp_path, length_seconds=5)
    assert "EXTSTATE" not in rpp.read_text(encoding="utf-8") and sp.stored_lyrics_file(rpp) is None


def test_reads_what_reaper_saved_and_refuses_a_path(tmp_path):
    rpp = tmp_path / "S.RPP"
    saved = '<REAPER_PROJECT\r\n  <EXTSTATE\r\n    <OTHER\r\n      K v\r\n    >\r\n    <RIFFKIT\r\n      LYRICS {}\r\n    >\r\n  >\r\n>\r\n'
    for value, name in (('"a-1.json"', "a-1.json"), ("a-1.json", "a-1.json"), ('"../a.json"', None),
                        ('"http://x/a.json"', None)):
        rpp.write_text(saved.format(value), encoding="utf-8", newline="")
        assert sp.stored_lyrics_file(rpp) == name
    with pytest.raises(ValueError):
        sp.project_block("../x.json")


# --- making a song, making it again, correcting it ---------------------------

@pytest.fixture
def make(tmp_path, monkeypatch):
    """Run riffkit on out/<folder>/Song with stand-ins; words are what is 'heard'."""
    songs = tmp_path / "www" / "songs"
    songs.mkdir(parents=True)
    monkeypatch.setattr(riffkit_setup, "songs_folder", lambda: songs if songs.is_dir() else None)
    monkeypatch.setattr(usage_notice, "ensure_accepted", lambda: None)

    def run(folder, words, *options):
        audio = tmp_path / folder / "Song.mp3"
        audio.parent.mkdir(exist_ok=True)
        audio.touch()

        def separate(audio_file, output_dir, model=None, device="auto"):
            stems = output_dir / "m" / audio_file.stem
            stems.mkdir(parents=True, exist_ok=True)
            (stems / "vocals.wav").touch()
            return stems

        def hear(vocals, output, model="medium"):
            Path(output).write_text(json.dumps({"segments": [{"start": 1, "end": 2, "text": words}]}))
            return True

        with patch("riffkit.separate_stems", side_effect=separate), \
             patch("riffkit.transcribe_vocals", side_effect=hear), \
             patch("reaper_project.media_duration", return_value=9.0):
            assert riffkit.run([str(audio), "--output", str(tmp_path / folder), "--lyrics-from", "hear", *options]) == 0
        return tmp_path / folder / "m" / "Song"

    run.songs = songs
    return run


def shown(make, folder):
    """The words the pages would load for this song's project."""
    doc = json.loads((make.songs / sp.stored_lyrics_file(folder / "Song.RPP")).read_text(encoding="utf-8"))
    return doc["title"], [s["text"].strip() for s in doc["segments"]]


def test_two_songs_with_one_title_and_a_second_run(make):
    one, two = make("a", "first"), make("b", "second")
    assert shown(make, one) == ("Song", ["first"]) and shown(make, two) == ("Song", ["second"])
    make("a", "first again")
    assert shown(make, one)[1] == ["first again"] and shown(make, two)[1] == ["second"]
    assert len(list(make.songs.iterdir())) == 2  # nothing left over


def test_corrections_reach_the_pages_and_survive_a_second_run(make, tmp_path, capsys):
    song = make("a", "hello whirled")
    lyrics_edit.write_edit_file(song)
    edit = song / lyrics_edit.EDIT_NAME
    edit.write_text(edit.read_text(encoding="utf-8").replace("whirled", "world"), encoding="utf-8")
    lyrics_edit.apply_edit_file(song, tmp_path / "www", 8080)
    assert shown(make, song) == ("Song", ["hello world"])
    assert len(list(make.songs.iterdir())) == 1
    edit.unlink()  # the mark in lyrics.json is enough
    make("a", "hello whirled")
    assert shown(make, song)[1] == ["hello world"]
    assert "|hello world" in (song / "Song.RPP").read_text(encoding="utf-8")
    assert "kept the ones you corrected" in capsys.readouterr().out
    (song / "lyrics.json").unlink()  # the way to start again
    make("a", "new")
    assert shown(make, song)[1] == ["new"]


def test_a_hand_made_copy_is_still_updated_too(make, tmp_path):
    song = make("a", "one")
    (make.songs / "mine.json").write_bytes((song / "lyrics.json").read_bytes())
    (song / lyrics_edit.EDIT_NAME).write_text("[00:01.00] two\n", encoding="utf-8")
    lyrics_edit.apply_edit_file(song, tmp_path / "www", 8080)
    assert shown(make, song)[1] == ["two"] and "two" in (make.songs / "mine.json").read_text(encoding="utf-8")


def test_without_setup_reaper_the_project_is_still_made(make, capsys):
    make.songs.rmdir()
    song = make("a", "words")
    assert sp.stored_lyrics_file(song / "Song.RPP") and not make.songs.exists()
    assert "setup-reaper" in capsys.readouterr().out


def test_a_web_root_choice_is_remembered(tmp_path, monkeypatch):
    monkeypatch.undo()  # the real songs_folder
    monkeypatch.setattr(usage_notice, "config_dir", lambda *a, **k: tmp_path / "config")
    monkeypatch.setattr(riffkit_setup, "reaper_resource_dir", lambda *a, **k: tmp_path / "REAPER")
    assert riffkit_setup.songs_folder() is None
    root = tmp_path / "portable" / "reaper_www_root"
    assert riffkit_setup.main(["setup-reaper", "--web-root", str(root)]) == 0
    assert riffkit_setup.songs_folder() == root / "songs"
    assert riffkit_setup.main(["setup-reaper"]) == 0
    assert riffkit_setup.songs_folder() == tmp_path / "REAPER" / "reaper_www_root" / "songs"


# --- the pages' logic --------------------------------------------------------

def follow_script(page: str) -> str:
    m = re.search(r'<script id="follow-song">(.*?)</script>', (PAGES / page).read_text(encoding="utf-8"), re.S)
    assert m, f"{page} has no <script id=\"follow-song\">"
    return m.group(1)


def test_both_pages_have_the_same_follow_script():
    assert follow_script("karaoke.html") == follow_script("remote.html")


def node(body: str):
    result = subprocess.run([NODE, "-e", follow_script("karaoke.html") + body],
                            capture_output=True, text=True, timeout=30, encoding="utf-8")
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


@needs_node
def test_song_in_reapers_answer():
    ask = lambda *a: node(f"process.stdout.write(JSON.stringify({json.dumps(a)}.map((t) => songInAnswer(t) ?? null)))")
    line = "PROJEXTSTATE\triffkit\tlyrics\t"
    assert ask("TRANSPORT\t1\t2.5\n" + line + "a-1.json\n", line + "a-1.json\r\n") == ["a-1.json"] * 2
    assert ask(line + "\n", line) == ["", ""]                       # not a riffkit project
    assert ask("", "TRANSPORT\t1\t2.5\n", "<html>") == [None] * 3   # no answer: change nothing
    bad = ["../x.json", "a/b.json", "http://x/a.json", "//x/a.json", "a%2fb.json", "a.json?x", "a.txt", ".json", "a\\b.json"]
    assert ask(*[line + b for b in bad]) == [""] * len(bad)


FOLLOWER = """
const log = []; let now = 0; const waiting = [];
const saw = songFollower({
  read: (s) => new Promise((ok, no) => waiting.push({ s, ok, no })), time: () => now,
  changed: (s) => log.push("changed " + s), loaded: (d, s) => log.push("loaded " + s + " " + d),
  missing: (s) => log.push("missing " + s) });
const tick = () => new Promise((r) => setTimeout(r, 0));
(async () => { %s; process.stdout.write(JSON.stringify(log)); })();
"""


@needs_node
@pytest.mark.parametrize("steps, log", [
    # loads once, however often it is seen, and failed answers change nothing
    ("saw('a'); saw('a'); waiting[0].ok(1); await tick(); now = 9999; saw('a'); saw(undefined); saw('a')",
     ["changed a", "loaded a 1"]),
    # a project without lyrics takes the old song down, once
    ("saw('a'); waiting[0].ok(1); await tick(); saw(''); saw('')", ["changed a", "loaded a 1", "changed "]),
    # lyrics that arrive after the next song was opened are dropped
    ("saw('a'); saw('b'); waiting[1].ok(2); await tick(); waiting[0].ok(1); await tick()",
     ["changed a", "changed b", "loaded b 2"]),
    # there and back: the song's lyrics show once, from whichever read is first
    ("saw('a'); saw('b'); saw('a'); waiting[0].ok(1); await tick(); waiting[2].ok(3); await tick()",
     ["changed a", "changed b", "changed a", "loaded a 1"]),
    # a failed read is tried again after 2 s, not before
    ("saw('a'); waiting[0].no(0); await tick(); now = 100; saw('a'); now = 2100; saw('a'); waiting[1].ok(5); await tick()",
     ["changed a", "missing a", "loaded a 5"]),
])
def test_following(steps, log):
    assert node(FOLLOWER % steps) == log


@needs_node
def test_answers_out_of_order_are_ignored():
    assert node("const o = answerOrder(); const a = o.next(), b = o.next(), c = o.next();"
                "process.stdout.write(JSON.stringify([o.isNewest(b), o.isNewest(a), o.isNewest(c)]))") == [True, False, True]
