import importlib.util
import re
import shutil
import subprocess
from pathlib import Path

import pytest

yaml = pytest.importorskip("yaml")

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("render_demo", ROOT / "scripts" / "render_demo.py")
demo = importlib.util.module_from_spec(spec)
spec.loader.exec_module(demo)


def _can_render() -> bool:
    if not (shutil.which("ffmpeg") and shutil.which("ffprobe")):
        return False
    decoders = subprocess.run(["ffmpeg", "-hide_banner", "-decoders"],
                              capture_output=True, text=True).stdout
    try:
        demo.find_font(500), demo.find_font(600)
    except demo.DemoError:
        return False
    return "librsvg" in decoders


needs_ffmpeg = pytest.mark.skipif(
    not _can_render(), reason="needs ffmpeg with librsvg, and the Inter font")

# Every kind of shot, in 8 seconds. The stand-in stems are sine waves:
# vocals 880 Hz, other 440 Hz; the take is 330 Hz.
SHORT = """
clips: x
output: x.mp4
song: x
stems: x
shots:
  - {id: title, card: title, seconds: 1}
  - {id: screen, clip: a.webm, start: 0.5, seconds: 3, caption: "It's 100%: a, b; c", sound: stems,
     song_at: 1, sound_delay: 1, mute: [{track: Other, from: 2}]}
  - {id: phone, clip: b.webm, phone: p.mp4, seconds: 1, speed: 2, crop: [0, 0, 0.5, 0.5],
     sound: song, gain: -8}
  - {id: take, clip: t.mp4, seconds: 2, sound: clip}
  - {id: end, card: end, seconds: 1, lines: [one, two]}
"""


def _write(tmp_path, text):
    path = tmp_path / "shots.yaml"
    path.write_text(text, encoding="utf-8")
    return path


def _level(video, start, hz):
    """Mean level of one tone over 0.6 s, in dB."""
    log = subprocess.run(
        ["ffmpeg", "-hide_banner", "-nostdin", "-ss", str(start), "-t", "0.6", "-i", str(video),
         "-vn", "-af", f"bandpass=f={hz}:width_type=h:w=20,volumedetect", "-f", "null", "-"],
        capture_output=True, text=True).stderr
    return float(re.search(r"mean_volume: (\S+) dB", log).group(1))


def test_the_real_shot_list_is_valid_and_two_minutes_long():
    doc = demo.load_shots(demo.SHOTS_FILE)
    assert sum(s["seconds"] for s in doc["shots"]) == 120


def test_shot_list_mistakes_are_all_reported(tmp_path):
    bad = _write(tmp_path, """
shots:
  - {id: a, seconds: 2, clip: a.webm, card: title}
  - {id: b, seconds: 2, clip: b.webm, sound: loud}
  - {id: c, seconds: 2, clip: c.webm, caption: "%s"}
""" % ("x" * 100))
    with pytest.raises(demo.DemoError) as e:
        demo.load_shots(bad)
    for part in ("a: needs either", "b: sound must be", "c: caption is 100"):
        assert part in str(e.value)


def test_a_caption_stays_until_the_next_one():
    shot = {"seconds": 10, "caption": [{"at": 0, "text": "one"}, {"at": 4, "text": "two"}]}
    assert [(c["from"], c["to"]) for c in demo.captions(shot)] == [(0, 4), (4, 10)]


def test_refuses_to_write_into_the_repository(capsys):
    assert demo.main(["--dummy", "--output", str(ROOT / "docs" / "demo" / "x.mp4")]) == 1
    if shutil.which("ffmpeg"):
        assert "outside the repository" in capsys.readouterr().err


@needs_ffmpeg
def test_renders_stand_in_clips_with_the_sound_in_the_right_places(tmp_path):
    video = tmp_path / "out.mp4"
    assert demo.main([str(_write(tmp_path, SHORT)), "--dummy", "--output", str(video)]) == 0
    info = demo.probe(video)
    assert info["video"] and info["audio"]
    assert info["duration"] == pytest.approx(8, abs=0.05)
    # screen runs from 1 s to 4 s; its sound starts at 2 s, Other is muted at 3 s.
    assert _level(video, 1.2, 440) < -60
    guitar_before, guitar_after = _level(video, 2.2, 440), _level(video, 3.2, 440)
    assert guitar_after < guitar_before - 20
    assert _level(video, 3.2, 880) == pytest.approx(_level(video, 2.2, 880), abs=2)
    assert _level(video, 5.5, 330) > -40  # the take's own sound
    assert _level(video, 7.2, 330) < -60  # end card


@needs_ffmpeg
def test_check_reports_every_missing_short_or_silent_clip(tmp_path):
    doc = demo.make_dummies(demo.load_shots(_write(tmp_path, SHORT)), tmp_path / "clips")
    assert demo.check(doc) == []
    (tmp_path / "clips" / "p.mp4").unlink()
    doc["shots"][1]["seconds"] = 60
    doc["shots"][3]["clip"] = "a.webm"  # silent, like a Spectacle recording
    problems = "\n".join(demo.check(doc))
    assert "phone p.mp4: not found" in problems
    assert "clip a.webm: 4.5 s long, but the shot uses 0.5 to 60.5 s" in problems
    assert "take: sound a.webm: has no audio" in problems


def test_check_still_lists_clips_when_the_stems_are_missing(tmp_path):
    doc = demo.load_shots(_write(tmp_path, SHORT))
    doc.update(clips=str(tmp_path), stems=str(tmp_path / "none"), song=str(tmp_path / "s.wav"))
    problems = "\n".join(demo.check(doc))
    assert "No stems folder" in problems and "screen: clip a.webm: not found" in problems
