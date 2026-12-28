"""Playing that setlist mode leaves in no song (setlist_split.unassigned_music), on made-up audio."""
import pytest

np = pytest.importorskip("numpy")

import setlist_split as ss  # noqa: E402

SR = ss.ANALYSIS_SAMPLE_RATE
RNG = np.random.default_rng(7)


@pytest.fixture(autouse=True)
def _same_sound_in_any_test_order():
    RNG.bit_generator.state = np.random.default_rng(7).bit_generator.state


def _tone(hz, seconds):
    """A plucked note with four overtones."""
    t = np.arange(int(seconds * SR)) / SR
    return sum(np.sin(2 * np.pi * hz * h * t) / h for h in range(1, 5)) * np.exp(-t * 1.5)


def _at(x, db):
    return (x * 10 ** (db / 20) / np.sqrt(np.mean(x ** 2))).astype(np.float32)


def _notes(seconds, every=0.5):
    """One guitar: a new note twice a second."""
    scale = 220 * 2 ** (np.array([0, 3, 5, 7, 10, 12]) / 12)
    return np.concatenate([_tone(RNG.choice(scale), every) for _ in range(int(seconds / every))])


def _band(seconds):
    """Chords and drums."""
    out = []
    for i in range(int(seconds * 2)):
        chord = sum(_tone(110 * 2 ** (n / 12), 0.5) for n in ((0, 4, 7, 12, 16), (5, 9, 12, 17, 21))[i // 4 % 2])
        out.append(chord + 2 * RNG.normal(0, 1, len(chord)) * np.exp(-np.arange(len(chord)) / SR * 40))
    return np.concatenate(out)


def _applause(seconds):
    n = int(seconds * SR)
    return RNG.normal(0, 1, n) * (1 + 0.3 * np.sin(np.arange(n) / SR))


def _talk(seconds):
    """Syllables: a buzz that slides in pitch, with noise and pauses."""
    out = []
    while sum(map(len, out)) < seconds * SR:
        n = int(RNG.uniform(.12, .3) * SR)
        pitch = np.cumsum(np.linspace(RNG.uniform(90, 150), RNG.uniform(90, 150), n)) / SR
        voice = sum(np.sin(2 * np.pi * h * pitch) for h in range(1, 20)) + RNG.normal(0, 3, n)
        out += [voice * np.hanning(n), np.zeros(int(RNG.choice([.05, .1, .8]) * SR))]
    return np.concatenate(out)[:int(seconds * SR)]


def _tuning(seconds):
    """An open string for 2 s, then 3 s of a noisy stage."""
    out = []
    for i in range(int(seconds / 5)):
        out.append(np.concatenate([_tone((82.4, 110, 146.8, 196)[i % 4], 2), np.zeros(3 * SR)]))
    x = np.concatenate(out)
    return x + RNG.normal(0, 0.05, len(x))


def _show(gap, gap_db, songs=100):
    """A song, the gap at gap_db against the songs' level, and a song; and what setlist mode made of it."""
    gap = np.zeros(0) if gap is None else _at(gap, -20 + gap_db)
    noise = RNG.normal(0, 1, len(gap)) * 10 ** (-70 / 20)
    samples = np.concatenate([_at(_band(songs), -20), gap + noise, _at(_band(songs), -20)]).astype(np.float32)
    end = songs + len(gap) / SR
    return samples, ss.SetlistSplit(["One", "Two"], [0.0, end], [float(songs), end + songs])


def _named(gap, gap_db):
    samples, split = _show(gap, gap_db)
    before = (list(split.starts), list(split.ends))
    found = ss.unassigned_music(split, samples, ss.level_curve(samples))
    assert (split.starts, split.ends) == before
    return found


@pytest.mark.parametrize("db", (-6, -15, -25))
def test_quiet_playing_between_songs_is_found_whole(db):
    [(start, end)] = _named(_notes(90), db)
    # The ends can be a few seconds off: it looks at 15 s at a time.
    assert start == pytest.approx(100, abs=8) and end == pytest.approx(190, abs=8)


def test_a_band_as_loud_as_the_songs_is_found():
    [(start, end)] = _named(_band(80), -3)
    assert start == pytest.approx(100, abs=8) and end == pytest.approx(180, abs=8)


@pytest.mark.parametrize("make", (_applause, _talk, _tuning, lambda s: RNG.normal(0, 1, int(s * SR))),
                         ids=("applause", "talk", "tuning", "noise"))
@pytest.mark.parametrize("db", (-3, -20))
def test_applause_talk_and_tuning_are_not(make, db):
    assert _named(make(120), db) == []


def test_silence_and_short_playing_are_not():
    assert _named(np.concatenate([np.zeros(60 * SR), _notes(1), np.zeros(60 * SR)]), -40) == []
    assert _named(_notes(45), -15) == []
    assert _named(None, 0) == []


def test_only_the_playing_is_named_when_there_is_applause_around_it():
    gap = np.concatenate([_at(_applause(40), -20), _at(_notes(90), -20), _at(_applause(30), -20)])
    [(start, end)] = _named(gap, -15)
    assert start == pytest.approx(140, abs=8) and end == pytest.approx(230, abs=8)


def test_before_the_first_song_and_after_the_last():
    samples, _ = _show(None, 0)
    notes = _at(_notes(70), -35)
    samples = np.concatenate([notes, samples, notes])
    split = ss.SetlistSplit(["One", "Two"], [70.0, 170.0], [170.0, 270.0])
    split.unassigned = ss.unassigned_music(split, samples, ss.level_curve(samples))
    assert len(split.unassigned) == 2
    text = ss.format_boundaries(split)
    assert "before One" in text and "after Two" in text


def test_playing_in_a_skip_entry_is_not_named_again():
    samples, _ = _show(_notes(90), -15)
    split = ss.SetlistSplit(["One", "(solo)", "Two"], [0.0, 100.0, 190.0], [100.0, 190.0, 290.0])
    assert ss.unassigned_music(split, samples, ss.level_curve(samples)) == []


def test_the_list_says_where_and_what_to_do_and_can_still_be_read_back(tmp_path):
    split = ss.SetlistSplit(["One", "Two"], [0.0, 1183.4], [1028.0, 1278.0])
    plain = ss.format_boundaries(split)
    split.unassigned = [(1028.0, 1183.0)]
    text = ss.format_boundaries(split)
    assert text.startswith(plain + "\n\nPlaying that is in no song, so in no file:\n"
                           "  17:08.0 to 19:43.0 (2 min 35 s), between One and Two\n")
    f = tmp_path / "boundaries.txt"
    f.write_text(text + "\n")
    assert [title for *_, title in ss.read_boundaries_file(f)] == ["One", "Two"]
    # What it says to do: a number, the two times and a name.
    f.write_text(text.replace("\n2 ", "\n9 17:08.0 19:43.0 Quiet guitar\n2 ", 1))
    assert ss.read_boundaries_file(f)[1] == (1028.0, 1183.0, "Quiet guitar")


def test_the_command_finds_it_in_a_recording(tmp_path, monkeypatch):
    samples, _ = _show(_notes(90), -15)
    monkeypatch.setattr(ss, "load_mono_audio", lambda path: samples)
    monkeypatch.setattr(ss, "detectors", lambda path, trust: {})
    split = ss.detect_setlist_boundaries(tmp_path / "show.wav", ["One", "Two"])
    [(start, end)] = split.unassigned
    assert split.ends[0] <= start + 1 and end <= split.starts[1] + 1
    assert end - start > 75
    assert "between One and Two" in ss.format_boundaries(split)
