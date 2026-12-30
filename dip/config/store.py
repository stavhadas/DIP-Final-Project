"""ConfigStore: all tunable values of a pipeline, live-editable and saved as YAML.

Layout of the YAML file::

    pipeline:            # global PipelineSettings
      frequency_hz: 30
    blur:                # one section per stage that has params
      sigma: 1.5
    app:                 # the active app's params (if any)
      trail: 30

GUI edits go into a thread-safe *pending* dict; the runner calls
``apply_pending()`` at the start of each iteration, so a block never sees a
value change in the middle of a frame.
"""
from __future__ import annotations

import threading
from pathlib import Path
from typing import Any, Callable

import yaml

from dip.core.params import Param, ParamSet

APP_SECTION = "app"      # config section of the active app's params


class ConfigStore:
    def __init__(self, pipeline, app=None):
        self._sections: dict[str, ParamSet] = {"pipeline": pipeline.settings}
        for name, node in pipeline.nodes.items():
            if node.block.p.params():
                self._sections[name] = node.block.p
        if app is not None and app.p.params():
            self._sections[APP_SECTION] = app.p      # applied by the app thread
        self._lock = threading.Lock()
        self._pending: dict[str, dict[str, Any]] = {}
        self._listeners: list[Callable[[], None]] = []
        self._layer: dict[tuple[str, str], tuple[Any, Any]] = {}   # calibrated: (normal, calibrated)
        self._layer_data: dict = {}
        self.path: Path | None = None
        self._saved = self.to_dict()

    # ------------------------------------------------------------------ access
    def sections(self) -> dict[str, ParamSet]:
        return dict(self._sections)

    def params(self, section: str) -> dict[str, Param]:
        return self._sections[section].params()

    def get(self, section: str, name: str) -> Any:
        with self._lock:
            pend = self._pending.get(section, {})
            if name in pend:
                return pend[name]
            return self._sections[section]._values[name]

    def values(self, section: str) -> dict[str, Any]:
        with self._lock:
            return {**self._sections[section]._values, **self._pending.get(section, {})}

    def defaults(self, section: str) -> dict[str, Any]:
        return self._sections[section].defaults()

    def set(self, section: str, name: str, value: Any, notify: bool = False) -> Any:
        """Validate and queue a change; returns the validated value."""
        if section not in self._sections:
            raise KeyError(f"unknown config section {section!r}")
        params = self._sections[section].params()
        if name not in params:
            raise KeyError(f"section {section!r} has no param {name!r}")
        v = params[name].validate(value)
        with self._lock:
            self._pending.setdefault(section, {})[name] = v
        if notify:
            self._notify()
        return v

    def apply_pending(self, only: str | None = None, exclude: tuple[str, ...] = ()) -> bool:
        """Swap pending values in (called between iterations).

        The pipeline runner applies everything except the ``app`` section; the
        app runner applies ``only="app"`` before each update. So neither sees a
        value change in the middle of its own iteration.
        """
        with self._lock:
            keys = [k for k in self._pending
                    if (only is None or k == only) and k not in exclude]
            pending = {k: self._pending.pop(k) for k in keys}
            for section, changes in pending.items():
                ps = self._sections[section]
                ps._swap({**ps._values, **changes})
        return bool(pending)

    # ---------------------------------------------------------- serialization
    def to_dict(self) -> dict[str, dict[str, Any]]:
        out = {}
        for section, ps in self._sections.items():
            params = ps.params()
            vals = self.values(section)
            out[section] = {k: params[k].to_yaml(v) for k, v in vals.items()}
        return out

    def is_dirty(self) -> bool:
        return self.to_dict() != self._saved

    def diff_from_defaults(self) -> dict[str, dict[str, Any]]:
        out = {}
        for section, ps in self._sections.items():
            params, d = ps.params(), ps.defaults()
            changed = {k: params[k].to_yaml(v) for k, v in self.values(section).items() if v != d[k]}
            if changed:
                out[section] = changed
        return out

    def load(self, path: str | Path) -> list[str]:
        """Load a YAML file. Params missing from the file go back to their
        defaults; unknown/invalid entries are skipped. Returns warnings."""
        path = Path(path)
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        if not isinstance(data, dict):
            raise ValueError(f"{path}: top level must be a mapping")
        self.reset_defaults(notify=False)
        self._layer, self._layer_data = {}, {}
        warnings = self._set_all(data)
        self.path = path
        self._saved = self.to_dict()
        self._notify()
        return warnings

    def _set_all(self, data: dict) -> list[str]:
        """Queue all the values of a loaded file; returns warnings."""
        warnings: list[str] = []
        for section, vals in data.items():
            if section not in self._sections:
                warnings.append(f"unknown section '{section}' ignored")
                continue
            if not isinstance(vals, dict):
                warnings.append(f"section '{section}' is not a mapping; ignored")
                continue
            params = self._sections[section].params()
            for name, v in vals.items():
                if name not in params:
                    warnings.append(f"unknown param '{section}.{name}' ignored")
                    continue
                try:
                    self.set(section, name, v)
                except ValueError as e:
                    warnings.append(f"{section}.{name}: {e}")
        return warnings

    def apply_layer(self, data: dict) -> list[str]:
        """Put values (e.g. a calibration) on top of the normal ones, without making
        them part of the config: ``save`` writes the normal value of each, unless
        it was changed afterwards. Call it right after loading."""
        before = {s: self.values(s) for s in self._sections}
        warnings = self._set_all(data)
        self._layer_data = data
        self._layer = {(s, k): (before[s][k], self.get(s, k))
                       for s, vals in data.items() if s in self._sections and isinstance(vals, dict)
                       for k in vals if k in before[s]}
        self._saved = self.to_dict()
        self._notify()
        return warnings

    def save(self, path: str | Path | None = None) -> Path:
        path = Path(path) if path else self.path
        if path is None:
            raise ValueError("no path given and no file loaded")
        current = self.to_dict()
        data = {s: dict(vals) for s, vals in current.items()}
        for (s, k), (normal, layered) in self._layer.items():
            if self.get(s, k) == layered:
                data[s][k] = self.params(s)[k].to_yaml(normal)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(yaml.safe_dump(data, sort_keys=False, default_flow_style=False),
                        encoding="utf-8")
        self.path = path
        self._saved = current
        self._notify()
        return path

    def revert(self) -> list[str]:
        layer = self._layer_data
        warnings = []
        if self.path and self.path.exists():
            warnings = self.load(self.path)
        else:
            self.reset_defaults()
        if layer:
            self.apply_layer(layer)             # its warnings were shown at the start
        return warnings

    def reset_defaults(self, section: str | None = None, notify: bool = True) -> None:
        sections = [section] if section else list(self._sections)
        for sec in sections:
            for name, v in self._sections[sec].defaults().items():
                self.set(sec, name, v)
        if notify:
            self._notify()

    # -------------------------------------------------------------- listeners
    def add_listener(self, cb: Callable[[], None]) -> None:
        """Called after load/save/reset (bulk changes) so views can refresh."""
        self._listeners.append(cb)

    def _notify(self) -> None:
        for cb in list(self._listeners):
            cb()
