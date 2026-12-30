"""Skin color calibration of the Air Synth pipeline: one color range per hand."""
from __future__ import annotations

import datetime
import math
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np

from dip.config.calibration import calibration_path, save_calibration
from dip.core import Block, Circles, Float, Int, ParamSet, register_block
from dip.core.block import BlockContext

from .analysis import to_bgr
from .basic import CleanMask
from .hands import PalmCandidates, skin_mask

HANDS = ("left", "right")                       # the image is mirrored: left hand = left half


def signed_hue(hue: np.ndarray) -> np.ndarray:
    """Hue is a circle and skin lies around its start, so 170 is treated as -10."""
    return (hue.astype(int) + 90) % 180 - 90


@register_block
class PalmSamples(Block):
    """The HSV pixels inside two fixed circles, where the player holds the palms.
    ``circles`` is ((x, y, radius) of the left hand, the same of the right)."""
    inputs = ("image",)
    outputs = ("left", "right", "circles", "image")

    class Params(ParamSet):
        side = Float(0.32, min=0.1, max=0.45, step=0.01, decimals=2,
                     description="Distance of each circle from its side of the picture (part of the width)")
        height = Float(0.55, min=0.3, max=0.85, step=0.01, decimals=2,
                       description="Height of the circles, from the top (part of the height)")
        radius = Int(16, min=5, max=100, description="Radius of the circles: a palm at playing distance (pixels)")

    _INNER = 0.7                                # the outer part may show background

    def process(self, ctx, image):
        p, (rows, cols) = self.p, image.shape[:2]
        y = round(p.height * rows)
        circles = ((round(p.side * cols), y, p.radius), (round((1 - p.side) * cols), y, p.radius))
        out = {"circles": circles, "image": to_bgr(image)}
        for name, (cx, cy, r) in zip(HANDS, circles):
            mask = np.zeros((rows, cols), np.uint8)
            cv2.circle(mask, (cx, cy), round(self._INNER * r), 255, -1)
            x0, y0 = max(cx - r, 0), max(cy - r, 0)
            part = (slice(y0, cy + r + 1), slice(x0, cx + r + 1))
            out[name] = cv2.cvtColor(image[part], cv2.COLOR_BGR2HSV)[mask[part] > 0]
        Circles(np.array(circles, np.float32)).draw(out["image"], (0, 255, 0))
        return out


def is_skin_like(pixels: np.ndarray) -> bool:
    """Could these HSV pixels be a palm? Rules out gray, blue, green..."""
    return len(pixels) > 0 and -50 <= np.median(signed_hue(pixels[:, 0])) <= 25 \
        and np.median(pixels[:, 1]) >= 25


def fit_range(pixels: np.ndarray, margin: int) -> dict:
    """The color range that holds almost all of these HSV pixels."""
    hue = signed_hue(pixels[:, 0])
    lo, hi = np.percentile(hue, [5, 95])        # a few odd pixels don't matter
    middle = np.median(hue)                     # nor does a hand that arrives a bit late
    lo, hi = max(lo, middle - 15) - margin, min(hi, middle + 15) + margin
    sat = np.percentile(pixels[:, 1], [5, 95])
    return dict(hue_from=round(lo) % 180, hue_to=round(hi) % 180,
                sat=[max(20, round(0.6 * sat[0])), min(255, round(1.5 * sat[1]))],
                val=[round(0.5 * np.percentile(pixels[:, 2], 5)), 255])


READY, TIMER, COLLECT, DONE = range(4)          # the steps the player goes through


