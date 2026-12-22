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
    monkeypatch.setattr(un, "NOTICE_VERSION", "2")
    assert not un.accepted(tmp_path)


def test_notice_is_short():
    assert len(un.NOTICE.splitlines()) <= 6
