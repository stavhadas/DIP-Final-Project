# Infrastructure

This folder documents the framework that every algorithm in the project runs on:
a **pipeline** of numbered processing **blocks** that runs on its own thread, a
live **config** system, **measurements** that blocks export, a **recorder** for
statistics, and a **GUI** with a *prod* mode (just the result or game) and a
*debug* mode (every stage, overlays, labels, the dataflow diagram, timing, plots).
On top of a pipeline, an **app** (the game) reads the results on its own thread.

The aim is to make a new algorithm cheap to write and easy to debug: write a
`Block`, wire it into a `Pipeline`, then tune its params and watch its outputs
and measurements live.

## Quick start

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe main.py                         # default app on its pipeline, webcam
.\.venv\Scripts\python.exe main.py --list                  # pipelines and apps
.\.venv\Scripts\python.exe main.py --source synthetic      # no camera: moving test ball
.\.venv\Scripts\python.exe main.py --mode prod             # final output only
.\.venv\Scripts\python.exe main.py --headless --source synthetic --frames 200
.\.venv\Scripts\python.exe -m pytest
```

## Architecture

```mermaid
flowchart LR
    subgraph worker["pipeline thread (PipelineRunner)"]
        direction LR
        CFG["ConfigStore<br/>apply pending edits"] --> RUN
        RUN["Pipeline.run_once<br/>[1] source → [2] … → [n]"] --> SNAP["FrameSnapshot<br/>outputs · measurements<br/>channels · timing · errors"]
        SNAP --> REC["Recorder<br/>(selected channels)"]
    end
    SNAP -- "latest snapshot (lock)" --> GUI
    subgraph gui["GUI thread (Qt, 30 Hz timer)"]
        GUI["MainWindow"] --> PROD["prod view"]
        GUI --> DBG["debug: timing bar · stages · dataflow ·<br/>overlays & labels · config · statistics"]
    end
    DBG -- "param edits" --> CFG
    DBG -- "pause / step / reset" --> worker
    SNAP -- "new result (Event)" --> APP
    subgraph appthread["app thread (AppRunner)"]
        APP["App.update<br/>game logic on the latest result"]
    end
    APP -- "rendered frame" --> PROD
    PROD -- "keys & clicks → ctx.events" --> APP
```

- The **pipeline thread** owns the blocks. One iteration does these steps in order:
  1. apply pending config edits
  2. run every block in run order and time each one
  3. build an immutable-by-convention `FrameSnapshot`
  4. feed the recorder
  5. publish the snapshot
  6. sleep until the next tick
- The **GUI thread** never calls blocks. It polls the latest snapshot and draws
  it. The only data that crosses threads: snapshots (worker → GUI), and config
  edits, control flags and input events (GUI → worker), all behind locks or
  thread-safe queues.
- The **app thread** runs the game (`App.update`) on the latest snapshot and
  publishes its rendered frame; prod mode shows it. The pipeline never waits
  for the app. See [apps.md](apps.md).
- Every stage gets a **number** = its position in the run order (`[1] cam`,
  `[2] gray`, …). The GUI shows the number wherever it shows the stage name.
  Ids in files stay plain names (`blur.image`, `blob.centroid.x`), so configs
  and presets survive renumbering.

## Code map

| Path | What |
| --- | --- |
| `dip/core/params.py` | typed params (`Float`, `Int`, `Bool`, `Choice`, `Str`, `Color`, `IntRange`) and `ParamSet` |
| `dip/core/block.py` | `Block` base class and `BlockContext` |
| `dip/core/measurements.py` | measurement types, channel flattening, labels |
| `dip/core/pipeline.py` | `Pipeline` DAG, validation, run order + numbering, `PipelineSettings` |
| `dip/core/runner.py` | `PipelineRunner` worker thread, pacing, snapshots |
| `dip/core/timing.py` | `TimingStats` rolling statistics |
| `dip/core/snapshot.py` | `FrameSnapshot` |
| `dip/core/registry.py` | `@register_block`, `@register_pipeline`, `@register_app`, discovery |
| `dip/core/app.py`, `app_runner.py` | `App` (game logic) and its `AppRunner` thread |
| `dip/config/store.py` | `ConfigStore` (live edits, YAML) |
| `dip/recording/recorder.py` | `Recorder` (ring buffers, CSV) |
| `dip/blocks/` | ready blocks: sources, basic ops, analysis |
| `dip/gui/` | main window, image widget, theme, `debug/` panels |
| `pipelines/` | pipeline definitions (auto-discovered) |
| `apps/` | apps (auto-discovered); `DEFAULT_APP` in `apps/__init__.py` |
| `configs/`, `presets/` | saved configs and GUI presets |
| `tests/` | pytest suite |

## Documents

1. [pipeline.md](pipeline.md): blocks, the pipeline DAG, numbering, error isolation, sources
2. [measurements.md](measurements.md): measurement types, channels, overlays and labels
3. [config.md](config.md): params, the ConfigStore and the YAML format
4. [runner-and-timing.md](runner-and-timing.md): the worker loop, pacing, snapshots, the timing bar
5. [recording.md](recording.md): recording statistics and CSV export
6. [gui.md](gui.md): prod/debug modes, every panel, shortcuts, presets, game input
7. [testing.md](testing.md): tests, headless runs, synthetic source, GUI smoke tests
8. [apps.md](apps.md): apps (the game on top of a pipeline), threading, input, default app
