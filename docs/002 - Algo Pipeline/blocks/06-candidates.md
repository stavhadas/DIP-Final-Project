# [2.3] candidates

[← Block index](README.md) · [Architecture overview](../architecture_overview.md)

> **Status: built.** The default values work live in our room; other people and rooms still need checking. Code: `PalmCandidates` and `HandCandidate` in `dip/blocks/hands.py`.

## Purpose

Propose a few places where a hand could be. It should miss no hand, but may propose too much: a face or an elbow is fine, because the next block checks every place.

This is the "propose boxes" half of what a detector like YOLO does. The "classify" half is [[2.4] hand_check](07-hand_check.md).

## Inputs / Outputs / Measurements

| Kind | Name | Type | Notes |
| --- | --- | --- | --- |
| Input | `mask` | mask (0 / 255) | required, from `clean.image` |
| Input | `draw_on` | color image | optional, from `steady.image`; only for the debug picture |
| Output | `candidates` | list of 0–10 places | see below |
| Output | `image` | color image | for debugging: a circle of radius `r` around each palm center, drawn on the picture |
| Output | `boxes` | color image | for debugging: the box of each place, drawn on the picture |
| Output | `distance` | gray image | the distance transform, for debugging |
| Measurement | `count` | number | places proposed |
| Measurement | `centers` | circles | the same circles, as an overlay for any view |

Each **place** holds:

| Field | Meaning | Example |
| --- | --- | --- |
| `center` | palm center, in pixels | (480, 210) |
| `radius` | palm radius `r`, in pixels | 32 |
| `box` | x, y, width, height of a square around the palm | (378, 108, 205, 205) |
| `score` | empty here, filled in by [2.4] | – |

## Algorithm

For every white pixel, compute the distance to the nearest black pixel. This is the **distance transform**. The value says how deep inside the shape the pixel is:

```
finger (narrow)   0 1 2 1 0
palm   (wide)     0 1 2 3 4 5 4 3 2 1 0
                            ^ peak = palm center, its value = palm radius
```

1. Compute the distance transform of the mask. Everything outside the picture counts as black.
2. Find the peaks: pixels that are the highest in an 11×11 window. Drop those too small to be a palm (`min_radius`).
3. Thin them out, starting from the largest: drop a peak that is closer than `min_spacing` × `r` to a larger one. Keep at most 10. A peak larger than `max_radius` is a shape wider than a palm, such as a face: it gives no place, and neither do the smaller peaks inside its circle.
4. Around each peak draw a square reaching `box_scale` × `r` to each side. From the palm center, a fingertip is about three palm radii away, so the whole hand fits at any tilt. The square may reach outside the picture.

**Why thin out?** An arm has almost the same width all along, so it gives a whole row of peaks. Without step 3 they could push the palms out of the 10 places. On 300 drawn scenes with two hands, arms and a face, at the old, closer distance:

| `min_spacing` | Places per picture (average) | Palms missing from the 10 places |
| --- | --- | --- |
| 1.0 | 10.1 before the limit of 10 | 24 of 600 |
| **1.5 (chosen)** | 8.2 | 20 of 600 |
| 2.0 | 6.7 | 24 of 600 |

Drawings are easier than real hands, so the live test decides.

| Option | For | Against |
| --- | --- | --- |
| Box around each white region | Simplest | With short sleeves the box holds the whole arm |
| **Peaks of the distance transform (chosen)** | Finds the palm even when it is joined to the arm; also tells the size of the hand | Needs a fairly solid mask |
| Sliding window: every position and size | Doesn't depend on a good mask; closest to YOLO | Thousands of boxes instead of a few, so more chances for a false hand |

The distance transform belongs to morphology: the value is about how many one-pixel erosions the pixel survives. Morphology is in the syllabus but not lectured yet.

**If color proves too weak**, replace only this block with a sliding window. The later blocks still need a palm center and radius, so they would be measured inside each accepted box.

## Params

| Name | Default | Range | Meaning |
| --- | --- | --- | --- |
| `min_radius` | 9 | 3–100 px | Smaller peaks are ignored. A palm at about 2.3 m |
| `max_radius` | 24 | 5–300 px | Larger shapes give no place. A palm at about 1 m |
| `min_spacing` | 1.5 | 0.5–4 | Smallest distance between two places, in radii of the larger one |
| `box_scale` | 3.2 | 2–5 | Half the box side, in palm radii |
| `max_count` | 10 | 1–30 | Most places to propose |

The two radii belong to the playing distance: about 1.5 m, where a palm has a radius of about 15 pixels (estimate for a typical webcam at 640×480).

Changing `box_scale` changes what the classifier in [2.4] sees, so it must then be retrained.

## State & reset

None.

## Failure modes & fallbacks

**How often is a hand missed at playing distance?** The HaGRIDv2 development photos were shrunk until the palms had a radius of 11–20 pixels. 66% of 4,639 labeled hands got a place: from 53% for Ti (shaka) to 74% for Fa. On 1,200 photos with palms of about 15 pixels:

| Settings | Hands proposed | Other places per photo |
| --- | --- | --- |
| Those for the closer player (`close_ksize` 7, `min_area` 1500, `min_radius` 12, no `max_radius`) | 51% | 3.5 |
| **Those for 1.5 m** | 67% | 4.6 |
| The same without `max_radius` | 66% | 5.0 |

**Before, with the hands close to the camera:** on 4,562 labeled hands of at least 60 pixels, 72% got a place with the default skin range: from 55% for Ti (shaka) to 78% for Fa. (With the first range, up to 20 or from 170, it was 65%.) These photos are harder than our room: many have wood, wallpaper or curtains with skin color that join the hand, and hands in front of the face. [2.4] can't recover a missed hand, so this is the number to improve if hands disappear in new rooms, starting with [2.1].

- **The hand touches the face or a skin-colored wall:** they become one shape, and the palm may lose its peak or be dropped in step 3. Hands must be held beside the face.
- **The player is too close:** the palm is larger than `max_radius` and disappears. Step back.
- **No peak on a hand:** holes in the mask split the palm. Fix [2.1] or [2.2].
- **All 10 places are used:** normal with two bare arms. Palms are usually wider than arms, so they come first. It is a problem only if a palm has no point: then a large skin-colored background takes the places. Fix [2.1]; raising `max_count` only helps a little.

## Debug view

- `candidates.distance`: each palm shows one bright spot in its middle.
- `candidates.image`: the camera picture with a green circle of radius `r` and a dot for each place. There must always be one that fits each palm. Circles elsewhere are fine.
- `candidates.boxes`: the camera picture with the box of each place. The box around each palm must hold the whole hand, with the fingers open and at any tilt. If fingertips stick out, raise `box_scale`.
- The overlay `candidates.centers` draws the same circles on other views.

## Tests

`tests/test_hand_detection.py`, on drawn masks: a disc gives its center, radius and box; a hand with a bare arm, upright and tilted by ±30°, gives its first place on the palm; places come largest first; an open hand at 1, 1.5 and 2.3 m is found; a face-sized shape gives no place, and a hand beside it still does; small shapes are ignored and `max_count` limits the list; the debug pictures show the circle and the boxes at the right places; an empty mask gives an empty list, and so does an all-white one.
