# Config system

Every tunable value is a **param** declared on a block (or in
`PipelineSettings`). Params are edited live from the GUI and saved as YAML.

## Param types (`dip/core/params.py`)

| Type | Value | Validation | GUI editor |
| --- | --- | --- | --- |
| `Float(default, min, max, step, decimals)` | float | clamped to [min, max], must be finite | slider + spin box |
| `Int(default, min, max, step)` | int | clamped, **snapped** to `min + k·step` (e.g. `step=2, min=1` → odd kernel sizes) | slider + spin box |
| `Bool(default)` | bool | also accepts "true"/"false"/"1"/"0" | checkbox |
| `Choice(default, choices)` | str | must be one of `choices` | combo box |
| `Str(default)` | str | – | text field |
| `Color(default)` | (b, g, r) | 3 ints clamped to 0..255 (OpenCV order) | color picker |
| `IntRange(default, min, max)` | (lo, hi) | clamped and sorted | two spin boxes |

Every param takes a `description=` that becomes the GUI tooltip. A slider
appears only when the range has at most 10 000 steps.

A `ParamSet` subclass collects params (inheritance works:
`class Params(Parent.Params)`). On an instance, values are read as
attributes and are read-only. `defaults()` returns the values the instance
was created with.

## Global settings: the `pipeline` section

`PipelineSettings` (in `dip/core/pipeline.py`), overridable in
`Pipeline(name, **settings)`:

| Param | Default | Meaning |
| --- | --- | --- |
| `frequency_hz` | 30 | loop frequency; `0` = as fast as possible |
| `timing_window` | 60 | frames averaged by the timing statistics |
| `stats_buffer_s` | 30 | seconds of history the recorder keeps |

## ConfigStore (`dip/config/store.py`)

One store per pipeline. It has a section per stage with params, plus `pipeline`.

- `set(section, name, value)` validates and queues the value as **pending**
  (thread-safe), and returns the validated value. `get()` / `values()` include
  pending values, so the GUI always shows what you typed.
- `apply_pending()` is called by the runner **at the start of each iteration**.
  It swaps each changed section's value dict in one assignment, so a block
  never sees half an update or a value changing mid-frame. While paused,
  edits are applied on the next step.
- `load(path)`: resets everything to defaults, then applies the file.
  - Params missing from the file → their default.
  - Unknown sections, unknown params, or invalid values → skipped, and
    returned as warnings (printed at startup, shown in a dialog in the GUI).
  - The loaded state becomes the "saved" baseline.
- `save(path=None)` writes YAML (block style, param order kept) and becomes
  the new baseline.
- `revert()` reloads the current file. `reset_defaults(section=None)` resets
  one section or all of them.
- `is_dirty()` compares the current values to the baseline (shown as `*` in
  the window title and "● unsaved changes" in the panel).
  `diff_from_defaults()` lists what differs from the code defaults.
- `add_listener(cb)` is called after load/save/reset so views can refresh.

## Files

`main.py` loads `configs/<pipeline>.yaml` when it exists (or `--config PATH`).
Otherwise that path becomes the target of "Save".

```yaml
pipeline:
  frequency_hz: 30.0
  timing_window: 60
  stats_buffer_s: 30.0
cam:
  index: 0
  width: 640
  ...
blur:
  ksize: 7
  sigma: 2.0
```

Sections are keyed by **stage name** (not number), so reordering stages does
not break saved configs. If you run a pipeline with a different source type
(e.g. `--source synthetic` while the file holds camera params), the unmatched
params produce warnings and are otherwise harmless. Keep a separate file and
pass it with `--config`.

## Calibration files

A calibration pipeline can measure values for another pipeline. They are kept in
`configs/calibration/<pipeline>.yaml` (not in git), which looks like a config
file with an extra `info` section (`dip/config/calibration.py`).

`main.py` puts them on top of the normal values: code → `configs/<pipeline>.yaml`
→ calibration. `--no-calibration` skips this. A missing or broken file leaves the
normal values.

`ConfigStore.apply_layer(data)` does the work. The GUI shows the calibrated
values, but `save()` writes the *normal* value of each one, unless it was changed
afterwards. `revert()` puts the calibrated values back. `load()` drops them.

## In the GUI

The **Config** dock shows one collapsible section per stage, in run order with
numbers (`pipeline` first). Each param has a reset button (↺). Each section
has *reset*. The top bar has *Load…*, *Save* (Ctrl+S), *Save as…*, *Revert*
and *Defaults*. Quitting with unsaved changes asks whether to save.
