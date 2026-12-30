# [2.1] palm_samples (calibration)

[← Block index](README.md) · [Architecture overview](../architecture_overview.md#calibration)

> **Status: built, not checked live yet.** Code: `PalmSamples` in `dip/blocks/calibration.py`. Part of the `air_synth_calibration` pipeline.

## Purpose

Read the skin color of each hand. The player holds the palms in two fixed circles, so we know where the skin is without finding the hands first.

## Inputs / Outputs / Measurements

| Kind | Name | Type | Notes |
| --- | --- | --- | --- |
| Input | `image` | color image | required, from `steady.image` |
| Output | `left`, `right` | list of (H, S, V) pixels | from inside each circle |
| Output | `circles` | two (x, y, radius) | the left hand first |
| Output | `image` | color image | for debugging: the circles on the picture |

## Algorithm

1. Place two circles at the same height, at the same distance from the two sides. The picture is mirrored, so the left hand is on the left.
2. Convert the picture around each circle to HSV, and take the pixels in the inner 70% of its radius. The outer part may show background between the hand and the circle.

| Option | For | Against |
| --- | --- | --- |
| **Fixed circles (chosen)** | Simple, and doesn't depend on any color | The player must aim |
| Find the hands first | Nothing to aim at | Needs the skin color we are looking for |
| Use the face | The face is always in view | Its hue differs from the palms': 174 against 158 in one of our screenshots |

## Params

| Name | Default | Range | Meaning |
| --- | --- | --- | --- |
| `side` | 0.32 | 0.10–0.45 | Distance of each circle from its side, as a part of the width |
| `height` | 0.55 | 0.30–0.85 | Height from the top, as a part of the height |
| `radius` | 16 | 5–100 | A palm at 1.5 m, in pixels |

The circles are the size of a palm at playing distance, so they also show the player where to stand. The values are estimates for a typical webcam.

## State & reset

None.

## Failure modes & fallbacks

- **The hand doesn't fill the circle:** background colors get in. [[2.2] skin_fit](11-skin_fit.md) ignores a few of them. Otherwise come closer until it does.
- **The circles are in an uncomfortable place:** change `side` and `height`.

## Debug view

Press F1 and show `palm_samples.image`: each palm should cover its circle.

## Tests

`tests/test_calibration.py` runs it together with [2.2].
