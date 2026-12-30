import math

import numpy as np
import pytest

from dip.core import (Block, BlockContext, Bool, Choice, Color, Float, Int, IntRange, ParamSet,
                      Pipeline, PipelineError, Point, Scalar)
from dip.core.measurements import flatten_channels


class Const(Block):
    outputs = ("image",)

    class Params(ParamSet):
        value = Int(7, min=0, max=255)

    def process(self, ctx):
        ctx.measure("pos", Point(1, 2))
        return np.full((4, 4), self.p.value, np.uint8)


class AddOne(Block):
    inputs = ("image",)

    def process(self, ctx, image):
        ctx.measure("mean", float(image.mean()))
        return image + 1


class Boom(Block):
    inputs = ("image",)

    def process(self, ctx, image):
        raise ValueError("boom")


class InPlace(Block):
    inputs = ("image",)

    def process(self, ctx, image):
        image[0, 0] = 0
        return image


class Merge(Block):
    inputs = ("a",)
    optional_inputs = ("b",)

    def process(self, ctx, a, b=None):
        return a if b is None else a + b


def ctx():
    return BlockContext(0, 0.0, 0.0)


# ------------------------------------------------------------------ params
def test_param_validation_and_snapping():
    class P(ParamSet):
        k = Int(5, min=1, max=9, step=2)
        f = Float(1.0, min=0, max=2)
        b = Bool(False)
        c = Choice("a", ["a", "b"])
        col = Color((0, 0, 255))
        r = IntRange((10, 20), min=0, max=100)

    p = P(k=4)
    assert p.k in (3, 5)            # snapped to odd
    assert P.params()["k"].validate(100) == 9
    assert P.params()["f"].validate(-5) == 0
    assert P.params()["b"].validate("true") is True
    with pytest.raises(ValueError):
        P.params()["c"].validate("z")
    assert P.params()["col"].validate([300, -1, 5.4]) == (255, 0, 5)
    assert P.params()["r"].validate([50, 5]) == (5, 50)
    with pytest.raises(AttributeError):
        p.k = 3
    assert p.defaults()["k"] == p.k


# ---------------------------------------------------------------- pipeline
def test_topological_order_and_run():
    p = Pipeline("t")
    p.add("b", AddOne(), image="a.image")     # added before its dependency
    p.add("a", Const())
    assert p.validate() == ["a", "b"]
    res = p.run_once(ctx())
    assert res.outputs["b"]["image"][0, 0] == 8
    assert set(res.block_ms) == {"a", "b"}
    assert all(ms >= 0 for ms in res.block_ms.values())
    assert p.display == ("b", "image")
    chans = flatten_channels(res.measurements)
    assert chans["a.pos.x"] == 1 and chans["b.mean"] == 7


def test_cycle_and_missing_input_detected():
    p = Pipeline("t")
    p.add("x", AddOne(), image="y.image")
    p.add("y", AddOne(), image="x.image")
    with pytest.raises(PipelineError, match="cycle"):
        p.validate()
    q = Pipeline("t")
    q.add("x", AddOne())
    with pytest.raises(PipelineError, match="not connected"):
        q.validate()
    r = Pipeline("t")
    r.add("a", Const())
    r.add("x", AddOne(), image="a.nope")
    with pytest.raises(PipelineError, match="no output"):
        r.validate()


def test_exception_isolation_and_skipping():
    p = Pipeline("t")
    p.add("a", Const())
    p.add("bad", Boom(), image="a.image")
    p.add("after", AddOne(), image="bad.image")
    p.add("ok", AddOne(), image="a.image")
    p.add("merge", Merge(), a="ok.image", b="bad.image")   # optional input from failed stage
    res = p.run_once(ctx())
    assert "bad" in res.errors and "boom" in res.errors["bad"]
    assert res.skipped == ["after"]
    assert res.outputs["ok"]["image"][0, 0] == 8
    assert res.outputs["merge"]["image"][0, 0] == 8


def test_outputs_are_readonly():
    p = Pipeline("t")
    p.add("a", Const())
    p.add("bad", InPlace(), image="a.image")
    res = p.run_once(ctx())
    assert "bad" in res.errors and "read-only" in res.errors["bad"]


