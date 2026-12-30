"""Basic image-processing blocks."""
from __future__ import annotations

import time

import cv2
import numpy as np

from dip.core import Block, Bool, Choice, Float, Int, IntRange, ParamSet, register_block


def to_gray(img: np.ndarray) -> np.ndarray:
    if img.ndim == 2:
        return img
    if img.shape[2] == 4:
        return cv2.cvtColor(img, cv2.COLOR_BGRA2GRAY)
    return cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)


@register_block
class Grayscale(Block):
    inputs = ("image",)

    def process(self, ctx, image):
        return to_gray(image)


@register_block
class GaussianBlur(Block):
    inputs = ("image",)

    class Params(ParamSet):
        ksize = Int(5, min=1, max=51, step=2, description="Kernel size (odd)")
        sigma = Float(1.0, min=0, max=20, step=0.1, description="0 = derived from ksize")

    def process(self, ctx, image):
        k = self.p.ksize
        return cv2.GaussianBlur(image, (k, k), self.p.sigma)


@register_block
class MedianBlur(Block):
    """Removes isolated wrong pixels and keeps edges sharp."""
    inputs = ("image",)

    class Params(ParamSet):
        ksize = Int(3, min=1, max=15, step=2, description="Window size (odd, 1 = off)")

    def process(self, ctx, image):
        return image if self.p.ksize == 1 else cv2.medianBlur(image, self.p.ksize)


@register_block
class Threshold(Block):
    inputs = ("image",)

    class Params(ParamSet):
        method = Choice("binary", ["binary", "otsu", "adaptive_mean", "adaptive_gaussian"])
        thresh = Int(128, min=0, max=255, description="Threshold (binary)")
        block_size = Int(31, min=3, max=255, step=2, description="Window (adaptive)")
        c = Float(5.0, min=-50, max=50, step=1, decimals=1, description="Offset (adaptive)")
        invert = Bool(False)

    def process(self, ctx, image):
        gray = to_gray(image)
        p = self.p
        kind = cv2.THRESH_BINARY_INV if p.invert else cv2.THRESH_BINARY
        if p.method == "binary":
            t, out = cv2.threshold(gray, p.thresh, 255, kind)
        elif p.method == "otsu":
            t, out = cv2.threshold(gray, 0, 255, kind | cv2.THRESH_OTSU)
        else:
            mode = (cv2.ADAPTIVE_THRESH_MEAN_C if p.method == "adaptive_mean"
                    else cv2.ADAPTIVE_THRESH_GAUSSIAN_C)
            out = cv2.adaptiveThreshold(gray, 255, mode, kind, p.block_size, p.c)
            t = float("nan")
        ctx.measure("threshold", t)
        return out


@register_block
class ColorMask(Block):
    """HSV range mask (OpenCV hue is 0..179). Hue wraps around if lo > hi is
    needed for red: set ``hue_wrap``."""
    inputs = ("image",)
    outputs = ("image", "hsv")

    class Params(ParamSet):
        hue = IntRange((0, 179), min=0, max=179)
        sat = IntRange((80, 255), min=0, max=255)
        val = IntRange((60, 255), min=0, max=255)
        hue_wrap = Bool(False, description="Select hues OUTSIDE the hue range (for red)")

    def process(self, ctx, image):
        hsv = cv2.cvtColor(image, cv2.COLOR_BGR2HSV)
        p = self.p
        lo = np.array([p.hue[0], p.sat[0], p.val[0]], np.uint8)
        hi = np.array([p.hue[1], p.sat[1], p.val[1]], np.uint8)
        if p.hue_wrap:
            m1 = cv2.inRange(hsv, np.array([0, lo[1], lo[2]], np.uint8),
                             np.array([lo[0], hi[1], hi[2]], np.uint8))
            m2 = cv2.inRange(hsv, np.array([hi[0], lo[1], lo[2]], np.uint8),
                             np.array([179, hi[1], hi[2]], np.uint8))
            mask = cv2.bitwise_or(m1, m2)
        else:
            mask = cv2.inRange(hsv, lo, hi)
        ctx.measure("coverage", float(np.count_nonzero(mask)) / mask.size)
        return {"image": mask, "hsv": hsv}


@register_block
class Morphology(Block):
    inputs = ("image",)

    class Params(ParamSet):
        op = Choice("open", ["open", "close", "erode", "dilate", "gradient", "tophat", "blackhat"])
        shape = Choice("ellipse", ["ellipse", "rect", "cross"])
        ksize = Int(5, min=1, max=51, step=2)
        iterations = Int(1, min=1, max=20)

    _OPS = {"open": cv2.MORPH_OPEN, "close": cv2.MORPH_CLOSE, "erode": cv2.MORPH_ERODE,
            "dilate": cv2.MORPH_DILATE, "gradient": cv2.MORPH_GRADIENT,
            "tophat": cv2.MORPH_TOPHAT, "blackhat": cv2.MORPH_BLACKHAT}
    _SHAPES = {"ellipse": cv2.MORPH_ELLIPSE, "rect": cv2.MORPH_RECT, "cross": cv2.MORPH_CROSS}

    def process(self, ctx, image):
        p = self.p
        kernel = cv2.getStructuringElement(self._SHAPES[p.shape], (p.ksize, p.ksize))
        return cv2.morphologyEx(image, self._OPS[p.op], kernel, iterations=p.iterations)


@register_block
class CleanMask(Block):
    """Makes a mask solid: opening removes specks, closing fills small holes,
    then connected regions smaller than ``min_area`` are deleted."""
    inputs = ("mask",)

    class Params(ParamSet):
        open_ksize = Int(3, min=1, max=31, step=2, description="Removes specks (odd, 1 = off)")
        close_ksize = Int(3, min=1, max=31, step=2, description="Fills holes (odd, 1 = off)")
        min_area = Int(300, min=0, max=100000, step=50,
                       description="Smaller regions are deleted (pixels)")

    def process(self, ctx, mask):
        p = self.p
        for op, k in ((cv2.MORPH_OPEN, p.open_ksize), (cv2.MORPH_CLOSE, p.close_ksize)):
            if k > 1:
                mask = cv2.morphologyEx(mask, op, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k)))
        _, labels, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
        keep = stats[:, cv2.CC_STAT_AREA] >= p.min_area
        keep[0] = False                                 # label 0 is the background
        ctx.measure("regions", int(np.count_nonzero(keep)))
        return np.where(keep, 255, 0).astype(np.uint8)[labels]


@register_block
class Resize(Block):
    inputs = ("image",)

    class Params(ParamSet):
        scale = Float(0.5, min=0.05, max=4, step=0.05, decimals=2)
        interpolation = Choice("area", ["area", "linear", "nearest", "cubic"])

    _INTERP = {"area": cv2.INTER_AREA, "linear": cv2.INTER_LINEAR,
               "nearest": cv2.INTER_NEAREST, "cubic": cv2.INTER_CUBIC}

    def process(self, ctx, image):
        s = self.p.scale
        return cv2.resize(image, None, fx=s, fy=s, interpolation=self._INTERP[self.p.interpolation])


@register_block
class Delay(Block):
    """Pass-through that busy-waits ``ms`` - for testing the timing bar."""
    inputs = ("image",)

    class Params(ParamSet):
        ms = Float(0.0, min=0, max=500, step=1, decimals=1)

    def process(self, ctx, image):
        end = time.perf_counter() + self.p.ms / 1000.0
        while time.perf_counter() < end:
            pass
        return image
