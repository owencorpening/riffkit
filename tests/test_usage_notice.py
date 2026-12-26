import os
import subprocess
import sys
from pathlib import Path

import pytest

import usage_notice as un


def test_config_dir_per_platform(tmp_path):
    assert un.config_dir({}, tmp_path, "linux") == tmp_path / ".config" / "riffkit"
    assert un.config_dir({"XDG_CONFIG_HOME": "/x"}, tmp_path, "linux") == Path("/x/riffkit")
    assert un.config_dir({}, tmp_path, "darwin") == tmp_path / "Library" / "Application Support" / "riffkit"
    assert un.config_dir({"APPDATA": "C:/A"}, tmp_path, "win32") == Path("C:/A/riffkit")


def test_shown_once_then_remembered(tmp_path):
    shown, asked = [], []
    un.ensure_accepted(tmp_path, interactive=True, ask=asked.append, out=shown.append)
    assert asked == [un.PROMPT] and "right to use" in shown[0]
    assert un.accepted(tmp_path)
    shown.clear(); asked.clear()
    un.ensure_accepted(tmp_path, interactive=True, ask=asked.append, out=shown.append)
    assert shown == [] and asked == []


def test_not_a_terminal_prints_but_does_not_record(tmp_path):
    shown = []
    un.ensure_accepted(tmp_path, interactive=False, ask=pytest.fail, out=shown.append)
    assert "not legal advice" in shown[0]
    assert not un.accepted(tmp_path)


def test_no_input_is_not_a_terminal():
    """stdin=DEVNULL is NUL on Windows, where isatty() alone says True."""
    result = subprocess.run(
        [sys.executable, "-c", "import usage_notice; print(usage_notice.stdin_is_terminal())"],
        cwd=Path(un.__file__).parent, stdin=subprocess.DEVNULL, capture_output=True, text=True, check=True)
    assert result.stdout.strip() == "False"


def test_ctrl_c_stops_without_recording(tmp_path):
    def ask(_):
        raise KeyboardInterrupt
    with pytest.raises(SystemExit):
        un.ensure_accepted(tmp_path, interactive=True, ask=ask, out=lambda *_: None)
    assert not un.accepted(tmp_path)


def test_new_wording_version_shows_again(tmp_path, monkeypatch):
    un.ensure_accepted(tmp_path, interactive=True, ask=lambda _: "", out=lambda *_: None)
    monkeypatch.setattr(un, "NOTICE_VERSION", un.NOTICE_VERSION + "-next")
    assert not un.accepted(tmp_path)


def test_notice_is_short():
    assert len(un.NOTICE.splitlines()) <= 6


def _plain(text):
    """Text without quote marks or line breaks, to compare wording only."""
    return " ".join(text.replace("\n>", "\n").split())


def test_readme_agrees_with_the_notice():
    readme = (Path(un.__file__).parent / "README.md").read_text(encoding="utf-8")
    assert _plain(un.NOTICE.removeprefix("Before you start: use")) in _plain(readme)
    assert "riffkit rights" in readme


def test_notice_covers_every_point():
    text = _plain(un.NOTICE)
    for words in ("right to use", "no rights to the recording", "stems, lyrics or chords",
                  "your own practice and study", "sharing or performing it needs your own rights",
                  "source you're entitled to use", "not legal advice",
                  "Splitting songs into stems with this free version is for non-commercial use only"):
        assert words in text, words


def test_readme_says_it_of_all_splitting_not_only_demucs():
    readme = _plain((Path(un.__file__).parent / "README.md").read_text(encoding="utf-8"))
    assert "Stem splitting is for non-commercial use." in readme
    assert "so splitting with Demucs is for non-commercial use" not in readme


def test_help_has_both_points_and_the_command(tmp_path):
    result = _run(["riffkit.py", "--help"], tmp_path, stdin=subprocess.DEVNULL, capture_output=True)
    text = "".join(result.stdout.split())  # argparse may break a line inside "non-commercial"
    assert result.returncode == 0
    for words in (un.SHORT, "`riffkit rights` shows the whole notice"):
        assert "".join(words.split()) in text
    assert "right to use" in un.SHORT and "non-commercial use only" in un.SHORT


