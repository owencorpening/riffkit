"""The parts of a song, as suggested REAPER regions: A, B, A, B, C.

It listens to the stems for the places where the sound changes: which notes are
played, how loud each stem is, and the balance of low and high. Lyric lines that
come back later in the song show where a part starts and ends too. A part lasts
as long as nobody's role changes: chords that go round again don't start a new one,
but the singing or the drums starting or stopping does, and so does a new verse. Parts that
sound alike and are about as long get the same letter, unless their words say otherwise.

The letters say only that: which parts are alike. What a part is, a verse or a
chorus, can't be known from this, so it is never guessed. No model, nothing to
download. How often it is right on songs made in code: docs/evaluations/sections.md.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import NamedTuple

STEP = 0.5                   # seconds: everything is heard in steps this long
AROUND = 8.0                 # seconds of sound compared before and after a place
PATTERN = 4.0                # seconds: the length of the bits of music that are looked for
BACK = 14.0                  # seconds before and after a place in which they are looked for
LONG = 12.0                  # a cycle of chords longer than this needs a longer look back
LONGEST = 55.0               # and this is the longest one looked for: twelve very slow bars
SAME_MUSIC = 0.6             # two bits of music this close are the same one
GAP = 2.0                    # seconds of something else that don't end a cycle: a fill, a wrong note
ROUND_AGAIN = 0.9            # how much of a long cycle has to be played again
SHORT_ROUND = 1.3            # and of a shorter one, to be a loop of its own
ITS_OWN = 0.7                # shorter loops in this much of it: that is a verse and a chorus, not a cycle
MOVES = 0.8                  # a loop has other music halfway; less is one chord held
STANDS_OUT = 0.3             # how much of the new music around a place is taken off
USUAL = 0.8                  # how much of a song's usual movement is taken off, if no short loop goes round in it
CHORDS_TURN = 0.7            # in a long cycle the balance of low and high counts for this much
SHORTEST = 6.0               # seconds a part lasts at least
MIN_SONG = 30.0              # a shorter one isn't divided
FLOOR_DB = 25.0              # a stem this far below its own loud parts is silent
FADED_DB = 12.0              # edges aren't looked for in a start or an end this far below the song's loud parts
LEVEL_UNIT, BALANCE_UNIT, NOTES_UNIT = 8.0, 0.30, 0.50   # a difference of one of these is clear by itself
LEAST_NOTES = 0.35           # notes that move less than this around the song's average are one chord held
CHANGE = 0.70                # how much has to change at an edge
CLEAR = 0.9                  # and at one edge at least, or the song gets no parts
CLOSE, CLOSE_CHANGE = 12.0, 1.6   # an edge less than these seconds from a clearer one has to change this much itself
DIP = 0.65                   # between two edges it has to fall to this share of the smaller one
WORDS = 1.0                  # what the start or the end of repeated lines adds to that
ROLE = 1.0                   # and what a change of role adds: the singing or the drums start or stop, or a new verse
ROLE_LASTS = 8.0             # seconds of silence, or of sound, that are more than a breath, a fill or a shout
LAST_BREATH = 6.0            # seconds the singing can stop before its part does
PLAYS_DB = 10.0              # a stem less than this far below its own loud parts is playing
IN_THE_SONG_DB = 25.0        # a stem further than this below the loudest one is only what leaked into it
MOST_SOUND = 2.0             # a stem that falls silent is one change, however loud it was
ALIKE, SURELY_ALIKE = 0.45, 0.70   # how well the notes of two parts must agree, one step after the other: 0 is by chance, 1 is the same
SAME_SOUND = 0.7             # how far apart their sound may be, unless their notes are surely alike
SUNG_DB = 10.0               # one is sung and the other isn't when the vocals differ by this much
PACES = (0.94, 0.97, 1.0, 1.03, 1.06)   # a part can be played a little slower or faster the next time
SAME_LENGTH = 0.55           # how much of the longer one the shorter one must last
NEAR_DOWNBEAT = 3.0          # an edge moves to the nearest downbeat, if there is one this close


class Section(NamedTuple):
    start: float   # seconds
    end: float
    name: str      # "A", "B" ...: parts with the same letter are alike


# --- what is heard ---

def _power(samples, count: int, np):
    """How loud a stem is at each step, as a share of the power of its loud parts."""
    import setlist_split

    power = 10 ** (setlist_split.level_curve(samples, _rate(), STEP)[:count] / 10)
    power = np.pad(power, (0, count - len(power)))
    return power / max(float(np.quantile(power, 0.9)), 1e-6)


def _db(power, np):
    return 10 * np.log10(np.maximum(power, 10 ** (-FLOOR_DB / 10)))


def _rate() -> int:
    import song_tuning

    return song_tuning.SAMPLE_RATE


def _add_up(stems, np):
    mix = np.zeros(max(len(x) for x in stems), dtype=np.float32)
    for x in stems:
        mix[:len(x)] += x
    return mix


class _Heard(NamedTuple):
    notes: object      # (steps, 12): the pitch profile, away from the song's average. Two steps are
                       # about 1 apart (_distance) when they have nothing to do with each other
    balance: object    # (steps, 5)
    power: object      # (steps, stems)
    names: list[str]   # of the stems
    loud: list[float]  # how loud each stem's loud parts are, in dB


def _hear(stems, np) -> _Heard:
    import setlist_split

    everything = _add_up(stems.values(), np)
    tuned = [x for name, x in stems.items() if name.split(" ")[0] not in ("Vocals", "Drums")]
    notes, _ = setlist_split.tone_features(_add_up(tuned, np) if tuned else everything, _rate(), STEP)
    _, balance = setlist_split.tone_features(everything, _rate(), STEP)
    count = min(len(notes), len(balance))
    notes, balance = np.sqrt(notes[:count]), np.sqrt(balance[:count])
    notes = notes - notes.mean(0)
    notes = notes / max(LEAST_NOTES, float(np.sqrt((notes ** 2).sum(1).mean())))
    loud = [float(np.quantile(setlist_split.level_curve(x, _rate(), STEP), 0.9)) for x in stems.values()]
    return _Heard(notes, balance, np.column_stack([_power(x, count, np) for x in stems.values()]), list(stems), loud)


def _turn(heard: _Heard, a: slice, b: slice, np):
    """What changes in the sound from one stretch to another, whatever is played:
    a number for each stem and each part of the balance."""
    level = (_db(heard.power[b].mean(0), np) - _db(heard.power[a].mean(0), np)) / LEVEL_UNIT
    return np.concatenate((level, (heard.balance[b].mean(0) - heard.balance[a].mean(0)) / BALANCE_UNIT))


def _apart(heard: _Heard, a: slice, b: slice, np) -> float:
    """How different two stretches sound on the whole."""
    return float(np.linalg.norm(_turn(heard, a, b, np)))


def _patterns(notes, np):
    """For each pair of steps, how far apart the PATTERN seconds from there are."""
    size = int(PATTERN / STEP)
    count = len(notes) - size + 1
    if count < 1:
        return np.zeros((0, 0))
    square = (notes ** 2).sum(1)
    apart = (square[:, None] + square[None, :]) / 2 - notes @ notes.T
    return sum(apart[k:k + count, k:k + count] for k in range(size)) / size


def _runs(yes, np) -> list[tuple[int, int]]:
    """(start, end) of each stretch of True."""
    turns = np.flatnonzero(np.diff(np.concatenate(([0], yes.astype(int), [0]))))
    return list(zip(turns[::2].tolist(), turns[1::2].tolist()))


def _comes_round(patterns, lag: int, np) -> list[tuple[int, int]]:
    """The stretches that are played again a lag later, give or take a second."""
    count = len(patterns) - lag
    again = np.zeros(count, dtype=bool)
    for near in range(lag - 2, lag + 3):
        same = np.diagonal(patterns, near)[:count] <= SAME_MUSIC * NOTES_UNIT
        again[:len(same)] |= same
    for a, b in _runs(~again, np):
        if a > 0 and b < count and (b - a) * STEP <= GAP:
            again[a:b] = True
    return _runs(again, np)


def _find_loops(patterns, np) -> tuple[list[tuple[int, int, int]], list[tuple[int, int, int]]]:
    """(start, end, length) in steps, for each stretch where a long cycle of
    chords goes round, such as a twelve-bar blues, and for each where a short one
    does. A verse and a chorus that come back look like a long one as well, but in
    one of them a shorter loop goes round."""
    size = int(PATTERN / STEP)
    loops, shorter = [], []
    for lag in range(size // 2, min(int(LONGEST / STEP), len(patterns) - 1) + 1):
        for a, b in _comes_round(patterns, lag, np):
            start, end, played = a, b + lag + size, b - a + size
            if lag * STEP <= LONG:
                half = np.diagonal(patterns, lag // 2)[start:b + lag // 2]
                if played >= SHORT_ROUND * lag and half.mean() > MOVES * NOTES_UNIT:
                    shorter.append((start, end, lag))
            elif played >= ROUND_AGAIN * lag:
                own = np.zeros(end - start, dtype=bool)
                for s, e, other in shorter:
                    if other <= 0.7 * lag:
                        own[max(0, s - start):max(0, e - start)] = True
                if own.mean() < ITS_OWN:
                    loops.append((start, end, lag))
                    if played >= lag:
                        shorter.append((start, end, lag))
    return loops, [loop for loop in shorter if loop[2] * STEP <= LONG]


def _new_music(patterns, loops, first: int, last: int, i: int, np) -> float:
    """Whether other music starts at step i. A loop of chords goes on when what
    follows was heard just before, or what was before is heard again. Near the
    start or the end of a song only one of the two can be told. In a long loop,
    just before is one round of it."""
    size, back = int(PATTERN / STEP), int(BACK / STEP)
    low, high = i - back, i + back
    for start, end, lag in loops:
        if start < i < end:
            low = min(low, max(start, i - lag - size - 2))
            high = max(high, min(end, i + lag + size + 2))
    follows = patterns[max(first, low):i - size + 1, i:min(last, i + back) - size + 1]
    before = patterns[max(first, i - back):i - size + 1, i:min(last, high) - size + 1]
    if not follows.size or not before.size:
        return 0.0
    return float(min(follows.min(0).mean(), before.min(1).mean())) / NOTES_UNIT


def _around(patterns, np):
    """For each pair of steps, how far apart the 8 seconds before them are, or
    the 8 seconds after them if that is more."""
    size = int(PATTERN / STEP)
    count = len(patterns) + size
    sides = []
    for places in ((0, size), (-size, -2 * size)):
        total, heard = np.zeros((count, count)), np.zeros((count, count))
        for off in places:
            here = slice(max(0, -off), min(count, len(patterns) - off))
            there = slice(here.start + off, here.stop + off)
            total[here, here] += patterns[there, there]
            heard[here, here] += 1
        sides.append(total / np.maximum(heard, 1))
    return np.maximum(*sides) / NOTES_UNIT


# --- the words ---

def _words(text: str) -> list[str]:
    import lyrics_source

    return lyrics_source.normalize(text)


def _repeats(lines, np):
    """Which lines are sung more than once: a yes or no for every pair."""
    import difflib

    words = [_words(str(line.get("text", ""))) for line in lines]
    same = np.zeros((len(words), len(words)), dtype=bool)
    for i, a in enumerate(words):
        for j in range(i):
            b = words[j]
            if min(len(a), len(b)) >= 3 and difflib.SequenceMatcher(None, a, b, autojunk=False).ratio() >= 0.75:
                same[i, j] = same[j, i] = True
    return same


def _word_edges(lines, same) -> list[float]:
    """Where a run of repeated lines starts, and where it ends."""
    found = []
    for i in range(len(lines)):
        for j in range(i + 1, len(lines)):
            if not same[i, j]:
                continue
            if i == 0 or not same[i - 1, j - 1]:             # the first of a run
                run = 0
                while j + run < len(lines) and i + run < j and same[i + run, j + run]:
                    run += 1
                if run >= 2:
                    for first in (i, j):
                        found.append(float(lines[first]["start"]))
                        if first + run < len(lines):
                            found.append(float(lines[first + run]["start"]))
    return found


# --- who does what ---

def _last_breath(start: int, stop: int, loops) -> int:
    """Where the part ends whose singing goes from start to stop. The last bar of a
    verse is often not sung, and in a slow song that is seconds. In a long cycle the
    part ends when the chords have come round."""
    size = int(AROUND / STEP)
    rest = [(lag, (start - stop) % lag) for a, b, lag in loops if a - size <= start and stop <= b + size]
    return stop + min(((lag, more) for lag, more in rest if 0 < more <= min(LAST_BREATH / STEP, lag / 3)), default=(0, 0))[1]


def _role_edges(heard: _Heard, first: int, last: int, loops, np) -> list[float]:
    """Where the singing starts or stops, and the drums: a solo, a break."""
    shortest = int(ROLE_LASTS / STEP)
    found = []
    for k, name in enumerate(heard.names):
        if name.split(" ")[0] not in ("Vocals", "Drums") or heard.loud[k] < max(heard.loud) - IN_THE_SONG_DB:
            continue
        plays = _db(heard.power[first:last, k], np) > -PLAYS_DB
        for value in (False, True):           # the short rests first, then what is left of short sounds
            for a, b in _runs(plays == value, np):
                if b - a < shortest and a > 0 and b < len(plays):
                    plays[a:b] = not value
        for a, b in _runs(plays, np):
            if a > 0:
                found.append((first + a) * STEP)
            if b < len(plays):
                sung = name.split(" ")[0] == "Vocals"
                found.append((_last_breath(first + a, first + b, loops) if sung else first + b) * STEP)
    return found


def _verse_edges(lines, same, loops) -> list[float]:
    """Where a long cycle of chords goes round again with new words: the next verse."""
    rounds: list[tuple[int, int, int]] = []
    for start, end, lag in sorted(loops, key=lambda loop: (loop[2], loop[0])):
        if all(min(end, e) - max(start, s) < (end - start) / 2 for s, e, _ in rounds):
            rounds.append((start, end, lag))   # the shortest that goes round there: not two rounds as one
    found = []
    for start, end, lag in rounds:
        # The one heard longest, of those that differ only by a step or two.
        start, end, lag = max((x for x in loops if abs(x[2] - lag) <= 3 and min(end, x[1]) > max(start, x[0])), key=lambda x: x[1] - x[0])
        for at in range(start + lag, end - lag // 2, lag):
            before, after = ([i for i, line in enumerate(lines) if a <= float(line["start"]) / STEP < b]
                             for a, b in ((at - lag, at - 2), (at - 2, at + lag - 2)))
            if len(before) < 2 or len(after) < 2 or same[after].any(1).mean() >= 0.5:
                continue
            begins = min((float(lines[i]["start"]) for i in before + after), key=lambda t: abs(t - at * STEP))
            found.append(begins if abs(begins - at * STEP) <= 3 else at * STEP)
    return found


# --- the edges ---

def _in_loops(new, turns, stems: int, patterns, loops, places: range, np) -> None:
    """Take out of new and turns what belongs to a long loop: its chords are new
    and sound different all the time, but in the same way in every round. Places
    that are like one in a loop count too: a loop can come back for one round."""
    size = int(PATTERN / STEP)
    around = _around(patterns, np)
    close = SAME_MUSIC + 0.2
    inside = np.array(sorted({j for start, end, _ in loops for j in range(start + size, end - size + 1) if j in places}), dtype=int)
    was, within = turns.copy(), set(inside.tolist())
    for i in places:
        others = inside[np.abs(inside - i) >= size]
        if len(others):
            new[i] = min(new[i], around[i, others].min())
        rounds = [j for start, end, lag in loops for j in (i - lag, i + lag) if j in places
                  and start + size // 2 <= min(i, j) and max(i, j) <= end - size // 2 and around[i, j] <= close]
        others = others[around[i, others] <= close]
        usual = was[rounds].mean(0) if rounds else np.median(was[others], axis=0) if len(others) else 0.0
        turns[i] = min(was[i], was[i] - usual, key=np.linalg.norm)
        if i in within:   # the next chord of the cycle sounds higher or lower too, and that is nobody's change of role
            turns[i, stems:] *= CHORDS_TURN


def _change(heard: _Heard, first: int, last: int, lines, same, np):
    """For each step, how much changes there."""
    size = int(AROUND / STEP)
    least = int(SHORTEST / STEP)
    patterns = _patterns(heard.notes, np)
    loops, short_loops = _find_loops(patterns, np)
    places = range(first + least, last - least + 1)
    change, new = np.zeros(len(heard.notes)), np.zeros(len(heard.notes))
    turns = np.zeros((len(change), heard.power.shape[1] + heard.balance.shape[1]))
    for i in places:
        new[i] = _new_music(patterns, loops, first, last, i, np)
        turns[i] = _turn(heard, slice(max(first, i - size), i), slice(i, min(last, i + size)), np)
    if loops:
        _in_loops(new, turns, heard.power.shape[1], patterns, loops, places, np)
    # Where a short loop goes round, the seconds compared hold all its chords. Elsewhere
    # each new chord moves the sound a little, and that says nothing about parts.
    wanders = np.ones(len(change), dtype=bool)
    for start, end, _ in short_loops:
        wanders[start:end] = False
    moves = np.linalg.norm(turns, axis=1)
    usual = USUAL * wanders[first:last].mean() * np.median(moves[places.start:places.stop]) if len(places) else 0.0
    for i in places:
        # Where the chords never come round the music is always new, which says nothing.
        always = max(new[max(places[0], i - size):i + 1].min(), new[i:min(places[-1], i + size) + 1].min())
        sure = np.sqrt(min(i - first, last - i, size) / size)      # a short stretch differs more by chance
        change[i] = np.hypot(min(MOST_SOUND, sure * max(0.0, moves[i] - usual)), new[i] - STANDS_OUT * always)
    at = np.arange(len(change)) * STEP
    roles = _role_edges(heard, first, last, loops, np) + _verse_edges(lines, same, loops)
    for times, more in ((_word_edges(lines, same), WORDS), (roles, ROLE)):
        added = np.zeros(len(change))
        for time in set(times):
            added = np.maximum(added, more * np.maximum(0, 1 - np.abs(at - time) / 2.0))
        change[places.start:places.stop] += added[places.start:places.stop]
    return change


def _edges(change, first: int, last: int, np) -> list[int]:
    """The clearest places first. Each has to stand out from the ones found
    before it, and be SHORTEST away from them, or CLOSE if it isn't very clear itself."""
    apart, close = int(SHORTEST / STEP), int(CLOSE / STEP)
    found: list[int] = []
    for i in np.argsort(-change, kind="stable"):
        i = int(i)
        if change[i] < CHANGE:
            break
        if (first + apart <= i <= last - apart and all(
                abs(i - k) >= (apart if change[i] >= CLOSE_CHANGE else close) and change[min(i, k):max(i, k)].min() <= DIP * change[i] for k in found)):
            found.append(i)
    return sorted(found) if found and change[found[0]] >= CLEAR else []


