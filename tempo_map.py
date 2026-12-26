"""A REAPER grid that follows the song: from its beats to tempo points.

Bar 1 starts on the first downbeat. The music before it keeps its place, in
bars numbered 0 and below. Bar lines come from the downbeats only: beats inside
a bar can be missing, and the times are heard in steps of 20 ms, so a point for
every beat would wobble.

A new point is written only where one steady tempo would put a bar line more
than TOLERANCE from its downbeat. A steady song gets one, and a song that drifts
as many as it needs. A bar of another length gets a time signature of its own.

The text is what REAPER 7.45 writes for tempo markers made with its own API and
saved: square points, where the tempo holds until the next one.
"""

from __future__ import annotations

import statistics
from pathlib import Path
from typing import NamedTuple

TOLERANCE = 0.025          # seconds. The goal is 50 ms, and the heard times are up to 10 ms off themselves
BAR_ALIKE = 0.12           # a bar this close in length to the ones around it has as many beats, whatever was heard in it
AROUND = 8                 # how many bars to compare with, or beats on each side
MIN_BPM, MAX_BPM = 2, 960  # what REAPER takes


class Point(NamedTuple):
    time: float            # seconds
    bpm: float             # quarter notes a minute; every beat is written as a quarter note
    beats: int = 0         # beats in a bar from here on; 0 is no change
    unit: int = 4          # the lower number of the time signature


class TempoMap(NamedTuple):
    points: list[Point]
    start: float           # where bar 1 starts, in seconds
    bars_before: int       # bars before that
    meter: int             # beats in most bars


def _bars(beats) -> tuple[list[tuple[float, int]], int]:
    """((downbeat, beats until the next one) for each but the last, and the usual number)."""
    starts = [i for i, beat in enumerate(beats) if beat[1] == 1]
    times = [beat[0] for beat in beats]
    heard = [b - a for a, b in zip(starts, starts[1:])]
    lengths = [times[b] - times[a] for a, b in zip(starts, starts[1:])]
    meter = statistics.mode(heard)
    gaps = [b - a for a, b in zip(times, times[1:])]
    whole = [i for i, count in enumerate(heard) if count == meter]
    bars = []
    for i, (first, length) in enumerate(zip(starts, lengths)):
        # The closest bars that were heard whole, however far off they are.
        usual = [lengths[j] for j in sorted(whole, key=lambda j: abs(j - i))[:AROUND]]
        if abs(length / statistics.median(usual) - 1) <= BAR_ALIKE:
            count = meter
        else:
            beat = statistics.median(gaps[max(0, first - AROUND):first + heard[i] + AROUND])
            count = max(1, round(length / beat))
        bars.append((times[first], count))
    return bars, meter


def _segments(lines: list[tuple[int, float]]) -> list[tuple[int, float, float]]:
    """(beat, time, seconds a beat) of each stretch of steady tempo. lines are
    the downbeats, as beats from the first one and seconds. Each stretch goes on
    for as long as some tempo keeps every downbeat within TOLERANCE."""
    found = []
    beat, time = lines[0]
    low, high, end = 0.0, float("inf"), beat
    for at, heard in lines[1:]:
        lower = max(low, (heard - TOLERANCE - time) / (at - beat))
        upper = min(high, (heard + TOLERANCE - time) / (at - beat))
        if lower > upper:
            pace = (low + high) / 2
            found.append((beat, time, pace))
            beat, time = end, time + (end - beat) * pace
            lower = (heard - TOLERANCE - time) / (at - beat)
            upper = (heard + TOLERANCE - time) / (at - beat)
        low, high, end = lower, upper, at
    found.append((beat, time, (low + high) / 2))
    return found


def _lead_in(start: float, pace: float, meter: int) -> tuple[list[Point], int]:
    """The points before the first downbeat, and how many bars that is: whole
    bars at about the song's tempo, after a short one if they don't fill it."""
    if start < 0.001:
        return [], 0
    beats = round(start / pace)
    if not beats:  # less than half a beat: one short bar, in a unit small enough for REAPER
        unit = next(u for u in (4, 8, 16, 32, 64, 128, 256) if 240 / u / start <= MAX_BPM)
        return [Point(0.0, 240 / unit / start, 1, unit)], 1
    bpm = 60 * beats / start
    whole, short = divmod(beats, meter)
    points = [Point(0.0, bpm, short)] if short else []
    if whole:
        points.append(Point(short * 60 / bpm, bpm, meter))
    return points, whole + bool(short)


