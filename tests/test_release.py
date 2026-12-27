"""bin/release, run for real in a temporary clone.

Origin is a folder, and gh, ffmpeg, pytest and `python -m build` are stand-ins,
so nothing reaches GitHub or PyPI and the suite doesn't run itself. The packages
are really built and installed.
"""
import datetime
import hashlib
import importlib.util
import os
import re
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(
    sys.platform != "linux", reason="bin/release needs bash and the GNU tools, so it runs on Linux only")

SRC = Path(__file__).resolve().parent.parent
OLD, NEW = "0.7.0-beta.3", "0.7.0-beta.4"
PR = "https://github.test/pull/9"
BUILD_NEEDS = ("hatchling", "packaging", "pathspec", "pluggy", "trove_classifiers")
can_build = pytest.mark.skipif(
    any(importlib.util.find_spec(name) is None for name in BUILD_NEEDS), reason="needs hatchling (pip install hatchling)")

# Writes down each call. A merge happens in the local origin. Anything that
# isn't listed, such as making a release, is refused and fails the test.
GH = r"""#!/usr/bin/env bash
echo "$*" >> "$FAKE/gh.log"
case "$1 $2" in
  "pr list") [ ! -e "$FAKE/pr" ] || echo @PR@ ;;
  "pr create") while [ $# -gt 0 ]; do [ "$1" != --body-file ] || cp "$2" "$FAKE/pr"; shift; done; echo @PR@ ;;
  "pr checks") [ "${GH_CHECKS:-}" != wait ] || exec "@PYTHON@" "$FAKE/wait.py"
    [ "${GH_CHECKS:-}" != fail ] || { echo "windows  fail"; exit 1; } ;;
  "pr merge") [ -z "${GH_MERGE_FAILS:-}" ] || { echo "merge refused"; exit 1; }
    git clone -q "$ORIGIN" "$FAKE/merge" && cd "$FAKE/merge" &&
      git merge -q --no-ff -m "Merge pull request #9" "origin/$RELEASE_BRANCH" && git push -q origin main
    rm -rf "$FAKE/merge" "$FAKE/pr" ;;
  "pr view") git -C "$ORIGIN" rev-parse main ;;
  "issue view") echo OPEN ;;
  *) echo "$*" >> "$FAKE/forbidden"; exit 99 ;;
esac
""".replace("@PR@", PR).replace("@PYTHON@", sys.executable)

# One process says that it waits, and waits. As two commands in bash, a Ctrl+C that
# came while the first was finishing was lost, and the second ran its full minute (#99).
WAIT = """
import os, pathlib, signal, time
signal.signal(signal.SIGINT, signal.SIG_DFL)  # stops without a traceback, as gh does
pathlib.Path(os.environ["FAKE"], "waiting").touch()
time.sleep(60)
"""

PYTEST = r"""
import os, pathlib, sys, time
if __name__ == "__main__":
    how = os.environ.get("SUITE")
    if how == "wait":
        pathlib.Path(os.environ["FAKE"], "waiting").touch()
        time.sleep(60)
    print("1 failed, 4 passed in 0.01s" if how == "fail" else "5 passed in 0.01s")
    sys.exit(how == "fail")
"""

BUILD = r"""
import sys
if __name__ == "__main__":
    import hatchling.build
    out = sys.argv[sys.argv.index("--outdir") + 1]
    hatchling.build.build_sdist(out)
    hatchling.build.build_wheel(out)
"""


