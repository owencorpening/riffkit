"""A song's tracks put into a project the user already has (add_tracks.py), and the
REAPER action for it, run in Lua with a stand-in for REAPER."""
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

import add_tracks as at
import chords_edit
import midi_tracks
import reaper_project as rp
import riffkit
import riffkit_batch as rb
import riffkit_setup as rs
import usage_notice
from tests.test_my_part import run
from tests.test_reaper_action import load

GIG = """<REAPER_PROJECT 0.1 "7.45/linux-x86_64" 1
  TEMPO 93 4 4
  CURSOR 12.5
  <TEMPOENVEX
    PT 0 93 0
  >
  MARKER 1 4 Verse 0
  <TRACK {AAAAAAAA-0000-0000-0000-000000000001}
    NAME vocals
    MUTESOLO 0 0 0
    <FXCHAIN
      BYPASS 0 0 0
    >
    <ITEM
      POSITION 3
      NAME "NAME in an item"
      <SOURCE WAVE
        FILE "my take.wav"
      >
    >
  >
  <TRACK {AAAAAAAA-0000-0000-0000-000000000002}
    NAME "Bass MIDI"
  >
  <EXTENSIONS
  >
>
"""


@pytest.fixture(autouse=True)
def _notice(tmp_path_factory, monkeypatch):
    folder = tmp_path_factory.mktemp("config")
    monkeypatch.setattr(usage_notice, "config_dir", lambda *a, **k: folder)
    usage_notice._record(folder)


def tracks(text: str) -> dict[str, str]:
    lines = text.splitlines()
    return {name: "\n".join(lines[a:b + 1]) for a, b, name in chords_edit._tracks(lines)}


@pytest.fixture
def song(tmp_path):
    """A finished song with everything a project can have."""
    folder = tmp_path / "songs" / ("It's a Söng" if sys.platform == "win32" else "It's a \"Söng\"")
    folder.mkdir(parents=True)
    for name in ("vocals", "drums", "bass", "other"):
        (folder / f"{name}.wav").touch()
    (tmp_path / "mix.mp3").touch()
    return rp.write_reaper_project(
        folder / "Song.RPP", folder, original=tmp_path / "mix.mp3", length_seconds=20, pitch=-1,
        lyrics=[{"start": 1, "end": 2, "text": "la > <la"}], my_part=["Bass"],
        midi={"Bass": [midi_tracks.Note(1.0, 1.5, 40, 90)]}, beats=[(n / 2, n % 4 + 1) for n in range(40)],
        chords=[(0, 4, "A"), (4, 8, "E")])


@pytest.fixture
def gig(tmp_path):
    path = tmp_path / "gig" / "Gig.RPP"
    path.parent.mkdir()
    path.write_text(GIG, encoding="utf-8", newline="")
    return path


# --- names ---

@pytest.mark.parametrize("names, existing, new", [
    (["Vocals", "Drums"], [], ["Vocals", "Drums"]),
    (["Vocals", "Drums"], ["vocals ", "VOCALS 2"], ["Vocals 3", "Drums"]),
    (["Guitar", "Guitar 2"], ["Guitar"], ["Guitar 2", "Guitar 3"]),
    (["Guitar", "Guitar 2"], ["Guitar 2"], ["Guitar", "Guitar 3"]),
    (["Bass", "Bass MIDI"], ["Bass"], ["Bass 2", "Bass 2 MIDI"]),
    (["Bass", "Bass MIDI"], ["Bass MIDI"], ["Bass 2", "Bass 2 MIDI"]),
    (["Bass MIDI"], ["Bass MIDI"], ["Bass 2 MIDI"]),
    (["Lyrics", "Chords", "Original"], ["Lyrics", "Original"], ["Lyrics 2", "Chords", "Original 2"]),
    (["Click"], [], ["Click 2"]),
    (["Click"], ["Click", "Click 2"], ["Click 3"]),
])
def test_names_that_are_free(names, existing, new):
    assert at.free_names(names, existing) == new


