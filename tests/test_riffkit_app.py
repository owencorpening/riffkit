"""`riffkit app`: the server behind the page. Runs go through the real --job;
only the separation is a stand-in."""
import http.client
import json
import os
import queue
import sys
import threading
import time
from pathlib import Path
from urllib.parse import quote

import pytest

import riffkit
import riffkit_app
import riffkit_setup as rs
import usage_notice

ROOT = Path(riffkit.__file__).parent

# riffkit with stand-ins. A song named "slow" starts a child program that
# would run for a minute, as the real separation does.
STAND_IN = f"""
import subprocess, sys, time
sys.path.insert(0, {str(ROOT)!r})
import reaper_project, riffkit
def separate(audio, out, model="m", device="auto"):
    print("separating", audio.name, flush=True)
    if "bad" in audio.name: raise RuntimeError("SCNet failed (see the error above)")
    if "crash" in audio.name: import os; os._exit(9)
    if "slow" in audio.name:
        child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
        (audio.parent / "child.pid").write_text(str(child.pid))
        child.wait()
    stems = out / model / audio.stem
    stems.mkdir(parents=True, exist_ok=True)
    for name in ("vocals", "bass"): (stems / (name + ".wav")).write_bytes(b"x")
    return stems
riffkit.separate_stems = separate
riffkit.add_lyrics = lambda *a, **k: print("lyrics", flush=True)
riffkit.tune = lambda *a, **k: 0.0
reaper_project.media_duration = lambda *a, **k: 10.0
riffkit.main()
"""


class Client:
    def __init__(self, app, port, home):
        self.app, self.port, self.home = app, port, home

    def raw(self, method, path, body=None, headers=None, token=True):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
        c.request(method, path, body, {**({riffkit_app.TOKEN_HEADER: self.app.token} if token else {}), **(headers or {})})
        answer = c.getresponse()
        data = answer.read()
        c.close()
        return answer, data

    def post(self, path, **body):
        answer, data = self.raw("POST", path, json.dumps(body))
        return answer.status, json.loads(data)

    def add(self, name, data=b"song"):
        answer, reply = self.raw("POST", "/api/upload?name=" + quote(name), data)
        return answer.status, json.loads(reply)

    def state(self):
        return json.loads(self.raw("GET", "/api/state")[1])

    def start(self, *names, output=None, **more):
        ids = [self.add(name, name.encode())[1]["id"] for name in names]
        return self.post("/api/start", songs=ids, output=str(output or self.home / "out"), **more)

    def until(self, check, seconds=30):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            run = self.state()["run"]
            if check(run):
                return run
            time.sleep(0.05)
        raise AssertionError(f"never happened: {run}")

    def finish(self):
        return self.until(lambda run: not run["running"])


@pytest.fixture
def page(tmp_path, monkeypatch):
    for name in ("XDG_CONFIG_HOME", "APPDATA", "HOME"):  # never the real settings
        monkeypatch.setenv(name, str(tmp_path / "config"))
    usage_notice._record(usage_notice.config_dir())
    stand_in = tmp_path / "stand_in.py"
    stand_in.write_text(STAND_IN, encoding="utf-8")
    app = riffkit_app.App([sys.executable, str(stand_in)], reaper=lambda: None, home=tmp_path)
    server = riffkit_app.make_server(app)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield Client(app, server.server_address[1], tmp_path)
    server.shutdown()
    server.server_close()
    app.close()


# --- Runs -------------------------------------------------------------------

def test_songs_with_awkward_names_get_projects(page):
    names = ["it's \"$(touch x)\" & `y`; 100%.mp3" if os.name != "nt" else "it's $(touch x) & `y`; 100%.mp3",
             "Zoë – 夜明け.mp3"]
    assert page.start(*names, lyrics=False, part="bass")[0] == 200
    run = page.finish()
    assert [(s["name"], s["state"]) for s in run["songs"]] == [(n, "done") for n in names]
    for song, name in zip(run["songs"], names):
        project = Path(song["project"])
        assert project.name == Path(name).stem + ".RPP" and project.is_relative_to(page.home / "out")
        text = project.read_text(encoding="utf-8")
        bass = text[text.index('"Bass"'):]
        assert "MUTESOLO 1" in bass[:400]  # --my-part reached riffkit
        assert (page.home / "out" / riffkit_app.ORIGINALS / name).read_bytes() == name.encode()
    log = json.loads(page.raw("GET", "/api/log")[1])["text"]
    assert "2 of 2 songs worked" in log and "lyrics" not in log.splitlines()
    assert not (page.home / "x").exists() and not Path("x").exists()


