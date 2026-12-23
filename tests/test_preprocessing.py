"""Air Synth stage [1]: median and steady blocks, on drawn images only."""
import numpy as np
import pytest

from dip.blocks import MedianBlur, TemporalDenoise
from dip.config import ConfigStore
from dip.core.block import BlockContext
from dip.core.registry import PIPELINES, discover
from dip.core.runner import PipelineRunner

GLOVE, WALL = (200, 120, 30), (150, 170, 180)       # BGR


def run(block, image):
    """One frame. The input is read-only, as in a pipeline. Returns (result, measurements)."""
    ctx = BlockContext(0, 0.0, 1 / 30)
    ctx._sink = {}
    image = image.copy()
    image.setflags(write=False)
    return block.process(ctx, image=image), ctx._sink


def wall(h=120, w=160):
    return np.full((h, w, 3), WALL, np.uint8)


def noisy(image, rng, sigma=5):
    return np.clip(image + rng.normal(0, sigma, image.shape), 0, 255).astype(np.uint8)


def test_median_removes_bad_pixels_and_keeps_finger_gap():
    clean = wall()
    clean[20:100, 40:60] = GLOVE
    clean[20:100, 64:84] = GLOVE                    # 4 px gap between two "fingers"
    bad = clean.copy()
    bad[10:110:10, 10:150:10] = 255                 # isolated white pixels
    out, _ = run(MedianBlur(), bad)
    assert np.array_equal(out[30:90], clean[30:90])
    off, _ = run(MedianBlur(ksize=1), bad)
    assert np.array_equal(off, bad)


def test_steady_reduces_flicker_of_still_scene():
    rng = np.random.default_rng(0)
    frames = [noisy(wall(), rng) for _ in range(30)]
    block = TemporalDenoise()
    results = [run(block, f) for f in frames]
    before = np.std(np.stack(frames[10:]).astype(float), axis=0).mean()
    after = np.std(np.stack([r["image"] for r, _ in results[10:]]).astype(float), axis=0).mean()
    assert after < before / 2
    assert results[-1][1]["motion_fraction"].value < 0.01


def test_steady_leaves_no_trail_behind_moving_square():
    block = TemporalDenoise()
    for x in range(10, 100, 10):
        frame = wall()
        frame[40:80, x:x + 30] = GLOVE
        out, meas = run(block, frame)
        assert np.abs(out["image"].astype(int) - frame).max() <= 1
    assert out["motion"][60, x - 5] == 255          # just uncovered
    assert out["motion"][10, 10] == 0
    assert 0 < meas["motion_fraction"].value < 0.5


def test_steady_alpha_one_is_off():
    rng = np.random.default_rng(0)
    block = TemporalDenoise(alpha=1.0)
    for _ in range(3):
        frame = noisy(wall(), rng)
        out, _ = run(block, frame)
        assert np.array_equal(out["image"], frame)


@pytest.mark.parametrize("second", [wall(60, 80), np.full((120, 160), 90, np.uint8)],
                         ids=["size", "gray"])
def test_steady_restarts_on_new_shape(second):
    block = TemporalDenoise()
    run(block, wall())
    for _ in range(2):
        out, _ = run(block, second)
        assert np.array_equal(out["image"], second)
        assert out["motion"].shape == second.shape[:2]


def test_steady_reset_and_outputs_are_independent():
    block = TemporalDenoise()
    first, _ = run(block, wall())
    kept = first["image"].copy()
    run(block, wall() + 10)                         # small change: averaged, not motion
    assert np.array_equal(first["image"], kept)     # old output isn't the live state
    block.reset()
    out, _ = run(block, wall() + 10)
    assert np.array_equal(out["image"], wall() + 10)


def test_air_synth_pipeline_runs():
    discover("pipelines")
    p = PIPELINES["air_synth"]("synthetic")
    p.validate()
    assert [p.label(n) for n in ("cam", "median", "steady")] == \
        ["[1.1] cam", "[1.2] median", "[1.3] steady"]
    runner = PipelineRunner(p, ConfigStore(p))
    runner.run_frames(5)
    snap = runner.latest()
    assert not snap.errors
    assert "steady.motion_fraction" in snap.channels
