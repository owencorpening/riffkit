"""`riffkit app`: a page in the browser to drop songs on.

It adds nothing to what the command line does. The page sends the songs to
this small server, which starts `riffkit --job` (riffkit_batch.py), the same
way the REAPER action does, and shows what that run writes to progress.txt.

Who can use it: the server listens on 127.0.0.1 only. Every request that does
anything needs a token made for this run, in a header another site can't send,
and one with another site's Host or Origin is refused. The token is in the
part of the address after #, which browsers don't send anywhere. Opening the
browser does show the address in the process list for a moment, so on Linux
a connection from another user of the computer is refused, token or not.
"""

from __future__ import annotations

import argparse
import contextlib
import hmac
import json
import os
import re
import secrets
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import riffkit_batch
import usage_notice

PAGES = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/app.css": ("app.css", "text/css; charset=utf-8"),
}
PAGE_DIR = Path(__file__).resolve().parent / "app"
TOKEN_HEADER = "X-Riffkit-Token"
ORIGINALS = "Original songs"  # in the projects folder: the projects play these copies
MAX_JSON = 100_000
LOG_SHOWN = 200_000
PARTS = ("vocals", "drums", "bass", "other")  # what the default model separates
STOPPED = "stopped before it was finished"


class Refused(Exception):
    """A request that can't be done; the text is for the person at the page."""

    def __init__(self, text: str, status: int = 400):
        super().__init__(text)
        self.status = status


# ---------------------------------------------------------------------------
# Songs
# ---------------------------------------------------------------------------

def safe_name(name: str, windows: bool = sys.platform == "win32") -> str:
    """A dropped file's name as a name in our own folder. The page only needs
    to be allowed to choose the song's title, never where it is written."""
    name = re.split(r"[/\\]", name)[-1]
    name = "".join(c for c in name if c.isprintable()).strip()
    if windows:
        name = re.sub(r'[<>:"|?*]', "_", name)
    stem, suffix = os.path.splitext(name)
    if suffix.lower() not in riffkit_batch.SONG_SUFFIXES:
        kinds = ", ".join(sorted(s[1:] for s in riffkit_batch.SONG_SUFFIXES))
        raise Refused(f"{name or 'That file'} isn't a kind of song file Riffkit takes here ({kinds}).")
    stem = stem.strip(" .") or "Song"
    if windows and re.fullmatch(r"(?i)(con|prn|aux|nul|com\d|lpt\d)(\..*)?", stem):
        stem = "_" + stem
    while len(stem.encode("utf-8", "replace")) > 180:  # room for "original (2).wav" and the like
        stem = stem[:-1]
    return stem + suffix


def same_file(a: Path, b: Path) -> bool:
    if a.stat().st_size != b.stat().st_size:
        return False
    with open(a, "rb") as f, open(b, "rb") as g:
        while True:
            x, y = f.read(1 << 20), g.read(1 << 20)
            if x != y:
                return False
            if not x:
                return True


def keep_song(song: Path, folder: Path) -> Path:
    """Move a dropped song into folder. The same song again uses the copy that
    is there; a different one with that name becomes "Song (2)"."""
    folder.mkdir(parents=True, exist_ok=True)
    number, dest = 1, folder / song.name
    while dest.exists():
        if dest.is_file() and same_file(song, dest):
            song.unlink()
            return dest
        number += 1
        dest = folder / f"{song.stem} ({number}){song.suffix}"
    shutil.move(str(song), str(dest))
    return dest


# ---------------------------------------------------------------------------
# One run
# ---------------------------------------------------------------------------

