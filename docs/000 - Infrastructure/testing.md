# Testing

## Unit tests

```powershell
.\.venv\Scripts\python.exe -m pytest
```

| File | Covers |
| --- | --- |
| `tests/test_core.py` | param validation and snapping; run order with out-of-order `add`; cycle, missing-input and bad-reference detection; error isolation (skipped stages, `None` for optional inputs); read-only outputs; stage numbering; `label_text` of every measurement type |
| `tests/test_config_recorder_runner.py` | ConfigStore pending/apply, clamping, save/revert, load warnings and defaults; recorder NaN gaps, history trimming, CSV; headless runner tracking the synthetic ball against ground truth; overrun diagnostics naming a block that spikes every 5th frame (report, CSV, clear); threaded runner pause/step and live config |
| `tests/test_apps.py` | app input resolution (outputs, measurements, Scalar → float, optional → None); a slow app doesn't slow the pipeline and skips results; waiting on a missing input; app errors isolated; events; `app` config section; `main.resolve_run` selection |
| `tests/test_presets.py` | preset round-trip, unknown keys, old files without new fields |
| `tests/test_preprocessing.py` | Air Synth stage [1], on drawn images: the median removes bad pixels and keeps finger gaps; `TemporalDenoise` reduces flicker, leaves no trail and restarts on reset or a new shape; the `air_synth` pipeline runs |
| `tests/test_hand_detection.py` | Air Synth stage [2], on drawn images: the skin range accepts light and dark skin-like colors and rejects others; `CleanMask` removes specks, holes and small regions and keeps finger gaps; `PalmCandidates` finds palms, also on a bare arm; HOG and `HandCheck` with a small hand-made model; `HandRoles` on hand-made lists of places; the `air_synth` pipeline runs |
| `tests/test_training.py` | the scripts in `training/hand_check`: labeling rule, a drawn photo becomes labeled examples, cut-off label files |

The tests don't need a camera or a display.

## Headless runs

```powershell
.\.venv\Scripts\python.exe main.py --headless --source synthetic --frames 200
```

This runs the pipeline paced at its frequency, without the GUI, and prints the
per-stage timing table (`[n] stage  avg  p95  max`), fps, overruns and any
stage errors. It is useful for profiling a block, or on a machine without a
display.

## Synthetic source

`--source synthetic` (`SyntheticSource`) draws a bright ball moving on a noisy
background and exports its **true position** as `cam.truth`. A detection block
can be checked against it: record `blob.centroid.x` and `cam.truth.x` and
compare the plots, or assert on them in a test as
`test_runner_headless_tracks_ball` does. Its params (radius, speed, noise) can
be changed live.

## GUI smoke tests (offscreen)

Qt can run without a screen. Set `QT_QPA_PLATFORM=offscreen`, build the window
the way `main.py` does, drive it with its public methods, and save screenshots
with `win.grab().save(...)`:

```python
os.environ["QT_QPA_PLATFORM"] = "offscreen"
discover("pipelines")
pipe = PIPELINES["example"]("synthetic")
runner = PipelineRunner(pipe, ConfigStore(pipe))
app = QApplication([]); win = MainWindow(runner, "example", "debug")
runner.start(); win.show()
# pump app.processEvents() for a second, then e.g.:
win.sidebar.set_selected(["cam.image", "blob.image"])
win.overlay_panel.set_labels_enabled(["blob.area", "pipeline.fps"])
win.tabs.setCurrentWidget(win.dataflow)
win.grab().save("dataflow.png")
```

Text renders as boxes offscreen (no fonts), but the layout, images and colors
can be checked. To test error display, replace a block's `process` with a
function that raises, and check `win.dataflow.nodes[stage].error` and the
sidebar.

## Manual checklist with the webcam

1. `main.py`: all stage thumbnails are live, and the numbers match the
   dataflow view.
2. Drag `[3] blur.sigma` and `[4] mask.thresh`: the effect is immediate. Save,
   restart, and check the values persist.
3. Enable the draw overlay `blob.centroid` and the labels `blob.area` and
   `pipeline.fps`: the dot follows the object and the values update.
4. Record `blob.centroid.x`: a live plot appears. Export CSV.
5. Set `[6] delay.ms` above the free time: the red overrun appears in the
   timing bar. Change `frequency_hz`: the 100% scale changes.
6. Save a preset, restart with `--preset`, and check the setup is restored.
   F1 → prod shows only the final output.