@pytest.mark.skipif(not shutil.which("node"), reason="needs Node")
def test_the_phone_finds_every_new_track_and_no_count_in(song):
    page = (rs.PAGES_DIR / "remote.html").read_text(encoding="utf-8")
    logic = "\n".join(re.findall(r"^(?:const MUTE_TRACKS = .*?^\];|function (?:muteButtons|hasCountIn)\(.*?^\})", page, re.M | re.S))
    names = ["vocals", "Bass"] + [name for name, _ in at.song_tracks(song, ["vocals", "Bass"], 0)]
    found = [{"index": i, "name": name} for i, name in enumerate(names)]
    out = subprocess.run(["node", "-e", f"{logic}\nconst t = {json.dumps(found)};"
                          "console.log(JSON.stringify([muteButtons(t), hasCountIn(t)]))"],
                         capture_output=True, text=True, encoding="utf-8", check=True).stdout
    buttons, count_in = json.loads(out)
    assert {b["label"]: names[b["index"]] for b in buttons} == {
        "Vocals": "vocals", "Vocals 2": "Vocals 2", "Drums": "Drums", "Bass": "Bass", "Bass 2": "Bass 2",
        "Other": "Other", "Click 2": "Click 2", "Original mix": "Original"}
    assert count_in is False


# --- the text ---

def test_only_adds_lines_after_the_last_track(song, gig):
    at.add(song, gig, 10.0)
    text = gig.read_text(encoding="utf-8")
    before, after = GIG.split("  <EXTENSIONS")
    assert text.startswith(before) and text.endswith("  <EXTENSIONS" + after)
    assert list(tracks(text)) == ["vocals", "Bass MIDI", "Vocals 2", "Lyrics", "Chords", "Drums", "Bass 2",
                                  "Bass 2 MIDI", "Other", "Original", "Click 2"]
    assert text.count("<") == text.count("\n>") + len(re.findall(r"^\s+>$", text, re.M)) + 1  # the lyric has one


def test_items_move_and_keep_the_rest(song, gig):
    at.add(song, gig, 10.0)
    old, new = tracks(song.read_text(encoding="utf-8")), tracks(gig.read_text(encoding="utf-8"))
    positions = lambda text: [float(p) for p in re.findall(r"POSITION (\S+)", text)]
    assert positions(new["Lyrics"]) == [11.0] and "|la > <la" in new["Lyrics"]
    assert positions(new["Chords"]) == [10.0, 14.0]
    for name in ("Vocals", "Bass", "Bass MIDI", "Drums"):
        added = new[{"Vocals": "Vocals 2", "Bass": "Bass 2", "Bass MIDI": "Bass 2 MIDI"}.get(name, name)]
        assert positions(added) == [10.0]
        for line in ("LENGTH", "PLAYRATE", "E ", "IGNTEMPO"):
            pick = lambda text: [l.strip() for l in text.splitlines() if l.strip().startswith(line)]
            assert pick(added) == pick(old[name])
    muted = [name for name, text in new.items() if "MUTESOLO 1" in text]
    assert muted == ["Bass 2", "Original", "Click 2"]
    assert all("\n    BEAT 0\n" in new[name] for name in list(new)[2:])


def test_files_are_found_from_the_other_project(song, gig):
    at.add(song, gig, 0.0)
    files = [m[3] for m in map(at._FILE.match, gig.read_text(encoding="utf-8").splitlines()) if m]
    assert files.pop(0) == "my take.wav" and len(files) == 6
    assert not any(Path(f).is_absolute() for f in files)
    assert all((gig.parent / f).is_file() for f in files)
    whole = "\n".join(text for _, text in at.song_tracks(song, [], 0))  # for the action
    files = [m[3] for m in map(at._FILE.match, whole.splitlines()) if m]
    assert len(files) == 6 and all(Path(f).is_absolute() and Path(f).is_file() for f in files)


def test_every_id_is_new(song, gig):
    at.add(song, gig, 0.0)
    at.add(song, gig, 30.0)
    ids = re.findall(r"\{[0-9A-F-]{36}\}", gig.read_text(encoding="utf-8"))
    assert len(ids) == len(set(ids)) and not set(ids) & set(re.findall(r"\{[0-9A-F-]{36}\}", song.read_text(encoding="utf-8")))


