"""Rolling timing statistics for blocks and the loop."""
from __future__ import annotations

from collections import deque

# Reserved keys next to the block names.
WORK = "__work__"          # sum of all block process() times
OVERHEAD = "__overhead__"  # framework time: config apply, snapshot, recorder
SLEEP = "__sleep__"        # time slept waiting for the next tick
INTERVAL = "__interval__"  # start-to-start time between iterations


def summarize(values) -> dict[str, float] | None:
    """avg/min/max/p95/last/n of a sequence of ms values (None if empty)."""
    values = list(values)
    if not values:
        return None
    vals = sorted(values)
    n = len(vals)
    return {
        "avg": sum(vals) / n,
        "min": vals[0],
        "max": vals[-1],
        "p95": vals[min(n - 1, int(round(0.95 * (n - 1))))],
        "last": values[-1],
        "n": n,
    }


class RollingStat:
    def __init__(self, window: int):
        self.buf: deque[float] = deque(maxlen=window)

    def add(self, v: float) -> None:
        self.buf.append(v)

    def summary(self) -> dict[str, float] | None:
        return summarize(self.buf)


class TimingStats:
    def __init__(self, window: int = 60):
        self.window = max(1, int(window))
        self._stats: dict[str, RollingStat] = {}

    def set_window(self, window: int) -> None:
        window = max(1, int(window))
        if window == self.window:
            return
        self.window = window
        for key, st in self._stats.items():
            new = RollingStat(window)
            new.buf.extend(st.buf)
            self._stats[key] = new

    def add(self, key: str, ms: float) -> None:
        st = self._stats.get(key)
        if st is None:
            st = self._stats[key] = RollingStat(self.window)
        st.add(ms)

    def get(self, key: str) -> dict[str, float] | None:
        st = self._stats.get(key)
        return st.summary() if st else None

    def summary(self) -> dict[str, dict[str, float]]:
        return {k: s for k, st in self._stats.items() if (s := st.summary()) is not None}

    def clear(self) -> None:
        self._stats.clear()
