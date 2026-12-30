"""Linear SVM, trained with Newton's method.

Finds the weights w (the last one is the constant) that minimize

    |w|^2 / 2  +  sum of  c_i * max(0, 1 - y_i * score_i)^2

which is the problem scikit-learn's LinearSVC solves. We have many examples but
only 1,765 weights, so Newton's method needs a few steps of one 1765 x 1765
linear system each: seconds instead of minutes, and little memory.
"""
from __future__ import annotations

import numpy as np


def train(x: np.ndarray, y: np.ndarray, c: float, start: np.ndarray | None = None,
          steps: int = 50) -> np.ndarray:
    """``x``: one example per row. ``y``: True = hand. Both classes get equal weight
    in total. Returns the weights followed by the constant."""
    n, d = x.shape
    sign = np.where(y, 1.0, -1.0).astype(np.float32)
    cost = c * np.where(y, n / (2 * max(1, y.sum())), n / (2 * max(1, (~y).sum())))
    w = np.zeros(d + 1) if start is None else start.astype(float)

    def loss(margin, w):
        return 0.5 * w @ w + (cost * np.maximum(0, 1 - margin) ** 2).sum()

    margin = sign * score(x, w)
    value = loss(margin, w)
    for _ in range(steps):
        inside = margin < 1                     # only the examples inside the margin matter
        z, k = x[inside], cost[inside]
        pull = 2 * k * sign[inside] * (1 - margin[inside])
        gradient = w - np.append(z.T @ pull.astype(np.float32), pull.sum())
        if np.abs(gradient).max() < 1e-3 * max(1.0, c):
            break
        root = np.sqrt(2 * k).astype(np.float32)
        h = np.empty((d + 1, d + 1))
        zr = z * root[:, None]
        h[:d, :d] = zr.T @ zr
        h[d, :d] = h[:d, d] = zr.T @ root
        h[d, d] = (root ** 2).sum()
        h[np.diag_indices(d + 1)] += 1
        step = np.linalg.solve(h, gradient)
        size = 1.0
        while size > 1e-6:                      # a shorter step if the full one overshoots
            new = w - size * step
            new_margin = sign * score(x, new)
            new_value = loss(new_margin, new)
            if new_value <= value - 1e-4 * size * (gradient @ step):
                break
            size /= 2
        done = value - new_value < 1e-6 * value
        w, margin, value = new, new_margin, new_value
        if done:
            break
    return w


def score(x: np.ndarray, w: np.ndarray) -> np.ndarray:
    return x @ w[:-1].astype(np.float32) + np.float32(w[-1])
