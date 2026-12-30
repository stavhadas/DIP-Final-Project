"""Measurements that blocks export next to their images.

Every measurement can expose plottable scalar ``channels()`` and, if it is
``overlay``-able, ``draw()`` itself onto a BGR image (done in the GUI on a copy).

Channel ids are ``<stage>.<measurement>[.<channel>]``, e.g. ``blob.centroid.x``
or ``blob.area`` (a Scalar has a single unnamed channel).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from numbers import Number
from typing import Any

import cv2
import numpy as np

BGR = tuple[int, int, int]


def _thickness(img: np.ndarray) -> int:
    return max(1, int(round(min(img.shape[:2]) / 320)))


def _pt(x: float, y: float) -> tuple[int, int]:
    return int(round(x)), int(round(y))


def _label(img, text, x, y, color):
    if not text:
        return
    scale = 0.45 * _thickness(img)
    cv2.putText(img, text, _pt(x, y), cv2.FONT_HERSHEY_SIMPLEX, scale, (0, 0, 0),
                _thickness(img) + 2, cv2.LINE_AA)
    cv2.putText(img, text, _pt(x, y), cv2.FONT_HERSHEY_SIMPLEX, scale, color,
                _thickness(img), cv2.LINE_AA)


class Measurement:
    overlay: bool = False

    def channels(self) -> dict[str, float]:
        return {}

    def draw(self, img: np.ndarray, color: BGR) -> None:
        pass

    def label_text(self) -> str:
        """Short human-readable value, shown by the GUI's labels."""
        chans = self.channels()
        if not chans:
            return type(self).__name__
        return ", ".join(f"{k}={_g(v)}" if k else _g(v) for k, v in chans.items())


def _g(v: float) -> str:
    return f"{v:.4g}"


@dataclass
class Scalar(Measurement):
    value: float

    def channels(self):
        return {"": float(self.value)}

    def label_text(self):
        return _g(float(self.value))


@dataclass
class Point(Measurement):
    x: float
    y: float
    radius: int = 6
    label: str = ""
    overlay = True

    def channels(self):
        return {"x": float(self.x), "y": float(self.y)}

    def label_text(self):
        return f"({self.x:.1f}, {self.y:.1f})"

    def draw(self, img, color):
        t = _thickness(img)
        r = self.radius * t
        c = _pt(self.x, self.y)
        cv2.circle(img, c, r, color, t, cv2.LINE_AA)
        cv2.line(img, (c[0] - r - 3 * t, c[1]), (c[0] + r + 3 * t, c[1]), color, t)
        cv2.line(img, (c[0], c[1] - r - 3 * t), (c[0], c[1] + r + 3 * t), color, t)
        _label(img, self.label, self.x + r + 4 * t, self.y - r, color)


@dataclass
class Points(Measurement):
    points: np.ndarray  # (N, 2)
    radius: int = 3
    overlay = True

    def channels(self):
        return {"count": float(len(self.points))}

    def label_text(self):
        return f"n={len(self.points)}"

    def draw(self, img, color):
        t = _thickness(img)
        for x, y in np.asarray(self.points).reshape(-1, 2):
            cv2.circle(img, _pt(x, y), self.radius * t, color, -1, cv2.LINE_AA)


@dataclass
class Circle(Measurement):
    x: float
    y: float
    r: float
    label: str = ""
    overlay = True

    def channels(self):
        return {"x": float(self.x), "y": float(self.y), "r": float(self.r)}

    def label_text(self):
        return f"r={self.r:.1f} @ ({self.x:.1f}, {self.y:.1f})"

    def draw(self, img, color):
        t = _thickness(img)
        cv2.circle(img, _pt(self.x, self.y), int(round(self.r)), color, t, cv2.LINE_AA)
        cv2.circle(img, _pt(self.x, self.y), 2 * t, color, -1)
        _label(img, self.label, self.x + self.r, self.y - self.r, color)


