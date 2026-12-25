"""The default stem separation, scnet_separate.py and third_party/scnet, run
for real on PyTorch but with a tiny network and made-up songs: no weights and
nothing to download. tests/test_pipeline.py runs the real models.

tests.yml runs this file on every pull request with PyTorch but no ffmpeg;
pipeline.yml runs it with ffmpeg too.
"""

import errno
import hashlib
import os
import shutil
import signal
import subprocess
import sys
import textwrap
import time
import wave
from pathlib import Path

import numpy as np
import pytest

import riffkit
import scnet_separate as sc

torch = pytest.importorskip("torch", reason="PyTorch isn't installed, so stem separation isn't tested")

from third_party.scnet.apply import apply_model  # noqa: E402
from third_party.scnet.SCNet import SCNet  # noqa: E402

RATE = sc.SAMPLE_RATE
SOURCES = ["drums", "bass", "other", "vocals"]  # the order the real weights use
needs_ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg isn't installed (pipeline.yml has it)")
pytestmark = pytest.mark.filterwarnings("ignore:A window was not provided")

TINY = dict(sources=SOURCES, nfft=512, hop_size=128, win_size=512, num_dplayer=2, compress=2)


def tiny_net(channels=2):
    torch.manual_seed(0)
    return SCNet(audio_channels=channels, dims=[channels * 2, 4, 8, 8], **TINY).eval()


# ---------------------------------------------------------------------------
# The network
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("channels", [1, 2])
@pytest.mark.parametrize("length", [300, 1024, 1025, RATE + 7])  # on and off a whole number of hops
def test_the_network_gives_every_stem_the_shape_of_the_song(channels, length):
    with torch.no_grad():
        out = tiny_net(channels)(torch.randn(3, channels, length))
    assert out.shape == (3, len(SOURCES), channels, length)
    assert torch.isfinite(out).all()


def test_songs_in_a_batch_do_not_leak_into_each_other():
    net, songs = tiny_net(), torch.randn(2, 2, 5000)
    with torch.no_grad():
        together, alone = net(songs), net(songs[1:])
    torch.testing.assert_close(together[1:], alone, atol=1e-4, rtol=1e-3)


@pytest.fixture
def unluckiest_shift(monkeypatch):
    """apply_model shifts the song by a random amount. The largest leaves the shortest pieces."""
    monkeypatch.setattr(sys.modules["random"], "randint", lambda low, high: high)


@pytest.mark.parametrize("length", [1, 2, 100, 5000, 10 * RATE + 3])  # the last one ends in a piece of 3 samples
def test_the_real_size_network_takes_very_short_pieces(length, unluckiest_shift):
    # The model alone can't take less than half an FFT window.
    net = SCNet(sources=SOURCES, dims=[4, 4, 4, 4], num_dplayer=2, compress=2).eval()
    out = apply_model(net, torch.randn(1, 2, length), overlap=0.5)
    assert out.shape == (1, 4, 2, length)
    assert torch.isfinite(out).all()


# ---------------------------------------------------------------------------
# Joining the pieces
# ---------------------------------------------------------------------------

class Copies(torch.nn.Module):
    """Stands in for the network: stem number n is the song times gains[n]."""

    def __init__(self, gains=(1, 1, 1, 1)):
        super().__init__()
        self.sources, self.gains, self.lengths = SOURCES, gains, []

    def forward(self, x):
        self.lengths.append(x.shape[-1])
        return torch.stack([x * g for g in self.gains], 1)


