from pathlib import Path
from unittest.mock import patch

import pytest

np = pytest.importorskip("numpy")

import riffkit
import setlist_split as ss

FIXTURES_DIR = Path(__file__).parent / "fixtures"
GOTHENBURG = FIXTURES_DIR / "gothenburg"
# Whisper transcripts of the Gothenburg recording are copyrighted material:
# they live only on the developer's machine, never in the repo.
LOCAL_GOTHENBURG = Path(__file__).resolve().parent.parent / "data" / "fixtures" / "gothenburg"


def _local_transcript(name):
    path = LOCAL_GOTHENBURG / name
    if not path.exists():
        pytest.skip(f"local fixture missing: {path} (copyrighted transcript, not in the repo)")
    return ss.load_transcript(path)


# ---------------------------------------------------------------------------
# parse_setlist
# ---------------------------------------------------------------------------

def test_parse_setlist_reads_gothenburg_fixture():
    entries = ss.parse_setlist(GOTHENBURG / "setlist.txt")
    songs = [t for t in entries if not ss.is_skip_entry(t)]
    assert len(songs) == 13
    assert songs[0] == "Spanish Castle Magic"
    assert songs[4] == "Hey Baby"
    assert songs[-1] == "Voodoo Child (Slight Return)"
    # two solos are marked as skip entries: before song 1 and before Hey Baby
    assert entries[0] == "(solo)"
    assert entries[entries.index("Hey Baby") - 1] == "(solo)"


def test_parse_setlist_keeps_skip_entries_in_place(tmp_path):
    f = tmp_path / "setlist.txt"
    f.write_text("1. First\n(drum solo)\n2. Second\n- (jam)\n3. Third (Reprise)\n")
    assert ss.parse_setlist(f) == ["First", "(drum solo)", "Second", "(jam)", "Third (Reprise)"]


def test_is_skip_entry_only_when_wholly_in_parentheses():
    assert ss.is_skip_entry("(solo)")
    assert not ss.is_skip_entry("Voodoo Child (Slight Return)")


def test_parse_setlist_ignores_concert_header_lines(tmp_path):
    f = tmp_path / "setlist.txt"
    f.write_text(
        "Some Band - Live Somewhere\nDate: 1970\nVenue: A Park\n\n"
        "Setlist, in order:\nFirst Song\nSecond Song\n"
    )
    assert ss.parse_setlist(f) == ["First Song", "Second Song"]


def test_parse_setlist_plain_titles(tmp_path):
    f = tmp_path / "setlist.txt"
    f.write_text("First Song\n\nSecond Song\nThird Song\n")
    assert ss.parse_setlist(f) == ["First Song", "Second Song", "Third Song"]


# ---------------------------------------------------------------------------
# find_breaks
# ---------------------------------------------------------------------------

def _level(*blocks):
    """Build a 10 Hz level curve from (seconds, dB) blocks."""
    return np.concatenate([np.full(int(seconds * 10), float(db)) for seconds, db in blocks])


def test_find_breaks_cuts_before_the_band_comes_back():
    level = _level((100, -10), (8, -40), (100, -10))
    breaks = [b for b in ss.find_breaks(level) if b.kind == "break"]
    assert len(breaks) == 1
    assert breaks[0].start == pytest.approx(100.0, abs=0.5)
    assert breaks[0].end == pytest.approx(108.0, abs=0.5)
    assert breaks[0].cut == pytest.approx(103.5, abs=0.5)   # 4.5 s before the band is back
    assert breaks[0].stop() == pytest.approx(100.0, abs=0.5)  # previous song stops where the break begins


def test_find_breaks_merges_dips_separated_by_short_noise():
    # applause burst (4 s, not full volume) in the middle of one break
    level = _level((100, -10), (5, -35), (4, -16), (5, -40), (100, -10))
    breaks = [b for b in ss.find_breaks(level) if b.kind == "break"]
    assert len(breaks) == 1
    assert breaks[0].cut == pytest.approx(109.5, abs=0.6)   # counted back from the deeper, later dip
    assert breaks[0].stop() == pytest.approx(100.0, abs=0.5)


def test_find_breaks_treats_short_full_volume_burst_as_previous_songs_ending():
    # song ... pause ... 8 s final flourish at full volume ... short dip ... next song
    level = _level((100, -10), (4, -40), (8, -10), (1.5, -30), (100, -10))
    breaks = [b for b in ss.find_breaks(level) if b.kind == "break"]
    assert len(breaks) == 1
    assert 104.0 <= breaks[0].cut <= 113.5                  # after the first pause, not at 100
    assert breaks[0].cut == pytest.approx(109.0, abs=0.6)
    assert breaks[0].stop() == pytest.approx(100.0, abs=0.5)


def test_find_breaks_ignores_blips_shorter_than_minimum():
    level = _level((100, -10), (1, -40), (100, -10))
    assert [b for b in ss.find_breaks(level) if b.kind == "break"] == []


def test_find_breaks_reports_lull_only_where_no_break():
    level = _level((100, -10), (6, -17), (100, -10), (6, -40), (100, -10))
    found = ss.find_breaks(level)
    assert [b.kind for b in found] == ["lull", "break"]
    assert found[0].score < found[1].score


# ---------------------------------------------------------------------------
# find_changes
# ---------------------------------------------------------------------------

def test_find_changes_finds_shift_in_tone_balance():
    bassy = np.tile([0.7, 0.2, 0.05, 0.03, 0.02], (60, 1))
    bright = np.tile([0.2, 0.2, 0.2, 0.2, 0.2], (60, 1))
    changes = ss.find_changes(np.vstack([bassy, bright]))
    assert len(changes) == 1
    assert changes[0].kind == "change"
    assert changes[0].cut == pytest.approx(60.0, abs=1.0)


def test_find_changes_is_empty_for_steady_sound():
    steady = np.tile([0.5, 0.2, 0.15, 0.1, 0.05], (120, 1))
    assert ss.find_changes(steady) == []


# ---------------------------------------------------------------------------
# Anchors
# ---------------------------------------------------------------------------

def _transcript(*segments):
    return {"segments": [{"start": s, "end": e, "text": t} for s, e, t in segments]}


