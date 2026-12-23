# [1.2] median

[← Block index](README.md) · [Architecture overview](../architecture_overview.md)

## Purpose

Remove isolated wrong pixels inside a frame, without blurring finger edges or closing the gaps between fingers.

> The values are starting guesses. They haven't been checked live with the webcam yet.

## Inputs / Outputs / Measurements

| Kind | Name | Type | Notes |
| --- | --- | --- | --- |
| Input | `image` | color image | required, from `cam.image` |
| Output | `image` | color image | same size |

## Algorithm

`MedianBlur`: each pixel becomes the median of its 3×3 neighborhood, separately in each color channel. One wrong pixel is never the middle value, so it disappears. At a straight edge most neighbors are on the pixel's own side, so the edge stays in place.

| Option | For | Against |
| --- | --- | --- |
| No spatial filter | Fastest, sharpest | Bad pixels reach the mask and the motion check in [1.3] |
| Gaussian blur | Taught, very fast, good on fine random noise | Mixes glove and background colors at edges, and starts closing narrow gaps |
| **Median 3×3 (chosen)** | Taught, fast, removes isolated pixels, keeps edges | Can't remove larger noise blotches; a big window rounds fingertips |
| Bilateral filter | Smooths and keeps edges | Slower, two more values to tune, not found in the lectures so far |
| Anisotropic diffusion (Perona–Malik) | Taught, keeps edges | Repeats many steps per frame, so it is the slowest here |

The smallest window is enough, because [[1.3] steady](03-steady.md) does most of the noise removal.

## Params

| Name | Default | Range | Meaning |
| --- | --- | --- | --- |
| `ksize` | 3 | 1–15, odd | Window size. 1 = off |

## State & reset

None.

## Failure modes & fallbacks

- **Narrow gaps close or fingertips look round:** the window is too big. Use 3, or 1 to turn it off.
- **Blotchy noise stays:** expected. It is handled in [1.3].

## Debug view

Compare `cam.image` with `median.image`. Set `ksize` to 1 to see whether the filter is worth keeping; if it makes no visible difference, remove it.

## Tests

`tests/test_preprocessing.py`: isolated bad pixels disappear, a 4-pixel gap between two drawn fingers stays, and `ksize` = 1 changes nothing.
