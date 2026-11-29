"""Dataflow view: a diagram of the pipeline DAG.

Each stage is a node showing what it receives (inputs, with the stage/port they
come from), what it outputs (with the live shape/dtype of each value), and the
measurements it publishes. Edges run from an output port to the input ports
that consume it. Data flows left -> right; column = longest path from a source.

Mouse: wheel = zoom, drag = pan, double-click background = fit,
double-click a node = show/hide that stage in the Stages tab.
"""
from __future__ import annotations

from typing import Any

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import (QBrush, QColor, QFont, QFontMetrics, QPainter, QPainterPath,
                           QPainterPathStroker, QPen, QPolygonF)
from PySide6.QtWidgets import (QGraphicsItem, QGraphicsPathItem, QGraphicsScene,
                               QGraphicsView)

from dip.core.pipeline import Pipeline
from dip.core.snapshot import FrameSnapshot

from .. import theme

W = 340.0          # node width
ROW = 18.0         # text row height
HEAD = 42.0        # header height
PAD = 8.0
COL_GAP = 90.0
ROW_GAP = 28.0
BAND_GAP = 60.0    # vertical gap between wrapped bands of a long chain
DOT = 5.0
AUTO_MEASUREMENTS = {"time_ms"}     # added by the runner to every stage


def describe(v: Any) -> str:
    if v is None:
        return "None"
    if isinstance(v, np.ndarray):
        return f"{'×'.join(str(s) for s in v.shape)} {v.dtype}"
    return type(v).__name__


def _label(stage: str, numbers: dict[str, int]) -> str:
    n = numbers.get(stage)
    return f"[{n}] {stage}" if n is not None else stage