@pytest.mark.parametrize("seconds", [0.3, 19.99, 20, 20.01, 30, 47.123])
def test_joined_pieces_are_the_song_again(seconds):
    song = torch.randn(1, 2, int(seconds * RATE))
    model = Copies((1, 0.5, -1, 0))
    out = apply_model(model, song, overlap=0.5)
    for stem, gain in enumerate(model.gains):
        # Any gap, click or shift by a single sample would show in noise.
        torch.testing.assert_close(out[:, stem], song * gain, atol=1e-5, rtol=0)
    assert len(model.lengths) == -(-song.shape[-1] // (10 * RATE))  # a piece every 10 s


def test_very_short_pieces_are_joined_in_the_right_place(unluckiest_shift):
    song = torch.randn(1, 2, 10 * RATE + 3)
    out = apply_model(Copies(), song, overlap=0.5)
    torch.testing.assert_close(out[:, 0], song, atol=1e-5, rtol=0)


def test_pieces_that_disagree_are_crossfaded_not_cut():
    class Louder(Copies):  # each piece comes back at another level
        def forward(self, x):
            self.lengths.append(0)
            return torch.full((1, 4, *x.shape[1:]), float(len(self.lengths) % 2))

    out = apply_model(Louder(), torch.zeros(1, 2, 45 * RATE), overlap=0.5)[0, 0, 0]
    assert out.max() > 0.99 and out.min() < 0.01
    assert out.diff().abs().max() < 1e-4  # a cut would jump by 1


# ---------------------------------------------------------------------------
# From a song to four files
# ---------------------------------------------------------------------------

def tone(freq, seconds, rate=RATE, level=0.3):
    t = np.arange(int(seconds * rate)) / rate
    return np.stack([np.sin(2 * np.pi * freq * t), np.sin(2 * np.pi * freq * 1.5 * t)]).astype(np.float32) * level


def write_song(path, audio, rate=RATE):
    with wave.open(str(path), "wb") as w:
        w.setnchannels(audio.shape[0]), w.setsampwidth(2), w.setframerate(rate)
        w.writeframes((audio * 32767).round().astype("<i2").T.tobytes())
    return path


def read_stem(path):
    with wave.open(str(path)) as w:
        assert (w.getnchannels(), w.getsampwidth(), w.getframerate()) == (2, 2, RATE)
        return np.frombuffer(w.readframes(w.getnframes()), "<i2").reshape(-1, 2).T / 32767


@pytest.fixture
def song(tmp_path, monkeypatch):
    """A song, its decoded sound without needing ffmpeg, and a stand-in model."""
    audio = tone(220, 2.5)
    monkeypatch.setattr(sc, "read_audio", lambda path: audio.copy())
    monkeypatch.setattr(sc, "load_model", lambda model, device: Copies((0.1, 0.2, 0.3, 0.4)))
    path = tmp_path / "My Song.wav"
    path.write_bytes(b"decoded by the line above")
    return path


def run(song, out):
    return sc.main([str(song), "--out", str(out), "--device", "cpu"])


def files_in(folder):
    return sorted(p.relative_to(folder).as_posix() for p in Path(folder).rglob("*") if p.is_file())


STEMS = {"drums": 0.1, "bass": 0.2, "other": 0.3, "vocals": 0.4}  # what the stand-in puts in each
FOLDER = "scnet-large/My Song"


def test_stems_have_the_right_names_length_and_level(song, tmp_path):
    out = tmp_path / "out"
    assert run(song, out) == 0
    assert files_in(out) == sorted(f"{FOLDER}/{name}.wav" for name in STEMS)
    want = sc.read_audio(song)
    for name, gain in STEMS.items():
        got = read_stem(out / FOLDER / f"{name}.wav")
        assert got.shape == want.shape, name
        assert np.abs(got - want * gain).max() < 1e-3, name


def test_a_song_that_would_clip_keeps_the_balance_between_its_stems(song, tmp_path, monkeypatch):
    monkeypatch.setattr(sc, "load_model", lambda *a: Copies((4, 1, 1, 2)))
    assert run(song, tmp_path) == 0
    peak = {name: np.abs(read_stem(tmp_path / FOLDER / f"{name}.wav")).max() for name in STEMS}
    assert peak["drums"] == pytest.approx(1, abs=1e-3)
    assert peak["bass"] == pytest.approx(0.25, abs=1e-3)
    assert peak["vocals"] == pytest.approx(0.5, abs=1e-3)


def test_silence_stays_silent(song, tmp_path, monkeypatch):
    monkeypatch.setattr(sc, "read_audio", lambda path: np.zeros((2, 30000), np.float32))
    assert run(song, tmp_path) == 0
    assert not read_stem(tmp_path / FOLDER / "vocals.wav").any()


def test_the_whole_script_with_a_real_network_and_weights_file(song, tmp_path, monkeypatch):
    """Config, checkpoint, hashes and loading, in both of the forms the two download sources use."""
    monkeypatch.undo()
    monkeypatch.setattr(sc, "read_audio", lambda path: tone(220, 1))
    monkeypatch.setattr(sc, "cache_dir", lambda: tmp_path / "cache")
    (tmp_path / "cache").mkdir()
    settings = dict(TINY, audio_channels=2, dims=[4, 4, 8, 8])
    config = tmp_path / "cache/scnet.yaml"
    config.write_text("model:\n" + "".join(f"  {k}: {v}\n" for k, v in settings.items()))
    weights, checkpoint = tiny_net().state_dict(), tmp_path / "cache/scnet.th"
    results = []
    for saved in (weights, {"best_state": {f"module.{k}": v for k, v in weights.items()}}):
        torch.save(saved, checkpoint)
        monkeypatch.setitem(sc.MODELS, "scnet", {
            kind: [sc.Source("https://nowhere.example", hashlib.sha256(f.read_bytes()).hexdigest(), "test")]
            for kind, f in (("config", config), ("checkpoint", checkpoint))})
        monkeypatch.setattr(sys.modules["random"], "randint", lambda a, b: 1000)
        assert sc.main([str(song), "-n", "scnet", "--out", str(tmp_path), "--device", "cpu"]) == 0
        results.append(read_stem(tmp_path / "scnet/My Song/bass.wav"))
    assert results[0].any() and np.array_equal(*results)


# ---------------------------------------------------------------------------
# When it goes wrong: one clear line, exit status 1, and nothing that looks finished
# ---------------------------------------------------------------------------

def fails(song, out, capsys, says):
    before = files_in(out) if out.exists() else []
    assert run(song, out) == 1
    err = capsys.readouterr().err
    assert says in err and "Traceback" not in err, err
    assert (files_in(out) if out.exists() else []) == before
    assert before or not (out / FOLDER).exists()


def raiser(error):
    def fail(*args, **kwargs):
        raise error
    return fail


@pytest.mark.parametrize("error, says", [
    (MemoryError(), "Not enough memory"),
    (torch.OutOfMemoryError("CUDA out of memory. Tried to allocate 2 GiB"), "Not enough memory"),
    (RuntimeError("[enforce fail at alloc_cpu.cpp:124] DefaultCPUAllocator: can't allocate memory"), "Not enough memory"),
    (RuntimeError("Couldn't get a verified scnet checkpoint"), "Couldn't get a verified"),
])
def test_separating_fails(song, tmp_path, monkeypatch, capsys, error, says):
    model = Copies()
    model.forward = raiser(error)
    monkeypatch.setattr(sc, "load_model", lambda *a: model)
    fails(song, tmp_path / "out", capsys, says)


@pytest.mark.parametrize("earlier_run", [False, True])
def test_the_disk_fills_up_while_writing(song, tmp_path, monkeypatch, capsys, earlier_run):
    out = tmp_path / "out"
    if earlier_run:
        assert run(song, out) == 0
        (out / FOLDER / "lyrics.json").write_text("corrected by hand")
        kept = {f: (out / f).read_bytes() for f in files_in(out)}
    real, written = sc.write_wav, []

    def write_two(path, audio):
        if len(written) == 2:
            Path(path).write_bytes(b"half a stem")
            raise OSError(errno.ENOSPC, "No space left on device")
        written.append(path)
        real(path, audio)
    monkeypatch.setattr(sc, "write_wav", write_two)
    fails(song, out, capsys, "disk is full")
    if earlier_run:
        assert {f: (out / f).read_bytes() for f in files_in(out)} == kept


def test_a_second_run_keeps_the_other_files_of_the_project(song, tmp_path):
    assert run(song, tmp_path) == 0
    (tmp_path / FOLDER / "lyrics.json").write_text("corrected by hand")
    assert run(song, tmp_path) == 0
    assert (tmp_path / FOLDER / "lyrics.json").read_text() == "corrected by hand"


def test_a_model_that_returns_rubbish_is_not_written(song, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(sc, "load_model", lambda *a: Copies((float("nan"), 1, 1, 1)))
    fails(song, tmp_path / "out", capsys, "not valid sound")


def test_a_song_with_no_sound_in_it(song, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(sc, "read_audio", lambda path: np.zeros((2, 0), np.float32))
    fails(song, tmp_path / "out", capsys, "no sound")


def test_ffmpeg_is_missing(song, tmp_path, monkeypatch, capsys):
    monkeypatch.undo()
    monkeypatch.setattr(sc, "load_model", lambda *a: Copies())
    monkeypatch.setattr(sc.subprocess, "run", raiser(FileNotFoundError(2, "No such file", "ffmpeg")))
    fails(song, tmp_path / "out", capsys, "ffmpeg")


class Weights:
    """A made-up model whose files are on two made-up sites."""

    def __init__(self, tmp_path, monkeypatch):
        self.cache = tmp_path / "cache"
        good = hashlib.sha256(b"good").hexdigest()
        sources = [sc.Source("https://one.example", good, "site one"), sc.Source("https://two.example", good, "site two")]
        monkeypatch.setitem(sc.MODELS, "scnet", {"checkpoint": sources, "config": sources})
        monkeypatch.setattr(sc, "cache_dir", lambda: self.cache)
        self.asked = []

    def get(self, download):
        def downloader(url, dest):
            self.asked.append(url)
            Path(dest).write_bytes(b"go")
            download(url, dest)
        return sc.fetch("scnet", "checkpoint", downloader=downloader)


@pytest.fixture
def weights(tmp_path, monkeypatch):
    return Weights(tmp_path, monkeypatch)


def test_a_failed_download_names_each_site_and_leaves_nothing(weights):
    with pytest.raises(RuntimeError, match="(?s)site one: offline.*site two: offline"):
        weights.get(raiser(OSError("offline")))
    assert files_in(weights.cache) == []


def test_a_download_that_stops_short_is_refused(weights):
    with pytest.raises(RuntimeError, match="doesn't match"):
        weights.get(lambda url, dest: None)  # only half the bytes came
    assert files_in(weights.cache) == []


def test_a_full_disk_is_not_blamed_on_the_download_site(weights):
    with pytest.raises(OSError) as error:
        weights.get(raiser(OSError(errno.ENOSPC, "No space left on device")))
    assert error.value.errno == errno.ENOSPC
    assert weights.asked == ["https://one.example"]  # the other site can't help
    assert files_in(weights.cache) == []


def test_ctrl_c_during_the_download_leaves_no_part_of_it(weights):
    with pytest.raises(KeyboardInterrupt):
        weights.get(raiser(KeyboardInterrupt()))
    assert files_in(weights.cache) == []


def test_fetch_only_says_what_went_wrong(monkeypatch, tmp_path, capsys, weights):
    # conftest.py blocks urlopen, which is as good as being offline
    monkeypatch.setattr(sc.urllib.request, "urlopen", raiser(OSError("Network is unreachable")))
    assert sc.main(["--fetch-only", "-n", "scnet", "--out", str(tmp_path), "-"]) == 1
    err = capsys.readouterr().err
    assert "Network is unreachable" in err and "Traceback" not in err


# ---------------------------------------------------------------------------
# In a process of its own, as riffkit runs it
# ---------------------------------------------------------------------------

def child(tmp_path, before, song="song.wav"):
    """scnet_separate.py after some lines that change it."""
    script = tmp_path / "child.py"
    script.write_text(f"import sys\nsys.path.insert(0, {str(riffkit.SCNET_SCRIPT.parent)!r})\n" + textwrap.dedent(before)
                      + f"\nimport scnet_separate as sc\nsys.exit(sc.main([{song!r}, '--out', 'out', '--device', 'cpu']))\n",
                      encoding="utf-8")
    return [sys.executable, str(script)]


def test_without_pytorch_it_says_so(tmp_path):
    done = subprocess.run(child(tmp_path, "sys.modules['torch'] = None"), cwd=tmp_path, capture_output=True, text=True)
    assert done.returncode == 1
    assert "PyTorch" in done.stderr and "Traceback" not in done.stderr


@pytest.mark.skipif(os.name == "nt", reason="Ctrl+C can't be sent to one process on Windows")
def test_ctrl_c_halfway_leaves_no_stems(tmp_path):
    (tmp_path / "song.wav").touch()
    process = subprocess.Popen(child(tmp_path, """
        import time
        import numpy as np
        import scnet_separate as sc
        from pathlib import Path
        class Model:
            sources = ["drums", "bass", "other", "vocals"]
            def to(self, device): return self
            def __call__(self, x): return x[:, None].repeat(1, 4, 1, 1)
        sc.read_audio = lambda path: np.ones((2, 5000), np.float32)
        sc.load_model = lambda *a: Model()
        real, count = sc.write_wav, []
        def slow(path, audio):
            real(path, audio)
            count.append(path)
            if len(count) == 2:
                Path("halfway").touch()
                time.sleep(60)
        sc.write_wav = slow
    """), cwd=tmp_path, stderr=subprocess.PIPE, text=True)
    deadline = time.monotonic() + 60
    while not (tmp_path / "halfway").exists():
        assert process.poll() is None and time.monotonic() < deadline
        time.sleep(0.05)
    process.send_signal(signal.SIGINT)
    err = process.communicate(timeout=30)[1]
    assert process.returncode == 130
    assert "Traceback" not in err
    assert not (tmp_path / "out/scnet-large/song").exists()
    assert files_in(tmp_path / "out") == []


@pytest.mark.skipif(os.name == "nt", reason="Windows has no signals to be killed by")
def test_riffkit_says_so_when_the_system_kills_it(tmp_path, monkeypatch):
    # Linux ends a program that uses too much memory with no message at all.
    killed = tmp_path / "killed.py"
    killed.write_text("import os, signal\nos.kill(os.getpid(), signal.SIGKILL)\n")
    monkeypatch.setattr(riffkit, "SCNET_SCRIPT", killed)
    with pytest.raises(RuntimeError, match="out of memory"):
        riffkit.separate_stems(tmp_path / "song.wav", tmp_path)


# ---------------------------------------------------------------------------
# With the real ffmpeg
# ---------------------------------------------------------------------------

@needs_ffmpeg
@pytest.mark.parametrize("rate, channels", [(48000, 2), (48000, 1), (22050, 2)])
def test_a_song_at_another_rate_keeps_its_length_pitch_and_level(tmp_path, monkeypatch, rate, channels):
    monkeypatch.setattr(sc, "load_model", lambda *a: Copies())
    path = write_song(tmp_path / "My Song.wav", tone(440, 3, rate)[:channels], rate)
    assert run(path, tmp_path) == 0
    left = read_stem(tmp_path / FOLDER / "vocals.wav")[0]
    assert abs(len(left) - 3 * RATE) <= 32  # under a thousandth of a second
    middle = left[RATE:2 * RATE]
    assert np.abs(np.fft.rfft(middle)).argmax() == 440
    assert np.abs(middle).max() == pytest.approx(0.3, abs=0.01)


@needs_ffmpeg
def test_a_surround_song_becomes_stereo(tmp_path):
    audio = sc.read_audio(write_song(tmp_path / "six.wav", np.repeat(tone(440, 1), 3, axis=0)))
    assert audio.shape == (2, RATE) and audio.any()


@needs_ffmpeg
@pytest.mark.parametrize("content", [b"this is not music", None])
def test_a_file_ffmpeg_cannot_read(tmp_path, monkeypatch, capsys, content):
    monkeypatch.setattr(sc, "load_model", lambda *a: Copies())
    path = tmp_path / "My Song.mp3"
    if content:
        path.write_bytes(content)
    fails(path, tmp_path / "out", capsys, "My Song.mp3")
