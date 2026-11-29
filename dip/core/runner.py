"""PipelineRunner: runs the pipeline on a worker thread at a fixed frequency."""
from __future__ import annotations

import threading
import time
import traceback
from collections import deque
from typing import Callable

from dip.config.store import APP_SECTION, ConfigStore
from dip.recording.recorder import Recorder

from .block import BlockContext
from .measurements import Scalar, flatten_channels
from .overruns import OverrunLog
from .pipeline import Pipeline
from .snapshot import FrameSnapshot
from .timing import INTERVAL, OVERHEAD, SLEEP, WORK, TimingStats


class PipelineRunner:
    def __init__(self, pipeline: Pipeline, store: ConfigStore | None = None,
                 recorder: Recorder | None = None):
        self.pipeline = pipeline
        pipeline.validate()
        self.store = store or ConfigStore(pipeline)
        self.recorder = recorder or Recorder()
        self.timing = TimingStats(pipeline.settings.timing_window)

        self._lock = threading.Lock()
        self._latest: FrameSnapshot | None = None
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._paused = False
        self._step_requests = 0
        self._reset_requested = False
        self._events: deque[dict] = deque(maxlen=1000)
        self._callbacks: list[Callable[[FrameSnapshot], None]] = []

        self.frame_id = 0
        self.overruns = 0
        self.overrun_log = OverrunLog()
        self._frame_info: dict | None = None   # this frame's times, for the overrun log
        self.fatal_error: str | None = None
        self._t0 = time.perf_counter()
        self._last_begin: float | None = None
        self._next_tick = 0.0

    # ----------------------------------------------------------------- control
    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="pipeline", daemon=True)
        self._thread.start()

    def stop(self, timeout: float = 5.0) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout)
            self._thread = None

    @property
    def running(self) -> bool:
        return bool(self._thread and self._thread.is_alive())

    @property
    def paused(self) -> bool:
        return self._paused

    def pause(self) -> None:
        self._paused = True

    def resume(self) -> None:
        self._paused = False

    def toggle_pause(self) -> bool:
        self._paused = not self._paused
        return self._paused

    def step(self, n: int = 1) -> None:
        """Run exactly ``n`` iterations while paused."""
        with self._lock:
            self._step_requests += n

    def request_reset(self) -> None:
        self._reset_requested = True

    def clear_overruns(self) -> None:
        """Reset the overrun counter and the diagnostics log."""
        self.overruns = 0
        self.overrun_log.clear()

    def overrun_report(self) -> dict:
        """Diagnostics: block times in overrun frames vs normal frames."""
        pipe = self.pipeline
        return self.overrun_log.report(pipe.order, pipe.numbers,
                                       groups={g.name: list(g.stages) for g in pipe.groups.values()})

    def post_event(self, event: dict) -> None:
        self._events.append(event)

    def add_callback(self, cb: Callable[[FrameSnapshot], None]) -> None:
        """Called on the pipeline thread after each iteration. Keep it cheap."""
        self._callbacks.append(cb)

    def latest(self) -> FrameSnapshot | None:
        with self._lock:
            return self._latest

    # ------------------------------------------------------------------ loop
    def _run(self) -> None:
        try:
            self.pipeline.setup()
        except Exception:
            self.fatal_error = traceback.format_exc()
            print(f"[runner] pipeline setup failed:\n{self.fatal_error}")
            return
        try:
            self._loop()
        except Exception:
            self.fatal_error = traceback.format_exc()
            print(f"[runner] loop crashed:\n{self.fatal_error}")
        finally:
            self.pipeline.teardown()

    def run_frames(self, n: int, paced: bool = True) -> FrameSnapshot | None:
        """Synchronous run (headless mode / tests): setup, n iterations, teardown."""
        self.pipeline.setup()
        try:
            self._loop(max_frames=n, paced=paced)
        finally:
            self.pipeline.teardown()
        return self.latest()

    def _loop(self, max_frames: int | None = None, paced: bool = True) -> None:
        self._next_tick = time.perf_counter()
        done = 0
        while not self._stop.is_set():
            if max_frames is not None and done >= max_frames:
                break
            with self._lock:
                stepping = self._step_requests > 0
                if stepping:
                    self._step_requests -= 1
            if self._paused and not stepping:
                time.sleep(0.01)
                self._next_tick = time.perf_counter()
                self._last_begin = None
                continue
            self._tick()
            done += 1
            if paced and not self._paused:
                self._pace()
            else:
                self._frame_info = None   # stepped / unpaced frames have no deadline

    def _pace(self) -> None:
        f = self.pipeline.settings.frequency_hz
        if f <= 0:                    # free-running: there is no deadline to miss
            self._frame_info = None
            self._next_tick = time.perf_counter()
            self.timing.add(SLEEP, 0.0)
            return
        self._next_tick += 1.0 / f
        now = time.perf_counter()
        overran = self._next_tick < now
        if self._frame_info is not None:
            info, self._frame_info = self._frame_info, None
            info["period_ms"] = 1000.0 / f
            info["late_ms"] = max(0.0, (now - self._next_tick) * 1e3)
            self.overrun_log.add(info, overran)
        if overran:
            self.overruns += 1
            self._next_tick = now     # don't try to catch up, just drop the lost time
            self.timing.add(SLEEP, 0.0)
            return
        t0 = now
        while not self._stop.is_set():
            rem = self._next_tick - time.perf_counter()
            if rem <= 0:
                break
            time.sleep(min(rem, 0.05))
        self.timing.add(SLEEP, (time.perf_counter() - t0) * 1e3)

    def _tick(self) -> None:
        t_begin = time.perf_counter()
        start_delay_ms = max(0.0, (t_begin - self._next_tick) * 1e3)   # vs its scheduled tick
        if self._last_begin is not None:
            self.timing.add(INTERVAL, (t_begin - self._last_begin) * 1e3)
        self._last_begin = t_begin

        self.store.apply_pending(exclude=(APP_SECTION,))   # the app thread applies its own
        settings = self.pipeline.settings
        self.timing.set_window(settings.timing_window)
        self.recorder.buffer_seconds = settings.stats_buffer_s
        if self._reset_requested:
            self._reset_requested = False
            self.pipeline.reset()
            self.timing.clear()
            self.recorder.clear()
            self.clear_overruns()

        events = []
        while self._events:
            events.append(self._events.popleft())
        now = t_begin - self._t0
        latest = self._latest
        dt = now - latest.t if latest else 0.0
        ctx = BlockContext(self.frame_id, now, dt, events)

        t_work0 = time.perf_counter()
        res = self.pipeline.run_once(ctx)
        t_work1 = time.perf_counter()
        work_ms = (t_work1 - t_work0) * 1e3

        for name, ms in res.block_ms.items():
            self.timing.add(name, ms)
            res.measurements.setdefault(name, {})["time_ms"] = Scalar(ms)
        self.timing.add(WORK, work_ms)
        group_ms = {}
        for g in self.pipeline.groups.values():
            ms = sum(res.block_ms.get(n, 0.0) for n in g.stages)
            group_ms[g.name] = ms
            self.timing.add(g.name, ms)          # group names never clash with stage names
            res.measurements[g.name] = {"time_ms": Scalar(ms)}

        summary = self.timing.summary()
        f = settings.frequency_hz
        interval = summary.get(INTERVAL)
        fps = 1000.0 / interval["avg"] if interval and interval["avg"] > 0 else 0.0
        overhead = summary.get(OVERHEAD)
        res.measurements["pipeline"] = {
            "loop_ms": Scalar(work_ms),
            "fps": Scalar(fps),
            "overhead_ms": Scalar(overhead["last"] if overhead else 0.0),
        }
        timing = {
            "period_ms": 1000.0 / f if f > 0 else None,
            "blocks": {n: summary[n] for n in self.pipeline.order if n in summary},
            "groups": {g: summary[g] for g in group_ms if g in summary},
            "work": summary.get(WORK),
            "overhead": overhead,
            "sleep": summary.get(SLEEP),
            "interval": interval,
            "fps": fps,
            "overruns": self.overruns,
            "window": self.timing.window,
        }
        snap = FrameSnapshot(
            frame_id=self.frame_id, t=now, order=self.pipeline.order,
            outputs=res.outputs, measurements=res.measurements,
            channels=flatten_channels(res.measurements), block_ms=res.block_ms,
            errors=res.errors, skipped=res.skipped, display=self.pipeline.display,
            timing=timing, numbers=dict(self.pipeline.numbers),
            groups={g.name: list(g.stages) for g in self.pipeline.groups.values()},
            group_index={g.name: g.index for g in self.pipeline.groups.values()},
            group_ms=group_ms,
        )
        self.recorder.on_frame(snap)
        with self._lock:
            self._latest = snap
        for cb in self._callbacks:
            try:
                cb(snap)
            except Exception:
                traceback.print_exc()
        self.frame_id += 1
        t_end = time.perf_counter()
        overhead_ms = ((t_end - t_work1) + (t_work0 - t_begin)) * 1e3
        self.timing.add(OVERHEAD, overhead_ms)
        frame_ms = (t_end - t_begin) * 1e3
        self._frame_info = {
            "frame_id": snap.frame_id, "t": now, "frame_ms": frame_ms,
            "block_ms": dict(res.block_ms), "overhead_ms": overhead_ms,
            "start_delay_ms": start_delay_ms,
            "other_ms": frame_ms - sum(res.block_ms.values()) - overhead_ms,
        }
