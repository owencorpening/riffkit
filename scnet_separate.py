#!/usr/bin/env python3
"""
SCNet stem separation for riffkit: vocals, drums, bass, other.

riffkit.separate_stems() runs this as a child process, the same way it runs
Demucs, and gets the same folder layout back:

    <out>/<model>/<song name>/{vocals,drums,bass,other}.wav

    python scnet_separate.py -n scnet-large --out OUT song.mp3

Models (SCNet code and weights by starrytong, MIT; see THIRD_PARTY.md):
    scnet-large   riffkit's default; better and slower
    scnet         the base model; the fast mode

Weights are never committed or bundled. On first use the checkpoint and its
config are downloaded into torch's hub checkpoints folder (normally
~/.cache/torch/hub/checkpoints, or under $TORCH_HOME), in an scnet/
subfolder. (Demucs 4.1 keeps its own weights in the Hugging Face cache.) Each file is checked against a pinned
SHA-256 and refused if it doesn't match. The author's Google Drive links
(from the SCNet README) come first; ZFTurbo's GitHub release copies are the
fallback. Those were re-saved, so their bytes differ, but their tensors and
model settings were checked to be identical to the author's (2026-11-30);
each source has its own hash.

Inference follows SCNet's own scnet/inference.py: the input is normalised by
the mean and standard deviation of its mono mix, run in 20-second segments
with 50% overlap and one random shift, then de-normalised. Runs on CUDA,
Apple mps or the CPU, whichever is available (--device to choose), and falls
back to the CPU if the GPU fails (stem_device.py).
"""

from __future__ import annotations

import argparse
import errno
import hashlib
import os
import shutil
import subprocess
import sys
import urllib.request
import wave
from dataclasses import dataclass
from pathlib import Path

import stem_device

SAMPLE_RATE = 44100
CHANNELS = 2
STEM_NAMES = ("vocals", "drums", "bass", "other")
USER_AGENT = "riffkit (https://github.com/owencorpening/riffkit)"


@dataclass(frozen=True)
class Source:
    url: str
    sha256: str
    label: str


def _drive(file_id: str) -> str:
    return f"https://drive.usercontent.google.com/download?id={file_id}&export=download&confirm=t"


_ZF = "https://github.com/ZFTurbo/Music-Source-Separation-Training/releases/download"
_SCNET_COMMIT = "5d95bf96b19c3eede63248d171efeca8e3abb948"

# {model: {"checkpoint": [sources], "config": [sources]}}; first source that
# downloads and matches its hash wins.
MODELS: dict[str, dict[str, list[Source]]] = {
    "scnet-large": {
        "checkpoint": [
            Source(_drive("1s7QvQwn8ag9oVstGDBQ6KZvacJkvyK7t"),
                   "719e5abb8ed920305dad546ac3cd6fb0b1e9c3092d14ce21827bfc0423af3070",
                   "SCNet README (author's Google Drive)"),
            Source(f"{_ZF}/v1.0.9/SCNet-large_starrytong_fixed.ckpt",
                   "65900dfa07d6b6e5d784c0f143920200a4bd281d6e78a806c549d0b912d5885e",
                   "ZFTurbo/Music-Source-Separation-Training v1.0.9 (same tensors)"),
        ],
        "config": [
            Source(_drive("1qxK7SZx6-Gsp1s3wCrj98X7--UcI4O3K"),
                   "629a4901184bf1d3a75b0b13904f35974785aa042cad3c010fd576248cdce3f0",
                   "SCNet README (author's Google Drive)"),
            Source(f"{_ZF}/v1.0.9/config_musdb18_scnet_large_starrytong.yaml",
                   "3efa43af7c50d4a6e1105d2599d2d6a31c8012ee99eaad9a7e80e057945d44ee",
                   "ZFTurbo/Music-Source-Separation-Training v1.0.9 (same model settings)"),
        ],
    },
    "scnet": {
        "checkpoint": [
            Source(_drive("1CdEIIqsoRfHn1SJ7rccPfyYioW3BlXcW"),
                   "f8aff3bc8dd816aad392800d9d69519add719a2fbd22550af6f8cb2138d25ff5",
                   "SCNet README (author's Google Drive)"),
            Source(f"{_ZF}/v.1.0.6/scnet_checkpoint_musdb18.ckpt",
                   "1bc0d1abb20bfdf966dcd07637bafd03e4bc13653d09ef18bc9b3e342eafe2aa",
                   "ZFTurbo/Music-Source-Separation-Training v.1.0.6 (same tensors)"),
        ],
        "config": [
            Source(f"https://raw.githubusercontent.com/starrytong/SCNet/{_SCNET_COMMIT}/conf/config.yaml",
                   "bc16895f69551cd8becbba384ae33e6e615a4792649b866036884f4a9a4bb4b0",
                   "SCNet repository conf/config.yaml"),
            Source(f"{_ZF}/v.1.0.6/config_musdb18_scnet.yaml",
                   "19103def86d549701f824804fc5f3d244e8e8ccd4032da6ee9d5b4f2a5f2da16",
                   "ZFTurbo/Music-Source-Separation-Training v.1.0.6 (same model settings)"),
        ],
    },
}

