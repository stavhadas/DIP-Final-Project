import csv
import math

import numpy as np
import pytest
import yaml

from dip.blocks import GaussianBlur, Grayscale, LargestContour, SyntheticSource, Threshold
from dip.config import ConfigStore
from dip.core import FrameSnapshot, Pipeline
from dip.core.runner import PipelineRunner
from dip.recording import Recorder


def make_pipeline():
    p = Pipeline("t", frequency_hz=200)
    p.add("cam", SyntheticSource(width=160, height=120, radius=10, noise=0))
    p.add("gray", Grayscale(), image="cam.image")
    p.add("blur", GaussianBlur(), image="gray.image")
    p.add("mask", Threshold(thresh=100), image="blur.image")
    p.add("blob", LargestContour(min_area=10), mask="mask.image", draw_on="cam.image")
    return p


# ----------------------------------------------------------------- config
def test_config_roundtrip_and_pending(tmp_path):
    p = make_pipeline()
    store = ConfigStore(p)
    assert "pipeline" in store.sections() and "gray" not in store.sections()
    assert not store.is_dirty()
    v = store.set("blur", "sigma", 99)           # clamped
    assert v == 20.0
    assert p.nodes["blur"].block.p.sigma == 1.0  # not applied yet
    assert store.get("blur", "sigma") == 20.0
    assert store.is_dirty()
    assert store.apply_pending()
    assert p.nodes["blur"].block.p.sigma == 20.0

    path = store.save(tmp_path / "cfg.yaml")
    assert not store.is_dirty()
    data = yaml.safe_load(path.read_text())
    assert data["blur"]["sigma"] == 20.0

    store.set("blur", "sigma", 3.0)
    store.set("mask", "thresh", 10)
    store.apply_pending()
    warnings = store.revert()
    store.apply_pending()
    assert warnings == []
    assert p.nodes["blur"].block.p.sigma == 20.0
    assert p.nodes["mask"].block.p.thresh == 100   # back to the saved value


def test_config_load_warnings_and_defaults(tmp_path):
    p = make_pipeline()
    store = ConfigStore(p)
    f = tmp_path / "c.yaml"
    f.write_text(yaml.safe_dump({"blur": {"sigma": 2.5, "bogus": 1},
                                 "nope": {"x": 1}, "mask": {"method": "zzz"}}))
    store.set("mask", "thresh", 5)
    warnings = store.load(f)
    store.apply_pending()
    assert len(warnings) == 3
    assert p.nodes["blur"].block.p.sigma == 2.5
    assert p.nodes["mask"].block.p.thresh == 100   # missing -> default (code default)


# --------------------------------------------------------------- recorder
def snap(fid, t, channels):
    return FrameSnapshot(fid, t, [], {}, {}, channels, {}, {}, [], None)


def test_recorder_nan_trim_and_csv(tmp_path):
    r = Recorder(buffer_seconds=1.0)
    r.select("a.x")
    r.on_frame(snap(0, 0.0, {"a.x": 1.0}))
    r.on_frame(snap(1, 0.5, {}))                  # missing -> NaN
    r.on_frame(snap(2, 1.4, {"a.x": 3.0, "b": 2}))
    t, v = r.series("a.x")
    assert list(t) == [0.5, 1.4]                  # t=0 trimmed (older than 1s)
    assert math.isnan(v[0]) and v[1] == 3.0
    assert r.available_channels() == ["a.x", "b"]
    out = r.export_csv(tmp_path / "s.csv")
    rows = list(csv.reader(out.open()))
    assert rows[0] == ["t", "frame_id", "a.x"]
    assert rows[1][2] == "" and rows[2][2] == "3.0"


# ----------------------------------------------------------------- runner
def test_runner_headless_tracks_ball():
    p = make_pipeline()
    runner = PipelineRunner(p)
    runner.recorder.select("blob.centroid.x")
    runner.recorder.select("cam.truth.x")
    last = runner.run_frames(30)
    assert last.frame_id == 29
    assert not last.errors
    assert last.channels["blob.found"] == 1
    assert abs(last.channels["blob.centroid.x"] - last.channels["cam.truth.x"]) < 2
    tm = last.timing
    assert set(tm["blocks"]) == set(p.order)
    assert tm["period_ms"] == pytest.approx(5.0)
    assert tm["fps"] > 0
    assert "gray.time_ms" in last.channels and "pipeline.loop_ms" in last.channels
    t, v = runner.recorder.series("blob.centroid.x")
    assert len(v) == 30


