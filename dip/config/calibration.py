"""Calibration files: values that a calibration pipeline measured for another pipeline.

``configs/calibration/<pipeline>.yaml`` looks like a config file, with an extra
``info`` section. ``main.py`` puts its values on top of the normal config.
"""
from __future__ import annotations

from pathlib import Path

import yaml

from .store import ConfigStore

FOLDER = Path(__file__).resolve().parents[2] / "configs" / "calibration"
INFO = "info"


def calibration_path(pipeline_name: str) -> Path:
    return FOLDER / f"{pipeline_name}.yaml"


def save_calibration(path: Path, values: dict, info: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".tmp")             # a crash never leaves half a file
    temp.write_text(yaml.safe_dump({INFO: info, **values}, sort_keys=False), encoding="utf-8")
    temp.replace(path)


def apply_calibration(store: ConfigStore, path: Path) -> list[str]:
    """Put the calibrated values in the store. Returns messages for the console;
    a missing or broken file leaves the normal values."""
    if not path.is_file():
        return []
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or not isinstance(data.get(INFO), dict):
            raise ValueError("not a calibration file")
    except (OSError, ValueError, yaml.YAMLError) as e:
        return [f"ignored {path}: {e}"]
    info = data.pop(INFO)
    warnings = store.apply_layer(data)
    return [f"using {path.name}: " + ", ".join(f"{k} {v}" for k, v in info.items())] + warnings