class NodeItem(QGraphicsItem):
    def __init__(self, stage: str, pipeline: Pipeline, consumers: dict[str, list[str]]):
        super().__init__()
        node = pipeline.nodes[stage]
        block = node.block
        nums = pipeline.numbers
        self.stage = stage
        self.number = nums[stage]
        self.title = _label(stage, nums)
        self.block_type = type(block).__name__
        self.color = QColor(theme.series_color(self.number - 1))
        # inputs: (port, optional, "from" text)
        self.inputs: list[tuple[str, bool, str]] = []
        for port in (*block.inputs, *block.optional_inputs):
            src = node.bindings.get(port)
            frm = f"{_label(src[0], nums)}.{src[1]}" if src else "— not connected"
            self.inputs.append((port, port in block.optional_inputs, frm))
        self.outputs: list[str] = list(block.outputs)
        self.consumers = consumers            # "port" -> ["[3] blur.image", ...]
        self.is_display = pipeline.display is not None and pipeline.display[0] == stage
        self.publishes: dict[str, str] = {}   # measurement name -> type
        self.shapes: dict[str, str] = {}
        self.avg_ms: float | None = None
        self.error = ""
        self.skipped = False
        self.setAcceptHoverEvents(True)
        self.setCursor(Qt.PointingHandCursor)
        self.font = QFont()
        self.bold = QFont()
        self.bold.setBold(True)
        self._update_tooltip()

    # ---------------------------------------------------------------- geometry
    def port_rows(self) -> int:
        return max(len(self.inputs), len(self.outputs), 1)

    def height(self) -> float:
        h = HEAD + self.port_rows() * ROW * 2 + PAD
        if self.publishes:
            h += ROW + len(self.publishes) * ROW + PAD / 2
        return h + ROW + PAD

    def boundingRect(self) -> QRectF:
        return QRectF(-DOT, 0, W + 2 * DOT, self.height())

    def _row_y(self, i: int) -> float:
        # every port takes two rows: name + detail
        return HEAD + i * ROW * 2 + ROW * 0.5

    def in_port_pos(self, port: str) -> QPointF:
        i = next(k for k, p in enumerate(self.inputs) if p[0] == port)
        return self.mapToScene(QPointF(0, self._row_y(i)))

    def out_port_pos(self, port: str) -> QPointF:
        return self.mapToScene(QPointF(W, self._row_y(self.outputs.index(port))))

    # --------------------------------------------------------------- painting
    def paint(self, p: QPainter, _opt, _w=None):
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setOpacity(0.45 if self.skipped else 1.0)
        body = QRectF(0, 0, W, self.height())
        border = QColor(theme.CRITICAL) if self.error else QColor(theme.AXIS)
        p.setPen(QPen(border, 2 if self.error else 1))
        p.setBrush(QColor(theme.PANEL))
        p.drawRoundedRect(body, 6, 6)
        # stage color strip
        p.setPen(Qt.NoPen)
        p.setBrush(self.color)
        p.drawRoundedRect(QRectF(0, 0, W, 5), 2, 2)

        fm = QFontMetrics(self.font)
        # header
        p.setFont(self.bold)
        p.setPen(QColor(theme.TEXT))
        p.drawText(QRectF(PAD, 8, W - 2 * PAD, ROW), Qt.AlignLeft | Qt.AlignVCenter, self.title)
        p.setFont(self.font)
        p.setPen(QColor(theme.TEXT_2))
        sub = self.block_type + ("   ▶ display" if self.is_display else "")
        p.drawText(QRectF(PAD, 8 + ROW, W - 2 * PAD, ROW), Qt.AlignLeft | Qt.AlignVCenter, sub)
        if self.error:
            p.setPen(QColor(theme.CRITICAL))
            p.drawText(QRectF(PAD, 8, W - 2 * PAD, ROW), Qt.AlignRight | Qt.AlignVCenter, "⚠ error")
        elif self.skipped:
            p.drawText(QRectF(PAD, 8, W - 2 * PAD, ROW), Qt.AlignRight | Qt.AlignVCenter, "skipped")

        half = W / 2 - PAD
        # inputs (left)
        for i, (port, optional, frm) in enumerate(self.inputs):
            y = self._row_y(i)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(theme.TEXT_2) if frm.startswith("—") else QColor(theme.TEXT))
            p.drawEllipse(QPointF(0, y), DOT, DOT)
            p.setPen(QColor(theme.TEXT))
            p.drawText(QRectF(PAD + 4, y - ROW / 2, half, ROW), Qt.AlignLeft | Qt.AlignVCenter,
                       port + ("  (optional)" if optional else ""))
            p.setPen(QColor(theme.TEXT_2))
            p.drawText(QRectF(PAD + 4, y + ROW / 2, half, ROW), Qt.AlignLeft | Qt.AlignVCenter,
                       fm.elidedText("← " + frm, Qt.ElideRight, int(half)))
        # outputs (right)
        for i, port in enumerate(self.outputs):
            y = self._row_y(i)
            p.setPen(Qt.NoPen)
            p.setBrush(self.color)
            p.drawEllipse(QPointF(W, y), DOT, DOT)
            p.setPen(QColor(theme.TEXT))
            p.drawText(QRectF(W / 2, y - ROW / 2, half - 4, ROW), Qt.AlignRight | Qt.AlignVCenter, port)
            p.setPen(QColor(theme.TEXT_2))
            detail = self.shapes.get(port, "…")
            p.drawText(QRectF(W / 2, y + ROW / 2, half - 4, ROW), Qt.AlignRight | Qt.AlignVCenter,
                       fm.elidedText(detail, Qt.ElideLeft, int(half - 4)))

        y = HEAD + self.port_rows() * ROW * 2
        if self.publishes:
            p.setPen(QColor(theme.GRID))
            p.drawLine(QPointF(PAD, y + 2), QPointF(W - PAD, y + 2))
            p.setPen(QColor(theme.TEXT_2))
            p.drawText(QRectF(PAD, y + 4, W, ROW), Qt.AlignLeft | Qt.AlignVCenter, "publishes")
            y += ROW + 4
            p.setPen(QColor(theme.TEXT))
            for name, kind in self.publishes.items():
                p.drawText(QRectF(PAD + 8, y, W - 2 * PAD, ROW), Qt.AlignLeft | Qt.AlignVCenter,
                           f"• {name}  ({kind})")
                y += ROW
            y += PAD / 2
        p.setPen(QColor(theme.TEXT_2))
        ms = f"avg {self.avg_ms:.2f} ms" if self.avg_ms is not None else "avg — ms"
        p.drawText(QRectF(PAD, y + 2, W - 2 * PAD, ROW), Qt.AlignRight | Qt.AlignVCenter, ms)

    # ------------------------------------------------------------------- data
    def set_state(self, snap: FrameSnapshot) -> bool:
        """Update live info; returns True if the node's size changed."""
        grew = False
        for name, m in snap.measurements.get(self.stage, {}).items():
            if name not in AUTO_MEASUREMENTS and name not in self.publishes:
                self.publishes[name] = type(m).__name__
                grew = True
        outs = snap.outputs.get(self.stage)
        if outs is not None:
            self.shapes = {port: describe(outs.get(port)) for port in self.outputs}
        st = snap.timing.get("blocks", {}).get(self.stage)
        self.avg_ms = st["avg"] if st else None
        self.error = snap.errors.get(self.stage, "")
        self.skipped = self.stage in snap.skipped
        if grew:
            self.prepareGeometryChange()
        self._update_tooltip()
        self.update()
        return grew

    def _update_tooltip(self):
        lines = [f"<b>{self.title}</b> · {self.block_type}"]
        lines.append("<br><b>receives</b>")
        for port, optional, frm in self.inputs or [("—", False, "nothing (source)")]:
            lines.append(f"&nbsp;&nbsp;{port}{' (optional)' if optional else ''} ← {frm}")
        lines.append("<br><b>outputs</b>")
        for port in self.outputs:
            to = ", ".join(self.consumers.get(port, [])) or "no stage"
            lines.append(f"&nbsp;&nbsp;{port} [{self.shapes.get(port, '?')}] → {to}")
        if self.publishes:
            lines.append("<br><b>publishes</b>")
            lines += [f"&nbsp;&nbsp;{n} ({k})" for n, k in self.publishes.items()]
        if self.error:
            last = self.error.strip().splitlines()[-1]
            lines.append(f"<br><span style='color:{theme.CRITICAL}'>error: {last}</span>")
        lines.append("<br><i>double-click: show/hide in Stages</i>")
        self.setToolTip("<br>".join(lines))


