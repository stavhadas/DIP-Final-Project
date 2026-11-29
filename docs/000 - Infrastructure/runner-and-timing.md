# Runner, snapshots and timing

## The worker loop (`dip/core/runner.py`)

`PipelineRunner(pipeline, store=None, recorder=None)` runs the pipeline on a
daemon thread named `pipeline`. `start()` calls every block's `setup()` on
that thread, then loops until `stop()`, then calls `teardown()`.

One iteration (`_tick`):

1. Record the start-to-start **interval** since the previous iteration.
2. `store.apply_pending()`, then read the settings (`timing_window`,
   `stats_buffer_s`). If a reset was requested: `pipeline.reset()`, and clear
   the timing stats, the recorder and the overrun counter.
3. Drain queued GUI events into `ctx.events`. Build `BlockContext(frame_id, t, dt, events)`.
4. `pipeline.run_once(ctx)`, which times every block (`perf_counter_ns`).
5. Add the automatic measurements (`<stage>.time_ms`, `pipeline.*`).
6. Build the `FrameSnapshot` (with flattened channels and the timing summary).
7. `recorder.on_frame(snapshot)`. This runs on the worker thread, so no
   frame is missed even when the GUI is slow.
8. Publish the snapshot (under a lock) and call any `add_callback` callbacks.
9. Record the **overhead** = steps 1–3 + 5–8.

Then **pacing** (`_pace`): with `frequency_hz = f > 0` the loop aims for ticks
at fixed times `t0 + k/f` and sleeps until the next one (in ≤ 50 ms chunks so
`stop()` is responsive). If an iteration ends after the next tick was due, it
counts an **overrun**, and the schedule restarts from now (it does not try
to "catch up"). `frequency_hz = 0` runs free with no sleep.

Controls (thread-safe, used by the GUI):

| Method | Effect |
| --- | --- |
| `pause()` / `resume()` / `toggle_pause()` | stop or continue iterating (the last snapshot stays visible) |
| `step(n=1)` | run exactly n iterations while paused (pending edits apply first) |
| `request_reset()` | `reset()` all blocks at the next iteration |
| `post_event(dict)` | queue a key/mouse event for `ctx.events` |
| `latest()` | the most recent `FrameSnapshot` |
| `run_frames(n, paced=True)` | synchronous run on the calling thread (headless mode, tests) |

## FrameSnapshot (`dip/core/snapshot.py`)

| Field | Content |
| --- | --- |
| `frame_id`, `t` | iteration counter, seconds since start |
| `order`, `numbers` | run order and stage numbers; `snap.label(stage)` → `[3] blur` |
| `outputs` | `{stage: {port: value}}` (read-only arrays) |
| `measurements` | `{stage: {name: Measurement}}`, including `pipeline` |
| `channels` | flat `{channel_id: float}` |
| `block_ms` | this frame's time per block |
| `errors`, `skipped` | tracebacks of failed stages; stages skipped because of them |
| `display` | `(stage, port)` shown in prod |
| `timing` | rolling statistics, see below |

`snap.get(stage, port="image")` and `snap.display_image()` are shortcuts.
A snapshot is never changed after it is published, so the GUI can read it
without locks.

## Timing statistics (`dip/core/timing.py`)

`TimingStats` keeps a rolling window (`pipeline.timing_window` frames) per key
and gives `avg`, `min`, `max`, `p95`, `last` and `n`. Keys: every block name,
every group name (sum of its blocks; group names never clash with stage names), plus

| Key | Meaning |
| --- | --- |
| `__work__` | sum of all block times in an iteration |
| `__overhead__` | framework time (see step 9) |
| `__sleep__` | time slept waiting for the next tick |
| `__interval__` | start-to-start time between iterations (→ fps) |

`snapshot.timing` = `{period_ms, blocks: {stage: stats}, groups: {group: stats},
work, overhead, sleep, interval, fps, overruns, window}`. `period_ms` is `None`
when free-running; `groups` is `{}` for an ungrouped pipeline.

## Reading the timing bar (debug mode, top)

```
| [1] cam 19.3ms |[2]|[3]|[4]| [5] blob 2.9ms |▒ overhead|//// free 8.1ms ////|
0%                                                                         100% = 1/frequency
```