class Run:
    """A `riffkit --job` child and what it has said so far."""

    def __init__(self, command: list[str], folder: Path, songs: list[Path], output: Path, options: list[tuple]):
        self.folder, self.output = folder, output
        self.songs = [{"name": s.name, "state": "waiting"} for s in songs]
        self.step, self.error, self.stopping = "Starting", "", False
        self.finished: float | None = None
        self.started = time.monotonic()
        self._offset, self._lock = 0, threading.Lock()
        lines = [("output", output), *(("option", *o) for o in options), *(("song", s) for s in songs)]
        (folder / "request.txt").write_text(
            "".join(riffkit_batch.join_fields(line) + "\n" for line in lines), encoding="utf-8", newline="\n")
        # Its own process group, so Stop also ends the separation it starts.
        own_group = ({"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW}
                     if sys.platform == "win32" else {"start_new_session": True})
        self.process = subprocess.Popen(
            [*command, "--job", str(folder)], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL, env={**os.environ, "PYTHONIOENCODING": "utf-8:backslashreplace"}, **own_group)

    def _apply(self, fields: list[str]) -> None:
        kind, rest = fields[0], fields[1:]
        if kind == "song":
            self._song = self.songs[int(rest[0]) - 1]
            self._song.update(state="working", started=time.monotonic())
            self.step = "Starting"
        elif kind == "step":
            self.step = rest[0]
        elif kind in ("done", "failed"):
            song = self.songs[int(rest[0]) - 1]
            song.update(state=kind, seconds=time.monotonic() - song["started"])
            song.update({"project": rest[1]} if kind == "done" else {"why": rest[2]})
        elif kind == "error":
            self.error = rest[0]

    def look(self) -> None:
        """Read what is new in progress.txt, and see whether the run is over."""
        with self._lock:
            self._look()

    def _look(self) -> None:
        if self.finished is not None:
            return
        over = self.process.poll() is not None  # asked first: nothing is written after this
        try:
            with open(self.folder / "progress.txt", "rb") as f:
                f.seek(self._offset)
                new = f.read()
        except OSError:
            new = b""
        whole = new[:new.rfind(b"\n") + 1]  # a half-written line waits
        self._offset += len(whole)
        for line in whole.decode("utf-8", "replace").splitlines():
            self._apply(riffkit_batch.split_fields(line))
        if not over:
            return
        self.finished = time.monotonic()
        left = [s for s in self.songs if s["state"] in ("waiting", "working")]
        for song in left:
            song.update(state="stopped" if self.stopping else "failed",
                        why=STOPPED if self.stopping else self.error or "Riffkit ended before this song was finished")
        if left and not self.stopping and not self.error:
            self.error = "Riffkit ended unexpectedly. The log may say why."

    def stop(self, wait: float = 5) -> None:
        """End the run and everything it started."""
        self.look()
        if self.finished is not None:
            return
        self.stopping = True
        if sys.platform == "win32":
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(self.process.pid)],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            self.process.wait()
        else:
            for sig, seconds in ((signal.SIGTERM, wait), (signal.SIGKILL, None)):
                try:
                    os.killpg(self.process.pid, sig)
                except ProcessLookupError:
                    break
                try:
                    self.process.wait(seconds)
                except subprocess.TimeoutExpired:
                    pass
        self.look()

    def as_json(self) -> dict:
        self.look()
        now = time.monotonic()
        songs = []
        for s in self.songs:
            song = {k: s[k] for k in ("name", "state", "project", "why") if k in s}
            if "started" in s:
                song["seconds"] = int(s.get("seconds", (self.finished or now) - s["started"]))
            songs.append(song)
        return {"songs": songs, "step": self.step, "running": self.finished is None, "stopping": self.stopping,
                "error": self.error, "output": str(self.output)}


# ---------------------------------------------------------------------------
# What the page can ask for
# ---------------------------------------------------------------------------

def find_reaper() -> str | None:
    import riffkit_setup

    check = riffkit_setup.check_reaper()
    return check.detail if check.status == "ok" else None


def reaper_command(reaper: str, project: str) -> list[str]:
    return ["open", "-a", reaper, project] if reaper.endswith(".app") else [reaper, project]