class EdgeItem(QGraphicsPathItem):
    def __init__(self, src: NodeItem, src_port: str, dst: NodeItem, dst_port: str):
        super().__init__()
        self.src, self.src_port, self.dst, self.dst_port = src, src_port, dst, dst_port
        self.color = src.color
        self.setPen(QPen(self.color, 2))
        self.setZValue(-1)
        self.setAcceptHoverEvents(True)
        self._hover = False
        self.update_path()

    def text(self) -> str:
        shape = self.src.shapes.get(self.src_port, "?")
        return f"{self.src.title}.{self.src_port} → {self.dst.title}.{self.dst_port}  [{shape}]"

    def update_path(self):
        a, b = self.src.out_port_pos(self.src_port), self.dst.in_port_pos(self.dst_port)
        path = QPainterPath(a)
        end = QPointF(b.x() - 8, b.y())
        if b.x() > a.x() + 20:                      # normal left -> right edge
            dx = max(50.0, abs(b.x() - a.x()) * 0.5)
            path.cubicTo(QPointF(a.x() + dx, a.y()), QPointF(b.x() - dx, b.y()), end)
        else:                                       # wraps to the next band: route through the gap
            gap_y = self.dst.scenePos().y() - BAND_GAP / 2
            r, x_out, x_in = 14.0, a.x() + COL_GAP / 2, b.x() - COL_GAP / 2
            path.lineTo(x_out - r, a.y())
            path.quadTo(QPointF(x_out, a.y()), QPointF(x_out, a.y() + r))
            path.lineTo(x_out, gap_y - r)
            path.quadTo(QPointF(x_out, gap_y), QPointF(x_out - r, gap_y))
            path.lineTo(x_in + r, gap_y)
            path.quadTo(QPointF(x_in, gap_y), QPointF(x_in, gap_y + r))
            path.lineTo(x_in, b.y() - r)
            path.quadTo(QPointF(x_in, b.y()), QPointF(x_in + r, b.y()))
            path.lineTo(end)
        self.setPath(path)
        self._tip = b
        self.setToolTip(self.text())

    def shape(self):
        s = QPainterPathStroker()
        s.setWidth(12)
        return s.createStroke(self.path())

    def boundingRect(self):
        return super().boundingRect().adjusted(-10, -10, 10, 10)

    def paint(self, p: QPainter, _opt, _w=None):
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setPen(QPen(self.color, 3.5 if self._hover else 2))
        p.setBrush(Qt.NoBrush)
        p.drawPath(self.path())
        b = self._tip
        p.setPen(Qt.NoPen)
        p.setBrush(self.color)
        p.drawPolygon(QPolygonF([QPointF(b.x() - DOT, b.y()), QPointF(b.x() - 13, b.y() - 5),
                                 QPointF(b.x() - 13, b.y() + 5)]))

    def hoverEnterEvent(self, e):
        self._hover = True
        self.setToolTip(self.text())
        self.update()

    def hoverLeaveEvent(self, e):
        self._hover = False
        self.update()


