"""Analysis blocks that export measurements."""
from __future__ import annotations

import cv2
import numpy as np

from dip.core import BBox, Block, Bool, Contour, Int, ParamSet, Point, register_block


def to_bgr(img: np.ndarray) -> np.ndarray:
    if img.ndim == 2:
        return cv2.cvtColor(img, cv2.COLOR_GRAY2BGR)
    return img.copy()


@register_block
class LargestContour(Block):
    """Finds the largest blob of a binary mask. Exports centroid, bbox, contour,
    area and found (0/1). Output image: the blob drawn on ``draw_on`` (or the mask)."""
    inputs = ("mask",)
    optional_inputs = ("draw_on",)
    outputs = ("image",)

    class Params(ParamSet):
        min_area = Int(200, min=0, max=10**6, step=10, description="Ignore smaller blobs (px)")
        draw = Bool(True, description="Draw the result on the output image")

    def process(self, ctx, mask, draw_on=None):
        contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        best = max(contours, key=cv2.contourArea) if contours else None
        area = cv2.contourArea(best) if best is not None else 0.0
        out = to_bgr(draw_on if draw_on is not None else mask)
        found = best is not None and area >= self.p.min_area
        ctx.measure("found", int(found))
        ctx.measure("count", len(contours))
        if not found:
            return out
        m = cv2.moments(best)
        cx, cy = m["m10"] / m["m00"], m["m01"] / m["m00"]
        x, y, w, h = cv2.boundingRect(best)
        ctx.measure("area", area)
        ctx.measure("centroid", Point(cx, cy))
        ctx.measure("bbox", BBox(x, y, w, h))
        ctx.measure("contour", Contour(best))
        if self.p.draw:
            cv2.drawContours(out, [best], -1, (0, 255, 0), 2, cv2.LINE_AA)
            cv2.circle(out, (int(cx), int(cy)), 5, (0, 0, 255), -1)
        return out
