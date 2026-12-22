#!/usr/bin/env python3
"""
Cut the demo clips into the 2-minute video, with captions and brand cards.

    python scripts/render_demo.py --dummy     # stand-in clips, to see the cut
    python scripts/render_demo.py --check     # are my clips there, long enough?
    python scripts/render_demo.py --stills    # first frame of each shot, as PNG
    python scripts/render_demo.py             # the video

Everything about the cut (order, lengths, captions, sound) is in
docs/demo/shots.yaml; docs/demo/script.md explains how to record the clips.
Needs ffmpeg and ffprobe, and the Inter font.

Spectacle records no sound, so a screen clip's sound is rebuilt from the
song's own stems: ``song_at`` is REAPER's position when the music starts,
and ``mute`` drops a track out at the moment it is muted on screen.

Clips and the finished video stay outside the repository.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import reaper_project  # noqa: E402

SHOTS_FILE = ROOT / "docs" / "demo" / "shots.yaml"
CARD_SVG = ROOT / "brand" / "exports" / "svg" / "card-1280x640.svg"
WORDMARK_SVG = ROOT / "brand" / "master" / "riffkit-wordmark-dark.svg"

# The OAT family palette (oat-tools/tools/brand-kit/brandlib.py, brand/notes.txt).
INK = "0x1E2226"
LIMESTONE = "0xF4F1EA"
MIST = "0x9AA0A6"
AMP_LIGHT = "0xE8A39A"
BRASS_LIGHT = "0xD9A93A"

W, H, FPS, RATE = 1920, 1080, 30, 48000
# The picture sits above a caption strip, so a caption never covers
# REAPER's transport or the lyrics. (x, y, width, height)
MAIN = (107, 0, 1706, 960)
# With a phone recording beside it.
MAIN_WITH_PHONE = (40, 105, 1334, 750)
PHONE = (1414, 0, 466, 960)
CAPTION_SIZE = 42
CAPTION_MAX = 72  # characters that fit on the one caption line
LOUDNESS = -14    # LUFS, what YouTube plays at
EDGE_FADE = 0.03  # seconds; stops clicks where shots meet

BRAND_KIT = Path("~/dev/oat-tools/tools/brand-kit")


class DemoError(Exception):
    """Something the person can fix: shown without a traceback."""


# --- the shot list -----------------------------------------------------------

def load_shots(path: Path) -> dict:
    doc = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    problems = []
    seen = set()
    for shot in doc["shots"]:
        sid = shot.get("id", "?")
        if sid in seen:
            problems.append(f"{sid}: two shots have this id")
        seen.add(sid)
        if not shot.get("seconds", 0) > 0:
            problems.append(f"{sid}: needs seconds above 0")
        if ("clip" in shot) == ("card" in shot):
            problems.append(f"{sid}: needs either a clip or a card")
        if shot.get("card", "title") not in ("title", "end"):
            problems.append(f"{sid}: card must be title or end")
        if shot.get("sound", "none") not in ("none", "clip", "song", "stems", "file"):
            problems.append(f"{sid}: sound must be none, clip, song, stems or file")
        if shot.get("sound") == "clip" and "clip" not in shot:
            problems.append(f"{sid}: a card has no sound of its own")
        if shot.get("sound") == "file" and not shot.get("sound_file"):
            problems.append(f"{sid}: sound: file needs a sound_file")
        for cap in captions(shot):
            if len(cap["text"]) > CAPTION_MAX:
                problems.append(f"{sid}: caption is {len(cap['text'])} characters, "
                                f"{CAPTION_MAX} fit: {cap['text']!r}")
            if not cap["from"] < cap["to"] <= shot.get("seconds", 0):
                problems.append(f"{sid}: caption runs outside the shot: {cap['text']!r}")
    if problems:
        raise DemoError("Fix the shot list:\n  " + "\n  ".join(problems))
    return doc


def captions(shot: dict) -> list[dict]:
    """[{from, to, text}]: each caption stays until the next one starts."""
    given = shot.get("caption") or []
    if isinstance(given, str):
        given = [{"at": 0, "text": given}]
    starts = [float(c.get("at", 0)) for c in given]
    ends = starts[1:] + [float(shot.get("seconds", 0))]
    return [{"from": s, "to": e, "text": str(c["text"])}
            for c, s, e in zip(given, starts, ends)]


def expand(path) -> Path:
    return Path(os.path.expandvars(str(path))).expanduser()


def frames(shot: dict) -> int:
    return round(float(shot["seconds"]) * FPS)


# --- ffmpeg helpers ------------------------------------------------------------

def run(cmd: list, cwd: Path | None = None) -> str:
    result = subprocess.run([str(c) for c in cmd], cwd=cwd, capture_output=True, text=True,
                            encoding="utf-8", errors="replace")
    if result.returncode != 0:
        raise DemoError(f"{cmd[0]} failed:\n{result.stderr.strip()[-3000:]}")
    return result.stderr


def ffmpeg(*args, cwd: Path | None = None) -> str:
    return run(["ffmpeg", "-hide_banner", "-nostdin", "-y", *args], cwd=cwd)


def probe(path: Path) -> dict:
    """{duration, video, audio} of a media file."""
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "stream=codec_type:format=duration",
         "-of", "json", str(path)], capture_output=True, text=True)
    if out.returncode != 0:
        raise DemoError(f"Can't read {path}: {out.stderr.strip()}")
    doc = json.loads(out.stdout)
    kinds = {s.get("codec_type") for s in doc.get("streams", [])}
    return {"duration": float(doc.get("format", {}).get("duration") or 0),
            "video": "video" in kinds, "audio": "audio" in kinds}


def find_font(weight: int) -> Path:
    """Inter from the OAT brand kit (BRAND_KIT, or its usual place), else the system's."""
    kit = expand(os.environ.get("BRAND_KIT", BRAND_KIT)) / ".fonts" / f"inter-{weight}.ttf"
    if kit.exists():
        return kit
    if shutil.which("fc-match"):
        style = {500: "Medium", 600: "SemiBold"}[weight]
        out = subprocess.run(["fc-match", "-f", "%{family}|%{file}", f"Inter:style={style}"],
                             capture_output=True, text=True).stdout
        family, _, file = out.partition("|")
        if "Inter" in family.split(",") and file:
            return Path(file)
    raise DemoError("The Inter font is missing. Install it (sudo apt install fonts-inter) "
                    "or set BRAND_KIT to the oat-tools brand-kit folder.")


