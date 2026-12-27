"""Loop, line and speed math in karaoke-display/remote.html, run with Node.

The page keeps that math in <script id="loop-math">; these tests run that
script under Node and check the results. Skipped when Node isn't installed.
"""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

PAGE = Path(__file__).resolve().parent.parent / "karaoke-display" / "remote.html"
NODE = shutil.which("node")

pytestmark = pytest.mark.skipif(NODE is None, reason="Node is needed to run the page's JavaScript")


def math_script() -> str:
    m = re.search(r'<script id="loop-math">(.*?)</script>', PAGE.read_text(encoding="utf-8"), re.S)
    assert m, "remote.html has no <script id=\"loop-math\">"
    return m.group(1)


def js(expression: str):
    """Evaluate a JavaScript expression after the page's math script."""
    program = math_script() + f"\nprocess.stdout.write(JSON.stringify({expression}));\n"
    result = subprocess.run([NODE, "-e", program], capture_output=True, text=True, encoding="utf-8", timeout=30)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


# Made-up line times.
LINES = "[{start: 10, end: 14}, {start: 15, end: 19.5}, {start: 25, end: 28}]"


def test_speed_steps_by_five_percent_between_25_and_150():
    assert js("[stepRate(1, -1), stepRate(1, 1), stepRate(0.95, 1)]") == [0.95, 1.05, 1]
    assert js("[stepRate(0.5, -1), stepRate(0.25, -1), stepRate(1.5, 1)]") == [0.45, 0.25, 1.5]
    assert js("Array.from({length: 17}, (_, i) => i).reduce((r) => stepRate(r, -1), 1)") == 0.25
    assert js("[rateLabel(0.9), rateLabel(1), rateLabel(1.15)]") == ["90%", "100%", "115%"]


def test_time_and_loop_labels():
    assert js("[formatTime(0), formatTime(72.9), formatTime(605)]") == ["0:00", "1:12", "10:05"]
    assert js("loopLabel({start: 72, end: 84})") == "Looping 1:12 to 1:24"
    assert js("loopLabel(null)") == "No loop"


def test_ab_loop_in_either_order_and_not_on_one_spot():
    assert js("abLoop(72, 84)") == {"start": 72, "end": 84}
    assert js("abLoop(84, 72)") == {"start": 72, "end": 84}
    assert js("abLoop(72, 72.05)") is None


def test_line_playing_now():
    assert js(f"[lineAt({LINES}, 5), lineAt({LINES}, 10), lineAt({LINES}, 14.5), lineAt({LINES}, 40)]") == [0, 0, 0, 2]
    assert js(f"lineAt({LINES}, 15.2)") == 1
    assert js("lineAt([], 3)") == -1


def test_line_loop_runs_from_first_start_to_last_end():
    assert js(f"lineLoop({LINES}, 1, 1)") == {"start": 15, "end": 19.5}
    assert js(f"lineLoop({LINES}, 0, 2)") == {"start": 10, "end": 28}


def test_loop_this_line_stops_in_the_gap_and_keeps_the_last_word():
    """A looked-up line, from lyrics.json as riffkit writes it to the loop REAPER gets."""
    import numpy as np

    import lyrics_source as ls
    segments = ls.lrc_to_segments("[00:05.00] the blue kettle\n[00:10.00] walk home", 14.0)
    levels = np.full(1400, -70.0)
    levels[500:700] = levels[1000:1200] = -20.0  # sung 5 to 7 s and 10 to 12 s, a 3 s gap between
    # Whisper cut "kettle" short, at 6.3 s.
    heard = {"segments": [{"words": [{"word": " kettle", "start": 6.0, "end": 6.3},
                                     {"word": " home", "start": 11.0, "end": 12.0}]}]}
    before = f"linesFromDoc({json.dumps({'segments': segments})})"
    assert js(f"lineLoop({before}, 0, 0)") == {"start": 5, "end": 10}
    segments, _ = ls.end_lines_with_last_word(segments, heard, levels)
    lines = f"linesFromDoc({json.dumps({'segments': segments})})"
    assert js(f"lineLoop({lines}, 0, 0)") == {"start": 5, "end": 7}
    assert js(f"lineLoop({lines}, 0, 1)") == {"start": 5, "end": 12}