def test_someone_who_accepted_version_2_sees_the_new_one_once(tmp_path):
    (tmp_path / "usage-notice-accepted").write_text("2 2026-12-24\n")
    shown = []
    for _ in range(2):
        un.ensure_accepted(tmp_path, interactive=True, ask=lambda _: "", out=shown.append)
    assert len(shown) == 1 and "non-commercial" in shown[0]


def _run(code, tmp_path, **kwargs):
    env = {**os.environ, "HOME": str(tmp_path), "XDG_CONFIG_HOME": str(tmp_path), "APPDATA": str(tmp_path)}
    return subprocess.run([sys.executable, *code], cwd=Path(un.__file__).parent, env=env,
                          text=True, timeout=60, **kwargs)


def test_without_a_terminal_it_goes_to_stderr_and_never_waits(tmp_path):
    # An open pipe that never sends anything: waiting for a key would hang.
    r, w = os.pipe()
    try:
        result = _run(["-c", "import usage_notice as un; un.ensure_accepted(); print('done')"],
                      tmp_path, stdin=r, capture_output=True)
    finally:
        os.close(r)
        os.close(w)
    assert result.returncode == 0
    assert result.stdout == "done\n"
    assert "right to use" in result.stderr and un.AGAIN in result.stderr


def test_rights_command_shows_it_again(tmp_path):
    for _ in range(2):
        result = _run(["riffkit.py", "rights"], tmp_path, stdin=subprocess.DEVNULL, capture_output=True)
        assert result.returncode == 0
        assert result.stdout.strip() == un.NOTICE
    assert not list(tmp_path.rglob("usage-notice-accepted"))


@pytest.mark.skipif(sys.platform == "win32", reason="needs a pseudo-terminal")
def test_in_a_terminal_it_asks_once_and_keeps_stdout_clean(tmp_path):
    import pty

    code = ["-c", "import usage_notice as un; un.ensure_accepted(); print('done')"]
    for run in ("first", "second"):
        ours, theirs = pty.openpty()
        try:
            os.write(ours, b"\n")  # Enter, already typed
            result = _run(code, tmp_path, stdin=theirs, stdout=subprocess.PIPE, stderr=theirs)
            os.set_blocking(ours, False)
            try:
                seen = os.read(ours, 65536).decode()
            except BlockingIOError:
                seen = ""
        finally:
            os.close(ours)
            os.close(theirs)
        assert result.returncode == 0 and result.stdout == "done\n"
        assert ("I understand" in seen) == (run == "first")


@pytest.mark.skipif(sys.platform == "win32", reason="needs a pseudo-terminal")
def test_hidden_prompt_never_waits(tmp_path):
    """stderr sent to a file: nobody would see the question, so don't ask."""
    import pty

    ours, theirs = pty.openpty()
    try:
        result = _run(["-c", "import usage_notice as un; un.ensure_accepted(); print('done')"],
                      tmp_path, stdin=theirs, capture_output=True)
    finally:
        os.close(ours)
        os.close(theirs)
    assert result.stdout == "done\n"


def test_a_script_can_accept_only_the_wording_it_was_given(tmp_path):
    def rights(*args):
        return _run(["riffkit.py", "rights", *args], tmp_path, stdin=subprocess.DEVNULL, capture_output=True)

    status = rights("--status").stdout
    assert status.splitlines()[0] == f"needed {un.NOTICE_VERSION}" and un.NOTICE in status
    for wrong in (["--accept"], ["--accept", "1"], ["--accept", un.NOTICE_VERSION, "x"], ["--yes"]):
        assert rights(*wrong).returncode != 0
    assert rights("--status").stdout.startswith("needed")
    assert rights("--accept", un.NOTICE_VERSION).returncode == 0
    assert rights("--status").stdout.splitlines()[0] == "accepted"
