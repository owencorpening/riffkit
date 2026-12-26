#!/usr/bin/env python3
"""
Measure how early or late riffkit's lyric lines are, against times marked by hand.

    .venv/bin/python scripts/score_timing.py <marks.txt> <song folder>

marks.txt has one row per sung line: the time the singing starts, then the words.

    0:12.4  the blue kettle sings at noon
    0:17.9  we walk the long road home

Blank lines and lines starting with # are ignored. docs/TESTING.md says how to
make one. A row can also have the time its last word stops, 0:12.4-0:16.1; then
the ends are scored too: how early or late riffkit ends the line. Ends don't
count towards PASS or FAIL. The song folder is the one riffkit made, with lyrics.json and the
.RPP; a single lyrics .json or .RPP works too.

Prints how early or late each line is, then PASS or FAIL against the "Lyric
timing" row of docs/DONE_CRITERIA.md: 9 of 10 sung lines within 1 s. A marked
line riffkit doesn't have is listed and counts as not on time. Wrong words
don't count against a line. A sung line that starts partway along a riffkit
line is timed by its first word, which is when the TV page lights it up. Nothing is written or changed.

Exit code: 0 PASS, 1 FAIL, 2 something couldn't be read. Stdlib only.
"""

from __future__ import annotations

import argparse
import difflib
import json
import re
import statistics
import sys
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import song_pages  # noqa: E402
from lyrics_source import normalize  # noqa: E402

# Lyrics can hold letters a Windows console can't print: show ? instead of failing.
for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        _stream.reconfigure(errors="replace")

ON_TIME_SECONDS = 1.0
PASS_SHARE = (9, 10)
ROUNDING = 1e-6

SAME_PLACE = 0.05       # two riffkit files this close agree on a line's time
MIN_WORDS_SHARE = 0.5   # this share of a line's words has to match
FAR_SECONDS = 20.0      # time stops telling two equal lines apart beyond this
NEARBY_SECONDS = 5.0    # a line with other words, between two matched ones
OUT_OF_ORDER_SECONDS = 30.0
MIN_PATTERN_LINES = 5
PATTERN_SPREAD = 0.5    # lines this close to the pattern follow it
PATTERN_SHARE = 0.7

INSIDE = "starts inside a longer line"

_TIME = r"(\d+):([0-5]?\d(?:[.,]\d+)?)"
_MARK_RE = re.compile(rf"\[?{_TIME}(?:\s*-\s*{_TIME})?\]?\s+(\S.*)")
_POSITION_RE = re.compile(r"POSITION\s+(-?[\d.]+)")
_LENGTH_RE = re.compile(r"LENGTH\s+([\d.]+)")
_TRACK_NAME_RE = re.compile(r"NAME\s+[\"'`]?(.*?)[\"'`]?$")


class ReadError(Exception):
    """A file the user has to fix or replace."""


@dataclass
class Line:
    """One riffkit line: when it appears, its words, and their times if known."""
    start: float
    text: str
    words: list[tuple[str, float | None]] = field(default_factory=list)
    end: float | None = None
    word_ends: list[float | None] = field(default_factory=list)  # one per word, if known


@dataclass
class Result:
    time: float               # as marked
    text: str
    landed: float | None = None  # when riffkit shows it; None: no match
    note: str = ""
    end: float | None = None         # as marked, if it was
    landed_end: float | None = None  # when riffkit ends it

    @property
    def end_error(self) -> float | None:
        """Seconds the end is late; negative is early."""
        return None if self.landed_end is None or self.end is None else self.landed_end - self.end

    @property
    def error(self) -> float | None:
        """Seconds late; negative is early."""
        return None if self.landed is None else self.landed - self.time

    @property
    def on_time(self) -> bool:
        return self.error is not None and abs(self.error) <= ON_TIME_SECONDS + ROUNDING


# ── Reading ────────────────────────────────────────────────────────────────

def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError:
        raise ReadError(f"{path} isn't UTF-8 text") from None
    except OSError as err:
        raise ReadError(f"can't read {path}: {err.strerror}") from None


