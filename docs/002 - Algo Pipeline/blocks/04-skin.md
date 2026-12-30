# [2.1] skin

[← Block index](README.md) · [Architecture overview](../architecture_overview.md)

> **Status: built.** The default range isn't good enough live in every light, so a short [calibration](../architecture_overview.md#calibration) finds the range of each hand. The calibration still has to be checked live. Code: `HandSkin` in `dip/blocks/hands.py`.

## Purpose

Mark every pixel that has skin color, so the next blocks look only at a small part of the picture. The face, the arms and some furniture are marked too. That is expected: [[2.4] hand_check](07-hand_check.md) removes them later.

## Inputs / Outputs / Measurements

| Kind | Name | Type | Notes |
| --- | --- | --- | --- |
| Input | `image` | color image, 640×480 | required, from `steady.image` |
| Output | `image` | mask (0 / 255), same size | white = skin-colored |
| Output | `hsv` | HSV image | for debugging |
| Measurement | `coverage` | number, 0–1 | part of the picture that is white |

## Algorithm

HSV describes a color with three numbers:
- **Hue:** which color it is (red, yellow, green...).
- **Saturation:** how strong the color is. Gray has none.
- **Value:** how bright it is.

Light and dark skin differ mostly in brightness, while their hue is similar: a warm color between red and yellow. So we choose by hue, and hardly care about brightness. This is the method the lecturer showed (Class10, p. 13–14).

1. Convert the picture to HSV.
2. Mark a pixel white if its hue is in the skin range, its saturation is neither very low nor very high, and it isn't very dark. In gray or very dark pixels the hue is mostly noise.

**Two ranges.** The left half of the picture and the right half each have their own range, because the two hands can have different tones, for example with a window on one side. The picture is mirrored, so the player's left hand is in the left half. Both ranges start with the same default.

Hue is a circle, and skin lies on both sides of its starting point (red = 0). The range is therefore "up to 15, or from 140" on OpenCV's 0–179 scale.

**Why so far into pink?** The light and the camera's automatic color change the hue. The first range (up to 20, or from 170) worked at first, and later lost both hands in the same room. In two live screenshots, most palm pixels had hue 142–171, while the cheek in the first one had about 174. We compared the options on the 4 hands in those screenshots, and on 721 labeled hands of at least 60 pixels in HaGRIDv2 development photos:

| Option | Live hands proposed by [2.3] | Dataset hands proposed | Background marked as skin |
| --- | --- | --- | --- |
| Up to 20, or from 170 | 0 of 4 | 67% | 32% |
| **Up to 15, or from 140 (chosen)** | 4 of 4 | 73% | 26% |
| Otsu's automatic threshold on redness (Cr) | 4 of 4 | 62% | 35% |
| Learned color table | 1 of 4 | 74% | 26% |
| Learned table, with color-shifted copies | 2 of 4 | 70% | 31% |
| Calibrating on one hand | 2 of 4 | 78% (too good: includes the calibrated hand) | 27% |

The chosen range was better live, but still not good enough, so we added the calibration. The learned table knows only the light of its photos, so it isn't an obvious cure for changing light. Don't calibrate on the face: in cool light its hue differs from the palms'.

**One range or two?** Measured on 179 HaGRIDv2 development photos with a hand in each half, calibrated on the labeled palms of the same photo (so this is the best case), with a margin of 4:

| Ranges | Hands proposed by [2.3] | Background marked as skin |
| --- | --- | --- |
| Default range | 66% | 24% |
| One range for both hands | 77% | 26% |
| Two ranges, both used everywhere | 75% | 28% |
| **Two ranges, each in its own half (chosen)** | 81% | 21% |

The hue of the two hands is 2 apart in a typical photo, and 10 or more in one photo of ten.