def test_lyrics_run_unless_switched_off(page):
    page.start("a.mp3")
    page.finish()
    assert "lyrics" in json.loads(page.raw("GET", "/api/log")[1])["text"].splitlines()


def test_a_failure_in_the_middle_keeps_the_rest(page):
    page.start("a.mp3", "bad.mp3", "c.mp3")
    run = page.finish()
    assert [s["state"] for s in run["songs"]] == ["done", "failed", "done"]
    assert run["songs"][1]["why"] == "SCNet failed (see the error above)"  # as the command line says it


def test_a_crash_is_reported(page):
    page.start("crash.mp3", "b.mp3")
    run = page.finish()
    assert [s["state"] for s in run["songs"]] == ["failed", "failed"] and "log" in run["error"]


def test_one_run_at_a_time_and_stop_ends_everything(page):
    page.start("a.mp3", "slow.mp3", "c.mp3")
    note = page.home / "out" / riffkit_app.ORIGINALS / "child.pid"
    page.until(lambda run: note.exists() and note.read_text())
    status, answer = page.start("b.mp3")
    assert status == 409 and "still working" in answer["error"]
    assert page.post("/api/quit")[0] == 409 and page.post("/api/quit", stop="yes")[0] == 400
    assert page.post("/api/stop")[0] == 200
    run = page.finish()
    assert [s["state"] for s in run["songs"]] == ["done", "stopped", "stopped"] and not run["error"]
    if os.name != "nt":  # the separation's own process is gone too
        end = time.monotonic() + 10
        while time.monotonic() < end:
            try:
                os.kill(int(note.read_text()), 0)
            except ProcessLookupError:
                break
            if Path(f"/proc/{note.read_text()}/stat").is_file() and " Z " in Path(f"/proc/{note.read_text()}/stat").read_text():
                break  # ended; waiting for init to clear it away
            time.sleep(0.05)
        else:
            pytest.fail("the separation is still running")
    assert page.start("b.mp3")[0] == 200  # and another can start
    assert page.finish()["songs"][0]["state"] == "done"


def test_the_same_song_again_uses_its_copy_another_gets_a_number(page):
    page.start("a.mp3")
    page.finish()
    page.start("a.mp3")
    assert page.finish()["songs"][0]["name"] == "a.mp3"
    _, kept = page.add("a.mp3", b"another recording")
    page.post("/api/start", songs=[kept["id"]], output=str(page.home / "out"))
    assert page.finish()["songs"][0]["name"] == "a (2).mp3"


def test_what_cannot_start(page):
    assert page.post("/api/start", songs=[])[0] == 400
    assert "Add them again" in page.post("/api/start", songs=["nope"])[1]["error"]
    assert "whole path" in page.start("a.mp3", output="projects")[1]["error"]
    assert "isn't a part" in page.start("a.mp3", part="kazoo; rm")[1]["error"]
    (page.home / "file").write_text("x")
    assert "can't use that projects folder" in page.start("a.mp3", output=page.home / "file")[1]["error"]
    assert page.state()["run"] is None


def test_the_projects_folder_is_remembered(page):
    page.start("a.mp3", output=page.home / "mine é")
    page.finish()
    again = riffkit_app.App(["x"])
    again.close()
    assert again.default_output == page.home / "mine é"


# --- The notice -------------------------------------------------------------

def test_nothing_starts_before_the_notice_is_accepted(page):
    usage_notice._marker(usage_notice.config_dir()).unlink()
    notice = page.state()["notice"]
    assert notice["text"] == usage_notice.NOTICE
    assert "notice" in page.start("a.mp3")[1]["error"]
    assert page.post("/api/accept", version="0")[0] == 400 and page.state()["notice"]
    assert page.post("/api/accept", version=notice["version"])[0] == 200
    assert page.state()["notice"] is None and page.start("a.mp3")[0] == 200
    page.finish()


# --- Files ------------------------------------------------------------------

@pytest.mark.parametrize("name", ["notes.txt", "song", "", "..", ".mp3", "x.mp3/"])
def test_other_files_are_refused(page, name):
    status, answer = page.add(name)
    assert status == 400 and "isn't a kind of song file" in answer["error"]


