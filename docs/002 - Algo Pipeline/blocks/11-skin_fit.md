# [2.2] skin_fit (calibration)

[← Block index](README.md) · [Architecture overview](../architecture_overview.md#calibration)

> **Status: built, not checked live yet.** Code: `SkinFit` in `dip/blocks/calibration.py`. Part of the `air_synth_calibration` pipeline.

## Purpose

Turn the sampled colors into one color range per hand, check that it really works, and save it for [[2.1] skin](04-skin.md) of the real pipeline. It also shows the player what to do.

## Inputs / Outputs / Measurements

| Kind | Name | Type | Notes |
| --- | --- | --- | --- |
| Input | `image` | color image | required, from `steady.image` |
| Input | `left`, `right`, `circles` | pixels, circles | required, from [[2.1] palm_samples](10-palm_samples.md) |
| Output | `image` | color image | what the player sees |
| Output | `result` | a range or nothing, for each hand | nothing before the end |
| Measurement | `progress` | 0–1 | how much of the sampling is done |
| Measurement | `left_ok`, `right_ok` | 0 / 1 | 1 at the end if that hand worked |

## Algorithm

**Steps**

| Step | Player sees | Ends when |
| --- | --- | --- |
| Ready | Hand outlines and a START button | START is clicked, or Enter is pressed |
| Timer | "Stand about 1.5 m away", 5-4-3-2-1 | After `ready_s` |
| Collect | "Hold still" and a filling bar | After `collect_s` |
| Done | A check mark or a cross under each hand, and TRY AGAIN | TRY AGAIN goes back to the timer |

**Finding the range**, for each hand separately, when collecting ends:

1. **Is it a hand?** The middle (median) hue must be between 130 and 25, passing through 0, and the median saturation at least 25. This rejects gray, blue and green.
2. **Build a range.**
   - *Hue:* from the 5th to the 95th percentile, so a few odd pixels don't matter, but at most 15 from the median. Then add a margin on both sides. Hues above 90 count as negative (170 is −10), because hue is a circle.
   - *Saturation:* from 0.6 × the 5th percentile (at least 20) to 1.5 × the 95th.
   - *Brightness:* from half the 5th percentile, with no upper limit.
3. **Check it.** Run the real steps with this range on the last picture, in this hand's half: `skin_mask` → `CleanMask` → `PalmCandidates`. There must be a palm place inside the circle, with 0.5–2 times its radius.
4. **Take the first margin that passes: 8, then 4, then 12.** In our photos 4 found the most hands, but 8 leaves more room for small light changes. 12 is for uneven light on the palm.
5. **Save** the hands that passed. A hand that failed isn't saved, so it uses the normal range, and never an old result.

| Option | For | Against |
| --- | --- | --- |
| **Percentiles of the hue values (chosen)** | Based on the hue histograms the lecturer uses (Class10, p. 13); percentiles are in `DIP_class1-3_summary`, p. 4. Easy to explain, and gives ranges the sliders can change | Only a box-shaped color region |
| Gaussian model (Class10, p. 60–64) | Follows the shape of the colors | Assumes a bell shape; can't be tuned with sliders |

## Params

| Name | Default | Range | Meaning |
| --- | --- | --- | --- |
| `ready_s` | 5 | 0–20 | Seconds to get in place after START |
| `collect_s` | 3 | 0.5–10 | Seconds of collecting colors |

The file is `configs/calibration/air_synth.yaml` (not in git). How it is read: [Config system](../../000%20-%20Infrastructure/config.md#calibration-files).

## State & reset

The current step, the collected pixels and the last result. `reset()` (Ctrl+R in the debug view) goes back to START. The saved file stays.

## Failure modes & fallbacks

- **A cross on a hand:** it wasn't in the circle, the light is very colored, or the background has the same color and joins the hand. Try more light or another background.
- **Check marks, but `air_synth` doesn't find the hands:** the light changed, or the camera chose other automatic colors when it was opened again. Compare `candidates.image` right after calibrating, and run it with `--no-calibration`.
- **The light changes later:** calibrate again. In our screenshots, a calibration from one moment missed both hands a few minutes later.
- **[2.2] clean or [2.3] candidates were changed with sliders:** the check uses their default values.

## Debug view

F1 opens the debug view. After a calibration, look at `skin.image` and `candidates.image` of the `air_synth` pipeline: the palms are solid and have a circle.

## Tests

`tests/test_calibration.py`, on drawn hands: cool, warm, normal and mixed tones, also around hue 0, and the saved values find both palms with the real blocks; a missing hand, an empty room and a skin-colored wall aren't saved; the steps, the button and Enter; one file per calibration; the settings layer, broken files and `--no-calibration`.
