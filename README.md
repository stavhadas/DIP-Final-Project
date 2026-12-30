# DIP final project – pipeline framework

Camera → chain of numbered image-processing blocks → result/game, with a GUI
that has a **prod** mode (final output only) and a **debug** mode (every stage,
overlays and labels, a dataflow diagram, live config, statistics, timing).

**Full infrastructure documentation: [docs/000 - Infrastructure/](docs/000%20-%20Infrastructure/README.md).**

**Project (Air Synth) docs: [docs/roadmap.md](docs/roadmap.md).**

## Setup

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

## Run

```powershell
.\.venv\Scripts\python.exe main.py                       # default app on its pipeline, webcam
.\.venv\Scripts\python.exe main.py --app blob_trail      # a specific app (on its pipeline)
.\.venv\Scripts\python.exe main.py --pipeline example    # a pipeline alone, no app
.\.venv\Scripts\python.exe main.py --list                # pipelines and apps
.\.venv\Scripts\python.exe main.py --pipeline air_synth_calibration   # Air Synth: skin color calibration
.\.venv\Scripts\python.exe main.py --mode prod           # final output only
.\.venv\Scripts\python.exe main.py --source synthetic    # no camera needed (moving ball)
.\.venv\Scripts\python.exe main.py --source clip.mp4     # video file / image / image folder
.\.venv\Scripts\python.exe main.py --preset presets/default.yaml
.\.venv\Scripts\python.exe main.py --headless --source synthetic --frames 200   # timing table
.\.venv\Scripts\python.exe -m pytest
```

The config defaults to `configs/<pipeline>.yaml`; the last used preset is remembered.

### Keys

| Key | Action |
| --- | --- |
| F1 | toggle prod / debug |
| F11 / Esc | fullscreen / leave fullscreen |
| Space | pause / resume (debug) |
| → | step one frame (debug) |
| Ctrl+R | reset block state |
| Ctrl+S / Ctrl+Shift+S / Ctrl+O | save / save-as / load config |
| Ctrl+P / Ctrl+Alt+P / Ctrl+Shift+P | load / save / save-as preset |

In both modes, key presses and clicks on images are forwarded to the blocks as
`ctx.events` (for games).

## Debug mode

- **Timing bar** (top): 100% = one period (`1 / pipeline.frequency_hz`). One
  segment per block (average over `pipeline.timing_window` frames), then
  framework overhead, then hatched free time. If the loop is slower than the
  period, a red marker shows the period and the overrun is hatched red. Hover a
  segment for avg/min/max/p95.
  Note: a camera block's time includes waiting for the next frame from the
  sensor, so at 30 Hz it often takes most of the period.
- **Numbering:** every stage has a number (its run position), shown wherever
  its name appears: `[3] blur`, or `[1.3] blur` in a grouped pipeline.
- **Stages** (left): a live thumbnail of every stage output, with its time and
  errors. Check a stage to show it in the main grid. Double-click a tile to
  focus it, and hover to read pixel values.
- **Dataflow tab:** a diagram of the stages, showing what each one receives
  (from which stage/port), what it outputs (live shape/dtype) and which
  measurements it publishes. Errors are shown in red. Double-click a node to
  show it in the Stages tab.
- **Overlays & labels**: *Draw* exported measurements (points, boxes,
  contours, masks…) on the image, and/or show any measurement as a text
  *Label* (e.g. `[5] blob.area: 2678`) on its own stage + the display stage,
  or on all shown stages.
- **Config** (right): forms generated from each block's params. Changes apply
  on the next frame. Save / Save as / Revert / Defaults, and ↺ per value.
- **Statistics** (bottom): check channels to record them (e.g. `blob.centroid.x`,
  `gray.time_ms`, `pipeline.fps`). They are plotted over the last
  `pipeline.stats_buffer_s` seconds (hover for values) and can be exported to CSV.
- **Presets**: the shown stages, overlays, labels, recorded channels, active
  tab and dock layout, saved as YAML.

## Writing a block

