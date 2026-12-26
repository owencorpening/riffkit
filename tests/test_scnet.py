"""SCNet backend: model selection, the SHA-256 check on downloaded weights,
and four SCNet stems on the REAPER tracks. No real weights or audio needed."""

import hashlib
import re
import wave
from pathlib import Path
from unittest.mock import MagicMock, patch

import numpy as np
import pytest

import reaper_project as rp
import riffkit
import scnet_separate as sc


# ---------------------------------------------------------------------------
# Backend selection
# ---------------------------------------------------------------------------

def _run_separate(tmp_path, capsys, model=None):
    folder = model or riffkit.STEM_MODEL
    (tmp_path / folder / "song").mkdir(parents=True)
    audio = tmp_path / "song.wav"
    audio.touch()
    with patch("riffkit.subprocess.run") as run:
        run.return_value = MagicMock(returncode=0)
        if model is None:
            riffkit.separate_stems(audio, tmp_path)
        else:
            riffkit.separate_stems(audio, tmp_path, model=model)
    return run.call_args[0][0], capsys.readouterr().out


def test_default_is_scnet_large_never_demucs():
    assert riffkit.STEM_MODEL == "scnet-large"
    assert riffkit.STEM_MODEL not in riffkit.DEMUCS_MODELS


def test_default_runs_scnet_large_without_the_demucs_notice(tmp_path, capsys):
    cmd, out = _run_separate(tmp_path, capsys)
    assert cmd[1] == str(riffkit.SCNET_SCRIPT)
    assert cmd[cmd.index("-n") + 1] == "scnet-large"
    assert "demucs" not in cmd
    assert riffkit.DEMUCS_NOTICE not in out


def test_scnet_fast_mode_runs_the_base_model(tmp_path, capsys):
    cmd, out = _run_separate(tmp_path, capsys, model="scnet")
    assert cmd[1] == str(riffkit.SCNET_SCRIPT)
    assert cmd[cmd.index("-n") + 1] == "scnet"
    assert riffkit.DEMUCS_NOTICE not in out


@pytest.mark.parametrize("model", ["htdemucs", "htdemucs_ft", "htdemucs_6s"])
def test_demucs_models_stay_selectable_and_print_the_notice_once(tmp_path, capsys, model):
    cmd, out = _run_separate(tmp_path, capsys, model=model)
    assert cmd[1] == str(riffkit.DEMUCS_SCRIPT)
    assert cmd[cmd.index("-n") + 1] == model
    assert out.count("Demucs weights are for research and personal use only.") == 1


def test_scnet_failure_is_reported_as_scnet(tmp_path):
    audio = tmp_path / "song.wav"
    audio.touch()
    with patch("riffkit.subprocess.run") as run:
        run.return_value = MagicMock(returncode=1)
        with pytest.raises(RuntimeError, match="SCNet failed"):
            riffkit.separate_stems(audio, tmp_path)


def test_runner_accepts_only_the_two_scnet_models():
    assert set(sc.MODELS) == set(riffkit.SCNET_MODELS) == {"scnet-large", "scnet"}
    with pytest.raises(SystemExit):
        sc.main(["song.wav", "-n", "htdemucs_ft", "--out", "x"])


def test_every_pinned_source_has_a_sha256():
    for model, kinds in sc.MODELS.items():
        assert set(kinds) == {"checkpoint", "config"}, model
        for kind, sources in kinds.items():
            assert sources, (model, kind)
            for src in sources:
                assert re.fullmatch(r"[0-9a-f]{64}", src.sha256), (model, kind, src.label)
                assert src.url.startswith("https://"), src.url


# ---------------------------------------------------------------------------
# SHA-256 check (fake files, fake downloader)
# ---------------------------------------------------------------------------

GOOD = b"pretend checkpoint"
GOOD_2 = b"pretend checkpoint, re-saved by a mirror"
BAD = b"something else entirely"
sha = lambda data: hashlib.sha256(data).hexdigest()


@pytest.fixture
def fake_model(monkeypatch):
    sources = [sc.Source("https://primary.example/ck", sha(GOOD), "primary"),
               sc.Source("https://mirror.example/ck", sha(GOOD_2), "mirror")]
    monkeypatch.setitem(sc.MODELS, "fake", {"checkpoint": sources, "config": sources})
    return sources


def _downloader(serving):
    calls = []

    def download(url, dest):
        calls.append(url)
        data = serving[url]
        if isinstance(data, Exception):
            raise data
        Path(dest).write_bytes(data)
    download.calls = calls
    return download


def test_verify_refuses_a_file_that_matches_no_pinned_hash(tmp_path, fake_model):
    f = tmp_path / "fake.th"
    f.write_bytes(BAD)
    with pytest.raises(sc.ChecksumError, match="refusing"):
        sc.verify(f, fake_model)
    f.write_bytes(GOOD)
    assert sc.verify(f, fake_model).label == "primary"


def test_fetch_keeps_a_matching_download(tmp_path, fake_model):
    dl = _downloader({"https://primary.example/ck": GOOD})
    path = sc.fetch("fake", "checkpoint", tmp_path, downloader=dl)
    assert path.read_bytes() == GOOD
    assert dl.calls == ["https://primary.example/ck"]
    assert not list(tmp_path.glob("*.part"))


def test_fetch_refuses_a_mismatched_download_and_uses_the_mirror(tmp_path, fake_model):
    dl = _downloader({"https://primary.example/ck": BAD, "https://mirror.example/ck": GOOD_2})
    path = sc.fetch("fake", "checkpoint", tmp_path, downloader=dl)
    assert path.read_bytes() == GOOD_2
    assert len(dl.calls) == 2


