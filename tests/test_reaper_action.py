"""scripts/reaper/riffkit_make_practice_projects.lua, run in Lua 5.4 (REAPER's
version) with a stand-in for REAPER itself. Needs lupa: pip install lupa."""
import os
import subprocess
import sys
from pathlib import Path

import pytest

import riffkit_batch as rb
import riffkit_setup as rs

lua54 = pytest.importorskip("lupa.lua54")

FAKE_REAPER = """
RIFFKIT_TEST = true
log = { boxes = {}, exec = {}, opened = {}, selected = {} }
playing, answer, current, now = 0, 1, "mine", 0
files, exec_result = {}, "0\\naccepted\\nnotice"
reaper = {
  GetOS = function() return OS_NAME end,
  file_exists = function(p) return files[p] == true end,
  ShowMessageBox = function(t, _, kind) log.boxes[#log.boxes+1] = t; return answer end,
  ExecProcess = function(c, t) log.exec[#log.exec+1] = c; return exec_result end,
  GetPlayState = function() return playing end,
  EnumProjects = function(i) if i == -1 then return current, "" end end,
  Main_OnCommand = function(c) current = "tab" end,
  Main_openProject = function(p) log.opened[#log.opened+1] = p end,
  SelectProjectInstance = function(p) current = p end,
  time_precise = function() return now end,
  GetResourcePath = function() return RESOURCE end,
  RecursiveCreateDirectory = function(p) MKDIR(p) end,
}
"""


def load(system="Other", resource=".", add=False):
    lua = lua54.LuaRuntime(unpack_returned_tuples=True)
    g = lua.globals()
    g.OS_NAME, g.RESOURCE = system, str(resource)
    g.MKDIR = lambda p: Path(p).mkdir(parents=True, exist_ok=True)
    lua.execute(FAKE_REAPER)
    g.RIFFKIT_ADD = add or None  # what riffkit_add_stems.lua sets
    M = lua.eval("load")(rs.REAPER_SCRIPT.read_text(encoding="utf-8"))()
    return lua, g, M[0] if isinstance(M, tuple) else M


AWKWARD = ["plain", "it's", 'say "hi"', "$HOME `id` \\", "Ünï 夜 & ; |", "tab\tand\nline"]


def test_both_sides_write_fields_the_same_way():
    _, _, M = load()
    assert M.join_fields(*AWKWARD) == rb.join_fields(AWKWARD)
    assert list(M.split_fields(rb.join_fields(AWKWARD)).values()) == AWKWARD


@pytest.mark.skipif(sys.platform == "win32", reason="a POSIX shell")
def test_quoting_survives_a_real_shell():
    _, _, M = load()
    line = M.command_line(M.split_fields(rb.join_fields(["printf", "%s\\0", *AWKWARD])))
    out = subprocess.run(["sh", "-c", line], capture_output=True, check=True).stdout.decode()
    assert out.split("\0")[:-1] == AWKWARD


def test_quoting_on_windows():
    _, _, M = load("Win64")
    assert M.quote("C:\\Users\\José O'Neil\\riffkit.exe") == '"C:\\Users\\José O\'Neil\\riffkit.exe"'
    assert M.quote("C:\\x\\") == '"C:\\x\\\\"'


def test_finds_the_recorded_command_and_says_when_there_is_none(tmp_path):
    lua, g, M = load()
    here = str(tmp_path) + "/"
    assert M.find_riffkit(here) is None
    M.say_not_installed()
    assert "quick-start" in g.log.boxes[1] and "riffkit setup-reaper" in g.log.boxes[1]
    (tmp_path / "riffkit_command.txt").write_text("/v/python\n/src/riffkit.py\n")
    assert M.find_riffkit(here) is None  # recorded, but no longer there
    g.files["/v/python"] = g.files["/src/riffkit.py"] = True
    assert list(M.find_riffkit(here).values()) == ["/v/python", "/src/riffkit.py"]


@pytest.mark.parametrize("answer, runs", [(1, 2), (2, 1)])
def test_the_notice_is_accepted_only_after_ok(answer, runs):
    lua, g, M = load("Win64")  # ExecProcess is easy to stand in for
    g.answer, g.exec_result = answer, "0\nneeded 7\r\nOnly your own audio.\r\n"
    M.notice_accepted(lua.table("riffkit.exe"))
    assert "Only your own audio." in g.log.boxes[1]
    calls = list(g.log.exec.values())
    assert len(calls) == runs and calls[0].endswith('"rights" "--status"')
    if answer == 1:
        assert calls[1].endswith('"rights" "--accept" "7"')


def test_the_notice_is_not_shown_again():
    lua, g, M = load("Win64")
    assert M.notice_accepted(lua.table("riffkit.exe")) is True
    assert len(g.log.boxes) == 0


def test_the_request_is_what_riffkit_reads(tmp_path):
    lua, g, M = load("Win64", tmp_path)
    songs = ["/m/" + n for n in AWKWARD]
    run = M.start(lua.table("riffkit.exe"), lua.table(*songs), "/out 'x'")
    assert rb.read_request(Path(run.dir)) == (songs, "/out 'x'", [])
    assert "--job" in g.log.exec[1] and "/m/" not in g.log.exec[1]


def test_follows_a_run_and_opens_projects_when_playback_stops(tmp_path):
    lua, g, M = load()
    run = M.new_run(str(tmp_path))
    p = rb.Progress(tmp_path / "progress.txt")
    p.write("song", 1, 2, "a.mp3"); p.write("step", "Separating stems")
    M.poll(run)
    assert run.step == "Separating stems" and run.songs[1].state == "working"
    p.write("done", 1, "/p/a's.RPP")
    with open(p.path, "a", newline="\n") as f:
        f.write("song\t2")  # half a line
    M.poll(run)
    assert run.songs[2] is None
    g.playing = 1
    M.open_finished(run)
    assert run.waiting and len(g.log.opened) == 0
    g.playing = 0
    M.open_finished(run)
    assert list(g.log.opened.values()) == ["noprompt:/p/a's.RPP"] and g.current == "mine"
    with open(p.path, "a", newline="\n") as f:
        f.write("\t2\tb.mp3\n")
    p.write("failed", 2, "b.mp3", "SCNet failed"); p.write("end", 1)
    M.poll(run)
    assert run.finished and M.summary(run) == "1 of 2 songs worked.\n\nb.mp3: SCNet failed"


def test_says_when_riffkit_never_starts(tmp_path):
    _, g, M = load()
    run = M.new_run(str(tmp_path))
    g.now = 91
    M.poll(run)
    assert run.finished and "riffkit doctor" in M.summary(run)


def test_picked_files_from_the_extension():
    _, _, M = load()
    split = lambda t: list(M.split_picked(t).values())
    assert split("/m/a.mp3") == ["/m/a.mp3"]
    assert split("/m/\0a.mp3\0b c.mp3\0\0") == [f"/m{os.sep}a.mp3", f"/m{os.sep}b c.mp3"]
    assert split("/m\0/m/a.mp3\0/m/b.mp3") == ["/m/a.mp3", "/m/b.mp3"]