def test_an_empty_or_cut_off_file_is_refused(page):
    assert "empty" in page.add("a.mp3", b"")[1]["error"]
    c = http.client.HTTPConnection("127.0.0.1", page.port, timeout=10)
    c.request("POST", "/api/upload?name=a.mp3", b"abc", {riffkit_app.TOKEN_HEADER: page.app.token, "Content-Length": "10"})
    c.sock.shutdown(1)
    assert "didn't arrive whole" in json.loads(c.getresponse().read())["error"]
    c.close()
    assert not page.app.uploads and not list((page.app.folder / "uploads").iterdir())


def test_a_name_never_leaves_its_folder():
    safe = riffkit_app.safe_name
    assert safe("../../etc/x.mp3", False) == safe("C:\\music\\x.mp3", False) == "x.mp3"
    assert safe("..hidden.mp3", False) == "hidden.mp3" and safe("a\n\x00\u202eb.mp3", False) == "ab.mp3"
    assert safe('a"b?.mp3', False) == 'a"b?.mp3' and safe('a"b?.mp3', True) == "a_b_.mp3"
    assert safe("CON.mp3", True) == "_CON.mp3"
    assert len(safe("夜" * 300 + ".flac", False).encode()) < 200


# --- Who may ask ------------------------------------------------------------

def test_the_page_needs_no_token_and_gives_none_away(page):
    for path, (_, kind) in riffkit_app.PAGES.items():
        answer, data = page.raw("GET", path, token=False)
        assert answer.status == 200 and answer.getheader("Content-Type") == kind
        assert page.app.token.encode() not in data
        assert "default-src 'none'" in answer.getheader("Content-Security-Policy")
        assert answer.getheader("Access-Control-Allow-Origin") is None
    assert page.raw("GET", "/../riffkit.py")[0].status == 404


@pytest.mark.parametrize("headers", [
    {"Origin": "https://evil.example"}, {"Origin": "null"}, {"Origin": "http://127.0.0.1:1"},
    {"Host": "evil.example"}, {"Host": "127.0.0.1"}, {"Host": "evil.example:{port}"},
])
def test_other_sites_are_refused_even_with_the_token(page, headers):
    headers = {k: v.replace("{port}", str(page.port)) for k, v in headers.items()}
    for method, path in (("GET", "/api/state"), ("POST", "/api/stop"), ("POST", "/api/upload?name=a.mp3")):
        assert page.raw(method, path, None if method == "GET" else b"{}", headers)[0].status == 403


def test_no_token_or_a_wrong_one_is_refused(page):
    for token in (None, "", "x", "é"):
        headers = {} if token is None else {riffkit_app.TOKEN_HEADER: token.encode("latin-1")}
        for method, path in (("GET", "/api/state"), ("GET", "/api/log"), ("POST", "/api/start"), ("POST", "/api/quit")):
            assert page.raw(method, path, None if method == "GET" else b"{}", headers, token=False)[0].status == 403
    # A form or a no-cors request can't set the header, and gets no permission to.
    assert page.raw("OPTIONS", "/api/start", headers={"Origin": "https://evil.example"}, token=False)[0].status == 501


def test_it_listens_on_this_computer_only(page):
    server = riffkit_app.make_server(page.app)
    assert server.server_address[0] == "127.0.0.1"
    server.server_close()


@pytest.mark.parametrize("body", [b"[]", b"{", b'{"songs": "a"}', b'{"songs": [1]}', b'{"songs": [], "output": 3}'])
def test_nonsense_is_refused(page, body):
    assert page.raw("POST", "/api/start", body)[0].status == 400


def test_quit_ends_a_run_only_when_told_to(page):
    page.start("slow.mp3")
    note, quits = page.home / "out" / riffkit_app.ORIGINALS / "child.pid", queue.Queue()
    page.app.quit = lambda: quits.put(1)
    page.until(lambda run: note.exists() and note.read_text())
    assert page.post("/api/quit")[0] == 409 and page.state()["run"]["running"]
    assert page.post("/api/quit", stop=True)[0] == 200
    quits.get(timeout=30)  # the page is answered first, then Riffkit quits
    assert quits.empty()  # once: the refusal above didn't quit
    assert page.state()["run"]["songs"][0]["state"] == "stopped"


linux = pytest.mark.skipif(not sys.platform.startswith("linux"), reason="Linux says whose a connection is")


