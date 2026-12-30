# Measurements, channels, overlays and labels

Besides changing the image, a block can **export measurements** with
`ctx.measure(name, value)`. Each measurement can be:

- **plotted:** it exposes scalar *channels* that the recorder can record;
- **drawn** on an image (an *overlay*), if its type supports it;
- **shown as a label:** a text read-out of its value on a view.

## Types (`dip/core/measurements.py`)

| Type | Channels | Overlay draws | Label text |
| --- | --- | --- | --- |
| `Scalar(value)` | *(unnamed)* | – | `132.4` |
| `Point(x, y, radius=6, label="")` | `x`, `y` | circle + cross (+ text) | `(320.1, 240.5)` |
| `Points(points Nx2)` | `count` | dots | `n=7` |
| `Circle(x, y, r, label="")` | `x`, `y`, `r` | circle + center | `r=30.0 @ (x, y)` |
| `Circles(circles Nx3)` | `count` | circles with a center dot (each row is x, y, radius) | `n=7` |
| `BBox(x, y, w, h, label="")` | `x`, `y`, `w`, `h` | rectangle (+ text) | `120×80 @ (10, 20)` |
| `Line(x1, y1, x2, y2)` | `length`, `angle` | line | `len 45.2, 30.0°` |
| `Contour(points)` | `area`, `perimeter` | contour | `area 1234` |
| `Text(text, x=10, y=30)` | – | text at (x, y) | the text |
| `Mask(mask, alpha=0.4)` | `coverage` | tinted mask | `coverage 12.3%` |

A plain number (int/float/bool/numpy scalar) passed to `ctx.measure` becomes a
`Scalar`. To add a new type, subclass `Measurement` (as a dataclass) and
implement any of:
- `channels() -> dict[str, float]`
- `draw(img_bgr, color_bgr)`, together with `overlay = True`
- `label_text() -> str`

The default `label_text()` joins the channels.

## Channel ids

Channels are flattened into `snapshot.channels` as

```
<stage>.<measurement>            # a Scalar, e.g.  blob.area
<stage>.<measurement>.<channel>  # e.g.            blob.centroid.x
```

Stage and measurement names never contain dots, so ids are unambiguous.

## Automatic measurements

The runner adds these to every frame, so they can be plotted or labelled like
any other measurement:

| Id | Meaning |
| --- | --- |
| `<stage>.time_ms` | that block's `process` time this frame |
| `<group>.time_ms` | sum of the group's block times this frame (grouped pipelines) |
| `pipeline.loop_ms` | all blocks this frame |
| `pipeline.fps` | measured iteration rate (rolling average) |
| `pipeline.overhead_ms` | framework time last frame (config apply, snapshot, recorder) |

## Overlays & labels in the GUI

The **Overlays & labels** dock lists every measurement seen so far, grouped by
numbered stage. Each has two checkboxes:

- **Draw:** only for overlay-able types. The measurement draws itself, in the
  pixel coordinates of the stage that measured it, on a copy of the view's
  image (made on the GUI thread; the block's output is never touched).
- **Label:** for every measurement. A text line `[5] blob.area: 2678` is shown
  in a box at the top-left of the view. Labels are painted by Qt, so they stay
  sharp at any zoom. A measurement that is missing this frame shows `—`.

**Show on** chooses which views get them:
- *Own stage + display*: a measurement appears on its own stage's view and on
  the display stage's view. A label that would otherwise be shown nowhere
  (e.g. `pipeline.fps`, or a stage that isn't selected) goes on the first view.
- *All shown stages*: everything appears on every view. Overlays drawn on a
  stage of a different size (e.g. after `Resize`) will be in the wrong place.

Colors: each measurement gets the next color of a fixed 8-color palette the
first time it is enabled, and keeps it for the session (the 9th and later get
gray). The swatch in the tree, the overlay and the label line all use the same
color.

Enabled overlays and labels are saved in presets.