def test_from_a_song_project_reaper_saved(song, tmp_path):
    """Effects, sends, solo, folders and groups can touch the user's tracks, so
    they stay behind, and so do tracks of the user's own."""
    text = song.read_text(encoding="utf-8")
    text = text.replace("    MUTESOLO 0 0 0\n", "    MUTESOLO 0 2 0\n    ISBUS 1 1\n    AUXRECV 0 0 1 0 0 0 0 0 0\n"
                        "    <FXCHAIN\n      FXID {AAAAAAAA-0000-0000-0000-000000000009}\n    >\n    <VOLENV2\n      PT 1 0.5 0\n    >\n", 1)
    text = text.replace("      IGUID", "      GROUP 3\n      IID 7\n      IGUID").replace(
        "\n>\n", '\n  <TRACK {AAAAAAAA-0000-0000-0000-000000000008}\n    NAME "My solo"\n  >\n>\n')
    song.write_text(text, encoding="utf-8")
    added = at.song_tracks(song, [], 0)
    whole = "\n".join(t for _, t in added)
    assert "My solo" not in dict(added) and len(added) == 9
    assert not re.search(r"ISBUS|AUXRECV|FXCHAIN|FXID|VOLENV2|PT |GROUP|IID|MUTESOLO \d [^0]", whole)
    assert whole.count("<ITEM") == text.count("<ITEM")


def test_windows_line_ends_and_a_project_without_tracks(song, gig):
    gig.write_bytes(b'<REAPER_PROJECT 0.1 "7.0" 0\r\n  TEMPO 90 4 4\r\n>\r\n')
    at.add(song, gig, "cursor")
    data = gig.read_bytes()
    assert data.count(b"\n") == data.count(b"\r\n") and data.endswith(b"  >\r\n>\r\n")
    assert len(tracks(data.decode())) == 9


def test_bytes_that_are_not_utf8_stay(song, gig):
    gig.write_bytes(GIG.replace("Verse", "Stra\udcdfe").encode("utf-8", "surrogateescape"))
    at.add(song, gig, 0.0)
    assert b"Stra\xdfe" in gig.read_bytes()


@pytest.mark.parametrize("text, seconds", [("start", 0), ("cursor", "cursor"), ("90", 90), ("1:30.5", 90.5), (" 0:05 ", 5)])
def test_places(text, seconds):
    assert at.position(text) == seconds


@pytest.mark.parametrize("text", ["", "end", "-1", "1:75", "1:2:3", "nan"])
def test_places_that_are_not(text):
    with pytest.raises(ValueError):
        at.position(text)


# --- the command ---

def test_a_new_song_goes_in_at_the_cursor(gig, tmp_path, capsys):
    (tmp_path / "New.mp3").touch()
    assert run(tmp_path / "New.mp3", "--add-to", gig, "--no-lyrics") == (0, 1)
    out = capsys.readouterr().out
    text = gig.read_text(encoding="utf-8")
    assert list(tracks(text))[2:] == ["Vocals 2", "Drums", "Bass", "Other", "Original"]
    assert text.count("POSITION 12.500000") == 5
    assert (gig.parent / "Riffkit" / riffkit.STEM_MODEL / "New" / "New.RPP").is_file()
    assert "Added to Gig.RPP at 0:12.50: Vocals 2, Drums, Bass, Other, Original" in out
    copy, = gig.parent.glob("*.bak")
    assert copy.read_text(encoding="utf-8") == GIG and str(copy) in out


def test_the_project_says_what_the_pages_show(song, gig, capsys):
    import song_pages as sp

    at.add(song, gig, 5)
    assert "no lyrics or chords there" in capsys.readouterr().out and "EXTSTATE" not in gig.read_text(encoding="utf-8")
    song.write_text(song.read_text(encoding="utf-8").rstrip()[:-1] + sp.project_block("Song-0123456789.json") + "\n>\n", encoding="utf-8")
    first = at.add(song, gig, 90)
    second = at.add(song, gig, 200.25)
    assert "they show this song while it plays" in capsys.readouterr().out
    text = gig.read_text(encoding="utf-8")
    assert sp.added_songs(sp.stored_added(text)) == [sp.Added("Song-0123456789.json", 90, 20, tuple(first[:3])),
                                                     sp.Added("Song-0123456789.json", 200.25, 20, tuple(second[:3]))]
    assert sp.stored_lyrics_file(gig) is None and text.count("<EXTSTATE") == 1
    for n in range(80):
        at.add(song, gig, 300 + n)
    assert "too many added songs" in capsys.readouterr().out
    value = sp.stored_added(gig.read_text(encoding="utf-8"))
    assert 3900 < len(value) <= sp.MOST and len(sp.added_songs(value)) > 40


