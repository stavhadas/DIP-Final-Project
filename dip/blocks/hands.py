"""Hand detection blocks of the Air Synth pipeline."""
from __future__ import annotations

from dataclasses import dataclass, replace
from pathlib import Path

import cv2
import numpy as np

from dip.core import (BBox, Block, Circles, Float, Int, IntRange, ParamSet, Text,
                      register_block)

from . import hog
from .analysis import to_bgr
from .basic import to_gray


@dataclass(frozen=True)
class HandCandidate:
    """A place where a hand could be. All values are in image pixels."""
    center: tuple[int, int]                 # palm center (x, y)
    radius: float                           # palm radius
    box: tuple[int, int, int, int]          # x, y, width, height; may reach outside the image
    score: float | None = None              # filled in by the hand / not hand classifier


def draw_box(image: np.ndarray, box, text: str, color) -> None:
    """A box with its text above it, or inside it at the top edge of the picture."""
    BBox(*box).draw(image, color)
    x = min(max(box[0], 0) + 4, image.shape[1] - 18 * len(text))
    y = box[1] - 6 if box[1] >= 28 else max(box[1], 0) + 24
    Text(text, max(x, 4), y).draw(image, color)


def skin_mask(hsv: np.ndarray, hue_from: int, hue_to: int, sat, val) -> np.ndarray:
    """Pixels inside the color range. Hue is a circle: 140 -> 15 passes through 0."""
    parts = [(hue_from, hue_to)] if hue_from <= hue_to else [(hue_from, 179), (0, hue_to)]
    masks = [cv2.inRange(hsv, (lo, sat[0], val[0]), (hi, sat[1], val[1])) for lo, hi in parts]
    return masks[0] if len(masks) == 1 else cv2.bitwise_or(*masks)


@register_block
class HandSkin(Block):
    """Skin-colored pixels, with one color range for each half of the (mirrored)
    picture, because the two hands can have different tones."""
    inputs = ("image",)
    outputs = ("image", "hsv")

    class Params(ParamSet):
        left_hue_from = Int(140, min=0, max=179, description="Left half: first hue of skin")
        left_hue_to = Int(15, min=0, max=179, description="Left half: last hue; may pass through 0")
        left_sat = IntRange((40, 200), min=0, max=255, description="Left half: color strength")
        left_val = IntRange((50, 255), min=0, max=255, description="Left half: brightness")
        right_hue_from = Int(140, min=0, max=179, description="Right half: first hue of skin")
        right_hue_to = Int(15, min=0, max=179, description="Right half: last hue; may pass through 0")
        right_sat = IntRange((40, 200), min=0, max=255, description="Right half: color strength")
        right_val = IntRange((50, 255), min=0, max=255, description="Right half: brightness")

    def process(self, ctx, image):
        p, middle = self.p, image.shape[1] // 2
        hsv = cv2.cvtColor(image, cv2.COLOR_BGR2HSV)
        mask = np.hstack([
            skin_mask(hsv[:, :middle], p.left_hue_from, p.left_hue_to, p.left_sat, p.left_val),
            skin_mask(hsv[:, middle:], p.right_hue_from, p.right_hue_to, p.right_sat, p.right_val)])
        ctx.measure("coverage", float(np.count_nonzero(mask)) / mask.size)
        return {"image": mask, "hsv": hsv}


