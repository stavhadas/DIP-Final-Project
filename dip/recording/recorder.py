"""Records selected measurement channels over time (fed by the runner thread)."""
from __future__ import annotations

import csv
import math
import threading
from collections import deque
from pathlib import Path

import numpy as np

from dip.core.snapshot import FrameSnapshot


class Recorder:
    def __init__(self, buffer_seconds: float = 30.0, max_samples: int = 200_000):
        self.buffer_seconds = buffer_seconds
        self.max_samples = max_samples
        self._lock = threading.Lock()
        self._selected: list[str] = []
        self._buffers: dict[str, deque] = {}
        self._available: frozenset[str] = frozenset()

    # -------------------------------------------------------------- selection
    def selected(self) -> list[str]:
        with self._lock:
            return list(self._selected)

    def select(self, channel: str, on: bool = True) -> None:
        with self._lock:
            if on and channel not in self._selected:
                self._selected.append(channel)
                self._buffers[channel] = deque(maxlen=self.max_samples)
            elif not on and channel in self._selected:
                self._selected.remove(channel)
                self._buffers.pop(channel, None)

    def set_selected(self, channels: list[str]) -> None:
        with self._lock:
            keep = {c: self._buffers.get(c) or deque(maxlen=self.max_samples) for c in channels}
            self._selected = list(dict.fromkeys(channels))
            self._buffers = keep

    def available_channels(self) -> list[str]:
        with self._lock:
            return sorted(self._available)

    # -------------------------------------------------------------- recording
    def on_frame(self, snap: FrameSnapshot) -> None:
        with self._lock:
            if not self._available.issuperset(snap.channels):
                self._available = self._available | frozenset(snap.channels)
            horizon = snap.t - self.buffer_seconds
            for ch in self._selected:
                buf = self._buffers[ch]
                buf.append((snap.t, snap.frame_id, snap.channels.get(ch, math.nan)))
                while buf and buf[0][0] < horizon:
                    buf.popleft()

    def series(self, channel: str) -> tuple[np.ndarray, np.ndarray]:
        with self._lock:
            buf = list(self._buffers.get(channel, ()))
        if not buf:
            return np.empty(0), np.empty(0)
        arr = np.asarray(buf, dtype=float)
        return arr[:, 0], arr[:, 2]

    def clear(self) -> None:
        with self._lock:
            for buf in self._buffers.values():
                buf.clear()

    def export_csv(self, path: str | Path) -> Path:
        """One row per frame: t, frame_id, then one column per recorded channel."""
        path = Path(path)
        with self._lock:
            channels = list(self._selected)
            rows: dict[int, dict] = {}
            for ch in channels:
                for t, fid, v in self._buffers[ch]:
                    row = rows.setdefault(fid, {"t": t})
                    row[ch] = v
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["t", "frame_id", *channels])
            for fid in sorted(rows):
                row = rows[fid]
                w.writerow([f"{row['t']:.6f}", fid,
                            *("" if math.isnan(row.get(ch, math.nan)) else row[ch] for ch in channels)])
        return path