def make(beats) -> TempoMap | None:
    """The tempo map for a song's (time, number in the bar) beats, as in its
    beats.json; None when they don't have two bars."""
    beats = sorted((float(time), int(number)) for time, number in beats)
    if sum(number == 1 for _, number in beats) < 2:
        return None
    bars, meter = _bars(beats)
    last = max(time for time, number in beats if number == 1)
    lines, at = [], 0
    for time, count in bars:
        lines.append((at, time))
        at += count
    lines.append((at, last))
    tempos = {beat: (time, 60 / pace) for beat, time, pace in _segments(lines)}
    if not all(MIN_BPM <= bpm <= MAX_BPM for _, bpm in tempos.values()):
        return None

    # Every place where the tempo or the number of beats changes. A stretch with
    # no downbeats heard is whole bars, and then what is left of one.
    meters: dict[int, int] = {}
    for (beat, _), (_, count) in zip(lines, bars):
        whole, short = divmod(count, meter)
        if whole:
            meters[beat] = meter
        if short:
            meters[beat + whole * meter] = short
    meters[at] = meter
    points: list[Point] = []
    now = 0
    begin, (time, bpm) = 0, tempos[0]
    for beat in sorted({*meters, *tempos}):
        if beat in tempos:
            begin, (time, bpm) = beat, tempos[beat]
        change = meters.get(beat, now)
        if beat in tempos or change != now:
            points.append(Point(time + (beat - begin) * 60 / bpm, bpm, change if change != now else 0))
        now = change
    start = points[0].time
    before, bars_before = _lead_in(start, 60 / points[0].bpm, meter)
    if not before:
        points[0] = points[0]._replace(time=0.0)
    return TempoMap(before + points, start, bars_before, meter)


def for_song(stems_dir: Path, wanted: bool = True) -> list:
    """The beats the project's grid can follow, from the song's beats.json, and
    says what the grid will be. Empty means 120 BPM, as without beats."""
    import beats

    path = stems_dir / beats.FILE_NAME
    found = []
    if not wanted:
        why = "--no-beats"
    elif not path.exists():
        why = f"there is no {beats.FILE_NAME}"
    else:
        try:
            found = beats.read(path)
            why = f"{beats.FILE_NAME} has no steady beat"
        except beats.ReadError:
            why = f"{beats.FILE_NAME} can't be used"
    tempo = make(found)
    if tempo:
        print(f"  Grid: {describe(tempo)}")
        return found
    if found:
        why = f"{beats.FILE_NAME} doesn't have two bars REAPER can use"
    print(f"  Grid: 120 BPM, not the song's own tempo ({why})")
    return []


def describe(tempo: TempoMap) -> str:
    tempos = [point.bpm for point in tempo.points if point.time >= tempo.start - 0.001]
    low, high = min(tempos), max(tempos)
    speed = f"{low:.0f} to {high:.0f} BPM" if round(low) != round(high) else f"{statistics.mean(tempos):.1f} BPM"
    return (f"bar 1 at {tempo.start:.2f} s, {tempo.meter} beats a bar, {speed}, "
            f"{len(tempos)} tempo point{'' if len(tempos) == 1 else 's'}")


def project_lines(tempo: TempoMap | None) -> tuple[list[str], list[str]]:
    """(the project's settings, its tempo envelope), as lines for the .RPP."""
    if tempo is None:
        return ["  TEMPO 120 4 4"], []
    rows = []
    for point in tempo.points:
        row = f"    PT {point.time:.12f} {point.bpm:.10f} 1"
        if point.beats:
            # The metronome's pattern: A on the first beat, B on the others, two bits each.
            pattern = sum((1 if i == 0 else 2) << 2 * i for i in range(point.beats))
            row += (f" {point.unit << 16 | point.beats} 0 1 0 \"\" 0 {pattern} 0 A{'B' * (point.beats - 1)}")
        rows.append(row)
    first = tempo.points[0]
    return ([f"  PROJOFFS 0 {-tempo.bars_before} 0", f"  TEMPO {first.bpm:.10f} {first.beats} {first.unit}"],
            ["  <TEMPOENVEX", "    ACT 1 -1", "    VIS 1 0 1", "    LANEHEIGHT 0 0", "    ARM 0",
             "    DEFSHAPE 1 -1 -1", *rows, "  >"])