def test_find_anchors_matches_full_title():
    anchors = ss.find_anchors(
        ["Red House", "Room Full Of Mirrors"],
        _transcript((10, 14, "There's a red house over yonder"), (200, 206, "a room full of mirrors")),
    )
    full = [(a.song_index, a.weight) for a in anchors if a.weight == 1.0]
    assert full == [(0, 1.0), (1, 1.0)]


def test_find_anchors_ignores_single_words_from_longer_titles():
    # "go ahead" is not Straight Ahead, and "beauty child" is not Voodoo Child
    anchors = ss.find_anchors(
        ["Straight Ahead", "Voodoo Child (Slight Return)", "Foxy Lady"],
        _transcript((5, 8, "go ahead, go ahead"), (50, 52, "beauty child"), (90, 92, "you foxy thing")),
    )
    assert anchors == []


def test_find_anchors_counts_hints_for_their_song():
    anchors = ss.find_anchors(
        ["Straight Ahead", "Hear My Train A-Comin'"],
        _transcript((5, 8, "go ahead"), (700, 705, "waiting for the train")),
        hints=[[], ["train"]],
    )
    assert [(a.song_index, a.text, a.weight) for a in anchors] == [(1, "train", ss.HINT_WEIGHT)]


def test_find_anchors_matches_a_hint_phrase_in_order():
    anchors = ss.find_anchors(
        ["Some Song"],
        _transcript((5, 9, "over the hills and far away"), (50, 52, "far and over")),
        hints=[["far away"]],
    )
    assert len(anchors) == 1
    assert 5 <= anchors[0].time <= 9


def test_parse_setlist_separates_hints_from_titles(tmp_path):
    f = tmp_path / "setlist.txt"
    f.write_text("1. First Song | first hint, second hint\n(solo)\n2. Second Song\n")
    assert ss.parse_setlist(f) == ["First Song", "(solo)", "Second Song"]
    assert ss.parse_setlist_hints(f) == [["first hint", "second hint"], [], []]


def test_both_gothenburg_transcripts_identify_the_same_songs():
    # The original Whisper run and the faster-whisper run mishear different
    # words. Neither mishearing may count as a title.
    titles = ss.parse_setlist(GOTHENBURG / "setlist.txt")
    hints = ss.parse_setlist_hints(GOTHENBURG / "setlist.txt")
    wanted = {"Message To Love", "Hey Baby", "Foxy Lady", "Room Full Of Mirrors", "Hear My Train A-Comin'"}
    for name in ("whisper_small.json", "faster_whisper_small.json"):
        transcript = _local_transcript(name)
        found = {titles[a.song_index] for a in ss.find_anchors(titles, transcript, hints)}
        assert wanted <= found, name
        # Without the setlist hints, the titles alone must not identify these
        # two: "ahead" and "child" are heard, but never the full title.
        by_title = {titles[a.song_index] for a in ss.find_anchors(titles, transcript)}
        assert "Straight Ahead" not in by_title, name
        assert "Voodoo Child (Slight Return)" not in by_title, name
        # With the hints, both transcripts identify them.
        assert {"Straight Ahead", "Voodoo Child (Slight Return)"} <= found, name


def test_song_with_no_title_evidence_is_marked_for_checking():
    level = _level((200, -10), (10, -40), (200, -10), (10, -40))
    chroma = np.tile(np.eye(12)[0], (420, 1))
    shares = np.tile([0.5, 0.2, 0.15, 0.1, 0.05], (420, 1))
    transcript = _transcript((50, 54, "this is song one for you"))
    split = ss.split_from_features(["Song One", "Song Two"], level, chroma, shares, 420.0, transcript)
    assert split.checks[0] == []
    assert any("title not heard" in why for why in split.checks[1])


def test_find_anchors_uses_word_timestamps_when_present():
    transcript = {"segments": [{
        "start": 0.0, "end": 30.0, "text": " blah purple haze",
        "words": [
            {"word": " blah", "start": 1.0, "end": 2.0},
            {"word": " purple", "start": 21.0, "end": 22.0},
            {"word": " haze", "start": 22.0, "end": 23.0},
        ],
    }]}
    anchors = ss.find_anchors(["Purple Haze"], transcript)
    assert anchors[0].time == pytest.approx(21.0)


def test_gothenburg_transcript_has_title_anchors():
    titles = ss.parse_setlist(GOTHENBURG / "setlist.txt")
    transcript = _local_transcript("whisper_small.json")
    full = {titles[a.song_index] for a in ss.find_anchors(titles, transcript) if a.weight == 1.0}
    assert {"Message To Love", "Hey Baby", "Foxy Lady", "Red House", "Room Full Of Mirrors"} <= full


def test_announcement_during_break_counts_for_the_next_song():
    brk = ss.Break(start=100.0, end=140.0, depth_db=25.0, quiet_seconds=30.0, cut=137.0, kind="break")
    moved = ss.announce_anchors([ss.Anchor(1, 105.0, 1.0, "title")], [brk])
    assert moved[0].time > brk.cut
    untouched = ss.announce_anchors([ss.Anchor(1, 300.0, 1.0, "title")], [brk])
    assert untouched[0].time == 300.0


# ---------------------------------------------------------------------------
# choose_boundaries
# ---------------------------------------------------------------------------

def _cand(cut, score, kind="break"):
    return ss.Break(start=cut - 2, end=cut + 3, depth_db=20.0, quiet_seconds=5.0, cut=cut, score=score, kind=kind)


def test_choose_boundaries_takes_strongest_breaks_without_anchors():
    cands = [_cand(300, 1.0), _cand(450, 0.3), _cand(600, 0.9)]
    assert ss.choose_boundaries(cands, [], 3, 0.0, 900.0) == [300, 600]


def test_choose_boundaries_anchor_overrules_a_stronger_false_break():
    # A strong pause at 450 sits inside song 2. Without the anchor it would be
    # picked and every later title would slide down one place.
    cands = [_cand(300, 0.8), _cand(450, 1.0), _cand(600, 0.5), _cand(900, 0.9)]
    anchors = [ss.Anchor(1, 350.0, 1.0), ss.Anchor(1, 500.0, 1.0), ss.Anchor(2, 700.0, 1.0)]
    assert ss.choose_boundaries(cands, anchors, 4, 0.0, 1200.0) == [300, 600, 900]


