"""The link between a project and the TV and phone pages.

Each project riffkit makes stores the name of its lyrics file, which sits in
REAPER's web root under songs/. karaoke.html and remote.html ask REAPER for
that value (GET/PROJEXTSTATE/riffkit/lyrics) and so follow the open project.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import unicodedata
from pathlib import Path

# Only names like this are ever stored, and the pages refuse anything else, so
# a project from someone else can't point them at another path or address.
LYRICS_FILE_RE = re.compile(r"[A-Za-z0-9-]+\.json")
# The way REAPER 7.45 writes SetProjExtState(0, "riffkit", "lyrics", ...).
_STORED_RE = re.compile(r'^\s*<EXTSTATE\s*$.*?^\s*<RIFFKIT\s*$.*?^\s*LYRICS\s+"?([^"\r\n]*?)"?\s*$', re.M | re.S | re.I)


def lyrics_file_name(project_file: Path) -> str:
    """This project's file in songs/: its title in plain letters, then a code
    from its full path. Two songs with one title get different files, and
    making the same song again gets the same one."""
    path = Path(project_file).resolve()
    plain = unicodedata.normalize("NFKD", path.stem).encode("ascii", "ignore").decode()
    title = re.sub(r"[^A-Za-z0-9]+", "-", plain).strip("-")[:60] or "song"
    code = hashlib.sha256(os.path.normcase(path).encode("utf-8", "surrogateescape")).hexdigest()[:10]
    return f"{title}-{code}.json"


def project_block(lyrics_file: str) -> str:
    """The lines that store lyrics_file in a .RPP."""
    if not LYRICS_FILE_RE.fullmatch(lyrics_file):
        raise ValueError(f"not a lyrics file name: {lyrics_file!r}")
    return f'  <EXTSTATE\n    <RIFFKIT\n      LYRICS "{lyrics_file}"\n    >\n  >'


def stored_lyrics_file(project_file: Path) -> str | None:
    """The name stored in a project, or None (an older project, or not ours)."""
    try:
        text = Path(project_file).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    found = _STORED_RE.search(text)
    return found.group(1) if found and LYRICS_FILE_RE.fullmatch(found.group(1)) else None


def put_on_pages(lyrics_json: Path | None, songs_dir: Path, name: str, title: str, chords=None) -> Path:
    """Write the song's lyrics, with its title and chords, to songs_dir/name.

    lyrics_json None is a song without lyrics. chords are (start, end, name), named as
    they are played now; None keeps the ones the pages have."""
    doc = json.loads(Path(lyrics_json).read_text(encoding="utf-8")) if lyrics_json else {"segments": []}
    if chords is None:
        chords = _on_pages(songs_dir / name).get("chords") or []
    else:
        chords = [{"start": start, "end": end, "name": text} for start, end, text in chords]
    return _swap_in(songs_dir / name, {**doc, "title": title, **({"chords": chords} if chords else {})})


def change_chords(songs_dir: Path, name: str, chords) -> bool:
    """Put these chords in a song the pages already have. False if they don't."""
    doc = _on_pages(songs_dir / name)
    if not doc:
        return False
    _swap_in(songs_dir / name, {**doc, "chords": [{"start": start, "end": end, "name": text} for start, end, text in chords]})
    return True


def _on_pages(path: Path) -> dict:
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return doc if isinstance(doc, dict) else {}


def _swap_in(target: Path, doc: dict) -> Path:
    """Write the file whole, so a page never reads half of one."""
    part = target.with_name(f".{target.name}.{os.getpid()}.part")
    try:
        part.write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(part, target)
    finally:
        part.unlink(missing_ok=True)
    return target
