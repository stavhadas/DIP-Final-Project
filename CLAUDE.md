# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project

This is the framework for a Digital Image Processing final project. It runs a camera through a pipeline of numbered image-processing blocks and shows the result (later a game) in a GUI that has a **prod** mode and a **debug** mode.

Course constraints:
- **classical algorithms and classical machine learning** (e.g. SVM, k-NN, random forest, GMM, k-means); **no deep learning / neural networks**
- 1–2 PC cameras
- about 4 days of work

**The chosen project is Air Synth**, a webcam instrument played in the air. `docs/001 - System Requirements/README.md` is the source of truth for its specs. In short:
- **Right hand = note:** 1–5 fingers = Do Re Mi Fa Sol, "L" = La, "shaka" = Ti, fist = silence. The note sounds while the pose is held.
- **Left hand = pitch and intensity:** tilt = octave (LOW / MIDDLE / HIGH), height = loudness.
- **Stage 1 (MVP):** bare hands (any sleeves, held beside the face), one zone per hand (the image half decides left/right), free play.
- **Stage 2:** gesture menu (swipe / hold), skippable tutorial, Guitar Hero-style song game with a score. Songs are made of notes, not chords.
- **Plan B:** blue gloves, only if bare hands fail the live test.
- **Advanced:** left/right detection without zones. The pipeline outputs stay the same, so the game doesn't change.
- **The player is not a musician:** use Do Re Mi names everywhere (UI, docs, song files) and plain words on screen (never "octave"). Each note keeps the same color + name + pose icon. The camera view fills the screen, with everything overlaid.
- **Performance is "good enough to play":** about 30 fps is a target, not a must.

`pipelines/example.py` and `apps/example.py` stay as framework examples (blob tracking). The user tunes the example's `frequency_hz` by hand, so don't change it.

`pipelines/air_synth.py` is the real pipeline, built one group at a time. The planned groups are preprocessing → hand_detection → right_hand / left_hand → output. See the architecture overview for which are built. Until the Air Synth app exists, plain `main.py` still starts the example, so run it with `--pipeline air_synth`.

Rules for every Air Synth stage:
- The player stands about 1.5 m from the camera (palm radius about 15 px at 640×480). Pixel-size params are made for that distance.
- It must work for new people and rooms. The player never trains the system. A short color calibration before playing is allowed, and the pipeline must also run without it.
- Choose its algorithms from the course material (see below).
- Check and tune it live with the webcam. The preliminary report's images are illustrations, not test or tuning data.

**Use the course lectures when designing the pipeline.** Before you plan or change a stage, or choose a block's algorithm, read the relevant files in `course-lectures/`. Don't rely on memory of what a DIP course usually covers.
- Always read `finger-counting-remarks-from-lectures.md`: the lecturer's remarks that apply to this project. Follow them, or say in the plan why not.
- Then read the lectures on the stage's subject:

| Lecture | Useful for |
| --- | --- |
| `Class2-Filters`, `DIP_class1-3_summary` | filtering, denoising |
| `Class3-Pyramids-Color` | color spaces (HSV), pyramids |
| `Class4`, `Class5`, `Class6` | frequency, DCT, wavelets |
| `Class7_Hough_Edges` | edges (Canny), Hough lines and circles |
| `Class8-descriptors` | corners, SIFT, HOG, matching |
| `Class9-Geometry` | geometric transforms |
| `Class10-supervised-ML` | SVM, k-NN, decision trees, cross-validation |

- List the folder first, since new lectures get added. To search the PDFs, run `pdftotext -layout` into the scratchpad. Look at the page itself when a slide is mostly images or equations.
- For each block, compare the options from the lectures and prefer a taught algorithm. Cite the lecture file and page in the stage's plan, the block doc and the overview's "Course-material mapping" table.
- Syllabus subjects not lectured yet (e.g. morphology, segmentation, video) are allowed: mark them "syllabus, not lectured yet". Mark anything outside the syllabus "not taught" and say why it is needed.

**Docs map:**

| Path | Contents |
| --- | --- |
| `docs/roadmap.md` | steps and status |
| `docs/000 - Infrastructure/` | framework docs |
| `docs/001 - System Requirements/README.md` | overall app requirements |
| `docs/002 - Algo Pipeline/architecture_overview.md` | major stages (groups) and substages (blocks), plus the pipeline → app interface contract |
| `docs/002 - Algo Pipeline/blocks/` | one doc per block, copied from `_template.md` and listed in `blocks/README.md` |
| `docs/003 - Game/README.md` | how to play, and the app implementation |
| `docs/preliminary-report/` | the report submitted to the course |

Several sections are still `> TODO:` skeletons. Rules for docs:
- Before changing a subsystem, read its page.
- When you add or change a block, the app or framework behavior, fill in or update its doc in the same change:
  - a block's doc and its row in the index;
  - the overview and the interface contract;
  - the game doc.

## Environment & commands

