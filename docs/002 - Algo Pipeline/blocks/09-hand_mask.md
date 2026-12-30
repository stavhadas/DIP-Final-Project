# [2.6] hand_mask

[← Block index](README.md) · [Architecture overview](../architecture_overview.md)

> **Status: planned, not built.** All values are starting guesses until they are checked live with the webcam.

## Purpose

Give the next stages exactly one clean shape per hand, **without the arm**. With short sleeves the arm has the same color as the hand and belongs to the same white region. Leaving it in would change both the pose shape (stage [3]) and the measurements (stage [4]).

This block gives the result of the whole stage.

## Inputs / Outputs / Measurements

| Kind | Name | Type | Notes |
| --- | --- | --- | --- |
| Input | `mask` | mask (0 / 255) | required, from `clean.image` |
| Input | `right`, `left` | one hand, or `None` | optional, from `roles.right` and `roles.left`: a missing hand is `None`, and a required input that is `None` would skip the whole block |
| Output | `right`, `left` | mask (0 / 255), full picture size | only that hand; all black if it is missing |
| Measurement | `right_box`, `left_box` | box | tight around the mask |
| Measurement | `right_center`, `left_center` | point | palm center |
| Measurement | `right_outline`, `left_outline` | outline | for drawing |
| Measurement | `right_wrist`, `left_wrist` | point | middle of the cut; only when an arm was cut |

The measurements of a missing hand aren't published.

## Algorithm

For each hand that was found, with palm center `c` and palm radius `r`:

1. Keep only the part of the mask inside the hand's box.
2. Draw a circle around `c` with radius `wrist_scale` × `r`, a little larger than the palm. It crosses the fingers and the arm:

   ```
        | | | |        fingers: narrow crossings
       .-------.
      (    c    )      circle, a little larger than the palm
       '-------'
         |   |         arm: the widest crossing in the lower half
   ```

3. In the lower half of the circle, find the widest white crossing. Its middle is the **wrist**.
4. Cut along a straight line through the wrist, at a right angle to the line from `c` to the wrist, and delete everything beyond it.
5. Keep the connected part that contains `c`. Measure its box and outline.

If the lower half has no wide crossing, the sleeve already ends at the wrist, and nothing is cut.

| Option | For | Against |
| --- | --- | --- |
| Straight cut below the palm | Simplest | Wrong for a tilted left hand |
| **Widest crossing of a circle (chosen)** | Follows the tilt; uses the palm size we already know | `wrist_scale` must suit different hands |
| Narrowest point along the arm | Easy to understand | Many wrists have no clear narrowest point |

This is our own geometric rule, so it is marked **not taught**. It is needed because color can't separate a hand from its arm.

## Params

| Name | Default | Range | Meaning |
| --- | --- | --- | --- |
| `wrist_scale` | 1.3 | 1–2 | Circle radius, in palm radii. Larger cuts farther from the palm |
| `min_wrist` | 0.8 | 0–2 | Narrowest crossing that counts as an arm, in palm radii |

## State & reset

None. While [2.5] holds a hand that has just disappeared, its last position is used with the current mask, so the result may be empty for those few frames.

## Failure modes & fallbacks

- **The bottom of the palm is cut off:** raise `wrist_scale`.
- **Part of the arm remains:** lower `wrist_scale`.
- **A thumb or pinky pointing down is cut instead of the arm:** raise `min_wrist`.
- **The hand touches the face:** part of the face inside the box stays in the mask. Hands must be held beside the face.
- **The arm comes from above:** the wrist isn't in the lower half and isn't cut. The player faces the camera with hands raised, so this isn't supported.

## Debug view

- `hand_mask.right` and `hand_mask.left`: a whole hand each, and no arm.
- Overlay the wrist points, and tilt the left hand both ways: the point must stay on the wrist.
- Compare long and short sleeves. The masks should look alike.

## Tests

To write when built, on drawn shapes: a disc with "fingers" and a wide "arm" loses the arm and keeps the fingers, upright and tilted by ±30°; without an arm nothing is cut; a missing hand gives a black mask and no measurements; a second shape elsewhere doesn't appear in the mask.