# The SCNet() arguments read from a config's model: section; anything else
# there (training settings) is ignored.
MODEL_ARGS = ("sources", "audio_channels", "dims", "nfft", "hop_size", "win_size", "normalized",
              "band_SR", "band_stride", "band_kernel", "conv_depths", "compress", "conv_kernel",
              "num_dplayer", "expand")


class ChecksumError(RuntimeError):
    pass


def cache_dir() -> Path:
    """Where SCNet weights are kept: torch's hub checkpoints folder, scnet/ subfolder."""
    try:
        import torch.hub
        base = Path(torch.hub.get_dir())
    except Exception:  # torch missing: same default torch would use
        base = Path(os.environ.get("TORCH_HOME") or Path.home() / ".cache" / "torch") / "hub"
    return base / "checkpoints" / "scnet"


def sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def verify(path: Path, sources: list[Source]) -> Source:
    """The source whose pinned SHA-256 matches ``path``; ChecksumError if none does."""
    digest = sha256_of(path)
    for src in sources:
        if digest == src.sha256:
            return src
    raise ChecksumError(f"{path.name}: SHA-256 {digest} matches none of the pinned hashes; refusing it")


def _download(url: str, dest: Path) -> None:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=60) as r, open(dest, "wb") as f:
        total = int(r.headers.get("Content-Length") or 0)
        done, shown = 0, -1
        while block := r.read(1 << 20):
            f.write(block)
            done += len(block)
            if total and total > 5_000_000:
                pct = done * 100 // total
                if pct // 10 != shown:
                    shown = pct // 10
                    print(f"    {pct}% of {total / 1e6:.0f} MB", flush=True)


def fetch(model: str, kind: str, directory: Path | None = None, downloader=_download) -> Path:
    """Path to a verified ``kind`` ("checkpoint" or "config") file for ``model``,
    downloading it into the cache first if needed."""
    sources = MODELS[model][kind]
    directory = directory or cache_dir()
    directory.mkdir(parents=True, exist_ok=True)
    dest = directory / (f"{model}.th" if kind == "checkpoint" else f"{model}.yaml")
    if dest.exists():
        try:
            verify(dest, sources)
            return dest
        except ChecksumError as e:
            print(f"  Cached {e}; downloading it again", flush=True)
            dest.unlink()
    errors = []
    for src in sources:
        part = dest.with_name(dest.name + ".part")
        print(f"  Downloading {model} {kind} from {src.label}", flush=True)
        try:
            downloader(src.url, part)
            if sha256_of(part) != src.sha256:
                raise ChecksumError(f"SHA-256 {sha256_of(part)} doesn't match the pinned {src.sha256}")
            os.replace(part, dest)
            return dest
        except BaseException as e:
            part.unlink(missing_ok=True)
            # Ctrl+C and a full disk are not the source's fault: don't try the next one.
            if not isinstance(e, Exception) or getattr(e, "errno", None) == errno.ENOSPC:
                raise
            errors.append(f"{src.label}: {e}")  # network, HTTP or checksum
    raise RuntimeError(f"Couldn't get a verified {model} {kind}:\n  " + "\n  ".join(errors))