# --- checking the clips --------------------------------------------------------

def picture_needs(shot: dict, doc: dict) -> list[tuple[str, Path, float, float, str]]:
    """Clips a shot shows: (label, file, from second, seconds, video|audio)."""
    clips = expand(doc["clips"])
    seconds = float(shot["seconds"])
    needs = []
    if "clip" in shot:
        needs.append(("clip", clips / shot["clip"], float(shot.get("start", 0)),
                      seconds * float(shot.get("speed", 1)), "video"))
    if "phone" in shot:
        needs.append(("phone", clips / shot["phone"], float(shot.get("phone_start", 0)),
                      seconds, "video"))
    return needs


def sound_needs(shot: dict, doc: dict) -> list[tuple[str, Path, float, float, str]]:
    """The same, for the files a shot's sound comes from."""
    seconds = float(shot["seconds"])
    if shot.get("sound") == "clip":
        return [("sound", expand(doc["clips"]) / shot["clip"], float(shot.get("start", 0)),
                 seconds, "audio")]
    length = seconds - float(shot.get("sound_delay", 0))
    return [("sound", path, float(shot.get("song_at", 0)), length, "audio")
            for path in sound_files(shot, doc).values()]


def sound_files(shot: dict, doc: dict) -> dict[str, Path]:
    """Track name -> file for the shot's sound, when it isn't the clip's own."""
    sound = shot.get("sound", "none")
    if sound == "song":
        return {"Song": expand(doc["song"])}
    if sound == "file":
        return {"File": expand(doc["clips"]) / shot["sound_file"]}
    if sound == "stems":
        stems_dir = expand(doc["stems"])
        if not stems_dir.is_dir():
            raise DemoError(f"No stems folder: {stems_dir}")
        stems = reaper_project.match_stem_files(stems_dir)  # as on REAPER's tracks
        if not stems:
            raise DemoError(f"No stems in {stems_dir}")
        for m in shot.get("mute", []):
            if m["track"] not in stems:
                raise DemoError(f"{shot['id']}: no {m['track']} track to mute "
                                f"(the project has {', '.join(stems)})")
        return stems
    return {}


