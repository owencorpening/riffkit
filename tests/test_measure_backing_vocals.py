"""The sums in scripts/measure_backing_vocals.py, with a stand-in for the model."""
import importlib.util
import sys
from pathlib import Path

import pytest

np = pytest.importorskip("numpy")

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("measure_backing_vocals", ROOT / "scripts" / "measure_backing_vocals.py")
mbv = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mbv)


def _noise(seed, seconds):
    return np.random.default_rng(seed).normal(0, 1, int(seconds * mbv.SR))


def test_levels_and_panning_keep_what_was_asked():
    x = mbv.at(_noise(1, 1), -26)
    assert mbv.db(mbv.rms(x)) == pytest.approx(-26)
    for side in (-1, 0, .5, 1):
        assert mbv.db(mbv.rms(mbv.pan(x, side))) == pytest.approx(-26)
    left, right = mbv.pan(x, -1)
    assert mbv.rms(right) < 1e-9 < mbv.rms(left)
    assert mbv.db(0) == -np.inf


@pytest.mark.parametrize("seconds", (3, 11, 12, 27))
def test_windows_cover_all_of_it(seconds):
    total = seconds * mbv.SR
    seen = np.zeros(total, bool)
    for start in mbv.windows(total):
        assert start >= 0 and (start + mbv.WINDOW <= total or start == 0)
        seen[start:start + mbv.WINDOW] = True
    assert seen.all()


@pytest.mark.parametrize("seconds", (3, 20))
def test_split_reports_what_each_part_left_in_each_stem(seconds):
    parts = {"lead": mbv.pan(mbv.at(_noise(1, seconds), -20)), "backing": mbv.pan(mbv.at(_noise(2, seconds), -26))}

    def separate(mix, pieces):
        assert np.allclose(mix, pieces["lead"] + pieces["backing"])
        return {"lead": (pieces["lead"] * .1, pieces["lead"] * .9), "backing": (pieces["backing"] * .5, pieces["backing"] * .5)}

    shares = mbv.split(parts, separate)
    assert np.allclose(shares["lead"][0], parts["lead"] * .1)
    assert np.allclose(shares["lead"][1], parts["lead"] * .9)
    # 6 dB under in the mix, halved, against a tenth of the lead: 8 dB above.
    assert mbv.db(mbv.rms(shares["backing"][0]), mbv.rms(shares["lead"][0])) == pytest.approx(-6 - 6.02 + 20, abs=.01)


def test_a_file_that_is_not_the_one_measured_is_refused(tmp_path, monkeypatch):
    (tmp_path / "x").write_text("other")
    monkeypatch.setattr(mbv, "FILES", {"x": ("https://example.invalid/x", "0" * 64)})
    with pytest.raises(SystemExit, match="isn't the file"):
        mbv.fetch(tmp_path)


def test_memory_is_left_out_where_python_cannot_tell(monkeypatch):
    monkeypatch.setitem(sys.modules, "resource", None)  # as on Windows
    assert mbv.memory() == ""
