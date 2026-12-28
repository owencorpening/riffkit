#!/usr/bin/env python3
"""How well one model splits lead and backing vocals, on mixes made here.

    python3 -m venv ~/.cache/riffkit-measure/venv
    ~/.cache/riffkit-measure/venv/bin/pip install torch numpy librosa einops \\
        rotary-embedding-torch safetensors PyYAML
    ~/.cache/riffkit-measure/venv/bin/python scripts/measure_backing_vocals.py

Riffkit doesn't use any of this, so install it apart from Riffkit, as above.
It also needs ffmpeg with the rubberband filter. The first run downloads about
500 MB (the model, its code and three free recordings) to ~/.cache/riffkit-measure
and checks each file; no audio is written anywhere else. Close other programs
first: --cases runs a few at a time.

The model works by turning each frequency up or down from moment to moment. So
the same turns, applied to the lead alone and to the harmonies alone, give
exactly what each one left in the backing stem; nothing is estimated.
Results and what they mean: docs/evaluations/backing-vocals.md.
"""
import argparse
import hashlib
import os
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

import numpy as np

SR = 44100
WINDOW, STEP = 485100, 8 * SR  # 11 s every 8 s, as its maker runs it
SECONDS = 27  # three windows
# Chosen before the first run: how far the backing has to be above the leaked
# lead on EASIEST, in dB. 10 dB sounds about twice as loud.
CLEARLY = 10
EASIEST = ("6 dB under, middle", "6 dB under, sides")

LAB = "https://raw.githubusercontent.com/musetric/lab/6daf2f30a7e96892c5d0e0e9a84c74135f8ac7cd/"
HUB = "https://huggingface.co/musetric/mel-band-roformer-duality-kara2-student/resolve/8f928dd73899dd9279a878d732841919a98e61e6/"
COMMONS = "https://upload.wikimedia.org/wikipedia/commons/"
CODE = "musetric_toolkit/separate_audio/roformer/"
# Where each file goes in the cache: where it comes from, and its SHA-256.
FILES = {
    "code/" + CODE + "attend.py": (LAB + CODE + "attend.py", "0817f070eda2d1d6ce054b3d35887652be006cd8d3586c4a0938d46e20144da2"),
    "code/" + CODE + "mel_band_roformer.py": (LAB + CODE + "mel_band_roformer.py", "a6c929002d01f8210f75bbd3269597c325d9629a503eb8b0a1da57a7ba531995"),
    "code/" + CODE + "pooled_mel_band_roformer.py": (LAB + CODE + "pooled_mel_band_roformer.py", "71ca6070c1543be757e455e4c539254c9226c1cd8b1cd4802bf8a09895c99ee4"),
    "code/" + CODE + "lead_backing_roformer.py": (LAB + CODE + "lead_backing_roformer.py", "c7d7a532fb43309ab547ab58d6e3de8a9c4ae31c749d65aa28f40fc778261b39"),
    "config.yaml": (HUB + "config.yaml", "9ffaeac11097e3a4271bd04b557684d54fe77c87838908d0797bbdce8b512c1f"),
    "model.safetensors": (HUB + "model.safetensors", "1f2dfa76eb7968bbaa004850b0f4654691da21cf60b4e5df3f9a2784ab765845"),
    # CC0, CC0 and public domain; their pages are linked in the evaluation.
    "singer.ogg": (COMMONS + "4/4f/Twinkle_Twinkle_Little_Star_-_sung_with_full_lyrics.ogg", "0a9b05a0929699e30cf5f6f124c6e05251ed1505e2a5eb954746e7cd6a6c2f40"),
    "second.wav": (COMMONS + "b/b1/Kom_till_mig_på_lördag_kväll_-_Shanty_med_engelskt_omkväde_-_SMV_-_SVA_BB_5364_20.wav", "bce2cb7932a033b8097680586aef4de504a73f883c9f7228522729f8e792b817"),
    "choir.mp3": (COMMONS + "b/b3/\"Eternal_Father_Strong_To_Save\",_sung_by_the_USNA's_Midshipmen_Glee_Club.mp3", "a70e27fa45eefc6b23ff226ee3a78842b2885ec63bf74aa7d2c921de2614e706"),
}


