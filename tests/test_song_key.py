"""The likely key, and "play it in G". The sounds are made by
scripts/measure_key.py, which also measures how often the guess is right."""
import re
import shutil
import sys
from pathlib import Path

import pytest

np = pytest.importorskip("numpy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import measure_key as made
import reaper_project as rp
import song_key as sk
import song_tuning as st
from test_song_tuning import drums, pitches, read_wav, write_wav

Em, G, E = sk.Key(4, True), sk.Key(7, False), sk.Key(4, False)


@pytest.mark.parametrize("home", range(12))
@pytest.mark.parametrize("name", ["I IV V I", "i iv V i", "natural minor scale"])
def test_all_24_keys(home, name):
    if name in made.SCALES:
        minor, steps = made.SCALES[name]
        samples = made.scale(steps, home)
    else:
        minor, chords = made.SEEN[name]
        samples = made.loop(chords, home, home, cents=home * 7 % 40 - 20, seconds=16)
    assert made.hear(samples).key == sk.Key(home, bool(minor))


def test_it_declines_rather_than_guess():
    vamp = made.hear(made.loop("9m 5M 0M 7M", 0, 1))  # C major or A minor? the same chords
    assert vamp.key is None and "about equally well" in vamp.why
    assert "not sure, so no guess" in sk.describe(vamp)
    for nothing in (np.zeros(20 * st.SAMPLE_RATE), drums(), np.random.default_rng(3).normal(0, .1, 20 * st.SAMPLE_RATE)):
        assert made.hear(nothing).key is None


def test_words():
    assert sk.describe(sk.Guess(G, True)) == "Key: probably G major (fairly sure). Check it by ear."
    assert sk.describe(sk.Guess(G, False, Em)) == "Key: probably G major (not very sure; E minor is close). Check it by ear."
    assert [str(sk.Key(n, m)) for n, m in ((10, False), (6, True), (3, True), (8, True))] == ["Bb major", "F# minor", "Eb minor", "G# minor"]


@pytest.mark.parametrize("text, expected", [
    ("G", (7, None)), ("g", (7, None)), ("Bb", (10, None)), ("bb", (10, None)), ("b", (11, None)), ("F#m", (6, True)),
    ("f sharp minor", (6, True)), ("A flat", (8, None)), ("CM", (0, False)), ("Cm", (0, True)), ("C maj", (0, False)),
    ("Cb", (11, None)), ("B#", (0, None)), ("E♭ major", (3, False)),
])
def test_keys_as_people_write_them(text, expected):
    assert sk.parse(text) == expected


@pytest.mark.parametrize("text", ["", "H", "G7", "major", "Gmm", "1", "to G"])
def test_not_a_key(text):
    with pytest.raises(ValueError, match="isn't a key"):
        sk.parse(text)


def test_the_smallest_shift():
    assert sk.shift(E, G, 0) == 3 and sk.shift(G, E, 0) == -3
    assert sk.shift(E, E, 0) == 0 and sk.shift(E, E, .35) == .35
    assert sk.shift(E, sk.Key(10, False), 0) == -6           # as far either way: down
    assert sk.shift(E, sk.Key(10, False), -.3) == 5.7        # here up is nearer
    assert max(abs(sk.shift(sk.Key(a, False), sk.Key(b, False), c)) for a in range(12) for b in range(12) for c in (-.5, 0, .5)) == 6
    assert sk.target(Em, (7, None)) == sk.Key(7, True)       # minor stays minor
    with pytest.raises(ValueError, match="can't make a minor song major. E minor has the same notes as G major"):
        sk.target(Em, (7, False))


@pytest.fixture
def song(tmp_path, monkeypatch):
    if shutil.which("ffmpeg") is None:  # the pytest job in CI
        import setlist_split
        monkeypatch.setattr(setlist_split, "load_mono_audio", read_wav)
    folder = tmp_path / "My Song"
    folder.mkdir()
    write_wav(folder / "other.wav", made.loop(made.SEEN["i iv V i"][1], 4, 1, cents=-35, seconds=16))  # E minor
    write_wav(folder / "drums.wav", drums())
    rp.write_reaper_project(folder / "My Song.RPP", folder, original=None, length_seconds=16, lyrics=[])
    return folder


def test_play_it_in_another_key(song, capsys):
    rpp = song / "My Song.RPP"
    before = rpp.read_bytes()

    def run(*args):
        code = st.main([str(song), *args])
        out = capsys.readouterr()
        return code, out.out + out.err, {k: float(v) for k, v in pitches(rpp).items()}
    code, text, got = run()
    assert code == 0 and "Key: probably E minor (fairly sure" in text and "to A" in text and rpp.read_bytes() == before
    code, text, got = run("to", "G")
    assert code == 0 and got == {"Drums": 0, "Other": pytest.approx(3.35, abs=.03)}
    assert re.search(r"From E minor to G minor: 3\.3\d semitones up, 0\.3\d of it to reach A=440", text)
    assert text.index("From E minor") < text.index("the project plays")
    code, text, got = run("to", "D")  # from the recording's E, not from G
    assert "From E minor to D minor" in text and got["Other"] == pytest.approx(-1.65, abs=.03) and got["Drums"] == 0
    assert run("to", "E")[2]["Other"] == pytest.approx(.35, abs=.03)
    assert run("to", "Bb", "minor", "--from", "Am")[2]["Other"] == pytest.approx(1.35, abs=.03)
    assert run("--from", "Am", "to", "Bbm")[2]["Other"] == pytest.approx(1.35, abs=.03)
    assert run("-0.5")[2]["Other"] == -.5
    code, text, got = run("to", "G", "major")
    assert code == 1 and "Nothing was changed" in text and got["Other"] == -.5
    run("0")
    assert rpp.read_bytes() == before


def test_when_the_key_isnt_known(song, capsys):
    write_wav(song / "other.wav", made.loop("9m 5M 0M 7M", 0, 1, seconds=16))
    before = (song / "My Song.RPP").read_bytes()
    assert st.main([str(song), "to", "G"]) == 1
    text = "".join(capsys.readouterr())
    assert "not sure, so no guess" in text and "--from" in text and "Nothing was changed" in text
    assert (song / "My Song.RPP").read_bytes() == before
    assert st.main([str(song), "to", "G", "--from", "C"]) == 0
    assert pitches(song / "My Song.RPP")["Other"] == "-5"


@pytest.mark.parametrize("args", [["to"], ["to", "H"], ["G"], ["1", "2"], ["1", "--from", "G"], ["to", "G", "--from", "x"]])
def test_unclear_commands_change_nothing(song, args):
    before = (song / "My Song.RPP").read_bytes()
    with pytest.raises(SystemExit):
        st.main([str(song), *args])
    assert (song / "My Song.RPP").read_bytes() == before
