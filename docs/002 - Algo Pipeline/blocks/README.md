# 002 – Block docs

One doc per pipeline block. The stages they belong to are described in the [architecture overview](../architecture_overview.md).

To add a block, copy [`_template.md`](_template.md) to `<nn>-<block>.md` and add a row below.

| # | Block | Group | Inputs | Outputs | Measurements | Doc |
| --- | --- | --- | --- | --- | --- | --- |
| 1.1 | `cam` | preprocessing | – | `image` | – | [01-cam](01-cam.md) |
| 1.2 | `median` | preprocessing | `image` | `image` | – | [02-median](02-median.md) |
| 1.3 | `steady` | preprocessing | `image` | `image`, `motion` | `motion_fraction` | [03-steady](03-steady.md) |
| 2.1 | `skin` | hand_detection | `image` | `image`, `hsv` | `coverage` | [04-skin](04-skin.md) |
| 2.2 | `clean` | hand_detection | `mask` | `image` | `regions` | [05-clean](05-clean.md) |
| 2.3 | `candidates` | hand_detection | `mask`, `draw_on` | `candidates`, `image`, `boxes`, `distance` | `count`, `centers` | [06-candidates](06-candidates.md) |
| 2.4 | `hand_check` | hand_detection | `image`, `candidates` | `hands`, `image`, `cuts` | `count`, `best_score` | [07-hand_check](07-hand_check.md) |
| 2.5 | `roles` | hand_detection | `image`, `hands` | `right`, `left`, `image` | `right_found`, `left_found`, `both_in_one_zone`, `right_box`, `left_box` | [08-roles](08-roles.md) |
| 2.6 | `hand_mask` | hand_detection | `mask`, `right`, `left` | `right`, `left` | `right_` / `left_` + `box`, `center`, `outline`, `wrist` | [09-hand_mask](09-hand_mask.md) |

Stage [1] and [2.1]–[2.3] are built, and [2.1]–[2.3] work live in our room, depending on the light. [2.4] is trained but accepts too many non-hands ([results](07-hand_check.md#results)). [2.5] is built, but not checked live yet. [2.6] is planned.

## Calibration pipeline

[`air_synth_calibration`](../architecture_overview.md#calibration) is a separate pipeline, so its numbers start again. Its stage [1] is the same as above. Built; still to be checked live.

| # | Block | Group | Inputs | Outputs | Measurements | Doc |
| --- | --- | --- | --- | --- | --- | --- |
| 2.1 | `palm_samples` | calibration | `image` | `left`, `right`, `circles`, `image` | – | [10-palm_samples](10-palm_samples.md) |
| 2.2 | `skin_fit` | calibration | `image`, `left`, `right`, `circles` | `image`, `result` | `progress`, `left_ok`, `right_ok` | [11-skin_fit](11-skin_fit.md) |

> TODO: the blocks of stages [3]–[5], added by their stage plans.