class Clone:
    def __init__(self, tmp):
        self.dir, self.origin, self.fake, self.tmp = tmp / "riffkit", tmp / "origin.git", tmp / "fake", tmp / "tmp"
        for folder in (self.dir, self.fake, self.tmp, tmp / "home"):
            folder.mkdir()
        for name, text in {"gh": GH, "wait.py": WAIT, "ffmpeg": "#!/bin/sh\n"}.items():
            (self.fake / name).write_text(text)
            (self.fake / name).chmod(0o755)
        keep = {k: v for k, v in os.environ.items() if not k.startswith(("GIT_", "GH_", "GITHUB_", "PYTHON", "RELEASE_"))}
        self.env = keep | {
            "PATH": f"{self.fake}{os.pathsep}{os.environ['PATH']}", "HOME": str(tmp / "home"), "TMPDIR": str(self.tmp),
            "FAKE": str(self.fake), "ORIGIN": str(self.origin), "RELEASE_BRANCH": f"release-{NEW}",
            # Even a mistake in a test can't get out: git only opens folders, gh has no login, pip has no index.
            "GIT_ALLOW_PROTOCOL": "file", "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1",
            "GH_TOKEN": "none", "PIP_NO_INDEX": "1", "PYTHONDONTWRITEBYTECODE": "1",
            **{f"GIT_{who}_{what}": value for who in ("AUTHOR", "COMMITTER")
               for what, value in (("NAME", "test"), ("EMAIL", "test@example.com"))}}

        files = subprocess.run(["git", "ls-files", "-co", "--exclude-standard", "-z"], cwd=SRC, capture_output=True, text=True, check=True)
        for name in filter(None, files.stdout.split("\0")):
            if (SRC / name).is_file():
                (self.dir / name).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(SRC / name, self.dir / name)
        self.set_versions()
        self.write("CHANGELOG.md", f"# Changelog\n\n## Unreleased\n\n- One new thing.\n- **Two.**\n\n## {OLD} (2026-01-02)\n\n- Old.\n")
        self.make_venv()
        self.git("init", "-q", "-b", "main")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "start")
        self.git("tag", f"v{OLD}")
        self.git("clone", "-q", "--bare", ".", str(self.origin))
        self.git("remote", "add", "origin", str(self.origin))
        self.git("fetch", "-q")
        self.git("branch", "-q", "-u", "origin/main")
        assert shutil.which("gh", path=self.env["PATH"]) == str(self.fake / "gh")
        assert self.git("remote", "-v").split()[1::3] == [str(self.origin)] * 2

    def set_versions(self):
        """The present version becomes OLD wherever a release should change it."""
        now = re.search(r'^version = "(.*)"', self.read("pyproject.toml"), re.M)[1]
        for path in self.dir.rglob("*"):
            name = path.relative_to(self.dir)
            if path.is_file() and name.parts[0] not in ("docs", "bin", "tests") and path.suffix in (".py", ".toml", ".md", ".sh", ".ps1", ".html", ".yml"):
                lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
                path.write_text("".join(x if "bin/release" in x else x.replace(now, OLD) for x in lines), encoding="utf-8")
        if "Riffkit is in beta" not in self.read("README.md"):
            self.write("README.md", self.read("README.md") + f"\nRiffkit is in beta ({OLD}).\n")

    def make_venv(self):
        """A .venv with the stand-ins, and without a riffkit that would hide one missing from the wheel."""
        subprocess.run([sys.executable, "-m", "venv", "--without-pip", self.dir / ".venv"], check=True)
        self.site = next((self.dir / ".venv").glob("lib/python*/site-packages"))
        for name, text in {"pytest": PYTEST, "pytest_timeout": "", "build": BUILD}.items():
            (self.site / f"{name}.py").write_text(text)
        for name in BUILD_NEEDS:
            if spec := importlib.util.find_spec(name):
                place = Path(spec.origin)
                place = place.parent if place.name == "__init__.py" else place
                (self.site / place.name).symlink_to(place)

    def git(self, *args, at=None):
        r = subprocess.run(["git", *args], cwd=at or self.dir, env=self.env, capture_output=True, text=True)
        assert r.returncode == 0, r.stderr
        return r.stdout.strip()

    def read(self, name):
        return (self.dir / name).read_text(encoding="utf-8")

    def write(self, name, text):
        (self.dir / name).write_text(text, encoding="utf-8")

    def change(self, name, old, new):
        assert old in self.read(name)
        self.write(name, self.read(name).replace(old, new, 1))

    def commit(self, push=True):
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "a change")
        if push:
            self.git("push", "-q", "origin", "main")

    def commit_elsewhere(self, name="elsewhere.txt"):
        """Somebody else's commit on GitHub, which this clone doesn't have yet."""
        other = self.fake / "other"
        self.git("clone", "-q", str(self.origin), str(other))
        (other / name).write_text("x\n")
        self.git("add", "-A", at=other)
        self.git("commit", "-q", "-m", "elsewhere", at=other)
        self.git("push", "-q", "origin", "main", at=other)
        shutil.rmtree(other)

    def refs(self, at=None):
        return self.git("for-each-ref", "--format=%(refname) %(objectname)", at=at)

    def state(self):
        """Everything a release could change here, except dist/, which it says it fills."""
        files = {str(p.relative_to(self.dir)): hashlib.sha256(p.read_bytes()).hexdigest() for p in self.dir.rglob("*")
                 if p.is_file() and p.relative_to(self.dir).parts[0] not in (".git", ".venv", "dist")}
        return (self.git("rev-parse", "HEAD"), self.git("branch", "--show-current"), self.git("status", "--porcelain"),
                self.refs(), self.git("worktree", "list"), self.git("stash", "list"), files)

    def start(self, *args, **env):
        return subprocess.Popen(["bash", "bin/release", *args], cwd=self.dir, env=self.env | env, text=True,
                                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, start_new_session=True)

    def finish(self, process):
        out, _ = process.communicate(timeout=60)
        # True of every run, whatever happened in it.
        assert not (self.fake / "forbidden").exists(), (self.fake / "forbidden").read_text()
        assert self.git("tag", at=self.origin).split() == self.origin_tags, out
        assert list(self.tmp.iterdir()) == [], out
        return process.returncode, out

    def release(self, *args, **env):
        self.origin_tags = self.git("tag", at=self.origin).split()
        return self.finish(self.start(*args, **env))

    def stop_when_waiting(self, *args, **env):
        """Ctrl+C, which the terminal sends to the script and to what it started."""
        self.origin_tags = self.git("tag", at=self.origin).split()
        process = self.start(*args, **env)
        for _ in range(600):
            if (self.fake / "waiting").exists() or process.poll() is not None:
                break
            time.sleep(0.05)
        assert process.poll() is None, process.communicate()[0]
        os.killpg(process.pid, signal.SIGINT)
        return self.finish(process)

    def gh_calls(self):
        log = self.fake / "gh.log"
        return [" ".join(line.split()[:2]) for line in log.read_text().splitlines()] if log.exists() else []