@dataclass
class Circles(Measurement):
    circles: np.ndarray  # (N, 3): x, y, radius
    overlay = True

    def channels(self):
        return {"count": float(len(self.circles))}

    def label_text(self):
        return f"n={len(self.circles)}"

    def draw(self, img, color):
        for x, y, r in np.asarray(self.circles).reshape(-1, 3):
            Circle(x, y, r).draw(img, color)


@dataclass
class BBox(Measurement):
    x: float
    y: float
    w: float
    h: float
    label: str = ""
    overlay = True

    def channels(self):
        return {"x": float(self.x), "y": float(self.y), "w": float(self.w), "h": float(self.h)}

    def label_text(self):
        return f"{self.w:.0f}×{self.h:.0f} @ ({self.x:.0f}, {self.y:.0f})"

    def draw(self, img, color):
        t = _thickness(img)
        cv2.rectangle(img, _pt(self.x, self.y), _pt(self.x + self.w, self.y + self.h), color, t)
        _label(img, self.label, self.x, self.y - 4 * t, color)


@dataclass
class Line(Measurement):
    x1: float
    y1: float
    x2: float
    y2: float
    overlay = True

    def channels(self):
        dx, dy = self.x2 - self.x1, self.y2 - self.y1
        return {"length": float(np.hypot(dx, dy)), "angle": float(np.degrees(np.arctan2(dy, dx)))}

    def label_text(self):
        c = self.channels()
        return f"len {c['length']:.1f}, {c['angle']:.1f}°"

    def draw(self, img, color):
        cv2.line(img, _pt(self.x1, self.y1), _pt(self.x2, self.y2), color, _thickness(img), cv2.LINE_AA)


@dataclass
class Contour(Measurement):
    points: np.ndarray  # OpenCV contour, (N, 1, 2) or (N, 2)
    overlay = True

    def _cnt(self):
        return np.asarray(self.points).reshape(-1, 1, 2).astype(np.int32)

    def channels(self):
        c = self._cnt()
        return {"area": float(cv2.contourArea(c)), "perimeter": float(cv2.arcLength(c, True))}

    def label_text(self):
        return f"area {cv2.contourArea(self._cnt()):.0f}"

    def draw(self, img, color):
        cv2.drawContours(img, [self._cnt()], -1, color, _thickness(img), cv2.LINE_AA)


@dataclass
class Text(Measurement):
    text: str
    x: float = 10
    y: float = 30
    overlay = True

    def label_text(self):
        return self.text

    def draw(self, img, color):
        _label(img, self.text, self.x, self.y, color)


@dataclass
class Mask(Measurement):
    mask: np.ndarray
    alpha: float = 0.4
    overlay = True

    def channels(self):
        m = np.asarray(self.mask)
        return {"coverage": float(np.count_nonzero(m)) / max(1, m.size)}

    def label_text(self):
        return f"coverage {100 * self.channels()['coverage']:.1f}%"

    def draw(self, img, color):
        m = np.asarray(self.mask)
        if m.shape[:2] != img.shape[:2]:
            m = cv2.resize(m.astype(np.uint8), (img.shape[1], img.shape[0]),
                           interpolation=cv2.INTER_NEAREST)
        sel = m > 0
        if sel.ndim == 3:
            sel = sel.any(axis=2)
        tint = np.array(color, dtype=np.float32)
        img[sel] = (img[sel] * (1 - self.alpha) + tint * self.alpha).astype(np.uint8)


def as_measurement(value: Any) -> Measurement:
    if isinstance(value, Measurement):
        return value
    if isinstance(value, (Number, np.number, bool, np.bool_)):
        return Scalar(float(value))
    raise TypeError(f"cannot turn {type(value).__name__} into a Measurement; "
                    "use one of the types in dip.core.measurements")


def channel_id(stage: str, meas: str, channel: str) -> str:
    return f"{stage}.{meas}.{channel}" if channel else f"{stage}.{meas}"


def flatten_channels(measurements: dict[str, dict[str, Measurement]]) -> dict[str, float]:
    out: dict[str, float] = {}
    for stage, ms in measurements.items():
        for mname, m in ms.items():
            try:
                chans = m.channels()
            except Exception:
                continue
            for ch, v in chans.items():
                out[channel_id(stage, mname, ch)] = v
    return out