def check(doc: dict) -> list[str]:
    """Every problem with the files the shot list names, not just the first."""
    problems = []
    for shot in doc["shots"]:
        needs = picture_needs(shot, doc)
        try:
            needs += sound_needs(shot, doc)
        except DemoError as e:
            problems.append(str(e))
        for label, path, start, seconds, kind in needs:
            where = f"{shot['id']}: {label} {path.name}"
            if not path.exists():
                problems.append(f"{where}: not found ({path})")
                continue
            try:
                info = probe(path)
            except DemoError as e:
                problems.append(f"{where}: {e}")
                continue
            if not info[kind]:
                problems.append(f"{where}: has no {kind}")
            elif info["duration"] + 0.05 < start + seconds:
                problems.append(f"{where}: {info['duration']:.1f} s long, but the shot uses "
                                f"{start:.1f} to {start + seconds:.1f} s")
    return list(dict.fromkeys(problems))  # a missing stems folder: say it once


# --- one shot ------------------------------------------------------------------

def _fit(box: tuple[int, int, int, int]) -> str:
    """Scale to fit inside box, never stretched, centred on ink."""
    _, _, w, h = box
    return (f"scale={w}:{h}:force_original_aspect_ratio=decrease:force_divisible_by=2"
            f":flags=lanczos:out_color_matrix=bt709:out_range=tv,setsar=1,"
            f"pad={w}:{h}:(ow-iw)/2:(oh-ih)/2:color={INK}")


def _text(name: str, text: str, work: Path, font: str, size: int, color: str,
          x: str, y: str, between: tuple[float, float] | None = None) -> str:
    """A drawtext filter; the text goes through a file, so nothing needs escaping."""
    (work / name).write_text(text, encoding="utf-8")
    out = (f"drawtext=fontfile={font}:textfile={name}:expansion=none:fontsize={size}"
           f":fontcolor={color}:x={x}:y={y}")
    if between:
        out += f":enable='gte(t,{between[0]:.3f})*lt(t,{between[1]:.3f})'"
    return out


def _crop(shot: dict) -> str:
    """crop: [x, y, width, height] as parts of the frame, to zoom in on one area."""
    if "crop" not in shot:
        return ""
    x, y, w, h = (float(v) for v in shot["crop"])
    return f"crop=iw*{w}:ih*{h}:iw*{x}:ih*{y},"


