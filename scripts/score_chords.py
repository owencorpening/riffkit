#!/usr/bin/env python3
"""
Measure how often Riffkit's chords are right, against a chart typed by hand.

    .venv/bin/python scripts/score_chords.py <chart.txt> <song folder>

chart.txt has one row per change of chord: the time it starts, and its name.
The last row is where the chart stops.

    0:12.4  G
    0:16.3  D/F#
    0:18.2  Em7
    0:20.2  N        (no chord)
    0:24.0  end

Blank lines and lines starting with # are ignored. docs/TESTING.md says how to
make one. Only the time from the first row to the last is scored. The song
folder is the one riffkit made, with chords.json; the file itself works too.

Riffkit knows major, minor and seventh chords, so the chart's are simplified:
G/B, Gmaj7 and Gadd9 count as G, Em7 as Em, G9 as G7. Chords it has no name for
(sus, 5, dim, aug) are left out of the score, and it says how much time that is.

Prints each chord in the chart with what Riffkit has there, then the share of
the time that is right. Nothing is written or changed.

Exit code: 0 scored, 2 something couldn't be read. Stdlib only.
"""

from __future__ import annotations

import argparse
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import chords  # noqa: E402

_ROW = re.compile(r"\[?(?:(\d+):)?(\d+):([0-5]?\d(?:[.,]\d+)?)\]?\s+(\S+)(?:\s.*)?")
_CHORD = re.compile(r"([A-G])([#b\u266f\u266d]?)([^/]*)(?:/[A-G][#b\u266f\u266d]?)?")
_KINDS = {
    "": ("", "maj", "M", "6", "add9", "add2", "2", "maj7", "M7", "maj9", "\u03947", "6/9", "69"),
    "m": ("m", "min", "-", "m7", "min7", "-7", "m6", "m9", "m11", "madd9", "mmaj7"),
    "7": ("7", "9", "11", "13", "7b9", "7#9", "dom7"),
}
_OTHER = re.compile(r"(?:5|sus|7sus|9sus|dim|aug|\+|o|\u00b0|\u00f8|m7b5|7#5|7b5).*")
OTHER = "other"


@dataclass
class Score:
    seconds: float = 0.0        # scored
    right: float = 0.0
    but_seventh: float = 0.0    # right, but for a seventh missed or added
    unnamed: float = 0.0        # "N" in chords.json, a chord in the chart
    left_out: float = 0.0       # chords Riffkit has no name for
    rows: list[tuple[float, float, str, str]] = field(default_factory=list)


def simplify(text: str) -> tuple[int, str] | str:
    """The root, 0 for C, and "", "m" or "7"; or "N", or OTHER."""
    if text in ("N", "NC", "N.C."):
        return "N"
    found = _CHORD.fullmatch(text)
    if found:
        root = ("C D EF G A B".index(found[1]) + {"": 0, "#": 1, "\u266f": 1}.get(found[2], -1)) % 12
        for kind, names in _KINDS.items():
            if found[3] in names:
                return root, kind
        if _OTHER.fullmatch(found[3]):
            return OTHER
    raise chords.ReadError(f"{text!r} isn't a chord this script knows. Write it like G, F#m, Bb7, or N for none")


def parse_chart(text: str) -> list[tuple[float, float, str]]:
    """(start, end, name) for each chord."""
    rows: list[tuple[float, str]] = []
    for number, raw in enumerate(text.splitlines(), start=1):
        raw = raw.strip()
        if not raw or raw.startswith("#"):
            continue
        found = _ROW.fullmatch(raw)
        if not found:
            raise chords.ReadError(f"line {number} needs a time and a chord, like 1:23.4 F#m: {raw}")
        seconds = int(found[1] or 0) * 3600 + int(found[2]) * 60 + float(found[3].replace(",", "."))
        if rows and seconds <= rows[-1][0]:
            raise chords.ReadError(f"line {number} isn't later than the line before it. Check its time: {raw}")
        if rows and rows[-1][1] == "end":
            raise chords.ReadError(f"line {number} comes after \"end\": {raw}")
        name = "end" if found[4].lower() == "end" else found[4]
        if name != "end":
            try:
                simplify(name)
            except chords.ReadError as error:
                raise chords.ReadError(f"line {number}: {error}") from None
        rows.append((seconds, name))
    if len(rows) < 2 or rows[-1][1] != "end":
        raise chords.ReadError("it needs at least one chord, and a last row with the time it stops, like 1:40 end")
    return [(a, b, name) for (a, name), (b, _) in zip(rows, rows[1:])]


def compare(chart: list[tuple[float, float, str]], ours: list[chords.Chord]) -> Score:
    score = Score()
    for start, end, wanted in chart:
        true = simplify(wanted)
        pieces = [(max(start, c.start), min(end, c.end), c.name) for c in ours if c.start < end and c.end > start]
        heard: dict[str, float] = {}
        for a, b, name in pieces:
            heard[name] = heard.get(name, 0) + b - a
        missing = end - start - sum(heard.values())
        if missing > 1e-6:
            heard["N"] = heard.get("N", 0) + missing
        score.rows.append((start, end, wanted, " ".join(sorted(heard, key=lambda n: -heard[n]))))
        if true == OTHER:
            score.left_out += end - start
            continue
        score.seconds += end - start
        for name, seconds in heard.items():
            found = simplify(name)
            if found == true:
                score.right += seconds
            elif found == "N":
                score.unnamed += seconds
            elif isinstance(true, tuple) and isinstance(found, tuple) and found[0] == true[0] and "m" not in (found[1], true[1]):
                score.but_seventh += seconds
    return score


def _clock(seconds: float) -> str:
    minutes, rest = divmod(round(seconds, 1), 60)
    return f"{int(minutes)}:{rest:04.1f}"


def report(score: Score) -> str:
    lines = [f"  {_clock(a)}  {wanted:<8} Riffkit: {heard}" for a, _, wanted, heard in score.rows]
    lines.append("")
    if not score.seconds:
        return "\n".join([*lines, "Nothing to score: every chord in the chart is one Riffkit has no name for."])
    share = lambda seconds: f"{100 * seconds / score.seconds:.0f}%"  # noqa: E731
    lines.append(f"Right for {share(score.right)} of the {score.seconds:.0f} seconds scored.")
    lines.append(f"Another {share(score.but_seventh)} is right but for a seventh; {share(score.unnamed)} has no name (N) where the chart has a chord.")
    if score.left_out:
        lines.append(f"{score.left_out:.0f} seconds more were left out: sus, 5, dim and aug chords, which Riffkit has no name for.")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Compare Riffkit's chords with a chart typed by hand.")
    parser.add_argument("chart", type=Path, help="text file with the time and name of each chord")
    parser.add_argument("song", type=Path, help="the song's folder, or its chords.json")
    args = parser.parse_args(argv)
    try:
        try:
            chart = parse_chart(args.chart.read_text(encoding="utf-8-sig"))
        except (OSError, UnicodeDecodeError) as error:
            raise chords.ReadError(f"can't read {args.chart}: {error}") from None
        except chords.ReadError as error:
            raise chords.ReadError(f"{args.chart}: {error}") from None
        ours = chords.read(args.song / chords.FILE_NAME if args.song.is_dir() else args.song)
        print(report(compare(chart, ours)))
    except chords.ReadError as error:
        print(f"Error: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
