# 002 – Block docs

One doc per pipeline block. The stages they belong to are described in the [architecture overview](../architecture_overview.md).

To add a block, copy [`_template.md`](_template.md) to `<nn>-<block>.md` and add a row below.

| # | Block | Group | Inputs | Outputs | Measurements | Doc |
| --- | --- | --- | --- | --- | --- | --- |
| 1.1 | `cam` | preprocessing | – | `image` | – | [01-cam](01-cam.md) |
| 1.2 | `median` | preprocessing | `image` | `image` | – | [02-median](02-median.md) |
| 1.3 | `steady` | preprocessing | `image` | `image`, `motion` | `motion_fraction` | [03-steady](03-steady.md) |

> TODO: the blocks of stages [2]–[5], added by their stage plans.