```python
from dip.core import Block, Float, Int, ParamSet, Point, register_block

@register_block
class FingerTip(Block):
    inputs = ("mask",)                 # required inputs
    optional_inputs = ("image",)       # may be None / unconnected
    outputs = ("image",)

    class Params(ParamSet):
        min_area = Int(300, min=0, max=100000, step=10, description="…")
        smooth = Float(0.5, min=0, max=1, step=0.05)

    def setup(self): ...               # open resources (pipeline thread)
    def reset(self): ...               # clear state kept between frames

    def process(self, ctx, mask, image=None):
        x, y = ...
        ctx.measure("tip", Point(x, y))      # plottable (tip.x, tip.y) + drawable
        ctx.measure("score", 0.93)           # plain numbers become Scalar
        return {"image": result}             # or just `return result` for 1 output
```

Rules:
- Read params as `self.p.min_area`. They are read-only, and new values arrive
  between frames.
- **Never modify an input array in place.** Outputs are marked read-only, so this fails loudly.
  Use `.copy()` or functions that return a new array.
- An exception in a block is shown on that stage. Blocks that depend on it are
  skipped for that frame, and the loop keeps running.
- Measurement types (`dip/core/measurements.py`): `Scalar, Point, Points,
  Circle, Circles, BBox, Line, Contour, Text, Mask`.

## Writing a pipeline

Add a module under `pipelines/` (every module there is imported automatically):

```python
from dip.blocks import make_source, Grayscale
from dip.core import Pipeline, register_pipeline

@register_pipeline("finger")
def build(source=None):
    p = Pipeline("finger", frequency_hz=30)
    p.add("cam", make_source(source))
    p.add("gray", Grayscale(), image="cam.image")   # input port = "stage.port"
    p.add("tip", FingerTip(), mask="gray.image", image="cam.image")
    p.set_display("tip.image")                        # what prod mode shows
    return p
```

Run it with `main.py --pipeline finger`. Two cameras means two sources:
`p.add("cam2", CameraSource(index=1))`.

### Groups

Split the stages into ordered phases with `with p.group("name"):`. Stages are
then numbered `[group.stage]` (`[1.2] gray`), and every debug view groups them
(sidebar, config, statistics, timing bar, dataflow, overrun diagnostics).
Reusable groups such as `preprocessing` live in `dip/groups.py`:

```python
from dip.groups import preprocessing

p = Pipeline("finger", frequency_hz=30)
refs = preprocessing(p, source)                     # [1] preprocessing: cam, gray, blur
with p.group("finger_export"):
    p.add("tip", FingerTip(), mask=refs["gray"])    # [2.1] tip
with p.group("act_on_position"):
    p.add("game", Game(), image=refs["color"], tip="tip.image")
```

A stage may only use outputs from its own or earlier groups. See
[docs/000 - Infrastructure/pipeline.md](docs/000%20-%20Infrastructure/pipeline.md#groups).

## Writing an app

An **app** is the game on top of a pipeline (sounds, overlays, scoring). It
runs on its own thread, reads the pipeline's published outputs and
measurements, and renders what prod mode shows. A slow or crashing app never
disturbs the pipeline. Add a module under `apps/`:

```python
from dip.core import App, Int, ParamSet, register_app

@register_app("synth")
class GestureSynth(App):
    pipeline = "hands"                                   # the pipeline it runs on
    inputs = {"frame": "cam.image", "right": "hands.right_pos"}   # "stage.output|measurement"
    optional_inputs = {"angle": "hands.left_angle"}      # None when missing

    class Params(ParamSet):
        octave = Int(4, min=1, max=7)

    def update(self, ctx, frame, right, angle=None):    # ctx.events = keys / clicks
        canvas = frame.copy()
        ...
        return canvas                                    # shown in prod mode
```

Set the app that plain `main.py` starts in `apps/__init__.py`
(`DEFAULT_APP = "synth"`). See
[docs/000 - Infrastructure/apps.md](docs/000%20-%20Infrastructure/apps.md).

## Layout

```
dip/core       params, measurements, Block, Pipeline (DAG), runner thread, timing
dip/config     ConfigStore (live edits + YAML)
dip/recording  Recorder (ring buffers, CSV)
dip/blocks     sources, basic ops, analysis
dip/gui        main window, prod view, debug panels
pipelines/     pipeline definitions
apps/          apps (game logic on a pipeline); DEFAULT_APP in apps/__init__.py
configs/       saved configs   presets/  saved GUI presets   tests/  pytest
```
