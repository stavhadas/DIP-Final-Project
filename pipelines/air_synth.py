"""Air Synth pipeline. Stages: docs/002 - Algo Pipeline/architecture_overview.md.

Only [1] preprocessing exists so far. Each later stage adds its own group here.
"""
from dip.blocks import MedianBlur, TemporalDenoise, make_source
from dip.core import Pipeline, register_pipeline


@register_pipeline("air_synth")
def build(source: str | None = None) -> Pipeline:
    p = Pipeline("air_synth", frequency_hz=30)
    with p.group("preprocessing", "clean, mirrored color image"):
        p.add("cam", make_source(source))
        p.add("median", MedianBlur(ksize=3), image="cam.image")
        p.add("steady", TemporalDenoise(), image="median.image")
    p.set_display("steady.image")
    return p
