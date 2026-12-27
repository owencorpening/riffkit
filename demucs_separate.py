#!/usr/bin/env python3
"""
Demucs stem separation for riffkit, with the same settings as Demucs's own
command (`python -m demucs`), and the CPU as the fallback (stem_device.py).

riffkit.separate_stems() runs this as a child process:

    python demucs_separate.py -n htdemucs --out OUT song.mp3

It writes <out>/<model>/<song name>/<stem>.wav, all of them or none.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import stem_device
from scnet_separate import explain, write_all_or_none

MODELS = ("htdemucs", "htdemucs_ft", "htdemucs_6s")


def separate(audio_file: Path, out: Path, model: str, device: str = "auto", report=None) -> Path:
    import torch
    from demucs.api import LoadAudioError, Separator
    from demucs.audio import save_audio

    if not audio_file.is_file():
        raise RuntimeError(f"Song not found: {audio_file}")

    def load():
        separator = Separator(model=model, device="cpu", progress=True)
        bars = len(getattr(separator.model, "models", [1]))
        if bars > 1:
            print(f"  {model} is {bars} models, so there are {bars} progress bars", flush=True)
        return separator

    def compute(separator, device):
        separator.update_parameter(device=device)
        stems = separator.separate_audio_file(audio_file)[1]
        if not all(torch.isfinite(audio).all() for audio in stems.values()):
            raise RuntimeError("The model returned something that is not valid sound")
        return separator.samplerate, stems

    try:
        samplerate, stems = stem_device.run(device, f"Demucs {model}", load, compute, report,
                                            never_retry=(LoadAudioError,))
    except LoadAudioError as error:
        raise RuntimeError(f"Couldn't read {audio_file.name}: {' '.join(str(error).split())}") from error
    stems_dir = Path(out) / model / audio_file.stem
    write_all_or_none(stems_dir, list(stems), lambda name, path: save_audio(stems[name], str(path), samplerate))
    return stems_dir


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Demucs stem separation")
    ap.add_argument("audio", type=Path)
    ap.add_argument("-n", "--model", choices=MODELS, default="htdemucs_ft")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--device", choices=stem_device.CHOICES, default="auto")
    ap.add_argument("--report", type=Path, help="write which device was used to this JSON file")
    args = ap.parse_args(argv)
    try:
        separate(args.audio, args.out, args.model, args.device, stem_device.Report(args.report))
    except KeyboardInterrupt:
        print("Stopped. No stems were written.", file=sys.stderr)
        return 130
    except Exception as e:
        message = explain(e)
        if message is None:
            raise
        print(f"Error: {message}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
