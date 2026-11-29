"""Demo pipeline: source -> gray -> blur -> threshold -> largest blob."""
from dip.blocks import Delay, GaussianBlur, Grayscale, LargestContour, Threshold, make_source
from dip.core import Pipeline, register_pipeline


@register_pipeline("example")
def build(source: str | None = None) -> Pipeline:
    p = Pipeline("example", frequency_hz=30)
    p.add("cam", make_source(source))
    p.add("gray", Grayscale(), image="cam.image")
    p.add("blur", GaussianBlur(ksize=7, sigma=2.0), image="gray.image")
    p.add("mask", Threshold(thresh=150), image="blur.image")
    p.add("blob", LargestContour(), mask="mask.image", draw_on="cam.image")
    p.add("delay", Delay(), image="blob.image")   # set delay.ms to test the timing bar
    p.set_display("delay.image")
    return p