def _parse_rows(text: str) -> list[tuple[float, float | None, str]]:
    """(start, end if marked, words) per marked line. A row that can't be read,
    or is out of order, is an error: either is probably a typing mistake."""
    rows: list[tuple[float, float | None, str]] = []
    for number, raw in enumerate(text.splitlines(), start=1):
        raw = raw.strip()
        if not raw or raw.startswith("#"):
            continue
        found = _MARK_RE.fullmatch(raw)
        if not found or not normalize(found[5]):
            raise ReadError(f"line {number} needs a time and words, like 1:23.4 the words: {raw}")
        seconds = int(found[1]) * 60 + float(found[2].replace(",", "."))
        end = int(found[3]) * 60 + float(found[4].replace(",", ".")) if found[3] else None
        if rows and seconds < rows[-1][0]:
            raise ReadError(f"line {number} is earlier than the line before it. Check its time: {raw}")
        if end is not None and end <= seconds:
            raise ReadError(f"line {number} ends before it starts. Check its times: {raw}")
        rows.append((seconds, end, found[5]))
    if not rows:
        raise ReadError("there are no marked lines in it")
    return rows


def parse_marks(text: str) -> list[tuple[float, str]]:
    """(seconds, words) per marked line."""
    return [(start, words) for start, _, words in _parse_rows(text)]


def parse_ends(text: str) -> list[float | None]:
    """When each marked line's last word stops; None where that isn't marked."""
    return [end for _, end, _ in _parse_rows(text)]


def read_lyrics(path: Path) -> list[Line]:
    """The lines of a riffkit lyrics file, by time."""
    try:
        lines = []
        for seg in json.loads(_read(path))["segments"]:
            line = Line(float(seg["start"]), " ".join(str(seg.get("text", "")).split()),
                        end=None if seg.get("end") is None else float(seg["end"]))
            for w in seg.get("words") or []:
                start = w.get("start")
                said = [(n, None if start is None else float(start))
                        for n in normalize(str(w.get("word", "")))]
                line.words += said
                line.word_ends += [None if w.get("end") is None else float(w["end"])] * len(said)
            # Lines with no word times still have words to match.
            line.words = line.words or [(n, None) for n in normalize(line.text)]
            if line.text:
                lines.append(line)
    except (ValueError, KeyError, TypeError, AttributeError):
        raise ReadError(f"{path} isn't a riffkit lyrics file") from None
    return sorted(lines, key=lambda s: s.start)


def read_project(path: Path) -> list[Line] | None:
    """The items on a project's Lyrics track, by time; None without that track."""
    lines: list[Line] = []
    blocks: list[str] = []
    in_lyrics = found = False
    start: float | None = None
    length: float | None = None
    notes: list[str] = []
    for raw in _read(path).splitlines():
        row = raw.strip()
        if row.startswith("|"):  # the text of a note, whatever it looks like
            if in_lyrics and blocks[-1:] == ["NOTES"]:
                notes.append(row[1:])
        elif row.startswith("<"):
            blocks.append(row[1:].split(" ")[0])
            if blocks[-1] == "TRACK":
                in_lyrics = False
            elif blocks[-1] == "ITEM":
                start, length, notes = None, None, []
        elif row == ">":
            closed = blocks.pop() if blocks else ""
            text = " ".join(" ".join(notes).split())
            if closed == "ITEM" and in_lyrics and start is not None and text:
                lines.append(Line(start, text, [(n, None) for n in normalize(text)],
                                  None if length is None else start + length))
            elif closed == "TRACK":
                in_lyrics = False
        elif blocks[-1:] == ["TRACK"] and row.startswith("NAME "):
            in_lyrics = _TRACK_NAME_RE.fullmatch(row)[1] == "Lyrics"
            found = found or in_lyrics
        elif blocks[-1:] == ["ITEM"]:
            position = _POSITION_RE.match(row)
            if position:
                start = float(position[1])
            elif _LENGTH_RE.match(row):
                length = float(_LENGTH_RE.match(row)[1])
    return sorted(lines, key=lambda s: s.start) if found else None


# ── Matching ───────────────────────────────────────────────────────────────

@lru_cache(maxsize=None)
def _alike(a: str, b: str) -> float:
    """1 for the same word, less for a near miss ("cattle", "kettle"), else 0."""
    if a == b:
        return 1.0
    ratio = difflib.SequenceMatcher(None, a, b, autojunk=False).ratio()
    return 0.7 if ratio >= 0.7 else 0.0