# --- which parts are alike ---

def _in_step(heard: _Heard, a: tuple[int, int], b: tuple[int, int], np) -> float:
    """How well the notes of two parts agree when played side by side, at the
    best of a few paces and small shifts: an edge can be a second or two off."""
    best = -1.0
    for pace in PACES:
        for shift in range(-4, 5):
            i = np.arange(a[0] + max(0, shift), a[1])
            j = np.round(b[0] + max(0, -shift) + np.arange(len(i)) * pace).astype(int)
            i, j = i[j < b[1]], j[j < b[1]]
            if len(i) * STEP >= SHORTEST / 2:
                best = max(best, 1 - float(((heard.notes[i] - heard.notes[j]) ** 2).sum(1).mean()) / 2)
    return best


def _sung(heard: _Heard, part: tuple[int, int], np) -> float:
    """How loud the vocals are in a part, in dB."""
    voices = [k for k, name in enumerate(heard.names) if name.split(" ")[0] == "Vocals"]
    return max((float(_db(heard.power[slice(*part), k].mean(), np)) for k in voices), default=0.0)


def _alike(heard, parts, lines_in, same, np):
    """For each pair of parts, how alike they are; 0 is not the same part."""
    count = len(parts)
    # The share of each part's lines that is sung in another part as well.
    comes_back = [0.0 if not mine else sum(any(same[i, j] for k in range(count) if k != p for j in lines_in[k]) for i in mine) / len(mine)
                  for p, mine in enumerate(lines_in)]
    score = np.zeros((count, count))
    for p in range(count):
        for q in range(p):
            a, b = parts[p], parts[q]
            short, long = sorted((a[1] - a[0], b[1] - b[0]))
            sound = _apart(heard, slice(*a), slice(*b), np)
            notes = _in_step(heard, a, b, np)
            mine, theirs = lines_in[p], lines_in[q]
            shared = sum(any(same[i, j] for j in theirs) for i in mine) / len(mine) if mine and theirs else 0.0
            if shared < 0.3 and len(mine) > 1 and len(theirs) > 1 and max(comes_back[p], comes_back[q]) >= 0.5:
                continue    # one comes back word for word, elsewhere
            if short < SAME_LENGTH * long and shared < 0.5:
                continue
            if abs(_sung(heard, a, np) - _sung(heard, b, np)) > SUNG_DB:
                continue
            if notes >= ALIKE and (sound <= SAME_SOUND or notes >= SURELY_ALIKE or shared >= 0.5):
                score[p, q] = score[q, p] = notes + shared
    return score