def test_fetch_falls_back_when_the_primary_is_unreachable(tmp_path, fake_model):
    dl = _downloader({"https://primary.example/ck": OSError("Drive quota exceeded"),
                      "https://mirror.example/ck": GOOD_2})
    assert sc.fetch("fake", "checkpoint", tmp_path, downloader=dl).read_bytes() == GOOD_2


def test_fetch_fails_and_leaves_nothing_when_no_source_matches(tmp_path, fake_model):
    dl = _downloader({"https://primary.example/ck": BAD, "https://mirror.example/ck": BAD})
    with pytest.raises(RuntimeError, match="Couldn't get a verified fake checkpoint"):
        sc.fetch("fake", "checkpoint", tmp_path, downloader=dl)
    assert list(tmp_path.iterdir()) == []


def test_fetch_uses_a_good_cached_file_without_downloading(tmp_path, fake_model):
    (tmp_path / "fake.th").write_bytes(GOOD_2)
    dl = _downloader({})
    assert sc.fetch("fake", "checkpoint", tmp_path, downloader=dl).read_bytes() == GOOD_2
    assert dl.calls == []


def test_fetch_replaces_a_corrupted_cached_file(tmp_path, fake_model):
    (tmp_path / "fake.th").write_bytes(BAD)
    dl = _downloader({"https://primary.example/ck": GOOD})
    assert sc.fetch("fake", "checkpoint", tmp_path, downloader=dl).read_bytes() == GOOD


def test_cache_is_the_torch_hub_checkpoints_folder(monkeypatch, tmp_path):
    torch_hub = pytest.importorskip("torch.hub")
    monkeypatch.setattr(torch_hub, "get_dir", lambda: str(tmp_path / "hub"))
    assert sc.cache_dir() == tmp_path / "hub" / "checkpoints" / "scnet"


# ---------------------------------------------------------------------------
# Config parsing (author's plain YAML and the mirror's tuple-tagged YAML)
# ---------------------------------------------------------------------------

def test_model_settings_reads_only_scnet_arguments(tmp_path):
    author = tmp_path / "a.yaml"
    author.write_text("data:\n  samplerate: 44100\nmodel:\n  sources: ['drums', 'bass', 'other', 'vocals']\n"
                      "  dims: [4, 64, 128, 256]\n  nfft: 4096\nepochs: 130\n")
    mirror = tmp_path / "m.yaml"
    mirror.write_text("model:\n  sources:\n  - drums\n  - bass\n  - other\n  - vocals\n"
                      "  dims: !!python/tuple\n  - 4\n  - 64\n  - 128\n  - 256\n  nfft: 4096\n")
    want = {"sources": ["drums", "bass", "other", "vocals"], "dims": [4, 64, 128, 256], "nfft": 4096}
    assert sc.model_settings(author) == want
    assert sc.model_settings(mirror) == want


def test_write_wav_is_16_bit_stereo_and_rescales_instead_of_clipping(tmp_path):
    audio = np.array([[0.0, 2.0, -1.0], [0.5, -2.0, 0.25]], dtype=np.float32)
    out = tmp_path / "s.wav"
    sc.write_wav(out, audio)
    with wave.open(str(out)) as w:
        assert (w.getnchannels(), w.getsampwidth(), w.getframerate()) == (2, 2, 44100)
        pcm = np.frombuffer(w.readframes(3), "<i2").reshape(-1, 2).T
    assert pcm.max() == 32767 and pcm.min() == -32767  # peak 2.0 scaled to full scale
    assert pcm[0, 2] == round(-0.5 * 32767)


# ---------------------------------------------------------------------------
# Four SCNet stems on the REAPER tracks
# ---------------------------------------------------------------------------

def test_four_scnet_stems_fill_the_four_tracks_and_the_project_builds(tmp_path):
    stems_dir = tmp_path / "scnet-large" / "song"
    stems_dir.mkdir(parents=True)
    for name in sc.STEM_NAMES:
        (stems_dir / f"{name}.wav").write_bytes(b"\0")
    original = tmp_path / "song.wav"
    original.write_bytes(b"\0")

    found = rp.match_stem_files(stems_dir)
    assert {k: v.name for k, v in found.items()} == {
        "Vocals": "vocals.wav", "Drums": "drums.wav", "Bass": "bass.wav", "Other": "other.wav"}

    rpp = stems_dir / "song.RPP"
    rp.write_reaper_project(rpp, stems_dir, original=original, length_seconds=10.0)
    text = rpp.read_text()
    names = re.findall(r'^\s{4}NAME "([^"]+)"', text, flags=re.MULTILINE)
    assert names == ["Vocals", "Drums", "Bass", "Other", "Original"]
    assert "Guitar" not in text and "Piano" not in text
    for name in sc.STEM_NAMES:
        assert f'FILE "{name}.wav"' in text
    assert text.count("<TRACK") == 5 and text.count("<ITEM") == 5
    assert text.count("<") == text.count(">")  # every block closed


def test_six_stem_demucs_output_fills_guitar_and_keys(tmp_path):
    # htdemucs_6s writes guitar and piano too; they used to collapse onto Other
    # (one file kept, two dropped).
    stems_dir = tmp_path / "htdemucs_6s" / "song"
    stems_dir.mkdir(parents=True)
    for name in ("vocals", "drums", "bass", "guitar", "piano", "other"):
        (stems_dir / f"{name}.wav").write_bytes(b"\0")
    rpp = stems_dir / "song.RPP"
    rp.write_reaper_project(rpp, stems_dir, length_seconds=10.0)
    text = rpp.read_text()
    names = re.findall(r'^\s{4}NAME "([^"]+)"', text, flags=re.MULTILINE)
    assert names == ["Vocals", "Drums", "Bass", "Guitar", "Keys", "Other"]
    for name in ("guitar", "piano", "other"):
        assert f'FILE "{name}.wav"' in text
