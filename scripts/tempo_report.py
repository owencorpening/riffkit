#!/usr/bin/env python3
"""How fast each live version of a song is, side by side.

    .venv/bin/python scripts/tempo_report.py [folder of shows] [--show 1970-04-26] [--title "Purple Haze"]

Reads the song files that `riffkit batch` or --split-concert made: a folder for
each show, with files such as "07 - Purple Haze.flac". It only reads them. The
songs are decoded to memory, and everything it writes goes to the output folder
(default ~/oat-data/riffkit-tempo), which can't be inside the folder of shows:

    tempo.csv      a line for each song file
    tempo.html     a page that opens offline, with a chart for each song
    titles.txt     which names are one song; edit it and run again
    heard/         the beats found in each file, so that a second run only
                   listens to new ones

The beats come from beats.py, which can be wrong (docs/evaluations/beats.md).
What the numbers mean and how they were chosen: docs/evaluations/tempo-report.md.
"""
from __future__ import annotations

import argparse
import csv
import difflib
import hashlib
import html
import json
import math
import os
import re
import sys
import time
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import beats  # noqa: E402

SHOWS = "~/Music/riffkit"
OUTPUT = "~/oat-data/riffkit-tempo"
TITLES = Path(__file__).resolve().with_name("tempo_titles.txt")
AUDIO = (".flac", ".wav", ".mp3", ".m4a", ".ogg", ".opus", ".aiff", ".aif")
HEARD_VERSION = 1     # of the files in heard/: a new number makes every song be heard again

SPAN = 8              # a tempo is measured over this many beats: the finder's times come in steps of 20 ms
CLEAR = 0.8           # how likely the model has to find the beats, on average over a span
SAME = 1.2            # two tempos are the same count if neither is more than this times the other
OTHER_COUNTS = {2: "twice as fast", 1 / 2: "half as fast", 3: "three times as fast", 1 / 3: "a third as fast"}
ENDS = 20.0           # seconds of steady playing that the tempo at the start and at the end are taken from
MIN_SECONDS = 30.0    # less steady playing than this is no steady beat ...
MIN_SHARE = 0.25      # ... and so is less than this share of the song, from its first steady beat to its last
SURE, FAIRLY = 0.75, 0.5


# --- the tempo of one song ---

@dataclass
class Tempo:
    """All tempos in beats a minute, times in seconds from the start of the file."""
    bpm: float            # the middle one
    start: float
    end: float
    slowest: float        # leaving out the slowest and the fastest twentieth
    fastest: float
    first: float          # where the first steady beat is ...
    last: float           # ... and the last
    share: float          # how much of the time between them has this steady beat
    other: dict[float, float] = field(default_factory=dict)  # {2: seconds counted twice as fast}

    @property
    def sure(self) -> str:
        return "sure" if self.share >= SURE else "fairly sure" if self.share >= FAIRLY else "unsure"


def _spans(times: list[float], chances: list[float]) -> list[tuple[float, float, float]]:
    """(from, to, tempo) for every SPAN beats in a row that are evenly spaced
    and clearly heard."""
    found = []
    for i in range(len(times) - SPAN):
        part = times[i:i + SPAN + 1]
        usual = (part[-1] - part[0]) / SPAN
        if all(abs((b - a) / usual - 1) <= beats.NEAR for a, b in zip(part, part[1:])) \
                and sum(chances[i:i + SPAN + 1]) / (SPAN + 1) >= CLEAR:
            found.append((part[0], part[-1], 60 / usual))
    return found


def _middle(values: list[float]) -> float:
    values = sorted(values)
    half = len(values) // 2
    return values[half] if len(values) % 2 else (values[half - 1] + values[half]) / 2


def _covered(spans: list[tuple[float, float, float]]) -> float:
    """Seconds that the spans, which are in time order and overlap, cover."""
    total, until = 0.0, -math.inf
    for start, end, _ in spans:
        total += max(0.0, end - max(start, until))
        until = max(until, end)
    return total