def _letters(score) -> list[int]:
    """A number for each part. A part joins the group it is most like, and
    only when it is like most of that group."""
    groups: list[list[int]] = []
    for p in range(len(score)):
        fits = [(sum(score[p][q] for q in g) / len(g), -n) for n, g in enumerate(groups)
                if sum(score[p][q] > 0 for q in g) > len(g) / 2]
        if fits:
            groups[-max(fits)[1]].append(p)
        else:
            groups.append([p])
    return [next(n for n, g in enumerate(groups) if p in g) for p in range(len(score))]


def letter(number: int) -> str:
    """A to Z, then AA, AB ..."""
    name = ""
    number += 1
    while number:
        number, rest = divmod(number - 1, 26)
        name = chr(65 + rest) + name
    return name


# --- together ---

def _snap(time: float, downbeats) -> float:
    near = min(downbeats, key=lambda d: abs(d - time), default=time)
    return near if abs(near - time) <= NEAR_DOWNBEAT else time


def find_in(stems: dict, lines=(), downbeats=()) -> list[Section]:
    """The parts of a song; none when nothing clear is found.

    stems: the samples of each stem by its track name, mono, at
    song_tuning.SAMPLE_RATE. lines: the lyrics, as in lyrics.json. downbeats:
    the first beat of each bar, in seconds."""
    import numpy as np

    stems = {name: np.asarray(x, dtype=np.float32) for name, x in stems.items() if len(x) and float(np.abs(x).max()) > 1e-4}
    if not stems or max(len(x) for x in stems.values()) < MIN_SONG * _rate():
        return []
    heard = _hear(stems, np)
    level = _db(_power(_add_up(stems.values(), np), len(heard.notes), np), np)
    return _divide(heard, level, lines, downbeats, np)


