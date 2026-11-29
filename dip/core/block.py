"""Block base class: one building block of the pipeline."""
from __future__ import annotations

from typing import Any

from .measurements import Measurement, as_measurement
from .params import ParamSet


class BlockContext:
    """Per-iteration information handed to ``Block.process``."""

    def __init__(self, frame_id: int, t: float, dt: float, events: list[dict] | None = None):
        self.frame_id = frame_id
        self.t = t              # seconds since the runner started
        self.dt = dt            # seconds since the previous iteration
        self.events = events or []   # GUI input: {"type": "key"|"mouse", ...}
        self._sink: dict[str, Measurement] | None = None

    def measure(self, name: str, value: Any) -> None:
        """Export a measurement (a Measurement, or a plain number -> Scalar)."""
        if "." in name:
            raise ValueError(f"measurement name may not contain '.': {name!r}")
        if self._sink is None:
            raise RuntimeError("ctx.measure() can only be called inside process()")
        self._sink[name] = as_measurement(value)


class Block:
    """Subclass, declare ports and params, implement ``process``.

    ``process(ctx, **inputs)`` receives one keyword argument per input port and
    returns a dict ``{output_port: value}``. A block with a single output may
    return the value directly. Missing outputs become ``None``.

    Do not modify input arrays in place - outputs are marked read-only. Return
    new arrays (or ``.copy()``).
    """

    inputs: tuple[str, ...] = ()
    optional_inputs: tuple[str, ...] = ()
    outputs: tuple[str, ...] = ("image",)

    class Params(ParamSet):
        pass

    def __init__(self, **params):
        self.p = self.Params(**params)
        self.name = type(self).__name__

    def setup(self) -> None:
        """Acquire resources (open the camera...). Called on the pipeline thread."""

    def teardown(self) -> None:
        """Release resources."""

    def reset(self) -> None:
        """Clear state kept between frames (trackers, game state...)."""

    def process(self, ctx: BlockContext, **inputs) -> dict[str, Any] | Any:
        raise NotImplementedError

    def __repr__(self):
        return f"{type(self).__name__}(name={self.name!r})"