@pytest.fixture
def clone(tmp_path):
    return Clone(tmp_path)


def refused(clone, why, *args, **env):
    """The release stops, says why, and leaves this clone and GitHub as they were."""
    before, there = clone.state(), clone.refs(at=clone.origin)
    code, out = clone.release(*(args or (NEW,)), **env)
    assert code == 1, out
    assert why in out
    assert "Traceback" not in out
    assert clone.state() == before
    assert clone.refs(at=clone.origin) == there
    assert "pr create" not in clone.gh_calls()
    return out


def test_nothing_here_can_reach_github(clone):
    r = subprocess.run(["git", "ls-remote", "https://github.com/owencorpening/riffkit"], env=clone.env, capture_output=True, text=True)
    assert r.returncode != 0 and "not allowed" in r.stderr


@can_build
def test_a_dry_run_changes_nothing(clone):
    before, there = clone.state(), clone.refs(at=clone.origin)
    code, out = clone.release(NEW, "--dry-run")
    assert code == 0, out
    assert clone.state() == before
    assert clone.refs(at=clone.origin) == there
    assert clone.gh_calls() == ["issue view"]  # which only reads
    assert "Dry run: nothing committed, pushed or merged" in out
    assert "Look at issue #90 first" in out and "/riffkit/issues/90" in out  # still open, so it reminds
    assert "    - One new thing.\n    - **Two.**\n" in out
    assert (clone.dir / "dist/riffkit-0.7.0b4-py3-none-any.whl").exists()


