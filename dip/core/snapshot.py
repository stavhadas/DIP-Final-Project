"""Immutable-by-convention result of one pipeline iteration, shared with the GUI."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .measurements import Measurement


@dataclass
class FrameSnapshot:
    frame_id: int
    t: float                                            # seconds since runner start
    order: list[str]                                    # stages in run order
    outputs: dict[str, dict[str, Any]]                  # stage -> port -> value
    measurements: dict[str, dict[str, Measurement]]     # stage -> name -> measurement
    channels: dict[str, float]                          # flat plottable channels
    block_ms: dict[str, float]                          # this frame's block times
    errors: dict[str, str]                              # stage -> traceback text
    skipped: list[str]                                  # stages skipped (upstream failed)
    display: tuple[str, str] | None                     # (stage, port) shown in prod
    timing: dict[str, Any] = field(default_factory=dict)  # rolling stats, see runner
    numbers: dict[str, str] = field(default_factory=dict)  # stage -> "3" / "1.2" (grouped)
    groups: dict[str, list[str]] = field(default_factory=dict)  # group -> stages (ordered; {} = ungrouped)
    group_index: dict[str, int] = field(default_factory=dict)   # group -> 1-based number
    group_ms: dict[str, float] = field(default_factory=dict)    # this frame's time per group

    def get(self, stage: str, port: str = "image") -> Any:
        return self.outputs.get(stage, {}).get(port)

    def label(self, stage: str) -> str:
        """``[3] blur`` / ``[1.3] blur`` - the stage name with its number."""
        n = self.numbers.get(stage)
        if n is None and stage in self.group_index:      # group pseudo-stage (<group>.time_ms)
            return self.group_label(stage)
        return f"[{n}] {stage}" if n is not None else stage

    def group_label(self, group: str) -> str:
        """``[1] preprocessing``."""
        i = self.group_index.get(group)
        return f"[{i}] {group}" if i is not None else group

    def group_of(self, stage: str) -> str | None:
        for g, stages in self.groups.items():
            if stage in stages:
                return g
        return None

    def display_image(self) -> Any:
        if self.display is None:
            return None
        return self.get(*self.display)