@linux
def test_another_user_of_this_computer_is_refused_even_with_the_token(page, monkeypatch):
    real, owners = riffkit_app.connection_owner, []
    monkeypatch.setattr(riffkit_app, "connection_owner", lambda *a: owners.append(real(*a)) or owners[-1])
    assert page.state()["run"] is None and owners[-1] == os.getuid()  # what the system really says; a busy list can skip it at first
    for owner in (os.getuid() + 1, None):
        monkeypatch.setattr(riffkit_app, "connection_owner", lambda *a: owner)
        with pytest.raises((http.client.HTTPException, ConnectionError)):
            page.raw("GET", "/api/state")

    def no_list(*a):
        raise PermissionError
    for answer in (lambda *a: 0, no_list):
        monkeypatch.setattr(riffkit_app, "connection_owner", answer)
        assert page.raw("GET", "/api/state")[0].status == 200


@linux
def test_a_closed_connection_has_no_owner(tmp_path):
    table = tmp_path / "tcp"
    row = "   1: 0100007F:{} 0100007F:1F90 {} 00000000:00000000 00:00000000 00000000  {}        0 99 1\n"
    table.write_text("  sl  local_address ...\n" + "".join(
        row.format(*r) for r in (("0050", "01", 1000), ("0051", "06", 0), ("0053", "05", 1000), ("0054", "05", 0))))
    at = lambda port: riffkit_app.connection_owner(("127.0.0.1", port), ("127.0.0.1", 8080), table)  # noqa: E731
    if sys.byteorder == "little":
        assert at(0x50) == 1000 and at(0x53) == 1000 and at(0x51) is at(0x52) is at(0x54) is None


# --- REAPER -----------------------------------------------------------------

def test_open_starts_reaper_with_a_project_this_run_made(page, monkeypatch):
    page.start("a b.mp3")
    project = page.finish()["songs"][0]["project"]
    assert project in page.post("/api/open", song=0)[1]["error"]  # no REAPER: says where it is
    page.app.reaper, started = lambda: "/opt/REAPER/reaper", []
    monkeypatch.setattr(riffkit_app.subprocess, "Popen", lambda args, **k: started.append((args, k.get("shell"))))
    assert page.post("/api/open", song=0)[0] == 200 and started == [(["/opt/REAPER/reaper", project], None)]
    assert page.post("/api/open", song=1)[0] == page.post("/api/open", song=-1)[0] == 400
    assert page.post("/api/open", song="/bin/sh")[0] == 400 and len(started) == 1
    assert riffkit_app.reaper_command("/Applications/REAPER.app", "p")[:2] == ["open", "-a"]


# --- The command ------------------------------------------------------------

def test_a_second_start_opens_the_first_page(page, capsys):
    assert riffkit_app.running_page() is None
    riffkit_app._write_note(page.port, page.app.token)
    if os.name != "nt":
        assert riffkit_app._note().stat().st_mode & 0o077 == 0
    assert riffkit_app.main(["--no-browser"]) == 0
    assert f"already open: http://127.0.0.1:{page.port}/#{page.app.token}" in capsys.readouterr().out


def test_the_command_starts_and_quits_from_the_page(tmp_path, monkeypatch):
    for name in ("XDG_CONFIG_HOME", "APPDATA", "HOME"):
        monkeypatch.setenv(name, str(tmp_path))
    import subprocess
    process = subprocess.Popen([sys.executable, str(ROOT / "riffkit.py"), "app", "--no-browser"], stdout=subprocess.PIPE, text=True)
    try:
        process.stdout.readline()
        address = process.stdout.readline().strip()
        port, token = address.removeprefix("http://127.0.0.1:").split("/#")
        c = http.client.HTTPConnection("127.0.0.1", int(port), timeout=10)
        c.request("POST", "/api/quit", "{}", {riffkit_app.TOKEN_HEADER: token})
        assert c.getresponse().status == 200
        assert process.wait(15) == 0
        assert not riffkit_app._note().exists()
    finally:
        process.kill()
        process.stdout.close()


def test_the_wheel_carries_the_page():
    listed = (rs.HERE / "pyproject.toml").read_text(encoding="utf-8")
    assert '"riffkit_app.py"' in listed and '"app"' in listed
    for name, _ in riffkit_app.PAGES.values():
        assert (riffkit_app.PAGE_DIR / name).is_file()
