#!/usr/bin/env python3
"""
Setlist-mode concert splitting for riffkit.

Pause detection (riffkit.detect_silence_intervals) needs a long, near-silent
gap between songs. Live shows rarely give it one: the breaks are full of crowd
noise, tuning and stage talk, and some songs run straight into the next.

Setlist mode uses the one thing pause detection ignores: we already know how
many songs there are and what they are called.

    1. Breaks      - find every stretch where the band drops out, however
                     briefly, from the level curve of the recording.
    2. Anchors     - find where each setlist title is sung or announced in a
                     Whisper transcript ("song N is playing at time T").
    3. Selection   - choose exactly one boundary per song, in setlist order,
                     so that the strongest breaks are used and every anchor
                     falls inside its own song.

Only numpy and ffmpeg are required for steps 1 and 3. Step 2 needs a Whisper
JSON transcript with word timestamps (see docs/sops/local-transcription.md).
"""

from __future__ import annotations

import json
import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

ANALYSIS_SAMPLE_RATE = 11025
LEVEL_HOP_SECONDS = 0.1


# ---------------------------------------------------------------------------
# Setlist parsing
# ---------------------------------------------------------------------------

_HEADER_PREFIXES = ("date:", "venue:", "source:", "concert:", "artist:", "notes:")
_SETLIST_HEADER_RE = re.compile(r"^(set\s?list|songs)\b.*:\s*$", re.IGNORECASE)
_NUMBERED_LINE_RE = re.compile(r"^\s*(\d+)\s*[\).\-:]\s*(\S.*)$")


_SKIP_LINE_RE = re.compile(r"^\s*(?:[-*]\s*)?(\(.+\))\s*$")


def is_skip_entry(title: str) -> bool:
    """A setlist entry written wholly in parentheses, such as "(solo)".

    It marks music that sits between songs but is not one of them. Setlist
    mode finds where it starts and ends like any song, then writes no file.
    """
    if isinstance(title, SongTitle):
        return False
    title = title.strip()
    return title.startswith("(") and title.endswith(")")


class SongTitle(str):
    """The title of a song that would look like a skip entry, such as "(Reprise)"."""


# A file with this line above its songs can have titles with a "|" in them or
# wholly in parentheses: a backslash makes the next character part of the title.
# `riffkit setlist` writes it when a title needs it. In every other file a
# backslash is only a backslash.
ESCAPES_LINE = "Escapes: \\| \\( and \\\\ are part of a title"
_ESCAPED_ENTRY_RE = re.compile(r"((?:\\[\\|(]|[^|])*)(?:\|(.*))?")


def has_escapes(lines: list[str]) -> bool:
    return any(line.strip() == ESCAPES_LINE for line in lines)


def needs_escape(title: str) -> bool:
    return "|" in title or is_skip_entry(title)


def escape_title(title: str) -> str:
    """A title as it is written in a file that has ESCAPES_LINE."""
    escaped = title.replace("\\", "\\\\").replace("|", "\\|")
    return "\\" + escaped if is_skip_entry(title) else escaped


def split_escaped_hints(entry: str) -> tuple[str, list[str]]:
    """split_hints for a file that has ESCAPES_LINE."""
    written, hints = _ESCAPED_ENTRY_RE.fullmatch(entry).groups()
    title = re.sub(r"\\([\\|(])", r"\1", written.strip())
    if written.strip().startswith("\\("):
        title = SongTitle(title)
    return title, split_hints(f"|{hints or ''}")[1]


def split_hints(entry: str) -> tuple[str, list[str]]:
    """Split "Title | hint, another hint" into the title and its hints.

    A hint is a word or short phrase you know is sung in that song. It gives
    setlist mode something to listen for when the title itself is never sung
    clearly.
    """
    title, _, rest = entry.partition("|")
    hints = [hint.strip() for hint in rest.split(",") if hint.strip()]
    return title.strip(), hints


def parse_setlist_hints(setlist_file: Path) -> list[list[str]]:
    """The hints for each setlist entry, in the same order as parse_setlist."""
    return [hints for _, hints in _split_entries(setlist_file)]


def parse_setlist(setlist_file: Path) -> list[str]:
    """Return the setlist titles, in order, from a setlist text file."""
    return [title for title, _ in _split_entries(setlist_file)]


def _split_entries(setlist_file: Path) -> list[tuple[str, list[str]]]:
    lines = Path(setlist_file).read_text(encoding="utf-8").splitlines()
    split = split_escaped_hints if has_escapes(lines) else split_hints
    return [split(entry) for entry in _setlist_entries(setlist_file)]


def _setlist_entries(setlist_file: Path) -> list[str]:
    """Return the setlist entries, in order, from a setlist text file.

    Accepted layouts:
      * numbered lines ("1. Spanish Castle Magic") anywhere in the file
      * plain titles, one per line, after a "Setlist:" / "Songs:" header line
      * plain titles, one per line, with no header at all

    A line wholly in parentheses, such as "(solo)", is a skip entry (see
    is_skip_entry) and is kept in its place whichever layout is used.

    Anything after a "|" on a song line is a list of hints (see split_hints).

    Lines such as "Date:", "Venue:" and "Source:" are ignored, and so is any
    free text above a setlist header (for example the concert name).
    """
    lines = Path(setlist_file).read_text(encoding="utf-8").splitlines()

    ordered: list[str] = []
    numbered_found = False
    for line in lines:
        numbered = _NUMBERED_LINE_RE.match(line)
        skip = _SKIP_LINE_RE.match(line)
        if numbered:
            numbered_found = True
            ordered.append(numbered.group(2).strip())
        elif skip:
            ordered.append(skip.group(1).strip())
    if numbered_found:
        return ordered

    header_index = next(
        (i for i, line in enumerate(lines) if _SETLIST_HEADER_RE.match(line.strip())),
        None,
    )
    body = lines[header_index + 1 :] if header_index is not None else lines
    titles = []
    for raw in body:
        line = raw.strip().lstrip("-* ").strip() if _SKIP_LINE_RE.match(raw) else raw.strip()
        if not line or line.lower().startswith(_HEADER_PREFIXES):
            continue
        titles.append(line)
    return titles


# ---------------------------------------------------------------------------
# Level curve
# ---------------------------------------------------------------------------

def load_mono_audio(audio_file: Path, sample_rate: int = ANALYSIS_SAMPLE_RATE):
    """Decode any ffmpeg-readable file to a mono float32 numpy array."""
    import numpy as np

    result = subprocess.run(
        [
            "ffmpeg", "-v", "error", "-i", str(audio_file),
            "-ac", "1", "-ar", str(sample_rate), "-f", "f32le", "-",
        ],
        capture_output=True,
    )
    if result.returncode != 0:
        raise RuntimeError(
            f"ffmpeg could not decode {Path(audio_file).name}: "
            f"{result.stderr.decode(errors='replace').strip()}"
        )
    return np.frombuffer(result.stdout, dtype=np.float32)


def level_curve(samples, sample_rate: int = ANALYSIS_SAMPLE_RATE,
                hop_seconds: float = LEVEL_HOP_SECONDS):
    """RMS level in dB, one value per hop."""
    import numpy as np

    hop = max(1, int(round(sample_rate * hop_seconds)))
    frames = len(samples) // hop
    if frames == 0:
        return np.zeros(0, dtype=np.float32)
    blocks = np.asarray(samples[: frames * hop], dtype=np.float32).reshape(frames, hop)
    rms = np.sqrt((blocks ** 2).mean(axis=1) + 1e-12)
    return 20.0 * np.log10(rms)


