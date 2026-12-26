"""The key a song is likely in, and the shift that puts it in another one.

It counts how much of each of the twelve notes is heard, and compares that
with what is usual in each of the 24 major and minor keys. Being in the bass a
lot, or its first or last note, counts for a key's home note. It is a guess. G major and
E minor have the same seven notes, so where little points to one of them, it
says so and picks neither. How often it is right: docs/evaluations/key.md.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

MAJOR = ("C", "Db", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B")
MINOR = ("C", "C#", "D", "Eb", "E", "F", "F#", "G", "G#", "A", "Bb", "B")

# How much each step from the home note is heard in major and in minor. By
# hand, for popular music: the scale's notes count, the home chord's most. The
# minor one allows both the flat and the raised seventh.
_PROFILE = {
    False: (1.0, .05, .5, .05, .75, .55, .05, .85, .05, .5, .1, .4),
    True: (1.0, .05, .5, .75, .05, .55, .05, .85, .45, .1, .5, .25),
}
BASS, EDGE = 0.35, 0.1               # for its share of the bass, and for being the first or the last bass note
BASS_HZ = 220.0
MIN_FIT = 0.6                        # below this no key fits what is heard
MIN_LEAD, SURE_LEAD = 0.07, 0.25     # over the next best key
MIN_SECONDS = 10.0


@dataclass(frozen=True)
class Key:
    note: int      # 0 is C
    minor: bool

    @property
    def name(self) -> str:
        return (MINOR if self.minor else MAJOR)[self.note]

    def __str__(self) -> str:
        return f"{self.name} {'minor' if self.minor else 'major'}"


@dataclass
class Guess:
    key: Key | None            # None: can't tell
    sure: bool = False
    close: Key | None = None   # another one that fits nearly as well
    why: str = ""              # when it can't tell


def _scores(notes, bass, first, last, np):
    """Each key's fit, 24 numbers: 12 major, then 12 minor."""
    fits = []
    for minor in (False, True):
        for note in range(12):
            fit = np.corrcoef(notes, np.roll(_PROFILE[minor], note))[0, 1]
            fits.append(fit + BASS * bass[note] + EDGE * ((note == first) + (note == last)))
    return np.array(fits)


def _first(bass) -> int:
    """The first bass note that holds for two frames in a row."""
    return next((a for a, b in zip(bass, bass[1:]) if a == b), -1)


def note_shares(semitones, weight, cents: float, np):
    """One steady stretch's peaks as twelve shares that add up to 1, C first,
    and its lowest note, None when that isn't in the bass."""
    # A string's overtones are notes nobody played: count them less.
    away = semitones[None, :] - semitones[:, None]
    over = np.zeros(len(semitones), bool)
    for step in (19.02, 27.86, 31.02, 33.69):     # 3, 5, 6 and 7 times the pitch
        over |= ((np.abs(away - step) < 0.4) & (weight[:, None] > 0.7 * weight[None, :])).any(axis=0)
    w = np.where(over, 0.25 * weight, weight)
    names = (np.round(semitones - cents / 100).astype(int) + 9) % 12
    lowest = int(np.argmin(np.where(weight > 0.3 * weight.max(), semitones, np.inf)))
    bass = int(names[lowest]) if 440 * 2 ** (semitones[lowest] / 12) < BASS_HZ else None
    return np.bincount(names, w, minlength=12) / w.sum(), bass


def guess(frames, cents: float) -> Guess:
    """frames: for each steady stretch, its time in seconds and the semitones
    from A=440 and weights of its peaks; cents: how far the song is from it."""
    import numpy as np

    each, low, times = [], [], []
    for time, semitones, weight in frames:
        if not len(semitones):
            continue
        shares, lowest = note_shares(semitones, weight, cents, np)
        each.append(shares)
        if lowest is not None:
            low.append(lowest)
        times.append(time)
    if not each or times[-1] - times[0] < MIN_SECONDS:
        return Guess(None, why="there is too little to go by")
    bass = np.bincount(low, minlength=12) / max(1, len(low))
    fit = _scores(np.mean(each, 0), bass, _first(low), _first(low[::-1]), np)
    order = np.argsort(-fit)
    keys = [Key(int(i) % 12, bool(i >= 12)) for i in order]
    lead = float(fit[order[0]] - fit[order[1]])
    if fit[order[0]] < MIN_FIT:
        return Guess(None, why="no key fits its notes well")
    if lead < MIN_LEAD:
        return Guess(None, close=keys[0], why=f"{keys[0]} and {keys[1]} fit about equally well")
    return Guess(keys[0], sure=lead >= SURE_LEAD, close=keys[1] if lead < 2 * SURE_LEAD else None)


# --- in words ---

def describe(found: Guess) -> str:
    if found.key is None:
        return f"Key: not sure, so no guess ({found.why})."
    close = f"; {found.close} is close" if found.close else ""
    return f"Key: probably {found.key} ({'fairly sure' if found.sure else 'not very sure'}{close}). Check it by ear."


_NAMED = re.compile(r"([A-G])\s*(#|\u266f|sharp|b|\u266d|flat)?\s*(m|min|minor|maj|major)?", re.IGNORECASE)


def parse(text: str) -> tuple[int, bool | None]:
    """A key as people write it: G, F#m, "B flat minor". The second part is
    whether it is minor, None when that isn't said."""
    match = _NAMED.fullmatch(text.strip())
    if not match:
        raise ValueError(f"{text!r} isn't a key; write it like G, Bb, F#m or \"C minor\"")
    letter, mark, mode = match.groups()
    note = "C D EF G A B".index(letter.upper()) + (0 if not mark else 1 if mark.lower() in ("#", "\u266f", "sharp") else -1)
    return note % 12, None if not mode else mode != "M" and not mode.lower().startswith("maj")


def relative(key: Key) -> Key:
    """The key of the other kind with the same seven notes."""
    return Key((key.note + (3 if key.minor else 9)) % 12, not key.minor)


def target(home: Key, wanted: tuple[int, bool | None]) -> Key:
    """The key to end up in. A shift moves every note alike, so a minor song
    stays minor."""
    note, minor = wanted
    if minor is not None and minor != home.minor:
        kind, other = ("minor", "major") if home.minor else ("major", "minor")
        raise ValueError(f"the song is in {home}, and a shift can't make a {kind} song {other}. "
                         f"{relative(Key(note, minor))} has the same notes as {Key(note, minor)}")
    return Key(note, home.minor)


def shift(home: Key, wanted: Key, correction: float) -> float:
    """The smallest shift, in semitones, from one key to another. correction:
    what brings the recording to A=440, so that G is the G of a tuned guitar."""
    up = (wanted.note - home.note) % 12
    return round(min((up - 12 + correction, up + correction), key=abs), 3) + 0.0