@register_block
class SkinFit(Block):
    """Finds the skin color range of each hand and saves it for the real pipeline.

    Shows a START button, a timer, and then collects the colors in the circles.
    Every range is checked with the blocks of the real pipeline before it is saved.
    A hand that fails isn't saved, so it uses the normal range.
    """
    inputs = ("image", "left", "right", "circles")
    outputs = ("image", "result")

    class Params(ParamSet):
        ready_s = Float(5, min=0, max=20, step=0.5, decimals=1,
                        description="Seconds to get in place after START")
        collect_s = Float(3, min=0.5, max=10, step=0.5, decimals=1,
                          description="Seconds of collecting colors")

    MARGINS = (8, 4, 12)                        # tried in this order
    _PIXELS = 300                               # kept per hand and frame
    _KEYS = (0x01000004, 0x01000005, 0x20)      # Qt: Return, Enter, Space
    _WHITE, _GREEN, _RED, _BLUE = (255, 255, 255), (90, 220, 90), (80, 80, 240), (200, 120, 30)

    def __init__(self, path: str | Path | None = None, **params):
        super().__init__(**params)
        self._path = Path(path) if path else calibration_path("air_synth")
        self.reset()

    def reset(self):
        self._go(READY, 0.0)
        self._result: dict | None = None
        self._save_error = ""

    def _go(self, step: int, t: float) -> None:
        self._step, self._since = step, t
        if step in (READY, TIMER):
            self._pixels: dict[str, list] = {h: [] for h in HANDS}

    # ---------------------------------------------------------------- steps
    def process(self, ctx, image, left, right, circles):
        button = self._button(image.shape)
        if self._step in (READY, DONE) and self._pressed(ctx.events, button):
            self._result, self._save_error = None, ""
            self._go(TIMER, ctx.t)
        if self._step == TIMER and ctx.t - self._since >= self.p.ready_s:
            self._go(COLLECT, ctx.t)
        if self._step == COLLECT:
            for hand, pixels in zip(HANDS, (left, right)):
                self._pixels[hand].append(pixels[::max(1, len(pixels) // self._PIXELS)])
            if ctx.t - self._since >= self.p.collect_s:
                self._go(DONE, ctx.t)
                self._result = {hand: self._fit(image, np.concatenate(self._pixels[hand]), hand, circle)
                                for hand, circle in zip(HANDS, circles)}
                self._save()
        done = self._step == DONE
        ctx.measure("progress", 1.0 if done else self._progress(ctx.t) if self._step == COLLECT else 0.0)
        for hand in HANDS:
            ctx.measure(f"{hand}_ok", bool(done and self._result[hand]))
        return {"image": self._draw(image, circles, button, ctx.t), "result": self._result}

    def _progress(self, t: float) -> float:
        return min(1.0, (t - self._since) / self.p.collect_s)

    def _pressed(self, events, button) -> bool:
        x, y, w, h = button
        for e in events:
            if e.get("type") == "key" and e.get("down") and not e.get("repeat") and e.get("key") in self._KEYS:
                return True
            if e.get("type") == "mouse" and e.get("stage") == self.name and e.get("port") == "image" \
                    and x <= e["x"] <= x + w and y <= e["y"] <= y + h:
                return True
        return False

    # ------------------------------------------------------------------ fit
    def _fit(self, image, pixels, hand, circle) -> dict | None:
        if not is_skin_like(pixels):
            return None
        for margin in self.MARGINS:
            found = fit_range(pixels, margin)
            if self._finds_palm(image, found, hand, circle):
                return found
        return None

    @staticmethod
    def _finds_palm(image, found, hand, circle) -> bool:
        """Does the real pipeline, with this range, propose a palm in the circle?"""
        ctx = BlockContext(0, 0.0, 0.0)
        ctx._sink = {}                          # its measurements aren't ours
        mask = skin_mask(cv2.cvtColor(image, cv2.COLOR_BGR2HSV), **found)
        middle = mask.shape[1] // 2             # each range is used only in its own half
        if hand == "left":
            mask[:, middle:] = 0
        else:
            mask[:, :middle] = 0
        mask = CleanMask().process(ctx, mask=mask)
        x, y, r = circle
        return any(math.hypot(c.center[0] - x, c.center[1] - y) <= r and 0.5 * r <= c.radius <= 2 * r
                   for c in PalmCandidates().process(ctx, mask=mask)["candidates"])

    def _save(self) -> None:
        skin = {f"{hand}_{name}": value for hand in HANDS
                for name, value in (self._result[hand] or {}).items()}
        info = {"made": datetime.datetime.now().strftime("%Y-%m-%d %H:%M"),
                **{hand: "calibrated" if self._result[hand] else "not found" for hand in HANDS}}
        try:
            save_calibration(self._path, {"skin": skin}, info)
        except OSError as e:
            self._save_error = str(e)
            print(f"[calibration] could not save {self._path}: {e}")

    # -------------------------------------------------------------- drawing
    @staticmethod
    def _button(shape) -> tuple[int, int, int, int]:
        rows, cols = shape[:2]
        w, h = round(0.34 * cols), round(0.12 * rows)
        return (cols - w) // 2, rows - h - round(0.03 * rows), w, h

    def _draw(self, image, circles, button, t):
        out = to_bgr(image)
        rows, cols = out.shape[:2]
        size = rows / 480
        colors = [self._WHITE] * 2
        if self._step == DONE:
            colors = [self._GREEN if self._result[h] else self._RED for h in HANDS]
        for hand, circle, color in zip(HANDS, circles, colors):
            draw_hand(out, circle, hand, color, max(1, round(size * min(3, circle[2] / 12))))
            if self._step == DONE:
                self._mark(out, circle, bool(self._result[hand]), round(7 * size))
        title, second = self._texts()
        bar = round(size * (84 if second else 54))
        out[:bar] = out[:bar] // 4
        text(out, title, cols / 2, 28 * size, 1.1 * size)
        if second:
            text(out, second, cols / 2, 63 * size, 0.75 * size)
        if self._step in (READY, DONE):
            x, y, w, h = button
            cv2.rectangle(out, (x, y), (x + w, y + h), self._BLUE, -1)
            cv2.rectangle(out, (x, y), (x + w, y + h), self._WHITE, round(2 * size))
            text(out, "START" if self._step == READY else "TRY AGAIN", x + w / 2, y + h / 2, 1.0 * size)
        elif self._step == TIMER:
            left = max(1, math.ceil(self.p.ready_s - (t - self._since)))
            text(out, str(left), cols / 2, rows * 0.55, 5 * size)
        else:
            x, y, w, h = button
            cv2.rectangle(out, (x, y), (x + round(w * self._progress(t)), y + h), self._GREEN, -1)
            cv2.rectangle(out, (x, y), (x + w, y + h), self._WHITE, round(2 * size))
        return out

    def _texts(self) -> tuple[str, str]:
        if self._step == READY:
            return "Hold your hands here", "Press START (or Enter), then step back to about 1.5 m"
        if self._step == TIMER:
            return "Stand about 1.5 m away", "so that your hands fit the outlines"
        if self._step == COLLECT:
            return "Hold still", ""
        if self._save_error:
            return "Could not save", "See the console for the reason"
        missing = [h for h in HANDS if not self._result[h]]
        if not missing:
            return "Saved!", "Close this window and start Air Synth"
        who = "Hands" if len(missing) == 2 else f"{missing[0].capitalize()} hand"
        return f"{who} not found", "Try more light, or another background"

    @staticmethod
    def _mark(out, circle, ok, thick):
        s = max(circle[2] // 2, 14)             # below the hand, so it never hides it
        x, y = circle[0], circle[1] + circle[2] + 2 * s
        color = SkinFit._GREEN if ok else SkinFit._RED
        lines = [[(x - s, y), (x - s // 4, y + s * 3 // 4), (x + s, y - s * 3 // 4)]] if ok else \
            [[(x - s, y - s), (x + s, y + s)], [(x - s, y + s), (x + s, y - s)]]
        cv2.polylines(out, [np.array(pts, np.int32) for pts in lines], False, color, thick, cv2.LINE_AA)


def text(out, words: str, x: float, y: float, scale: float) -> None:
    """White text with its middle at (x, y), shrunk to fit the picture."""
    font = cv2.FONT_HERSHEY_SIMPLEX
    thick = max(1, round(2 * scale))
    (w, h), _ = cv2.getTextSize(words, font, scale, thick)
    if w > 0.96 * out.shape[1]:
        scale *= 0.96 * out.shape[1] / w
        (w, h), _ = cv2.getTextSize(words, font, scale, thick)
    at = (round(x - w / 2), round(y + h / 2))
    shadow = max(1, round(2 * scale))
    cv2.putText(out, words, (at[0] + shadow, at[1] + shadow), font, scale, (0, 0, 0), thick, cv2.LINE_AA)
    cv2.putText(out, words, at, font, scale, (255, 255, 255), thick, cv2.LINE_AA)


@lru_cache(maxsize=8)
def hand_outline(circle, hand: str, shape) -> tuple:
    """Contour of an open hand around the palm circle, thumb toward the face."""
    x, y, r = circle
    inward = 1 if hand == "left" else -1
    mask = np.zeros(shape, np.uint8)
    cv2.circle(mask, (x, y), round(1.05 * r), 255, -1)
    for angle, length, width in ((-27, 2.3, 0.4), (-9, 2.6, 0.42), (8, 2.7, 0.42), (24, 2.5, 0.42),
                                 (62, 2.0, 0.46)):          # little finger ... thumb
        a = math.radians(angle)
        tip = (round(x + inward * length * r * math.sin(a)), round(y - length * r * math.cos(a)))
        base = (round(x + inward * 0.6 * r * math.sin(a)), round(y - 0.6 * r * math.cos(a)))
        cv2.line(mask, base, tip, 255, round(width * r))
    return cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0]


def draw_hand(out, circle, hand: str, color, thick: int) -> None:
    outline = hand_outline(circle, hand, out.shape[:2])
    cv2.drawContours(out, outline, -1, (0, 0, 0), thick + 2, cv2.LINE_AA)
    cv2.drawContours(out, outline, -1, color, thick, cv2.LINE_AA)
    x, y, r = circle
    cv2.circle(out, (x, y), r, color, max(1, thick - 1), cv2.LINE_AA)
