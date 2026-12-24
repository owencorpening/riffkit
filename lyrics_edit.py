"""
riffkit edit-lyrics: fix a song's lyrics before they reach the TV

    riffkit edit-lyrics "<song folder>"            write lyrics_edit.txt
    riffkit edit-lyrics "<song folder>" --apply    use the corrected file

lyrics_edit.txt has one line of lyrics per row, "[mm:ss.xx] words". Change
the words or the time, delete a row, or add one. --apply writes the result to
lyrics.json and to the song's copy in REAPER's web root, which karaoke.html
and remote.html read. Rows left alone keep their exact times; a changed row
keeps the word times that still fit. Stdlib only.
"""

from __future__ import annotations

import argparse
import difflib
import json
import re
import sys
import urllib.parse
from pathlib import Path

import lyrics_source
import song_pages

EDIT_NAME = "lyrics_edit.txt"
NEAR_SECONDS = 3.0  # a row with new words and a new time is still the old line this close by
HEADER = """\
# Fix the words or the time of a line, then save this file.
# Each line is [minutes:seconds] words. A later time shows the line later.
# Delete a line to remove it; add one with its own time. # lines are ignored.
"""
_TAG_RE = re.compile(r"\[[A-Za-z#]+:.*\]$")  # LRC tags such as [ar:Artist]
_TIME_RE = re.compile(r"\[\d+:[0-5]?\d(?:\.\d{1,3})?\]")


class EditError(Exception):
    """Something the user has to fix; nothing was written."""


def _cs(seconds: float) -> int:
    """Hundredths of a second, the precision of the edit file."""
    return round(float(seconds) * 100)


def _text(seg: dict) -> str:
    return " ".join(str(seg.get("text", "")).split())


def to_edit_text(segments: list[dict]) -> str:
    """The edit file for these segments, in time order."""
    rows = []
    for seg in sorted(segments, key=lambda s: float(s["start"])):
        if _text(seg):
            minutes, cs = divmod(_cs(seg["start"]), 6000)
            rows.append(f"[{minutes:02d}:{cs // 100:02d}.{cs % 100:02d}] {_text(seg)}\n")
    return HEADER + "\n" + "".join(rows)


def parse_edit_text(text: str) -> list[tuple[float, str]]:
    """(start, words) per row, by time. A row that can't be read is an error,
    not a line that silently goes missing."""
    rows = []
    for number, raw in enumerate(text.lstrip("\ufeff").splitlines(), start=1):
        raw = raw.strip()
        if not raw or raw.startswith("#") or _TAG_RE.fullmatch(raw):
            continue
        entries = lyrics_source.parse_lrc(raw) if _TIME_RE.match(raw) else []
        if not entries or any(re.match(r"\[\d", words) for _, words in entries):
            raise EditError(f"line {number} needs a time like [01:23.45] in front: {raw}")
        rows += [(t, " ".join(words.split())) for t, words in entries if words]
    if not rows:
        raise EditError("there are no lyrics lines in it")
    rows.sort(key=lambda r: r[0])
    return rows


def _alike(a: str, b: str) -> bool:
    return difflib.SequenceMatcher(None, lyrics_source.normalize(a), lyrics_source.normalize(b),
                                   autojunk=False).ratio() >= 0.5


def _match_rows(rows: list[tuple[float, str]], old: list[dict]) -> list[dict | None]:
    """The old segment each row came from, or None for a new row.

    Surest matches first: untouched, then same time (new words), then same
    words (new time; the nearest, as choruses repeat), then close
    by with mostly the same words.
    """
    found: list[dict | None] = [None] * len(rows)
    free = list(old)
    same_time = lambda t, w, s: _cs(t) == _cs(s["start"])  # noqa: E731
    same_words = lambda t, w, s: w == _text(s)  # noqa: E731
    for test in (
        lambda *a: same_time(*a) and same_words(*a),
        same_time,
        same_words,
        lambda t, w, s: abs(t - float(s["start"])) <= NEAR_SECONDS and _alike(w, _text(s)),
    ):
        for i, (t, words) in enumerate(rows):
            if found[i] is None:
                candidates = [s for s in free if test(t, words, s)]
                if candidates:
                    best = min(candidates, key=lambda s: abs(t - float(s["start"])))
                    found[i] = best
                    free = [s for s in free if s is not best]
    return found