def _align(marks, lines, expected) -> list[tuple[int, int, int, int]]:
    """Pair marked words with riffkit's, both in order: (marked line, word,
    riffkit line, word). Words decide; time only settles which of two equal
    lines it is, such as a chorus that comes round again."""
    ours = [(i, q, w) for i, (_, text) in enumerate(marks) for q, w in enumerate(normalize(text))]
    theirs = [(s, p, w) for s, line in enumerate(lines) for p, (w, _) in enumerate(line.words)]
    width = len(theirs) + 1
    best = [[0.0] * width]
    for i, _, word in ours:
        above, row = best[-1], [0.0] * width
        should = marks[i][0] + expected(marks[i][0])
        for k, (s, _, other) in enumerate(theirs, start=1):
            score = above[k] if above[k] >= row[k - 1] else row[k - 1]
            alike = _alike(word, other)
            if alike:
                away = min(abs(lines[s].start - should), FAR_SECONDS) / FAR_SECONDS
                score = max(score, above[k - 1] + alike * (1 - 0.4 * away))
            row[k] = score
        best.append(row)

    pairs = []
    a, b = len(ours), len(theirs)
    while a and b:
        if best[a][b] == best[a - 1][b]:
            a -= 1
        elif best[a][b] == best[a][b - 1]:
            b -= 1
        else:
            a, b = a - 1, b - 1
            pairs.append((*ours[a][:2], *theirs[b][:2]))
    return pairs[::-1]


def _homes(marks, pairs) -> dict[int, tuple[int, int]]:
    """marked line -> (riffkit line, word in it) where it starts."""
    homes = {}
    for i, (_, text) in enumerate(marks):
        mine = [(q, s, p) for m, q, s, p in pairs if m == i]
        if len(mine) < MIN_WORDS_SHARE * len(normalize(text)):
            continue
        # A stray "the" in a neighbour isn't where the line starts.
        counts = {s: sum(1 for _, other, _ in mine if other == s) for _, s, _ in mine}
        home = min(s for s, n in counts.items() if 2 * n >= max(counts.values()))
        q, _, p = next(m for m in mine if m[1] == home)
        homes[i] = (home, max(0, p - q))
    return homes


def _find_end(i: int, said: int, pairs, lines: list[Line]) -> float | None:
    """When riffkit ends marked line i, which has ``said`` words: the end of
    the riffkit line its last word is on, or of that word if the line goes on."""
    mine = [(q, s, p) for m, q, s, p in pairs if m == i]
    counts = {s: sum(1 for _, other, _ in mine if other == s) for _, s, _ in mine}
    # A stray "the" in a neighbour isn't where the line ends.
    last = max(s for s, n in counts.items()
               if 2 * n >= max(counts.values()) or 2 * n >= len(lines[s].words))
    q, _, p = [m for m in mine if m[1] == last][-1]
    line = lines[last]
    taken = [other_p for m, _, s, other_p in pairs if m > i and s == last]
    if not taken:
        return line.end
    p = min(p + said - 1 - q, min(taken) - 1)  # its last words may be misheard
    if p < len(line.word_ends) and line.word_ends[p] is not None:
        return line.word_ends[p]
    return line.words[p + 1][1]  # only starts are known: up to the next word


def _trend(points: list[tuple[float, float]]) -> tuple[float, float]:
    """(slope, error at 0) of the line through most of the points: the median
    of the slopes between them, so a few bad ones don't bend it (Theil-Sen)."""
    slopes = [(e2 - e1) / (t2 - t1) for n, (t1, e1) in enumerate(points)
              for t2, e2 in points[n + 1:] if t2 > t1]
    slope = statistics.median(slopes) if slopes else 0.0
    return slope, statistics.median(e - slope * t for t, e in points)