| Option | For | Against |
| --- | --- | --- |
| **Fixed hue range (chosen)** | The lecturer's method; no training; easy to explain | One range must suit everyone; warm light and wood also pass |
| Learned color table (fallback, [below](#training-fallback-only)) | Learns a color region of any shape; as fast | Needs labeled example pixels |
| Gaussian naive Bayes (Class10, p. 60–64) | Taught; needs few examples | Assumes simple bell-shaped color regions |

**Switch to the learned table if**, after tuning, no single range finds the hands of all testers in both rooms.

## Params

The same four for each half, starting with `left_` and `right_`. A calibration replaces them at start, until the next calibration; `--no-calibration` ignores it.

| Name | Default | Range | Meaning |
| --- | --- | --- | --- |
| `hue_from` | 140 | 0–179 | First hue of skin |
| `hue_to` | 15 | 0–179 | Last hue. Smaller than `hue_from` = the range passes through 0 |
| `sat` | 40–200 | 0–255 | Accepted color strength |
| `val` | 50–255 | 0–255 | Accepted brightness |

## State & reset

None.

## Failure modes & fallbacks

- **Wood, beige walls or warm light:** large white areas. Separate objects are rejected in [2.4], but a hand *touching* such an area may be lost. Raise the bottom of `sat`, narrow `hue`, or change the background. The beige wall drawn in our tests (hue 20, saturation 43) is just outside the range.
- **Pink or purple clothes and objects** pass too, because the default range is wide. A calibrated range is narrower.
- **The light changes and the hands disappear:** calibrate again. To check, read the palm's hue in `skin.hsv` and compare it with `hue_from` and `hue_to` of that half.
- **A hand crosses the middle:** it is judged by the other hand's range. The player is asked to stay in the zones.
- **Skin in shadow or overexposed:** holes in the hand. Lower the bottom of `val` or `sat`; [[2.2] clean](05-clean.md) fills small holes.
- **Some people aren't found:** calibrate. If that fails too, use the learned table.
- **Plan B, blue gloves:** set both hue ranges to blue.

## Debug view

- Compare `skin.image` with `steady.image`. Both hands should be almost completely white.
- Hover over a missed pixel in `skin.hsv` to read its three values (H, S, V) and see which limit rejects it. The picture has strange colors, because HSV is shown as if it were BGR.
- Try several people, two rooms, and daylight as well as lamps.

## Training (fallback only)

The fixed range needs no training. Tune it live, then check it on the development images of [[2.4]](07-hand_check.md#training): for how many labeled hands does [2.3] propose a place?

If it isn't good enough, learn a table that answers "how likely is this color to be skin?":

1. **Collect pixels.** Skin and non-skin pixels from the [HGR](https://sun.aei.polsl.pl/~mkawulok/gestures/) images, which come with skin masks, and from [UCI Skin](https://archive.ics.uci.edu/dataset/229/skin+segmentation) (50,859 skin and 194,198 non-skin pixels, stored as B, G, R). Take a similar number from each image, so that no person or background dominates. The green backgrounds of HGR2B especially would teach little about real rooms.
2. **Hold people out.** Keep some HGR people for the final test. UCI doesn't say who a pixel belongs to, so use it only for training.
3. **Vary the light.** Add copies with small color shifts, to imitate different webcams.
4. **Count.** Divide hue and saturation into bins (start with 32×32). Count how often each pair appears among skin pixels, and separately among non-skin pixels. Smooth the counts and divide by the totals.
5. **Apply Bayes' rule** (Class10, p. 34), treating skin and non-skin as equally likely beforehand:

   `P(skin | h, s) = P(h, s | skin) / (P(h, s | skin) + P(h, s | not skin))`

6. **Choose** the number of bins, the smoothing and the threshold by cross-validation (Class10, p. 9), split by person.
7. **Test once** on the held-out people: how much skin is found, and how much non-skin is marked by mistake. Report light and dark skin separately, because an average can hide a failure.

When running, each pixel is one table lookup. The table is saved in a small `.npz` file.

## Tests

`tests/test_hand_detection.py`, on drawn images with the pipeline's own values: skin-like colors, light and dark, on both sides of hue 0 are marked; blue, green, gray and almost black aren't; each half follows its own range. The calibration has its own [tests](11-skin_fit.md#tests).
