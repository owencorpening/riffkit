"""
`riffkit compress`: song files that `--split-concert` or `riffkit batch` wrote as
WAV, turned into FLAC. The sound stays the same, sample for sample.

    riffkit compress ~/Music/riffkit            (only lists them)
    riffkit compress ~/Music/riffkit --apply

A WAV is deleted only after its FLAC has been decoded again and gave the same
samples. Only songs listed in a folder's segments.json count, so stems,
recordings and other WAVs are never touched.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

FORMATS = ("flac", "wav")
QUIET_SECONDS = 600.0  # a file changed more recently may still be in the making
MANIFEST = "segments.json"
_SAMPLES = {"pcm_s16le": 16, "pcm_s24le": 24}  # what FLAC holds exactly


class Problem(Exception):
    """Why one file is left as it is, in one line."""


def _run(command: list) -> str:
    try:
        result = subprocess.run([str(part) for part in command], capture_output=True, text=True,
                                encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL)
    except OSError as error:
        raise Problem(f"couldn't run {command[0]}: {error}") from None
    if result.returncode != 0:
        said = result.stderr.strip().splitlines()
        raise Problem(f"{command[0]}: {said[-1] if said else f'exit code {result.returncode}'}")
    return result.stdout


def sound_format(audio: Path) -> dict:
    """ffprobe's codec, sample rate, channels and bits of the file's sound."""
    found = json.loads(_run(["ffprobe", "-v", "error", "-select_streams", "a:0", "-show_entries",
                             "stream=codec_name,sample_rate,channels,bits_per_sample,bits_per_raw_sample",
                             "-of", "json", audio]) or "{}").get("streams")
    if not found:
        raise Problem("no sound in it")
    return found[0]


def source_bits(audio: Path) -> int:
    """24 if the recording has more than 16 bits, else 16. MP3, Opus and the
    like have no bits of their own: 16, as their WAVs had."""
    try:
        found = sound_format(audio)
    except Problem:
        return 16
    return 24 if max(int(found.get(key) or 0) for key in ("bits_per_sample", "bits_per_raw_sample")) > 16 else 16


def codec_arguments(bits: int) -> list[str]:
    """ffmpeg's options for FLAC, at the sample rate of the source."""
    depth = ["-sample_fmt", "s32", "-bits_per_raw_sample", "24"] if bits == 24 else ["-sample_fmt", "s16"]
    return ["-c:a", "flac", "-compression_level", "8", *depth]


def fingerprint(audio: Path) -> tuple:
    """The same for two files only if they decode to the same samples, at the
    same rate, in as many channels."""
    found = sound_format(audio)
    digest = _run(["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-i", audio, "-map", "0:a:0",
                   "-c:a", "pcm_s32le", "-f", "hash", "-hash", "sha256", "-"]).strip()
    if not re.fullmatch(r"SHA256=[0-9a-f]{64}", digest):
        raise Problem("couldn't check its samples")
    return digest, found.get("sample_rate"), found.get("channels")


# --- Which files ------------------------------------------------------------