def score(marks: list[tuple[float, str]], lines: list[Line],
          ends: list[float | None] | None = None) -> tuple[list[Result], list[Line]]:
    """(a result per marked line, riffkit's lines that match none of them).
    ``ends``: when each marked line stops, where that is known."""
    pairs = _align(marks, lines, lambda t: 0.0)
    homes = _homes(marks, pairs)
    if len(homes) >= MIN_PATTERN_LINES:
        # When everything is late, "the nearest chorus" is measured from there.
        slope, base = _trend([(marks[i][0], lines[s].start - marks[i][0]) for i, (s, _) in homes.items()])
        expected = lambda t: base + slope * t  # noqa: E731
        pairs = _align(marks, lines, expected)
        homes = _homes(marks, pairs)
    else:
        expected = lambda t: 0.0  # noqa: E731

    results = [Result(t, text, end=end) for (t, text), end in zip(marks, ends or [None] * len(marks))]
    for i, (s, p) in homes.items():
        result, line = results[i], lines[s]
        result.landed = line.start
        # A sung line that starts partway along a riffkit line starts at its word.
        if p and any(other == s for j, _, other, _ in pairs if j < i and j in homes):
            timed = line.words[p][1]
            result.note = INSIDE + ("" if timed is not None else ", no word times")
            if timed is not None:
                result.landed = timed
        result.landed_end = _find_end(i, len(normalize(result.text)), pairs, lines)
        # Say where the rest of a line that riffkit cut in two went.
        rest = [other for j, _, other, _ in pairs if j == i and other > s]
        if len(rest) > 1 or rest and 2 * len(rest) >= len(lines[rest[0]].words):
            result.note += f"{', ' if result.note else ''}goes on in the line at {clock(lines[rest[0]].start)}"

    # Lines spoken for: also the second half of a sung line riffkit cut in two.
    matched = [s for i, _, s, _ in pairs if i in homes]
    used = {s for s, _ in homes.values()} | {
        s for s in set(matched) if 2 * matched.count(s) >= len(lines[s].words)}

    def off(i: int, s: int) -> float:
        return abs(lines[s].start - marks[i][0] - expected(marks[i][0]))

    # The same words, but in another place in the order.
    left = [i for i in range(len(marks)) if i not in homes]
    swaps = sorted((off(i, s), i, s) for i in left for s in range(len(lines))
                   if s not in used and off(i, s) <= OUT_OF_ORDER_SECONDS and difflib.SequenceMatcher(
                       None, normalize(marks[i][1]), [w for w, _ in lines[s].words], autojunk=False).ratio() >= 0.7)
    placed: dict[int, int] = {i: s for i, (s, _) in homes.items()}
    for _, i, s in swaps:
        if i not in placed and s not in used:
            placed[i] = s
            used.add(s)
            results[i].landed, results[i].note = lines[s].start, "out of order"
            results[i].landed_end = lines[s].end

    # Heard as other words: the only free line between the same neighbours.
    in_order = {i: s for i, (s, _) in homes.items()}
    for i in range(len(marks)):
        if i in placed:
            continue
        before = max((j for j in in_order if j < i), default=None)
        after = min((j for j in in_order if j > i), default=None)
        low = -1 if before is None else in_order[before]
        high = len(lines) if after is None else in_order[after]
        near = [s for s in range(low + 1, high) if s not in used and off(i, s) <= NEARBY_SECONDS]
        rivals = [j for j in range(len(marks)) if j != i and j not in placed and
                  any(off(j, s) <= NEARBY_SECONDS for s in near)
                  and (before is None or j > before) and (after is None or j < after)]
        if len(near) == 1 and not rivals:
            placed[i] = near[0]
            used.add(near[0])
            results[i].landed, results[i].note = lines[near[0]].start, f"other words: {lines[near[0]].text}"
            results[i].landed_end = lines[near[0]].end

    return results, [line for s, line in enumerate(lines) if s not in used]


# ── Reporting ──────────────────────────────────────────────────────────────

def clock(seconds: float) -> str:
    tenths = round(max(0.0, seconds) * 10)
    return f"{tenths // 600}:{tenths // 10 % 60:02d}.{tenths % 10}"


def offness(error: float) -> str:
    if abs(error) < 0.05:
        return "0.0 s"
    return f"{abs(error):.1f} s {'late' if error > 0 else 'early'}"