@pytest.mark.parametrize("give", [lambda song: song, lambda song: song.parent])
def test_a_song_done_before_is_not_split_again(song, gig, give):
    before = song.read_bytes()
    assert run(give(song), "--add-to", gig, "--at", "0:05") == (0, 0)
    assert "POSITION 5.000000" in gig.read_text(encoding="utf-8") and song.read_bytes() == before


def test_refused_before_any_work(song, gig, tmp_path, capsys):
    mix = tmp_path / "mix.mp3"
    own = tmp_path / "Riffkit"
    (tmp_path / "not.RPP").write_text("hello")
    for argv, why in [
        ([mix, "--add-to", tmp_path / "none.RPP"], "project not found"),
        ([mix, "--add-to", tmp_path / "not.RPP"], "isn't a REAPER project"),
        ([song, "--add-to", song], "own project"),
        ([tmp_path / "Song.mp3", "--stems", song.parent, "--add-to", song], "own project"),
        ([own, "--add-to", gig], "file not found"),
        ([tmp_path / "songs", "--add-to", gig], "no .RPP"),
        ([mix, mix, "--add-to", gig], "one song at a time"),
        ([mix, "--add-to", gig, "--at", "later"], "isn't a place"),
        ([mix, "--at", "start"], "only works with --add-to"),
        ([mix, "--add-to", gig, "--split-concert"], "--split-concert"),
    ]:
        (tmp_path / "Song.mp3").touch()
        with pytest.raises(SystemExit) as stopped:
            run(*argv)
        said = capsys.readouterr().err + str(stopped.value.code)
        assert re.search(why, said), said
    assert gig.read_text(encoding="utf-8") == GIG and not list(tmp_path.rglob("*.bak"))


# --- the action ---

@pytest.fixture
def action(tmp_path):
    lua, g, M = load(resource=tmp_path, add=True)
    lua.execute("""
      project, names, chunks, path, cursor, valid = "mine", { "Vocals" }, {}, "", 12.5, true
      log.undo, stored = {}, {}
      reaper.GetProjExtState = function(_, s, k) return 1, stored[s .. "/" .. k] or "" end
      reaper.SetProjExtState = function(_, s, k, v) stored[s .. "/" .. k] = v end
      reaper.EnumProjects = function(i) if i <= 0 then return project, path end end
      reaper.GetCursorPositionEx = function() return cursor end
      reaper.ValidatePtr = function() return valid end
      reaper.CountTracks = function() return #names end
      reaper.GetTrack = function(_, i) return i + 1 end
      reaper.GetSetMediaTrackInfo_String = function(t) return true, names[t] end
      reaper.InsertTrackAtIndex = function(i) table.insert(names, i + 1, "") end
      reaper.SetTrackStateChunk = function(t, text) chunks[#chunks+1] = text; names[t] = text:match('NAME "(.-)"'); return true end
      reaper.PreventUIRefresh, reaper.TrackList_AdjustWindows, reaper.UpdateArrange = function() end, function() end, function() end
      reaper.Undo_BeginBlock2 = function() log.undo[#log.undo+1] = "begin" end
      reaper.Undo_EndBlock2 = function(_, what) log.undo[#log.undo+1] = what end
    """)

    def ask(args):  # riffkit --tracks DIR, without a new process
        import contextlib
        import io
        args = list(args.values())
        assert args[-2] == "--tracks"
        said = io.StringIO()
        with contextlib.redirect_stdout(said):
            code = at.give_tracks(Path(args[-1]))
        return code, said.getvalue()
    M.run_and_wait = ask
    return lua, g, M


def test_the_action_adds_a_finished_song(action, song):
    lua, g, M = action
    run_, _ = M.start_adding(lua.table("riffkit"), str(song), "/out", M.target(True))
    g.cursor, g.playing = 99, 1
    M.add_finished(run_)
    assert run_.waiting and list(g.names.values()) == ["Vocals"]
    g.playing = 0
    M.add_finished(run_)
    assert list(g.names.values()) == ["Vocals", "Vocals 2", "Lyrics", "Chords", "Drums", "Bass", "Bass MIDI", "Other",
                                      "Original", "Click 2"]
    assert list(g.chunks.values())[0].startswith("  <TRACK {") and "POSITION 12.500000" in g.chunks[1]
    assert list(g.log.undo.values()) == ["begin", "Riffkit: add stems"]
    said = M.summary(run_)
    assert "at 0:12.50:\nVocals 2, Lyrics" in said and str(song.parent) in said and "isn't saved yet" in said
    M.add_finished(run_)
    assert len(g.names) == 10  # once


