"""Denoising blocks that use previous frames."""
from __future__ import annotations

import cv2
import numpy as np

from dip.core import Block, Float, Int, ParamSet, register_block


@register_block
class TemporalDenoise(Block):
    """Running average over time, only where nothing moves.

    Still pixels are averaged with their past, which removes flicker. Pixels that
    moved take the new frame directly, so a moving hand leaves no trail. Outputs
    the clean image and ``motion``, the mask of moving pixels."""
    inputs = ("image",)
    outputs = ("image", "motion")

    class Params(ParamSet):
        alpha = Float(0.3, min=0.05, max=1, step=0.05, decimals=2,
                      description="Weight of the new frame in still areas (1 = off)")
        motion_threshold = Int(20, min=1, max=255,
                               description="Difference (gray levels) that counts as motion")

    _BLUR = (5, 5)                              # hides single noisy pixels from the comparison
    _GROW = np.ones((5, 5), np.uint8)           # covers the soft edge around a moving object

    def __init__(self, **params):
        super().__init__(**params)
        self._avg: np.ndarray | None = None     # float32 running average
        self._frame: np.ndarray | None = None   # reused float32 buffer (allocating is slow)
        self._last: np.ndarray | None = None    # previous output: the average as uint8

    def reset(self):
        self._avg = None

    def _motion(self, image):
        diff = cv2.absdiff(cv2.blur(image, self._BLUR), cv2.blur(self._last, self._BLUR))
        if diff.ndim == 3:
            channels = cv2.split(diff)
            diff = channels[0]
            for channel in channels[1:]:
                diff = cv2.max(diff, channel)
        _, moving = cv2.threshold(diff, self.p.motion_threshold, 255, cv2.THRESH_BINARY)
        return cv2.dilate(moving, self._GROW)

    def process(self, ctx, image):
        if self._avg is None or self._avg.shape != image.shape:
            self._avg = image.astype(np.float32)
            self._frame = np.empty_like(self._avg)
            motion = np.zeros(image.shape[:2], np.uint8)
        else:
            motion = self._motion(image)
            cv2.accumulateWeighted(image, self._avg, self.p.alpha)
            np.copyto(self._frame, image)
            cv2.copyTo(self._frame, motion, self._avg)
        ctx.measure("motion_fraction", cv2.countNonZero(motion) / motion.size)
        self._last = cv2.convertScaleAbs(self._avg)     # a new array: the state stays private
        return {"image": self._last, "motion": motion}