def test_choose_boundaries_respects_minimum_song_length():
    cands = [_cand(300, 1.0), _cand(320, 1.0), _cand(600, 0.2)]
    assert ss.choose_boundaries(cands, [], 3, 0.0, 900.0) == [320, 600] or \
        ss.choose_boundaries(cands, [], 3, 0.0, 900.0) == [300, 600]


def test_choose_boundaries_allows_short_skip_entries():
    # song, 30 s solo, song: the solo is shorter than a song is allowed to be
    cands = [_cand(300, 1.0), _cand(330, 1.0)]
    assert ss.choose_boundaries(cands, [], 3, 0.0, 900.0) is None
    assert ss.choose_boundaries(cands, [], 3, 0.0, 900.0, min_lengths=[60, 20, 60]) == [300, 330]


def test_split_from_features_gives_each_song_its_own_end():
    # two songs with a 10 s break between them and applause at the end
    level = _level((200, -10), (10, -40), (200, -10), (10, -40))
    chroma = np.tile(np.eye(12)[0], (420, 1))
    shares = np.tile([0.5, 0.2, 0.15, 0.1, 0.05], (420, 1))
    split = ss.split_from_features(["One", "Two"], level, chroma, shares, 420.0)
    (s1, e1, _), (s2, e2, _) = split.segments()
    assert e1 == pytest.approx(200.0, abs=0.5)      # stops where the break begins
    assert s2 == pytest.approx(205.5, abs=0.5)      # starts 4.5 s before the band is back
    assert e2 == pytest.approx(410.0, abs=0.5)


def _two_songs():
    level = _level((200, -10), (10, -40), (200, -10), (10, -40))
    chroma = np.tile(np.eye(12)[0], (420, 1))
    shares = np.tile([0.5, 0.2, 0.15, 0.1, 0.05], (420, 1))
    return level, chroma, shares, 420.0


def test_without_a_transcript_no_song_is_marked_ok():
    split = ss.split_from_features(["Song One", "Song Two"], *_two_songs())
    text = ss.format_boundaries(split)
    assert all(ss.NO_TRANSCRIPT_CHECK in why for why in split.checks)
    assert " ok " not in text
    assert text.count(ss.NO_TRANSCRIPT_CHECK) == 1      # said once, not once per song


def test_songs_heard_in_their_own_place_are_ok():
    transcript = _transcript((50, 54, "this is song one"), (300, 304, "this is song two"))
    split = ss.split_from_features(["Song One", "Song Two"], *_two_songs(), transcript)
    assert split.checks == [[], []]


def test_another_songs_title_heard_inside_a_song_is_marked():
    transcript = _transcript((50, 54, "this is song one"), (100, 104, "this is song two"),
                             (300, 304, "this is song two"))
    split = ss.split_from_features(["Song One", "Song Two"], *_two_songs(), transcript)
    assert len(split.checks[0]) == 1
    assert "words from Song Two heard here at 1:4" in split.checks[0][0]
    assert split.checks[1] == []


def test_choose_boundaries_returns_none_when_too_few_candidates():
    assert ss.choose_boundaries([_cand(300, 1.0)], [], 4, 0.0, 900.0) is None


def test_choose_boundaries_prefers_cut_where_the_key_changes():
    # two "songs" with different pitch content, two equally scored candidates
    song_a = np.tile(np.eye(12)[0], (300, 1))
    song_b = np.tile(np.eye(12)[5], (300, 1))
    chroma = np.vstack([song_a, song_b])
    cands = [_cand(200, 0.2, "change"), _cand(300, 0.2, "change"), _cand(400, 0.2, "change")]
    assert ss.choose_boundaries(cands, [], 2, 0.0, 600.0, chroma=chroma) == [300]


# ---------------------------------------------------------------------------
# show_limits / formatting
# ---------------------------------------------------------------------------

def test_show_limits_trims_quiet_opening_and_closing_applause():
    level = _level((15, -45), (300, -10), (20, -35))
    first, end = ss.show_limits(level, 335.0)
    assert first == pytest.approx(15.0, abs=0.5)
    assert end == pytest.approx(315.0, abs=0.5)


def test_show_limits_defaults_to_whole_file():
    level = _level((300, -10))
    assert ss.show_limits(level, 300.0) == (0.0, 300.0)


def test_format_time_matches_boundaries_file_style():
    assert ss.format_time(17.7) == "0:17.7"
    assert ss.format_time(3958.1) == "65:58.1"


def test_format_boundaries_lists_every_song_and_the_end():
    split = ss.SetlistSplit(
        titles=["A", "(solo)", "B"], starts=[0.0, 120.0, 150.5], ends=[118.0, 150.5, 300.0],
        checks=[[], ["start: no pause here"], ["start: no pause here"]],
    )
    lines = ss.format_boundaries(split).splitlines()
    assert lines[1].split() == ["1", "0:00.0", "1:58.0", "ok", "A"]
    assert lines[2].split() == ["-", "2:00.0", "2:30.5", "CHECK", "(solo)"]
    assert lines[3].split() == ["2", "2:30.5", "5:00.0", "CHECK", "B"]
    assert "Listen to these:" in lines


def test_segments_leave_out_skip_entries():
    split = ss.SetlistSplit(
        titles=["A", "(solo)", "B"], starts=[0.0, 120.0, 150.5], ends=[118.0, 150.5, 300.0],
    )
    assert split.segments() == [(0.0, 118.0, "A"), (150.5, 300.0, "B")]


def test_read_boundaries_file_round_trips_printed_list(tmp_path):
    split = ss.SetlistSplit(
        titles=["A", "(solo)", "B (Live)"], starts=[0.0, 120.0, 150.5], ends=[118.0, 150.5, 3958.1],
        checks=[[], [], ["start: no pause here"]],
    )
    f = tmp_path / "boundaries.txt"
    f.write_text(ss.format_boundaries(split) + "\n")
    assert ss.read_boundaries_file(f) == [(0.0, 118.0, "A"), (150.5, 3958.1, "B (Live)")]