def _divide(heard: _Heard, level, lines, downbeats, np) -> list[Section]:
    sounds, clear = (np.flatnonzero(level > floor) for floor in (-FLOOR_DB, -FADED_DB))
    if not len(clear) or (clear[-1] + 1 - clear[0]) * STEP < MIN_SONG:
        return []
    first, last = int(clear[0]), int(clear[-1]) + 1
    lines = sorted((line for line in lines if _words(str(line.get("text", "")))), key=lambda line: float(line["start"]))
    same = _repeats(lines, np)
    edges = _edges(_change(heard, first, last, lines, same, np), first, last, np)
    if not edges:
        return []
    bounds = [int(sounds[0]), *edges, int(sounds[-1]) + 1]
    parts = list(zip(bounds, bounds[1:]))
    # A line belongs to the part its middle is in.
    middles = [(float(line["start"]) + float(line["end"])) / 2 / STEP for line in lines]
    lines_in = [[i for i, m in enumerate(middles) if a <= m < b] for a, b in parts]
    numbers = _letters(_alike(heard, parts, lines_in, same, np))
    times = [_snap(b * STEP, downbeats) for b in bounds[:-1]] + [bounds[-1] * STEP]
    found = [(a, b, n) for a, b, n in zip(times, times[1:], numbers) if b > a]
    order = list(dict.fromkeys(n for _, _, n in found))
    return [Section(round(a, 3), round(b, 3), letter(order.index(n))) for a, b, n in found] if len(found) > 1 else []


