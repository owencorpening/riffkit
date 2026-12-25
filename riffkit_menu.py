"""`riffkit setup-menu` and `riffkit remove-menu`: Riffkit in the Linux
applications menu, for this user only.

The menu entry runs a small shell script, not Python: if Riffkit was moved,
removed or its Python broke, the script is what can still say so.
"""

from __future__ import annotations

import argparse
import os
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

import riffkit_setup

ICONS = Path(__file__).resolve().parent / "brand" / "exports" / "linux-hicolor"

START_SCRIPT = """\
#!/bin/sh
# Made by `riffkit setup-menu`; the applications menu runs it.
# `riffkit remove-menu` takes it away.
kept_log={log}

tell() {{
    {{ notify-send -u critical -i riffkit -- "Riffkit ran into a problem" "$1" ||
      zenity --error --no-markup --title=Riffkit --text="$1" ||
      kdialog --title Riffkit --error "$1" ||
      xmessage "Riffkit: $1"; }} >/dev/null 2>&1
}}

for file in {needed}; do
    if [ ! -e "$file" ]; then
        tell "Riffkit isn't where it was: $file is missing. If you moved it, run its setup-menu command again. If you removed it, delete $0 and {entry_shown}"
        exit 1
    fi
done

log=$(mktemp) || log=/dev/null
# The address on the normal output has the page's token in it: not kept.
{command} app --from-menu >/dev/null 2>"$log"
code=$?
if [ "$code" -ne 0 ]; then
    why=$(grep '^Error: ' "$log" | tail -n 1)
    [ -n "$why" ] || why=$(grep -v '^[[:space:]]*$' "$log" | tail -n 1)
    cp "$log" "$kept_log" 2>/dev/null
    tell "${{why:-It ended with code $code.}} (More in $kept_log)"
fi
[ "$log" = /dev/null ] || rm -f "$log"
exit "$code"
"""


def data_dir(env=os.environ, home: Path | None = None) -> Path:
    given = Path(env.get("XDG_DATA_HOME") or "")
    return given if given.is_absolute() else (home or Path.home()) / ".local" / "share"


def desktop_quote(path: str) -> str:
    """One argument of Exec=, by the Desktop Entry rules: quoted, then escaped
    again as a string, with % doubled because %f and the like mean something."""
    if any(ord(c) < 32 for c in path):
        raise ValueError(f"a menu entry can't start something in a folder with this name: {path!r}")
    for c in '\\"`$':
        path = path.replace(c, "\\" + c)
    return '"' + path.replace("\\", "\\\\").replace("%", "%%") + '"'


def _places(data: Path) -> dict[str, Path]:
    return {"entry": data / "applications" / "riffkit.desktop",
            "script": data / "riffkit" / "start-from-menu.sh",
            "log": data / "riffkit" / "start-from-menu.log"}


def _icon_places(data: Path) -> list[tuple[Path, Path]]:
    return [(icon, data / "icons" / "hicolor" / icon.relative_to(ICONS)) for icon in sorted(ICONS.glob("*/apps/riffkit.*"))]


def _refresh(data: Path) -> None:
    """Most desktops notice by themselves; some want to be told."""
    tool = shutil.which("update-desktop-database")
    if tool:
        subprocess.run([tool, "-q", str(data / "applications")], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    icons = data / "icons" / "hicolor"
    if icons.is_dir():
        os.utime(icons)  # an icon cache older than this is not used


def add(data: Path | None = None, command: list[str] | None = None, out=print) -> None:
    data, command = data or data_dir(), command or riffkit_setup.riffkit_command()
    at = _places(data)
    entry = "\n".join([
        "[Desktop Entry]", "Type=Application", "Name=Riffkit",
        "Comment=Turn songs into REAPER practice projects",
        f"Exec=/bin/sh {desktop_quote(str(at['script']))}",
        "Icon=riffkit", "Terminal=false", "StartupNotify=false", "Categories=AudioVideo;Audio;",
        "Keywords=REAPER;stems;practice;karaoke;lyrics;"]) + "\n"
    script = START_SCRIPT.format(
        log=shlex.quote(str(at["log"])), needed=" ".join(map(shlex.quote, command)), command=shlex.join(command),
        entry_shown=str(at["entry"]).translate({ord(c): "\\" + c for c in '\\"`$'}))
    for source, dest in _icon_places(data):
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, dest)
    for place, text in ((at["script"], script), (at["entry"], entry)):  # the entry last: it needs the rest
        place.parent.mkdir(parents=True, exist_ok=True)
        place.write_text(text, encoding="utf-8")
    _refresh(data)
    out(f"Riffkit is in your applications menu.\n  menu entry  {at['entry']}\n  starts      {shlex.join(command)} app\n"
        "To take it out again: riffkit remove-menu")


def remove(data: Path | None = None, out=print) -> None:
    data = data or data_dir()
    at = _places(data)
    there = at["entry"].exists()
    for place in (*at.values(), *(dest for _, dest in _icon_places(data))):
        place.unlink(missing_ok=True)
    try:
        at["script"].parent.rmdir()
    except OSError:
        pass  # not there, or holds something else
    _refresh(data)
    out("Riffkit is out of your applications menu. Riffkit itself is still installed." if there
        else "Riffkit wasn't in your applications menu.")


def main(argv: list[str]) -> int:
    adding = argv[0] == "setup-menu"
    parser = argparse.ArgumentParser(prog=f"riffkit {argv[0]}", description=(
        "Put Riffkit in the applications menu (Linux), to open its page without a terminal." if adding else
        "Take Riffkit out of the applications menu. Riffkit stays installed."))
    parser.parse_args(argv[1:])
    if not sys.platform.startswith("linux"):
        print("Error: this works on Linux only so far. `riffkit app` opens the same page.", file=sys.stderr)
        return 1
    try:
        add() if adding else remove()
    except (OSError, ValueError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1
    return 0
