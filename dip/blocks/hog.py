"""Normalized cuts and HOG (histogram of oriented gradients).

The live block and the training scripts both use these functions. Changing
anything here changes the numbers, so the classifier must then be retrained.
"""
from __future__ import annotations

import cv2
import numpy as np

SIZE = 64               # side of a cut, pixels
CELL = 8                # side of a cell, pixels
BINS = 9                # edge directions: 0, 20, ... 160 degrees
BLOCK = 2               # cells per side of a normalization block
LAYOUT = (SIZE, CELL, BINS, BLOCK)      # saved with a model, to detect a mismatch
LENGTH = (SIZE // CELL - BLOCK + 1) ** 2 * BLOCK ** 2 * BINS


def cut(gray: np.ndarray, box, size: int = SIZE) -> np.ndarray:
    """The box (x, y, width, height) resized to ``size`` x ``size``. Parts outside
    the image repeat its edge. The box must overlap the image."""
    x, y, w, h = box
    rows, cols = gray.shape
    x0, y0, x1, y1 = max(x, 0), max(y, 0), min(x + w, cols), min(y + h, rows)
    part = gray[y0:y1, x0:x1]
    if part.shape != (h, w):
        part = cv2.copyMakeBorder(part, y0 - y, y + h - y1, x0 - x, x + w - x1,
                                  cv2.BORDER_REPLICATE)
    shrink = w > size
    return cv2.resize(part, (size, size), interpolation=cv2.INTER_AREA if shrink else cv2.INTER_LINEAR)


def cuts(gray: np.ndarray, boxes) -> np.ndarray:
    """(N, SIZE, SIZE) uint8: the normalized cut of every box."""
    return np.array([cut(gray, b) for b in boxes], np.uint8).reshape(-1, SIZE, SIZE)


_CELL_OF_PIXEL = (np.arange(SIZE)[:, None] // CELL * (SIZE // CELL) + np.arange(SIZE) // CELL)
_BIN = np.arange(2 * BINS + 2) % BINS              # wraps a direction of 0-360 into 0-180


def hog(images: np.ndarray) -> np.ndarray:
    """(N, SIZE, SIZE) uint8 -> (N, LENGTH) float32, one row of numbers per cut."""
    n, side = len(images), SIZE // CELL
    if n == 0:
        return np.zeros((0, LENGTH), np.float32)
    tall = images.reshape(n * SIZE, SIZE).astype(np.float32)        # one tall image: OpenCV is fast
    gx, gy = np.empty_like(tall), np.empty_like(tall)
    gx[:, 1:-1] = tall[:, 2:] - tall[:, :-2]
    gx[:, 0], gx[:, -1] = tall[:, 1] - tall[:, 0], tall[:, -1] - tall[:, -2]
    g, dy = tall.reshape(n, SIZE, SIZE), gy.reshape(n, SIZE, SIZE)
    dy[:, 1:-1] = g[:, 2:] - g[:, :-2]
    dy[:, 0], dy[:, -1] = g[:, 1] - g[:, 0], g[:, -1] - g[:, -2]
    strength, angle = cv2.cartToPolar(gx, gy, angleInDegrees=True)
    # direction without sign (0-180), shared between the two nearest bins
    position = angle * (BINS / 180)
    low = position.astype(np.int32)
    part = position - low
    low = _BIN[low]
    strength, part, low = (a.reshape(n, SIZE, SIZE) for a in (strength, part, low))
    first = (np.arange(n)[:, None, None] * side * side + _CELL_OF_PIXEL) * BINS
    total = n * side * side * BINS
    second = strength * part
    cells = (np.bincount((first + low).ravel(), (strength - second).ravel(), total) +
             np.bincount((first + _BIN[low + 1]).ravel(), second.ravel(), total))
    cells = cells.reshape(n, side, side, BINS).astype(np.float32)
    # every 2x2 group of cells is normalized together, clipped, and normalized again
    blocks = np.concatenate([cells[:, :-1, :-1], cells[:, :-1, 1:],
                             cells[:, 1:, :-1], cells[:, 1:, 1:]], axis=3)
    blocks = np.minimum(_unit(blocks), 0.2)
    return _unit(blocks, eps=1e-6).reshape(n, LENGTH)


def _unit(blocks: np.ndarray, eps: float = 100.0) -> np.ndarray:
    """Scales every block to length 1. ``eps`` keeps the noise of flat areas small."""
    return blocks / np.sqrt((blocks ** 2).sum(axis=3, keepdims=True) + eps ** 2)
