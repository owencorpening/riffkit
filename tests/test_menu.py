"""`riffkit setup-menu`: the entry is started the way a desktop does it, in a
temporary home. The browser and the notification are stand-ins."""
import http.client
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest

import riffkit_app
import riffkit_menu
import riffkit_setup as rs

ROOT = Path(rs.HERE)
pytestmark = pytest.mark.skipif(not sys.platform.startswith("linux"), reason="the applications menu of Linux")
AWKWARD = "my \"home\" $(touch x) `y` 100% \\ it's é"


def program(path: Path, text: str) -> None:
    path.write_text("#!/bin/sh\n" + text)
    path.chmod(0o755)


class Desktop:
    def __init__(self, home: Path):
        self.home, self.data = home, home / ".local" / "share"
        self.pages, self.told = home / "pages", home / "told"
        tools = home / "tools"
        tools.mkdir(parents=True)
        program(tools / "xdg-open", 'echo "$1" >> "$HOME/pages"\n')
        program(tools / "notify-send", 'for last; do :; done; echo "$last" >> "$HOME/told"\n')
        self.env = {"HOME": str(home), "PATH": f"{tools}:/usr/bin:/bin", "LANG": "C.UTF-8"}
        self.tools = tools
        self.started = []

    def riffkit(self, *args, command=None):
        return subprocess.run([*(command or [sys.executable, str(ROOT / "riffkit.py")]), *args], env=self.env,
                              capture_output=True, text=True, timeout=60)

    def exec_line(self) -> list[str]:
        """Exec= read back by the Desktop Entry rules."""
        entry = (self.data / "applications" / "riffkit.desktop").read_text(encoding="utf-8")
        text = next(line for line in entry.splitlines() if line.startswith("Exec=")).removeprefix("Exec=")
        text = text.replace("\\\\", "\\")
        shell, _, quoted = text.partition(" ")
        assert quoted[0] == quoted[-1] == '"'
        path, rest = "", iter(quoted[1:-1])
        for c in rest:
            path += next(rest) if c in "\\%" else c
        return [shell, path]

    def click(self):
        self.started.append(subprocess.Popen(self.exec_line(), env=self.env, cwd=self.home))
        return self.started[-1]

    def lines(self, file: Path, count=1) -> list[str]:
        end = time.monotonic() + 30
        while time.monotonic() < end:
            if file.exists() and len(file.read_text().splitlines()) >= count:
                return file.read_text().splitlines()
            time.sleep(0.05)
        raise AssertionError(f"{file.name}: never {count}")

    def quit(self, page: str):
        port, token = page.removeprefix("http://127.0.0.1:").split("/#")
        c = http.client.HTTPConnection("127.0.0.1", int(port), timeout=10)
        c.request("POST", "/api/quit", json.dumps({"stop": True}), {riffkit_app.TOKEN_HEADER: token})
        assert c.getresponse().status == 200
        c.close()


@pytest.fixture
def desktop(tmp_path):
    d = Desktop(tmp_path / AWKWARD)
    yield d
    if d.pages.exists() and any(p.poll() is None for p in d.started):
        try:
            d.quit(d.pages.read_text().splitlines()[0])
        except (OSError, AssertionError):
            pass
    for p in d.started:
        try:
            p.wait(15)
        except subprocess.TimeoutExpired:
            p.kill()


def test_two_clicks_open_one_page_and_quit_ends_it(desktop):
    done = desktop.riffkit("setup-menu")
    assert done.returncode == 0, done.stderr
    first, second = desktop.click(), desktop.click()  # as quickly as a double click
    pages = desktop.lines(desktop.pages, 2)
    assert pages[0] == pages[1]
    end = time.monotonic() + 20
    while first.poll() is None and second.poll() is None and time.monotonic() < end:
        time.sleep(0.05)
    assert sorted([first.poll() is None, second.poll() is None]) == [False, True]  # one server
    third = desktop.click()
    assert desktop.lines(desktop.pages, 3)[2] == pages[0] and third.wait(20) == 0
    desktop.quit(pages[0])
    assert first.wait(20) == second.wait(20) == 0
    assert not desktop.told.exists() and not (desktop.home / "x").exists()
    # The token isn't left lying about.
    token = pages[0].split("#")[1]
    assert not [f for f in desktop.data.rglob("*") if f.is_file() and token.encode() in f.read_bytes()]


def test_an_installed_riffkit_in_a_folder_with_spaces(desktop):
    """pip and pipx leave a riffkit command beside their Python."""
    bin_dir = desktop.home / "pipx" / "bin"
    bin_dir.mkdir(parents=True)
    program(bin_dir / "riffkit", 'echo "$@" > "$HOME/ran"\n')
    riffkit_menu.add(desktop.data, rs.riffkit_command(str(bin_dir / "python"), desktop.home), out=lambda _: None)
    assert desktop.click().wait(20) == 0
    assert (desktop.home / "ran").read_text() == "app --from-menu\n" and not desktop.told.exists()


