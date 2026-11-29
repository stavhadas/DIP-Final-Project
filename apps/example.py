"""Example app: draws a fading trail behind the tracked blob of the example pipeline.

Keys (prod or debug): r = clear the trail.
"""
from __future__ import annotations

from collections import deque

import cv2
import numpy as np

from dip.core import App, Bool, Color, Int, ParamSet, register_app


@register_app("blob_trail")
class BlobTrail(App):
    pipeline = "example"
    inputs = {"frame": "cam.image"}                 # required: no camera frame -> wait
    optional_inputs = {"pos": "blob.centroid",      # None while no blob is found
                       "area": "blob.area"}

    class Params(ParamSet):
        trail = Int(30, min=1, max=300, description="Number of trail points kept")
        color = Color((0, 200, 255), description="Trail color (BGR)")
        dim = Bool(True, description="Darken the camera image behind the trail")

    def setup(self):
        self.points: deque[tuple[int, int]] = deque(maxlen=300)

    def reset(self):
        self.points.clear()

    def update(self, ctx, frame, pos=None, area=None):
        for ev in ctx.events:
            if ev.get("type") == "key" and ev.get("down") and ev.get("text", "").lower() == "r":
                self.points.clear()
        if pos is not None:
            self.points.append((int(pos.x), int(pos.y)))
        while len(self.points) > self.p.trail:
            self.points.popleft()

        canvas = frame if frame.ndim == 3 else cv2.cvtColor(frame, cv2.COLOR_GRAY2BGR)
        # never draw on the pipeline's (read-only) arrays: always work on a new one
        canvas = cv2.convertScaleAbs(canvas, alpha=0.5) if self.p.dim else canvas.copy()
        pts = list(self.points)
        color = np.array(self.p.color, float)
        for i in range(1, len(pts)):
            k = i / len(pts)                         # older segments fade out
            c = tuple(int(v) for v in color * k)
            cv2.line(canvas, pts[i - 1], pts[i], c, max(1, int(6 * k)), cv2.LINE_AA)
        if pos is not None:
            cv2.circle(canvas, pts[-1], 8, tuple(int(v) for v in color), -1, cv2.LINE_AA)
        status = f"area {area:.0f}" if area is not None else "no blob"
        cv2.putText(canvas, f"blob_trail | {status} | r = clear", (10, 24),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 1, cv2.LINE_AA)
        return canvas
