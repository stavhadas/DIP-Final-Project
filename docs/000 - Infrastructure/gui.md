# GUI

PySide6 + pyqtgraph, dark theme (`dip/gui/theme.py`). Entry: `main.py` →
`MainWindow(runner, pipeline_name, mode, preset_path)`
(`dip/gui/main_window.py`).

The window polls `runner.latest()` with a 30 Hz timer and redraws only when a
new frame arrived (or a selection changed while paused). Heavier parts refresh
less often: the timing bar and status bar at 10 Hz, the plots at 15 Hz, the
thumbnails at 5 Hz, the dataflow view at 2 Hz, and the channel list at 2 Hz.

## Modes

| | Prod | Debug |
| --- | --- | --- |
| Shows | the app's frame ([apps.md](apps.md)), or the display stage when there's no app | timing bar, Stages / Dataflow tabs, docks |
| Menus, toolbar, status bar | hidden | shown |
| Debug shortcuts (pause, step, config…) | disabled (keys go to the game) | enabled |

**F1** switches between the two modes, and **F11** toggles fullscreen (Esc leaves it).
The dock layout is remembered when you switch.

**Game input:** in both modes, key presses and releases, and clicks on an
image (converted to that image's pixel coordinates), are queued and arrive in
`ctx.events`. With an app they go to the **app** (`App.update`), otherwise to
the pipeline's blocks. See [apps.md](apps.md#in-the-gui) and
[pipeline.md](pipeline.md#ctx-blockcontext).

## Debug mode layout

```
┌────────────┬────────────────────────────────────────┬────────────┐
│ Stages     │ timing bar                             │ Config     │
│ (thumbs)   ├──[ Stages | Dataflow ]─────────────────┤            │
│            │                                        │            │
├────────────┤  grid of selected stages               │            │
│ Overlays & │  (or the dataflow diagram)             │            │
│ labels     │                                        │            │
├────────────┴────────────────────────────────────────┴────────────┤
│ Statistics: channel tree | plots                                 │
└──────────────────────────────────────────────────────────────────┘
```

Docks can be moved, floated, closed and reopened (View menu). The layout is
saved in presets.

### Groups in the GUI
For a pipeline with [groups](pipeline.md#groups), every view is grouped, and a
group's stages share the group's color:

| View | What changes |
| --- | --- |
| Stages sidebar | stages sit under collapsible `[1] preprocessing · 4.1 ms` headers; the header's checkbox shows/hides all its stages |
| Config | collapsible group boxes (with *reset group*) around the stage sections |
| Statistics / Overlays & labels | trees nest group → stage → channels; `<group>.time_ms` is on the group node |
| Timing bar | segments colored by group with a labeled bracket per group; right-click or click a bracket for **one segment per group** |
| Dataflow | a labeled box per group (with its avg time); groups are laid out left → right and wrap only between groups |
| Overrun diagnostics | a *Per group* switch (follows the timing bar) analyses whole groups; the per-block verdict names the block's group |

Which groups are collapsed in the sidebar, and the timing bar mode, are saved
in presets (`collapsed_groups`, `timing_by_group`).

### Timing bar
How one period is spent: blocks, overhead and free time, plus overruns. See
[runner-and-timing.md](runner-and-timing.md#reading-the-timing-bar-debug-mode-top).
The **overruns N** text at its right (and the one in the status bar) is a link
that opens the **Overrun diagnostics** window: timing-bar averages over only
the frames that overran, compared with on-time frames, and the block most
likely to cause them. See
[runner-and-timing.md](runner-and-timing.md#overruns-and-overrun-diagnostics).

### Stages dock (sidebar)
Every output of every stage, in run order: `[n] stage` (or `[n] stage.port`
for extra outputs), a live thumbnail and the block time. A failed stage is
red with "⚠ error" (hover for the traceback), a skipped one shows "⤫ skipped".
With an app, the last row is **▶ app**: the app's frame, its update time and
any error or "waiting for …".
Click a row or its checkbox to show or hide it in the grid.

### Stages tab (the grid)
The selected outputs in an automatic grid (1, 2, 2×2, 3×3…). Each tile has:
- header `[n] stage · x.xx ms`; hover the image to read the pixel value `(x,y) [b, g, r]`;
- the label box (top-left) and any enabled overlays;
- a red error bar when the stage failed.

Double-click a tile to show only that tile, and again to go back to the grid.
Non-uint8 images are min-max normalised for display, bool masks are shown as
0/255, and gray images in grayscale.

### Dataflow tab
A diagram of the pipeline (`dip/gui/debug/dataflow.py`):
- **Nodes** in run order, left → right by depth (longest path from a source).
  Long chains wrap into several bands to stay readable. Each node shows:
  - the header `[n] stage · BlockType` (▶ marks the display stage)
  - **inputs** on the left: each port with `← [m] source.port` (or "not
    connected"); optional ports are marked
  - **outputs** on the right, with the live shape/dtype of each value
    (`480×640×3 uint8`, `None`, or a type name)
  - **publishes**: the measurements the stage exported (with type)
  - the average block time
- **Edges** go from an output port to every input that consumes it, colored
  like the source stage. Hover an edge for `[2] gray.image → [3] blur.image [480×640 uint8]`.
  Hover a node for a summary of what it receives, outputs (and to whom) and
  publishes.
- **Live state:** a failed stage has a red border and "⚠ error", skipped stages
  are dimmed.
- **Mouse:** the wheel zooms, dragging pans, double-clicking the background
  fits the view, and double-clicking a node shows or hides that stage in the
  Stages tab (and switches to it when showing).

### Overlays & labels dock
Choose measurements to **Draw** on views or to show as **Labels** (text
read-outs). See [measurements.md](measurements.md#overlays--labels-in-the-gui).

### Config dock
Live parameter editing, save/load. See [config.md](config.md#in-the-gui).

### Statistics dock
Record channels, plot them, export CSV. See [recording.md](recording.md#in-the-gui-the-statistics-dock).

### Status bar
State (● running / ⏸ paused / ⚠ N stage errors / ⚠ pipeline stopped), frame
number, fps, average loop time and **overruns** (red when > 0; click for the
diagnostics). The window title shows the
pipeline, the mode, the preset, and `*` when the config has unsaved changes.

## Shortcuts

| Key | Action |
| --- | --- |
| F1 | prod ↔ debug |
| F11 / Esc | fullscreen / leave fullscreen |
| Space | pause / resume |
| → | step one frame (pauses first) |
| Ctrl+R | reset blocks and the app (and timing stats, recorder) |
| Ctrl+O / Ctrl+S / Ctrl+Shift+S | load / save / save-as config |
| Ctrl+P / Ctrl+Alt+P / Ctrl+Shift+P | load / save / save-as preset |
| Ctrl+Q | quit |

## Presets

A preset (`dip/gui/debug/presets.py`, YAML in `presets/`) saves the debug setup
so you don't have to choose it again every time:

```yaml
mode: debug                 # prod | debug
selected_stages: [cam.image, mask.image, blob.image]
focused_stage: null         # a tile shown alone, if any
overlays: [blob.centroid, blob.bbox]
labels: [blob.area, pipeline.fps]
overlay_target: own         # own | all
central_tab: stages         # stages | dataflow
recorded: [blob.centroid.x, blob.centroid.y, pipeline.fps]
group_plots: true
collapsed_groups: []        # sidebar groups that are folded
timing_by_group: false      # timing bar: one segment per group
window_state: null          # base64 dock layout (written by the GUI)
```

- Use `--preset PATH` on the command line, or the File menu. The last loaded
  or saved preset is remembered (QSettings) and loaded automatically next time.
- Ids are names, not numbers. Unknown keys and stages that don't exist are
  skipped with a warning, and missing keys get their defaults, so old presets
  keep working.
