# Apps

The **pipeline** is the algorithm: camera → blocks → results (masks,
positions, angles…). An **app** is the game on top of it (e.g. a gesture
synth): it reads the pipeline's published results, runs the game logic and
renders what prod mode shows.

Apps are kept apart from the pipeline so the game can never disturb the
algorithm:
- the app runs on **its own thread**;
- it always takes the **latest** pipeline result. If it is slower than the
  pipeline it skips results, and nothing is queued;
- the pipeline only signals "new result" (an `Event.set`), so it never waits
  for the app;
- an exception in the app is shown in the GUI and the app keeps running. The
  pipeline isn't affected.

## Writing an app

Add a module under `apps/` (every module there is imported automatically):

```python
from dip.core import App, Int, ParamSet, register_app

@register_app("synth")
class GestureSynth(App):
    pipeline = "hands"                         # registered pipeline it runs on
    inputs = {"frame": "cam.image",            # update() kwarg -> "stage.output" or "stage.measurement"
              "right": "hands.right_pos"}
    optional_inputs = {"angle": "hands.left_angle"}   # None when missing
    frequency_hz = 0                           # 0 = once per new pipeline result

    class Params(ParamSet):
        octave = Int(4, min=1, max=7)          # live-editable, saved with the config

    def setup(self): ...                       # on the app thread (open audio, load sounds)
    def teardown(self): ...
    def reset(self): ...                       # clear game state (Ctrl+R)

    def update(self, ctx, frame, right, angle=None):
        for ev in ctx.events: ...              # keyboard / mouse
        canvas = frame.copy()                  # never draw on pipeline arrays (read-only)
        ...
        return canvas                          # BGR image shown in prod (None = keep the last one)
```

### Inputs
- `"stage.x"` is the output port `x` of `stage` if the stage has one, else its
  measurement `x`. A bare `"stage"` means `stage.image`.
- A measurement arrives as its object (`Point`, `BBox`…). A `Scalar` arrives as
  a plain float.
- **Required** (`inputs`): if one is missing in a frame (its stage failed or
  was skipped, or the measurement wasn't published), `update` isn't called for
  that frame. The debug view shows "waiting for blob.centroid", and queued input
  events are kept for the next update.
- **Optional** (`optional_inputs`): `None` when missing.
- `ctx.snap` is the whole `FrameSnapshot`, for anything not declared.
- At start, `app.validate(pipeline)` checks that every referenced stage exists,
  and lists the missing ones in the error. Measurement names can only be checked
  at run time.

### `ctx` (`AppContext`)
| Field | Meaning |
| --- | --- |
| `tick` | app update counter |
| `frame_id` | the pipeline frame these inputs come from |
| `t`, `dt` | seconds since the app started / since its previous update |
| `events` | key and mouse events since the last update (`{"type": "key", "down", "key", "text"}` or `{"type": "mouse", "x", "y", "button", "stage", "port"}`) |
| `snap` | the full pipeline `FrameSnapshot` |

### Timing
- `frequency_hz = 0`: one update per new pipeline result (the usual case).
- `frequency_hz > 0`: the app has its own fixed rate (e.g. 60 Hz animation)
  and uses the latest result on each tick, which may be the same as last tick.
- **Latency** = time from the start of the pipeline frame to the end of the
  app update that used it. It is shown in the status bar.

## Choosing what runs (`main.py`)

Each app names its `pipeline`. The default app is set in Python, in
`apps/__init__.py`:

```python
DEFAULT_APP = "blob_trail"     # what plain `main.py` starts; None = no app
```

| Command | Runs |
| --- | --- |
| `main.py` | the default app on its pipeline |
| `main.py --app synth` | app `synth` on its pipeline |
| `main.py --app synth --pipeline hands_v2` | app `synth` on another pipeline (its refs are checked) |
| `main.py --pipeline example` | the pipeline alone, no app |
| `main.py --app none` | the pipeline alone (`--pipeline` or `example`) |
| `main.py --list` | pipelines, apps with their pipeline, and the default |

The selection logic is `resolve_run()` in `main.py`. Headless runs
(`--headless`) run the app too and print its update time, latency and errors.

## Config

The app's params form an `app` section in the pipeline's config file
(`configs/<pipeline>.yaml`) and in the Config dock. Edits are applied **on the
app thread** before an update (`store.apply_pending(only="app")`). The pipeline
applies every other section (`exclude=("app",)`), so neither ever sees a value
change in the middle of its own iteration. `app` and `pipeline` are reserved
names that stages and groups can't use.

## In the GUI

- **Prod mode** shows the app's image. Before the first app image, or if the
  app returns `None` from the start, it shows the pipeline's display stage.
- **Input:** with an app, keys and clicks (in the shown image's pixels) go to
  the app's `ctx.events` and **not** to the pipeline. Without an app, they go
  to the pipeline's `ctx.events` as before.
- **Debug mode:**
  - the Stages sidebar ends with a **▶ app** row. Check it to show the app's
    frame as a tile, titled `▶ app · ms · latency`, with a red error bar if
    the update raised, or "waiting for …";
  - the status bar shows `app <name> · fps · ms · latency`, in red on errors
    (hover for the traceback);
  - Ctrl+R resets the blocks and the app.
- Presets can include `app.image` in `selected_stages`.

## Code

| Path | What |
| --- | --- |
| `dip/core/app.py` | `App`, `AppContext`, input resolution and validation |
| `dip/core/app_runner.py` | `AppRunner` thread and `AppSnapshot` (image, error, waiting_for, ms, latency, timing) |
| `apps/__init__.py` | `DEFAULT_APP` |
| `apps/example.py` | `blob_trail`: a fading trail behind the example pipeline's blob (`r` clears it) |
| `tests/test_apps.py` | inputs, isolation (a slow app doesn't slow the pipeline), waiting, errors, events, config, selection |
