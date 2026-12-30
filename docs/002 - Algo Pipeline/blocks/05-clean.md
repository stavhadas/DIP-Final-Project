# [2.2] clean

[← Block index](README.md) · [Architecture overview](../architecture_overview.md)

> **Status: built.** Worked live with the player close to the camera. The values were then changed for playing at 1.5 m, and haven't been checked live yet.

## Purpose

Turn the raw skin mask into solid shapes: no specks, no small holes, nothing too small to be a hand. The next block measures the width of these shapes, and a hole in the middle of a palm would make it look narrow.

## Inputs / Outputs / Measurements

| Kind | Name | Type | Notes |
| --- | --- | --- | --- |
| Input | `mask` | mask (0 / 255) | required, from `skin.image` |
| Output | `image` | mask (0 / 255), same size | solid regions only |
| Measurement | `regions` | number | white regions that remain |

## Algorithm

1. **Opening:** shrink the white areas by a few pixels, then grow them back. Specks vanish while shrinking and can't grow back.
2. **Closing:** grow, then shrink. Small holes and cracks fill up while growing and don't reopen.
3. **Minimum size:** find the connected white regions and delete the small ones.

| Option | For | Against |
| --- | --- | --- |
| Median filter on the mask | Taught (DIP_class1-3_summary, p. 6–7); one step | Removes specks, but not larger holes |
| **Opening, closing, minimum size (chosen)** | Each step has one clear job | Three values to tune |
| Two thresholds, as in Canny (Class7, p. 15) | Recovers skin in shadow, when it touches clear skin | Needs a score per pixel, so it only fits the learned table of [2.1] |

Opening and closing are morphology, which is in the syllabus but not lectured yet. One block, `CleanMask` (`dip/blocks/basic.py`), does the three steps.

## Params

| Name | Default | Range | Meaning |
| --- | --- | --- | --- |
| `open_ksize` | 3 | 1–31, odd | Larger removes bigger specks. 1 = off |
| `close_ksize` | 3 | 1–31, odd | Larger fills bigger holes. 1 = off |
| `min_area` | 300 | 0–100000 px | Smaller regions are deleted. A fist at 1.5 m has about 700 |

**Why such a small closing?** A larger one glues the fingers together. On 60 drawn open hands per row, at different positions, all four fingers stayed apart in:

| Palm radius (distance) | Angle between fingers | `close_ksize` 1 | **3** | 5 | 7 |
| --- | --- | --- | --- | --- | --- |
| 22 (about 1 m) | 16° | 100% | 100% | 0% | 0% |
| 15 (1.5 m) | 20° | 100% | 100% | 97% | 0% |
| 15 (1.5 m) | 16° | 100% | 88% | 0% | 0% |
| 10 (about 2.3 m) | 20° | 100% | 100% | 0% | 0% |
| 10 (about 2.3 m) | 16° | 58% | 0% | 0% | 0% |

So at 2.3 m, or with the fingers close together, the gaps may be lost. In photos, 1, 3 and 5 let [2.3] find the same number of hands (67%).

## State & reset

None.

## Failure modes & fallbacks

- **Fingers disappear when the hand is far:** `open_ksize` is too large.
- **The hand joins something next to it, or fingers join together:** `close_ksize` is too large. Set it to 1 to switch it off.
- **Holes remain in the palm:** first fix the range in [[2.1] skin](04-skin.md), then raise `close_ksize`.
- **A far hand is deleted:** lower `min_area`.

## Debug view

Compare `skin.image` with `clean.image`. The hands should be solid. `clean.regions` should stay steady when nothing moves.

## Tests

`tests/test_hand_detection.py`, on drawn masks: specks and small holes disappear, a large shape keeps its size, a 10-pixel gap between fingers stays open, the spread fingers of a hand at 1, 1.5 and 2.3 m stay apart, a region under `min_area` is deleted, an empty or full mask doesn't change, and each step can be switched off.
