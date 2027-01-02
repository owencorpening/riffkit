"""The made-up drum mixes and the sums in scripts/measure_drum_split.py; no model."""
import importlib.util
from pathlib import Path

import pytest

np = pytest.importorskip("numpy")

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("measure_drum_split", ROOT / "scripts" / "measure_drum_split.py")
mds = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mds)


def _hits():
    """A short burst of noise for each drum, twice."""
    rng = np.random.default_rng(1)
    return {drum: [rng.normal(0, .1, (2, 2000)) for _ in range(2)] for drum in next(iter(mds.KITS.values()))["hits"]}


@pytest.mark.parametrize("name", mds.BEATS)
def test_a_beat_is_whole_bars_of_drums_the_kits_have(name):
    for drum, bars in mds.BEATS[name].items():
        assert {len(bar) for bar in bars} == {16} and set("".join(bars)) <= set("x.")
        assert all(kit["hits"][drum] for kit in mds.KITS.values())
    parts = mds.play(mds.BEATS[name], _hits())
    assert set(parts) == set(mds.STEMS)
    assert all(x.shape == (2, mds.LENGTH) and x.any() for x in parts.values())
    assert np.abs(sum(parts.values())).max() == pytest.approx(.9)


def test_each_hit_lands_on_its_step_in_its_own_part():
    parts = mds.play(mds.BEATS[mds.EASIEST], _hits())
    step = round(mds.SIXTEENTH * mds.SR)
    for stem, first in (("kick", 0), ("snare", 4)):
        heard = np.flatnonzero(parts[stem].any(0))[0]
        assert first * step <= heard <= first * step + .008 * mds.SR + 1


def test_sdr():
    x = np.random.default_rng(1).normal(0, 1, (2, 1000))
    assert mds.sdr(x, x * .9) == pytest.approx(20)  # a tenth missing
    assert mds.sdr(x, x * 0) == pytest.approx(0)  # silence: all of it missing
    assert mds.sdr(x, x) > 60


def test_a_file_that_is_not_the_one_measured_is_refused(tmp_path):
    (tmp_path / "x").write_text("other")
    with pytest.raises(SystemExit, match="isn't what this was measured with"):
        mds.fetch_model(tmp_path, {"x": ("https://example.invalid/x", "0" * 64)})
