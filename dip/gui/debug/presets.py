"""Presets: which stages are shown, overlays, recorded statistics, layout."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

import yaml


@dataclass
class Preset:
    mode: str = "debug"
    selected_stages: list[str] = field(default_factory=list)
    focused_stage: str | None = None
    overlays: list[str] = field(default_factory=list)
    labels: list[str] = field(default_factory=list)
    overlay_target: str = "own"
    central_tab: str = "stages"          # "stages" | "dataflow"
    recorded: list[str] = field(default_factory=list)
    group_plots: bool = True
    collapsed_groups: list[str] = field(default_factory=list)   # sidebar groups folded
    timing_by_group: bool = False        # timing bar: one segment per group
    window_state: str | None = None     # base64 QMainWindow.saveState()

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> tuple["Preset", list[str]]:
        known = {f.name for f in fields(cls)}
        warnings = [f"unknown preset key '{k}' ignored" for k in data if k not in known]
        return cls(**{k: v for k, v in data.items() if k in known}), warnings

    def save(self, path: str | Path) -> Path:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(yaml.safe_dump(self.to_dict(), sort_keys=False), encoding="utf-8")
        return path

    @classmethod
    def load(cls, path: str | Path) -> tuple["Preset", list[str]]:
        data = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
        if not isinstance(data, dict):
            raise ValueError(f"{path}: preset must be a mapping")
        return cls.from_dict(data)