def test_stage_numbering_follows_run_order():
    p = Pipeline("t")
    p.add("b", AddOne(), image="a.image")
    p.add("a", Const())
    p.add("c", AddOne(), image="b.image")
    p.validate()
    assert p.numbers == {"a": "1", "b": "2", "c": "3"}
    assert p.label("b") == "[2] b"
    assert p.number("c") == "3"


# ------------------------------------------------------------------ groups
def grouped():
    p = Pipeline("g")
    with p.group("act"):                   # declared first, so it runs first...
        p.add("src", Const())
    with p.group("pre"):
        p.add("b", AddOne(), image="a.image")    # added before its dependency
        p.add("a", AddOne(), image="src.image")
    with p.group("post", "final step"):
        p.add("c", AddOne(), image="b.image")
    return p


def test_groups_numbering_and_order():
    p = grouped()
    assert p.validate() == ["src", "a", "b", "c"]
    assert p.numbers == {"src": "1.1", "a": "2.1", "b": "2.2", "c": "3.1"}
    assert p.label("b") == "[2.2] b"
    assert p.group_label("post") == "[3] post" and p.groups["post"].description == "final step"
    assert p.groups["pre"].stages == ["a", "b"]
    assert p.group_of == {"src": "act", "a": "pre", "b": "pre", "c": "post"}


def test_group_reentry_appends():
    p = grouped()
    with p.group("pre"):
        p.add("d", AddOne(), image="a.image")
    p.validate()
    assert p.groups["pre"].stages == ["a", "b", "d"] and p.number("d") == "2.3"
    assert list(p.groups) == ["act", "pre", "post"]


def test_group_errors():
    p = grouped()
    with p.group("pre"):
        p.add("late", AddOne(), image="c.image")       # uses a later group's output
    with pytest.raises(PipelineError, match="later group"):
        p.validate()

    p = grouped()
    p.add("loose", AddOne(), image="c.image")
    with pytest.raises(PipelineError, match="not in a group"):
        p.validate()

    p = grouped()
    with pytest.raises(PipelineError, match="nested"):
        with p.group("x"):
            with p.group("y"):
                pass
    for bad in ("pipeline", "a", "1x"):                  # reserved, a stage name, not an identifier
        with pytest.raises(PipelineError):
            with grouped().group(bad):
                pass
    with pytest.raises(PipelineError, match="group name"):
        p = grouped()
        p.add("pre", Const())


def test_reusable_group_builder_twice():
    from dip.groups import preprocessing
    p = Pipeline("two_cams")
    left = preprocessing(p, "synthetic", prefix="l_")
    right = preprocessing(p, "synthetic", prefix="r_")
    with p.group("fuse"):
        p.add("both", Merge(), a=left["gray"], b=right["gray"])
    p.validate()
    assert list(p.groups) == ["l_preprocessing", "r_preprocessing", "fuse"]
    assert p.label("r_blur") == "[2.3] r_blur" and p.label("both") == "[3.1] both"


def test_ungrouped_pipeline_keeps_flat_numbers():
    p = Pipeline("t")
    p.add("a", Const())
    p.add("b", AddOne(), image="a.image")
    p.validate()
    assert p.groups == {} and p.numbers == {"a": "1", "b": "2"}


def test_label_text_for_every_measurement():
    from dip.core import BBox, Circle, Circles, Contour, Line, Mask, Points, Text
    cnt = np.array([[0, 0], [10, 0], [10, 10], [0, 10]], np.int32).reshape(-1, 1, 2)
    cases = [
        (Scalar(132.44), "132.4"),
        (Point(1.25, 2), "(1.2, 2.0)"),
        (BBox(10, 20, 120, 80), "120×80 @ (10, 20)"),
        (Circle(5, 6, 3), "r=3.0 @ (5.0, 6.0)"),
        (Line(0, 0, 3, 4), "len 5.0, 53.1°"),
        (Contour(cnt), "area 100"),
        (Points(np.zeros((7, 2))), "n=7"),
        (Circles(np.zeros((7, 3))), "n=7"),
        (Text("hello"), "hello"),
        (Mask(np.array([[0, 255], [0, 0]], np.uint8)), "coverage 25.0%"),
    ]
    for m, expected in cases:
        assert m.label_text() == expected, type(m).__name__


def test_measure_rejects_dots():
    c = ctx()
    c._sink = {}
    with pytest.raises(ValueError):
        c.measure("a.b", 1)
    c.measure("v", 3)
    assert isinstance(c._sink["v"], Scalar)
