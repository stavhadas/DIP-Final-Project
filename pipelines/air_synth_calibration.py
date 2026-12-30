"""Finds the skin color of each hand in this light and saves it for the air_synth
pipeline. Docs: docs/002 - Algo Pipeline/architecture_overview.md#calibration."""
from dip.blocks import PalmSamples, SkinFit
from dip.core import Pipeline, register_pipeline

from .air_synth import add_preprocessing


@register_pipeline("air_synth_calibration")
def build(source: str | None = None) -> Pipeline:
    p = Pipeline("air_synth_calibration", frequency_hz=30)
    p.start_mode = "prod"                       # opens as a simple picture with a START button
    add_preprocessing(p, source)                # the same colors as the real pipeline sees
    with p.group("calibration", "skin color range of each hand"):
        p.add("palm_samples", PalmSamples(), image="steady.image")
        p.add("skin_fit", SkinFit(), image="steady.image", left="palm_samples.left",
              right="palm_samples.right", circles="palm_samples.circles")
    p.set_display("skin_fit.image")
    return p