def same_count(a: float, b: float) -> bool:
    return 1 / SAME <= a / b <= SAME


def other_count(bpm: float, than: float) -> float | None:
    """2, 1/2, 3 or 1/3 if bpm is about that many times `than`."""
    return next((times for times in OTHER_COUNTS if same_count(bpm, than * times)), None)


def measure(times: list[float], chances: list[float]) -> Tempo | None:
    """The tempo of a song from its beats; None if it has no steady beat.
    Tuning up, talk and applause have no steady beat, so they drop out."""
    spans = _spans(times, chances)
    if not spans:
        return None
    # The tempo that most of the song is near. Parts that the finder counted
    # twice as fast, say, are left out of the numbers and told.
    tempos = [s[2] for s in spans]
    near = max((_covered([s for s in spans if same_count(s[2], t)]), t) for t in sorted({round(t) for t in tempos}))[1]
    usual = [s for s in spans if same_count(s[2], near)]
    bpm = _middle([s[2] for s in usual])
    usual = [s for s in spans if same_count(s[2], bpm)]
    steady, first, last = _covered(usual), usual[0][0], usual[-1][1]
    if steady < MIN_SECONDS or steady < MIN_SHARE * (last - first):
        return None
    other: dict[float, float] = {}
    for count in OTHER_COUNTS:
        seconds = _covered([s for s in spans if other_count(s[2], bpm) == count])
        if seconds >= ENDS / 2:
            other[count] = seconds

    def over(part):  # the first ENDS seconds of steady playing in part
        taken = []
        for span in part:
            taken.append(span)
            if _covered(sorted(taken)) >= ENDS:
                break
        return _middle([s[2] for s in taken])

    ordered = sorted(s[2] for s in usual)
    edge = len(ordered) // 20
    return Tempo(bpm, over(usual), over(usual[::-1]), ordered[edge], ordered[-1 - edge], first, last,
                 steady / (last - first), other)


# --- the shows ---

@dataclass
class Song:
    path: Path
    show: str                  # the folder's name
    title: str                 # as the show has it
    date: str = ""             # YYYY-MM-DD
    seconds: float = 0.0
    tempo: Tempo | None = None
    error: str = ""
    count: float | None = None  # 2 if it seems to be counted twice as fast as the other versions

    @property
    def compare(self) -> float | None:
        """Its tempo, counted as the other versions are."""
        return self.tempo and self.tempo.bpm / (self.count or 1)


_NUMBERED = re.compile(r"^(\d+) - (.+)$")
_DATE = re.compile(r"(?<!\d)(\d{4}-\d\d-\d\d)(?!\d)")
_NO_TITLE = re.compile(r"^song_\d+$")