Use **virtualenv (`python -m venv .venv`), not uv**. This is Windows, Python 3.13. Always call the venv interpreter:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pytest                                    # all tests
.\.venv\Scripts\python.exe -m pytest tests/test_core.py::test_name      # single test
.\.venv\Scripts\python.exe main.py                                      # default app (apps.DEFAULT_APP) on its pipeline, webcam
.\.venv\Scripts\python.exe main.py --pipeline air_synth                 # the Air Synth pipeline, no app
.\.venv\Scripts\python.exe main.py --pipeline air_synth_calibration     # skin color calibration (START button); saves configs/calibration/air_synth.yaml
.\.venv\Scripts\python.exe main.py --source synthetic                   # no camera (moving ball, exports cam.truth)
.\.venv\Scripts\python.exe main.py --headless --source synthetic --frames 200   # per-stage timing table
.\.venv\Scripts\python.exe main.py --list                               # registered pipelines and apps
```

`main.py` options:
- `--app NAME` (default `apps.DEFAULT_APP`; `none` = pipeline only)
- `--pipeline NAME` (default: the app's `pipeline`; given alone, it runs that pipeline with no app)
- `--source` (`camera`, `camera:N`, `synthetic`, a video or image file, or an image folder; a bare index like `1` is rejected)
- `--mode debug|prod` (default: the pipeline's `start_mode`, usually debug)
- `--no-calibration` (ignore `configs/calibration/<pipeline>.yaml`)
- `--config` (default `configs/<pipeline>.yaml`)
- `--preset`

Training the hand / not hand classifier of [2.4] (`training/hand_check/README.md`): `python -m training.hand_check.download`, `.make_dataset`, `.train`, `.test`. Photos and the dataset go to `data/` (ignored by git; they show real people). Retrain when [1.2], [2.1]–[2.3] or `dip/blocks/hog.py` change. Run `.test` only once, on a final model, and never tune on it.

There is no linter configured. Tests need no camera or display.

The overrun tests in `tests/test_config_recorder_runner.py` measure real time and sometimes fail on a busy machine. Rerun a failing one alone before treating it as a regression.

The installed OpenCV (5.1) has no `cv2.ml` (SVM, k-NN...) and no `HOGDescriptor`. Those need another library or our own code.

**GUI verification without a screen:**
- set `QT_QPA_PLATFORM=offscreen`
- build `MainWindow` the way `main.py` does
- pump `app.processEvents()`
- save a screenshot with `win.grab().save(...)`

Text renders as boxes offscreen. See `docs/000 - Infrastructure/testing.md`. Put smoke scripts in the scratchpad, not the repo.

## Architecture (big picture)

**Data model (`dip/core`):**
- A `Pipeline` is a DAG of named stages. Each stage wraps a `Block` with `inputs`, `optional_inputs` and `outputs` ports, wired with `"stage.port"` references in `p.add(name, block, port="stage.port")`.
- `validate()` topologically sorts the stages (Kahn's algorithm) and assigns **stage numbers**. Numbers are *strings*: `"3"`, or `"1.2"` in a grouped pipeline. Sort them with `number_key()`, never as ints.
- Everywhere a stage name is shown to the user it must appear as `[n] name`. Use `pipeline.label()`, `snap.label()` or `stage_label()`.
- **Groups:** `with p.group("name"):` declares ordered phases.
  - When groups are used, every stage must be in one, and a stage may only read from its own or earlier groups.
  - Each group gets a `<group>.time_ms` channel and per-group timing and overrun rows. Every GUI view nests stages under their group, colored by group (`theme.number_color`).
  - Reusable group builders live in `dip/groups.py`.
  - An ungrouped pipeline must keep working exactly as before.
- `run_once` times each block and isolates exceptions. When a block fails:
  - stages that need its output as a required input are skipped;
  - optional inputs get `None`.
- numpy outputs are made **read-only**, so blocks must never modify their inputs in place.

**Params & config:**
- Each block declares a nested `Params(ParamSet)` with typed params (`Float`, `Int`, `Bool`, `Choice`, `Str`, `Color`, `IntRange`).
- `ConfigStore` (`dip/config/store.py`) holds the sections `pipeline` plus one per stage. GUI edits are *pending* and get applied atomically between frames (`ParamSet._swap`). Blocks read `self.p.x`.
- Configs and presets are YAML. Load tolerates unknown or missing keys and reports them as warnings.
- Values in `configs/<pipeline>.yaml` override the ones in code, so changing a param in a block or pipeline has no effect while the YAML sets it.
- Calibrated values (`configs/calibration/<pipeline>.yaml`, `ConfigStore.apply_layer`) go on top of both. Saving the config doesn't include them.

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

**Apps (`dip/core/app.py`, `app_runner.py`, `apps/`):**
- An `App` is the game logic on top of a pipeline. It declares `pipeline`, `inputs` / `optional_inputs` as `"stage.output|measurement"` refs, and `update(ctx, **inputs) -> image`.
- `AppRunner` runs it on its own thread on the **latest** snapshot. The pipeline only sets an Event, so it must never wait for the app or call into it.
- With an app, prod mode shows the app's image, and keys/clicks go to the app's `ctx.events`, not the pipeline's.
- App params are the `app` config section and are applied on the app thread. `app` is a reserved stage/group name.
- Plain `main.py` starts `apps.DEFAULT_APP` on its pipeline. The selection logic is `resolve_run()`.

**Registry:**
- `@register_block`, `@register_pipeline("name")` and `@register_app("name")` register blocks, pipelines and apps.
- Every module in `pipelines/` and `apps/` is imported automatically by `discover()`. `dip/blocks/` is not: export new blocks from `dip/blocks/__init__.py`.

**GUI (`dip/gui`, PySide6 + pyqtgraph):**
- `main_window.py` switches between the prod view and the debug widget (F1).
- The debug widget has the timing bar plus the Stages and Dataflow tabs, and the docks Stages, Overlays & labels, Config and Statistics. Its components are in `dip/gui/debug/`.
- Presets (`dip/gui/debug/presets.py`) store selections by stage *name*, not number.
- Colors come from `dip/gui/theme.py`: a fixed categorical series order that is never cycled, `CRITICAL` for errors and overruns, and `OTHER` gray for non-block time.