def fetch(cache, wanted=lambda name: True):
    """Get the files whose name is wanted into the cache, and check each one."""
    for name, (url, want) in FILES.items():
        if not wanted(name):
            continue
        path = cache / name
        if not path.exists():
            print(f"downloading {name}", file=sys.stderr)
            path.parent.mkdir(parents=True, exist_ok=True)
            part = path.with_name(path.name + ".part")
            request = urllib.request.Request(urllib.parse.quote(url, safe=":/%"), headers={"User-Agent": "measure-backing-vocals"})
            with urllib.request.urlopen(request, timeout=60) as r, open(part, "wb") as out:
                while block := r.read(1 << 20):
                    out.write(block)
            part.replace(path)
        digest = hashlib.sha256()
        with open(path, "rb") as f:
            while block := f.read(1 << 20):
                digest.update(block)
        if digest.hexdigest() != want:
            sys.exit(f"{path} isn't the file this was measured with (SHA-256 {digest.hexdigest()}). Delete it and run again.")


def load(path, start=0, semitones=0, cents=0):
    """SECONDS of a recording in mono, its pitch shifted if asked."""
    chain = f"atrim=start={start}:duration={SECONDS + 1},asetpts=PTS-STARTPTS"
    if semitones or cents:
        chain += f",rubberband=pitch={2 ** ((semitones + cents / 100) / 12):.8f}:formant=preserved"
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-af", chain, "-ac", "1", "-ar", str(SR), "-f", "f32le", "-"],
                         check=True, stdout=subprocess.PIPE).stdout
    x = np.frombuffer(raw, np.float32)[:SECONDS * SR]
    return np.pad(x, (0, SECONDS * SR - len(x)))


def rms(x):
    return float(np.sqrt(np.mean(np.square(x, dtype=np.float64))))


def db(a, b=1.0):
    """How far a is above b, in dB; -inf for silence."""
    return 20 * np.log10(a / b) if a > 0 else -np.inf


def at(x, level):
    """x made so loud that its rms is level dB."""
    return x * (10 ** (level / 20) / rms(x))


def pan(x, side=0):
    """Mono to stereo with the same rms: side -1 is left only, 0 the middle, 1 right only."""
    angle = (side + 1) * np.pi / 4
    return np.stack([x * np.cos(angle), x * np.sin(angle)]) * np.sqrt(2)