class App:
    def __init__(self, command: list[str] | None = None, reaper=find_reaper, home: Path | None = None):
        if command is None:
            import riffkit_setup
            command = riffkit_setup.riffkit_command()
        self.command, self.reaper = command, reaper
        self.token = secrets.token_urlsafe(32)
        self.default_output = self._last_output() or (home or Path.home()) / "riffkit-projects"
        self.folder = Path(tempfile.mkdtemp(prefix="riffkit-app-"))
        self.lock = threading.RLock()  # one at a time: start, stop, the list of songs
        self.uploads: dict[str, Path] = {}
        self.run: Run | None = None
        self.quit = lambda: None
        self.from_menu = False  # no terminal to go back to: the page says so

    @staticmethod
    def _last_output() -> Path | None:
        """The projects folder used last time, kept in Riffkit's settings folder."""
        try:
            folder = Path((usage_notice.config_dir() / "app-projects-folder").read_text(encoding="utf-8").strip())
        except (OSError, ValueError):
            return None
        return folder if folder.is_absolute() else None

    def _remember_output(self, folder: Path) -> None:
        self.default_output = folder
        try:
            (usage_notice.config_dir() / "app-projects-folder").write_text(str(folder), encoding="utf-8")
        except (OSError, ValueError):
            pass

    def state(self) -> dict:
        import my_part

        with self.lock:
            run = self.run.as_json() if self.run else None
        part, part_error = "none", ""
        try:
            mine = [p.lower() for p in my_part.from_settings(my_part.settings_file())]
            if mine:
                part = ",".join(mine)
        except ValueError as error:
            part_error = str(error)
        notice = None
        if not usage_notice.accepted(usage_notice.config_dir()):
            notice = {"version": usage_notice.NOTICE_VERSION, "text": usage_notice.NOTICE}
        return {"run": run, "notice": notice, "output": str(self.default_output), "parts": PARTS, "part": part,
                "partError": part_error, "fromMenu": self.from_menu, "reaper": bool(self.reaper()),
                "kinds": sorted(riffkit_batch.SONG_SUFFIXES)}

    def upload(self, name: str, length: int, read) -> dict:
        name = safe_name(name)
        if length <= 0:
            raise Refused(f"{name} is empty.")
        if length > shutil.disk_usage(self.folder).free - 500_000_000:
            raise Refused(f"There isn't enough free space on this computer for {name}.")
        key = secrets.token_hex(8)
        folder = self.folder / "uploads" / key
        folder.mkdir(parents=True)
        try:
            with open(folder / name, "wb") as f:
                left = length
                while left:
                    data = read(min(left, 1 << 20))
                    if not data:
                        raise Refused(f"{name} didn't arrive whole. Add it again.")
                    f.write(data)
                    left -= len(data)
        except BaseException:
            shutil.rmtree(folder, ignore_errors=True)
            raise
        with self.lock:
            self.uploads[key] = folder / name
        return {"id": key, "name": name}

    def forget(self, key: str) -> dict:
        with self.lock:
            song = self.uploads.pop(key, None)
        if song:
            shutil.rmtree(song.parent, ignore_errors=True)
        return {}

    def accept(self, version: str) -> dict:
        if usage_notice.main(["--accept", version]) != 0:
            raise Refused("Riffkit couldn't save your answer to the notice, so nothing can be started.")
        return {}

    def start(self, songs: list[str], output: str, part: str, lyrics: bool) -> dict:
        import my_part

        with self.lock:
            if self.run and self.run.as_json()["running"]:
                raise Refused("Riffkit is still working on the last songs. Wait for it, or stop it first.", 409)
            if not usage_notice.accepted(usage_notice.config_dir()):
                raise Refused("Read the notice and choose \"I understand\" first.")
            files = [self.uploads.get(key) for key in songs]
            if not files or None in files:
                raise Refused("Add at least one song first." if not files else
                              "Riffkit doesn't have one of those songs any more. Add them again.")
            folder = Path(output.strip()).expanduser() if output.strip() else self.default_output
            if not folder.is_absolute():
                raise Refused(f"Give the whole path of the projects folder, such as {self.default_output}")
            try:
                my_part.parse(part)
            except ValueError as error:
                raise Refused(str(error)) from None
            options = [("my-part", part)] + ([] if lyrics else [("no-lyrics",)])
            try:
                kept = [keep_song(song, folder / ORIGINALS) for song in files]
                job = Path(tempfile.mkdtemp(prefix="job-", dir=self.folder))
                self.run = Run(self.command, job, list(dict.fromkeys(kept)), folder, options)
            except OSError as error:
                raise Refused(f"Riffkit can't use that projects folder: {error}") from None
            for key in songs:
                self.forget(key)
            self._remember_output(folder)
        return {}

    def stop(self) -> dict:
        run = self.run
        if run:
            run.stop()
        return {}

    def open(self, number: int) -> dict:
        """Open a finished project. Only one this run made, by its number."""
        with self.lock:
            songs = self.run.songs if self.run else []
            project = songs[number].get("project") if 0 <= number < len(songs) else None
        if not project or not Path(project).is_file():
            raise Refused("That project isn't there any more.")
        reaper = self.reaper()
        if not reaper:
            raise Refused(f"Riffkit can't find REAPER on this computer. The project is {project}")
        subprocess.Popen(reaper_command(reaper, project), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, start_new_session=sys.platform != "win32")
        return {}

    def log(self) -> dict:
        if not self.run:
            return {"text": ""}
        try:
            data = (self.run.folder / "log.txt").read_bytes()[-LOG_SHOWN:]
        except OSError:
            data = b""
        # A progress bar redraws its line with \r: keep how it ended.
        lines = data.decode("utf-8", "replace").replace("\r\n", "\n").split("\n")
        return {"text": "\n".join(line.rstrip("\r").rsplit("\r", 1)[-1] for line in lines)}

    def close(self) -> None:
        if self.run:
            self.run.stop()
        shutil.rmtree(self.folder, ignore_errors=True)