def test_group_timing_and_overrun_groups():
    import time as _time

    from dip.core import Block

    class Spiky(Block):
        inputs = ("image",)

        def process(self, ctx, image):
            if ctx.frame_id % 5 == 4:
                end = _time.perf_counter() + 0.030
                while _time.perf_counter() < end:
                    pass
            return image

    p = Pipeline("t", frequency_hz=100)
    with p.group("pre"):
        p.add("cam", SyntheticSource(width=64, height=48, noise=0))
        p.add("gray", Grayscale(), image="cam.image")
    with p.group("detect"):
        p.add("spiky", Spiky(), image="gray.image")
    runner = PipelineRunner(p)
    last = runner.run_frames(40)

    assert last.groups == {"pre": ["cam", "gray"], "detect": ["spiky"]}
    assert last.group_label("detect") == "[2] detect" and last.label("spiky") == "[2.1] spiky"
    assert last.channels["pre.time_ms"] == pytest.approx(
        last.block_ms["cam"] + last.block_ms["gray"])
    assert set(last.timing["groups"]) == {"pre", "detect"}

    rep = runner.overrun_report()
    assert rep["count"] >= 6
    assert rep["group_verdict"]["key"] == "detect"
    assert rep["group_rows"][0]["key"] == "detect" and rep["group_rows"][0]["pct_excess"] > 60
    assert rep["verdict"]["key"] == "spiky" and rep["verdict"]["group_label"] == "[2] detect"
    assert rep["recent"][0]["suspect"] == "[2.1] spiky (in [2] detect)"
    assert rep["recent"][0]["group_suspect"] == "[2] detect"
    assert rep["timing_overrun"]["groups"]["detect"]["avg"] > 25


def test_overrun_diagnostics_find_the_spiking_block(tmp_path):
    import time as _time

    from dip.core import Block

    class Spiky(Block):
        """Normally ~0 ms, but every 5th frame takes 3x the period."""
        inputs = ("image",)

        def process(self, ctx, image):
            if ctx.frame_id % 5 == 4:
                end = _time.perf_counter() + 0.030
                while _time.perf_counter() < end:
                    pass
            return image

    p = Pipeline("t", frequency_hz=100)                # 10 ms period
    p.add("cam", SyntheticSource(width=64, height=48, noise=0))
    p.add("gray", Grayscale(), image="cam.image")
    p.add("spiky", Spiky(), image="gray.image")
    runner = PipelineRunner(p)
    runner.run_frames(40)

    rep = runner.overrun_report()
    assert rep["count"] >= 6 and runner.overruns == rep["count"]
    assert rep["verdict"]["key"] == "spiky" and rep["verdict"]["is_block"]
    top = rep["rows"][0]
    # the rest of the extra time is OS jitter (late start / other), so leave some room
    assert top["key"] == "spiky" and top["delta"] > 20 and top["pct_excess"] > 60
    assert top["top_suspect"] >= rep["count"] - 1
    assert rep["recent"][0]["suspect"] == "[3] spiky"
    tm = rep["timing_overrun"]                          # TimingBar-compatible structure
    assert set(tm["blocks"]) == {"cam", "gray", "spiky"}
    assert tm["period_ms"] == pytest.approx(10.0) and tm["blocks"]["spiky"]["avg"] > 25
    assert rep["timing_normal"]["blocks"]["spiky"]["avg"] < 5

    out = runner.overrun_log.export_csv(tmp_path / "o.csv", p.order)
    rows = list(csv.reader(out.open()))
    assert rows[0][-3:] == ["cam_ms", "gray_ms", "spiky_ms"] and len(rows) == rep["count"] + 1

    runner.clear_overruns()
    rep = runner.overrun_report()
    assert rep["count"] == 0 and runner.overruns == 0 and rep["verdict"] is None


def test_runner_thread_pause_step_and_live_config():
    import time
    p = make_pipeline()
    runner = PipelineRunner(p)
    runner.start()
    try:
        deadline = time.time() + 5
        while (runner.latest() is None or runner.latest().frame_id < 5) and time.time() < deadline:
            time.sleep(0.01)
        assert runner.latest().frame_id >= 5
        runner.pause()
        time.sleep(0.05)
        fid = runner.latest().frame_id
        time.sleep(0.05)
        assert runner.latest().frame_id == fid
        runner.store.set("mask", "thresh", 254)
        runner.step()
        deadline = time.time() + 2
        while runner.latest().frame_id == fid and time.time() < deadline:
            time.sleep(0.01)
        assert runner.latest().frame_id == fid + 1
        assert p.nodes["mask"].block.p.thresh == 254
        assert runner.latest().channels["blob.found"] == 0
    finally:
        runner.stop()
    assert not runner.running