def test_plus_and_minus_line_stay_within_the_song_and_keep_one_line():
    assert js(f"addLine({LINES}, {{first: 0, last: 0}})") == {"first": 0, "last": 1}
    assert js(f"addLine({LINES}, {{first: 1, last: 2}})") == {"first": 1, "last": 2}
    assert js("removeLine({first: 1, last: 2})") == {"first": 1, "last": 1}
    assert js("removeLine({first: 1, last: 1})") == {"first": 1, "last": 1}


def test_lines_from_lyrics_json_skip_empty_lines_and_sort():
    doc = {"segments": [
        {"start": 9, "end": 12, "text": " second"},
        {"start": 2, "end": 5, "text": " first"},
        {"start": 6, "end": 7, "text": "  "},
    ]}
    assert js(f"linesFromDoc({json.dumps(doc)})") == [{"start": 2, "end": 5}, {"start": 9, "end": 12}]


def test_mute_buttons_only_for_tracks_the_project_has():
    four = "[{index: 0, name: 'Vocals'}, {index: 1, name: 'Lyrics'}, {index: 2, name: 'Drums'}, " \
           "{index: 3, name: 'Bass'}, {index: 4, name: 'Other'}, {index: 5, name: 'Original'}]"
    assert [b["label"] for b in js(f"muteButtons({four})")] == [
        "Vocals", "Drums", "Bass", "Other", "Original mix"]


def test_click_has_a_button_before_the_original():
    tracks = "[{index: 1, name: 'Drums'}, {index: 2, name: 'Original'}, {index: 3, name: 'Click'}]"
    assert js(f"muteButtons({tracks})") == [
        {"index": 1, "label": "Drums"}, {"index": 3, "label": "Click"}, {"index": 2, "label": "Original mix"}]


def test_a_second_original_has_a_button_too():  # from a song added to a project
    tracks = "[{index: 1, name: 'Original'}, {index: 2, name: 'Original 2'}]"
    assert [b["label"] for b in js(f"muteButtons({tracks})")] == ["Original mix", "Original mix 2"]


def test_count_in_only_in_a_project_with_a_click_track():
    assert js("hasCountIn([{name: 'Drums'}, {name: 'Click'}])") is True
    assert js("hasCountIn([{name: 'Drums'}, {name: 'Click notes'}])") is False


def test_the_metronome_state_in_an_answer():
    answer = "TRANSPORT\\t1\\t0.0\\nCMDSTATE\\t40364\\t%s\\nTRACK\\t0"
    assert js(f"metronomeInAnswer('{answer % 1}')") is True
    assert js(f"metronomeInAnswer('{answer % 0}')") is False
    assert js("[metronomeInAnswer('TRANSPORT\\t1') === undefined]") == [True]


def test_mute_buttons_for_guitar_keys_and_a_second_guitar():
    six = "[{index: 0, name: 'Vocals'}, {index: 1, name: 'Drums'}, {index: 2, name: 'Bass'}, " \
          "{index: 3, name: 'Guitar'}, {index: 4, name: 'Guitar 2'}, {index: 5, name: 'Keys'}, " \
          "{index: 6, name: 'Other'}, {index: 7, name: 'Original'}, {index: 8, name: 'My notes'}]"
    assert js(f"muteButtons({six})") == [
        {"index": 0, "label": "Vocals"}, {"index": 1, "label": "Drums"}, {"index": 2, "label": "Bass"},
        {"index": 3, "label": "Guitar"}, {"index": 4, "label": "Guitar 2"}, {"index": 5, "label": "Keys"},
        {"index": 6, "label": "Other"}, {"index": 7, "label": "Original mix"},
    ]


# --- a loop that speeds up ---------------------------------------------------

RAMP = "{start: 0.6, target: 1, step: 0.05}"


def test_speed_goes_up_a_step_each_pass_and_stays_at_the_target():
    passes = f"Array.from({{length: 10}}).reduce((all) => [...all, nextRampRate(all.at(-1), {RAMP})], [0.6])"
    assert js(passes) == [0.6, 0.65, 0.7, 0.75, 0.8, 0.85, 0.9, 0.95, 1, 1, 1]
    # A step that doesn't fit exactly stops at the target, not past it.
    assert js("nextRampRate(0.9, {start: 0.6, target: 1, step: 0.15})") == 1