@register_block
class PalmCandidates(Block):
    """Proposes places that are as wide as a palm: the peaks of the mask's
    distance transform, largest first. Outputs a tuple of ``HandCandidate``. For debugging, ``image``
    shows the palm circles and ``boxes`` the boxes, on ``draw_on`` (or on the mask)."""
    inputs = ("mask",)
    optional_inputs = ("draw_on",)
    outputs = ("candidates", "image", "boxes", "distance")

    class Params(ParamSet):
        min_radius = Int(9, min=3, max=100, description="Smaller peaks are ignored (pixels)")
        max_radius = Int(24, min=5, max=300, description="Larger shapes aren't palms (pixels)")
        min_spacing = Float(1.5, min=0.5, max=4, step=0.1, decimals=1,
                            description="Smallest distance between places, in radii of the larger one")
        box_scale = Float(3.2, min=2, max=5, step=0.1, decimals=1,
                          description="Half the box side, in palm radii")
        max_count = Int(10, min=1, max=30, description="Most places to propose")

    _COLOR = (0, 255, 0)
    _WINDOW = np.ones((11, 11), np.uint8)   # a peak is the highest pixel in this window

    def process(self, ctx, mask, draw_on=None):
        # the border makes the outside of the image count as black
        padded = cv2.copyMakeBorder(mask, 1, 1, 1, 1, cv2.BORDER_CONSTANT, value=0)
        distance = cv2.distanceTransform(padded, cv2.DIST_L2, 5)[1:-1, 1:-1]
        found = tuple(self._candidate(x, y, r) for x, y, r in self._peaks(distance))
        ctx.measure("count", len(found))
        circles = Circles(np.array([(*c.center, c.radius) for c in found], np.float32).reshape(-1, 3))
        ctx.measure("centers", circles)
        image = to_bgr(mask if draw_on is None else draw_on)
        boxes = image.copy()
        circles.draw(image, self._COLOR)
        for c in found:
            BBox(*c.box).draw(boxes, self._COLOR)
        return {"candidates": found, "image": image, "boxes": boxes, "distance": distance}

    def _peaks(self, distance):
        """[(x, y, radius)], largest first. An arm has a whole row of peaks, so a
        peak too close to a larger one is dropped. A shape wider than a palm (a face)
        gives no place, and neither do the smaller peaks inside its circle."""
        p = self.p
        ys, xs = np.nonzero((distance >= p.min_radius) &
                            (distance >= cv2.dilate(distance, self._WINDOW)))
        order = np.argsort(-distance[ys, xs], kind="stable")
        xs, ys = xs[order], ys[order]
        kept: list[tuple[int, int, float]] = []
        while len(xs) and len(kept) < p.max_count:
            x, y, r = int(xs[0]), int(ys[0]), float(distance[ys[0], xs[0]])
            palm = r <= p.max_radius
            if palm:
                kept.append((x, y, r))
            far = np.hypot(xs - x, ys - y) >= (p.min_spacing if palm else 1) * r
            far[0] = False
            xs, ys = xs[far], ys[far]
        return kept

    def _candidate(self, x, y, r):
        half = self.p.box_scale * r
        side = round(2 * half)
        return HandCandidate((x, y), r, (round(x - half), round(y - half), side, side))


MODEL = Path(__file__).resolve().parents[2] / "models" / "hand_check.npz"