def test_a_start_that_fails_is_told(desktop):
    broken = desktop.home / "riffkit"
    program(broken, 'echo "Traceback:" >&2; echo "ModuleNotFoundError: No module named yaml" >&2; echo >&2; exit 1\n')
    riffkit_menu.add(desktop.data, [str(broken)], out=lambda _: None)
    assert desktop.click().wait(20) == 1
    log = desktop.data / "riffkit" / "start-from-menu.log"
    assert "No module named yaml" in desktop.told.read_text() and str(log) in desktop.told.read_text()
    assert "Traceback" in log.read_text()
    desktop.told.unlink()
    broken.unlink()  # riffkit was moved or uninstalled
    assert desktop.click().wait(20) == 1
    assert "isn't where it was" in desktop.told.read_text()


def test_no_browser_is_told_and_leaves_no_server(desktop):
    desktop.riffkit("setup-menu")
    program(desktop.tools / "xdg-open", "exit 3\n")
    assert desktop.click().wait(30) == 1
    assert "couldn't open a web browser" in desktop.told.read_text()
    assert not (desktop.home / ".config" / "riffkit" / "app-running.json").exists()


def test_remove_takes_away_everything_it_added_and_nothing_else(desktop):
    other = desktop.data / "applications" / "other.desktop"
    other.parent.mkdir(parents=True)
    other.write_text("[Desktop Entry]\n")
    desktop.riffkit("setup-menu")
    desktop.riffkit("setup-menu")  # again is fine
    icons = [f for f in (desktop.data / "icons").rglob("riffkit.*")]
    assert len(icons) == len(list(riffkit_menu.ICONS.glob("*/apps/riffkit.*"))) > 5
    done = desktop.riffkit("remove-menu")
    assert done.returncode == 0 and "is out of" in done.stdout
    left = [f for f in desktop.data.rglob("*") if f.is_file() and f.name != "mimeinfo.cache"]
    assert left == [other]
    assert "wasn't in" in desktop.riffkit("remove-menu").stdout


def test_the_entry_is_valid(desktop):
    riffkit_menu.add(desktop.data, out=lambda _: None)
    entry = desktop.data / "applications" / "riffkit.desktop"
    assert "Terminal=false" in entry.read_text(encoding="utf-8")
    if shutil.which("desktop-file-validate"):
        checked = subprocess.run(["desktop-file-validate", str(entry)], capture_output=True, text=True)
        assert checked.returncode == 0, checked.stdout


def test_where_it_goes(tmp_path):
    assert riffkit_menu.data_dir({}, tmp_path) == tmp_path / ".local" / "share"
    assert riffkit_menu.data_dir({"XDG_DATA_HOME": "relative"}, tmp_path) == tmp_path / ".local" / "share"
    assert riffkit_menu.data_dir({"XDG_DATA_HOME": "/data"}, tmp_path) == Path("/data")
    with pytest.raises(ValueError):
        riffkit_menu.desktop_quote("a\nb")


def test_the_wheel_carries_the_menu():
    listed = (rs.HERE / "pyproject.toml").read_text(encoding="utf-8")
    assert '"riffkit_menu.py"' in listed and '"brand/exports/linux-hicolor"' in listed


def test_the_brand_is_not_in_the_source_package_but_the_wheel_keeps_its_icons():
    """A plain `python -m build` makes the wheel from the sdist, which has no icons."""
    assert 'exclude = ["/brand", ' in (rs.HERE / "pyproject.toml").read_text(encoding="utf-8")
    for name in ("bin/release", ".github/workflows/release.yml"):
        builds = [line for line in (rs.HERE / name).read_text(encoding="utf-8").splitlines() if "-m build" in line and "pip" not in line]
        assert builds and all("--sdist --wheel" in line for line in builds), name


def test_license_is_plain_mit_and_the_brand_terms_ship_beside_it():
    """GitHub stops recognizing the license as MIT when LICENSE says anything else,
    or when another file is named LICENSE-something."""
    assert (rs.HERE / "LICENSE").read_text(encoding="utf-8").endswith("OTHER DEALINGS IN THE\nSOFTWARE.\n")
    assert "everything in brand/ are not covered by the MIT" in (rs.HERE / "BRAND.md").read_text(encoding="utf-8")
    assert [p.name for p in rs.HERE.glob("LICENSE*")] == ["LICENSE"]
    assert '"BRAND.md"' in (rs.HERE / "pyproject.toml").read_text(encoding="utf-8")