def apply_rows(rows: list[tuple[float, str]], old: list[dict]) -> tuple[list[dict], int]:
    """(new segments, how many rows were changed or added)."""
    old = [s for s in old if _text(s)]
    all_words = lyrics_source.heard_words({"segments": old})
    out, changed_rows = [], set()
    for i, ((t, words), was) in enumerate(zip(rows, _match_rows(rows, old))):
        if was and _cs(t) == _cs(was["start"]) and words == _text(was):
            out.append(dict(was))
            continue
        changed_rows.add(i)
        if was:
            start = float(was["start"]) if _cs(t) == _cs(was["start"]) else t
            moved = start - float(was["start"])
            end = float(was["end"]) + moved
        else:  # new row: up to the end of the line it was split from, if any
            start, moved = t, 0.0
            end = next((float(s["end"]) for s in old if float(s["start"]) <= t < float(s["end"])),
                       t + lyrics_source.LAST_LINE_SECONDS)
        seg = {**(was or {}), "start": start, "end": end, "text": " " + words}
        # Word times: a moved line takes its own words' times along.
        seg["words"] = ([(w + moved, word) for w, word in lyrics_source.heard_words({"segments": [was]})]
                        if moved else all_words)
        out.append(seg)
    for i, seg in enumerate(out):
        if i + 1 < len(out) and {i, i + 1} & changed_rows:
            seg["end"] = min(float(seg["end"]), float(out[i + 1]["start"]))
        if i in changed_rows:
            # Lyrics with line times only stay that way.
            seg["words"] = lyrics_source.time_line_words(seg, seg["words"])[0] if all_words else []
        seg["id"] = i
    return out, len(changed_rows)


def _same_file(a: Path, b: Path) -> bool:
    try:
        return a.samefile(b)
    except OSError:
        return False


def publish(lyrics_json: Path, before: bytes, songs_dir: Path, song: str) -> list[Path]:
    """Update this song's copies in REAPER's songs folder; return their paths.

    First the file its project names, which the pages load by themselves.
    Then copies made by hand, for pages opened with ?src=.

    A copy is a file with exactly the lyrics from before the edit, whatever
    its name. With none, the song is added as <song>.json, but a different
    file already using that name is never overwritten.
    """
    new = lyrics_json.read_bytes()
    names = {song_pages.stored_lyrics_file(p) for p in lyrics_json.parent.glob("*.RPP")} - {None}
    own = [song_pages.put_on_pages(lyrics_json, songs_dir, name, song) for name in sorted(names)]
    copies = [p for p in sorted(songs_dir.glob("*.json"))
              if p.is_file() and (_same_file(p, lyrics_json) or p.read_bytes() in (before, new))
              and p not in own]
    if not copies and not own:
        target = songs_dir / f"{song}.json"
        if target.exists() or target.is_symlink():
            return []
        copies = [target]
    for path in copies:
        if not _same_file(path, lyrics_json):
            path.write_bytes(new)
    return own + copies


def _song_files(path: Path) -> tuple[Path, str]:
    """(lyrics.json, song name) for a song folder or a file in it."""
    path = path.expanduser().resolve()
    folder = path if path.is_dir() else path.parent
    lyrics_json = path if path.suffix.lower() == ".json" else folder / "lyrics.json"
    if not lyrics_json.is_file():
        raise EditError(f"no lyrics.json in {folder}. Give the song's folder, the one with its .RPP")
    projects = list(folder.glob("*.RPP"))
    return lyrics_json, projects[0].stem if len(projects) == 1 else folder.name


def _load(lyrics_json: Path) -> tuple[bytes, dict]:
    before = lyrics_json.read_bytes()
    try:
        doc = json.loads(before.decode("utf-8"))
        for seg in doc["segments"]:
            float(seg["start"]), float(seg["end"])
    except (ValueError, KeyError, TypeError):
        raise EditError(f"{lyrics_json} isn't a riffkit lyrics file") from None
    return before, doc


