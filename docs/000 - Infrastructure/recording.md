# Recording statistics

`Recorder` (`dip/recording/recorder.py`) records selected **channels** (see
[measurements.md](measurements.md)) over time, for plots and CSV export.

- **Selection:** `select(channel, on)` and `set_selected([...])`. Only selected
  channels are stored, so recording costs almost nothing.
  `available_channels()` returns every channel seen in any frame so far
  (channels that appear only sometimes, like `blob.centroid.x` when a blob is
  found, stay listed).
- **Feeding:** the runner calls `on_frame(snapshot)` on the worker thread for
  **every** iteration. Each selected channel appends `(t, frame_id, value)`.
  If the channel is missing in that frame, the value is `NaN`, which shows as
  a gap in the plot.
- **History:** samples older than `pipeline.stats_buffer_s` seconds are
  dropped (with a hard cap of 200 000 samples per channel).
- **Reading:** `series(channel) -> (t, values)` returns numpy copies (thread-safe).
- **CSV:** `export_csv(path)` writes one row per frame with columns
  `t, frame_id, <channel>...`. A missing value is an empty cell.
- `clear()` empties the buffers but keeps the selection. *Reset blocks* also
  clears them.

## In the GUI: the Statistics dock

- **Left:** a tree of all channels, grouped by numbered stage (the automatic
  `pipeline` group is collapsed). Check a channel to record and plot it.
- **Right:** one plot per channel, all sharing the x axis (seconds, 0 = now).
  With *Group x/y of a measurement* checked, channels of the same measurement
  (e.g. `blob.centroid.x` and `.y`) share one plot with a legend.
- Hover a plot for a crosshair on all plots and the values at that time.
- *Pause plots* freezes the display (recording continues). *Clear* empties
  the buffers. *Export CSV…* saves the recorded data.
- The recorded channels are saved in presets.