def instruments():
    """A plucked chord a second and a click of noise twice a second, made here."""
    t, rng, out = np.arange(SR) / SR, np.random.default_rng(1), []
    for i in range(SECONDS):
        notes = ((48, 60, 64, 67), (43, 59, 62, 67), (45, 60, 64, 69), (41, 60, 65, 69))[i // 2 % 4]
        x = sum(np.sin(2 * np.pi * 440 * 2 ** ((n - 69) / 12) * h * t) * np.exp(-t * (1.5 + h)) / h for n in notes for h in range(1, 7))
        hit = rng.normal(0, 1, SR) * np.exp(-(t % .5) * 60)
        out.append(x + hit)
    return np.concatenate(out)


def cases(cache):
    """Name: its parts. "lead" and "backing" are what the stems should hold."""
    start = 2
    lead = at(load(cache / "singer.ogg", start), -20)
    # A major third above and a fourth below, the same words at the same time.
    high, low = (load(cache / "singer.ogg", start, semitones=s) for s in (4, -5))

    def harmonies(under, spread):
        both = pan(at(high, 0), -spread) + pan(at(low, 0), spread)
        return at(both, -20 - under)

    double = np.roll(load(cache / "singer.ogg", start, cents=12), SR * 25 // 1000)
    return {
        "6 dB under, middle": {"lead": pan(lead), "backing": harmonies(6, 0)},
        "6 dB under, sides": {"lead": pan(lead), "backing": harmonies(6, 1)},
        "12 dB under, middle": {"lead": pan(lead), "backing": harmonies(12, 0)},
        "12 dB under, sides": {"lead": pan(lead), "backing": harmonies(12, 1)},
        "6 dB under, sides, with instruments": {"lead": pan(lead), "backing": harmonies(6, 1), "instruments": pan(at(instruments(), -20))},
        "duet, equally loud": {"lead": pan(lead), "backing": pan(at(load(cache / "second.wav", 10), -20))},
        "choir": {"choir": pan(at(load(cache / "choir.mp3", 20), -20))},
        "doubled lead": {"lead": pan(lead), "double": pan(at(double, -23))},
        "one voice alone": {"lead": pan(lead)},
    }


def windows(total):
    """Where each window starts; the last one ends where the sound does."""
    if total <= WINDOW:
        return [0]
    return sorted({min(s, total - WINDOW) for s in range(0, total, STEP)})


def split(parts, separate):
    """What each part leaves in the backing stem and in the lead stem.

    separate(mix, parts) splits one window of the mix and returns, for each
    part, (its share of the backing stem, its share of the lead stem).
    """
    total = next(iter(parts.values())).shape[1]
    fade, weight = np.hamming(WINDOW), np.zeros(total)
    out = {name: (np.zeros((2, total)), np.zeros((2, total))) for name in parts}
    for start in windows(total):
        piece = {name: np.pad(x[:, start:start + WINDOW], ((0, 0), (0, max(0, WINDOW - total)))) for name, x in parts.items()}
        length = min(WINDOW, total)
        for name, shares in separate(sum(piece.values()), piece).items():
            for whole, share in zip(out[name], shares):
                whole[:, start:start + length] += (share * fade)[:, :length]
        weight[start:start + length] += fade[:length]
    return {name: tuple(x / weight for x in shares) for name, shares in out.items()}


def model(cache, threads):
    import torch
    import yaml
    from safetensors.torch import load_file

    sys.path.insert(0, str(cache / "code"))
    from musetric_toolkit.separate_audio.roformer.lead_backing_roformer import (
        LeadBackingRoformer,
    )

    if threads:
        torch.set_num_threads(threads)
    net = LeadBackingRoformer(**yaml.safe_load((cache / "config.yaml").read_text())["model"]).eval()
    net.load_state_dict(load_file(cache / "model.safetensors"))

    @torch.inference_mode()
    def separate(mix, parts):
        def spectrum(x):
            return net.encode_stft(torch.from_numpy(np.asarray(x, np.float32))[None])

        masks = net.net_forward(spectrum(mix))
        shares = {}
        for name, x in parts.items():
            waves = net.istft_stems(torch.cat(net.stem_spectra(spectrum(x), masks), 1), x.shape[1])[0].numpy()
            shares[name] = (waves[1], waves[0] - waves[1])  # the lead is the vocals less the backing
        return shares
    return separate


def memory():
    """The most memory used so far, in words; nothing on Windows, which can't say."""
    try:
        import resource
    except ImportError:
        return ""
    unit = 1024 ** 3 if sys.platform == "darwin" else 1024 ** 2  # macOS counts bytes, Linux kB
    return f", {resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / unit:.1f} GB of memory at most"


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--cache", type=Path, default=Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / "riffkit-measure" / "backing-vocals")
    parser.add_argument("--cases", help="only the cases with this in their name")
    parser.add_argument("--threads", type=int, default=0)
    args = parser.parse_args()
    fetch(args.cache)
    chosen = {name: parts for name, parts in cases(args.cache).items() if not args.cases or args.cases in name}
    if not chosen:
        sys.exit("No case has that in its name.")
    separate = model(args.cache, args.threads)

    margins, began = {}, time.time()
    for name, parts in chosen.items():
        shares = split(parts, separate)
        vocals = sum(x for part, x in parts.items() if part != "instruments")
        backing = sum(b for b, _ in shares.values())
        print(f"\n{name}")
        print(f"  the backing stem is {-db(rms(backing), rms(vocals)):.1f} dB under the vocals")
        for part, x in parts.items():
            in_backing, in_lead = (db(rms(s), rms(x)) for s in shares[part])
            print(f"  {part}: {in_backing:+.1f} dB of it in the backing stem, {in_lead:+.1f} dB in the lead stem")
        if "backing" in parts:
            margins[name] = db(rms(shares["backing"][0]), rms(shares["lead"][0]))
            before = db(rms(parts["backing"]), rms(parts["lead"]))
            print(f"  backing above the leaked lead: {margins[name]:+.1f} dB (in the mix: {before:+.1f} dB)")
        sys.stdout.flush()
    minutes = len(chosen) * SECONDS / 60
    print(f"\n{(time.time() - began) / minutes:.0f} s for each minute of music{memory()}")
    if all(name in margins for name in EASIEST):
        worst = min(margins[name] for name in EASIEST)
        print(f"{'YES' if worst >= CLEARLY else 'NO'}: on the easiest mixes the backing is at least {worst:.1f} dB above the leaked lead; {CLEARLY} dB was asked for")


if __name__ == "__main__":
    main()
