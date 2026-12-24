"""The usage-and-rights notice riffkit shows the first time it runs.

Shown once, before the first song is processed. Pressing Enter ("I
understand") records the choice in riffkit's settings folder, so it isn't
shown again. When riffkit isn't run from a terminal (a script, an AI
assistant), the notice is printed and riffkit carries on, but nothing is
recorded, so it shows again until someone confirms it in a terminal.

It all goes to stderr, so output that scripts read doesn't change.
`riffkit rights` prints the notice again at any time.
"""

from __future__ import annotations

import os
import sys
from datetime import date
from pathlib import Path

# Bump when the wording changes in a way people should see again.
NOTICE_VERSION = "2"

# The one copy of the wording. The README's "Usage and rights" section quotes it
# (tests/test_usage_notice.py checks that they agree).
NOTICE = """\
Before you start: use Riffkit only on audio you have the right to use.
It grants no rights to the recording, or to the stems, lyrics or chords that
come from it. What it makes is for your own practice and study; sharing or
performing it needs your own rights. Lyric text is copyrighted, so it must
come from a source you're entitled to use. This is not legal advice."""

AGAIN = "To see this again: riffkit rights"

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


def can_ask() -> bool:
    """Someone can both see the question (stderr) and answer it (stdin)."""
    return sys.stderr is not None and sys.stderr.isatty() and stdin_is_terminal()


def _say(text: str) -> None:
    print(text, file=sys.stderr, flush=True)


def _ask(prompt: str) -> str:
    # input(prompt) can write the prompt to stdout.
    print(prompt, end="", file=sys.stderr, flush=True)
    return input()


def show() -> int:
    """`riffkit rights`: the notice, without asking or recording anything."""
    print(NOTICE)
    return 0


def ensure_accepted(directory: Path | None = None, interactive: bool | None = None,
                    ask=_ask, out=_say) -> None:
    """Show the notice unless it was already accepted. In a terminal, wait
    for Enter and remember it; Ctrl+C or end of input stops riffkit."""
    directory = directory or config_dir()
    if accepted(directory):
        return
    if interactive is None:
        interactive = can_ask()
    out("\n" + NOTICE + "\n" + AGAIN + "\n")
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