def describe_pattern(results: list[Result]) -> str:
    """One sentence: all late by the same, drifting, or single lines."""
    points = [(r.time, r.error) for r in results if r.error is not None]
    if len(points) < MIN_PATTERN_LINES:
        return "Pattern: too few matched lines to tell."

    def rest(slope: float, base: float) -> list[Result]:
        return [r for r in results if r.error is not None
                and abs(r.error - base - slope * r.time) > PATTERN_SPREAD]

    def follows(others: list[Result]) -> bool:
        return len(points) - len(others) >= PATTERN_SHARE * len(points)

    def singles(others: list[Result]) -> str:
        far = [r for r in others if not r.on_time]
        if not far:
            return ""
        named = ", ".join(f"{clock(r.time)} ({offness(r.error)})" for r in far[:5])
        more = f" and {len(far) - 5} more" if len(far) > 5 else ""
        return f" Off on their own: {named}{more}."

    middle = statistics.median(e for _, e in points)
    steady = rest(0.0, middle)
    slope, base = _trend(points)
    first, last = points[0][0], points[-1][0]
    drifting = rest(slope, base)
    change = slope * (last - first)
    if follows(drifting) and abs(change) >= 1.0 and len(drifting) < len(steady):
        return (f"Pattern: a drift. Lines go from {offness(base + slope * first)} at {clock(first)} "
                f"to {offness(base + slope * last)} at {clock(last)}." + singles(drifting))
    if follows(steady):
        if abs(middle) >= PATTERN_SPREAD:
            return (f"Pattern: a constant delay. Lines are about {offness(middle)} throughout "
                    f"(--lyrics-offset {-middle:+.1f} would move them)." + singles(steady))
        others = singles(steady)
        return "Pattern: no delay or drift." + (others or " No line is far off on its own.")
    return "Pattern: none found. The lines are off by different amounts."


def disagreements(a: list[Line], b: list[Line], a_name: str, b_name: str) -> list[str]:
    """What differs between two of riffkit's files for one song."""
    said = lambda line: " ".join(w for w, _ in line.words)  # noqa: E731
    found = []
    matcher = difflib.SequenceMatcher(None, [said(x) for x in a], [said(x) for x in b], autojunk=False)
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            for x, y in zip(a[i1:i2], b[j1:j2]):
                if abs(x.start - y.start) > SAME_PLACE:
                    found.append(f"{x.start:.2f} s in {a_name}, {y.start:.2f} s in {b_name}: {x.text}")
                elif x.end is not None and y.end is not None and abs(x.end - y.end) > SAME_PLACE:
                    found.append(f"ends at {x.end:.2f} s in {a_name}, {y.end:.2f} s in {b_name}: {x.text}")
        else:
            found += [f"only in {a_name}: {clock(x.start)} {x.text}" for x in a[i1:i2]]
            found += [f"only in {b_name}: {clock(y.start)} {y.text}" for y in b[j1:j2]]
    return found


def report_ends(results: list[Result]) -> str:
    """How early or late the lines end, for the ones whose end is marked."""
    marked = [r for r in results if r.end is not None]
    out = ["Line ends:"]
    for number, r in enumerate(results, start=1):
        if r.end is not None:
            off = "NOT FOUND" if r.end_error is None else offness(r.end_error)
            out.append(f"{number:>3}  {clock(r.end):>7}  {off:<12}  {r.text}")
    known = [r for r in marked if r.end_error is not None]
    if known:
        worst = max(known, key=lambda r: abs(r.end_error))
        on_time = sum(abs(r.end_error) <= ON_TIME_SECONDS + ROUNDING for r in known)
        out.append(f"Median distance: {statistics.median(abs(r.end_error) for r in known):.1f} s   "
                   f"Worst: {offness(worst.end_error)} at {clock(worst.end)}   "
                   f"{on_time} of {len(marked)} within {ON_TIME_SECONDS:.0f} s")
    return "\n".join(out)


