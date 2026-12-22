"""The usage-and-rights notice riffkit shows the first time it runs.

Shown once, before the first song is processed. Pressing Enter ("I
understand") records the choice in riffkit's settings folder, so it isn't
shown again. When riffkit isn't run from a terminal (a script, an AI
assistant), the notice is printed and riffkit carries on, but nothing is
recorded, so it shows again until someone confirms it in a terminal.
"""

from __future__ import annotations

import os
import sys
from datetime import date
from pathlib import Path

# Bump when the wording changes in a way people should see again.
NOTICE_VERSION = "1"

NOTICE = """\
Before you start: Riffkit is for audio you have the right to use.
It grants no rights to the stems, lyrics or projects it makes. They are for
your own practice and study; sharing or performing them in public needs your
own rights. Lyric text is copyrighted: use a source you're entitled to use.
Details: "Usage and rights" in the README. This is not legal advice."""

PROMPT = 'Press Enter for "I understand" (Ctrl+C to stop): '


def config_dir(env=os.environ, home: Path | None = None, platform: str = sys.platform) -> Path:
    """riffkit's settings folder: %APPDATA%\\riffkit, ~/Library/Application
    Support/riffkit, or $XDG_CONFIG_HOME/riffkit (~/.config/riffkit)."""
    home = home or Path.home()
    if platform.startswith("win"):
        return Path(env.get("APPDATA") or home / "AppData" / "Roaming") / "riffkit"
    if platform == "darwin":
        return home / "Library" / "Application Support" / "riffkit"
    return Path(env.get("XDG_CONFIG_HOME") or home / ".config") / "riffkit"


def _marker(directory: Path) -> Path:
    return directory / "usage-notice-accepted"


def accepted(directory: Path) -> bool:
    try:
        return _marker(directory).read_text().split()[0] == NOTICE_VERSION
    except (OSError, IndexError):
        return False


def stdin_is_terminal() -> bool:
    """Whether someone can press Enter. On Windows isatty() is also true for
    NUL (stdin=subprocess.DEVNULL, "< NUL"), so ask for the console itself."""
    if sys.stdin is None or not sys.stdin.isatty():
        return False
    if sys.platform != "win32":
        return True
    import ctypes
    import msvcrt
    from ctypes import wintypes

    handle = wintypes.HANDLE(msvcrt.get_osfhandle(sys.stdin.fileno()))
    return bool(ctypes.windll.kernel32.GetConsoleMode(handle, ctypes.byref(wintypes.DWORD())))


def ensure_accepted(directory: Path | None = None, interactive: bool | None = None,
                    ask=input, out=print) -> None:
    """Show the notice unless it was already accepted. In a terminal, wait
    for Enter and remember it; Ctrl+C or end of input stops riffkit."""
    directory = directory or config_dir()
    if accepted(directory):
        return
    if interactive is None:
        interactive = stdin_is_terminal()
    out("\n" + NOTICE + "\n")
    if not interactive:
        return
    try:
        ask(PROMPT)
    except (KeyboardInterrupt, EOFError):
        out("\nStopped. Nothing was processed.")
        sys.exit(1)
    try:
        directory.mkdir(parents=True, exist_ok=True)
        _marker(directory).write_text(f"{NOTICE_VERSION} {date.today().isoformat()}\n")
    except OSError as e:
        out(f"(Couldn't save that choice, so you'll see this again: {e})")
