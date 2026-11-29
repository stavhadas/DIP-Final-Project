"""Demo pipeline in three groups: preprocessing -> detection -> output."""
from dip.blocks import Delay, LargestContour, Threshold
from dip.core import Pipeline, register_pipeline
from dip.groups import preprocessing


@register_pipeline("example")
def build(source: str | None = None) -> Pipeline:
    p = Pipeline("example", frequency_hz=30)
    refs = preprocessing(p, source)                       # [1] cam, gray, blur
    with p.group("detection", "threshold and find the largest blob"):
        p.add("mask", Threshold(thresh=150), image=refs["gray"])
        p.add("blob", LargestContour(), mask="mask.image", draw_on=refs["color"])
    with p.group("output"):
        p.add("delay", Delay(), image="blob.image")       # set delay.ms to test the timing bar
    p.set_display("delay.image")
    return p
