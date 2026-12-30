"""Air Synth pipeline. Stages: docs/002 - Algo Pipeline/architecture_overview.md.

Built so far: [1] preprocessing, and [2.1]-[2.5] of hand_detection. Each later
stage adds its own group here.
"""
from dip.blocks import (CleanMask, HandCheck, HandRoles, HandSkin, MedianBlur, PalmCandidates,
                        TemporalDenoise, make_source)
from dip.core import Pipeline, register_pipeline


def add_preprocessing(p: Pipeline, source: str | None) -> None:
    """Group [1], shared with the calibration pipeline."""
    with p.group("preprocessing", "clean, mirrored color image"):
        p.add("cam", make_source(source))
        p.add("median", MedianBlur(ksize=3), image="cam.image")
        p.add("steady", TemporalDenoise(), image="median.image")


@register_pipeline("air_synth")
def build(source: str | None = None) -> Pipeline:
    p = Pipeline("air_synth", frequency_hz=30)
    add_preprocessing(p, source)
    with p.group("hand_detection", "where each hand is"):
        # skin is hue 140-179 and 0-15, on both sides of red. Cool light turns it pink: palms were
        # measured down to 142. The calibration pipeline replaces these defaults, for each hand
        p.add("skin", HandSkin(), image="steady.image")
        p.add("clean", CleanMask(), mask="skin.image")
        p.add("candidates", PalmCandidates(), mask="clean.image", draw_on="steady.image")
        p.add("hand_check", HandCheck(), image="steady.image", candidates="candidates.candidates")
        p.add("roles", HandRoles(), image="steady.image", hands="hand_check.hands")
    p.set_display("roles.image")
    return p