def report(results: list[Result], extra: list[Line]) -> tuple[str, bool]:
    out = []
    for number, r in enumerate(results, start=1):
        off = "NOT FOUND" if r.error is None else offness(r.error)
        out.append(f"{number:>3}  {clock(r.time):>7}  {'ok ' if r.on_time else 'OFF'}  {off:<12}  "
                   f"{r.text}{f'  [{r.note}]' if r.note else ''}")
    missing = sum(r.error is None for r in results)
    errors = [r.error for r in results if r.error is not None]
    on_time = sum(r.on_time for r in results)
    out.append("")
    if missing:
        out.append(f"Not found in riffkit's lyrics: {missing} (counted as not on time)")
    inside = sum(r.note.startswith(INSIDE) for r in results)
    if inside:
        out.append(f"Start inside a longer riffkit line: {inside}. They are on screen from that line's start; "
                   "the time above is their first word's, when there is one")
    if extra:
        out.append("In riffkit's lyrics but not in your file:")
        out += [f"     {clock(line.start):>7}  {line.text}" for line in extra]
    if errors:
        worst = max((r for r in results if r.error is not None), key=lambda r: abs(r.error))
        out.append(f"Median distance: {statistics.median(map(abs, errors)):.1f} s   "
                   f"Worst: {offness(worst.error)} at {clock(worst.time)}")
        out.append(describe_pattern(results))
    passed = on_time * PASS_SHARE[1] >= len(results) * PASS_SHARE[0]
    out.append(f"{'PASS' if passed else 'FAIL'}: {on_time} of {len(results)} sung lines "
               f"({on_time / len(results):.0%}) within {ON_TIME_SECONDS:.0f} s; "
               f"{PASS_SHARE[0]} of {PASS_SHARE[1]} needed")
    return "\n".join(out), passed


def find_sources(path: Path, songs_dir: Path | None) -> list[tuple[str, list[Line]]]:
    """(name, lines) of every place this song's times are, lyrics.json first."""
    if not path.exists():
        raise ReadError(f"{path} doesn't exist")
    if path.is_dir():
        projects = sorted(path.glob("*.RPP"))
        files = [p for p in [path / "lyrics.json"] if p.is_file()] + projects
        if not files:
            raise ReadError(f"no lyrics.json or .RPP in {path}. Give the folder riffkit made for the song")
    else:
        files = [path]
        projects = [path] if path.suffix.lower() == ".rpp" else []
    sources = []
    for file in files:
        if file.suffix.lower() == ".rpp":
            lines = read_project(file)
            if lines is None:
                print(f"Note: {file.name} has no Lyrics track.")
                continue
        else:
            lines = read_lyrics(file)
        sources.append((file.name, lines))
    if path.is_dir() and songs_dir:
        for name in filter(None, map(song_pages.stored_lyrics_file, projects)):
            if (songs_dir / name).is_file():
                sources.append((f"the TV page's copy ({name})", read_lyrics(songs_dir / name)))
    sources = [s for s in sources if s[1]]
    if not sources:
        raise ReadError(f"there are no lyrics lines in {path}")
    return sources


def main(argv: list[str] | None = None) -> int:
    import riffkit_setup

    parser = argparse.ArgumentParser(
        description="How early or late riffkit's lyric lines are, against times marked by hand.")
    parser.add_argument("marks", type=Path, help="your file: a time and the words, one sung line per row")
    parser.add_argument("song", type=Path, help="the song's folder, or one lyrics .json or .RPP")
    parser.add_argument("--web-root", type=Path, help="REAPER's web root, if not the usual place")
    args = parser.parse_args(argv)
    try:
        try:
            rows = _read(args.marks)
            marks, ends = parse_marks(rows), parse_ends(rows)
        except ReadError as err:
            raise ReadError(f"{args.marks}: {err}") from None
        songs_dir = args.web_root / "songs" if args.web_root else riffkit_setup.songs_folder()
        sources = find_sources(args.song, songs_dir)
    except ReadError as err:
        print(f"Error: {err}", file=sys.stderr)
        return 2

    name, lines = sources[0]
    print(f"Times from {name}, against {args.marks.name}\n")
    if len(marks) > 2 and all(t == int(t) for t, _ in marks):
        print("Note: every marked time is a whole second, so each can be up to 1 s out. Tenths are needed.\n")
    results, extra = score(marks, lines, ends)
    text, passed = report(results, extra)
    print(text)
    if any(end is not None for end in ends):
        print("\n" + report_ends(results))
    for other, theirs in sources[1:]:
        found = disagreements(lines, theirs, name, other)
        if not found:
            print(f"\n{other} has the same lines and times.")
            continue
        print(f"\nWARNING: {other} disagrees with {name}, which is the one scored above:")
        print("\n".join(f"  {row}" for row in found[:10]))
        if len(found) > 10:
            print(f"  and {len(found) - 10} more")
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