@can_build
def test_a_release(clone):
    clone.commit_elsewhere()  # a clone that is behind is brought up to date first
    days = [datetime.date.today()]
    code, out = clone.release(NEW)
    days.append(datetime.date.today())
    assert code == 0, out
    # Merged, pulled and tidied up.
    assert clone.git("log", "-1", "--format=%s") == "Merge pull request #9"
    assert clone.read("elsewhere.txt") == "x\n"
    assert clone.git("status", "--porcelain") == ""
    assert clone.git("branch", "--format=%(refname:short)") == "main"
    assert clone.git("branch", "--format=%(refname:short) %(objectname)", at=clone.origin) == "main " + clone.git("rev-parse", "HEAD")
    assert clone.gh_calls() == ["pr list", "pr create", "pr checks", "pr checks", "pr merge", "pr view", "issue view"]
    # The version, everywhere it is written.
    assert f'version = "{NEW}"' in clone.read("pyproject.toml")
    assert f"Riffkit is in beta ({NEW})" in clone.read("README.md")
    assert clone.git("grep", "-lF", OLD) == "CHANGELOG.md\ntests/test_release.py"
    assert clone.git("diff", "--name-only", "HEAD^1", "HEAD").split() == ["CHANGELOG.md", "README.md", "pyproject.toml"]
    # The changelog.
    assert clone.read("CHANGELOG.md") in [
        f"# Changelog\n\n## Unreleased\n\n## {NEW} ({day})\n\n- One new thing.\n- **Two.**\n\n## {OLD} (2026-01-02)\n\n- Old.\n" for day in days]
    assert clone.read(f"dist/riffkit-{NEW}-notes.md") == "- One new thing.\n- **Two.**\n"
    # The tag and the GitHub release are left to Owen, with the right commit.
    assert clone.git("tag") == f"v{OLD}"
    assert f"git tag v{NEW} {clone.git('rev-parse', 'HEAD')}\n" in out
    assert f"gh release create v{NEW} --verify-tag --prerelease" in out


def test_a_malformed_version(clone):
    for version in ("0.7", "0.7.0.1", "0.07.1", "0.7.0b4", "0.7.0-beta", "0.7.0-beta.0", "0.7.0-beta.4 ", "next", "1.0.0; ls"):
        refused(clone, "that isn't a version like 0.2.0 or 0.2.0-beta.1", version)


def test_a_command_it_doesnt_know(clone):
    before = clone.state()
    for args in ((), ("--publish",), (NEW, "0.8.0")):
        code, out = clone.release(*args)
        assert code == 2 and "Usage: bin/release" in out
    assert clone.state() == before


def test_a_lower_version(clone):
    for version in ("0.6.9", "0.7.0-beta.2", "0.7.0-alpha.9"):
        refused(clone, f"{version} is lower than the present version, {OLD}", version)


def test_versions_that_already_differ(clone):
    """Then "lower than the present version" can't be answered."""
    clone.change("README.md", f"in beta ({OLD})", "in beta (0.7.0-beta.1)")
    clone.commit()
    refused(clone, "pyproject.toml says 0.7.0-beta.3, but the README says 0.7.0-beta.1", "0.6.0-beta.1")


def test_a_version_that_doesnt_match_the_beta_label(clone):
    refused(clone, "0.7.0 isn't a beta, but the README still says Riffkit is in beta", "0.7.0")


@pytest.mark.parametrize("name", ["README.md", "new.txt"])
def test_uncommitted_changes(clone, name):
    clone.write(name, "x\n")
    refused(clone, "there are uncommitted changes")


def test_the_wrong_branch(clone):
    clone.git("switch", "-q", "-c", "other")
    refused(clone, """you're on "other"; releases are made from main""")


def test_a_leftover_release_branch(clone):
    clone.git("branch", f"release-{NEW}")
    refused(clone, f"there is already a local branch called release-{NEW}")


def test_commits_that_arent_on_github(clone):
    clone.write("new.txt", "x\n")
    clone.commit(push=False)
    refused(clone, "main has commits that aren't on GitHub yet")


def test_behind_with_commits_of_its_own(clone):
    clone.commit_elsewhere()
    clone.git("fetch", "-q")
    clone.write("new.txt", "x\n")
    clone.commit(push=False)
    refused(clone, "couldn't fast-forward main")


