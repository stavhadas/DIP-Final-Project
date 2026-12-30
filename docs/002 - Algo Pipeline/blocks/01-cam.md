# [1.1] cam

[← Block index](README.md) · [Architecture overview](../architecture_overview.md)

## Purpose

Capture a mirrored color picture with enough detail to separate the fingers, small enough to process at about 30 fps. Mirroring puts the player's right hand on the right, as they expect.

> The values are starting guesses. They haven't been checked live with the webcam yet.

## Inputs / Outputs / Measurements

| Kind | Name | Type | Notes |
| --- | --- | --- | --- |
| Output | `image` | color image (BGR, uint8) | mirrored |

## Algorithm

The framework's `CameraSource`: read a frame and flip it horizontally. `--source` can replace it with a video, an image or the synthetic scene.

| Option | For | Against |
| --- | --- | --- |
| **640×480 (chosen)** | Fast; the framework's default | Fewer pixels per finger when the player stands far away |
| 1280×720 | More detail | 3× the pixels, so every later block is slower. Some webcams drop below 30 fps |
| Capture large, then shrink | Shrinking also averages out some noise | An extra block, and the camera may still be slow |

## Params

| Name | Default | Range | Meaning |
| --- | --- | --- | --- |
| `index` | 0 | 0–9 | Which camera |
| `width`, `height` | 640, 480 | 160–3840, 120–2160 | Requested size; the camera may choose another |
| `mirror` | on | on / off | Flip horizontally |
| `backend` | auto | auto / dshow / msmf / any | How Windows opens the camera |

## State & reset

Only the open camera. It reopens when the index, size or backend changes. `reset()` clears nothing.

## Failure modes & fallbacks

- **The camera can't be opened or read:** the stage shows an error, and the later stages are skipped. Check `index`, and that no other program is using the camera.
- **Left and right are swapped:** only the camera mirrors by default. For a video file turn on `cam.mirror`. Image files are never mirrored.
- **Fingers merge at playing distance:** at 1.5 m a finger is about 6 pixels wide and the gaps are 2–3 pixels (estimate for a typical webcam). First set `clean.close_ksize` to 1. Then try a larger size, or cut out the middle of a larger picture. In a timing test, 960×720 took 42 ms instead of 18 ms for [1.2]–[2.3]. All pixel sizes in [2.2], [2.3] and the calibration must then grow too.

## Debug view

Watch `cam.image`, and `cam.time_ms`, which includes waiting for the next camera frame.

## Tests

Manual: raise the right hand, and it appears on the right.