# ---------------------------------------------------------------------------
# The server
# ---------------------------------------------------------------------------

class Handler(BaseHTTPRequestHandler):
    server_version, sys_version = "riffkit", ""
    timeout = 60  # a connection that goes quiet
    app: App

    def log_message(self, *args) -> None:
        pass

    def _send(self, status: int, body: bytes, kind: str) -> None:
        self.send_response(status)
        for name, value in {
            "Content-Type": kind, "Content-Length": str(len(body)), "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer", "Connection": "close",
            "Content-Security-Policy": "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; "
                                       "base-uri 'none'; form-action 'none'; frame-ancestors 'none'",
        }.items():
            self.send_header(name, value)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)
        self.close_connection = True

    def _json(self, status: int, value: dict) -> None:
        self._send(status, json.dumps(value).encode(), "application/json")

    def _check_host(self) -> None:
        """Another site can point its own name at 127.0.0.1; its Host gives it away."""
        port = self.server.server_address[1]
        ours = {f"127.0.0.1:{port}", f"localhost:{port}"}
        if self.headers.get_all("Host") is None or not set(self.headers.get_all("Host")) <= ours:
            raise Refused("wrong host", 403)
        origin = self.headers.get("Origin")
        if origin is not None and origin not in {f"http://{host}" for host in ours}:
            raise Refused("wrong origin", 403)

    def _check_token(self) -> None:
        given = self.headers.get(TOKEN_HEADER, "")
        if not hmac.compare_digest(given.encode("utf-8", "replace"), self.app.token.encode()):
            raise Refused("This page is from an earlier start of Riffkit. Use the page that opened last.", 403)

    def _length(self) -> int:
        text = self.headers.get("Content-Length", "")
        if self.headers.get("Transfer-Encoding") or not re.fullmatch(r"[0-9]{1,15}", text):
            raise Refused("the size is missing", 411)
        return int(text)

    def _body(self) -> dict:
        length = self._length()
        if length > MAX_JSON:
            raise Refused("too much", 413)
        try:
            value = json.loads(self.rfile.read(length) or b"{}")
        except ValueError:
            value = None
        if not isinstance(value, dict):
            raise Refused("not understood")
        return value

    def _answer(self, handle) -> None:
        try:
            self._check_host()
            handle()
        except Refused as error:
            self._json(error.status, {"error": str(error)})
        except (ConnectionError, TimeoutError):
            self.close_connection = True
        except Exception as error:  # say it on the page, and where in the terminal
            import traceback
            traceback.print_exc()
            self._json(500, {"error": f"Something went wrong in Riffkit: {error}"})

    def do_GET(self) -> None:
        def handle():
            url = urlsplit(self.path)
            if url.path in PAGES:
                name, kind = PAGES[url.path]
                return self._send(200, (PAGE_DIR / name).read_bytes(), kind)
            self._check_token()
            actions = {"/api/state": self.app.state, "/api/log": self.app.log}
            if url.path not in actions:
                raise Refused("no such page", 404)
            self._json(200, actions[url.path]())
        self._answer(handle)

    def do_POST(self) -> None:
        def handle():
            self._check_token()
            url, app = urlsplit(self.path), self.app
            if url.path == "/api/upload":
                name, left = (parse_qs(url.query).get("name") or [""])[0], self._length()

                def read(size):
                    nonlocal left
                    data = self.rfile.read(min(size, left))
                    left = left - len(data) if data else 0
                    return data
                try:
                    return self._json(200, app.upload(name, left, read))
                finally:
                    while left:  # a browser only listens to a refusal once all is sent
                        read(1 << 20)
            body = self._body()

            def field(name, kind, default=None):
                value = body.get(name, default)
                if not isinstance(value, kind) or (kind is int and isinstance(value, bool)):
                    raise Refused("not understood")
                return value
            if url.path == "/api/start":
                songs = field("songs", list)
                if not all(isinstance(s, str) for s in songs):
                    raise Refused("not understood")
                done = app.start(songs, field("output", str, ""), field("part", str, "none"), field("lyrics", bool, True))
            elif url.path == "/api/accept":
                done = app.accept(field("version", str))
            elif url.path == "/api/forget":
                done = app.forget(field("id", str))
            elif url.path == "/api/stop":
                done = app.stop()
            elif url.path == "/api/open":
                done = app.open(field("song", int))
            elif url.path == "/api/quit":
                if app.run and app.run.as_json()["running"]:
                    if not field("stop", bool, False):
                        raise Refused("Riffkit is still working. Stop it first.", 409)
                    app.stop()
                self._json(200, {})
                return app.quit()
            else:
                raise Refused("no such page", 404)
            self._json(200, done)
        self._answer(handle)