def test_the_action_stores_the_songs_for_the_pages(action, song):
    import song_pages as sp

    lua, g, M = action
    add = lambda path, at_cursor: M.add_finished(M.start_adding(lua.table("riffkit"), str(path), "/out", M.target(at_cursor))[0])
    add(song, True)     # made by a Riffkit that didn't store its lyrics file
    assert g.stored["riffkit/added"] == ""
    rpp = Path(song)
    rpp.write_text(rpp.read_text(encoding="utf-8").rstrip()[:-1] + sp.project_block("Song-0123456789.json") + "\n>\n", encoding="utf-8")
    add(song, True)
    [one] = sp.added_songs(g.stored["riffkit/added"])
    assert (one.file, one.at, one.length) == ("Song-0123456789.json", 12.5, 20) and one.tracks[:2] == ("Vocals 3", "Lyrics 2")
    lua.execute("for i = #names, 11, -1 do names[i] = nil end")   # that one is taken out again
    add(song, False)
    [two] = sp.added_songs(g.stored["riffkit/added"])
    assert two.at == 0


def test_the_action_at_the_start(action, song):
    lua, g, M = action
    M.add_finished(M.start_adding(lua.table("riffkit"), str(song), "/out", M.target(False))[0])
    assert "POSITION 0.000000" in g.chunks[1]


def test_the_action_starts_a_run_for_a_new_song(action, tmp_path):
    lua, g, M = action
    M.run_in_background = lambda args: None
    output = M.output_for(f"{tmp_path}/Gig.RPP", "/home/me/riffkit-projects")
    run_, _ = M.start_adding(lua.table("riffkit"), "/m/new.mp3", output, M.target(True))
    assert Path(output) == tmp_path / "Riffkit"
    assert rb.read_request(Path(run_.dir)) == (["/m/new.mp3"], output, [])
    assert not run_.finished and len(run_.queue) == 0
    assert Path(M.output_for("", "/home/me/riffkit-projects")) == Path("/home/me/riffkit-projects/Riffkit")


@pytest.mark.parametrize("change, said", [
    ("valid = false", "was closed"), ("path, answer = '/other.RPP', 7", "Nothing was added")])
def test_the_action_leaves_another_project_alone(action, song, change, said):
    lua, g, M = action
    run_, _ = M.start_adding(lua.table("riffkit"), str(song), "/out", M.target(True))
    lua.execute(change)
    M.add_finished(run_)
    assert said in M.summary(run_) and str(song.parent) in M.summary(run_)
    assert list(g.names.values()) == ["Vocals"]


def test_the_action_says_what_riffkit_said(action, tmp_path):
    lua, g, M = action
    (tmp_path / "x.RPP").write_text("no")
    run_, _ = M.start_adding(lua.table("riffkit"), str(tmp_path / "x.RPP"), "/out", M.target(True))
    M.add_finished(run_)
    assert "isn't a REAPER project" in M.summary(run_) and run_.songs[1].state == "failed"
    assert len(g.names) == 1


def test_the_second_script_runs_the_first(tmp_path):
    rs.install_action(tmp_path, out=lambda _: None)
    folder = tmp_path / "Scripts" / "Riffkit"
    lua, g, _ = load()
    lua.execute("reaper.get_action_context = function() return true, SCRIPT end\n"
                "reaper.file_exists = function(p) local f = io.open(p); if f then f:close() end return f ~= nil end")
    g.SCRIPT = str(folder / rs.ADD_SCRIPT_NAME)
    source = rs.ADD_SCRIPT.read_text(encoding="utf-8")
    result = lua.eval("load")(source)()
    assert (result[0] if isinstance(result, tuple) else result).add_finished
    assert g.RIFFKIT_ADD is True and len(g.log.boxes) == 0
    (folder / rs.REAPER_SCRIPT_NAME).unlink()
    lua.eval("load")(source)()
    assert "riffkit setup-reaper" in g.log.boxes[1]
