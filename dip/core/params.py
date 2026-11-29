"""Typed, validated hyper-parameters.

Declare them on a ``ParamSet`` subclass (usually the nested ``Params`` class of a
Block). Inside a block they are read as attributes: ``self.p.sigma``. They are
read-only there; values change only through the ConfigStore, which swaps the
whole value dict atomically between pipeline iterations.
"""
from __future__ import annotations

import copy
import math
from typing import Any, Sequence


class Param:
    kind = "any"

    def __init__(self, default: Any, description: str = ""):
        self.default = default
        self.description = description
        self.name = ""

    def __set_name__(self, owner, name):
        self.name = name

    def __get__(self, obj, objtype=None):
        if obj is None:
            return self
        return obj._values[self.name]

    def __set__(self, obj, value):
        raise AttributeError(
            f"param '{self.name}' is read-only; change it through the ConfigStore"
        )

    def validate(self, value: Any) -> Any:
        """Coerce/clamp ``value``; raise ValueError if impossible."""
        return value

    def to_yaml(self, value: Any) -> Any:
        if isinstance(value, tuple):
            return list(value)
        return value


class Float(Param):
    kind = "float"

    def __init__(self, default: float, min: float = -1e9, max: float = 1e9,
                 step: float = 0.1, decimals: int = 3, description: str = ""):
        super().__init__(default, description)
        self.min, self.max, self.step, self.decimals = float(min), float(max), float(step), decimals

    def validate(self, value):
        try:
            v = float(value)
        except (TypeError, ValueError):
            raise ValueError(f"{self.name}: expected a number, got {value!r}")
        if not math.isfinite(v):
            raise ValueError(f"{self.name}: value must be finite")
        return min(max(v, self.min), self.max)


class Int(Param):
    kind = "int"

    def __init__(self, default: int, min: int = -10**9, max: int = 10**9,
                 step: int = 1, description: str = ""):
        super().__init__(default, description)
        self.min, self.max, self.step = int(min), int(max), max_(1, int(step))

    def validate(self, value):
        if isinstance(value, bool):
            value = int(value)
        try:
            v = int(round(float(value)))
        except (TypeError, ValueError):
            raise ValueError(f"{self.name}: expected an integer, got {value!r}")
        v = min(max(v, self.min), self.max)
        if self.step > 1:  # snap onto the grid min + k*step (e.g. odd kernel sizes)
            v = self.min + round((v - self.min) / self.step) * self.step
            while v > self.max:
                v -= self.step
        return v


def max_(a, b):
    return a if a > b else b


class Bool(Param):
    kind = "bool"

    def validate(self, value):
        if isinstance(value, str):
            low = value.strip().lower()
            if low in ("true", "1", "yes", "on"):
                return True
            if low in ("false", "0", "no", "off", ""):
                return False
            raise ValueError(f"{self.name}: expected a boolean, got {value!r}")
        return bool(value)


class Choice(Param):
    kind = "choice"

    def __init__(self, default: str, choices: Sequence[str], description: str = ""):
        super().__init__(default, description)
        self.choices = list(choices)
        if default not in self.choices:
            raise ValueError(f"default {default!r} not in choices {self.choices}")

    def validate(self, value):
        if value not in self.choices:
            raise ValueError(f"{self.name}: {value!r} not in {self.choices}")
        return value


class Str(Param):
    kind = "str"

    def validate(self, value):
        return "" if value is None else str(value)


class Color(Param):
    """A BGR color (OpenCV order), stored as a tuple of 3 ints 0..255."""
    kind = "color"

    def validate(self, value):
        try:
            vals = [int(round(float(c))) for c in value]
        except (TypeError, ValueError):
            raise ValueError(f"{self.name}: expected 3 numbers, got {value!r}")
        if len(vals) != 3:
            raise ValueError(f"{self.name}: expected 3 numbers, got {value!r}")
        return tuple(min(max(c, 0), 255) for c in vals)


class IntRange(Param):
    """An inclusive (lo, hi) integer interval, e.g. an HSV hue range."""
    kind = "int_range"

    def __init__(self, default: tuple[int, int], min: int = 0, max: int = 255,
                 description: str = ""):
        super().__init__(tuple(default), description)
        self.min, self.max = int(min), int(max)

    def validate(self, value):
        try:
            lo, hi = (int(round(float(c))) for c in value)
        except (TypeError, ValueError):
            raise ValueError(f"{self.name}: expected [lo, hi], got {value!r}")
        lo, hi = (min(max(c, self.min), self.max) for c in (lo, hi))
        return (lo, hi) if lo <= hi else (hi, lo)


class ParamSet:
    """A group of params. Subclass it and declare ``Param`` class attributes."""

    _params: dict[str, Param] = {}

    def __init_subclass__(cls, **kw):
        super().__init_subclass__(**kw)
        params: dict[str, Param] = {}
        for base in reversed(cls.__mro__[1:]):
            params.update(getattr(base, "_params", {}))
        for key, val in cls.__dict__.items():
            if isinstance(val, Param):
                params[key] = val
        cls._params = params

    def __init__(self, **overrides):
        values = {}
        for name, param in self._params.items():
            values[name] = param.validate(copy.deepcopy(param.default))
        for name, val in overrides.items():
            if name not in self._params:
                raise KeyError(f"{type(self).__qualname__} has no param '{name}'")
            values[name] = self._params[name].validate(val)
        object.__setattr__(self, "_values", values)
        # Values given in code (overrides) are this instance's defaults for "reset".
        object.__setattr__(self, "_defaults", dict(values))

    def __setattr__(self, key, value):
        raise AttributeError("ParamSet values are read-only; use the ConfigStore")

    @classmethod
    def params(cls) -> dict[str, Param]:
        return dict(cls._params)

    def values(self) -> dict[str, Any]:
        return dict(self._values)

    def defaults(self) -> dict[str, Any]:
        return dict(self._defaults)

    def _swap(self, new_values: dict[str, Any]) -> None:
        """Atomically replace all values (called by the ConfigStore)."""
        object.__setattr__(self, "_values", new_values)

    def __repr__(self):
        inner = ", ".join(f"{k}={v!r}" for k, v in self._values.items())
        return f"{type(self).__qualname__}({inner})"
