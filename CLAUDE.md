# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project

This is the framework for a Digital Image Processing final project. It runs a camera through a pipeline of numbered image-processing blocks and shows the result (later a game) in a GUI that has a **prod** mode and a **debug** mode.

Course constraints:
- **classical algorithms only** (no deep learning)
- 1–2 PC cameras
- about 4 days of work

The actual project is not chosen yet. `pipelines/example.py` is a placeholder that tracks a blob. The user tunes its `frequency_hz` by hand, so don't change it.

Full infrastructure docs are in `docs/000 - Infrastructure/`. Read the relevant page before changing a subsystem, and update it when behavior changes.

## Environment & commands

Use **virtualenv (`python -m venv .venv`), not uv**. This is Windows, Python 3.13. Always call the venv interpreter:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pytest                                    # all tests
.\.venv\Scripts\python.exe -m pytest tests/test_core.py::test_name      # single test
.\.venv\Scripts\python.exe main.py                                      # debug GUI, webcam
.\.venv\Scripts\python.exe main.py --source synthetic                   # no camera (moving ball, exports cam.truth)
.\.venv\Scripts\python.exe main.py --headless --source synthetic --frames 200   # per-stage timing table
.\.venv\Scripts\python.exe main.py --list                               # registered pipelines/blocks
```

`main.py` options:
- `--pipeline NAME` (default `example`)
- `--source` (camera index, file, folder or `synthetic`)
- `--mode debug|prod`
- `--config` (default `configs/<pipeline>.yaml`)
- `--preset`

There is no linter configured. Tests need no camera or display.

**GUI verification without a screen:**
- set `QT_QPA_PLATFORM=offscreen`
- build `MainWindow` the way `main.py` does
- pump `app.processEvents()`
- save a screenshot with `win.grab().save(...)`

Text renders as boxes offscreen. See `docs/000 - Infrastructure/testing.md`. Put smoke scripts in the scratchpad, not the repo.

## Architecture (big picture)

**Data model (`dip/core`):**
- A `Pipeline` is a DAG of named stages. Each stage wraps a `Block` with `inputs`, `optional_inputs` and `outputs` ports, wired with `"stage.port"` references in `p.add(name, block, port="stage.port")`.
- `validate()` topologically sorts the stages (Kahn's algorithm) and assigns 1-based **stage numbers**.
- Everywhere a stage name is shown to the user it must appear as `[n] name`. Use `pipeline.label()`, `snap.label()` or `stage_label()`.
- `run_once` times each block and isolates exceptions. When a block fails:
  - stages that need its output as a required input are skipped;
  - optional inputs get `None`.
- numpy outputs are made **read-only**, so blocks must never modify their inputs in place.

**Params & config:**
- Each block declares a nested `Params(ParamSet)` with typed params (`Float`, `Int`, `Bool`, `Choice`, `Str`, `Color`, `IntRange`).
- `ConfigStore` (`dip/config/store.py`) holds the sections `pipeline` plus one per stage. GUI edits are *pending* and get applied atomically between frames (`ParamSet._swap`). Blocks read `self.p.x`.
- Configs and presets are YAML. Load tolerates unknown or missing keys and reports them as warnings.

**Measurements:**
- `ctx.measure(name, value)` publishes typed measurements (`dip/core/measurements.py`). Each type can:
  - flatten to numeric channels `stage.meas[.ch]` (used for recording and plots);
  - `draw()` itself as an overlay;
  - give `label_text()` for text labels.
- The runner adds `<stage>.time_ms` and the `pipeline.*` channels (fps, loop_ms, overhead_ms).

**Threading:**
- `PipelineRunner` (`dip/core/runner.py`) runs the pipeline on a worker thread, paced at `frequency_hz` (0 = free-running).
- Each frame produces an immutable `FrameSnapshot` that is published under a lock.
- The `Recorder` is fed on the worker thread, so no frames are lost when the GUI is slow.
- The GUI polls `runner.latest()` with a 30 Hz QTimer. It never touches blocks directly; it uses runner methods (`pause`, `step`, `request_reset`, `post_event`) and `ConfigStore.set`.
- Key and mouse events reach blocks through `ctx.events`. This is the input path for games.

**Timing & overruns:**
- `dip/core/timing.py` keeps rolling stats for each block plus `__work__`, `__overhead__`, `__sleep__` and `__interval__`. These feed the debug timing bar, where 100% = one period.
- An overrun is a paced frame that missed its deadline. `OverrunLog` (`dip/core/overruns.py`) compares overrun frames with on-time frames per block, plus overhead, late start and other time. This powers the overrun diagnostics dialog.

**Registry:**
- `@register_block` and `@register_pipeline("name")` register blocks and pipelines.
- Every module in `pipelines/` is imported automatically by `discover("pipelines")`.

**GUI (`dip/gui`, PySide6 + pyqtgraph):**
- `main_window.py` switches between the prod view and the debug widget (F1).
- The debug widget has the timing bar plus the Stages and Dataflow tabs, and the docks Stages, Overlays & labels, Config and Statistics. Its components are in `dip/gui/debug/`.
- Presets (`dip/gui/debug/presets.py`) store selections by stage *name*, not number.
- Colors come from `dip/gui/theme.py`: a fixed categorical series order that is never cycled, `CRITICAL` for errors and overruns, and `OTHER` gray for non-block time.