def video_graph(shot: dict, doc: dict, work: Path) -> tuple[list, str]:
    """(ffmpeg inputs, filter graph ending in [v]) for a shot's picture."""
    seconds = float(shot["seconds"])
    base = f"color=c={INK}:s={W}x{H}:r={FPS}:d={seconds + 1}"
    sid = shot["id"]
    tail = []

    if shot.get("card") == "title":
        inputs = ["-loop", "1", "-r", FPS, "-t", seconds + 1, "-i", work / "card.png"]
        graph = f"{base}[bg];[0:v]format=gbrp[c];[bg][c]overlay=(W-w)/2:(H-h)/2[p];[p]"
        tail.append("fade=t=in:st=0:d=0.5")
    elif shot.get("card") == "end":
        inputs = ["-loop", "1", "-r", FPS, "-t", seconds + 1, "-i", work / "wordmark.png"]
        graph = f"{base}[bg];[bg][0:v]overlay=(W-w)/2:190[p];[p]"
        styles = [(56, LIMESTONE), (36, MIST), (36, MIST), (30, BRASS_LIGHT)]
        y = 560
        for i, line in enumerate(shot.get("lines", [])):
            size, color = styles[min(i, len(styles) - 1)]
            tail.append(_text(f"{sid}-line{i}.txt", line, work, "inter-500.ttf", size, color,
                              "(w-tw)/2", str(y)))
            y += size + 34
        tail.append(f"fade=t=out:st={seconds - 1}:d=1")
    else:
        clips = expand(doc["clips"])
        speed = float(shot.get("speed", 1))
        inputs = ["-ss", shot.get("start", 0), "-i", clips / shot["clip"]]
        box = MAIN_WITH_PHONE if "phone" in shot else MAIN
        graph = (f"{base}[bg];[0:v]setpts=(PTS-STARTPTS)/{speed},fps={FPS},"
                 f"{_crop(shot)}{_fit(box)}[m];[bg][m]overlay={box[0]}:{box[1]}[p];")
        if "phone" in shot:
            inputs += ["-ss", shot.get("phone_start", 0), "-i", clips / shot["phone"]]
            graph += (f"[1:v]setpts=PTS-STARTPTS,fps={FPS},{_fit(PHONE)}[ph];"
                      f"[p][ph]overlay={PHONE[0]}:{PHONE[1]}[p2];[p2]")
        else:
            graph += "[p]"

    for i, cap in enumerate(captions(shot)):
        when = (cap["from"], cap["to"])
        tail.append(f"drawbox=x={MAIN[0]}:y=994:w=8:h=52:color={AMP_LIGHT}:t=fill"
                    f":enable='gte(t,{when[0]:.3f})*lt(t,{when[1]:.3f})'")
        # y_align=font: the same baseline whatever letters a caption has.
        tail.append(_text(f"{sid}-cap{i}.txt", cap["text"], work, "inter-600.ttf", CAPTION_SIZE,
                          LIMESTONE, str(MAIN[0] + 32), "996", when) + ":y_align=font")
    tail.append("format=yuv420p")
    return inputs, graph + ",".join(tail) + "[v]"


def audio_graph(shot: dict, doc: dict, first_input: int) -> tuple[list, str]:
    """(ffmpeg inputs, filter graph ending in [a]) for a shot's sound."""
    seconds = float(shot["seconds"])
    sound = shot.get("sound", "none")
    fmt = f"aresample={RATE},aformat=sample_fmts=fltp:channel_layouts=stereo"
    if sound == "none":
        return [], f"anullsrc=r={RATE}:cl=stereo,atrim=duration={seconds}[a]"

    delay = float(shot.get("sound_delay", 0))
    if sound == "clip":
        files, at = {"Clip": expand(doc["clips"]) / shot["clip"]}, float(shot.get("start", 0))
        delay = 0.0
    else:
        files, at = sound_files(shot, doc), float(shot.get("song_at", 0))

    inputs, parts, labels = [], [], []
    for i, (track, path) in enumerate(files.items()):
        inputs += ["-ss", at, "-t", seconds - delay, "-i", path]
        chain = [fmt, "asetpts=PTS-STARTPTS"]
        if delay:
            chain.append(f"adelay={round(delay * 1000)}:all=1")
        for m in shot.get("mute", []) if sound == "stems" else []:
            if m["track"] == track:
                end = float(m.get("to", seconds))
                chain.append(f"volume=0:enable='gte(t,{float(m['from'])})*lt(t,{end})'")
        parts.append(f"[{first_input + i}:a]{','.join(chain)}[s{i}];")
        labels.append(f"[s{i}]")
    out_at = float(shot.get("fade_out", EDGE_FADE))
    # normalize=0: stems add up to the song; the default would turn each down.
    parts.append(f"{''.join(labels)}amix=inputs={len(files)}:normalize=0:duration=longest,"
                 f"volume={float(shot.get('gain', 0))}dB,apad,atrim=duration={seconds},"
                 f"afade=t=in:d={EDGE_FADE},afade=t=out:st={seconds - out_at}:d={out_at}[a]")
    return inputs, "".join(parts)


