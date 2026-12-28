#!/usr/bin/env python3
"""Split one song's vocals into lead and backing, as two WAV files to listen to.

    python3 -m venv ~/.cache/riffkit-measure/venv
    ~/.cache/riffkit-measure/venv/bin/pip install torch numpy librosa einops \\
        rotary-embedding-torch safetensors PyYAML
    ~/.cache/riffkit-measure/venv/bin/python scripts/split_backing_vocals.py "<song folder or song file>"

A trial: Riffkit itself doesn't use this, so install it apart from Riffkit, as
above. It also needs ffmpeg. The first run downloads the model (464 MB) to
~/.cache/riffkit-measure, the same one scripts/measure_backing_vocals.py uses.

Give it a song folder Riffkit made, and it splits the vocals stem there. Give it
a song file, and it splits the whole song as it is. The two files go beside what
was split; nothing else is changed, and Riffkit leaves both off the project.
How to listen: docs/evaluations/backing-vocals.md, "Listening on real songs".
"""
import argparse
import math
import os
import shutil
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]

import measure_backing_vocals as mbv  # noqa: E402
import reaper_project  # noqa: E402
import scnet_separate  # noqa: E402

# Riffkit puts a file called "lead vocals" on the Vocals track and takes the
# lyrics from it. It skips names that end in "backing vocals", in brackets too.
LEAD = "lead vocals (without backing vocals)"
BACKING = "backing vocals"
# Seconds of work for each minute of music, measured on one CPU (see the evaluation).
SPEED = (103, 196)


def find_sound(given):
    """What to split, and what the names of the two files start with."""
    given = given.expanduser().resolve()
    if given.is_file():
        return given, f"{given.stem} - "
    if not given.is_dir():
        sys.exit(f"Not found: {given}")
    vocals = reaper_project.match_stem_files(given).get("Vocals")
    if vocals is None:
        sys.exit(f"No vocals stem in {given}. Give the folder Riffkit made for the song, "
                 "the one with vocals.wav in it, or a song file.")
    return vocals, ""


def expected(seconds):
    """How long the split should take, in words."""
    low, high = (max(1, math.ceil(seconds / 60 * speed / 60)) for speed in SPEED)
    return f"{low} to {high} minutes" if high > low else f"about {low} minute{'s' if low > 1 else ''}"


def with_progress(separate, count):
    """separate, saying after each window how many are done and how long is left."""
    began, done = time.time(), 0

    def one(mix, parts):
        nonlocal done
        shares = separate(mix, parts)
        done += 1
        left = (time.time() - began) / done * (count - done)
        print(f"  {done} of {count} pieces done, about {math.ceil(left / 60)} min left", flush=True)
        return shares
    return one


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("song", type=Path, help="a song folder Riffkit made, or a song file")
    parser.add_argument("--cache", type=Path, default=Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / "riffkit-measure" / "backing-vocals")
    parser.add_argument("--threads", type=int, default=0)
    args = parser.parse_args(argv)

    sound, prefix = find_sound(args.song)
    names = [prefix + LEAD, prefix + BACKING]
    for name in names:
        # It could be a stem from somewhere else, so never write over it.
        if (sound.parent / f"{name}.wav").exists():
            sys.exit(f"{sound.parent / name}.wav is there already. Move or delete it to split the song again.")
    if not shutil.which("ffmpeg"):
        sys.exit("ffmpeg is needed, and isn't installed.")
    try:
        audio = scnet_separate.read_audio(sound)
    except RuntimeError as problem:
        sys.exit(str(problem))
    if not audio.size:
        sys.exit(f"There is no sound in {sound.name}")

    seconds = audio.shape[1] / mbv.SR
    print(f"Splitting {sound}")
    print(f"It is {int(seconds // 60)}:{int(seconds % 60):02d} long, so expect {expected(seconds)} on this computer's CPU, "
          "plus the download (464 MB) the first time.", flush=True)
    mbv.fetch(args.cache, lambda name: name.startswith("code/") or name in ("config.yaml", "model.safetensors"))
    separate = with_progress(mbv.model(args.cache, args.threads), len(mbv.windows(audio.shape[1])))
    backing, lead = mbv.split({"song": audio}, separate)["song"]
    scnet_separate.write_stems(dict(zip(names, (lead, backing))), sound.parent)
    print(f"In {sound.parent}:")
    for name in names:
        print(f"  {name}.wav")


if __name__ == "__main__":
    main()
