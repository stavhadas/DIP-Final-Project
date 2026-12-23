# [1.3] steady

[← Block index](README.md) · [Architecture overview](../architecture_overview.md)

## Purpose

Remove flicker between frames, so a still scene looks still, while a moving hand stays sharp and isn't delayed.

> The values are starting guesses. They haven't been checked live with the webcam yet.

## Inputs / Outputs / Measurements

| Kind | Name | Type | Notes |
| --- | --- | --- | --- |
| Input | `image` | color image | required, from `median.image` |
| Output | `image` | color image | the result of stage [1] |
| Output | `motion` | mask (0 / 255) | moving pixels, for debugging |
| Measurement | `motion_fraction` | number, 0–1 | part of the picture that is moving |

## Algorithm

`TemporalDenoise` keeps a running average `avg` of the picture. For each frame:

1. Lightly blur the new frame and `avg` (5×5 box), and take the largest absolute difference over the color channels.
2. A difference above `motion_threshold` means the pixel is moving. Grow this area slightly (5×5 dilation), to cover soft edges.
3. Still pixels: `avg = (1 - alpha) * avg + alpha * frame`. Moving pixels: `avg = frame`.

The output is `avg`.

| Option | For | Against |
| --- | --- | --- |
| No time filter | No delay | Flicker stays. A small spatial filter can't remove blotchy webcam noise |
| Average of the last N frames | Taught (temporal averaging) | Moving hands leave a trail; N frames in memory |
| Running average | Same idea with one image in memory | Moving hands still leave a trail |
| **Running average only where nothing moves (chosen)** | Removes flicker, no trail | One threshold to tune; moving areas are not cleaned |
| Smooth later (mask or results) instead | Works on less data | Doesn't clean the picture. Stages [3] and [4] will still smooth their own results |

## Params

| Name | Default | Range | Meaning |
| --- | --- | --- | --- |
| `alpha` | 0.3 | 0.05–1 | Weight of the new frame in still areas. Lower = steadier, 1 = off |
| `motion_threshold` | 20 | 1–255 | Difference, in gray levels, that counts as motion |

## State & reset

One image, `avg`. It restarts from the current frame on `reset()`, on the first frame, and when the image size or number of channels changes.

## Failure modes & fallbacks

- **Strong noise (dim light):** noisy pixels count as moving, so the filter stops helping there but does no harm. The `motion` mask looks speckled. Raise `motion_threshold`.
- **A faint trail behind the hand:** the difference is below the threshold, for example when the hand's color is close to the background's. Lower `motion_threshold`.
- **The light changes suddenly:** the whole picture counts as moving for a moment, and then settles.

## Debug view

- Compare `median.image` with `steady.image` while holding still.
- `steady.motion` should be almost black when nothing moves, and white around a moving hand.
- Record `steady.motion_fraction`: near 0 in a still scene.
- Set `alpha` to 1 to see whether the filter is worth keeping; if it makes no visible difference, remove it.

## Tests

`tests/test_preprocessing.py`: flicker of a still noisy scene drops to less than half, a moving square leaves no trail, `alpha` = 1 changes nothing, and the block restarts after `reset()` or a new image size or type.