def connection_owner(client: tuple, server: tuple, table: Path = Path("/proc/net/tcp")) -> int | None:
    """The user at the other end of an open connection on this computer, from
    Linux's own list. None if there is no such open connection. OSError where
    there is no list."""
    def written(address):  # 127.0.0.1:80 as 0100007F:0050
        number = int.from_bytes(socket.inet_aton(address[0]), sys.byteorder)
        return f"{number:08X}:{address[1]:04X}"
    ends = [written(client), written(server)]
    for line in table.read_text().splitlines()[1:]:
        fields = line.split()
        if fields[1:3] == ends:
            state, owner = fields[3], int(fields[7])
            # 01: open. 04, 05: has sent everything and may still listen; if
            # it was closed instead, the list says 0 whoever it was.
            return owner if state == "01" or (state in ("04", "05") and owner) else None
    return None


class Server(ThreadingHTTPServer):
    daemon_threads = True
    # On Windows, reuse would let another program share the port.
    allow_reuse_address = sys.platform != "win32"

    def verify_request(self, request, client_address) -> bool:
        """This user only (and root, who can read everything anyway)."""
        if not sys.platform.startswith("linux"):
            return True
        try:
            for _ in range(3):  # a busy list can skip a line while it is read
                owner = connection_owner(client_address, self.server_address)
                if owner is not None:
                    return owner in (os.getuid(), 0)
        except OSError:
            return True  # no list here: the token still guards
        return False

    def handle_error(self, request, client_address) -> None:
        pass  # a browser that went away


def make_server(app: App, port: int = 0) -> ThreadingHTTPServer:
    server = Server(("127.0.0.1", port), type("AppHandler", (Handler,), {"app": app}))
    app.quit = lambda: threading.Thread(target=server.shutdown, daemon=True).start()
    return server


# --- `riffkit app` again while one is open: show that one's page ------------