def render_shot(shot: dict, doc: dict, work: Path, out: Path, draft: bool) -> None:
    v_in, v_graph = video_graph(shot, doc, work)
    a_in, a_graph = audio_graph(shot, doc, first_input=v_in.count("-i"))
    ffmpeg("-v", "error", *v_in, *a_in, "-filter_complex", f"{v_graph};{a_graph}",
           "-map", "[v]", "-map", "[a]", "-frames:v", frames(shot),
           "-t", f"{frames(shot) / FPS:.6f}",
           "-c:v", "libx264", "-preset", "ultrafast" if draft else "slow",
           "-crf", 28 if draft else 17, "-video_track_timescale", 15360,
           "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
           "-color_range", "tv", "-c:a", "pcm_s24le", "-ar", RATE, out, cwd=work)
    if not probe(out)["video"]:
        raise DemoError(f"{shot['id']}: rendered no picture")


# --- the whole video -------------------------------------------------------------

def measure_loudness(path: Path) -> dict | None:
    """loudnorm's first pass; None when there is nothing to hear."""
    log = ffmpeg("-i", path, "-vn", "-af",
                 f"loudnorm=I={LOUDNESS}:TP=-1.5:LRA=11:print_format=json", "-f", "null", "-")
    found = re.search(r"\{[^{}]*\"input_i\"[^{}]*\}", log)
    m = json.loads(found.group(0)) if found else {}
    if not m or "inf" in m["input_i"] or "inf" in m["target_offset"]:
        return None
    return m


