"""Reusable groups: functions that add a whole group of stages to a pipeline.

A group builder takes the pipeline (plus the refs it needs from earlier
groups and its own options), adds its stages inside ``with p.group(...)``, and
returns the refs that later groups use. ``prefix`` lets the same group appear
twice in one pipeline (e.g. one per camera: ``prefix="cam2_"``).

    refs = preprocessing(p, source)
    with p.group("detection"):
        p.add("mask", Threshold(), image=refs["gray"])
"""
from __future__ import annotations

from dip.blocks import GaussianBlur, Grayscale, make_source
from dip.core import Pipeline


def preprocessing(p: Pipeline, source: str | None = None, *, blur_ksize: int = 7,
                  blur_sigma: float = 2.0, prefix: str = "") -> dict[str, str]:
    """Camera -> grayscale -> Gaussian blur.

    Returns ``{"color": <camera image>, "gray": <blurred gray image>}``.
    """
    cam, gray, blur = f"{prefix}cam", f"{prefix}gray", f"{prefix}blur"
    with p.group(f"{prefix}preprocessing", "camera, grayscale, denoise"):
        p.add(cam, make_source(source))
        p.add(gray, Grayscale(), image=f"{cam}.image")
        p.add(blur, GaussianBlur(ksize=blur_ksize, sigma=blur_sigma), image=f"{gray}.image")
    return {"color": f"{cam}.image", "gray": f"{blur}.image"}
