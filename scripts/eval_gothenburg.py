#!/usr/bin/env python3
"""Score setlist-mode splitting of the Gothenburg 1970-09-01 show against the
hand-marked answer key (tests/fixtures/gothenburg/boundaries.txt).

Audio features are computed once and cached in data/cache/, so each run of a
variant takes seconds. The audio (data/gothenburg-1970-09-01.mp3) and the
transcript (data/fixtures/gothenburg/faster_whisper_small.json) are local only.

Usage:
  python scripts/eval_gothenburg.py                 # current setlist_split
  python scripts/eval_gothenburg.py --no-transcript # audio only
  python scripts/eval_gothenburg.py --json out.json # also write the numbers

Errors are predicted minus answer-key, in seconds: per song start and per song
end, plus mean and max of the absolute errors over all 26 boundaries.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402

import setlist_split as ss  # noqa: E402

AUDIO = ROOT / "data" / "gothenburg-1970-09-01.mp3"
SETLIST = ROOT / "tests" / "fixtures" / "gothenburg" / "setlist.txt"
KEY = ROOT / "tests" / "fixtures" / "gothenburg" / "boundaries.txt"
TRANSCRIPT = ROOT / "data" / "fixtures" / "gothenburg" / "faster_whisper_small.json"
CACHE = ROOT / "data" / "cache" / "gothenburg-features.npz"


def features():
    """level, chroma, shares, beat, duration, and the raw samples' rate-1 copy."""
    if CACHE.exists():
        f = np.load(CACHE)
        return {k: f[k] for k in f.files}
    samples = ss.load_mono_audio(AUDIO)
    out = {
        "level": ss.level_curve(samples),
        "beat": ss.beat_strength(samples),
        "duration": np.array(len(samples) / ss.ANALYSIS_SAMPLE_RATE),
    }
    out["chroma"], out["shares"] = ss.tone_features(samples)
    CACHE.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(CACHE, **out)
    return out


def score(split, key):
    segs = split.segments()
    if len(segs) != len(key):
        raise SystemExit(f"{len(segs)} songs predicted, answer key has {len(key)}")
    rows = []
    for (ps, pe, title), (ks, ke, ktitle) in zip(segs, key):
        rows.append({"song": ktitle, "start_err": ps - ks, "end_err": pe - ke,
                     "pred_start": ps, "pred_end": pe, "key_start": ks, "key_end": ke})
    errs = np.abs([r["start_err"] for r in rows] + [r["end_err"] for r in rows])
    starts = np.abs([r["start_err"] for r in rows])
    return rows, {"mean": float(errs.mean()), "max": float(errs.max()),
                  "start_mean": float(starts.mean()), "start_max": float(starts.max()),
                  "within5": int((errs <= 5.0).sum()), "count": int(len(errs))}


def report(rows, summary, label):
    print(f"\n{label}")
    print(f"{'#':>2}  {'song':<30} {'start':>9} {'err':>8}   {'end':>9} {'err':>8}")
    for i, r in enumerate(rows, 1):
        print(f"{i:>2}  {r['song'][:30]:<30} {ss.format_time(r['pred_start']):>9} {r['start_err']:>+8.1f}"
              f"   {ss.format_time(r['pred_end']):>9} {r['end_err']:>+8.1f}")
    print(f"all 26: mean {summary['mean']:.1f} s, max {summary['max']:.1f} s, "
          f"{summary['within5']}/{summary['count']} within 5 s | "
          f"starts: mean {summary['start_mean']:.1f} s, max {summary['start_max']:.1f} s")


def run(split_fn=None, transcript=True, label="current setlist_split", json_out=None):
    f = features()
    titles = ss.parse_setlist(SETLIST)
    hints = ss.parse_setlist_hints(SETLIST)
    tr = ss.load_transcript(TRANSCRIPT) if transcript and TRANSCRIPT.exists() else None
    fn = split_fn or ss.split_from_features
    kwargs = {"beat": f["beat"], "hints": hints}
    if "percussion" in fn.__code__.co_varnames:
        kwargs["percussion"] = ss.audio_percussion(AUDIO)
    if "feedback" in fn.__code__.co_varnames:
        kwargs["feedback"] = ss.audio_feedback(AUDIO)
    split = fn(titles, f["level"], f["chroma"], f["shares"], float(f["duration"]), tr, **kwargs)
    key = ss.read_boundaries_file(KEY)
    rows, summary = score(split, key)
    report(rows, summary, label)
    if json_out:
        Path(json_out).write_text(json.dumps({"label": label, "rows": rows, "summary": summary}, indent=1))
    return split, rows, summary


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-transcript", action="store_true")
    ap.add_argument("--json")
    a = ap.parse_args()
    run(transcript=not a.no_transcript, json_out=a.json,
        label="current setlist_split" + (" (no transcript)" if a.no_transcript else " (with transcript)"))
