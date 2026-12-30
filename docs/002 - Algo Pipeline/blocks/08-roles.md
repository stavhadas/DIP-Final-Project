# [2.5] roles

[← Block index](README.md) · [Architecture overview](../architecture_overview.md)

> **Status: built, not checked live yet.** All values are starting guesses until then. Code: `HandRoles` in `dip/blocks/hands.py`.

## Purpose

Decide which hand is the right one and which is the left, and say clearly when one is missing. It also keeps the answer steady, so one bad frame doesn't cut a note, and ignores the middle of the picture, where the face is.

## Inputs / Outputs / Measurements

| Kind | Name | Type | Notes |
| --- | --- | --- | --- |
| Input | `image` | color image | required, from `steady.image`; for its width and for the debug picture |
| Input | `hands` | list of hands | required, from `hand_check.hands` |
| Output | `right`, `left` | one hand, or `None` | center, radius, box and score |
| Output | `image` | color image | debug view: boxes named LEFT and RIGHT |
| Measurement | `right_found`, `left_found` | 0 / 1 | for the app |
| Measurement | `both_in_one_zone` | 0 / 1 | for the app: ask the player to separate the hands |
| Measurement | `right_box`, `left_box` | box with a name | can be drawn on any view; not published for a missing hand |

## Algorithm

The picture is mirrored, so the player's right hand is in the right half. The palm center decides the half. Places closer to the middle line than `middle_gap` are dropped. Then, for each half:

1. **Which places are allowed?** Any place with a score of at least `enter_score`. Near the known hand (within 2 palm radii of its last position), a lower score is enough: whatever [2.4] accepted. Two different limits (hysteresis) stop the answer from jumping when a score is near one limit.
2. **Choose the best score.** A place near the known hand gets `stay_bonus` added, so the role doesn't jump to another place with a similar score. A clearly better place still wins, so a wrong choice isn't kept forever.
3. **Nothing allowed?** Keep the last position for `hold_s` seconds, and then report "missing".

If one half holds two hands with at least `enter_score` and the other half holds none, `both_in_one_zone` is 1.

| Option | For | Against |
| --- | --- | --- |
| Decide each frame alone | Simplest | One bad frame drops the note |
| **Zone + short memory (chosen)** | Steady; little code | A removed hand is noticed about 0.15 s late |
| Follow each hand, or classify left / right | Hands may cross | Belongs to the Advanced stage (FR-21) |

Using two limits is the idea of hysteresis thresholding in Canny (Class7, p. 15 and 20), applied over time.

**Measured before building.** 879 development photos, a classifier trained without those people, colors calibrated on each photo, no memory and no ignored middle. The best score was taken in each half:

| Lowest score | Half with a hand that [2.3] proposed: right place | Same: nothing accepted | Half without a hand: something else accepted |
| --- | --- | --- | --- |
| 0 | 82% | 2% | 75% |
| **0.5** | 77% | 10% | 49% |
| 1.0 | 60% | 33% | 16% |

- Also preferring larger palms added only 1–2%, so only the score is used.
- No limit solves the empty half. That is why the middle is ignored. Its gain couldn't be measured on these photos, because people stand differently in them. In our own screenshots close to the camera (640 pixels wide), the face reached about 70 pixels from the middle, and the palms were about 175 pixels away.

## Params

| Name | Default | Range | Meaning |
| --- | --- | --- | --- |
| `middle_gap` | 0.06 | 0–0.4 | Ignored strip on each side of the middle, as a part of the width (38 of 640 pixels). For playing at 1.5 m, where the face reaches about 30 pixels to each side (estimate) |
| `enter_score` | 0.5 | -3 to 3 | Score needed to accept a new hand. Keep it above `threshold` in [2.4] |
| `stay_bonus` | 0.5 | 0–3 | Added to the score of a place near the known hand |
| `hold_s` | 0.15 | 0–1 | Seconds to keep a hand that has disappeared |

`hold_s` is in seconds because the frame rate changes live: three frames are 0.1 s at 30 fps, but 0.3 s at 10 fps.

## State & reset

For each hand: the last accepted hand, and when it was seen. `reset()` clears both, so both hands are missing.

## Failure modes & fallbacks

- **The role jumps to the face when a hand is lowered:** raise `middle_gap`. If the player sits away from the middle, the strip can't help, and [2.4] must improve.
- **Another false hand in an empty half:** raise `enter_score`. If it is always the same object, retrain [2.4] with it.
- **A hand held in front of the middle** counts as missing. The player is asked to hold the hands beside the face.
- **A hand crosses the middle:** its role changes. In stage 1 the player is asked to stay in the zones.
- **Notes end late:** lower `hold_s`. It is part of the total delay (NFR-2).
- **Under about 7 fps**, `hold_s` is shorter than one missed frame, so it no longer helps.

## Debug view

`roles.image` is the camera picture with:

| Drawn | Meaning |
| --- | --- |
| Orange box "LEFT 0.83", blue box "RIGHT 1.20" | The chosen hands and their scores, without the bonus |
| Gray box "LEFT held" | Not seen in this frame; the last position is kept |
| Two thin lines | The ignored strip around the middle |
| "Both hands on one side" | `both_in_one_zone` is 1 |

To see the boxes on another view, tick `left_box` and `right_box` in the Overlays panel. Plot `roles.right_found` and `roles.left_found`: steady at 1 while the hands are up, and 0 soon after they are lowered.

## Tests

`tests/test_hand_detection.py`, on hand-made lists: each half gets its best place; the middle is ignored; a score between the two limits keeps a known hand, but doesn't start a new one or accept a place elsewhere; only a clearly better place takes the role; the memory lasts equally long at 10 and 30 fps; two hands in one half set the warning; `reset()` forgets everything; the boxes have the right colors and sides.