def _note() -> Path:
    return usage_notice.config_dir() / "app-running.json"


def running_page() -> str | None:
    """The address of a page that is already open for this user, if any."""
    try:
        note = json.loads(_note().read_text(encoding="utf-8"))
        base = f"http://127.0.0.1:{int(note['port'])}"
        request = urllib.request.Request(base + "/api/state", headers={TOKEN_HEADER: note["token"]})
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(request, timeout=10) as answer:
            return f"{base}/#{note['token']}" if answer.status == 200 else None
    except (OSError, ValueError, KeyError, TypeError):
        return None


def _write_note(port: int, token: str) -> None:
    path = _note()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.unlink(missing_ok=True)
        # Only this user may read it: it has the token.
        with open(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8") as f:
            json.dump({"port": port, "token": token}, f)
    except OSError:
        pass  # a second `riffkit app` will open its own page


def open_browser(page: str, be_sure: bool = False) -> bool:
    """be_sure: wait to hear whether xdg-open found a browser. webbrowser
    doesn't, so it says yes when there is none."""
    opener = shutil.which("xdg-open") if be_sure and not os.environ.get("BROWSER") else None
    if not opener:
        return webbrowser.open(page)
    process = subprocess.Popen([opener, page], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                               stderr=subprocess.DEVNULL, start_new_session=True)
    try:
        return process.wait(10) == 0
    except subprocess.TimeoutExpired:
        return True  # it is the browser now


@contextlib.contextmanager
def one_start_at_a_time():
    """Two quick clicks: the second waits here, then finds the first's page."""
    try:
        import fcntl
        path = usage_notice.config_dir() / "app-starting.lock"
        path.parent.mkdir(parents=True, exist_ok=True)
        lock = open(path, "w")
    except (ImportError, OSError):  # Windows, or a settings folder we can't write in
        yield
        return
    with lock:  # closing it lets go
        try:
            fcntl.flock(lock, fcntl.LOCK_EX)
        except OSError:
            pass
        yield


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="riffkit app", description="Open a page in your browser where you drop songs and get REAPER projects. "
        "It runs on this computer only, and stops when you close it with Ctrl+C or the page's Quit button.")
    parser.add_argument("--no-browser", action="store_true", help="only print the address")
    parser.add_argument("--port", type=int, default=0, help="use this port (default: a free one)")
    parser.add_argument("--from-menu", action="store_true", help=argparse.SUPPRESS)  # riffkit_menu.py
    args = parser.parse_args(argv)

    def show(page) -> bool:
        """False if nobody will see the page: no browser, and no terminal with the address."""
        if args.no_browser or open_browser(page, args.from_menu) or not args.from_menu:
            return True
        print("Error: Riffkit couldn't open a web browser. Is one installed?", file=sys.stderr)
        return False

    with one_start_at_a_time():
        page = running_page()
        if page:
            print(f"Riffkit's page is already open: {page}")
            return 0 if show(page) else 1

        app = App()
        app.from_menu = args.from_menu
        try:
            server = make_server(app, args.port)
        except (OSError, OverflowError) as error:
            app.close()
            print(f"Error: can't use port {args.port}: {error}", file=sys.stderr)
            return 1
        port = server.server_address[1]
        page = f"http://127.0.0.1:{port}/#{app.token}"
        _write_note(port, app.token)

    def leave(*_):
        raise KeyboardInterrupt
    for name in ("SIGTERM", "SIGHUP"):  # the terminal window was closed
        if hasattr(signal, name):
            signal.signal(getattr(signal, name), leave)
    unseen = False
    try:
        print(f"Riffkit is open in your browser. If it isn't, go to:\n  {page}\n"
              "Keep this window open while you use it. Ctrl+C here stops Riffkit.", flush=True)
        def show_or_quit():
            nonlocal unseen
            if not show(page):
                unseen = True
                app.quit()
        threading.Thread(target=show_or_quit, daemon=True).start()  # the browser needs the server meanwhile
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        _note().unlink(missing_ok=True)
        app.close()
    print("\nRiffkit has stopped.")
    return 1 if unseen else 0
