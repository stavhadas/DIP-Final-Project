"""Overrun diagnostics: which blocks make the loop miss its period?

The runner adds a record for every paced frame: the frames that overran go
into ``overruns``, the on-time ones into ``normal`` (the baseline). For each
block (and for the non-block parts of the frame), the report compares its
time in overrun frames with its time in normal frames. The block whose time
grows most (Δ) is the suspect.

Non-block parts of a frame:
* ``__overhead__``    framework time (config apply, snapshot, recorder)
* ``__late_start__``  the frame started after its scheduled tick (the sleep
                      woke up late, the OS ran something else, the GUI held the GIL)
* ``__other__``       frame time not covered by blocks + overhead
"""
from __future__ import annotations

import csv
import threading
from collections import deque
from pathlib import Path
from typing import Any

from .timing import summarize

OVERHEAD = "__overhead__"
LATE_START = "__late_start__"
OTHER = "__other__"
EXTRA_KEYS = (OVERHEAD, LATE_START, OTHER)
EXTRA_LABELS = {OVERHEAD: "framework overhead", LATE_START: "late start (sleep/OS/GUI)",
                OTHER: "other (unaccounted)"}


def record_value(rec: dict, key: str) -> float:
    if key == OVERHEAD:
        return rec["overhead_ms"]
    if key == LATE_START:
        return rec["start_delay_ms"]
    if key == OTHER:
        return rec["other_ms"]
    return rec["block_ms"].get(key, 0.0)