def test_read_boundaries_file_reads_hand_marked_answer_key():
    segments = ss.read_boundaries_file(GOTHENBURG / "boundaries.txt")
    assert len(segments) == 13
    assert segments[0][2] == "Spanish Castle Magic"
    assert segments[-1][2] == "Voodoo Child (Slight Return)"
    assert all(end > start for start, end, _ in segments)


# ---------------------------------------------------------------------------
# riffkit wiring
# ---------------------------------------------------------------------------

def test_cue_split_stops_last_song_at_end_time(tmp_path):
    audio = tmp_path / "show.mp3"
    audio.touch()
    calls = []
    with patch("riffkit.probe_duration", return_value=1000.0), \
            patch("riffkit.export_segment", side_effect=lambda a, d, s, e: calls.append((s, e))):
        riffkit.split_concert_into_songs(
            audio, tmp_path, song_cues=[(10.0, "A"), (400.0, "B")], end_time=900.0
        )
    assert calls == [(10.0, 400.0), (400.0, 900.0)]


def test_cue_split_without_end_time_is_unchanged(tmp_path):
    audio = tmp_path / "show.mp3"
    audio.touch()
    calls = []
    with patch("riffkit.probe_duration", return_value=1000.0), \
            patch("riffkit.export_segment", side_effect=lambda a, d, s, e: calls.append((s, e))):
        riffkit.split_concert_into_songs(audio, tmp_path, song_cues=[(10.0, "A"), (400.0, "B")])
    assert calls == [(10.0, 400.0), (400.0, 1000.0)]


def test_split_concert_by_setlist_writes_boundaries_and_uses_cue_path(tmp_path):
    audio = tmp_path / "show.mp3"
    audio.touch()
    setlist = tmp_path / "setlist.txt"
    setlist.write_text("1. First\n2. Second\n")
    fake = ss.SetlistSplit(titles=["First", "Second"], starts=[5.0, 200.0], end=390.0)
    calls = []
    with patch("setlist_split.detect_setlist_boundaries", return_value=fake), \
            patch("riffkit.probe_duration", return_value=400.0), \
            patch("riffkit.export_segment", side_effect=lambda a, d, s, e: calls.append((d.name, s, e))):
        split_dir = riffkit.split_concert_by_setlist(audio, tmp_path, setlist)
    assert calls == [("01 - First.flac", 5.0, 200.0), ("02 - Second.flac", 200.0, 390.0)]
    assert "2   3:20.0    6:30.0    ok     Second" in (split_dir / "boundaries.txt").read_text()


def test_song_segments_are_exported_as_given(tmp_path):
    audio = tmp_path / "show.mp3"
    audio.touch()
    calls = []
    with patch("riffkit.probe_duration", return_value=1000.0), \
            patch("riffkit.export_segment", side_effect=lambda a, d, s, e: calls.append((d.name, s, e))):
        riffkit.split_concert_into_songs(
            audio, tmp_path, song_segments=[(10.0, 380.0, "A"), (400.0, 900.0, "B")]
        )
    assert calls == [("01 - A.flac", 10.0, 380.0), ("02 - B.flac", 400.0, 900.0)]


def test_split_concert_by_boundaries_runs_no_detection(tmp_path):
    audio = tmp_path / "show.mp3"
    audio.touch()
    boundaries = tmp_path / "boundaries.txt"
    boundaries.write_text(
        "#   Start     End       Check  Song\n"
        "-   0:05.0    1:00.0    CHECK  (solo)\n"
        "1   1:00.0    3:10.0    CHECK  First\n"
        "2   3:20.0    6:30.0    ok     Second\n"
    )
    calls = []
    with patch("setlist_split.detect_setlist_boundaries", side_effect=AssertionError("detection ran")), \
            patch("riffkit.probe_duration", return_value=400.0), \
            patch("riffkit.export_segment", side_effect=lambda a, d, s, e: calls.append((d.name, s, e))):
        riffkit.split_concert_by_boundaries(audio, tmp_path, boundaries)
    assert calls == [("01 - First.flac", 60.0, 190.0), ("02 - Second.flac", 200.0, 390.0)]


def test_split_concert_by_setlist_needs_a_setlist(tmp_path):
    audio = tmp_path / "show.mp3"
    audio.touch()
    with pytest.raises(RuntimeError, match="setlist file"):
        riffkit.split_concert_by_setlist(audio, tmp_path, tmp_path / "missing.txt")


# ---------------------------------------------------------------------------
# Beat
# ---------------------------------------------------------------------------

def test_beat_strength_is_high_for_steady_clicks_and_low_for_noise():
    rate = ss.ANALYSIS_SAMPLE_RATE
    rng = np.random.default_rng(0)
    noise = (rng.standard_normal(rate * 20) * 0.1).astype(np.float32)
    clicks = np.zeros(rate * 20, dtype=np.float32)
    for beat in np.arange(0, 20, 0.5):               # 120 beats per minute
        at = int(beat * rate)
        clicks[at:at + 200] = rng.standard_normal(200) * 0.8
    strength = ss.beat_strength(np.concatenate([noise, clicks]))
    assert len(strength) == 40
    assert strength[25:35].mean() > 0.5
    assert strength[5:15].mean() < 0.25


def test_find_beat_starts_marks_where_a_steady_beat_sets_in():
    free = np.full(120, 0.1)
    steady = np.full(120, 0.4)
    starts = ss.find_beat_starts(np.concatenate([free, steady]))
    assert [b.kind for b in starts] == ["beat"]
    assert starts[0].cut == pytest.approx(120.0, abs=1.0)


def test_find_beat_starts_ignores_a_short_break_in_the_beat():
    strength = np.full(400, 0.4)
    strength[200:210] = 0.1                           # a ten second drum-less passage
    assert ss.find_beat_starts(strength) == []


# ---------------------------------------------------------------------------
# Gapless helpers: song ends, drums, lull merge
# ---------------------------------------------------------------------------