def model_settings(config_path: Path) -> dict:
    """SCNet() arguments from a config's model: section."""
    import yaml

    class Loader(yaml.SafeLoader):  # ZFTurbo's configs tag lists as Python tuples
        pass
    Loader.add_constructor("tag:yaml.org,2002:python/tuple",
                           lambda loader, node: list(loader.construct_sequence(node)))
    with open(config_path, encoding="utf-8") as f:
        model = yaml.load(f, Loader=Loader)["model"]
    return {k: model[k] for k in MODEL_ARGS if k in model}


def load_model(model: str, device: str):
    import torch
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from third_party.scnet.SCNet import SCNet

    settings = model_settings(fetch(model, "config"))
    net = SCNet(**settings)
    ck = torch.load(fetch(model, "checkpoint"), map_location="cpu", weights_only=True)
    state = ck.get("best_state", ck) if isinstance(ck, dict) else ck  # author's file vs ZFTurbo's
    net.load_state_dict({k.removeprefix("module."): v for k, v in state.items()})
    return net.to(device).eval()


def read_audio(path: Path):
    """The song as float32 (channels, samples) at 44.1 kHz stereo, decoded by ffmpeg."""
    import numpy as np
    if not path.is_file():
        raise RuntimeError(f"Song not found: {path}")
    result = subprocess.run(
        ["ffmpeg", "-v", "error", "-nostdin", "-i", str(path), "-map_metadata", "-1", "-vn",
         "-af", "aformat=channel_layouts=mono|stereo", "-ar", str(SAMPLE_RATE),
         "-f", "wav", "-acodec", "pcm_f32le", "-"],
        capture_output=True)
    if result.returncode != 0:
        said = result.stderr.decode("utf-8", "replace").strip().splitlines()
        raise RuntimeError(f"ffmpeg couldn't read {path.name}" + (f": {said[-1]}" if said else ""))
    # WAV only for its header, which says if the song is mono: asking ffmpeg for
    # stereo would turn a mono song down by 3 dB, and the stems with it.
    sound = result.stdout
    channels = int.from_bytes(sound[22:24], "little")
    samples = np.frombuffer(sound, dtype="<f4", offset=sound.index(b"data", 36) + 8)
    audio = samples.reshape(-1, channels).T
    return np.repeat(audio, CHANNELS // channels, axis=0).astype(np.float32)


def write_wav(path: Path, audio) -> None:
    """16-bit stereo WAV, scaled down if it would clip (as Demucs does by default)."""
    import numpy as np
    peak = float(np.abs(audio).max()) if audio.size else 0.0
    if peak > 1.0:
        audio = audio / peak
    pcm = (np.clip(audio, -1.0, 1.0) * 32767).round().astype("<i2")
    with wave.open(str(path), "wb") as w:
        w.setnchannels(audio.shape[0])
        w.setsampwidth(2)
        w.setframerate(SAMPLE_RATE)
        w.writeframes(pcm.T.tobytes())


def write_all_or_none(stems_dir: Path, names: list[str], write) -> None:
    """write(name, path) for each <name>.wav, all of them or none.

    They are written next to stems_dir and moved in when all are complete, so
    a full disk or Ctrl+C can't leave some of them looking finished. Anything
    else already in stems_dir (lyrics, the project) stays.
    """
    unfinished = stems_dir.with_name(f".{stems_dir.name}.unfinished")
    shutil.rmtree(unfinished, ignore_errors=True)  # from a run that was killed
    try:
        unfinished.mkdir(parents=True)
        for name in names:
            write(name, unfinished / f"{name}.wav")
        stems_dir.mkdir(exist_ok=True)
        for name in names:
            os.replace(unfinished / f"{name}.wav", stems_dir / f"{name}.wav")
    finally:
        shutil.rmtree(unfinished, ignore_errors=True)


def write_stems(stems: dict, stems_dir: Path) -> None:
    """Write {name: audio} as <name>.wav files, all of them or none."""
    import numpy as np
    # One gain for all: turning down only the stem that would clip changes the mix.
    peak = max(float(np.abs(audio).max()) for audio in stems.values())
    gain = 1 / peak if peak > 1 else 1.0
    write_all_or_none(stems_dir, list(stems), lambda name, path: write_wav(path, stems[name] * gain))


def separate(audio_file: Path, out: Path, model: str = "scnet-large", device: str = "auto",
             report: stem_device.Report | None = None) -> Path:
    """Write the four stems; return their folder (<out>/<model>/<song name>)."""
    import torch
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from third_party.scnet.apply import apply_model

    import warnings
    # SCNet was trained with torch.stft's default (rectangular) window; using
    # another would change its output, so the warning about it is just noise.
    warnings.filterwarnings("ignore", message="A window was not provided")

    audio = read_audio(audio_file)
    if not audio.size:
        raise RuntimeError(f"There is no sound in {audio_file.name}")
    mix = torch.from_numpy(audio)
    mono = mix.mean(0)
    mean, std = mono.mean(), mono.std()
    std = std if std > 0 else torch.tensor(1.0)

    def compute(net, device):
        with torch.no_grad():
            est = apply_model(net, ((mix - mean) / std)[None], overlap=0.5, progress=True, device=device)[0]
        est = (est * std + mean).cpu()
        if not torch.isfinite(est).all():
            raise RuntimeError("The model returned something that is not valid sound")
        return list(net.sources), est.numpy()

    sources, est = stem_device.run(device, f"SCNet {model}", lambda: load_model(model, "cpu"), compute, report)
    stems_dir = Path(out) / model / audio_file.stem
    write_stems({name: est[sources.index(name)] for name in STEM_NAMES}, stems_dir)
    return stems_dir


def explain(error: Exception) -> str | None:
    """One line for the user, or None for an error nobody expected."""
    text = str(error)
    if (isinstance(error, MemoryError) or type(error).__name__ == "OutOfMemoryError"
            or "out of memory" in text or "can't allocate memory" in text):
        return "Not enough memory. Close other programs, or use the smaller model: --stem-model scnet"
    if isinstance(error, ModuleNotFoundError) and (error.name or "").split(".")[0] == "torch":
        return "PyTorch isn't installed, and separating stems needs it. Install Riffkit again, or: pip install torch"
    if isinstance(error, FileNotFoundError) and error.filename == "ffmpeg":
        return "ffmpeg isn't installed, or isn't on the PATH"
    if getattr(error, "errno", None) == errno.ENOSPC:
        return "The disk is full. No stems were written"
    if type(error) in (RuntimeError, ChecksumError) or isinstance(error, OSError):
        return text
    return None


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="SCNet stem separation (vocals, drums, bass, other)")
    ap.add_argument("audio", type=Path)
    ap.add_argument("-n", "--model", choices=sorted(MODELS), default="scnet-large")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--device", choices=stem_device.CHOICES, default="auto",
                    help="auto (the default) uses a GPU if PyTorch finds one")
    ap.add_argument("--report", type=Path, help="write which device was used to this JSON file")
    ap.add_argument("--fetch-only", action="store_true", help="download and verify the weights, then stop")
    args = ap.parse_args(argv)
    try:
        if args.fetch_only:
            for kind in ("config", "checkpoint"):
                print(f"  {kind}: {fetch(args.model, kind)}")
        else:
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