class OverrunLog:
    def __init__(self, maxlen: int = 500):
        self._lock = threading.Lock()
        self._overruns: deque[dict] = deque(maxlen=maxlen)
        self._normal: deque[dict] = deque(maxlen=maxlen)
        self.frames = 0          # paced frames counted since the last clear
        self.count = 0           # overruns since the last clear
        self._last_frame_id = -1
        self._last_overrun_id: int | None = None

    def add(self, record: dict, overran: bool) -> None:
        with self._lock:
            self.frames += 1
            self._last_frame_id = record["frame_id"]
            if overran:
                self.count += 1
                self._last_overrun_id = record["frame_id"]
                self._overruns.append(record)
            else:
                self._normal.append(record)

    def clear(self) -> None:
        with self._lock:
            self._overruns.clear()
            self._normal.clear()
            self.frames = self.count = 0
            self._last_overrun_id = None

    def records(self) -> tuple[list[dict], list[dict]]:
        with self._lock:
            return list(self._overruns), list(self._normal)

    # ---------------------------------------------------------------- report
    def report(self, order: list[str], numbers: dict[str, str], recent: int = 20,
               groups: dict[str, list[str]] | None = None) -> dict[str, Any]:
        """Compare overrun frames with normal frames, per block and (if any) per group."""
        groups = groups or {}
        overruns, normal = self.records()
        with self._lock:
            frames, count = self.frames, self.count
            last_id, last_over = self._last_frame_id, self._last_overrun_id

        group_of = {s: g for g, stages in groups.items() for s in stages}
        group_index = {g: i + 1 for i, g in enumerate(groups)}

        def label(key: str) -> str:
            if key in EXTRA_LABELS:
                return EXTRA_LABELS[key]
            n = numbers.get(key)
            return f"[{n}] {key}" if n is not None else key

        def group_label(g: str) -> str:
            return f"[{group_index[g]}] {g}"

        def block_value(rec, key):
            return record_value(rec, key)

        def group_value(rec, key):
            if key in groups:
                return sum(rec["block_ms"].get(s, 0.0) for s in groups[key])
            return record_value(rec, key)

        rows, suspects = _analyse([*order, *EXTRA_KEYS], block_value, label, overruns, normal)
        group_rows, group_suspects = (
            _analyse([*groups, *EXTRA_KEYS], group_value,
                     lambda k: EXTRA_LABELS.get(k) or group_label(k), overruns, normal)
            if groups else ([], []))
        for row in rows:
            row["group"] = group_of.get(row["key"])
        for row in group_rows:
            row["group"] = row["key"] if row["key"] in groups else None

        def make_verdict(rows):
            if not overruns or not rows or rows[0]["delta"] is None:
                return None
            top = rows[0]
            return {"key": top["key"], "label": top["label"], "delta": top["delta"],
                    "is_block": top["is_block"], "pct_excess": top["pct_excess"],
                    "group": top["group"],
                    "group_label": group_label(top["group"]) if top["group"] else None}

        def suspect_text(k):
            g = group_of.get(k)
            return f"{label(k)} (in {group_label(g)})" if g else label(k)

        late = summarize(r["late_ms"] for r in overruns)
        return {
            "frames": frames,
            "count": count,
            "pct": 100.0 * count / frames if frames else 0.0,
            "late": late,
            "since_last": (last_id - last_over) if last_over is not None else None,
            "rows": rows,
            "verdict": make_verdict(rows),
            "group_rows": group_rows,
            "group_verdict": make_verdict(group_rows),
            "timing_overrun": self._timing(overruns, order, count, groups),
            "timing_normal": self._timing(normal, order, count, groups),
            "recent": [{
                "frame_id": r["frame_id"], "t": r["t"], "frame_ms": r["frame_ms"],
                "late_ms": r["late_ms"], "period_ms": r["period_ms"],
                "suspect": suspect_text(s),
                "group_suspect": (EXTRA_LABELS.get(gs) or group_label(gs)) if gs else None,
            } for r, s, gs in list(zip(overruns, suspects,
                                       group_suspects or [None] * len(suspects)))[-recent:][::-1]],
        }

    @staticmethod
    def _timing(records: list[dict], order: list[str], overruns: int,
                groups: dict[str, list[str]] | None = None) -> dict | None:
        """Same structure as ``snapshot.timing`` so ``TimingBar`` can draw it."""
        if not records:
            return None
        blocks = {k: s for k in order if (s := summarize(r["block_ms"].get(k, 0.0) for r in records))}
        group_stats = {g: s for g, stages in (groups or {}).items()
                       if (s := summarize(sum(r["block_ms"].get(k, 0.0) for k in stages)
                                          for r in records))}
        extra = []
        late = summarize(r["start_delay_ms"] for r in records)
        if late and late["avg"] > 0.05:
            extra.append((EXTRA_LABELS[LATE_START], late))
        other = summarize(max(r["other_ms"], 0.0) for r in records)
        if other and other["avg"] > 0.05:
            extra.append((EXTRA_LABELS[OTHER], other))
        return {
            "period_ms": records[-1]["period_ms"],
            "blocks": blocks,
            "groups": group_stats,
            "overhead": summarize(r["overhead_ms"] for r in records),
            "extra": extra,
            "fps": None,
            "overruns": overruns,
            "window": len(records),
        }

    def export_csv(self, path: str | Path, order: list[str]) -> Path:
        overruns, _ = self.records()
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        cols = ["frame_id", "t", "period_ms", "frame_ms", "late_ms", "start_delay_ms",
                "overhead_ms", "other_ms"]
        with path.open("w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(cols + [f"{s}_ms" for s in order])
            for r in overruns:
                w.writerow([r[c] for c in cols] + [r["block_ms"].get(s, "") for s in order])
        return path


def _analyse(keys, value, label, overruns, normal):
    """Rows of normal vs overrun averages per key (sorted by Δ) and each overrun's top suspect."""
    avg_normal = {}
    for k in keys:
        st = summarize(value(r, k) for r in normal)
        avg_normal[k] = st["avg"] if st else 0.0
    rows = []
    for k in keys:
        over = summarize(value(r, k) for r in overruns)
        norm = summarize(value(r, k) for r in normal)
        rows.append({
            "key": k, "label": label(k), "is_block": k not in EXTRA_LABELS,
            "avg_normal": norm["avg"] if norm else None,
            "avg_overrun": over["avg"] if over else None,
            "max_overrun": over["max"] if over else None,
            "delta": (over["avg"] - avg_normal[k]) if over else None,
            "top_suspect": 0,
        })
    # per-overrun suspect: the key that grew most vs its normal average
    suspects = [max(keys, key=lambda k: value(r, k) - avg_normal[k]) for r in overruns]
    by_key = {row["key"]: row for row in rows}
    for k in suspects:
        by_key[k]["top_suspect"] += 1
    excess = sum(max(row["delta"] or 0.0, 0.0) for row in rows)
    for row in rows:
        d = max(row["delta"] or 0.0, 0.0)
        row["pct_excess"] = 100.0 * d / excess if excess > 0 else 0.0
    rows.sort(key=lambda row: (row["delta"] is None, -(row["delta"] or 0.0)))
    return rows, suspects
