#!/usr/bin/env python3
"""
Measure how close Riffkit's section edges are to the ones you mark by hand.

    .venv/bin/python scripts/score_sections.py <song folder>

Mark the song's parts as regions in its REAPER project and save it;
docs/TESTING.md says how. The regions have to be yours, so make the project
with --no-sections. This script reads them from the .RPP, finds Riffkit's own
sections in the song again, and compares the two. A project file works too, in
the folder with the stems.

An edge is where a region starts or ends. The start of the first one and the end
of the last aren't counted: they are only where the song is. It prints the share
of your edges that have one of Riffkit's within 3 seconds, and the share of
Riffkit's that have one of yours.

Nothing is written or changed. Exit code: 0 scored, 2 something couldn't be read.
"""

from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import sections  # noqa: E402

NEAR = 3.0        # seconds
ONE_EDGE = 1.0    # one part's end and the next one's start, this close, are one edge


@dataclass
class Score:
    marked: int = 0                                          # edges marked by hand
    ours: int = 0
    near: int = 0                                            # pairs within NEAR
    rows: list[tuple[float, float | None]] = field(default_factory=list)   # (marked, ours or None)


def edges(marks: list[tuple[float, float]]) -> list[float]:
    """Where one part changes to another, from each part's (start, end)."""
    found: list[float] = []
    for time in sorted(t for mark in marks for t in mark):
        if not found or time - found[-1] > ONE_EDGE:
            found.append(time)
    return found[1:-1]


def compare(marked: list[float], ours: list[float]) -> Score:
    """Each edge is used once, in time order, which gives the most pairs."""
    score = Score(len(marked), len(ours))
    left = sorted(ours)
    for time in sorted(marked):
        while left and left[0] < time - NEAR:
            left.pop(0)
        hit = left.pop(0) if left and left[0] <= time + NEAR else None
        score.rows.append((time, hit))
        score.near += hit is not None
    return score


def _clock(seconds: float) -> str:
    minutes, rest = divmod(round(seconds, 1), 60)
    return f"{int(minutes)}:{rest:04.1f}"


def report(score: Score) -> str:
    lines = [f"  {_clock(time)}  Riffkit: {'none near' if ours is None else _clock(ours)}" for time, ours in score.rows]
    lines.append(f"\n{score.near} of your {score.marked} edges ({100 * score.near / score.marked:.0f}%) have one of Riffkit's "
                 f"within {NEAR:.0f} seconds.")
    if score.ours:
        lines.append(f"{score.near} of Riffkit's {score.ours} edges ({100 * score.near / score.ours:.0f}%) have one of yours.")
    else:
        lines.append("Riffkit found nothing clear in this song.")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    import song_tuning

    parser = argparse.ArgumentParser(description="Compare Riffkit's section edges with regions you marked in REAPER.")
    parser.add_argument("song", type=Path, help="the song's folder, or its .RPP")
    args = parser.parse_args(argv)
    try:
        project = song_tuning.find_project(args.song) if args.song.is_dir() else args.song
        if not project.is_file():
            raise RuntimeError(f"there is no {project}")
        mine = sections.regions_in(project)
        if len(edges([(part.start, part.end) for part in mine])) < 1:
            raise RuntimeError(f"{project.name} has no two regions to compare with. Mark the song's parts in REAPER, "
                               "and save the project")
        found = sections.find(project.parent)
    except (OSError, RuntimeError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 2
    if [(round(p.start, 2), round(p.end, 2)) for p in mine] == [(round(p.start, 2), round(p.end, 2)) for p in found]:
        print("Error: these regions are Riffkit's own suggestions, not yours, so there is nothing to compare", file=sys.stderr)
        return 2
    print(report(compare(edges([(part.start, part.end) for part in mine]), edges([(part.start, part.end) for part in found]))))
    return 0


if __name__ == "__main__":
    sys.exit(main())