def test_refine_song_end_walks_back_through_the_soft_drop():
    # song, 5 s of applause 7 dB down, then the break proper
    level = _level((100, -10), (5, -17), (10, -40), (100, -10))
    assert ss.refine_song_end(level, 105.0) == pytest.approx(100.0, abs=0.3)


def test_refine_song_end_leaves_an_end_with_no_soft_drop():
    level = _level((100, -10), (10, -40), (100, -10))
    assert ss.refine_song_end(level, 100.0) == pytest.approx(100.0, abs=0.3)


def test_refine_song_end_bridges_a_short_blip_but_not_the_song():
    # a 0.5 s loud blip inside the applause is bridged; the song itself is not
    level = _level((100, -10), (3, -17), (0.5, -10), (3, -17), (10, -40), (100, -10))
    assert ss.refine_song_end(level, 106.5) == pytest.approx(100.0, abs=0.3)


def test_refine_song_end_goes_back_at_most_max_back_seconds():
    level = _level((100, -10), (40, -17), (10, -40), (100, -10))
    assert ss.refine_song_end(level, 140.0, max_back_seconds=20.0) == pytest.approx(120.0, abs=0.3)


def _clicks_and_tone(seconds_tone, seconds_clicks, sr=ss.ANALYSIS_SAMPLE_RATE):
    t = np.arange(int((seconds_tone + seconds_clicks) * sr)) / sr
    tone = 0.3 * np.sin(2 * np.pi * 220.0 * t)
    clicks = np.zeros_like(t)
    start = int(seconds_tone * sr)
    clicks[start::sr // 4] = 1.0          # four hits a second, like a drummer
    return (tone + clicks).astype(np.float32)


def test_percussive_level_rises_when_hits_come_in_over_a_held_tone():
    perc = ss.percussive_level(_clicks_and_tone(4, 4))
    assert len(perc) == 8
    assert perc[5:7].mean() - perc[1:3].mean() > 10.0


def test_percussive_level_balance_is_low_for_a_held_tone():
    perc, balance = ss.percussive_level(_clicks_and_tone(4, 4), with_balance=True)
    assert len(balance) == len(perc) == 8
    assert balance[5:7].mean() > balance[1:3].mean() + 10.0


def test_drum_step_finds_where_the_drums_come_in_and_stop():
    perc = np.concatenate([np.full(20, -20.0), np.full(20, 0.0), np.full(20, -20.0)])
    origin = 100.0                                   # perc[0] is at 100 s
    assert ss._drum_step(perc, origin, 110, 130, rising=True) == 120.0
    assert ss._drum_step(perc, origin, 130, 150, rising=False) == 140.0


def test_drum_step_returns_none_below_the_minimum_step():
    perc = np.concatenate([np.full(20, -3.0), np.full(20, 0.0)])
    assert ss._drum_step(perc, 0.0, 5, 35, rising=True, min_step_db=5.0) is None
    assert ss._drum_step(perc, 0.0, 5, 35, rising=True, min_step_db=2.0) == 20.0


def test_merge_changes_into_lulls_keeps_the_lull_with_the_better_score():
    lull = ss.Break(start=200, end=205, depth_db=6, quiet_seconds=5, cut=203, score=0.3,
                    kind="lull", music_stop=200)
    brk = ss.Break(start=400, end=410, depth_db=30, quiet_seconds=10, cut=406, score=1.0,
                   kind="break", music_stop=400)
    near = _cand(197, 0.4, kind="change")       # 3 s before the lull
    far = _cand(300, 0.4, kind="change")
    by_break = _cand(398, 0.4, kind="change")   # breaks don't absorb changes here
    kept = ss.merge_changes_into_lulls([near, far, by_break], [lull, brk])
    assert kept == [far, by_break]
    assert lull.score == pytest.approx(0.4)
    assert brk.score == 1.0


def _percussion_from(per_second):
    """A fake ``percussion`` callable over a whole-show per-second drums level."""
    per_second = np.asarray(per_second, dtype=np.float64)

    def clip(start, end):
        a, b = max(0, int(start)), max(0, int(end))
        piece = per_second[a:b]
        return piece, np.zeros_like(piece)
    return clip


def test_split_after_a_solo_starts_where_the_drums_come_in():
    # 100 s solo, then a song; the tone changes at 100 s but the drums enter at 107 s
    level = _level((300, -10))
    chroma = np.tile(np.eye(12)[0], (300, 1))
    shares = np.vstack([np.tile([0.1, 0.2, 0.3, 0.3, 0.1], (100, 1)),
                        np.tile([0.5, 0.2, 0.15, 0.1, 0.05], (200, 1))])
    drums = np.concatenate([np.full(107, -20.0), np.full(193, 0.0)])
    split = ss.split_from_features(["(solo)", "Song"], level, chroma, shares, 300.0,
                                   percussion=_percussion_from(drums))
    without = ss.split_from_features(["(solo)", "Song"], level, chroma, shares, 300.0)
    assert without.starts[1] == pytest.approx(100.0, abs=2.0)
    assert split.starts[1] == pytest.approx(107.0, abs=0.5)
    assert split.segments()[0][0] == pytest.approx(107.0, abs=0.5)


def test_split_ends_a_song_where_the_drums_stop():
    # two songs with a break at 200 s; the drums stop at 193 s while a chord rings on
    level = _level((200, -10), (10, -40), (200, -10), (10, -40))
    chroma = np.tile(np.eye(12)[0], (420, 1))
    shares = np.tile([0.5, 0.2, 0.15, 0.1, 0.05], (420, 1))
    drums = np.concatenate([np.full(193, 0.0), np.full(17, -20.0), np.full(210, 0.0)])
    split = ss.split_from_features(["One", "Two"], level, chroma, shares, 420.0,
                                   percussion=_percussion_from(drums))
    (s1, e1, _), (s2, _, _) = split.segments()
    assert e1 == pytest.approx(193.0, abs=0.5)
    assert s2 == pytest.approx(205.5, abs=0.5)      # the next song's start is unchanged


# --- A solo the setlist doesn't list -----------------------------------------

def _show(pause, song_drums=0.0, solo_drums=-6.0, words=(), solo=100):
    """Song One for 200 s, then a solo and Song Two (200 s), with a pause of
    ``pause`` seconds before the solo; the drums play lower in the solo."""
    level = _level((200, -10), (pause, -40), (solo + 200, -10))
    total = 200 + pause + solo + 200
    other = np.tile([0.1, 0.2, 0.3, 0.3, 0.1], (solo + pause, 1))
    band = [0.5, 0.2, 0.15, 0.1, 0.05]
    shares = np.vstack([np.tile(band, (200, 1)), other, np.tile(band, (200, 1))])
    drums = np.concatenate([np.full(200, song_drums), np.full(pause + solo, solo_drums), np.full(200, song_drums)])
    transcript = {"segments": [{"words": [{"start": t, "end": t + 0.3, "word": w}
                                           for t, w in [(20.0, "one"), *words]]}]}
    return ss.split_from_features(["Song One", "Song Two"], level, np.tile(np.eye(12)[0], (total, 1)), shares,
                                  float(total), transcript, percussion=_percussion_from(drums))


def test_a_solo_the_setlist_leaves_out_is_cut_off_the_song_it_runs_into():
    split = _show(pause=0, words=[(330.0, "two")])
    assert split.starts[1] == pytest.approx(300.0, abs=1.0)
    assert split.ends[0] == pytest.approx(200.0, abs=2.0)
    why = " ".join(split.checks[1])
    assert "moved on 100 s" in why and "it starts at 3:20.0" in why and "(solo) line" in why
    assert not any("solo" in c for c in split.checks[0])


def test_a_long_opening_after_a_pause_is_only_marked():
    split = _show(pause=10, words=[(340.0, "two")])
    assert split.starts[1] == pytest.approx(205.5, abs=1.5)
    assert any("may be a solo; if so, the song starts at 5:10.0" in c for c in split.checks[1])


@pytest.mark.parametrize("change", [
    {"words": [(250.0, "two")]},        # someone sings in it
    {"solo": 50},                       # shorter than a minute, as Foxy Lady's opening is
    {"solo_drums": 0.0},                # the drums play all through it
])
def test_an_opening_that_is_no_solo_stays_with_its_song(change):
    split = _show(pause=0, **{"words": [(330.0, "two")], **change})
    assert split.starts[1] == pytest.approx(200.0, abs=2.0)
    assert not any("solo" in c for c in split.checks[1])


def test_a_listed_solo_isnt_cut_twice():
    # The song after a (solo) line has a quiet minute of its own.
    drums = np.concatenate([np.full(100, -20.0), np.full(10, 0.0), np.full(70, -8.0), np.full(200, 0.0)])
    shares = np.vstack([np.tile([0.1, 0.2, 0.3, 0.3, 0.1], (100, 1)), np.tile([0.5, 0.2, 0.15, 0.1, 0.05], (280, 1))])
    split = ss.split_from_features(["(solo)", "Song"], _level((380, -10)), np.tile(np.eye(12)[0], (380, 1)), shares,
                                   380.0, {"segments": []}, percussion=_percussion_from(drums))
    assert split.starts[1] == pytest.approx(100.0, abs=1.0)


def test_solo_before_song_on_made_up_sound():
    """A guitar alone for 70 s, then the same guitar with a drummer."""
    sr = ss.ANALYSIS_SAMPLE_RATE
    rng = np.random.default_rng(3)
    t = np.arange(sr // 2) / sr
    scale = 220 * 2 ** (np.array([0, 3, 5, 7, 10, 12]) / 12)
    notes = np.concatenate([sum(np.sin(2 * np.pi * hz * h * t) / h for h in range(1, 5)) * np.exp(-1.5 * t)
                            for hz in rng.choice(scale, 280)])
    hit = rng.normal(0, 1.5, sr // 2) * np.exp(-40 * t)
    drums = np.concatenate([np.zeros(70 * sr // 2 * 2), np.tile(hit, 140)])
    n = min(len(notes), len(drums))
    perc = ss.percussive_level((0.2 * (notes[:n] + drums[:n])).astype(np.float32))
    assert ss.solo_before_song(perc, 0.0, 0.0, 80.0) == pytest.approx(70.0, abs=1.0)
    alone = ss.percussive_level((0.2 * notes).astype(np.float32))
    assert ss.solo_before_song(alone, 0.0, 0.0, 80.0) is None


# --- Feedback tails --------------------------------------------------------

def _noise(seconds, sr=11025, level=0.05, seed=0):
    import numpy as np
    return (np.random.default_rng(seed).standard_normal(int(seconds * sr)) * level).astype(np.float32)


def _tone(seconds, hz, sr=11025, level=0.5, decay_db_per_s=0.0, vibrato=0.0):
    import numpy as np
    t = np.arange(int(seconds * sr)) / sr
    amp = level * 10 ** (-decay_db_per_s * t / 20)
    phase = 2 * np.pi * hz * (t + vibrato * np.sin(2 * np.pi * 0.25 * t) / (2 * np.pi * 0.25))
    return (amp * np.sin(phase)).astype(np.float32)


def test_peak_track_sees_one_narrow_tone_as_prominent_and_noise_as_not():
    import numpy as np
    hz, prom, _ = ss.peak_track(_tone(3, 660.0) + _noise(3))
    assert np.allclose(hz, 660.0, atol=6.0)
    assert prom.min() > 25.0
    _, noise_prom, _ = ss.peak_track(_noise(3))
    assert noise_prom.max() < 15.0


def test_feedback_tail_start_finds_a_steady_tone_held_after_the_band():
    import numpy as np
    band = _noise(4, level=0.3)
    held = _tone(6, 880.0) + _noise(6, seed=1)
    start = ss.feedback_tail_start(np.concatenate([band, held]), end_offset=10.0)
    assert start is not None and abs(start - 4.0) <= 0.5


def test_feedback_tail_start_ignores_a_fading_final_chord():
    import numpy as np
    chord = sum(_tone(6, hz, level=0.2, decay_db_per_s=6.0) for hz in (196.0, 247.0, 294.0, 392.0))
    signal = np.concatenate([_noise(4, level=0.3), chord + _noise(6, seed=2, level=0.002)])
    assert ss.feedback_tail_start(signal, end_offset=10.0) is None


def test_feedback_tail_start_ignores_a_single_note_that_fades():
    import numpy as np
    note = _tone(6, 440.0, decay_db_per_s=5.0) + _noise(6, seed=3, level=0.002)
    assert ss.feedback_tail_start(np.concatenate([_noise(4, level=0.3), note]), end_offset=10.0) is None


def test_feedback_runs_need_one_pitch_held_long_enough():
    import numpy as np
    wandering = _tone(6, 600.0, vibrato=0.08) + _noise(6)
    assert ss.feedback_runs(*ss.peak_track(wandering)) == []
    short = np.concatenate([_noise(3, level=0.3), _tone(1.0, 700.0), _noise(3, level=0.3, seed=4)])
    assert ss.feedback_runs(*ss.peak_track(short)) == []


def test_split_ends_a_song_where_a_feedback_tail_starts():
    # two songs with a break at 200 s; feedback rings from 193 s until the break
    level = _level((200, -10), (10, -40), (200, -10), (10, -40))
    chroma = np.tile(np.eye(12)[0], (420, 1))
    shares = np.tile([0.5, 0.2, 0.15, 0.1, 0.05], (420, 1))
    calls = []

    def feedback(lo, end):
        calls.append((lo, end))
        return 193.0 if 190.0 < end < 210.0 else None

    plain = ss.split_from_features(["One", "Two"], level, chroma, shares, 420.0)
    split = ss.split_from_features(["One", "Two"], level, chroma, shares, 420.0,
                                   feedback=feedback, trust_feedback=True)
    assert len(calls) == 1                            # each end between songs; the last ends with the show
    assert split.ends[0] == pytest.approx(193.0)
    assert split.starts == plain.starts               # starts never move
    assert split.ends[1] == plain.ends[1]
    assert any("moved back" in why and ss.format_time(plain.ends[0]) in why for why in split.checks[0])


def test_untrusted_feedback_tail_is_marked_but_moves_nothing():
    def feedback(lo, end):
        return 193.0 if 190.0 < end < 210.0 else None

    transcript = _transcript((50, 54, "this is song one"), (300, 304, "this is song two"))
    plain = ss.split_from_features(["Song One", "Song Two"], *_two_songs(), transcript)
    split = ss.split_from_features(["Song One", "Song Two"], *_two_songs(), transcript,
                                   feedback=feedback, trust_feedback=False)
    assert (split.starts, split.ends) == (plain.starts, plain.ends)
    assert split.checks[0] == ["end: the last 7 s may be feedback; if so, the song ends at 3:13.0"]
    assert split.checks[1] == []


def test_the_command_trusts_the_feedback_detector_by_default(tmp_path):
    assert ss.TRUST_FEEDBACK is True
    with patch("setlist_split.load_mono_audio", return_value=np.zeros(11025, dtype=np.float32)), \
            patch("setlist_split.audio_feedback", return_value="detector"), \
            patch("setlist_split.split_from_features") as split:
        ss.detect_setlist_boundaries(tmp_path / "show.mp3", ["One", "Two"])
    assert split.call_args.kwargs["feedback"] == "detector"
    assert split.call_args.kwargs["trust_feedback"] is True


def _riffkit(tmp_path, monkeypatch, *options):
    """Run the command on a stand-in recording of two songs, the first with a
    feedback tail from 193 s; return its boundaries.txt."""
    import riffkit
    import usage_notice

    audio, setlist, out = tmp_path / "show.mp3", tmp_path / "set.txt", tmp_path / "out"
    audio.touch()
    out.mkdir(exist_ok=True)
    setlist.write_text("One\nTwo\n")
    level, chroma, shares, seconds = _two_songs()
    monkeypatch.setattr(usage_notice, "ensure_accepted", lambda: None)
    monkeypatch.setattr(ss, "load_mono_audio",
                        lambda _: np.zeros(int(seconds * ss.ANALYSIS_SAMPLE_RATE), dtype=np.float32))
    monkeypatch.setattr(ss, "level_curve", lambda _: level)
    monkeypatch.setattr(ss, "tone_features", lambda _: (chroma, shares))
    monkeypatch.setattr(ss, "beat_strength", lambda _: None)
    monkeypatch.setattr(ss, "audio_percussion", lambda _: None)
    monkeypatch.setattr(ss, "audio_feedback", lambda _: lambda lo, end: 193.0 if 190.0 < end < 210.0 else None)
    monkeypatch.setattr(riffkit, "split_concert_into_songs", lambda *a, **k: out)
    assert riffkit.run([str(audio), "--split-concert", "--setlist-mode", "--song-list", str(setlist),
                         "--output", str(out), *options]) == 0
    return ss.read_boundaries_file(out / "boundaries.txt")


def test_no_trust_feedback_splits_as_if_there_were_no_detector(tmp_path, monkeypatch, capsys):
    plain = ss.split_from_features(["One", "Two"], *_two_songs())
    assert [b[:2] for b in _riffkit(tmp_path, monkeypatch, "--no-trust-feedback")] == [
        pytest.approx(s[:2], abs=0.05) for s in plain.segments()]
    out = capsys.readouterr().out
    assert "CHECK" in out and "may be feedback; if so, the song ends at 3:13.0" in out


def test_the_default_moves_only_the_end_with_feedback_and_marks_it(tmp_path, monkeypatch, capsys):
    default = _riffkit(tmp_path, monkeypatch)
    out = capsys.readouterr().out
    assert "beta" in out
    row = next(line for line in out.splitlines() if line.startswith("1 "))
    assert "3:13.0" in row and "CHECK" in row
    assert "moved back 7 s to where feedback seems to start" in out
    marked = _riffkit(tmp_path, monkeypatch, "--no-trust-feedback")
    assert default[0][1] == pytest.approx(193.0) and marked[0][1] > 198.0
    assert (default[0][0], default[1]) == (marked[0][0], marked[1])


def test_the_old_trust_feedback_option_still_works_and_changes_nothing(tmp_path, monkeypatch, capsys):
    default = _riffkit(tmp_path, monkeypatch), capsys.readouterr().out
    assert (_riffkit(tmp_path, monkeypatch, "--trust-feedback"), capsys.readouterr().out) == default


@pytest.mark.parametrize("flag", ["--trust-feedback", "--no-trust-feedback"])
@pytest.mark.parametrize("options", [[], ["--split-concert"], ["--setlist-mode"],
                                     ["--split-concert", "--setlist-mode", "--boundaries", "b.txt"]])
def test_trust_feedback_is_refused_where_it_would_do_nothing(tmp_path, capsys, options, flag):
    import riffkit
    with pytest.raises(SystemExit) as stop:
        riffkit.run([str(tmp_path / "show.mp3"), "--output", str(tmp_path), flag, *options])
    assert stop.value.code == 2
    assert f" {flag} only works with" in capsys.readouterr().err


# --- scripts/eval_gothenburg.py --------------------------------------------

@pytest.mark.parametrize("way, trust", [("default", None), ("no_trust_feedback", False)])
def test_the_eval_and_the_command_use_the_same_detectors(tmp_path, monkeypatch, way, trust):
    # The command once left the feedback detector out, so the published score
    # was better than what people got (#48).
    from scripts import eval_gothenburg as ev

    level, chroma, shares, seconds = _two_songs()
    audio = tmp_path / "show.mp3"
    seen = []

    def split(*args, **kwargs):
        seen.append(kwargs)
        return ss.SetlistSplit(titles=["One"], starts=[0.0], ends=[100.0], checks=[[]])

    monkeypatch.setattr(ss, "split_from_features", split)
    monkeypatch.setattr(ss, "load_mono_audio", lambda _: np.zeros(11025, dtype=np.float32))
    monkeypatch.setattr(ss, "beat_strength", lambda _: "beat")
    monkeypatch.setattr(ss, "audio_percussion", lambda a: ("percussion", a))
    monkeypatch.setattr(ss, "audio_feedback", lambda a: ("feedback", a))
    monkeypatch.setattr(ev, "features", lambda *a: {"level": level, "chroma": chroma, "shares": shares,
                                                    "duration": seconds, "beat": "beat"})
    (tmp_path / "set.txt").write_text("One\n")
    (tmp_path / "key.txt").write_text("1  0:00.0  1:40.0  N  One\n")
    hints = ss.parse_setlist_hints(tmp_path / "set.txt")

    ss.detect_setlist_boundaries(audio, ["One"], hints=hints,
                                 **({} if trust is None else {"trust_feedback": trust}))
    ev.run(transcript=False, trust_feedback=ev.WAYS[way][1], audio=audio,
           setlist=tmp_path / "set.txt", key_file=tmp_path / "key.txt")
    assert seen[0] == seen[1]
    assert seen[0]["feedback"] == ("feedback", audio) and seen[0]["trust_feedback"] is (trust is None)


def test_the_eval_names_both_ways(monkeypatch, capsys, tmp_path):
    import json
    from scripts import eval_gothenburg as ev

    def run(label, trust_feedback, **_):
        errs = {"passed": trust_feedback, "within5": 26 if trust_feedback else 24, "count": 26,
                "mean": 1.0, "max": 4.0}
        return None, [], errs

    monkeypatch.setattr(ev, "run", run)
    ev.run_both(json_out=tmp_path / "out.json")
    lines = capsys.readouterr().out.splitlines()
    assert any("26/26" in x and "DEFAULT" in x and "PASS" in x for x in lines)
    assert any("24/26" in x and "--no-trust-feedback" in x and "FAIL" in x for x in lines)
    assert list(json.loads((tmp_path / "out.json").read_text())) == ["default", "no_trust_feedback"]


def test_eval_score_passes_within_5_s_and_names_misses_marked_ok():
    from scripts import eval_gothenburg as ev

    key = [(0.0, 100.0, "A"), (110.0, 200.0, "B"), (210.0, 300.0, "C")]

    def split(ends):
        return ss.SetlistSplit(titles=["A", "(solo)", "B", "C"], starts=[0.0, 102.0, 110.0, 210.0],
                               ends=ends, checks=[[], ["skip entry"], ["listen"], []])

    _, good = ev.score(split([104.0, 109.0, 200.0, 300.0]), key)
    assert good["passed"] and good["silent_misses"] == []
    _, bad = ev.score(split([100.0, 109.0, 208.0, 312.0]), key)
    assert not bad["passed"]
    assert bad["silent_misses"] == ["C"]                 # B missed too, but was marked CHECK


def test_top_note_share_is_high_for_one_ringing_pitch_and_low_for_a_chord():
    import numpy as np
    one = ss.top_note_share(_tone(4, 440.0) + _noise(4, level=0.005))
    chord = ss.top_note_share(sum(_tone(4, hz, level=0.25) for hz in (261.6, 329.6, 392.0, 466.2)))
    assert one.min() > 0.9
    assert chord.max() < 0.5
    assert ss.top_note_share(_noise(4)).max() < 0.3
    assert len(ss.top_note_share(np.zeros(100, dtype=np.float32))) == 0


def test_feedback_takeover_needs_the_balance_to_fall_and_one_note_to_ring():
    import numpy as np
    balance = np.concatenate([np.full(20, 6.0), np.full(20, 0.0)])     # sustained sound takes over at 20 s
    ringing = np.concatenate([np.full(20, 0.4), np.full(20, 0.85)])    # and one note rings on
    spread = np.concatenate([np.full(20, 0.4), np.full(20, 0.5)])      # several notes: a chord or held notes
    assert ss.feedback_takeover(balance, ringing, origin=100.0, lo=105.0, hi=135.0) == 120.0
    assert ss.feedback_takeover(balance, spread, origin=100.0, lo=105.0, hi=135.0) is None
    small = np.concatenate([np.full(20, 3.0), np.full(20, 0.0)])       # a 3 dB fall is not enough
    assert ss.feedback_takeover(small, ringing, origin=100.0, lo=105.0, hi=135.0) is None
    assert ss.feedback_takeover(balance, ringing, origin=100.0, lo=125.0, hi=135.0) is None  # outside the range
