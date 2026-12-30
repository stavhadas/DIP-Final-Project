"""Pipeline: a DAG of named blocks wired by ``"stage.port"`` references."""
from __future__ import annotations

import re
import sys
import time
import traceback
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from .block import Block, BlockContext
from .measurements import Measurement
from .params import Float, Int, ParamSet

_NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
RESERVED_STAGES = {"pipeline", "app"}


class PipelineSettings(ParamSet):
    """Global settings; appear as the ``pipeline`` section of the config."""
    frequency_hz = Float(30.0, min=0, max=500, step=1, decimals=1,
                         description="Loop frequency in Hz (0 = as fast as possible)")
    timing_window = Int(60, min=1, max=5000,
                        description="Number of frames averaged by the timing bar")
    stats_buffer_s = Float(30.0, min=1, max=3600, step=5, decimals=0,
                           description="Seconds of history kept for recorded statistics")


class PipelineError(Exception):
    pass


@dataclass
class Node:
    name: str
    block: Block
    bindings: dict[str, tuple[str, str]]   # input port -> (stage, port)
    group: str | None = None


@dataclass
class Group:
    """A named, ordered phase of the pipeline (e.g. ``preprocessing``)."""
    name: str
    index: int                                    # 1-based, declaration order
    description: str = ""
    stages: list[str] = field(default_factory=list)   # run order (after validate)

    @property
    def label(self) -> str:
        return f"[{self.index}] {self.name}"


@dataclass
class RunResult:
    outputs: dict[str, dict[str, Any]] = field(default_factory=dict)
    measurements: dict[str, dict[str, Measurement]] = field(default_factory=dict)
    block_ms: dict[str, float] = field(default_factory=dict)
    errors: dict[str, str] = field(default_factory=dict)
    skipped: list[str] = field(default_factory=list)


def stage_label(stage: str, numbers: dict[str, str]) -> str:
    """``[3] blur`` / ``[1.2] blur`` if the stage has a number, else the plain name."""
    n = numbers.get(stage)
    return f"[{n}] {stage}" if n is not None else stage


def number_key(number: str | None) -> tuple:
    """Sort key for stage numbers: ``"2"`` < ``"10"``, ``"1.3"`` < ``"2.1"``; None last."""
    if number is None:
        return (10**9,)
    return tuple(int(x) for x in str(number).split("."))


def parse_ref(ref: str) -> tuple[str, str]:
    """``"stage.port"`` -> (stage, port); bare ``"stage"`` means port ``image``."""
    parts = ref.split(".")
    if len(parts) == 1:
        return parts[0], "image"
    if len(parts) == 2:
        return parts[0], parts[1]
    raise PipelineError(f"bad reference {ref!r}; expected 'stage.port'")


