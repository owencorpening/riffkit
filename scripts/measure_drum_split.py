#!/usr/bin/env python3
"""How well free models split a drum stem into kick, snare and the rest, on mixes made here.

    python3 -m venv ~/.cache/riffkit-measure/drum-split/venv
    ~/.cache/riffkit-measure/drum-split/venv/bin/pip install torch numpy librosa \\
        soundfile onnxruntime
    ~/.cache/riffkit-measure/drum-split/venv/bin/python scripts/measure_drum_split.py larsnet

Riffkit doesn't use any of this, so install it apart from Riffkit, as above. It
also needs ffmpeg. Files are downloaded to ~/.cache/riffkit-measure/drum-split at
pinned versions and checked; no audio is written anywhere else. Run one model at
a time: the memory it prints is for the whole run.

The mixes are played here from single recorded hits of two real drum kits, so
what each drum should sound like alone is known exactly. SDR is how far the
wanted drum stands above everything wrong in the result: bleed, loss and noise.
Results and what they mean: docs/evaluations/drum-split.md.
"""
import argparse
import hashlib
import importlib.util
import os
import subprocess
import sys
import tempfile
import time
import urllib.parse
import urllib.request
from pathlib import Path

import numpy as np

SR = 44100
SIXTEENTH = .15  # 100 beats a minute
BARS = 10
LENGTH = round(BARS * 16 * SIXTEENTH * SR)  # 24 seconds
# Chosen before the first run: what kick, snare and the rest each have to reach
# in the easy beat on both kits, in dB. 10 dB sounds about twice as loud.
CLEARLY = 10
EASIEST = "easy beat"
STEMS = ("kick", "snare", "rest")

HUB = "https://huggingface.co/"
GIT = "https://raw.githubusercontent.com/"
LARS = HUB + "teamup-tech/LarsNet-weights/resolve/1da4e632b0c47b3002a7d2f2d23e54531ae6eee7/pretrained_"
TIMBRICA = HUB + "Faridzar/timbrica-drum-separator/resolve/3b3475f9b84c676d05441e38b16ed5deaa74d582/drums-"
CUKAS = GIT + "cukas/drumsep/b2ce6c086ad4fe526897845b76b3fe8825ee0f33/src/drumsep/"
# Each model's files: where they come from, and their SHA-256.
MODELS = {
    "larsnet": {
        "unet.py": (GIT + "polimi-ispl/larsnet/17d631fd18/unet.py", "8e9742c77e9b1c2c678b7bc017c0619d88134eb18f9e83c87803d1823796d43a"),
        "kick.pth": (LARS + "kick_unet.pth", "ed821b6a69b1ef0413ac9ef7958ac9a37e5f4f056e66f0191496bf903ac2628d"),
        "snare.pth": (LARS + "snare_unet.pth", "78bd75001ff6c52b23de6245cecd1606adbd45348e0216f6d8c116553013e4fd"),
        "toms.pth": (LARS + "toms_unet.pth", "699112983948e14d805890a0723e5b402203a3a1db1cd0ccdd8a80058062ef77"),
    },
    "timbrica": {
        "kick.onnx": (TIMBRICA + "kick-fp16.onnx", "f3dd5b5e3b23dafaa41d401c90595bb8ea7f121424c3b90885d751e3e96cb0c7"),
        "snare-r2.onnx": (TIMBRICA + "snare-r2-fp16.onnx", "fc1706e740ff17e4c7fd4c487016bafc53d7500cad874c829d69e54682061f4f"),
        "toms.onnx": (TIMBRICA + "toms-fp16.onnx", "35bc5fe22f162cb3d8aa9b2b17f960006d5bc9b98b6452a944e7338f0afd360e"),
    },
    "drumsep2": {
        "w10.onnx": (HUB + "Acapellas/drumsep-v2-onnx/resolve/6ea700a7b5318266443ba9a1a23fdb3958a62599/drumsep_v2_w10_f16w.onnx", "b05779ea756870f3fe359c63ac501dd12caf3b24d66237b1404bb4dd5b32839a"),
    },
    "cukas": {
        "separator.py": (CUKAS + "separator.py", "5f5502f7e9663472c7e57e777b63f9990d1b02a33a35e3067107a5ea4921f660"),
        "types.py": (CUKAS + "types.py", "0dc25ab494b87f4151348be404a17aeb8121254a2d16010806531507824dde92"),
    },
    "nothing": {},  # the mix itself, as every stem: what a split has to beat
}

