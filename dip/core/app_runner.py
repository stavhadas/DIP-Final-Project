"""AppRunner: runs the active app on its own thread, on the latest pipeline result.

The pipeline thread only sets an Event when a new result is published, so it
never waits for the app. If the app is slower than the pipeline it skips
results (it always takes the newest one); nothing is queued.
"""
from __future__ import annotations

import sys
import threading
import time
import traceback
from collections import deque
from dataclasses import dataclass
from typing import Any

from dip.config.store import APP_SECTION

from .app import App, AppContext
from .runner import PipelineRunner
from .timing import TimingStats

UPDATE = "update"
INTERVAL = "interval"


@dataclass
class AppSnapshot:
    tick: int                     # app update counter
    frame_id: int                 # pipeline frame used
    t: float                      # seconds since the app started
    image: Any                    # the app's rendered frame (or None)
    error: str = ""               # traceback of the last update (empty = ok)
    waiting_for: tuple[str, ...] = ()   # required inputs missing in that frame
    ms: float = 0.0               # this update's time
    latency_ms: float = 0.0       # pipeline frame start -> app output
    timing: dict | None = None    # rolling stats: {"update", "interval", "fps"}


class AppRunner:
    def __init__(self, app: App, runner: PipelineRunner):
        self.app = app
        self.runner = runner
        app.validate(runner.pipeline)
        self.timing = TimingStats(60)
        self._new = threading.Event()
        self._stop = threading.Event()
        self._lock = threading.Lock()
        self._latest: AppSnapshot | None = None
        self._events: deque[dict] = deque(maxlen=1000)
        self._reset_requested = False
        self._thread: threading.Thread | None = None
        self._last_logged_error = ""
        self.tick = 0
        self.fatal_error: str | None = None
        runner.add_callback(lambda _snap: self._new.set())   # cheap: never blocks the pipeline

    # ----------------------------------------------------------------- control
    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="app", daemon=True)
        self._thread.start()

    def stop(self, timeout: float = 5.0) -> None:
        self._stop.set()
        self._new.set()
        if self._thread:
            self._thread.join(timeout)
            self._thread = None

    @property
    def running(self) -> bool:
        return bool(self._thread and self._thread.is_alive())

    def latest(self) -> AppSnapshot | None:
        with self._lock:
            return self._latest

    def post_event(self, event: dict) -> None:
        self._events.append(event)

    def request_reset(self) -> None:
        self._reset_requested = True

    # ------------------------------------------------------------------ loop
    def _run(self) -> None:
        try:
            self.app.setup()
        except Exception:
            self.fatal_error = traceback.format_exc()
            print(f"[app] {self.app.name} setup failed:\n{self.fatal_error}", file=sys.stderr)
            return
        try:
            self._loop()
        except Exception:
            self.fatal_error = traceback.format_exc()
            print(f"[app] loop crashed:\n{self.fatal_error}", file=sys.stderr)
        finally:
            try:
                self.app.teardown()
            except Exception:
                traceback.print_exc()

    def _loop(self) -> None:
        t0 = time.perf_counter()
        next_tick = t0
        last_begin = None
        last_frame = -1
        while not self._stop.is_set():
            f = self.app.frequency_hz
            if f > 0:                               # own fixed rate, latest result each tick
                rem = next_tick - time.perf_counter()
                if rem > 0:
                    self._stop.wait(min(rem, 0.05))
                    continue
                next_tick = max(next_tick + 1.0 / f, time.perf_counter())
            else:                                   # once per new pipeline result
                if not self._new.wait(0.1):
                    continue
                self._new.clear()
            snap = self.runner.latest()
            if snap is None or self._stop.is_set():
                continue
            if f <= 0 and snap.frame_id == last_frame:
                continue
            last_frame = snap.frame_id
            begin = time.perf_counter()
            if last_begin is not None:
                self.timing.add(INTERVAL, (begin - last_begin) * 1e3)
            self.update_once(snap, begin - t0, (begin - last_begin) if last_begin else 0.0)
            last_begin = begin

    def update_once(self, snap, t: float = 0.0, dt: float = 0.0) -> AppSnapshot:
        """One app update on ``snap`` (also used directly by tests / headless runs)."""
        store = self.runner.store
        store.apply_pending(only=APP_SECTION)
        if self._reset_requested:
            self._reset_requested = False
            try:
                self.app.reset()
            except Exception:
                traceback.print_exc()
        events = []
        while self._events:
            events.append(self._events.popleft())
        kwargs, waiting = self.app.resolve(snap)
        prev = self.latest()
        image, error = (prev.image if prev else None), ""
        t_start = time.perf_counter()
        if not waiting:
            ctx = AppContext(self.tick, snap.frame_id, t, dt, events, snap)
            try:
                image = self.app.update(ctx, **kwargs)
                self._last_logged_error = ""
            except Exception as e:
                error = traceback.format_exc()
                first = f"{type(e).__name__}: {e}"
                if first != self._last_logged_error:        # log each new error once
                    self._last_logged_error = first
                    print(f"[app] {self.app.name} failed:\n{error}", file=sys.stderr)
        else:
            self._events.extendleft(reversed(events))      # keep input for the next real update
        ms = (time.perf_counter() - t_start) * 1e3
        self.timing.add(UPDATE, ms)
        summary = self.timing.summary()
        interval = summary.get(INTERVAL)
        fps = 1000.0 / interval["avg"] if interval and interval["avg"] > 0 else 0.0
        latency = max(0.0, (time.perf_counter() - self.runner._t0 - snap.t) * 1e3)
        out = AppSnapshot(
            tick=self.tick, frame_id=snap.frame_id, t=t, image=image, error=error,
            waiting_for=tuple(waiting), ms=ms, latency_ms=latency,
            timing={"update": summary.get(UPDATE), "interval": interval, "fps": fps},
        )
        with self._lock:
            self._latest = out
        self.tick += 1
        return out