class DataflowView(QGraphicsView):
    stage_activated = Signal(str)     # double-clicked node

    def __init__(self, pipeline: Pipeline, parent=None):
        super().__init__(parent)
        self.pipeline = pipeline
        self.setScene(QGraphicsScene(self))
        self.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing)
        self.setBackgroundBrush(QBrush(QColor(theme.PAGE)))
        self.setDragMode(QGraphicsView.ScrollHandDrag)
        self.setTransformationAnchor(QGraphicsView.AnchorUnderMouse)
        self.setViewportUpdateMode(QGraphicsView.FullViewportUpdate)
        self._user_zoomed = False

        nums = pipeline.numbers
        consumers: dict[str, dict[str, list[str]]] = {s: {} for s in pipeline.order}
        for name in pipeline.order:
            for port, (src, out) in pipeline.nodes[name].bindings.items():
                consumers[src].setdefault(out, []).append(f"{_label(name, nums)}.{port}")
        self.nodes: dict[str, NodeItem] = {}
        for name in pipeline.order:
            item = NodeItem(name, pipeline, consumers[name])
            self.scene().addItem(item)
            self.nodes[name] = item
        self.edges: list[EdgeItem] = []
        for name in pipeline.order:
            for port, (src, out) in pipeline.nodes[name].bindings.items():
                e = EdgeItem(self.nodes[src], out, self.nodes[name], port)
                self.scene().addItem(e)
                self.edges.append(e)
        self.depth = self._depths()
        self.relayout()

    def _depths(self) -> dict[str, int]:
        depth: dict[str, int] = {}
        for name in self.pipeline.order:     # topological order: deps first
            deps = [s for s, _ in self.pipeline.nodes[name].bindings.values()]
            depth[name] = 1 + max((depth[d] for d in deps), default=-1)
        return depth

    def _bands(self, heights: dict[int, float], per_band: int) -> list[list[int]]:
        cols = sorted(heights)
        return [cols[i:i + per_band] for i in range(0, len(cols), per_band)]

    def _best_per_band(self, heights: dict[int, float]) -> int:
        """Long chains are wrapped into several bands (rows of columns); pick the
        number of columns per band that gives the largest scale in the view."""
        vw, vh = self.viewport().width(), self.viewport().height()
        if vw < 200 or vh < 150:
            vw, vh = 1000, 600
        best, best_scale = len(heights), 0.0
        for m in range(1, len(heights) + 1):
            bands = self._bands(heights, m)
            width = m * W + (m - 1) * COL_GAP
            height = sum(max(heights[c] for c in b) for b in bands) + BAND_GAP * (len(bands) - 1)
            s = min(vw / width, vh / height)
            if s > best_scale * 1.05:     # prefer fewer bands unless clearly better
                best, best_scale = m, s
        return best

    def relayout(self):
        cols: dict[int, list[str]] = {}
        for name in self.pipeline.order:
            cols.setdefault(self.depth[name], []).append(name)
        heights = {c: sum(self.nodes[n].height() for n in names) + ROW_GAP * (len(names) - 1)
                   for c, names in cols.items()}
        y0 = 0.0
        for band in self._bands(heights, self._best_per_band(heights)):
            tallest = max(heights[c] for c in band)
            for i, c in enumerate(band):
                y = y0 + (tallest - heights[c]) / 2       # center each column in its band
                for n in cols[c]:
                    self.nodes[n].setPos(i * (W + COL_GAP), y)
                    y += self.nodes[n].height() + ROW_GAP
            y0 += tallest + BAND_GAP
        for e in self.edges:
            e.update_path()
        self.scene().setSceneRect(self.scene().itemsBoundingRect().adjusted(-40, -40, 40, 40))
        if not self._user_zoomed:
            self.fit()

    def fit(self):
        self.fitInView(self.scene().sceneRect(), Qt.KeepAspectRatio)
        if self.transform().m11() > 1.0:      # don't blow small graphs up
            self.resetTransform()

    def update_from(self, snap: FrameSnapshot) -> None:
        grew = False
        for item in self.nodes.values():
            grew |= item.set_state(snap)
        if grew:
            self.relayout()
        else:
            for e in self.edges:
                e.setToolTip(e.text())

    # ----------------------------------------------------------------- events
    def wheelEvent(self, e):
        f = 1.15 ** (e.angleDelta().y() / 120)
        self.scale(f, f)
        self._user_zoomed = True

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if not self._user_zoomed:
            self.relayout()

    def showEvent(self, e):
        super().showEvent(e)
        if not self._user_zoomed:
            self.relayout()

    def mouseDoubleClickEvent(self, e):
        item = self.itemAt(e.position().toPoint())
        while item is not None and not isinstance(item, NodeItem):
            item = item.parentItem()
        if isinstance(item, NodeItem):
            self.stage_activated.emit(item.stage)
        else:
            self._user_zoomed = False
            self.relayout()