# The single hits: Virtuosity Drums (CC0) has a file for each microphone, which
# are added up here; MuldjordKit (CC BY 4.0, DrumGizmo.org) is mixed already.
KITS = {
    "jazz kit": {
        "url": GIT + "sfzinstruments/virtuosity_drums/9f04cf9a734527edfbb0a4eee1f674e45bbf71bc/Samples/{mic}/{folder}/{mic}_{name}.flac",
        "mics": {"oh": 4, "kickmic": 1.5, "snaremic": 1},
        "hits": {
            "kick": [f"kick/kick_snon_vl4_rr{i}" for i in (1, 2, 3, 4)],
            "snare": [f"snare/snare_center_vl{i}" for i in (28, 29, 30, 31)],
            "ghost": [f"snare/snare_center_vl{i}" for i in (8, 9, 10)],
            "hat": [f"hh/hh_closed_vl3_rr{i}" for i in (1, 2, 3, 4)],
            "open": [f"hh/hh_open_vl3_rr{i}" for i in (1, 2)],
            "crash": ["crash/crash_crash_vl3_rr1"],
            "ride": [f"ride/ride_ride_vl2_rr{i}" for i in (1, 2, 3)],
            "tom1": [f"htom/htom_center_vl{i}" for i in (12, 13)],
            "tom2": [f"ltom/ltom_center_vl{i}" for i in (12, 13)],
        },
        "sha256": "0061daf36237db415431b0770f7645932d27f6f114b0e8a867ec61a805d0a205",
    },
    "rock kit": {
        "url": GIT + "freepats/muldjordkit/719fe72bc6693b94f1229674e202881145ab44ed/samples/{folder}/{name}.flac",
        "mics": {"": 1},
        "hits": {
            "kick": [f"KdrumR/{i}-KdrumR" for i in (19, 20, 21, 22)],
            "snare": [f"Snare1/{i}-Snare" for i in (45, 46, 47, 48)],
            "ghost": [f"Snare1/{i}-Snare" for i in (12, 13, 14)],
            "hat": [f"HihatClosed/{i}-HihatClosed" for i in (19, 20, 21, 22)],
            "open": [f"HihatOpen/{i}-HihatOpen" for i in (17, 18)],
            "crash": ["CrashL/7-CrashL"],
            "ride": [f"RideR/{i}-RideR" for i in (6, 7, 8)],
            "tom1": [f"Tom1/{i}-Tom1" for i in (8, 9)],
            "tom2": [f"Tom4/{i}-Tom4" for i in (14, 15)],
        },
        "sha256": "dc11a420324ad652addc86ec87d8a266195b24a1d237d945f3024c83cdad0079",
    },
}
PART = {"kick": "kick", "snare": "snare", "ghost": "snare"}  # all others are "rest"

# One bar in sixteenths, x for a hit; two bars take turns.
BEATS = {
    EASIEST: {"kick": ["x.......x......."], "snare": ["....x.......x..."], "hat": ["x.x.x.x.x.x.x.x."]},
    "busy beat": {
        "kick": ["x..x....x.x....x", "x..xx...x.x..x.."], "snare": ["....x.......x..."], "ghost": [".......x.x.....x"],
        "hat": ["xxxxxxxxxxxxxx..", "xxxxxxxxxxxxxxxx"], "open": ["..............x.", "................"], "crash": ["x...............", "................"],
    },
    "tom fills": {
        "kick": ["x.......x.......", "x.......x......."], "snare": ["....x.......x...", "....x..........."], "ride": ["x.x.x.x.x.x.x.x.", "x.x.x.x........."],
        "tom1": ["................", "........xxxx...."], "tom2": ["................", "............xxxx"], "crash": ["x...............", "................"],
    },
}


def download(url, path):
    if path.exists():
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(path.name + ".part")
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "measure-drum-split"}), timeout=60) as r, open(part, "wb") as out:
        while block := r.read(1 << 20):
            out.write(block)
    part.replace(path)


def digest(path):
    total = hashlib.sha256()
    with open(path, "rb") as f:
        while block := f.read(1 << 20):
            total.update(block)
    return total.hexdigest()


def refuse(what, found):
    sys.exit(f"{what} isn't what this was measured with (SHA-256 {found}). Delete it and run again.")


def fetch_model(folder, files):
    for name, (url, want) in files.items():
        download(url, folder / name)
        if (found := digest(folder / name)) != want:
            refuse(folder / name, found)


def load_hit(paths, gains):
    """One hit in stereo, the microphones added up."""
    total = np.zeros((2, 0))
    for path, gain in zip(paths, gains):
        raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-ac", "2", "-ar", str(SR), "-f", "f32le", "-"], check=True, stdout=subprocess.PIPE).stdout
        x = np.frombuffer(raw, np.float32).reshape(-1, 2).T * gain
        longest = max(total.shape[1], x.shape[1])
        total = np.pad(total, ((0, 0), (0, longest - total.shape[1]))) + np.pad(x, ((0, 0), (0, longest - x.shape[1])))
    return total


