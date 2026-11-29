"""App: game logic that runs on top of the algo pipeline.

The pipeline publishes results (outputs and measurements). An app reads the
ones it declares, runs the game logic and renders a frame (shown in prod
mode). It runs on its own thread (see ``AppRunner``) and always uses the
latest pipeline result, so a slow or crashing app never disturbs the pipeline.

    @register_app("blob_trail")
    class BlobTrail(App):
        pipeline = "example"                       # pipeline it runs on
        inputs = {"pos": "blob.centroid", "frame": "cam.image"}
        optional_inputs = {"area": "blob.area"}

        def update(self, ctx, pos, frame, area=None):
            return canvas                            # BGR image (or None)
"""
from __future__ import annotations

from typing import Any

from .measurements import Scalar
from .params import ParamSet
from .pipeline import Pipeline, PipelineError, parse_ref
from .snapshot import FrameSnapshot

MISSING = object()


class AppContext:
    """Per-update information handed to ``App.update``."""

    def __init__(self, tick: int, frame_id: int, t: float, dt: float,
                 events: list[dict], snap: FrameSnapshot):
        self.tick = tick            # app update counter
        self.frame_id = frame_id    # pipeline frame these inputs come from
        self.t = t                  # seconds since the app started
        self.dt = dt                # seconds since the previous update
        self.events = events        # keyboard / mouse input since the last update
        self.snap = snap            # the whole pipeline result (anything not declared)


class App:
    """Subclass, declare ``pipeline``, ``inputs`` and params, implement ``update``."""

    app_name: str = ""                       # set by @register_app
    pipeline: str | None = None              # registered pipeline this app runs on
    inputs: dict[str, str] = {}              # update kwarg -> "stage.output" or "stage.measurement"
    optional_inputs: dict[str, str] = {}     # same, but None when missing
    frequency_hz: float = 0.0                # 0 = once per new pipeline result

    class Params(ParamSet):
        pass

    def __init__(self, **params):
        self.p = self.Params(**params)
        self.name = self.app_name or type(self).__name__

    # ------------------------------------------------------------- lifecycle
    def setup(self) -> None:
        """Acquire resources (windows, sound...). Called on the app thread."""

    def teardown(self) -> None:
        """Release resources."""

    def reset(self) -> None:
        """Clear game state."""

    def update(self, ctx: AppContext, **inputs) -> Any:
        """Run the game logic; return a BGR image to show (or None)."""
        raise NotImplementedError

    # ---------------------------------------------------------------- inputs
    def refs(self) -> dict[str, tuple[str, str]]:
        """All declared inputs: kwarg -> (stage, name)."""
        return {k: parse_ref(r) for k, r in {**self.inputs, **self.optional_inputs}.items()}

    def validate(self, pipeline: Pipeline) -> None:
        """Every referenced stage must exist in ``pipeline`` (measurement names are
        only known at run time)."""
        pipeline.validate()
        missing = [f"{k} = {stage}.{name}" for k, (stage, name) in self.refs().items()
                   if stage not in pipeline.nodes]
        if missing:
            raise PipelineError(f"app {self.name!r} needs stages that pipeline {pipeline.name!r} "
                                f"does not have: {', '.join(missing)}")

    def resolve(self, snap: FrameSnapshot) -> tuple[dict[str, Any], list[str]]:
        """Inputs for ``update`` from a snapshot, and the required ones that are missing.

        ``stage.x`` is the output port ``x`` if the stage has one, else its
        measurement ``x`` (a ``Scalar`` arrives as its float value)."""
        kwargs, waiting = {}, []
        optional = set(self.optional_inputs)
        for key, (stage, name) in self.refs().items():
            outs = snap.outputs.get(stage)
            if outs is not None and name in outs:
                v = outs[name]
            else:
                v = snap.measurements.get(stage, {}).get(name, MISSING)
                if isinstance(v, Scalar):
                    v = v.value                     # plain numbers arrive as numbers
            if v is MISSING or v is None:
                if key in optional:
                    v = None
                else:
                    waiting.append(f"{stage}.{name}")
                    continue
            kwargs[key] = v
        return kwargs, waiting

    def __repr__(self):
        return f"{type(self).__name__}(name={self.name!r}, pipeline={self.pipeline!r})"
