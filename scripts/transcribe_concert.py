#!/usr/bin/env python3
"""The same as `riffkit transcribe`, for a clone. See concert_transcript.py.

Usage:
    .venv/bin/python scripts/transcribe_concert.py AUDIO [OUTPUT.json] \
        [--model small] [--chunk-minutes 10]
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import riffkit  # noqa: E402

if __name__ == "__main__":
    sys.argv.insert(1, "transcribe")
    riffkit.main()