def _json(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def find_songs(shows: Path) -> tuple[list[Song], list[str]]:
    """The songs of every finished show, and what was skipped and why. A show
    of the batch is finished once it has its folder and a done.json."""
    work, skipped, done = shows / "_work", [], set()
    for folder in sorted(p for p in work.iterdir() if p.is_dir()) if work.is_dir() else []:
        made = (_json(folder / "done.json") or {}).get("folder")
        if made and (shows / made).is_dir():
            done.add(made)
        else:
            name = (_json(folder / "concert.info.json") or {}).get("title") or folder.name
            skipped.append(f"{name}: the batch hasn't finished it")
    songs = []
    for folder in sorted(p for p in shows.iterdir() if p.is_dir() and p.name[0] not in "._"):
        if work.is_dir() and folder.name not in done:
            skipped.append(f"{folder.name}: the batch has no note that it finished this one")
            continue
        listed = _json(folder / "segments.json")
        names = {s["file"]: s["title"] for s in listed if isinstance(s, dict) and s.get("file") and s.get("title")} \
            if isinstance(listed, list) else {}
        date = _DATE.search(folder.name)
        untitled = 0
        for path in sorted(folder.iterdir()):
            numbered = _NUMBERED.match(path.stem)
            if not path.is_file() or path.suffix.lower() not in AUDIO or not numbered:
                continue
            title = str(names.get(path.name) or numbered[2])
            if _NO_TITLE.match(title):
                untitled += 1
                continue
            songs.append(Song(path, folder.name, title, date[1] if date else ""))
        if untitled:
            skipped.append(f"{folder.name}: {untitled} files with no song title, because it was split by pauses")
    return songs, skipped


def same_dates(songs: list[Song]) -> dict[str, list[str]]:
    """Dates with more than one folder: two recordings of one show, or two shows."""
    found = defaultdict(set)
    for song in songs:
        if song.date:
            found[song.date].add(song.show)
    return {date: sorted(names) for date, names in sorted(found.items()) if len(names) > 1}


# --- which names are one song ---

def plain(title: str) -> str:
    """A name without capitals and punctuation. Brackets stay: they can make it another song."""
    title = re.sub(r"[^\w\s()]|_", " ", title.casefold().replace("'", "").replace("’", "").replace("&", " and "))
    return " ".join(title.replace("(", " ( ").replace(")", " ) ").split())


def read_titles(path: Path) -> dict[str, str]:
    """{plain name: the name to show}. Raises ValueError with the line that is wrong."""
    names: dict[str, str] = {}
    for number, line in enumerate(path.read_text(encoding="utf-8-sig").splitlines(), 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        show, equals, others = line.partition("=")
        listed = [show.strip(), *(name.strip() for name in others.split("|"))]
        if not equals or not all(listed):
            raise ValueError(f"{path}, line {number}: write it as: The name to show = another name | another name")
        for name in listed:
            if names.get(plain(name), listed[0]) != listed[0]:
                raise ValueError(f"{path}, line {number}: \"{name}\" is already in another line")
            names[plain(name)] = listed[0]
    return names


def group(songs: list[Song], names: dict[str, str]) -> dict[str, list[Song]]:
    """{name to show: its versions, oldest first}, the songs with most versions first."""
    by_name = defaultdict(list)
    for song in songs:
        by_name[plain(names.get(plain(song.title), song.title))].append(song)
    groups = {}
    for key, versions in by_name.items():
        show = names.get(key) or Counter(v.title for v in versions).most_common(1)[0][0]
        groups[show] = sorted(versions, key=lambda v: (v.date or "9999", v.show, v.path.name))
    return dict(sorted(groups.items(), key=lambda item: (-len(item[1]), item[0].casefold())))


def look_alike(titles: list[str]) -> list[tuple[str, str]]:
    """Pairs of names that could be one song and weren't joined."""
    found = []
    for i, a in enumerate(titles):
        for b in titles[i + 1:]:
            x, y = (plain(t).replace("( ", "").replace(" )", "") for t in (a, b))
            inside = f" {min(x, y, key=len)} " in f" {max(x, y, key=len)} "
            if inside or difflib.SequenceMatcher(None, x, y).ratio() >= 0.85:
                found.append((a, b))
    return found


def mark_counts(versions: list[Song]) -> bool:
    """Mark the versions that seem to be the same tempo counted another way
    than most. False if as many were counted one way as another: then which
    of the two is the song's own tempo is open."""
    known = [v for v in versions if v.tempo]
    for version in versions:
        version.count = None
    if not known:
        return True
    near = {v.tempo.bpm: sum(same_count(w.tempo.bpm, v.tempo.bpm) for w in known) for v in known}
    most = max(near.values())
    usual = min((b for b, n in near.items() if n == most),
                key=lambda b: sum(abs(math.log(v.tempo.bpm / b)) for v in known if same_count(v.tempo.bpm, b)))
    for version in known:
        if not same_count(version.tempo.bpm, usual):
            version.count = other_count(version.tempo.bpm, usual)
    return not any(n == most and other_count(b, usual) for b, n in near.items())


def extremes(versions: list[Song]) -> tuple[Song, Song] | None:
    """The slowest and the fastest version, of those the finder is sure or fairly sure of."""
    known = [v for v in versions if v.tempo and v.tempo.sure != "unsure"]
    return (min(known, key=lambda v: v.compare), max(known, key=lambda v: v.compare)) if len(known) > 1 else None


# --- listening, once for each file ---

def kept_file(song: Song, shows: Path, output: Path) -> Path:
    stat = song.path.stat()
    key = f"{HEARD_VERSION} {beats.MODEL_SHA256} {song.path.relative_to(shows)} {stat.st_size} {stat.st_mtime_ns}"
    return output / "heard" / f"{hashlib.sha256(key.encode()).hexdigest()[:24]}.json"


def listen(song: Song, kept: Path) -> None:
    """Fill in the song's length and tempo, from heard/ if it is there."""
    found = _json(kept)
    if not isinstance(found, dict) or "chances" not in found:
        import numpy as np
        import setlist_split

        samples = setlist_split.load_mono_audio(song.path, beats.SAMPLE_RATE).copy()  # decoded to memory
        heard = beats.Heard([], [], [], [])
        if len(samples) >= beats.SAMPLE_RATE and float(np.abs(samples).max()) >= beats.SILENCE:
            heard = beats.hear_each(samples)
        found = {"file": f"{song.show}/{song.path.name}", "seconds": round(len(samples) / beats.SAMPLE_RATE, 2),
                 "beats": [round(t, 2) for t in heard.beats], "chances": [round(c, 3) for c in heard.beat_chances]}
        kept.parent.mkdir(parents=True, exist_ok=True)
        part = kept.with_suffix(".part")
        part.write_text(json.dumps(found), encoding="utf-8")
        part.replace(kept)
    song.seconds = found["seconds"]
    song.tempo = measure(found["beats"], found["chances"])


# --- what it writes ---

def clock(seconds: float) -> str:
    return f"{int(seconds) // 60}:{int(seconds) % 60:02d}"


def notes(song: Song, maybe_same: dict[str, list[str]]) -> list[str]:
    said = []
    if song.error:
        said.append(song.error)
    elif not song.tempo:
        said.append("no steady beat")
    else:
        if song.count:
            said.append(f"likely the same tempo counted another way: found {song.tempo.bpm:.0f}, {OTHER_COUNTS[song.count]} "
                        f"as {song.compare:.0f}")
        said += [f"{clock(seconds)} of it was counted {OTHER_COUNTS[count]} and is left out"
                 for count, seconds in song.tempo.other.items()]
    if song.date in maybe_same:
        said.append(f"one of {len(maybe_same[song.date])} recordings of this date, maybe the same show")
    return said


COLUMNS = ("song", "date", "show", "file", "title_in_show", "length_s", "steady_beat", "bpm", "bpm_as_others_count",
           "bpm_start", "bpm_end", "bpm_slowest", "bpm_fastest", "steady_from_s", "steady_to_s", "steady_share", "sure", "notes")


def write_csv(path: Path, groups: dict[str, list[Song]], maybe_same: dict[str, list[str]]) -> None:
    with open(path, "w", encoding="utf-8", newline="") as out:
        rows = csv.writer(out)
        rows.writerow(COLUMNS)
        for title, versions in groups.items():
            for v in versions:
                t = v.tempo
                found = [f"{n:.1f}" for n in (t.bpm, v.compare, t.start, t.end, t.slowest, t.fastest, t.first, t.last)] \
                    + [f"{t.share:.2f}", t.sure] if t else [""] * 10
                rows.writerow([title, v.date, v.show, v.path.name, v.title, f"{v.seconds:.1f}",
                               "yes" if t else "" if v.error else "no", *found, "; ".join(notes(v, maybe_same))])


PAGE = """<!doctype html>
<html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Tempo of every version</title>
<style>
:root { color-scheme: light dark; --paper: #fcfcfb; --ink: #0b0b0b; --soft: #52514e; --line: #e1e0d9; --mark: #2a78d6; }
@media (prefers-color-scheme: dark) { :root { --paper: #1a1a19; --ink: #fff; --soft: #c3c2b7; --line: #2c2c2a; --mark: #3987e5; } }
body { background: var(--paper); color: var(--ink); font: 16px/1.5 system-ui, sans-serif; max-width: 62rem; margin: 0 auto; padding: 1.5rem 1rem 4rem; }
h1 { font-size: 1.6rem; margin: 0 0 .5rem; } h2 { font-size: 1.2rem; margin: 2.5rem 0 .25rem; } p { margin: .25rem 0 .75rem; max-width: 44rem; }
a { color: inherit; } .soft, small { color: var(--soft); } nav a { display: inline-block; margin: 0 .9rem .3rem 0; }
.wide { overflow-x: auto; } table { border-collapse: collapse; width: 100%; font-variant-numeric: tabular-nums; }
th { text-align: left; font-weight: 500; color: var(--soft); font-size: .85rem; } th, td { padding: .2rem .6rem .2rem 0; vertical-align: middle; }
tbody tr { border-top: 1px solid var(--line); } td.n, th.n { text-align: right; white-space: nowrap; } td.d { white-space: nowrap; }
td.c { width: 45%; min-width: 14rem; } svg { display: block; width: 100%; height: 22px; overflow: visible; }
.range { stroke: var(--mark); stroke-width: 2; opacity: .45; } .dot { fill: var(--mark); stroke: var(--paper); stroke-width: 2; }
.open { fill: var(--paper); stroke: var(--mark); stroke-width: 2; } .grid { stroke: var(--line); } svg text { fill: var(--soft); font-size: 12px; }
td small { display: block; white-space: normal; } td.d small { max-width: 16rem; }
</style>
"""


def _scale(versions: list[Song]) -> tuple[float, float, int]:
    low = min(min(v.tempo.slowest, v.tempo.start, v.tempo.end) / (v.count or 1) for v in versions if v.tempo)
    high = max(max(v.tempo.fastest, v.tempo.start, v.tempo.end) / (v.count or 1) for v in versions if v.tempo)
    step = next(s for s in (5, 10, 20, 50, 100) if (high - low) / s <= 6)
    return math.floor(low / step) * step, max(math.ceil(high / step), math.floor(low / step) + 1) * step, step


def _chart(versions: list[Song], maybe_same: dict[str, list[str]]) -> str:
    """A table with a row for each version and its tempo drawn in it."""
    low, high, step = _scale(versions) if any(v.tempo for v in versions) else (0, 1, 1)

    def x(bpm: float) -> str:
        return f"{2 + 96 * (bpm - low) / (high - low):.2f}%"

    marks = range(int(low), int(high) + 1, step)
    grid = "".join(f'<line class="grid" x1="{x(m)}" x2="{x(m)}" y1="-5" y2="27"/>' for m in marks)
    scale = "".join(f'<text x="{x(m)}" y="16" text-anchor="middle">{m}</text>' for m in marks)
    rows = []
    for v in versions:
        t, count, drawn, cells = v.tempo, v.count or 1, "", "<td class=n>–</td><td class=n></td><td></td>"
        if t:
            told = f"{v.show}: {t.bpm:.0f} BPM, from {t.slowest:.0f} to {t.fastest:.0f}"
            drawn = (f'<svg role="img" aria-label="{html.escape(told)}"><title>{html.escape(told)}</title>{grid}'
                     f'<line class="range" x1="{x(t.slowest / count)}" x2="{x(t.fastest / count)}" y1="11" y2="11"/>'
                     f'<circle class="{"open" if v.count or t.sure == "unsure" else "dot"}" cx="{x(v.compare)}" cy="11" r="5"/></svg>')
            shown = f"{v.compare:.0f} <small>found {t.bpm:.0f}</small>" if v.count else f"{t.bpm:.0f}"
            cells = (f"<td class=n>{shown}</td><td class=n>{t.start / count:.0f} → {t.end / count:.0f}"
                     f"<small>{t.slowest / count:.0f} to {t.fastest / count:.0f}</small></td><td class=d>{t.sure}</td>")
        said = "".join(f"<small>{html.escape(n)}</small>" for n in notes(v, maybe_same))
        rows.append(f'<tr><td class=d title="{html.escape(v.show + "/" + v.path.name)}">{html.escape(v.show[v.show.find(v.date):] if v.date else v.show)}{said}</td>'
                    f"<td class=n>{clock(v.seconds)}</td><td class=c>{drawn}</td>{cells}</tr>")
    return ("<div class=wide><table><thead><tr><th>Show<th class=n>Length"
            f'<th><svg aria-hidden="true">{scale}</svg><th class=n>BPM<th class=n>Start → end, range<th>How sure</tr></thead><tbody>'
            + "".join(rows) + "</tbody></table></div>")


def _named(v: Song) -> str:
    found = f", found as {v.tempo.bpm:.0f}" if v.count else ""
    return f"{v.compare:.0f} BPM{found}, {html.escape(v.show)} ({html.escape(v.path.name)})"


def write_page(path: Path, groups: dict[str, list[Song]], skipped: list[str], maybe_same: dict[str, list[str]],
               open_counts: set[str]) -> None:
    def anchor(title: str) -> str:
        return "s" + hashlib.sha256(title.encode()).hexdigest()[:10]

    songs = [v for versions in groups.values() for v in versions]
    out = [PAGE, "<h1>Tempo of every version</h1>",
           f"<p>{len(songs)} recordings of {len(groups)} songs, from {len({v.show for v in songs})} shows. "
           f"No steady beat, or not readable: {sum(v.tempo is None for v in songs)}.</p>",
           "<p class=soft>A dot is the middle tempo of one version, in beats a minute. The line through it runs from its slowest "
           "to its fastest part. An open dot is unsure, or was counted another way than the other versions: then the chart uses "
           "the number that compares, and the one that was found is beside it. Talk, tuning and applause don't count. "
           "A computer found these beats, so check by ear before you say which is fastest. If it counted every version of a song "
           "twice or three times as fast as you would, as it may with a slow blues, nothing here shows it.</p>", "<nav>"]
    out += [f'<a href="#{anchor(title)}">{html.escape(title)} <span class=soft>{len(v)}</span></a>' for title, v in groups.items()]
    out.append("</nav>")
    for title, versions in groups.items():
        out.append(f'<h2 id="{anchor(title)}">{html.escape(title)}</h2>')
        ends = extremes(versions)
        if ends:
            unsure = sum(v.tempo is None or v.tempo.sure == "unsure" for v in versions)
            out.append(f"<p>Slowest: {_named(ends[0])}.<br>Fastest: {_named(ends[1])}."
                       + (f" <span class=soft>{unsure} of {len(versions)} versions left out, unsure or with no steady beat.</span>"
                          if unsure else "") + "</p>")
        if title in open_counts:
            out.append("<p>As many versions were counted one way as another, so the song's own tempo could be either.</p>")
        out.append(_chart(versions, maybe_same))
    pairs = look_alike(list(groups))
    if pairs:
        out.append("<h2>Maybe the same song</h2><p>These names look alike and weren't joined. To join two, add the line to "
                   "titles.txt beside this page and run the report again.</p><ul>")
        out += [f"<li><code>{html.escape(a)} = {html.escape(b)}</code>" for a, b in pairs]
        out.append("</ul>")
    if maybe_same:
        out.append("<h2>Two recordings of one date</h2><p>Maybe the same show, or an early and a late one. Both are counted.</p><ul>")
        out += [f"<li>{html.escape(' and '.join(names))}" for names in maybe_same.values()]
        out.append("</ul>")
    if skipped:
        out.append("<h2>Skipped</h2><ul>" + "".join(f"<li>{html.escape(s)}" for s in skipped) + "</ul>")
    path.write_text("\n".join(out) + "\n</html>\n", encoding="utf-8")


# --- all of it ---

def inside(path: Path, folder: Path) -> bool:
    return path == folder or folder in path.parents


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="The tempo of every live version of a song, side by side. It only reads the songs.")
    parser.add_argument("shows", nargs="?", default=SHOWS, help=f"folder with a folder for each show (default: {SHOWS})")
    parser.add_argument("--output", default=OUTPUT, help=f"where the report goes (default: {OUTPUT})")
    parser.add_argument("--show", action="append", metavar="TEXT", help="only shows with this in their name; can be given more than once")
    parser.add_argument("--title", action="append", metavar="NAME", help="only this song, by any of its names; can be given more than once")
    parser.add_argument("--threads", type=int, default=1, help="processor threads to use (default: 1)")
    args = parser.parse_args(argv)
    shows, output = Path(args.shows).expanduser().resolve(), Path(args.output).expanduser().resolve()
    if not shows.is_dir():
        print(f"Error: {shows} isn't a folder", file=sys.stderr)
        return 1
    if inside(output, shows) or inside(output, Path.home().resolve() / "Music"):
        print(f"Error: the report can't go in {output}: nothing is written among the songs or in your Music folder", file=sys.stderr)
        return 1
    if hasattr(os, "nice"):
        os.nice(19 - os.nice(0))  # anything else on this computer goes first

    output.mkdir(parents=True, exist_ok=True)
    titles = output / "titles.txt"
    if not titles.exists():
        titles.write_text(TITLES.read_text(encoding="utf-8"), encoding="utf-8")
    try:
        names = read_titles(titles)
    except ValueError as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1
    songs, skipped = find_songs(shows)
    maybe_same = same_dates(songs)
    if args.show:
        songs = [s for s in songs if any(text.casefold() in s.show.casefold() for text in args.show)]
    if args.title:
        def shown(title):
            return plain(names.get(plain(title), title))
        songs = [s for s in songs if shown(s.title) in {shown(t) for t in args.title}]
    for line in skipped:
        print(f"Skipped: {line}")
    if not songs:
        print("No songs found.")
        return 1

    new = 0
    began = time.monotonic()
    for number, song in enumerate(songs, 1):
        try:
            kept = kept_file(song, shows, output)
            fresh = not kept.exists()
            if fresh and not new:
                import torch
                torch.set_num_threads(max(1, args.threads))
            start = time.monotonic()
            listen(song, kept)
            new += fresh
        except (OSError, RuntimeError) as error:
            song.error = "couldn't be read: " + " ".join(str(error).split())[:200]
            fresh = False
        told = song.error or (f"{song.tempo.bpm:.0f} BPM, {song.tempo.sure}" if song.tempo else "no steady beat")
        print(f"[{number}/{len(songs)}] {song.show}, {song.title}: {told}"
              + (f" ({time.monotonic() - start:.0f} s)" if fresh else ""), flush=True)
    groups = group(songs, names)
    open_counts = {title for title, versions in groups.items() if not mark_counts(versions)}
    write_csv(output / "tempo.csv", groups, maybe_same)
    write_page(output / "tempo.html", groups, skipped, maybe_same, open_counts)
    if new:
        print(f"{new} new songs in {clock(time.monotonic() - began)}, {(time.monotonic() - began) / new:.0f} seconds each")
    print(f"Report: {output / 'tempo.html'}\nNumbers: {output / 'tempo.csv'}\nNames that are one song: {titles}")
    return 1 if any(s.error for s in songs) else 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except KeyboardInterrupt:
        print("\nStopped. The same command goes on from here.", file=sys.stderr)
        sys.exit(130)