- 100% of the width = one period. Segments are the blocks in run order (each
  has its own color and number), sized by the **average** over the window,
  then the framework overhead (gray), then the **free time** (hatched).
- A segment shows `[n] name  x.x ms` if it fits, else `[n] name`, else just `[n]`.
  Hover any segment for avg/min/max/p95/last and its % of the period.
- **Over budget:** if the blocks plus overhead take longer than the period,
  the bar rescales, a red marker shows where the period ends, the part past it
  is hatched red, and "⚠ over budget +x ms · overruns N" is shown.
- **Free-running** (`frequency_hz = 0`): 100% = the measured loop time, and
  there is no free segment.
- A failed block's segment gets a red outline.
- The line under the bar: `period · used (%) · free · fps · avg over N frames`.
- **Grouped pipelines:** segments are colored by group and numbered `[g.n]`, and
  a bracket above the bar spans each group with `[1] preprocessing  x.x ms`.
  Right-click → *Show per group* (or click a bracket) to draw one segment per
  group; click a group segment to go back. The mode is saved in presets.

## Overruns and overrun diagnostics

An **overrun** is a paced frame that has not finished by its deadline
(its scheduled start + one period). The runner counts it and, rather than
running extra frames to catch up, restarts the schedule from now. One late
frame means a small fps dip.

Causes:
- a block that is sometimes slow (e.g. many contours in one frame);
- a late start: the sleep woke up late, the OS ran something else, or the GUI
  thread held the Python GIL;
- a source that waits for its sensor (camera) when the camera clock drifts
  against ours. A few overruns per hundred frames from this are normal.

**What is recorded** (`dip/core/overruns.py`, `OverrunLog`): for every paced
frame, the runner stores `frame_ms`, every block's time, the overhead, the
**start delay** (how late the frame started vs its scheduled tick), and
`other_ms` (frame time not covered by blocks + overhead). Overrun frames go to
one buffer and on-time frames to another (the last 500 of each), plus
`late_ms` (how far past the deadline). Free-running loops (`frequency_hz = 0`)
and single-stepped frames have no deadline and are not recorded.

**`runner.overrun_report()`** compares, for each block and for the non-block
parts (*framework overhead*, *late start*, *other*):

| Field | Meaning |
| --- | --- |
| `avg_normal` / `avg_overrun` | average time in on-time vs in overrun frames |
| `delta` (Δ) | `avg_overrun − avg_normal`: how much it grows when the loop overruns |
| `max_overrun` | worst time seen in an overrun frame |
| `pct_excess` | this row's share of the total positive Δ |
| `top_suspect` | in how many single overruns this row grew the most vs its normal average |

The rows are sorted by Δ. The top row is the **verdict** ("most likely cause").
The report also has totals (count, % of frames, late avg/max, frames since
the last one), the last 20 overruns, and two `TimingBar`-compatible timing
dicts (overrun frames only, and normal frames).

For a grouped pipeline the report also has `group_rows` and `group_verdict`:
the same analysis with each group's time (the sum of its blocks) in place of
single blocks. Block rows carry their `group`, the block verdict its
`group_label`, and each recent overrun its `group_suspect`. The timing dicts
include `groups`.

`runner.clear_overruns()` resets the counter and the log (Ctrl+R does too).
`runner.overrun_log.export_csv(path, order)` writes one row per overrun frame
with every block's time.

**In the GUI**, click **overruns N** in the status bar or at the right of the
timing bar to open the *Overrun diagnostics* window (it refreshes live at 2 Hz):
- the verdict, e.g. *"Most likely cause: [5] blob, +12.3 ms slower in overrun
  frames (85% of the extra time)"*. If the top row is a non-block part, it
  says the time is spent outside the blocks;
- **two timing bars**: the averages over the overrun frames only (the slow
  part stands out past the red period marker), and over the on-time frames
  for comparison;
- the suspects table and the recent-overruns table;
- *Per group* (grouped pipelines; follows the main timing bar's mode): bars,
  table and verdict analyse whole groups;
- *Freeze*, *Clear*, *Export CSV…*.

Note: a camera source's time includes **waiting for the sensor's next frame**
(the read blocks), so at 30 Hz the camera often takes most of the period.
That is idle waiting, not CPU work.