def find(stems_dir: Path) -> list[Section]:
    """The parts of the song whose stems are in stems_dir, with its lyrics.json
    and beats.json if they are there."""
    import beats
    import reaper_project
    import setlist_split
    import song_tuning

    stems = {name: setlist_split.load_mono_audio(path, _rate()) for name, path in song_tuning.song_stems(stems_dir).items()}
    lines, downbeats = [], []
    if (stems_dir / "lyrics.json").exists():
        try:
            lines = [{"start": float(line["start"]), "end": float(line["end"]), "text": line["text"]}
                     for line in reaper_project.load_lyrics(stems_dir / "lyrics.json")]
        except (AttributeError, KeyError, OSError, TypeError, ValueError):
            pass   # the sound alone will do
    if (stems_dir / beats.FILE_NAME).exists():
        try:
            downbeats = [b.time for b in beats.read(stems_dir / beats.FILE_NAME) if b.beat == 1]
        except beats.ReadError:
            pass   # beats.make has said so
    return find_in(stems, lines, downbeats)


# --- in the project ---

# As REAPER 7.45 writes a region made with its own API: one line for where it
# starts, with its name, and one for where it ends. The 1 after the name says
# that it is a region and not a marker.
_REGION = re.compile(r"""\s*MARKER\s+(\S+)\s+(\S+)\s+("[^"]*"|'[^']*'|`[^`]*`|\S+)\s+(\d+)""")


