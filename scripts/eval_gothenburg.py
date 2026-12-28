#!/usr/bin/env python3
"""Score setlist-mode splitting of a show against a hand-marked answer key.
With no options, the show is Gothenburg 1970-09-01
(tests/fixtures/gothenburg/boundaries.txt).

Scores two ways of splitting, always both, and never one under the other's name:
  DEFAULT              what the riffkit command does. Quote this one.
  --no-trust-feedback  what it does with that option: a song that seems to end
                       in feedback is only marked CHECK, its end isn't moved.
The detectors come from setlist_split.detectors(), as the command's do.

Audio features are computed once and cached in data/cache/, so each run of a
variant takes seconds. The audio (data/gothenburg-1970-09-01.mp3) and the
transcript (data/fixtures/gothenburg/faster_whisper_small.json) are local only.

Usage:
  python scripts/eval_gothenburg.py                 # both ways
  python scripts/eval_gothenburg.py --no-transcript # audio only
  python scripts/eval_gothenburg.py --titles-only   # no (solo) lines or hints
  python scripts/eval_gothenburg.py --json out.json # also write the numbers
  python scripts/eval_gothenburg.py --audio show.mp3 --setlist setlist.txt \\
      --key boundaries.txt --transcript show.json   # another show

Errors are predicted minus answer-key, in seconds: per song start and per song
end, plus mean and max of the absolute errors over all boundaries. PASS means
every one is within 5 s (docs/DONE_CRITERIA.md). A miss on a row marked "ok" is
listed on its own: nothing told the user to listen there.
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
PASS_SECONDS = 5.0


def features(audio=AUDIO, cache=CACHE):
    """level, chroma, shares, beat and duration, cached in ``cache``."""
    if cache.exists():
        f = np.load(cache)
        return {k: f[k] for k in f.files}
    samples = ss.load_mono_audio(audio)
    out = {
        "level": ss.level_curve(samples),
        "beat": ss.beat_strength(samples),
        "duration": np.array(len(samples) / ss.ANALYSIS_SAMPLE_RATE),
    }
    out["chroma"], out["shares"] = ss.tone_features(samples)
    cache.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(cache, **out)
    return out


def score(split, key):
    segs = split.segments()
    if len(segs) != len(key):
        raise SystemExit(f"{len(segs)} songs predicted, answer key has {len(key)}")
    checks = [why for title, why in zip(split.titles, split.checks) if not ss.is_skip_entry(title)]
    rows = []
    for (ps, pe, title), (ks, ke, ktitle), why in zip(segs, key, checks):
        rows.append({"song": ktitle, "start_err": ps - ks, "end_err": pe - ke, "check": bool(why),
                     "pred_start": ps, "pred_end": pe, "key_start": ks, "key_end": ke})
    errs = np.abs([r["start_err"] for r in rows] + [r["end_err"] for r in rows])
    starts = np.abs([r["start_err"] for r in rows])
    return rows, {"mean": float(errs.mean()), "max": float(errs.max()),
                  "start_mean": float(starts.mean()), "start_max": float(starts.max()),
                  "within5": int((errs <= PASS_SECONDS).sum()), "count": int(len(errs)),
                  "passed": bool((errs <= PASS_SECONDS).all()),
                  "silent_misses": [r["song"] for r in rows if not r["check"]
                                    and max(abs(r["start_err"]), abs(r["end_err"])) > PASS_SECONDS]}


def report(rows, summary, label):
    print(f"\n{label}")
    print(f"{'#':>2}  {'song':<30} {'start':>9} {'err':>8}   {'end':>9} {'err':>8}  check")
    for i, r in enumerate(rows, 1):
        print(f"{i:>2}  {r['song'][:30]:<30} {ss.format_time(r['pred_start']):>9} {r['start_err']:>+8.1f}"
              f"   {ss.format_time(r['pred_end']):>9} {r['end_err']:>+8.1f}  {'CHECK' if r['check'] else 'ok'}")
    print(f"all {summary['count']}: mean {summary['mean']:.1f} s, max {summary['max']:.1f} s, "
          f"{summary['within5']}/{summary['count']} within 5 s | "
          f"starts: mean {summary['start_mean']:.1f} s, max {summary['start_max']:.1f} s")
    print(f"{'PASS' if summary['passed'] else 'FAIL'}: every start and end within {PASS_SECONDS:.0f} s")
    print(f"missed but marked ok: {', '.join(summary['silent_misses']) or 'none'}")


def run(split_fn=None, transcript=True, label="current setlist_split",
        trust_feedback=ss.TRUST_FEEDBACK, audio=AUDIO, setlist=SETLIST, key_file=KEY,
        transcript_file=TRANSCRIPT, cache=CACHE, titles_only=False):
    f = features(audio, cache)
    titles = ss.parse_setlist(setlist)
    hints = ss.parse_setlist_hints(setlist)
    if titles_only:
        titles, hints = [t for t in titles if not ss.is_skip_entry(t)], None
    if transcript and not transcript_file.exists():
        raise SystemExit(f"Transcript not found: {transcript_file} (--no-transcript to score without one)")
    tr = ss.load_transcript(transcript_file) if transcript else None
    fn = split_fn or ss.split_from_features
    split = fn(titles, f["level"], f["chroma"], f["shares"], float(f["duration"]), tr,
               beat=f["beat"], hints=hints, **ss.detectors(audio, trust_feedback))
    key = ss.read_boundaries_file(key_file)
    rows, summary = score(split, key)
    report(rows, summary, label)
    return split, rows, summary


# Name in the JSON -> (label, trust_feedback)
WAYS = {
    "default": ("DEFAULT: the riffkit command as it runs", ss.TRUST_FEEDBACK),
    "no_trust_feedback": ("--no-trust-feedback: feedback endings marked, not moved", False),
}


def run_both(json_out=None, **show):
    """Score every way in WAYS, then list them side by side."""
    results = {}
    for name, (label, trust) in WAYS.items():
        _, rows, summary = run(label=label, trust_feedback=trust, **show)
        results[name] = {"label": label, "rows": rows, "summary": summary}
    print("\nBoth ways")
    for r in results.values():
        s = r["summary"]
        print(f"  {'PASS' if s['passed'] else 'FAIL'}  {s['within5']}/{s['count']} within {PASS_SECONDS:.0f} s, "
              f"mean {s['mean']:.1f} s, max {s['max']:.1f} s  {r['label']}")
    if json_out:
        Path(json_out).write_text(json.dumps(results, indent=1))
    return results


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-transcript", action="store_true")
    ap.add_argument("--titles-only", action="store_true",
                    help="use only the song titles in the setlist, as most people's have: no (solo) lines, no hints")
    ap.add_argument("--json")
    ap.add_argument("--audio", type=Path, help="another show; needs --setlist, --key and --transcript too")
    ap.add_argument("--setlist", type=Path)
    ap.add_argument("--key", type=Path)
    ap.add_argument("--transcript", type=Path)
    a = ap.parse_args()
    show = {}
    if a.audio or a.setlist or a.key or a.transcript:
        if not (a.audio and a.setlist and a.key and (a.transcript or a.no_transcript)):
            ap.error("another show needs --audio, --setlist, --key and --transcript (or --no-transcript)")
        show = {"audio": a.audio, "setlist": a.setlist, "key_file": a.key,
                "transcript_file": a.transcript or TRANSCRIPT,
                "cache": ROOT / "data" / "cache" / f"{a.audio.stem}-features.npz"}
        if a.audio.resolve() == AUDIO.resolve():
            show["cache"] = CACHE
    print(("Without a transcript" if a.no_transcript else "With the transcript")
          + (", song titles only" if a.titles_only else ""))
    run_both(titles_only=a.titles_only, transcript=not a.no_transcript, json_out=a.json, **show)