def test_speed_up_label_says_this_pass_and_the_next():
    assert js(f"[rampLabel(0.65, {RAMP}), rampLabel(1, {RAMP})]") == [
        "65%, next pass 70%", "100%, target reached"]
    assert js("rampLabel(0.9, {start: 0.6, target: 1, step: 0.15})") == "90%, next pass 100%"


def test_speed_up_settings_keep_start_below_target_and_in_range():
    assert js(f"changeRamp({RAMP}, 'start', -1).start") == 0.55
    assert js("changeRamp({start: 0.25, target: 1, step: 0.05}, 'start', -1).start") == 0.25
    assert js("changeRamp({start: 0.95, target: 1, step: 0.05}, 'start', 1).start") == 0.95
    assert js("changeRamp({start: 0.95, target: 1, step: 0.05}, 'target', -1).target") == 1
    assert js("changeRamp({start: 0.6, target: 1.5, step: 0.05}, 'target', 1).target") == 1.5
    assert js(f"[changeRamp({RAMP}, 'step', -1).step, changeRamp({RAMP}, 'step', 1).step]") == [0.02, 0.1]
    assert js("changeRamp({start: 0.6, target: 1, step: 0.2}, 'step', 1).step") == 0.2


def test_saved_settings_that_make_no_sense_become_the_defaults():
    default = {"start": 0.6, "target": 1, "step": 0.05}
    for bad in ("null", "{}", "{start: 1, target: 0.6, step: 0.05}", "{start: 0.1, target: 1, step: 0.05}",
                "{start: 0.6, target: 1, step: 0}", "{start: '0.6', target: 9, step: 0.05}"):
        assert js(f"rampSettings({bad})") == default
    assert js("rampSettings({start: 0.3, target: 0.8, step: 0.02})") == {"start": 0.3, "target": 0.8, "step": 0.02}


def passed(before, now, loop="{start: 10, end: 14}", rate=1):
    """Each answer: (position, asked at, answered at) or with a fourth item False when not playing."""
    def answer(a):
        playing = "true" if len(a) < 4 or a[3] else "false"
        return f"{{pos: {a[0]}, sent: {a[1]}, received: {a[2]}, playing: {playing}}}"
    return js(f"loopPassed({answer(before)}, {answer(now)}, {loop}, {rate})")


def test_a_pass_is_playback_running_off_the_end_and_back_to_the_start():
    assert passed((13.9, 0, 0.03), (10.15, 0.25, 0.28))
    assert passed((13.95, 0, 0.03), (10.01, 0.25, 0.28), rate=0.25)
    assert js("loopPassed(null, {pos: 10.1, sent: 0, received: 0.1, playing: true}, {start: 10, end: 14}, 1)") is False


def test_playing_on_is_not_a_pass():
    assert not passed((12, 0, 0.03), (12.25, 0.25, 0.28))
    assert not passed((13.7, 0, 0.03), (13.95, 0.25, 0.28))


def test_tapping_elsewhere_is_not_a_pass():
    assert not passed((12, 0, 0.03), (10, 0.25, 0.28))        # back to the loop's start
    assert not passed((13.9, 0, 0.03), (12, 0.25, 0.28))      # back 2 s from the end
    assert not passed((13.9, 0, 0.03), (3, 0.25, 0.28))       # to before the loop
    assert not passed((30, 0, 0.03), (10.1, 0.25, 0.28))      # into the loop from outside


def test_pausing_is_not_a_pass():
    assert not passed((13.9, 0, 0.03), (10, 0.25, 0.28, False))
    assert not passed((13.9, 0, 0.03, False), (10.1, 0.25, 0.28))


def test_a_long_gap_is_never_a_pass():
    # After 4.2 s a 4 s loop has come round, but so might a tap have gone back.
    assert not passed((13.9, 0, 0.03), (10.1, 4.2, 4.23))
    assert not passed((13.9, 0, 0.03), (11.9, 2, 2.03))
    # One slow answer, with the position plainly round the loop, still counts.
    assert passed((13.9, 0, 0.03), (10.5, 0.25, 0.9))