@register_block
class HandCheck(Block):
    """Keeps only the places that are really hands: HOG + linear SVM. Outputs a tuple
    of ``HandCandidate`` with their scores, best first, and two debug images of
    the accepted hands: ``image`` (their boxes) and ``cuts`` (what the classifier sees). The weights come from training/hand_check."""
    inputs = ("image", "candidates")
    outputs = ("hands", "image", "cuts")

    class Params(ParamSet):
        threshold = Float(0.0, min=-3, max=3, step=0.05, decimals=2,
                          description="Lowest score of a hand (0 = the limit chosen in training)")
        min_distance = Float(2.0, min=0, max=5, step=0.1, decimals=1,
                             description="Smallest distance between two hands, in palm radii")

    _COLOR = (0, 255, 0)
    _TILE, _COLUMNS = 128, 5                # the cuts view

    def __init__(self, model: str | Path = MODEL, **params):
        super().__init__(**params)
        self._path = Path(model)
        self._model: tuple[np.ndarray, float] | None = None

    def _load(self) -> tuple[np.ndarray, float]:
        if not self._path.is_file():
            raise FileNotFoundError(f"{self._path} is missing: train the classifier first "
                                    "(training/hand_check/README.md)")
        with np.load(self._path) as f:
            if tuple(f["layout"]) != hog.LAYOUT:
                raise ValueError(f"{self._path.name} was made with other HOG sizes: train again")
            return f["weights"].astype(np.float32), float(f["bias"])

    def process(self, ctx, image, candidates):
        if self._model is None:
            self._model = self._load()
        weights, bias = self._model
        cuts = hog.cuts(to_gray(image), [c.box for c in candidates])
        places = [replace(c, score=float(s)) for c, s in zip(candidates, hog.hog(cuts) @ weights + bias)]
        kept = self._keep_best(places)
        hands = tuple(places[i] for i in kept)
        ctx.measure("count", len(hands))
        ctx.measure("best_score", max((c.score for c in places), default=float("nan")))
        return {"hands": hands, "image": self._boxes(image, hands),
                "cuts": self._tiles([cuts[i] for i in kept], hands)}

    def _keep_best(self, places) -> list[int]:
        """Which places are hands: at least ``threshold``, best first, without a
        second box on the same hand."""
        kept: list[int] = []
        for i in sorted(range(len(places)), key=lambda i: -places[i].score):
            c = places[i]
            if c.score >= self.p.threshold and all(
                    np.hypot(c.center[0] - k.center[0], c.center[1] - k.center[1])
                    >= self.p.min_distance * max(c.radius, k.radius) for k in (places[j] for j in kept)):
                kept.append(i)
        return kept

    def _boxes(self, image, hands):
        out = to_bgr(image)
        for c in hands:
            draw_box(out, c.box, f"{c.score:.2f}", self._COLOR)
        return out

    def _tiles(self, cuts, hands):
        t = self._TILE
        rows = max(2, -(-len(cuts) // self._COLUMNS))
        out = np.zeros((rows * t, self._COLUMNS * t, 3), np.uint8)
        for i, (small, c) in enumerate(zip(cuts, hands)):
            y, x = i // self._COLUMNS * t, i % self._COLUMNS * t
            tile = to_bgr(cv2.resize(small, (t, t), interpolation=cv2.INTER_NEAREST))
            cv2.rectangle(tile, (1, 1), (t - 2, t - 2), self._COLOR, 2)
            Text(f"{c.score:.2f}", 6, 18).draw(tile, self._COLOR)
            out[y:y + t, x:x + t] = tile
        return out


@register_block
class HandRoles(Block):
    """Chooses the left and the right hand: the best place in each half of the
    (mirrored) picture, without the middle, where the face is. A short memory keeps
    the answer steady. ``left`` and ``right`` are a ``HandCandidate``, or None if missing."""
    inputs = ("image", "hands")
    outputs = ("right", "left", "image")

    class Params(ParamSet):
        middle_gap = Float(0.06, min=0, max=0.4, step=0.01, decimals=2,
                           description="Ignored strip on each side of the middle, as a part of the width")
        enter_score = Float(0.5, min=-3, max=3, step=0.05, decimals=2,
                            description="Score needed to accept a new hand; keep it above hand_check.threshold")
        stay_bonus = Float(0.5, min=0, max=3, step=0.05, decimals=2,
                           description="Added to the score of a place near the known hand")
        hold_s = Float(0.15, min=0, max=1, step=0.05, decimals=2,
                       description="Seconds to keep a hand that disappeared")

    _COLORS = {"left": (0, 140, 255), "right": (255, 150, 0)}       # orange, blue
    _HELD = (170, 170, 170)
    _LINE = (120, 120, 120)
    _WARNING = (0, 0, 255)
    _NEAR = 2.0                             # palm radii

    def __init__(self, **params):
        super().__init__(**params)
        self.reset()

    def reset(self):
        self._known: dict[str, tuple[HandCandidate, float]] = {}    # role -> hand, time it was seen

    def process(self, ctx, image, hands):
        p, width = self.p, image.shape[1]
        middle, gap = width / 2, p.middle_gap * width
        zones = {"left": [h for h in hands if h.center[0] < middle - gap],
                 "right": [h for h in hands if h.center[0] >= middle + gap]}
        strong = {role: sum(h.score >= p.enter_score for h in zone) for role, zone in zones.items()}
        crowded = max(strong.values()) >= 2 and min(strong.values()) == 0

        out = to_bgr(image)
        for x in (round(middle - gap), round(middle + gap)):
            cv2.line(out, (x, 0), (x, out.shape[0]), self._LINE, 1)
        chosen = {}
        for role, zone in zones.items():
            hand, held = self._choose(role, zone, ctx.t)
            chosen[role] = hand
            ctx.measure(f"{role}_found", int(hand is not None))
            if hand is not None:
                name = role.upper()
                ctx.measure(f"{role}_box", BBox(*hand.box, label=name))
                draw_box(out, hand.box, f"{name} held" if held else f"{name} {hand.score:.2f}",
                         self._HELD if held else self._COLORS[role])
        ctx.measure("both_in_one_zone", int(crowded))
        if crowded:
            Text("Both hands on one side", 10, 30).draw(out, self._WARNING)
        return {**chosen, "image": out}

    def _choose(self, role, zone, t) -> tuple[HandCandidate | None, bool]:
        """(hand or None, whether it is only remembered)."""
        known, seen = self._known.get(role, (None, 0.0))

        def near(h):
            return known is not None and np.hypot(
                h.center[0] - known.center[0], h.center[1] - known.center[1]) <= self._NEAR * known.radius

        # two limits: near the known hand, what hand_check accepted is enough
        allowed = [h for h in zone if near(h) or h.score >= self.p.enter_score]
        if allowed:
            best = max(allowed, key=lambda h: h.score + self.p.stay_bonus * near(h))
            self._known[role] = (best, t)
            return best, False
        if known is not None and t - seen <= self.p.hold_s + 1e-6:
            return known, True
        self._known.pop(role, None)
        return None, False
