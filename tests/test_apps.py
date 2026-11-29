import threading
import time

import numpy as np
import pytest

from dip.blocks import Grayscale, LargestContour, SyntheticSource, Threshold
from dip.config import ConfigStore
from dip.core import App, Int, ParamSet, Pipeline, PipelineError
from dip.core.app_runner import AppRunner
from dip.core.runner import PipelineRunner


def make_pipeline(hz=100):
    p = Pipeline("t", frequency_hz=hz)
    p.add("cam", SyntheticSource(width=160, height=120, radius=10, noise=0))
    p.add("gray", Grayscale(), image="cam.image")
    p.add("mask", Threshold(thresh=100), image="gray.image")
    p.add("blob", LargestContour(min_area=10), mask="mask.image")
    return p


class Recorder(App):
    """Remembers what it received."""
    inputs = {"frame": "cam.image", "pos": "blob.centroid", "found": "blob.found"}
    optional_inputs = {"nope": "blob.not_published"}

    class Params(ParamSet):
        gain = Int(1, min=0, max=10)

    def setup(self):
        self.seen = []
        self.events = []

    def update(self, ctx, frame, pos, found, nope=None):
        self.seen.append((ctx.frame_id, type(frame).__name__, type(pos).__name__, found, nope))
        self.events += ctx.events
        return np.full((4, 4, 3), self.p.gain, np.uint8)


def run(app, frames=20, hz=100, before_stop=None):
    pipe = make_pipeline(hz)
    store = ConfigStore(pipe, app)
    runner = PipelineRunner(pipe, store)
    ar = AppRunner(app, runner)
    ar.start()
    runner.run_frames(frames)
    time.sleep(0.15)                       # let the app catch the last result
    if before_stop:
        before_stop(runner, ar, store)
    ar.stop()
    return runner, ar, store


def test_app_receives_outputs_and_measurements():
    app = Recorder()
    runner, ar, _ = run(app)
    assert app.seen, "the app never updated"
    fid, frame_t, pos_t, found, nope = app.seen[-1]
    assert frame_t == "ndarray" and pos_t == "Point"
    assert found == 1 and isinstance(found, float)        # Scalar -> plain number
    assert nope is None                                     # optional + missing -> None
    a = ar.latest()
    assert a.image.shape == (4, 4, 3) and not a.error and a.waiting_for == ()
    assert a.frame_id == runner.latest().frame_id
    assert a.latency_ms >= 0


def test_slow_app_does_not_slow_the_pipeline():
    class Slow(App):
        inputs = {"frame": "cam.image"}

        def setup(self):
            self.n = 0

        def update(self, ctx, frame):
            self.n += 1
            time.sleep(0.1)
            return None

    app = Slow()
    t0 = time.perf_counter()
    runner, ar, _ = run(app, frames=60, hz=100)            # 0.6 s of pipeline at 100 Hz
    took = time.perf_counter() - t0
    assert runner.latest().timing["fps"] > 70              # unaffected by the 10 fps app
    assert took < 1.5
    assert 2 <= app.n <= 10                                # it skipped results, no queue


def test_missing_required_input_waits_and_errors_are_isolated():
    class Waits(App):
        inputs = {"x": "blob.not_published"}

        def update(self, ctx, x):
            raise AssertionError("must not be called")

    _, ar, _ = run(Waits(), frames=10)
    a = ar.latest()
    assert a.waiting_for == ("blob.not_published",) and not a.error

    class Crashes(App):
        inputs = {"frame": "cam.image"}

        def update(self, ctx, frame):
            if ctx.tick % 2 == 0:
                raise ValueError("boom")
            return frame

    runner, ar, _ = run(Crashes(), frames=20)
    assert runner.latest().frame_id == 19 and not runner.latest().errors
    assert ar.running is False and ar.fatal_error is None
    assert ar.latest().tick >= 2                           # kept running after the errors


def test_validation_names_missing_stages():
    class Bad(App):
        inputs = {"hand": "hands.left"}

    with pytest.raises(PipelineError, match="hands.left"):
        Bad().validate(make_pipeline())


def test_events_and_app_params_in_config(tmp_path):
    app = Recorder()

    def poke(runner, ar, store):
        ar.post_event({"type": "key", "down": True, "text": "r"})
        store.set("app", "gain", 7)
        runner.run_frames(5)
        time.sleep(0.15)

    _, ar, store = run(app, before_stop=poke)
    assert {"type": "key", "down": True, "text": "r"} in app.events
    assert int(ar.latest().image[0, 0, 0]) == 7            # applied on the app thread
    assert "app" in store.sections()
    path = store.save(tmp_path / "c.yaml")
    other = Recorder()
    store2 = ConfigStore(make_pipeline(), other)
    assert store2.load(path) == []
    store2.apply_pending()
    assert other.p.gain == 7


def test_resolve_run_selection(monkeypatch):
    import main
    from dip.core.registry import APPS, PIPELINES

    class A(App):
        pipeline = "example"

    monkeypatch.setitem(APPS, "a", A)
    monkeypatch.setitem(PIPELINES, "example", make_pipeline)
    monkeypatch.setitem(PIPELINES, "other", make_pipeline)
    assert main.resolve_run(None, None, "a") == ("example", "a")          # default app
    assert main.resolve_run(None, None, None) == ("example", None)        # no default
    assert main.resolve_run(None, "other", "a") == ("other", None)       # pipeline alone
    assert main.resolve_run("none", None, "a") == ("example", None)
    assert main.resolve_run("a", "other", None) == ("other", "a")        # override
    with pytest.raises(ValueError, match="unknown app"):
        main.resolve_run("zzz", None, None)