def read_manifest(folder: Path) -> list[dict]:
    try:
        found = json.loads((folder / MANIFEST).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return [entry for entry in found if isinstance(entry, dict) and isinstance(entry.get("file"), str)] \
        if isinstance(found, list) else []


def split_songs(root: Path) -> list[Path]:
    """The WAVs under root that splitting a concert made. A song whose list
    already says .flac counts too: an earlier run was stopped before the WAV went."""
    songs = []
    for manifest in sorted(root.rglob(MANIFEST)):
        folder = manifest.parent
        for name in dict.fromkeys(Path(entry["file"]).stem for entry in read_manifest(folder)
                                  if Path(entry["file"]).name == entry["file"]):
            wav = folder / f"{name}.wav"
            if wav.is_file() and not wav.is_symlink():
                songs.append(wav)
    return songs


def songs_in_projects(root: Path) -> set[Path]:
    """The files that REAPER projects under root play."""
    used = set()
    for project in root.rglob("*"):
        if project.suffix.lower() == ".rpp" and project.is_file():
            text = project.read_text(encoding="utf-8", errors="replace")
            for _, name in re.findall(r"^\s*FILE\s+([\"'`]?)(.+?)\1(?:\s+\d+)?\s*$", text, re.MULTILINE):
                used.add((project.parent / name).resolve())
    return used


def open_files() -> set[tuple[int, int]] | None:
    """(device, inode) of every file that this user's programs have open; None
    where that can't be listed (anything but Linux)."""
    if not sys.platform.startswith("linux"):
        return None
    found = set()
    for handle in Path("/proc").glob("[0-9]*/fd/*"):
        try:
            info = handle.stat()
        except OSError:  # closed meanwhile, or another user's
            continue
        found.add((info.st_dev, info.st_ino))
    return found


def is_open(path: Path, listed: set[tuple[int, int]] | None) -> bool:
    if listed is not None:
        info = path.stat()
        return (info.st_dev, info.st_ino) in listed
    if os.name == "nt":  # opening it for nobody else fails if somebody has it
        import ctypes
        from ctypes import wintypes
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
                                       wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
        kernel.CreateFileW.restype = wintypes.HANDLE
        kernel.CloseHandle.argtypes = [wintypes.HANDLE]
        handle = kernel.CreateFileW(str(path), 0x80000000, 0, None, 3, 0, None)
        if handle == wintypes.HANDLE(-1).value:
            return True
        kernel.CloseHandle(handle)
        return False
    try:  # macOS: lsof says nothing and fails when nobody has it
        result = subprocess.run(["lsof", "-t", "--", str(path)], capture_output=True, text=True)
    except OSError:
        raise Problem("can't tell if it is open (lsof not found)") from None
    return bool(result.stdout.strip())


def busy(wav: Path, listed: set[tuple[int, int]] | None) -> str:
    """Why a file must be left alone now, or ""."""
    if time.time() - wav.stat().st_mtime < QUIET_SECONDS:
        return "changed in the last 10 minutes"
    return "open in another program" if is_open(wav, listed) else ""


# --- One file ---------------------------------------------------------------

def _state(path: Path) -> tuple:
    info = path.stat()
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns


def _on_disk(path: Path) -> None:
    with open(path, "rb+") as file:
        os.fsync(file.fileno())


def _list_as_flac(wav: Path) -> None:
    """Change the song's name in segments.json."""
    path = wav.parent / MANIFEST
    songs = json.loads(path.read_text(encoding="utf-8"))
    for entry in songs:
        if entry.get("file") == wav.name:
            entry["file"] = wav.with_suffix(".flac").name
    part = path.with_name(MANIFEST + ".part")
    part.write_text(json.dumps(songs, indent=2), encoding="utf-8")
    os.replace(part, path)


def compress(wav: Path) -> int:
    """Replace one WAV by its FLAC. Returns the FLAC's size. Raises Problem, with
    the WAV still there."""
    before = _state(wav)
    bits = _SAMPLES.get(sound_format(wav).get("codec_name", ""))
    if bits is None:
        raise Problem("not a 16-bit or 24-bit WAV")
    samples = fingerprint(wav)
    flac, part = wav.with_suffix(".flac"), wav.with_name(wav.stem + ".flac.part")
    try:
        if flac.exists():
            if fingerprint(flac) != samples:
                raise Problem(f"there is another {flac.name}, with a different sound")
        else:
            _run(["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-y", "-i", wav, "-map", "0:a:0",
                  *codec_arguments(bits), "-f", "flac", part])
            if fingerprint(part) != samples:
                raise Problem("the FLAC didn't decode to the same samples")
            shutil.copystat(wav, part)
            _on_disk(part)
            if flac.exists():
                raise Problem(f"{flac.name} appeared meanwhile")
            os.replace(part, flac)
        if _state(wav) != before or is_open(wav, open_files()):
            raise Problem("another program started using it; its FLAC is there too")
        _list_as_flac(wav)
        wav.unlink()
    finally:
        part.unlink(missing_ok=True)
    return flac.stat().st_size


# --- All of them ------------------------------------------------------------

def _size(count: float) -> str:
    return f"{count / 1e9:.2f} GB" if count >= 1e9 else f"{count / 1e6:.1f} MB"


def run(root: Path, apply: bool) -> int:
    used, listed = songs_in_projects(root), open_files()
    ready, left = [], 0
    for wav in split_songs(root):
        try:
            reason = "a REAPER project plays it" if wav.resolve() in used else busy(wav, listed)
        except (OSError, Problem) as error:
            reason = str(error)
        if reason:
            left += 1
            print(f"skipped  {wav.relative_to(root)}: {reason}")
        else:
            ready.append(wav)
    total = sum(wav.stat().st_size for wav in ready)
    if not apply:
        for wav in ready:
            print(f"{_size(wav.stat().st_size):>9}  {wav.relative_to(root)}")
        print(f"\n{len(ready)} WAV songs, {_size(total)}, can become FLAC; {left} skipped. Nothing was changed.")
        if ready:
            print("Add --apply to do it. A REAPER project outside this folder that plays one of these\n"
                  "WAVs will ask for it: give it the FLAC of the same name.")
        return 0
    before = after = done = failed = 0
    for number, wav in enumerate(ready, 1):
        name = wav.relative_to(root)
        try:
            reason = busy(wav, open_files())  # again: the ones before it took a while
            if reason:
                left += 1
                print(f"skipped  {name}: {reason}", flush=True)
                continue
            old = wav.stat().st_size
            new = compress(wav)
        except (OSError, ValueError, Problem) as error:
            failed += 1
            print(f"failed   {name}: {error}. The WAV is still there", file=sys.stderr, flush=True)
            continue
        before, after, done = before + old, after + new, done + 1
        print(f"[{number}/{len(ready)}] {name}: {_size(old)} -> {_size(new)}", flush=True)
    saved = f", {_size(before)} -> {_size(after)}, {100 * (before - after) / before:.0f}% saved" if before else ""
    print(f"\n{done} songs are FLAC now{saved}. {left} skipped, {failed} failed.")
    return 1 if failed else 0


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="riffkit compress",
        description="Turn the WAV songs that --split-concert or riffkit batch made into FLAC, which sounds the "
                    "same, sample for sample, and is smaller. Each FLAC is checked before its WAV is deleted. "
                    "Without --apply, it only lists them. Leaves files alone that are open, changed in the last "
                    "10 minutes, or played by a REAPER project in the folder.")
    parser.add_argument("folder", metavar="DIR", help="where to look, subfolders too")
    parser.add_argument("--apply", action="store_true", help="do it, and delete the WAVs")
    args = parser.parse_args(argv)
    root = Path(args.folder).expanduser().resolve()
    if not root.is_dir():
        print(f"Error: no such folder: {root}", file=sys.stderr)
        return 1
    missing = [tool for tool in ("ffmpeg", "ffprobe") if shutil.which(tool) is None]
    if missing:
        print(f"Error: {' and '.join(missing)} not found.", file=sys.stderr)
        return 1
    try:
        return run(root, args.apply)
    except KeyboardInterrupt:
        print("\nStopped. The same command goes on from here.", file=sys.stderr)
        return 130