def load_kit(folder, kit):
    """Every hit of a kit: its files fetched, checked all together, and read."""
    hits, sums = {}, []
    for drum, names in kit["hits"].items():
        hits[drum] = []
        for name in names:
            where, name = name.split("/")
            paths = []
            for mic in kit["mics"]:
                paths.append(folder / f"{mic}_{name}.flac")
                download(kit["url"].format(mic=mic, folder=where, name=name), paths[-1])
                sums.append(digest(paths[-1]))
            hits[drum].append((paths, list(kit["mics"].values())))
    if (found := hashlib.sha256("".join(sums).encode()).hexdigest()) != kit["sha256"]:
        refuse(folder, found)
    return {drum: [load_hit(*hit) for hit in several] for drum, several in hits.items()}


def play(beat, hits, seed=1):
    """kick, snare and rest, each as it should sound alone."""
    rng = np.random.default_rng(seed)
    parts = {stem: np.zeros((2, LENGTH)) for stem in STEMS}
    for drum, bars in beat.items():
        count = 0
        for step in range(BARS * 16):
            if bars[step // 16 % len(bars)][step % 16] != "x":
                continue
            hit = hits[drum][count % len(hits[drum])] * 10 ** (rng.uniform(-1.5, 1.5) / 20)
            # Nobody plays exactly on the grid: up to 8 ms late.
            start = round((step * SIXTEENTH + rng.uniform(0, .008)) * SR)
            piece = hit[:, :LENGTH - start]
            parts[PART.get(drum, "rest")][:, start:start + piece.shape[1]] += piece
            count += 1
    loudest = np.abs(sum(parts.values())).max()
    return {stem: x * (.9 / loudest) for stem, x in parts.items()}


def sdr(wanted, got):
    """How far the wanted sound is above everything wrong in the result, in dB."""
    wrong = np.sum(np.square(got - wanted))
    return float(10 * np.log10(np.sum(np.square(wanted)) / max(wrong, 1e-12)))


def larsnet(folder, threads):
    """As separate.py runs it without its optional filter: each model on its own."""
    import torch

    torch.set_num_threads(threads)
    spec = importlib.util.spec_from_file_location("unet", folder / "unet.py")
    unet = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(unet)
    nets = {}
    for stem in ("kick", "snare"):
        nets[stem] = unet.UNetWaveform(input_size=(2, 2048, 512), device="cpu")
        nets[stem].load_state_dict(torch.load(folder / f"{stem}.pth", map_location="cpu", weights_only=True)["model_state_dict"])
        nets[stem].eval()

    @torch.inference_mode()
    def separate(mix):
        x = torch.from_numpy(mix.astype(np.float32))
        return {stem: net(x)[0][0].numpy() for stem, net in nets.items()}
    return separate


def session(path, threads):
    import onnxruntime

    options = onnxruntime.SessionOptions()
    options.intra_op_num_threads = threads
    return onnxruntime.InferenceSession(str(path), options, providers=["CPUExecutionProvider"])


def timbrica(folder, threads):
    """Each mask on the mix, as its page describes the files."""
    import torch

    torch.set_num_threads(threads)
    nets = {"kick": session(folder / "kick.onnx", threads), "snare": session(folder / "snare-r2.onnx", threads)}
    window = torch.hann_window(4096)

    def separate(mix):
        z = torch.stft(torch.from_numpy(mix.astype(np.float32)), 4096, 1024, window=window, return_complex=True)
        out = {stem: torch.zeros_like(z) for stem in nets}
        for start in range(0, z.shape[-1], 512):
            piece = z[:, :2048, start:start + 512]
            size = piece.shape[-1]
            mag = np.pad(piece.abs().numpy(), ((0, 0), (0, 0), (0, 512 - size)))[None]
            for stem, net in nets.items():
                mask = net.run(None, {"mag": mag})[0][0, :, :, :size]
                out[stem][:, :2048, start:start + size] = piece * torch.from_numpy(mask)
        return {stem: torch.istft(x, 4096, 1024, window=window, length=mix.shape[1]).numpy() for stem, x in out.items()}
    return separate


def drumsep2(folder, threads):
    """10-second windows, half of each over the next, and Demucs's own spectrum."""
    import torch
    import torch.nn.functional as F

    torch.set_num_threads(threads)
    net, size, hop = session(folder / "w10.onnx", threads), 441000, 1024
    window, frames, pad = torch.hann_window(4096), -(-size // hop), hop // 2 * 3
    fade = np.minimum(np.arange(1, size + 1), np.arange(size, 0, -1)) / size

    def one(x):
        x = torch.from_numpy(x.astype(np.float32))
        padded = F.pad(x[None], (pad, pad + frames * hop - size), mode="reflect")[0]
        z = torch.stft(padded, 4096, hop, window=window, normalized=True, return_complex=True)[:, :-1, 2:2 + frames]
        mag = torch.view_as_real(z).permute(0, 3, 1, 2).reshape(1, 4, 2048, frames)
        spectrum, wave = net.run(None, {"mix": x[None].numpy(), "mag": mag.numpy()})
        s = torch.from_numpy(spectrum[0]).reshape(8, 2, 2048, frames).permute(0, 2, 3, 1).contiguous()
        s = F.pad(torch.view_as_complex(s), (2, 2, 0, 1))
        back = torch.istft(s, 4096, hop, window=window, normalized=True, length=frames * hop + 2 * pad)
        return back[:, pad:pad + size].reshape(4, 2, size).numpy() + wave[0]

    def separate(mix):
        total = mix.shape[1]
        out, weight = np.zeros((4, 2, total)), np.zeros(total)
        for start in range(0, max(1, total - size // 2), size // 2):
            piece = mix[:, start:start + size]
            n = piece.shape[1]
            out[..., start:start + n] += (one(np.pad(piece, ((0, 0), (0, size - n)))) * fade)[..., :n]
            weight[start:start + n] += fade[:n]
        kick, snare, cymbals, toms = out / weight
        return {"kick": kick, "snare": snare, "own rest": cymbals + toms}
    return separate


def cukas(folder, threads):
    """No AI: fixed frequency bands that open on each hit. Mono, as it works inside."""
    import soundfile

    spec = importlib.util.spec_from_file_location("cukas", folder / "separator.py", submodule_search_locations=[str(folder)])
    package = importlib.util.module_from_spec(spec)
    sys.modules["cukas"] = package
    package.__package__ = "cukas"  # so that its "from .types" finds types.py beside it
    spec.loader.exec_module(package)

    def separate(mix):
        with tempfile.TemporaryDirectory() as tmp:
            soundfile.write(f"{tmp}/mix.wav", mix.mean(0), SR, subtype="FLOAT")
            stems = package.DrumSeparator().separate(f"{tmp}/mix.wav", f"{tmp}/out").stems
            out = {}
            for stem in ("kick", "snare"):
                x = soundfile.read(stems[stem])[0][:mix.shape[1]]
                out[stem] = np.tile(np.pad(x, (0, mix.shape[1] - len(x))), (2, 1))
            return out
    return separate


def nothing(folder, threads):
    return lambda mix: {"kick": mix, "snare": mix, "rest": mix}


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("model", choices=MODELS)
    parser.add_argument("--cache", type=Path, default=Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / "riffkit-measure" / "drum-split")
    parser.add_argument("--threads", type=int, default=1)
    args = parser.parse_args()
    fetch_model(args.cache / args.model, MODELS[args.model])
    kits = {name: load_kit(args.cache / name.replace(" ", "-"), kit) for name, kit in KITS.items()}
    separate = globals()[args.model](args.cache / args.model, args.threads)

    easiest, seconds, music = [], 0, 0
    print(f"{args.model}: SDR in dB (kick, snare, rest)")
    for kit, hits in kits.items():
        for name, beat in BEATS.items():
            parts = play(beat, hits)
            if args.model == "cukas":
                parts = {stem: np.tile(x.mean(0), (2, 1)) for stem, x in parts.items()}
            mix = sum(parts.values())
            began = time.time()
            got = separate(mix)
            seconds, music = seconds + time.time() - began, music + LENGTH / SR
            # What's left of the song when kick and snare are taken out.
            got.setdefault("rest", mix - got["kick"] - got["snare"])
            scores = [sdr(parts[stem], got[stem]) for stem in STEMS]
            extra = f"  (its own cymbals and toms as the rest: {sdr(parts['rest'], got['own rest']):.1f})" if "own rest" in got else ""
            print(f"  {kit}, {name}: " + ", ".join(f"{s:.1f}" for s in scores) + extra, flush=True)
            if name == EASIEST:
                easiest += scores
    try:
        import resource
        memory = f", {resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / (1024 ** 3 if sys.platform == 'darwin' else 1024 ** 2):.1f} GB of memory at most"
    except ImportError:  # Windows can't say
        memory = ""
    print(f"{seconds / music * 60:.0f} s for each minute of music{memory}")
    print(f"{'YES' if min(easiest) >= CLEARLY else 'NO'}: the worst stem in the easy beats is {min(easiest):.1f} dB; {CLEARLY} dB was asked for")


if __name__ == "__main__":
    main()
