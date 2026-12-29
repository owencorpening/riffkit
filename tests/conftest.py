from __future__ import annotations

import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


import pytest  # noqa: E402


@pytest.fixture(autouse=True)
def _no_real_reaper(monkeypatch):
    """Tests must never put lyrics in this computer's REAPER."""
    import riffkit_setup

    monkeypatch.setattr(riffkit_setup, "songs_folder", lambda: None)


@pytest.fixture(autouse=True)
def _own_settings_file(tmp_path_factory, monkeypatch):
    """Tests must never read this computer's Riffkit settings."""
    import my_part

    path = tmp_path_factory.mktemp("settings") / "config.yaml"
    monkeypatch.setattr(my_part, "settings_file", lambda: path)
    return path


@pytest.fixture(autouse=True)
def _no_network(monkeypatch):
    """Tests must never contact LRCLIB: any real HTTP request fails the test."""
    import lyrics_source

    def blocked(url, timeout=15.0):
        raise AssertionError(f"test tried to reach the network: {url}")

    monkeypatch.setattr(lyrics_source, "_http_get", blocked)


@pytest.fixture(autouse=True)
def _no_chords(monkeypatch):
    """Other tests' sounds aren't songs. tests/test_chords.py calls the real one."""
    import chords

    monkeypatch.setattr(chords, "make", lambda audio_file, stems_dir, again=False: [])


@pytest.fixture(autouse=True)
def _no_sections(monkeypatch):
    """As for the chords. tests/test_sections.py calls the real one."""
    import sections

    monkeypatch.setattr(sections, "make", lambda stems_dir, project_file, wanted=True: None)


@pytest.fixture(autouse=True)
def _no_musicbrainz(tmp_path_factory, monkeypatch):
    """Tests must never contact MusicBrainz, or use this computer's saved answers."""
    import musicbrainz_setlist

    def blocked(url, headers, timeout=30.0):
        raise AssertionError(f"test tried to reach the network: {url}")

    folder = tmp_path_factory.mktemp("musicbrainz")
    monkeypatch.setattr(musicbrainz_setlist, "_http_get", blocked)
    monkeypatch.setattr(musicbrainz_setlist, "cache_dir", lambda: folder)


@pytest.fixture(autouse=True)
def _no_beats(monkeypatch):
    """Finding beats starts a process of its own, which the guards below can't
    reach. tests/test_beats.py calls the real one, with a stand-in process."""
    import beats

    monkeypatch.setattr(beats, "make", lambda audio_file, stems_dir: None)


@pytest.fixture(autouse=True)
def _no_gpu_for_whisper(monkeypatch):
    """The same results on a computer with an NVIDIA GPU. tests/test_whisper_device.py
    makes one up."""
    import stem_device

    monkeypatch.setattr(stem_device, "_ctranslate2_sees_cuda", lambda: False)


# ---------------------------------------------------------------------------
# No model downloads. CI installs the real PyTorch, Demucs and faster-whisper
# (CPU builds), so a test that loads a real model would fetch hundreds of MB of
# weights. Every test here uses stand-ins instead; this guard fails any test
# that reaches for weights anyway. A test that truly needs them is marked
# needs_weights and runs only with RIFFKIT_TEST_WEIGHTS=1.

import os  # noqa: E402

# Read by huggingface_hub (faster-whisper's downloader) when it is imported.
os.environ.setdefault("HF_HUB_OFFLINE", "1")


def pytest_configure(config):
    config.addinivalue_line("markers", "needs_weights: loads real model weights; runs only with RIFFKIT_TEST_WEIGHTS=1")


def pytest_collection_modifyitems(config, items):
    if os.environ.get("RIFFKIT_TEST_WEIGHTS") == "1":
        return
    skip = pytest.mark.skip(reason="needs model weights; set RIFFKIT_TEST_WEIGHTS=1 to run")
    for item in items:
        if "needs_weights" in item.keywords:
            item.add_marker(skip)


@pytest.fixture(autouse=True)
def _no_model_downloads(request, monkeypatch):
    if "needs_weights" in request.keywords:
        return

    def blocked(*args, **kwargs):
        raise AssertionError(f"test tried to download: {args[0] if args else kwargs}")

    import urllib.request

    monkeypatch.setattr(urllib.request, "urlopen", blocked)
    monkeypatch.setattr(urllib.request, "urlretrieve", blocked)
    try:
        import torch.hub
    except ImportError:
        return
    monkeypatch.setattr(torch.hub, "download_url_to_file", blocked)
    monkeypatch.setattr(torch.hub, "load_state_dict_from_url", blocked)
