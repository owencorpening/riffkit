#!/usr/bin/env python3
"""
Measure how close Riffkit's bars are, against downbeats marked by hand.

    .venv/bin/python scripts/score_beats.py <marks.txt> <song folder>

marks.txt has one row per bar: the time its first beat lands. Words after the
time are ignored.

    0:12.43
    0:14.41  chorus

Blank lines and lines starting with # are ignored. docs/TESTING.md says how to
make one. Mark any stretch of the song, but every bar in it: only the bars from
the first mark to the last are scored. The song folder is the one riffkit made,
with beats.json; the file itself works too.

Prints each marked bar, then PASS or FAIL. To pass, 9 of 10 marks need one of
Riffkit's downbeats within 50 ms, and 9 of 10 of Riffkit's downbeats in that
stretch need a mark. Without the second, a count twice too fast would pass.
Nothing is written or changed.

Exit code: 0 PASS, 1 FAIL, 2 something couldn't be read. Stdlib only.
"""

from __future__ import annotations

import argparse
import re
import statistics
import sys
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import beats  # noqa: E402

WITHIN = 0.050           # seconds
PASS_SHARE = (9, 10)
ROUNDING = 1e-6
LAG = 0.020              # a shared error this big is worth telling

_ROW = re.compile(r"\[?(?:(\d+):)?(\d+):([0-5]?\d(?:[.,]\d+)?)\]?(?:\s.*)?")


@dataclass
class Score:
    errors: list[float | None]   # per mark: seconds Riffkit's is late, None if none is near
    marked: int
    hit: int                     # marks with one of Riffkit's within 50 ms
    ours: int                    # Riffkit's downbeats in the marked stretch
    real: int                    # those with a mark within 50 ms
    median: float | None

    @property
    def passed(self) -> bool:
        need, of = PASS_SHARE
        return self.marked > 0 and of * self.hit >= need * self.marked and of * self.real >= need * self.ours


def parse_marks(text: str) -> list[float]:
    marks: list[float] = []
    for number, raw in enumerate(text.splitlines(), start=1):
        raw = raw.strip()
        if not raw or raw.startswith("#"):
            continue
        found = _ROW.fullmatch(raw)
        if not found:
            raise beats.ReadError(f"line {number} needs a time, like 1:23.45: {raw}")
        seconds = int(found[1] or 0) * 3600 + int(found[2]) * 60 + float(found[3].replace(",", "."))
        if marks and seconds <= marks[-1]:
            raise beats.ReadError(f"line {number} isn't later than the line before it. Check its time: {raw}")
        marks.append(seconds)
    if len(marks) < 2:
        raise beats.ReadError("it needs at least two marked bars")
    return marks


def compare(marks: list[float], ours: list[float]) -> Score:
    """Each mark against the nearest of Riffkit's downbeats, and the other way round."""
    half = min(b - a for a, b in zip(marks, marks[1:])) / 2
    errors: list[float | None] = []
    for mark in marks:
        nearest = min(ours, key=lambda t: abs(t - mark), default=None)
        errors.append(None if nearest is None or abs(nearest - mark) > half else nearest - mark)
    inside = [t for t in ours if marks[0] - WITHIN - ROUNDING <= t <= marks[-1] + WITHIN + ROUNDING]
    real = sum(min(abs(t - mark) for mark in marks) <= WITHIN + ROUNDING for t in inside)
    known = [e for e in errors if e is not None]
    return Score(errors, len(marks), sum(abs(e) <= WITHIN + ROUNDING for e in known), len(inside), real,
                 statistics.median(known) if known else None)


def _clock(seconds: float) -> str:
    minutes, rest = divmod(round(seconds, 2), 60)
    return f"{int(minutes)}:{rest:05.2f}"


def report(marks: list[float], score: Score) -> str:
    lines = []
    for mark, error in zip(marks, score.errors):
        if error is None:
            lines.append(f"  {_clock(mark)}  no downbeat near it")
        else:
            ms = round(1000 * error)
            lines.append(f"  {_clock(mark)}  {f'{abs(ms)} ms ' + ('late' if ms > 0 else 'early') if ms else 'exact'}"
                         + ("" if abs(error) <= WITHIN + ROUNDING else "  <- off"))
    lines.append("")
    lines.append(f"{score.hit} of {score.marked} marked downbeats have one of Riffkit's within 50 ms "
                 f"({100 * score.hit / score.marked:.0f}%).")
    lines.append(f"{score.real} of Riffkit's {score.ours} downbeats in that stretch are within 50 ms of a mark.")
    if score.median is not None and abs(score.median) >= LAG:
        lines.append(f"Riffkit's are {abs(1000 * score.median):.0f} ms {'late' if score.median > 0 else 'early'} "
                     "in the middle case. If you tapped along, that may be your marks.")
    lines.append("PASS" if score.passed else "FAIL (needs 9 of 10 of both)")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Compare Riffkit's bars with downbeats marked by hand.")
    parser.add_argument("marks", type=Path, help="text file with the time of each bar's first beat")
    parser.add_argument("song", type=Path, help="the song's folder, or its beats.json")
    args = parser.parse_args(argv)
    try:
        try:
            marks = parse_marks(args.marks.read_text(encoding="utf-8-sig"))
        except (OSError, UnicodeDecodeError) as error:
            raise beats.ReadError(f"can't read {args.marks}: {error}") from None
        except beats.ReadError as error:
            raise beats.ReadError(f"{args.marks}: {error}") from None
        found = beats.read(args.song / beats.FILE_NAME if args.song.is_dir() else args.song)
    except beats.ReadError as error:
        print(f"Error: {error}", file=sys.stderr)
        return 2
    if not found:
        print("Riffkit found no steady beat in this song.\nFAIL")
        return 1
    score = compare(marks, [b.time for b in found if b.beat == 1])
    print(report(marks, score))
    return 0 if score.passed else 1


if __name__ == "__main__":
    sys.exit(main())