def region_lines(found: list[Section]) -> list[str]:
    import reaper_project

    lines = []
    for number, part in enumerate(found, start=1):
        lines += [f"  MARKER {number} {part.start:.3f} {part.name} 1 0 1 B {reaper_project._guid()} 0",
                  f'  MARKER {number} {part.end:.3f} "" 1']
    return lines


def regions_in(project_file: Path) -> list[Section]:
    """The regions in a saved project, in time order."""
    import reaper_project

    found: list[Section] = []
    begun: dict[str, tuple[float, str]] = {}
    for line in reaper_project.marker_lines(project_file):
        match = _REGION.match(line)
        if not match or not int(match[4]) & 1:
            continue
        number, time, name = match[1], float(match[2]), match[3]
        if number in begun:
            start, name = begun.pop(number)
            found.append(Section(start, time, name))
        else:
            begun[number] = time, name[1:-1] if name[0] in "\"'`" else name
    return sorted(found)


def add_to_project(project_file: Path, found: list[Section]) -> None:
    text = project_file.read_text(encoding="utf-8", errors="surrogateescape")
    at = text.index("\n  <TRACK") + 1
    part = project_file.with_name(project_file.name + ".part")
    try:
        part.write_text(text[:at] + "\n".join(region_lines(found)) + "\n" + text[at:], encoding="utf-8", errors="surrogateescape")
        part.replace(project_file)
    finally:
        part.unlink(missing_ok=True)


# --- in a run ---

def describe(found: list[Section]) -> str:
    if not found:
        return "Sections: nothing clear found, so the project has no regions"
    return (f"Sections: {len(found)} regions, {' '.join(part.name for part in found)}. A suggestion: "
            "parts with the same letter sound alike. Rename or move them in REAPER")


def make(stems_dir: Path, project_file: Path, wanted: bool = True) -> None:
    """Put the song's parts in its finished project as regions, and say in one
    line how that went. It never raises: the project is worth more than they
    are. Regions that are there already are kept, because the user may have
    renamed or moved them."""
    try:
        if regions_in(project_file):
            print("  Sections: kept the regions in the project. To have them suggested again, "
                  "delete them in REAPER and save it first")
            return
        if not wanted:
            return
        found = find(stems_dir)
        if found:
            add_to_project(project_file, found)
        print("  " + describe(found))
    except Exception as error:
        print(f"  Sections: not found, {' '.join(str(error).split()) or type(error).__name__}")