def _smooth(values, width: int):
    import numpy as np

    if width <= 1 or len(values) == 0:
        return np.asarray(values, dtype=np.float64)
    padded = np.pad(np.asarray(values, dtype=np.float64), (width // 2, width - 1 - width // 2), mode="edge")
    return np.convolve(padded, np.ones(width) / width, mode="valid")


# ---------------------------------------------------------------------------
# Tone features (one row per second)
# ---------------------------------------------------------------------------

def tone_features(samples, sample_rate: int = ANALYSIS_SAMPLE_RATE, step_seconds: float = 1.0):
    """Pitch-class profile and tone balance for each second, or each step.

    Returns (chroma, shares):
      chroma  (steps, 12)  which notes are sounding, normalised to sum to 1
      shares  (steps, 5)   how the energy is spread from bass to treble

    Chroma tells songs in different keys apart. Shares tell textures apart
    (full band against a guitar on its own, for example).
    """
    import numpy as np

    frame = 2048
    hop = 1024
    count = (len(samples) - frame) // hop
    steps = int(len(samples) / sample_rate / step_seconds)
    if count <= 0 or steps <= 0:
        return np.zeros((0, 12)), np.zeros((0, 5))

    freqs = np.fft.rfftfreq(frame, 1.0 / sample_rate)
    window = np.hanning(frame).astype(np.float32)
    pitch_class = np.round(12 * np.log2(np.maximum(freqs, 1.0) / 440.0) + 69).astype(int) % 12
    tonal_range = (freqs > 80) & (freqs < 2000)
    chroma_masks = [tonal_range & (pitch_class == k) for k in range(12)]
    edges = np.geomspace(60, 5000, 6)
    share_masks = [(freqs >= lo) & (freqs < hi) for lo, hi in zip(edges[:-1], edges[1:])]

    chroma = np.zeros((count, 12), dtype=np.float64)
    shares = np.zeros((count, 5), dtype=np.float64)
    block = 2000
    for start in range(0, count, block):
        stop = min(count, start + block)
        index = np.arange(start, stop)[:, None] * hop + np.arange(frame)[None, :]
        power = np.abs(np.fft.rfft(samples[index] * window, axis=1)) ** 2
        for k, mask in enumerate(chroma_masks):
            chroma[start:stop, k] = power[:, mask].sum(axis=1)
        for k, mask in enumerate(share_masks):
            shares[start:stop, k] = power[:, mask].sum(axis=1)

    frame_step = (np.arange(count) * hop / sample_rate / step_seconds).astype(int)
    keep = frame_step < steps

    def per_step(values):
        out = np.zeros((steps, values.shape[1]))
        np.add.at(out, frame_step[keep], values[keep])
        return out / (out.sum(axis=1, keepdims=True) + 1e-12)

    return per_step(chroma), per_step(shares)


# ---------------------------------------------------------------------------
# Beat
# ---------------------------------------------------------------------------

def beat_strength(samples, sample_rate: int = ANALYSIS_SAMPLE_RATE, window_seconds: float = 8.0):
    """How clear a steady beat is, one value (0..1) per second.

    Note onsets are found from sudden rises in the spectrum. For each second,
    the onsets in the surrounding ``window_seconds`` are compared with
    themselves shifted by every beat length from 60 to 200 beats per minute.
    A band playing in time repeats strongly at its beat length; free playing,
    feedback, talk and applause do not.
    """
    import numpy as np

    frame = 1024
    hop = 256
    count = (len(samples) - frame) // hop
    seconds = int(len(samples) / sample_rate)
    if count <= 0 or seconds <= 0:
        return np.zeros(0)
    window = np.hanning(frame).astype(np.float32)
    onsets = np.zeros(count, dtype=np.float32)
    previous = None
    block = 4000
    for start in range(0, count, block):
        stop = min(count, start + block)
        index = np.arange(start, stop)[:, None] * hop + np.arange(frame)[None, :]
        spectrum = np.log1p(50.0 * np.abs(np.fft.rfft(samples[index] * window, axis=1)))
        rise = np.diff(np.vstack([previous if previous is not None else spectrum[:1], spectrum]), axis=0)
        onsets[start:stop] = np.maximum(0.0, rise).sum(axis=1)
        previous = spectrum[-1:]

    rate = sample_rate / hop
    half = int(window_seconds / 2 * rate)
    shortest = int(0.30 * rate)   # 200 beats per minute
    longest = int(1.00 * rate)    # 60 beats per minute
    strength = np.zeros(seconds)
    for second in range(seconds):
        centre = int(second * rate)
        if centre - half < 0 or centre + half > count:
            continue
        piece = onsets[centre - half:centre + half].astype(np.float64)
        piece -= piece.mean()
        repeat = np.correlate(piece, piece, "full")[len(piece) - 1:]
        if repeat[0] <= 0:
            continue
        strength[second] = float(repeat[shortest:longest].max() / repeat[0])
    return strength


def find_beat_starts(strength, window_seconds: int = 60, clear: float = 0.25,
                     min_rise: float = 0.4, spacing_seconds: int = 40) -> list["Break"]:
    """Find where a steady beat sets in and stays.

    Compares the share of seconds with a clear beat in the minute after each
    point with the minute before it. A song that follows free playing shows a
    large, lasting rise; a drum fill or a short break inside a song does not.
    """
    import numpy as np

    strength = np.asarray(strength, dtype=np.float64)
    n = len(strength)
    w = window_seconds
    if n < 2 * w + 1:
        return []
    total = np.concatenate(([0.0], np.cumsum((strength > clear).astype(np.float64))))
    rise = np.zeros(n)
    index = np.arange(w, n - w)
    rise[index] = (total[index + w] - total[index]) / w - (total[index] - total[index - w]) / w

    out = []
    for t in range(w, n - w):
        lo, hi = max(0, t - spacing_seconds), min(n, t + spacing_seconds + 1)
        if rise[t] >= min_rise and rise[t] == rise[lo:hi].max() and rise[t] > rise[t - 1]:
            out.append(Break(
                start=float(t), end=float(t), depth_db=0.0, quiet_seconds=0.0,
                cut=float(t), score=0.8 * min(1.0, float(rise[t])), kind="beat",
            ))
    return out


# ---------------------------------------------------------------------------
# Breaks
# ---------------------------------------------------------------------------

@dataclass
class Break:
    """A place where one song could end and the next begin.

    kind          "break"   the band drops out (deep dip in level)
                  "lull"    the level sags without really stopping
                  "change"  no drop in level, but the tone balance shifts
                  "beat"    no drop in level, but a steady beat sets in
    start / end   seconds, the whole stretch (a break is usually several dips
                  with applause, talk or tuning between them)
    cut           where the next song starts if this candidate is chosen
    music_stop    where the song before it stops (the first dip of a break).
                  None for a change: the two songs meet at the cut.
    score         0..1, how convincing it is on its own
    """

    start: float
    end: float
    depth_db: float
    quiet_seconds: float
    cut: float = 0.0
    score: float = 0.0
    kind: str = "break"
    music_stop: float | None = None

    def stop(self) -> float:
        """Where the song before this candidate ends."""
        return self.cut if self.music_stop is None else min(self.music_stop, self.cut)


def _dips(smoothed, reference: float, drop_db: float, hop_seconds: float,
          min_seconds: float) -> list[tuple[float, float, float]]:
    """(start, end, depth_db) for every run below reference - drop_db."""
    import numpy as np

    quiet = smoothed < (reference - drop_db)
    edges = np.diff(np.concatenate(([0], quiet.astype(np.int8), [0])))
    out = []
    for s, e in zip(np.where(edges == 1)[0], np.where(edges == -1)[0]):
        if (e - s) * hop_seconds >= min_seconds:
            out.append((s * hop_seconds, e * hop_seconds, reference - float(smoothed[s:e].min())))
    return out


def _cluster(dips, island_seconds: float) -> list[list[tuple[float, float, float]]]:
    clusters: list[list[tuple[float, float, float]]] = []
    for dip in dips:
        if clusters and dip[0] - clusters[-1][-1][1] < island_seconds:
            clusters[-1].append(dip)
        else:
            clusters.append([dip])
    return clusters


def find_breaks(
    level_db,
    hop_seconds: float = LEVEL_HOP_SECONDS,
    drop_db: float = 10.0,
    lull_drop_db: float = 5.0,
    min_quiet_seconds: float = 2.0,
    island_seconds: float = 15.0,
    preroll_seconds: float = 4.5,
    reset_margin_db: float = 3.0,
    flourish_seconds: float = 5.0,
    flourish_margin_db: float = 3.0,
    smooth_seconds: float = 0.5,
) -> list[Break]:
    """Find breaks and lulls in the level curve.

    A dip is any stretch at least ``drop_db`` quieter than the median level of
    the whole recording. Dips with less than ``island_seconds`` of sound
    between them are one break: nothing that short is a song, so it is
    applause, talk, tuning or a count-in.

    Inside a break, the cut goes at the deepest dip, which is where the stage
    actually falls quiet before the next song. If several dips are within
    ``reset_margin_db`` of the deepest, the last of them is used. The next
    song starts ``preroll_seconds`` before that dip ends, so a count-in or
    pickup is not clipped, but never before the break itself starts. The
    song before it stops where the break's first dip begins.

    One exception: if the band comes back at full volume for at least
    ``flourish_seconds`` and then stops again, that was the end of the song
    before, so only the dips after it are considered.

    Lulls use the gentler ``lull_drop_db`` threshold and are only reported
    where no break was found; they score half as much.
    """
    import numpy as np

    level = np.asarray(level_db, dtype=np.float64)
    if len(level) == 0:
        return []
    smoothed = _smooth(level, max(1, int(round(smooth_seconds / hop_seconds))))
    reference = float(np.median(smoothed))

    def build(clusters, kind: str, scale: float) -> list[Break]:
        out = []
        for dips in clusters:
            quiet_seconds = sum(e - s for s, e, _ in dips)
            if quiet_seconds < min_quiet_seconds:
                continue
            # A burst of full-volume playing shorter than a song, with a dip
            # on each side, is the last flourish of the song that is ending.
            # Only dips after the last such burst can start the next song.
            live = dips
            floor = dips[0][0]
            for i in range(len(dips) - 1):
                a = int(round(dips[i][1] / hop_seconds))
                b = int(round(dips[i + 1][0] / hop_seconds))
                if (b - a) * hop_seconds >= flourish_seconds and \
                        float(smoothed[a:b].mean()) >= reference - flourish_margin_db:
                    live = dips[i + 1:]
                    floor = dips[i][1]
            deepest = max(d for _, _, d in live)
            reset = [dip for dip in live if dip[2] >= deepest - reset_margin_db][-1]
            brk = Break(
                start=dips[0][0],
                end=dips[-1][1],
                depth_db=deepest,
                quiet_seconds=quiet_seconds,
                cut=max(floor, reset[1] - preroll_seconds),
                kind=kind,
                music_stop=dips[0][0],
            )
            brk.score = scale * break_score(brk)
            out.append(brk)
        return out

    breaks = build(_cluster(_dips(smoothed, reference, drop_db, hop_seconds, 0.5), island_seconds), "break", 1.0)
    lulls = build(_cluster(_dips(smoothed, reference, lull_drop_db, hop_seconds, 0.5), 3.0), "lull", 0.5)
    lulls = [l for l in lulls if not any(b.start - 1.0 <= l.end and l.start <= b.end + 1.0 for b in breaks)]
    return sorted(breaks + lulls, key=lambda b: b.cut)


def break_score(brk: Break) -> float:
    """0..1: longer and deeper breaks are more likely to separate two songs."""
    length = min(1.0, brk.quiet_seconds / 6.0)
    depth = min(1.0, brk.depth_db / 25.0)
    return 0.5 * length + 0.5 * depth


def find_changes(shares, window_seconds: int = 6, spacing_seconds: int = 15,
                 min_change: float = 0.35) -> list[Break]:
    """Find places where the tone balance shifts with no drop in level.

    This is what a song running straight into the next one looks like: the
    band never stops, but the sound before and after is different.
    """
    import numpy as np

    n = len(shares)
    w = window_seconds
    if n < 2 * w + 1:
        return []
    cumulative = np.cumsum(np.vstack([np.zeros((1, shares.shape[1])), shares]), axis=0)
    index = np.arange(w, n - w)
    before = (cumulative[index] - cumulative[index - w]) / w
    after = (cumulative[index + w] - cumulative[index]) / w
    change = np.zeros(n)
    change[index] = np.abs(before - after).sum(axis=1)

    out = []
    for t in range(w, n - w):
        lo, hi = max(0, t - spacing_seconds), min(n, t + spacing_seconds + 1)
        if change[t] >= min_change and change[t] == change[lo:hi].max():
            out.append(Break(
                start=float(t), end=float(t), depth_db=0.0, quiet_seconds=0.0,
                cut=float(t), score=0.4 * min(1.0, change[t] / 1.0), kind="change",
            ))
    return out


# ---------------------------------------------------------------------------
# Transcript anchors
# ---------------------------------------------------------------------------

@dataclass
class Anchor:
    """Evidence that song ``song_index`` (0-based) is playing at ``time``."""

    song_index: int
    time: float
    weight: float
    text: str = ""


_STOPWORDS = {
    "a", "an", "the", "of", "to", "in", "on", "and", "my", "me", "i", "you",
    "from", "for", "it", "is", "at", "hey", "oh", "yeah", "baby",
}
_WORD_RE = re.compile(r"[a-z0-9]+")
_EQUIVALENT = {"chile": "child", "coming": "comin", "comin": "comin", "foxey": "foxy"}


def _tokens(text: str) -> list[str]:
    text = re.sub(r"\([^)]*\)", " ", text.lower()).replace("'", "")
    return [_EQUIVALENT.get(tok, tok) for tok in _WORD_RE.findall(text)]


def transcript_words(transcript: dict) -> list[tuple[float, str]]:
    """Flatten a Whisper JSON transcript into (time, token) pairs.

    Uses word timestamps when present, otherwise spreads each segment's words
    evenly across the segment.
    """
    words: list[tuple[float, str]] = []
    for segment in transcript.get("segments", []):
        seg_words = segment.get("words") or []
        if seg_words:
            for word in seg_words:
                for tok in _tokens(str(word.get("word", ""))):
                    words.append((float(word.get("start", segment.get("start", 0.0))), tok))
            continue
        toks = _tokens(str(segment.get("text", "")))
        start = float(segment.get("start", 0.0))
        end = float(segment.get("end", start))
        for i, tok in enumerate(toks):
            words.append((start + (end - start) * i / max(1, len(toks)), tok))
    words.sort(key=lambda item: item[0])
    return words


HINT_WEIGHT = 0.7


def _phrase_hits(words: list[tuple[float, str]], phrase: list[str], max_word_gap_seconds: float) -> list[float]:
    """Start times of every place ``phrase`` occurs, in order, in ``words``."""
    hits = []
    n = len(phrase)
    i = 0
    while i < len(words):
        if words[i][1] == phrase[0]:
            matched = 1
            last_time = words[i][0]
            while (
                matched < n
                and i + matched < len(words)
                and words[i + matched][1] == phrase[matched]
                and words[i + matched][0] - last_time <= max_word_gap_seconds
            ):
                last_time = words[i + matched][0]
                matched += 1
            if matched == n:
                hits.append(words[i][0])
                i += matched
                continue
        i += 1
    return hits


def find_anchors(titles: list[str], transcript: dict, hints: list[list[str]] | None = None,
                 max_word_gap_seconds: float = 4.0) -> list[Anchor]:
    """Find places in the transcript where a song is identified.

    Two things count:
      * the full title, in order ("room full of mirrors"). Titles of a single
        word count only when that word is not an everyday one.
      * a hint given for that song in the setlist ("Title | hint").

    Single words taken from a longer title do not count. Whisper mishears
    live vocals often enough that a stray "ahead" or "child" is as likely to
    be a mistake as a title, and one such mistake can move several songs.
    """
    words = transcript_words(transcript)
    anchors: list[Anchor] = []
    for song_index, title in enumerate(titles):
        toks = _tokens(title)
        if len(toks) >= 2 or (len(toks) == 1 and toks[0] not in _STOPWORDS and len(toks[0]) > 3):
            for time in _phrase_hits(words, toks, max_word_gap_seconds):
                anchors.append(Anchor(song_index, time, 1.0, " ".join(toks)))
        for hint in (hints[song_index] if hints and song_index < len(hints) else []):
            phrase = _tokens(hint)
            if not phrase:
                continue
            for time in _phrase_hits(words, phrase, max_word_gap_seconds):
                anchors.append(Anchor(song_index, time, HINT_WEIGHT, " ".join(phrase)))
    anchors.sort(key=lambda a: a.time)
    return anchors


def load_transcript(transcript_file: Path) -> dict:
    data = json.loads(Path(transcript_file).read_text(encoding="utf-8"))
    if isinstance(data, list):  # a bare list of segments
        data = {"segments": data}
    return data


# ---------------------------------------------------------------------------
# Selection
# ---------------------------------------------------------------------------

@dataclass
class SetlistSplit:
    """The result: a start and an end for every setlist entry.

    ``titles`` includes skip entries; ``segments()`` leaves them out.
    ``checks[i]`` lists reasons to listen to entry i's boundaries by ear.
    """

    titles: list[str]
    starts: list[float]
    ends: list[float] = field(default_factory=list)
    checks: list[list[str]] = field(default_factory=list)
    candidates: list[Break] = field(default_factory=list)
    anchors: list[Anchor] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    end: float | None = None       # end of the last entry (kept for callers that only need this)
    unassigned: list[tuple[float, float]] = field(default_factory=list)  # playing that is in no entry

    def __post_init__(self):
        if not self.ends:
            last = self.end if self.end is not None else (self.starts[-1] if self.starts else 0.0)
            self.ends = list(self.starts[1:]) + [last]
        if self.end is None:
            self.end = self.ends[-1]
        if not self.checks:
            self.checks = [[] for _ in self.titles]

    def cues(self) -> list[tuple[float, str]]:
        return [(start, title) for start, title in zip(self.starts, self.titles) if not is_skip_entry(title)]

    def segments(self) -> list[tuple[float, float, str]]:
        """(start, end, title) for every real song, in order."""
        return [
            (start, end, title)
            for start, end, title in zip(self.starts, self.ends, self.titles)
            if not is_skip_entry(title)
        ]


class _Sameness:
    """How unlike itself a stretch of music is (sum of squared deviations of
    the per-second chroma from the stretch's own average). A stretch that is
    all one song scores low; a stretch that spans two songs scores high.

    Seconds flagged in ``quiet`` are left out, so applause, talk and tuning
    between songs do not count against whichever song they end up in.
    """

    def __init__(self, chroma, quiet=None):
        import numpy as np

        chroma = np.asarray(chroma, dtype=np.float64)
        keep = np.ones(len(chroma)) if quiet is None else 1.0 - np.asarray(quiet, dtype=np.float64)[: len(chroma)]
        if len(keep) < len(chroma):
            keep = np.concatenate([keep, np.ones(len(chroma) - len(keep))])
        self._n = len(chroma)
        weighted = chroma * keep[:, None]
        self._sum = np.vstack([np.zeros((1, chroma.shape[1])), np.cumsum(weighted, axis=0)])
        self._sq = np.concatenate(([0.0], np.cumsum((weighted ** 2).sum(axis=1))))
        self._count = np.concatenate(([0.0], np.cumsum(keep)))

    def cost(self, start: float, end: float) -> float:
        a = max(0, min(self._n, int(round(start))))
        b = max(0, min(self._n, int(round(end))))
        count = self._count[b] - self._count[a]
        if count < 2:
            return 0.0
        total = self._sum[b] - self._sum[a]
        return float((self._sq[b] - self._sq[a]) - (total ** 2).sum() / count)


def quiet_seconds_mask(level_db, hop_seconds: float = LEVEL_HOP_SECONDS, drop_db: float = 10.0):
    """One flag per second: True where the level is in a dip."""
    import numpy as np

    level = np.asarray(level_db, dtype=np.float64)
    per_second = max(1, int(round(1.0 / hop_seconds)))
    seconds = len(level) // per_second
    if seconds == 0:
        return np.zeros(0, dtype=bool)
    mean = level[: seconds * per_second].reshape(seconds, per_second).mean(axis=1)
    return mean < (float(np.median(level)) - drop_db)


def announce_anchors(anchors: list[Anchor], candidates: list[Break]) -> list[Anchor]:
    """A title spoken during a break is an announcement of the next song.

    Move such anchors to just after that break's cut, so they count for the
    song that starts there and not for the one that has just ended.
    """
    moved = []
    for anchor in anchors:
        time = anchor.time
        for cand in candidates:
            if cand.kind == "break" and cand.start - 1.0 <= anchor.time <= cand.end + 1.0:
                time = max(time, cand.cut + 0.1)
                break
        moved.append(Anchor(anchor.song_index, time, anchor.weight, anchor.text))
    return moved


def choose_boundaries(
    candidates: list[Break],
    anchors: list[Anchor],
    song_count: int,
    first_start: float,
    end_time: float,
    chroma=None,
    quiet=None,
    min_song_seconds: float = 60.0,
    anchor_weight: float = 1.0,
    sameness_weight: float = 0.3,
    min_lengths: list[float] | None = None,
    return_candidates: bool = False,
):
    """Pick ``song_count - 1`` cuts, in order, from ``candidates``.

    Maximises
        sum of the chosen candidates' scores
      + anchor_weight   * weight of anchors that land inside their own song
      - sameness_weight * how unlike itself each resulting song is

    Returns the chosen cut times (or the chosen candidates themselves with
    ``return_candidates``), or None if there are not enough candidates to give
    every entry its minimum length: ``min_lengths[i]`` if given, otherwise
    ``min_song_seconds``.
    """
    needed = song_count - 1
    if needed <= 0:
        return []
    shortest = list(min_lengths) if min_lengths else [min_song_seconds] * song_count
    cands = sorted(
        (c for c in candidates if first_start + shortest[0] <= c.cut <= end_time - shortest[-1]),
        key=lambda c: c.cut,
    )
    if len(cands) < needed:
        return None

    per_song: list[list[Anchor]] = [[] for _ in range(song_count)]
    for anchor in anchors:
        if 0 <= anchor.song_index < song_count:
            per_song[anchor.song_index].append(anchor)
    sameness = _Sameness(chroma, quiet) if chroma is not None and len(chroma) else None

    def song_value(song: int, lo: float, hi: float) -> float:
        value = anchor_weight * sum(a.weight for a in per_song[song] if lo <= a.time < hi)
        if sameness is not None:
            value -= sameness_weight * sameness.cost(lo, hi)
        return value

    NEG = float("-inf")
    count = len(cands)
    best = [[NEG] * count for _ in range(needed)]
    back = [[-1] * count for _ in range(needed)]

    for c in range(count):
        best[0][c] = cands[c].score + song_value(0, first_start, cands[c].cut)

    for j in range(1, needed):
        for c in range(j, count):
            for prev in range(j - 1, c):
                if best[j - 1][prev] == NEG:
                    continue
                if cands[c].cut - cands[prev].cut < shortest[j]:
                    continue
                value = best[j - 1][prev] + cands[c].score + song_value(j, cands[prev].cut, cands[c].cut)
                if value > best[j][c]:
                    best[j][c] = value
                    back[j][c] = prev

    final_best, final_c = NEG, -1
    for c in range(count):
        if best[needed - 1][c] == NEG:
            continue
        value = best[needed - 1][c] + song_value(song_count - 1, cands[c].cut, end_time)
        if value > final_best:
            final_best, final_c = value, c
    if final_c < 0:
        return None

    chosen = []
    c = final_c
    for j in range(needed - 1, -1, -1):
        chosen.append(cands[c])
        c = back[j][c]
    chosen.reverse()
    return chosen if return_candidates else [cand.cut for cand in chosen]


def show_limits(level_db, duration: float, hop_seconds: float = LEVEL_HOP_SECONDS,
                drop_db: float = 10.0, edge_seconds: float = 120.0) -> tuple[float, float]:
    """Where the first song starts and the last song ends.

    Start: if the recording opens quiet (pre-show wait, an announcement), the
    first song starts when that opening quiet ends.
    End: the last song ends where the longest quiet stretch in the closing
    ``edge_seconds`` begins (the applause after the final note).
    """
    import numpy as np

    level = np.asarray(level_db, dtype=np.float64)
    if len(level) == 0:
        return 0.0, duration
    smoothed = _smooth(level, max(1, int(round(0.5 / hop_seconds))))
    reference = float(np.median(smoothed))
    dips = _dips(smoothed, reference, drop_db, hop_seconds, 0.5)

    first_start = 0.0
    opening = [dip for dip in _cluster(dips, 3.0)[:1] if dip[0][0] <= 5.0]
    if opening and opening[0][-1][1] < edge_seconds:
        first_start = opening[0][-1][1]

    end_time = duration
    closing = [dip for dip in dips if dip[0] >= duration - edge_seconds]
    if closing:
        longest = max(closing, key=lambda dip: dip[1] - dip[0])
        if longest[1] - longest[0] >= 3.0:
            end_time = longest[0]
    return first_start, end_time


# Whether a detected feedback tail moves a song's end (True) or only marks it
# CHECK with the suggested time (False). On by default since 2026-12-27 (Owen's
# decision, #48). The detector's thresholds are fitted to one show
# (NOTES-gapless.md, attempt 8), so it can cut an ending short on another: every
# end it moves is marked CHECK with the time it had before, and
# --no-trust-feedback turns it off for one run.
TRUST_FEEDBACK = True


def detectors(audio_file: Path, trust_feedback: bool = TRUST_FEEDBACK) -> dict:
    """The detectors split_from_features() uses on a recording, as its keyword
    arguments. The command and scripts/eval_gothenburg.py both choose them here,
    so the published score is for what people run (#48)."""
    return {"percussion": audio_percussion(audio_file), "feedback": audio_feedback(audio_file),
            "trust_feedback": trust_feedback}


def detect_setlist_boundaries(
    audio_file: Path,
    titles: list[str],
    transcript: dict | None = None,
    min_song_seconds: float = 60.0,
    hints: list[list[str]] | None = None,
    trust_feedback: bool = TRUST_FEEDBACK,
) -> SetlistSplit:
    """Find the start of every song in ``titles`` inside ``audio_file``.

    ``trust_feedback``: end a song where guitar feedback seems to take over,
    and mark it CHECK. Without it, the song is only marked.
    """
    if len(titles) < 1:
        raise RuntimeError("Setlist mode needs at least one song title.")

    samples = load_mono_audio(audio_file)
    duration = len(samples) / ANALYSIS_SAMPLE_RATE
    level = level_curve(samples)
    chroma, shares = tone_features(samples)
    beat = beat_strength(samples)
    split = split_from_features(titles, level, chroma, shares, duration, transcript, min_song_seconds,
                                beat=beat, hints=hints, **detectors(audio_file, trust_feedback))
    split.unassigned = unassigned_music(split, samples, level)  # only tells; moves nothing
    return split


SKIP_MIN_SECONDS = 20.0
LULL_MERGE_SECONDS = 8.0


def refine_song_end(level_db, stop: float, hop_seconds: float = LEVEL_HOP_SECONDS,
                    soft_drop_db: float = 5.0, bridge_seconds: float = 1.0,
                    max_back_seconds: float = 20.0, smooth_seconds: float = 0.5) -> float:
    """Move a song's end back from where the stage falls quiet to where the
    band actually stopped.

    A break's first deep dip is often a few seconds after the last note: the
    band stops, the level falls part of the way (applause, a fading chord)
    and only then drops into the break. Walk back from ``stop`` while the
    level stays ``soft_drop_db`` below the recording's median, bridging
    louder blips up to ``bridge_seconds`` long, at most ``max_back_seconds``.
    """
    import numpy as np

    level = np.asarray(level_db, dtype=np.float64)
    if len(level) == 0:
        return stop
    smoothed = _smooth(level, max(1, int(round(smooth_seconds / hop_seconds))))
    soft = float(np.median(smoothed)) - soft_drop_db
    i = min(len(smoothed) - 1, int(round(stop / hop_seconds)))
    floor = max(0, i - int(round(max_back_seconds / hop_seconds)))
    bridge = int(round(bridge_seconds / hop_seconds))
    earliest = i
    loud_run = 0
    j = i - 1
    while j >= floor:
        if smoothed[j] < soft:
            earliest = j
            loud_run = 0
        else:
            loud_run += 1
            if loud_run > bridge:
                break
        j -= 1
    return earliest * hop_seconds


def _median_filter(values, size: int, axis: int):
    """Median over ``size`` neighbours along ``axis`` (numpy only, in chunks)."""
    import numpy as np
    from numpy.lib.stride_tricks import sliding_window_view

    half = size // 2
    out = np.empty_like(values)
    if axis == 1:
        padded = np.pad(values, ((0, 0), (half, half)), mode="edge")
        for i in range(0, values.shape[0], 64):
            out[i:i + 64] = np.median(sliding_window_view(padded[i:i + 64], size, axis=1), axis=-1)
    else:
        padded = np.pad(values, ((half, half), (0, 0)), mode="edge")
        for j in range(0, values.shape[1], 128):
            out[:, j:j + 128] = np.median(sliding_window_view(padded[:, j:j + 128], size, axis=0), axis=-1)
    return out


def percussive_level(samples, sample_rate: int = ANALYSIS_SAMPLE_RATE, size: int = 17,
                     with_balance: bool = False):
    """Per-second level (dB) of the percussive part of the sound: drums and
    other short hits, with sustained tones (held chords, feedback) removed.
    With ``with_balance``, also return percussive minus sustained level (dB):
    it falls when feedback or a held chord takes over from the band.

    Harmonic/percussive separation by median filtering: a sustained tone is a
    horizontal line in the spectrogram, a hit is a vertical one.
    """
    import numpy as np

    frame, hop = 1024, 256
    count = (len(samples) - frame) // hop
    seconds = int(len(samples) / sample_rate)
    if count <= 0 or seconds <= 0:
        return np.zeros(0)
    index = np.arange(count)[:, None] * hop + np.arange(frame)[None, :]
    window = np.hanning(frame).astype(np.float32)
    spectrum = np.abs(np.fft.rfft(samples[index] * window, axis=1)).T.astype(np.float32)
    harmonic = _median_filter(spectrum, size, axis=1)
    percussive = _median_filter(spectrum, size, axis=0)
    mask = percussive ** 2 / (harmonic ** 2 + percussive ** 2 + 1e-12)
    energy = (mask * spectrum ** 2).sum(axis=0)
    tonal = ((1.0 - mask) * spectrum ** 2).sum(axis=0)
    second = (np.arange(count) * hop / sample_rate).astype(int)
    keep = second < seconds
    frames = np.maximum(np.bincount(second[keep], minlength=seconds), 1)
    perc = 10.0 * np.log10(np.bincount(second[keep], weights=energy[keep], minlength=seconds) / frames + 1e-9)
    if not with_balance:
        return perc
    harm = 10.0 * np.log10(np.bincount(second[keep], weights=tonal[keep], minlength=seconds) / frames + 1e-9)
    return perc, perc - harm


def audio_percussion(audio_file: Path, sample_rate: int = ANALYSIS_SAMPLE_RATE):
    """A function (start, end) -> per-second percussive level for that clip of
    ``audio_file``. Only short clips are decoded, so it is cheap to call at a
    few boundaries."""
    import numpy as np

    def clip(start: float, end: float):
        start = max(0.0, float(start))
        result = subprocess.run(
            ["ffmpeg", "-v", "error", "-ss", f"{start:.3f}", "-t", f"{max(0.0, end - start):.3f}",
             "-i", str(audio_file), "-ac", "1", "-ar", str(sample_rate), "-f", "f32le", "-"],
            capture_output=True,
        )
        if result.returncode != 0:
            return np.zeros(0), np.zeros(0)
        return percussive_level(np.frombuffer(result.stdout, dtype=np.float32), sample_rate, with_balance=True)

    return clip


def _drum_step(perc, origin: float, lo: float, hi: float, rising: bool,
               window_seconds: int = 5, min_step_db: float = 5.0) -> float | None:
    """The second in [lo, hi] where the percussive level steps up (``rising``)
    or down the most, comparing ``window_seconds`` either side. ``perc[0]`` is
    at time ``origin``. None if no step reaches ``min_step_db``."""
    import numpy as np

    w = window_seconds
    best_t, best_step = None, min_step_db
    for t in range(int(np.ceil(lo)), int(np.floor(hi)) + 1):
        i = t - int(origin)
        if i - w < 0 or i + w > len(perc):
            continue
        step = float(perc[i:i + w].mean() - perc[i - w:i].mean())
        if not rising:
            step = -step
        if step > best_step:
            best_t, best_step = float(t), step
    return best_t


# A solo the setlist doesn't list, played into a song with no pause: nobody
# sings, and the drums are out or low for a minute or more. Chosen on
# Gothenburg, where these limits find both solos and none of the other eleven
# starts (NOTES-gapless.md, attempt 9). A song that follows a clear pause is
# only marked: at Madison, Machine Gun has its own long opening like this.
SOLO_MIN_SECONDS = 60.0       # Foxy Lady there has a 50 s intro with no drums
SOLO_MAX_SECONDS = 300.0
SOLO_MIN_STEP_DB = 4.0        # the drums come in at once...
SOLO_MIN_RISE_DB = 2.0        # ...and stay louder than they were all through the solo
SOLO_COMPARE_SECONDS = 60


def solo_before_song(perc, origin: float, start: float, latest: float,
                     window_seconds: int = 5) -> float | None:
    """Where a song really starts if ``start`` is the start of a solo played
    into it: the second in [start + SOLO_MIN_SECONDS, latest] where the
    percussive level steps up the most and stays up. None if there is none.
    ``perc[0]`` is at ``origin``. ``latest`` should be no later than the
    first sung word: a solo has none."""
    import numpy as np

    perc = np.asarray(perc, dtype=np.float64)
    first = max(0, int(np.ceil(start - origin)))
    w = window_seconds
    best_t, best_step = None, SOLO_MIN_STEP_DB
    for t in range(int(np.ceil(start + SOLO_MIN_SECONDS)), int(np.floor(latest)) + 1):
        i = t - int(origin)
        if i - w < first or i + SOLO_COMPARE_SECONDS > len(perc):
            continue
        step = float(perc[i:i + w].mean() - perc[i - w:i].mean())
        rise = float(np.median(perc[i:i + SOLO_COMPARE_SECONDS]) - np.median(perc[first:i]))
        if step >= best_step and rise >= SOLO_MIN_RISE_DB:
            best_t, best_step = float(t), step
    return best_t


FEEDBACK_STEP_SECONDS = 0.25
FEEDBACK_MIN_PROMINENCE_DB = 20.0
FEEDBACK_MIN_HOLD_SECONDS = 2.0
FEEDBACK_MAX_DECAY_DB_PER_SECOND = 1.5
FEEDBACK_PITCH_TOLERANCE = 0.03


def peak_track(samples, sample_rate: int = ANALYSIS_SAMPLE_RATE, step_seconds: float = FEEDBACK_STEP_SECONDS,
               frame: int = 4096, fmin: float = 100.0, fmax: float = 4000.0):
    """Every ``step_seconds``: the strongest spectral peak between ``fmin`` and
    ``fmax`` (Hz), how far it stands above the median of its own third-octave
    neighbourhood (dB: high for one narrow tone, low for noise or a spread
    chord), and its level (dB). Returns three arrays. Frames are centred, so
    row k is at time (k * step + frame / 2) / rate. numpy only, one frame at a time.
    """
    import numpy as np

    hop = max(1, int(round(step_seconds * sample_rate)))
    count = max(0, (len(samples) - frame) // hop + 1)
    freqs = np.fft.rfftfreq(frame, 1.0 / sample_rate)
    lo, hi = int(np.searchsorted(freqs, fmin)), int(np.searchsorted(freqs, fmax))
    window = np.hanning(frame).astype(np.float32)
    peak_hz = np.zeros(count)
    prominence = np.zeros(count)
    peak_db = np.zeros(count)
    for k in range(count):
        power = np.abs(np.fft.rfft(samples[k * hop:k * hop + frame] * window)) ** 2
        band = power[lo:hi]
        j = int(np.argmax(band))
        width = max(3, int((lo + j) * 0.12))
        near = band[max(0, j - width):j + width + 1]
        peak_hz[k] = freqs[lo + j]
        prominence[k] = 10.0 * np.log10(band[j] / (float(np.median(near)) + 1e-12) + 1e-12)
        peak_db[k] = 10.0 * np.log10(band[j] + 1e-12)
    return peak_hz, prominence, peak_db


def feedback_runs(peak_hz, prominence, peak_db, step_seconds: float = FEEDBACK_STEP_SECONDS,
                  min_prominence_db: float = FEEDBACK_MIN_PROMINENCE_DB,
                  min_hold_seconds: float = FEEDBACK_MIN_HOLD_SECONDS,
                  max_decay_db_per_second: float = FEEDBACK_MAX_DECAY_DB_PER_SECOND,
                  tolerance: float = FEEDBACK_PITCH_TOLERANCE) -> list[tuple[int, int]]:
    """Runs of frames [first, last] that look like guitar feedback: one narrow
    peak (``min_prominence_db`` above its neighbourhood) held at one pitch
    (within ``tolerance`` of the run's first frame) for at least
    ``min_hold_seconds``, whose level falls no faster than
    ``max_decay_db_per_second``. A final chord fails on both counts: its
    energy is spread over several notes, and it fades.
    """
    import numpy as np

    runs = []
    n = len(peak_hz)
    k = 0
    while k < n:
        if prominence[k] < min_prominence_db:
            k += 1
            continue
        first, pitch = k, peak_hz[k]
        while k + 1 < n and prominence[k + 1] >= min_prominence_db and abs(peak_hz[k + 1] - pitch) <= tolerance * pitch:
            k += 1
        last = k
        k += 1
        if (last - first) * step_seconds < min_hold_seconds:
            continue
        t = np.arange(first, last + 1) * step_seconds
        slope = float(np.polyfit(t, peak_db[first:last + 1], 1)[0])
        if slope >= -max_decay_db_per_second:
            runs.append((first, last))
    return runs


def feedback_tail_start(samples, end_offset: float, sample_rate: int = ANALYSIS_SAMPLE_RATE,
                        reach_seconds: float = 1.5, **kwargs) -> float | None:
    """Where a feedback tail running up to ``end_offset`` (seconds into
    ``samples``) begins, in seconds into ``samples``; None if the sound just
    before ``end_offset`` isn't feedback. A run counts if it ends within
    ``reach_seconds`` of ``end_offset``."""
    step = kwargs.get("step_seconds", FEEDBACK_STEP_SECONDS)
    frame = 4096
    peak_hz, prominence, peak_db = peak_track(samples, sample_rate, step_seconds=step, frame=frame)
    centre = frame / 2 / sample_rate
    best = None
    for first, last in feedback_runs(peak_hz, prominence, peak_db, step_seconds=step, **{k: v for k, v in kwargs.items() if k != "step_seconds"}):
        end_t = last * step + centre
        if abs(end_t - end_offset) <= reach_seconds or (first * step + centre < end_offset < end_t):
            start_t = first * step + centre
            if start_t < end_offset and (best is None or start_t < best):
                best = start_t
    return best


TAKEOVER_MIN_FALL_DB = 4.5
TAKEOVER_MIN_NOTE_SHARE = 0.70


def top_note_share(samples, sample_rate: int = ANALYSIS_SAMPLE_RATE, frame: int = 4096,
                   fmin: float = 100.0, fmax: float = 2500.0):
    """Per second, the share of the sound (100 Hz to 2.5 kHz, octaves and
    harmonics folded onto the twelve notes) in its strongest note. Near 1 when
    one pitch rings on its own, as feedback does; lower for chords and a
    band playing. numpy only, one frame at a time."""
    import numpy as np

    hop = frame // 4
    seconds = int(len(samples) / sample_rate)
    if seconds <= 0 or len(samples) < frame:
        return np.zeros(0)
    freqs = np.fft.rfftfreq(frame, 1.0 / sample_rate)
    keep = (freqs >= fmin) & (freqs < fmax)
    note = (np.round(12 * np.log2(freqs[keep] / 440.0)) % 12).astype(int)
    window = np.hanning(frame).astype(np.float32)
    chroma = np.zeros((seconds, 12))
    for k in range((len(samples) - frame) // hop + 1):
        sec = int((k * hop + frame / 2) / sample_rate)
        if sec >= seconds:
            break
        power = np.abs(np.fft.rfft(samples[k * hop:k * hop + frame] * window))[keep] ** 2
        chroma[sec] += np.bincount(note, weights=power, minlength=12)
    total = chroma.sum(axis=1)
    return np.where(total > 0, chroma.max(axis=1) / np.maximum(total, 1e-12), 0.0)


def feedback_takeover(balance, share, origin: float, lo: float, hi: float, window_seconds: int = 5,
                      min_fall_db: float = TAKEOVER_MIN_FALL_DB,
                      min_share: float = TAKEOVER_MIN_NOTE_SHARE) -> float | None:
    """The second in [lo, hi] where sustained sound takes over from the band
    and one note rings on: the percussive-to-sustained balance falls the most
    (at least ``min_fall_db``, ``window_seconds`` either side) and, over the
    ``window_seconds`` after, one note holds at least ``min_share`` of the
    sound. A band's last held notes or a final chord spread over several notes,
    so they don't count. ``balance[0]`` and ``share[0]`` are at ``origin``."""
    import numpy as np

    w = window_seconds
    best_t, best_fall = None, min_fall_db
    for t in range(int(np.ceil(lo)), int(np.floor(hi)) + 1):
        i = t - int(origin)
        if i - w < 0 or i + w > len(balance) or i + w > len(share):
            continue
        fall = float(balance[i - w:i].mean() - balance[i:i + w].mean())
        if fall >= best_fall and float(np.mean(share[i:i + w])) >= min_share:
            best_t, best_fall = float(t), fall
    return best_t


def audio_feedback(audio_file: Path, sample_rate: int = ANALYSIS_SAMPLE_RATE):
    """A function (start, end) -> start of a feedback tail running up to
    ``end`` (absolute seconds), or None. Decodes only the clip."""
    import numpy as np

    def tail(start: float, end: float):
        start = max(0.0, float(start))
        result = subprocess.run(
            ["ffmpeg", "-v", "error", "-ss", f"{start:.3f}", "-t", f"{max(0.0, end - start + 1.0):.3f}",
             "-i", str(audio_file), "-ac", "1", "-ar", str(sample_rate), "-f", "f32le", "-"],
            capture_output=True,
        )
        if result.returncode != 0:
            return None
        samples = np.frombuffer(result.stdout, dtype=np.float32)
        t = feedback_tail_start(samples, end - start, sample_rate)
        # Feedback taking over from the band, one note ringing on: needs 6 s of context either side.
        pre = 6.0
        lead = subprocess.run(
            ["ffmpeg", "-v", "error", "-ss", f"{max(0.0, start - pre):.3f}", "-t", f"{end - start + 2 * pre:.3f}",
             "-i", str(audio_file), "-ac", "1", "-ar", str(sample_rate), "-f", "f32le", "-"],
            capture_output=True,
        )
        if lead.returncode == 0:
            wide = np.frombuffer(lead.stdout, dtype=np.float32)
            origin = max(0.0, start - pre)
            _, balance = percussive_level(wide, sample_rate, with_balance=True)
            taken = feedback_takeover(balance, top_note_share(wide, sample_rate), origin, start, end - 1.0)
            if taken is not None and (t is None or start + t > taken):
                return taken
        return None if t is None else start + t

    return tail


def merge_changes_into_lulls(changes: list[Break], breaks: list[Break],
                             reach_seconds: float = LULL_MERGE_SECONDS) -> list[Break]:
    """A tone change or beat start within ``reach_seconds`` of a lull is the
    same transition seen two ways. Drop the change and keep the lull, which
    also says where the band stopped, raising its score to the better of the
    two. Returns the changes that are left; lulls are updated in place.
    """
    kept = []
    for change in changes:
        near = [b for b in breaks
                if b.kind == "lull" and b.start - reach_seconds <= change.cut <= b.end + reach_seconds]
        if near:
            lull = min(near, key=lambda b: abs(b.cut - change.cut))
            lull.score = max(lull.score, change.score)
        else:
            kept.append(change)
    return kept


def split_from_features(titles, level, chroma, shares, duration: float,
                        transcript: dict | None = None,
                        min_song_seconds: float = 60.0,
                        beat=None, hints: list[list[str]] | None = None,
                        percussion=None, feedback=None,
                        trust_feedback: bool = TRUST_FEEDBACK) -> SetlistSplit:
    """The decision step, separated from audio decoding so it can be tested.

    ``feedback`` finds a feedback tail at a song's end. With ``trust_feedback``
    the end moves back to it; without, the end stays. Both are marked for checking.
    """
    breaks = find_breaks(level)
    unpaused = find_changes(shares) + (find_beat_starts(beat) if beat is not None else [])
    changes = [
        c for c in unpaused
        if not any(b.kind == "break" and b.start - 3.0 <= c.cut <= b.end + 3.0 for b in breaks)
    ]
    changes = merge_changes_into_lulls(changes, breaks)
    candidates = sorted(breaks + changes, key=lambda c: c.cut)
    anchors = announce_anchors(find_anchors(titles, transcript, hints), candidates) if transcript else []

    first_start, end_time = show_limits(level, duration)
    min_lengths = [SKIP_MIN_SECONDS if is_skip_entry(t) else min_song_seconds for t in titles]
    chosen = choose_boundaries(
        candidates, anchors, len(titles), first_start, end_time,
        chroma=chroma, quiet=quiet_seconds_mask(level),
        min_lengths=min_lengths, return_candidates=True,
    )
    if chosen is None:
        raise RuntimeError(
            f"Setlist mode found only {len(candidates)} possible boundaries for "
            f"{len(titles)} setlist entries. It cannot place every boundary."
        )

    starts = [first_start] + [cand.cut for cand in chosen]
    ends = [refine_song_end(level, cand.stop()) if cand.music_stop is not None else cand.stop()
            for cand in chosen] + [end_time]
    if percussion is not None:
        for i, cand in enumerate(chosen):
            # A song that follows a solo starts when the drums come in.
            if is_skip_entry(titles[i]) and cand.kind in ("change", "beat"):
                lo, hi = cand.cut - 12.0, cand.cut + 12.0
                perc, _ = percussion(lo - 6.0, hi + 6.0)
                t = _drum_step(perc, lo - 6.0, lo, hi, rising=True, min_step_db=4.0)
                if t is not None:
                    starts[i + 1] = t
                    if cand.music_stop is None:
                        ends[i] = t
            # A song ends when the drums stop, even if a chord or feedback rings on.
            if not is_skip_entry(titles[i]):
                end = ends[i]
                lo = max(starts[i] + min_lengths[i], end - 15.0)
                perc, _ = percussion(lo - 6.0, end + 7.0)
                t = _drum_step(perc, lo - 6.0, lo, end + 1.0, rising=False, min_step_db=5.0)
                if t is not None and t < end:
                    ends[i] = t
    tails: dict[int, float] = {}
    moved: dict[int, float] = {}
    if feedback is not None:
        for i in range(len(chosen)):
            # A song ends where the band stops, not where feedback left ringing dies away.
            if not is_skip_entry(titles[i]):
                lo = max(starts[i] + min_lengths[i], ends[i] - 20.0)
                t = feedback(lo, ends[i])
                if t is not None and lo <= t < ends[i]:
                    if trust_feedback:
                        moved[i] = ends[i]
                        ends[i] = t
                    else:
                        tails[i] = t
    solos: dict[int, float] = {}
    openings: dict[int, float] = {}
    if percussion is not None and transcript:
        words = [t for t, _ in transcript_words(transcript)]
        for i, title in enumerate(titles):
            # A solo the setlist lists has been cut off already.
            if is_skip_entry(title) or (i and is_skip_entry(titles[i - 1])):
                continue
            sung = min((t for t in words if t >= starts[i]), default=duration)
            latest = min(starts[i] + SOLO_MAX_SECONDS, ends[i] - min_lengths[i], sung)
            if latest < starts[i] + SOLO_MIN_SECONDS:
                continue
            origin = float(int(starts[i]))
            perc, _ = percussion(origin, min(duration, latest + SOLO_COMPARE_SECONDS + 1.0))
            t = solo_before_song(perc, origin, starts[i], latest)
            if t is None:
                continue
            if i == 0 or chosen[i - 1].kind in ("change", "beat"):
                solos[i] = starts[i]
                starts[i] = t
            else:
                openings[i] = t
    checks: list[list[str]] = [[] for _ in titles]
    reason = {
        "lull": "level only sags here, no clear pause",
        "change": "no pause here, placed where the sound changes",
        "beat": "no pause here, placed where a steady beat sets in",
    }
    for i, cand in enumerate(chosen):
        if cand.kind in reason:
            checks[i].append(f"end: {reason[cand.kind]}")
            checks[i + 1].append(f"start: {reason[cand.kind]}")
    for i, t in tails.items():
        checks[i].append(f"end: the last {ends[i] - t:.0f} s may be feedback; "
                         f"if so, the song ends at {format_time(t)}")

    for i, was in moved.items():
        checks[i].append(f"end: moved back {was - ends[i]:.0f} s to where feedback seems to start; "
                         f"if that cuts the song short, it ends at {format_time(was)}")

    for i, was in solos.items():
        checks[i].append(f"start: moved on {starts[i] - was:.0f} s to where the drums come in, after what may be a solo; "
                         f"if that cuts off the song's own opening, it starts at {format_time(was)}; "
                         "if it is a solo, add a (solo) line above the song in the setlist")
    for i, t in openings.items():
        checks[i].append(f"start: the first {t - starts[i]:.0f} s may be a solo; if so, the song starts at "
                         f"{format_time(t)}: add a (solo) line above it in the setlist")

    notes = []
    if not transcript:
        notes.append("No transcript given: song order is not checked against the words.")
        for i, title in enumerate(titles):
            if not is_skip_entry(title):
                checks[i].append(NO_TRANSCRIPT_CHECK)
    else:
        for i, title in enumerate(titles):
            if is_skip_entry(title):
                continue
            if not any(a.song_index == i and starts[i] <= a.time < ends[i] for a in anchors):
                checks[i].append("title not heard in the transcript; add a hint to the setlist to confirm it")
            # Another song's title or hint heard here: the titles may have slipped by one.
            others: dict[int, float] = {}
            for a in anchors:
                if a.song_index != i and starts[i] <= a.time < ends[i]:
                    others.setdefault(a.song_index, a.time)
            for other, time in others.items():
                checks[i].append(f"words from {titles[other]} heard here at {format_time(time)}; "
                                 "this may be the wrong song")
    return SetlistSplit(
        titles=list(titles), starts=starts, ends=ends, checks=checks,
        candidates=candidates, anchors=anchors, notes=notes, end=end_time,
    )


# ---------------------------------------------------------------------------
# Music that is in no song
# ---------------------------------------------------------------------------

# Chosen on Gothenburg's marked key and on Aarhus, where 155 s of quiet guitar
# were in no file. Applause and talk have no clear note for long, and tuning has
# one only in short bursts, so it is the length that tells playing apart.
UNASSIGNED_MIN_SECONDS = 60.0      # the shortest song setlist mode places, too
PLAYING_MIN_PROMINENCE_DB = 20.0   # one clear note, however quiet...
PLAYING_MAX_BELOW_SONGS_DB = 8.0   # ...or about as loud as the songs...
PLAYING_MAX_HISS = 0.12            # ...and not applause
PLAYING_STEP_SECONDS = 0.25
PLAYING_WINDOW_SECONDS = 15.0
PLAYING_MIN_SHARE = 0.6


def hiss(samples, sample_rate: int = ANALYSIS_SAMPLE_RATE, frame: int = 2048):
    """Per second, how evenly the sound is spread from 100 Hz to 4 kHz: near 0
    for notes, higher for applause and noise (spectral flatness)."""
    import numpy as np

    freqs = np.fft.rfftfreq(frame, 1.0 / sample_rate)
    band = (freqs > 100) & (freqs < 4000)
    window = np.hanning(frame).astype(np.float32)
    out = np.zeros(int(len(samples) / sample_rate))
    for second in range(len(out)):
        piece = samples[second * sample_rate:(second + 1) * sample_rate]
        frames = np.stack([piece[i:i + frame] for i in range(0, len(piece) - frame + 1, 512)])
        power = np.abs(np.fft.rfft(frames * window, axis=1))[:, band] ** 2 + 1e-12
        out[second] = np.mean(np.exp(np.log(power).mean(axis=1)) / power.mean(axis=1))
    return out


def playing_flags(samples, song_db: float, sample_rate: int = ANALYSIS_SAMPLE_RATE):
    """One flag per PLAYING_STEP_SECONDS: True where someone seems to be playing. ``song_db``
    is the usual level of the show, the median of its level curve. A whole band
    far quieter than that isn't recognised: it has no single clear note."""
    import numpy as np

    seconds = int(len(samples) / sample_rate)
    if seconds == 0:
        return np.zeros(0, dtype=bool)
    level = level_curve(samples, sample_rate)[:seconds * 10].reshape(seconds, 10).mean(axis=1)
    loud = (level >= song_db - PLAYING_MAX_BELOW_SONGS_DB) & (hiss(samples, sample_rate) < PLAYING_MAX_HISS)
    playing = np.repeat(loud, int(round(1 / PLAYING_STEP_SECONDS)))
    _, prominence, _ = peak_track(samples, sample_rate, step_seconds=PLAYING_STEP_SECONDS)
    count = min(len(playing), len(prominence))
    playing[:count] |= prominence[:count] >= PLAYING_MIN_PROMINENCE_DB
    return playing


def playing_runs(playing, step_seconds: float = PLAYING_STEP_SECONDS,
                 window_seconds: float = PLAYING_WINDOW_SECONDS, min_share: float = PLAYING_MIN_SHARE,
                 min_seconds: float = UNASSIGNED_MIN_SECONDS) -> list[tuple[float, float]]:
    """(start, end) in seconds of each stretch of at least ``min_seconds`` in
    which ``min_share`` of the flags around every point are set."""
    import numpy as np

    if len(playing) * step_seconds < min_seconds:
        return []
    often = _smooth(np.asarray(playing, dtype=np.float64), int(round(window_seconds / step_seconds))) >= min_share - 1e-9
    edges = np.diff(np.concatenate(([0], often.astype(np.int8), [0])))
    return [(float(s * step_seconds), float(e * step_seconds))
            for s, e in zip(np.where(edges == 1)[0], np.where(edges == -1)[0]) if (e - s) * step_seconds >= min_seconds]


def unassigned_music(split: SetlistSplit, samples, level_db,
                     sample_rate: int = ANALYSIS_SAMPLE_RATE) -> list[tuple[float, float]]:
    """(start, end) of each long stretch of playing before, between or after
    the entries of ``split``. Skip entries count as found, so not those."""
    import numpy as np

    if len(level_db) == 0:
        return []
    song_db = float(np.median(level_db))
    found = []
    for start, end in zip([0.0] + split.ends, split.starts + [len(samples) / sample_rate]):
        if end - start < UNASSIGNED_MIN_SECONDS:
            continue
        clip = samples[int(start * sample_rate):int(end * sample_rate)]
        found += [(start + a, min(end, start + b)) for a, b in playing_runs(playing_flags(clip, song_db, sample_rate))]
    return found


# ---------------------------------------------------------------------------
# Reporting
# ---------------------------------------------------------------------------

def format_time(seconds: float) -> str:
    """mm:ss.s (minutes keep counting past 59, matching boundaries.txt)."""
    seconds = max(0.0, seconds)
    return f"{int(seconds // 60)}:{seconds % 60:04.1f}"


NO_TRANSCRIPT_CHECK = "no transcript, so this may be the wrong song"


def format_boundaries(split: SetlistSplit) -> str:
    """The boundaries list, in the same layout as a hand-marked boundaries.txt.

    Check column: "ok", or "CHECK" for a boundary worth listening to. Skip
    entries are listed with "-" in place of a number and get no file. This
    text can be edited and passed back with --boundaries to re-export.
    """
    lines = ["#   Start     End       Check  Song"]
    reasons = []
    if any(NO_TRANSCRIPT_CHECK in why for why in split.checks):
        reasons.append(f"  Every song: {NO_TRANSCRIPT_CHECK}")
    number = 0
    for title, start, end, why in zip(split.titles, split.starts, split.ends, split.checks):
        if is_skip_entry(title):
            label = "-"
        else:
            number += 1
            label = str(number)
        flag = "CHECK" if why else "ok"
        lines.append(f"{label:<3} {format_time(start):<9} {format_time(end):<9} {flag:<6} {title}")
        for item in why:
            if item != NO_TRANSCRIPT_CHECK:
                reasons.append(f"  {title}: {item}")
    if reasons:
        lines.append("")
        lines.append("Listen to these:")
        lines.extend(reasons)
    if split.unassigned:
        lines += ["", "Playing that is in no song, so in no file:"]
        for start, end in split.unassigned:
            length = int(round(end - start))
            before = [t for t, e in zip(split.titles, split.ends) if e <= start + 0.5]
            after = [t for t, s in zip(split.titles, split.starts) if s >= end - 0.5]
            where = (f"between {before[-1]} and {after[0]}" if before and after
                     else f"before {after[0]}" if after else f"after {before[-1]}")
            lines.append(f"  {format_time(start)} to {format_time(end)} ({length // 60} min {length % 60} s), {where}")
        lines.append("  To keep one, add a line for it to boundaries.txt, in its place: a number, these two times and a name.")
        lines.append("  If it belongs to the song before or after it, change that song's times instead.")
    return "\n".join(lines)


_BOUNDARY_LINE_RE = re.compile(
    r"^\s*(\d+)\s+(\d+(?::\d+){1,2}(?:\.\d+)?)\s+(\d+(?::\d+){1,2}(?:\.\d+)?)\s+(.*\S)\s*$"
)
_FLAG_WORDS = {"ok", "check", "y", "n", "-", "_", "?"}


def _clock_to_seconds(text: str) -> float:
    seconds = 0.0
    for part in text.split(":"):
        seconds = seconds * 60.0 + float(part)
    return seconds


def read_boundaries_file(boundaries_file: Path) -> list[tuple[float, float, str]]:
    """Read (start, end, title) for each numbered song in a boundaries file.

    Works on the list setlist mode prints and on a hand-marked answer key:
    "<number> <start> <end> [one flag word] <title>". Lines without a number
    (headers, notes, skip entries marked "-") are ignored.
    """
    segments = []
    for line in Path(boundaries_file).read_text(encoding="utf-8").splitlines():
        match = _BOUNDARY_LINE_RE.match(line)
        if not match:
            continue
        start = _clock_to_seconds(match.group(2))
        end = _clock_to_seconds(match.group(3))
        rest = match.group(4).split(None, 1)
        if len(rest) == 2 and rest[0].lower() in _FLAG_WORDS:
            title = rest[1].strip()
        else:
            title = match.group(4).strip()
        if end > start:
            segments.append((start, end, title))
    return segments