def render(doc: dict, output: Path, draft: bool = False, out=print) -> Path:
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="riffkit-demo-") as tmp:
        work = Path(tmp)
        for weight in (500, 600):
            shutil.copyfile(find_font(weight), work / f"inter-{weight}.ttf")
        ffmpeg("-v", "error", "-width", W, "-height", W // 2, "-i", CARD_SVG, work / "card.png")
        ffmpeg("-v", "error", "-width", 720, "-height", 720, "-i", WORDMARK_SVG,
               work / "wordmark.png")
        parts = []
        for shot in doc["shots"]:
            out(f"  {shot['id']}  ({shot['seconds']} s)")
            part = work / f"part-{len(parts):02d}.mov"
            render_shot(shot, doc, work, part, draft)
            parts.append(part)
        (work / "parts.txt").write_text("".join(f"file '{p.name}'\n" for p in parts))
        joined = work / "joined.mov"
        ffmpeg("-v", "error", "-f", "concat", "-safe", "0", "-i", "parts.txt", "-c", "copy",
               joined, cwd=work)
        m = measure_loudness(joined)
        norm = []
        if m:
            norm = ["-af", f"loudnorm=I={LOUDNESS}:TP=-1.5:LRA=11:linear=true"
                           f":measured_I={m['input_i']}:measured_TP={m['input_tp']}"
                           f":measured_LRA={m['input_lra']}:measured_thresh={m['input_thresh']}"
                           f":offset={m['target_offset']}"]
        ffmpeg("-v", "error", "-i", joined, "-c:v", "copy", *norm, "-c:a", "aac", "-b:a", "256k",
               "-ar", RATE, "-movflags", "+faststart", output)
    return output


def write_stills(doc: dict, folder: Path, out=print) -> None:
    """The first frame each shot uses, to read REAPER's position from (song_at)."""
    folder.mkdir(parents=True, exist_ok=True)
    clips = expand(doc["clips"])
    for shot in doc["shots"]:
        for key, start in (("clip", "start"), ("phone", "phone_start")):
            if key in shot and (clips / shot[key]).exists():
                png = folder / f"{shot['id']}-{key}.png"
                ffmpeg("-v", "error", "-ss", shot.get(start, 0), "-i", clips / shot[key],
                       "-frames:v", "1", "-update", "1", png)
                out(f"  {png}")


# --- stand-in clips ----------------------------------------------------------------

def make_dummies(doc: dict, folder: Path) -> dict:
    """Test-pattern clips and sine-wave stems for the whole shot list; returns
    the shot list pointed at them. Screen clips are silent, like Spectacle's."""
    folder.mkdir(parents=True, exist_ok=True)
    stems = folder / "stems"
    stems.mkdir(exist_ok=True)
    doc = {**doc, "clips": str(folder), "stems": str(stems), "song": str(folder / "song.wav")}

    needed: dict[str, float] = {}
    phones, with_sound, song_length = set(), set(), 1.0
    for shot in doc["shots"]:
        seconds = float(shot["seconds"])
        if "clip" in shot:
            end = float(shot.get("start", 0)) + seconds * float(shot.get("speed", 1))
            needed[shot["clip"]] = max(needed.get(shot["clip"], 0), end)
        if "phone" in shot:
            phones.add(shot["phone"])
            end = float(shot.get("phone_start", 0)) + seconds
            needed[shot["phone"]] = max(needed.get(shot["phone"], 0), end)
        if shot.get("sound") == "clip":
            with_sound.add(shot["clip"])
        if shot.get("sound") in ("song", "stems", "file"):
            song_length = max(song_length, float(shot.get("song_at", 0)) + seconds)

    for name, seconds in needed.items():
        size = "270x600" if name in phones else "960x540"
        codec = (["-c:v", "libvpx", "-deadline", "realtime", "-cpu-used", "8", "-b:v", "2M",
                  "-c:a", "libopus"] if name.endswith(".webm")
                 else ["-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p"])
        sound = (["-f", "lavfi", "-i", "sine=f=330:r=48000"] if name in with_sound else [])
        ffmpeg("-v", "error", "-f", "lavfi", "-i", f"testsrc2=s={size}:r=30", *sound,
               "-t", seconds + 1, *codec, folder / name)

    notes = {"vocals": 880, "drums": 110, "bass": 55, "other": 440}
    for name, hz in notes.items():
        ffmpeg("-v", "error", "-f", "lavfi", "-i", f"sine=f={hz}:r=44100", "-t", song_length + 1,
               "-af", "volume=0.8", "-ac", "2", stems / f"{name}.wav")
    ffmpeg("-v", "error", *(a for n in notes for a in ("-i", stems / f"{n}.wav")),
           "-filter_complex", "amix=inputs=4:normalize=0", folder / "song.wav")
    for shot in doc["shots"]:
        if shot.get("sound") == "file":
            shutil.copyfile(folder / "song.wav", folder / shot["sound_file"])
    return doc


# --- command line --------------------------------------------------------------------

def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Cut the demo clips into the 2-minute video")
    ap.add_argument("shots", nargs="?", type=Path, default=SHOTS_FILE,
                    help="shot list (default: docs/demo/shots.yaml)")
    ap.add_argument("--output", type=Path, help="the video to write (default: from the shot list)")
    ap.add_argument("--draft", action="store_true", help="faster, rougher picture")
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="check the clips and stop")
    mode.add_argument("--stills", action="store_true",
                      help="write the first frame of each shot as a PNG and stop")
    mode.add_argument("--dummy", action="store_true",
                      help="make stand-in clips and render those instead of yours")
    args = ap.parse_args(argv)
    try:
        for tool in ("ffmpeg", "ffprobe"):
            if not shutil.which(tool):
                raise DemoError(f"{tool} is not installed")
        doc = load_shots(args.shots)
        output = (args.output or expand(doc["output"])).expanduser().resolve()
        if output.is_relative_to(ROOT):
            raise DemoError(f"Write the video outside the repository, not to {output}")
        total = sum(frames(s) for s in doc["shots"]) / FPS
        print(f"{len(doc['shots'])} shots, {int(total // 60)}:{total % 60:04.1f}")

        if args.dummy:
            if not args.output:
                output = output.with_name(output.stem + "-dummy.mp4")
            with tempfile.TemporaryDirectory(prefix="riffkit-dummy-") as tmp:
                print("Making stand-in clips")
                doc = make_dummies(doc, Path(tmp))
                print("Rendering")
                render(doc, output, draft=True)
            print(f"Video -> {output}")
            return 0
        if args.stills:
            write_stills(doc, output.parent / "stills")
            return 0
        problems = check(doc)
        if problems:
            raise DemoError("Not ready to render:\n  " + "\n  ".join(problems))
        print("All clips are there and long enough")
        if args.check:
            return 0
        render(doc, output, draft=args.draft)
        print(f"Video -> {output}")
        return 0
    except DemoError as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