def is_corrected(lyrics_json: Path) -> bool:
    """Whether someone has worked on these lyrics, so that running riffkit on
    the song again must keep them. The edit file counts too: its rows belong
    to the lyrics it was written from, and older versions left no mark."""
    if not lyrics_json.is_file():
        return False
    try:
        _, doc = _load(lyrics_json)
    except (EditError, OSError):
        return False
    return bool(doc.get("edited")) or lyrics_json.with_name(EDIT_NAME).exists()


def write_edit_file(path: Path, out=print) -> Path:
    lyrics_json, _ = _song_files(path)
    _, doc = _load(lyrics_json)
    edit_file = lyrics_json.with_name(EDIT_NAME)
    text = to_edit_text(doc["segments"])
    if edit_file.exists() and edit_file.read_text(encoding="utf-8-sig") != text:
        out(f"Kept {edit_file}: it differs from the current lyrics.\n"
            "Add --apply to use it, or delete it to start again from the current lyrics.")
        return edit_file
    edit_file.write_text(text, encoding="utf-8")
    out(f"Wrote {edit_file}\n"
        "Fix the words or times in any text editor and save. Then run the same command with --apply.")
    return edit_file


def apply_edit_file(path: Path, web_root: Path, port: int, out=print) -> list[Path]:
    lyrics_json, song = _song_files(path)
    before, doc = _load(lyrics_json)
    edit_file = lyrics_json.with_name(EDIT_NAME)
    if not edit_file.exists():
        raise EditError(f"no {EDIT_NAME} yet. Run the command without --apply first")
    try:
        rows = parse_edit_text(edit_file.read_text(encoding="utf-8"))
    except UnicodeDecodeError:
        raise EditError(f"{edit_file} isn't UTF-8 text. Save it as UTF-8") from None
    except EditError as err:
        raise EditError(f"{edit_file}: {err}") from None

    count = sum(1 for s in doc["segments"] if _text(s))
    segments, changed = apply_rows(rows, doc["segments"])
    if changed or len(segments) != count:
        doc["segments"] = segments
        doc["edited"] = True
        if "text" in doc:
            doc["text"] = " ".join(_text(s) for s in segments)
        lyrics_json.write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")
        edit_file.write_text(to_edit_text(segments), encoding="utf-8")
    out(f"{changed} line(s) changed or added; {len(segments)} lines now (was {count}): {lyrics_json}")

    songs_dir = web_root / "songs"
    if not songs_dir.is_dir():
        out(f"Not on the TV page yet: {songs_dir} doesn't exist. Run riffkit setup-reaper, then --apply again.")
        return []
    copies = publish(lyrics_json, before, songs_dir, song)
    if not copies:
        out(f"Not on the TV page yet: {songs_dir / (song + '.json')} holds other lyrics, so it was left alone.\n"
            f"If it is this song, copy {lyrics_json} over it.")
        return []
    named = {song_pages.stored_lyrics_file(p) for p in lyrics_json.parent.glob("*.RPP")}
    out("TV page updated. Open or reload:")
    for copy in copies:
        if copy.name in named:
            out(f"  http://localhost:{port}/karaoke.html  (with this song's project open in REAPER)")
            continue
        out(f"  http://localhost:{port}/karaoke.html?src=songs/{urllib.parse.quote(copy.name)}")
    return copies


def main(argv=None) -> int:
    import riffkit_setup

    ap = argparse.ArgumentParser(
        prog="riffkit edit-lyrics",
        description="Fix wrong words or line times: writes the lyrics to a text file to "
                    "correct, then --apply puts them on the TV page.")
    ap.add_argument("song", type=Path, help="the song's folder (the one with its .RPP and lyrics.json)")
    ap.add_argument("--apply", action="store_true", help=f"use the corrected {EDIT_NAME}")
    ap.add_argument("--web-root", type=Path, help="REAPER's web root, if not the usual place "
                                                  "(as for setup-reaper)")
    args = ap.parse_args(argv)
    try:
        if args.apply:
            root = args.web_root or riffkit_setup.web_root_in_use()
            port = riffkit_setup.web_port(root.parent)
            apply_edit_file(args.song, root, port or riffkit_setup.DEFAULT_PORT)
        else:
            write_edit_file(args.song)
    except (EditError, OSError) as err:
        print(f"Error: {err}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
