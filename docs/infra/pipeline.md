# Blocks and pipelines

## Block

A block is one processing step. It declares **ports** (named inputs and
outputs) and **params**, and implements `process`.

```python
from dip.core import Block, Float, Int, ParamSet, Point, register_block

@register_block
class FingerTip(Block):
    inputs = ("mask",)              # required: the block is skipped if the source failed
    optional_inputs = ("image",)    # may be unconnected or None
    outputs = ("image",)            # default is ("image",)

    class Params(ParamSet):
        min_area = Int(300, min=0, max=100000, step=10, description="ignore smaller blobs")
        smooth = Float(0.5, min=0, max=1, step=0.05)

    def setup(self): ...      # open resources; runs on the pipeline thread
    def teardown(self): ...   # release them
    def reset(self): ...      # clear state kept between frames (Ctrl+R in the GUI)

    def process(self, ctx, mask, image=None):
        x, y = ...
        ctx.measure("tip", Point(x, y))
        ctx.measure("score", 0.93)          # a plain number becomes a Scalar
        return {"image": result}            # one output: `return result` also works
```

### `process(ctx, **inputs)`

- It gets one keyword argument per connected input port.
- It returns `{port: value}` for its outputs. A missing key becomes `None`. A
  block with a single output may return the value directly.
- Outputs can be any Python object. Images are numpy arrays (gray `HxW`,
  BGR `HxWx3`, BGRA, bool, or float; the GUI normalises non-uint8 images for
  display).

### `ctx` (`BlockContext`)

| Field | Meaning |
| --- | --- |
| `ctx.frame_id` | iteration counter (0, 1, 2…) |
| `ctx.t` | seconds since the runner started |
| `ctx.dt` | seconds since the previous iteration (0 on the first) |
| `ctx.events` | GUI input for this frame: `{"type": "key", "down", "key", "text", "repeat"}` and `{"type": "mouse", "x", "y", "button", "stage", "port"}` (image pixel coords) |
| `ctx.measure(name, value)` | export a measurement (see [measurements.md](measurements.md)); names may not contain `.` |

### Params

Read them as `self.p.min_area`. They are **read-only** inside the block. New
values arrive only between frames, so they never change in the middle of a
`process` call. Values given to the constructor (`Threshold(thresh=150)`)
become that instance's defaults ("reset" goes back to them). See
[config.md](config.md).

### Rule: never modify an input in place

Outputs are shared with later stages and with the GUI, and are **not copied**.
To catch mistakes, the pipeline marks every numpy output as read-only, so
writing into an input raises `ValueError: assignment destination is read-only`
on that stage. Return a new array (`img.copy()`, or any OpenCV call that
returns one). A stateful block that keeps a canvas between frames must return
`canvas.copy()`.

## Pipeline (a DAG)

```python
from dip.blocks import GaussianBlur, Grayscale, LargestContour, Threshold, make_source
from dip.core import Pipeline, register_pipeline

@register_pipeline("example")
def build(source=None):
    p = Pipeline("example", frequency_hz=30)          # PipelineSettings overrides
    p.add("cam", make_source(source))
    p.add("gray", Grayscale(), image="cam.image")      # input port = "stage.port"
    p.add("blur", GaussianBlur(ksize=7), image="gray.image")
    p.add("mask", Threshold(thresh=150), image="blur.image")
    p.add("blob", LargestContour(), mask="mask.image", draw_on="cam.image")
    p.set_display("blob.image")                        # what prod mode shows
    return p
```

- `add(name, block, **bindings)` adds a stage. The name must be a Python
  identifier, unique, and not `pipeline` (reserved). Each binding maps an
  input port to `"stage.port"`; a bare `"stage"` means `"stage.image"`.
  Stages can be added in any order.
- `set_display("stage.port")` picks the output shown in prod mode. The default
  is the first output of the last stage.
- `validate()`, called automatically:
  - every required input is connected
  - every reference points to an existing stage and output
  - there are no cycles
  - it computes the **run order** (Kahn's algorithm, keeping insertion order
    where possible) and the stage **numbers**
- Any number of sources is fine, e.g. two cameras: `CameraSource(index=0)` and
  `CameraSource(index=1)` as two stages.

### Numbering

`pipeline.numbers = {stage: 1-based position in run order}`, also copied into
each snapshot. `pipeline.label("blur")` returns `"[3] blur"`. The GUI uses
these labels everywhere: the sidebar, tiles, timing bar, config sections,
overlay/label tree, statistics, the dataflow view and the headless table.

### Error isolation

`run_once` wraps each block's `process` in try/except:

- the traceback is stored in `snapshot.errors[stage]` and printed to the
  console **once per distinct error** (no log flood at 30 Hz);
- stages whose **required** input comes from a failed stage are **skipped**
  for that frame (`snapshot.skipped`); an **optional** input from a failed
  stage receives `None`;
- the loop keeps running, and the stage recovers by itself when the error stops.

In the GUI, a failed stage shows a red badge in the sidebar, a red error bar
on its tile, a red border in the timing bar and the dataflow view. Skipped
stages are dimmed.

Only an exception in `setup()` stops the runner (`runner.fatal_error`, shown
in the status bar and the prod view).

## Registering and discovery

- `@register_pipeline("name")` on a `build(source)` function. Every module in
  `pipelines/` is imported at startup (`discover("pipelines")`). Pick one with
  `main.py --pipeline name`; `main.py --list` prints them all.
- `@register_block` adds a block class to `registry.BLOCKS` (by class name),
  for tools that want to list blocks.

## Ready-made blocks (`dip/blocks`)

| Block | Ports | Notes |
| --- | --- | --- |
| `CameraSource` | → image | params: index, width, height, mirror, backend (auto = DirectShow on Windows). Re-opens when index/size/backend change. |
| `VideoFileSource` | → image | path, loop, mirror; measures `position` |
| `ImageSource` | → image | a file or folder; `advance_every` frames per image |
| `SyntheticSource` | → image | moving ball + noise; measures `truth` (ground-truth `Point`) |
| `Grayscale` | image → image | passes gray through |
| `GaussianBlur` | image → image | ksize (odd), sigma |
| `Threshold` | image → image | binary / otsu / adaptive; measures `threshold` |
| `ColorMask` | image → image, hsv | HSV ranges, `hue_wrap` for red; measures `coverage` |
| `Morphology` | image → image | open/close/erode/dilate/… |
| `Resize` | image → image | scale, interpolation |
| `Delay` | image → image | busy-waits `ms`, for testing timing |
| `LargestContour` | mask (+draw_on) → image | measures found, count, area, centroid, bbox, contour |

`make_source(spec)` turns a CLI string into a source: `camera`, `camera:1`,
`synthetic`, a video file, an image or a folder of images.