@pytest.mark.parametrize("where", ["here", "on GitHub"])
def test_an_existing_tag(clone, where):
    clone.git("tag", f"v{NEW}")
    if where == "on GitHub":
        clone.git("push", "-q", "origin", f"v{NEW}")
    refused(clone, f"v{NEW} is already tagged")


def test_nothing_unreleased(clone):
    clone.change("CHANGELOG.md", "- One new thing.\n- **Two.**\n", "### Fixed\n")
    clone.commit()
    refused(clone, 'nothing under "Unreleased"')


def test_entries_under_both_headings(clone):
    clone.change("CHANGELOG.md", f"## {OLD}", f"## {NEW} (2026-01-03)\n\n- Early.\n\n## {OLD}")
    clone.commit()
    refused(clone, f'entries under both "Unreleased" and {NEW}')


def test_no_venv(clone):
    shutil.rmtree(clone.dir / ".venv")
    refused(clone, "there is no .venv here")


def test_a_venv_without_a_tool(clone):
    (clone.site / "pytest_timeout.py").unlink()
    refused(clone, "the .venv lacks a tool")


@pytest.mark.skipif(importlib.util.find_spec("packaging") is None, reason="needs packaging")
def test_a_failing_test(clone):
    out = refused(clone, '"pytest" failed; its output is above', SUITE="fail")
    assert "1 failed, 4 passed" in out


@can_build
def test_a_song_in_the_wheel(clone):
    clone.write("app/My Song.mp3", "x\n")
    clone.git("add", "-f", "app/My Song.mp3")
    clone.commit()
    refused(clone, "audio, projects or model weights in a package:\napp/My Song.mp3")


@can_build
@pytest.mark.parametrize("name", [
    "riffkit_batch.py",  # imported as soon as riffkit starts
    "riffkit_app.py",  # imported only by the command that needs it
    "third_party",  # imported from inside a package
    "karaoke-display/remote.html",  # named, not imported
])
def test_a_file_missing_from_the_wheel(clone, name):
    clone.change("pyproject.toml", f'    "{name}",\n', "")
    clone.commit()
    out = refused(clone, "riffkit uses files that aren't in the wheel")
    assert re.search(rf"^{re.escape(name)}", out, re.M)


@can_build
def test_a_refused_merge_and_carrying_on(clone):
    before = clone.state()
    code, out = clone.release(NEW, GH_MERGE_FAILS="1")
    assert code == 1 and f"The pull request is open and not merged: {PR}" in out
    here = clone.state()
    assert here[:3] + here[4:] == before[:3] + before[4:]
    assert clone.git("branch", "--format=%(refname:short)", at=clone.origin).split() == ["main", f"release-{NEW}"]

    code, out = clone.release(NEW)
    assert code == 0, out
    assert "already open, so this run carries on from there" in out
    assert clone.gh_calls().count("pr create") == 1
    assert f'version = "{NEW}"' in clone.read("pyproject.toml")
    assert f"git tag v{NEW} {clone.git('rev-parse', 'HEAD')}\n" in out


@can_build
def test_a_failed_check_on_the_pull_request(clone):
    code, out = clone.release(NEW, GH_CHECKS="fail")
    assert code == 1 and "a check failed, so it wasn't merged" in out
    assert "pr merge" not in clone.gh_calls()
    assert clone.git("status", "--porcelain") == "" and clone.git("branch", "--format=%(refname:short)") == "main"


@pytest.mark.skipif(importlib.util.find_spec("packaging") is None, reason="needs packaging")
def test_ctrl_c_during_the_tests(clone):
    before, there = clone.state(), clone.refs(at=clone.origin)
    code, out = clone.stop_when_waiting(NEW, SUITE="wait")
    assert code == 130 and "bin/release: stopped.\nNothing was changed." in out
    assert clone.state() == before
    assert clone.refs(at=clone.origin) == there


@can_build
def test_ctrl_c_while_waiting_for_github(clone):
    code, out = clone.stop_when_waiting(NEW, GH_CHECKS="wait")
    assert code == 130 and f"The pull request is open and not merged: {PR}" in out
    assert "pr merge" not in clone.gh_calls()
    assert clone.git("status", "--porcelain") == "" and clone.git("branch", "--format=%(refname:short)") == "main"