class Pipeline:
    def __init__(self, name: str, readonly_outputs: bool = True, **settings):
        self.name = name
        self.readonly_outputs = readonly_outputs
        self.settings = PipelineSettings(**settings)
        self.start_mode = "debug"                  # view that main.py opens: "debug" or "prod"
        self.nodes: dict[str, Node] = {}
        self.display: tuple[str, str] | None = None
        self._order: list[str] | None = None
        self.numbers: dict[str, str] = {}          # stage -> "3" or "1.2" (grouped)
        self.groups: dict[str, Group] = {}         # declaration order
        self.group_of: dict[str, str] = {}         # stage -> group name
        self._current_group: str | None = None
        self._last_logged_error: dict[str, str] = {}

    # ---------------------------------------------------------------- building
    def add(self, name: str, block: Block, **bindings: str) -> Block:
        if not _NAME_RE.match(name):
            raise PipelineError(f"stage name {name!r} must be a Python identifier")
        if name in RESERVED_STAGES:
            raise PipelineError(f"stage name {name!r} is reserved")
        if name in self.nodes:
            raise PipelineError(f"duplicate stage name {name!r}")
        allowed = set(block.inputs) | set(block.optional_inputs)
        parsed = {}
        for port, ref in bindings.items():
            if port not in allowed:
                raise PipelineError(
                    f"{name}: {type(block).__name__} has no input '{port}' (inputs: {sorted(allowed)})")
            parsed[port] = parse_ref(ref)
        if name in self.groups:
            raise PipelineError(f"stage name {name!r} is already a group name")
        block.name = name
        self.nodes[name] = Node(name, block, parsed, self._current_group)
        self._order = None
        return block

    @contextmanager
    def group(self, name: str, description: str = ""):
        """Stages added inside ``with p.group("name"):`` belong to that group.

        Groups run in the order they are first declared; a stage may only use
        outputs of its own or earlier groups. Re-entering a group appends to it.
        """
        if self._current_group is not None:
            raise PipelineError(f"group {name!r} opened inside group {self._current_group!r}; "
                                f"groups cannot be nested")
        if not _NAME_RE.match(name):
            raise PipelineError(f"group name {name!r} must be a Python identifier")
        if name in RESERVED_STAGES:
            raise PipelineError(f"group name {name!r} is reserved")
        if name in self.nodes:
            raise PipelineError(f"group name {name!r} is already a stage name")
        g = self.groups.get(name)
        if g is None:
            g = self.groups[name] = Group(name, len(self.groups) + 1, description)
        elif description and not g.description:
            g.description = description
        self._current_group = name
        self._order = None
        try:
            yield g
        finally:
            self._current_group = None

    def set_display(self, ref: str) -> None:
        self.display = parse_ref(ref)

    # -------------------------------------------------------------- validation
    def validate(self) -> list[str]:
        for node in self.nodes.values():
            for port in node.block.inputs:
                if port not in node.bindings:
                    raise PipelineError(f"{node.name}: required input '{port}' is not connected")
            for port, (stage, out) in node.bindings.items():
                if stage not in self.nodes:
                    raise PipelineError(f"{node.name}.{port}: unknown stage '{stage}'")
                if out not in self.nodes[stage].block.outputs:
                    raise PipelineError(f"{node.name}.{port}: stage '{stage}' has no output '{out}'")
        if self.groups:
            loose = [n.name for n in self.nodes.values() if n.group is None]
            if loose:
                raise PipelineError(f"stage {loose[0]!r} is not in a group (when a pipeline uses "
                                    f"groups, every stage must be in one)")
            for node in self.nodes.values():
                gi = self.groups[node.group].index
                for port, (stage, out) in node.bindings.items():
                    src = self.groups[self.nodes[stage].group]
                    if src.index > gi:
                        raise PipelineError(
                            f"{node.name} ([{gi}] {node.group}) uses {stage}.{out} from later "
                            f"group {src.label}; groups run in order")
            order = []
            for g in self.groups.values():
                g.stages = self._kahn([n for n in self.nodes if self.nodes[n].group == g.name],
                                      placed=set(order))
                order += g.stages
            self.numbers = {s: f"{self.groups[self.nodes[s].group].index}.{i + 1}"
                            for g in self.groups.values() for i, s in enumerate(g.stages)}
            self.group_of = {n: node.group for n, node in self.nodes.items()}
        else:
            order = self._kahn(list(self.nodes), placed=set())
            self.numbers = {name: str(i + 1) for i, name in enumerate(order)}
            self.group_of = {}
        if self.display is None and order:
            last = self.nodes[order[-1]].block
            self.display = (order[-1], last.outputs[0]) if last.outputs else None
        elif self.display is not None:
            stage, port = self.display
            if stage not in self.nodes or port not in self.nodes[stage].block.outputs:
                raise PipelineError(f"display reference {stage}.{port} does not exist")
        self._order = order
        return order

    def _kahn(self, names: list[str], placed: set[str]) -> list[str]:
        """Topological order of ``names`` (Kahn), keeping insertion order where possible."""
        order: list[str] = []
        placed = set(placed)
        remaining = list(names)
        while remaining:
            for name in remaining:
                deps = {s for s, _ in self.nodes[name].bindings.values()}
                if deps <= placed:
                    order.append(name)
                    placed.add(name)
                    remaining.remove(name)
                    break
            else:
                raise PipelineError(f"cycle detected among stages {remaining}")
        return order

    @property
    def order(self) -> list[str]:
        if self._order is None:
            self.validate()
        return list(self._order)

    def number(self, stage: str) -> str | None:
        """``"3"`` (run position) or ``"1.2"`` (group 1, 2nd stage) when grouped."""
        if self._order is None:
            self.validate()
        return self.numbers.get(stage)

    def label(self, stage: str) -> str:
        """Display name with its number, e.g. ``[3] blur`` or ``[1.3] blur``."""
        return stage_label(stage, self.numbers if self._order is not None else {})

    def group_label(self, group: str) -> str:
        """``[1] preprocessing``."""
        g = self.groups.get(group)
        return g.label if g else group

    # --------------------------------------------------------------- lifecycle
    def setup(self) -> None:
        done = []
        try:
            for name in self.order:
                self.nodes[name].block.setup()
                done.append(name)
        except Exception:
            for name in reversed(done):
                try:
                    self.nodes[name].block.teardown()
                except Exception:
                    pass
            raise

    def teardown(self) -> None:
        for name in reversed(self.order):
            try:
                self.nodes[name].block.teardown()
            except Exception:
                traceback.print_exc()

    def reset(self) -> None:
        for name in self.order:
            try:
                self.nodes[name].block.reset()
            except Exception:
                traceback.print_exc()

    # ------------------------------------------------------------------ running
    def run_once(self, ctx: BlockContext) -> RunResult:
        res = RunResult()
        failed: set[str] = set()
        for name in self.order:
            node = self.nodes[name]
            block = node.block
            kwargs = {}
            blocked = False
            for port, (stage, out) in node.bindings.items():
                if stage in failed:
                    if port in block.inputs:
                        blocked = True
                        break
                    kwargs[port] = None
                else:
                    kwargs[port] = res.outputs[stage].get(out)
            if blocked:
                res.skipped.append(name)
                failed.add(name)
                continue

            sink: dict[str, Measurement] = {}
            ctx._sink = sink
            t0 = time.perf_counter_ns()
            try:
                out = block.process(ctx, **kwargs)
                if not isinstance(out, dict):
                    if len(block.outputs) != 1:
                        raise PipelineError(
                            f"{type(block).__name__}.process must return a dict of {block.outputs}")
                    out = {block.outputs[0]: out}
                outputs = {port: out.get(port) for port in block.outputs}
                if self.readonly_outputs:
                    for v in outputs.values():
                        if isinstance(v, np.ndarray):
                            v.flags.writeable = False
                res.outputs[name] = outputs
                self._last_logged_error.pop(name, None)
            except Exception as e:
                tb = traceback.format_exc()
                res.errors[name] = tb
                failed.add(name)
                first = f"{type(e).__name__}: {e}"
                if self._last_logged_error.get(name) != first:  # log each new error once
                    self._last_logged_error[name] = first
                    print(f"[pipeline] stage {self.label(name)} failed:\n{tb}", file=sys.stderr)
            finally:
                res.block_ms[name] = (time.perf_counter_ns() - t0) / 1e6
                ctx._sink = None
            res.measurements[name] = sink
        return res
