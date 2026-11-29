"""Choose channels to record and plot them over time."""
from __future__ import annotations

import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QBrush, QColor, QIcon, QPixmap
from PySide6.QtWidgets import (QCheckBox, QFileDialog, QHBoxLayout, QLabel, QPushButton,
                               QSplitter, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)

from dip.core.pipeline import number_key
from dip.recording.recorder import Recorder

from .. import theme


def group_key(channel: str, grouped: bool) -> str:
    parts = channel.split(".")
    return ".".join(parts[:2]) if grouped and len(parts) >= 3 else channel


class StatsPanel(QWidget):
    changed = Signal()

    def __init__(self, recorder: Recorder, numbers: dict[str, str] | None = None,
                 groups: dict[str, list[str]] | None = None, parent=None):
        super().__init__(parent)
        self.recorder = recorder
        self.numbers = numbers or {}
        self.groups = dict(groups or {})
        self._group_of = {s: g for g, stages in self.groups.items() for s in stages}
        lay = QHBoxLayout(self)
        lay.setContentsMargins(4, 4, 4, 4)
        split = QSplitter(Qt.Horizontal)
        lay.addWidget(split)

        left = QWidget()
        ll = QVBoxLayout(left)
        ll.setContentsMargins(0, 0, 0, 0)
        ll.addWidget(QLabel("Channels (check to record)"))
        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.itemChanged.connect(self._on_item_changed)
        ll.addWidget(self.tree, 1)
        split.addWidget(left)

        right = QWidget()
        rl = QVBoxLayout(right)
        rl.setContentsMargins(0, 0, 0, 0)
        bar = QHBoxLayout()
        self.pause_box = QCheckBox("Pause plots")
        self.group_box = QCheckBox("Group x/y of a measurement")
        self.group_box.setChecked(True)
        self.group_box.toggled.connect(lambda _: (self.rebuild_plots(), self.changed.emit()))
        clear = QPushButton("Clear")
        clear.clicked.connect(self.recorder.clear)
        export = QPushButton("Export CSV…")
        export.clicked.connect(self._export)
        bar.addWidget(self.pause_box)
        bar.addWidget(self.group_box)
        bar.addStretch(1)
        bar.addWidget(clear)
        bar.addWidget(export)
        rl.addLayout(bar)
        self.plots = pg.GraphicsLayoutWidget()
        rl.addWidget(self.plots, 1)
        split.addWidget(right)
        split.setSizes([220, 800])

        self._stage_items: dict[str, QTreeWidgetItem] = {}
        self._items: dict[str, QTreeWidgetItem] = {}
        self._curves: dict[str, pg.PlotDataItem] = {}
        self._plot_items: list[tuple[pg.PlotItem, list[str], pg.InfiniteLine, pg.TextItem]] = []
        self._muted = False
        self._now = 0.0
        self.plots.scene().sigMouseMoved.connect(self._on_mouse)

    # -------------------------------------------------------------- channels
    def refresh_channels(self) -> None:
        wanted = set(self.recorder.available_channels()) | set(self.recorder.selected())
        new = sorted(wanted - set(self._items))
        if not new:
            return
        selected = set(self.recorder.selected())
        self._muted = True
        for ch in new:
            stage, _, rest = ch.partition(".")
            parent = self._node(stage)
            it = QTreeWidgetItem([rest or ch])
            it.setData(0, Qt.UserRole, ch)
            it.setFlags(Qt.ItemIsEnabled | Qt.ItemIsUserCheckable)
            it.setCheckState(0, Qt.Checked if ch in selected else Qt.Unchecked)
            # channels first (alphabetical), then child stages (a group's) by run order
            names = [parent.child(i).text(0) for i in range(parent.childCount())
                     if parent.child(i).data(0, Qt.UserRole) is not None]
            parent.insertChild(sum(n < it.text(0) for n in names), it)
            self._items[ch] = it
        self._muted = False

    def _rank(self, name: str) -> int:
        """Run-order rank of a stage or group (``pipeline`` first)."""
        if name == "pipeline":
            return -1
        if name in self.groups:
            return (list(self.groups).index(name) + 1) * 1000
        key = number_key(self.numbers.get(name))
        return key[0] * 1000 + (key[1] if len(key) > 1 else 0)

    def _node(self, name: str) -> QTreeWidgetItem:
        """Tree item of a stage / group / ``pipeline`` (created in run order on first use)."""
        node = self._stage_items.get(name)
        if node is not None:
            return node
        node = QTreeWidgetItem([self.stage_label(name)])
        node.setFlags(Qt.ItemIsEnabled)
        rank = self._rank(name)
        node.setData(0, Qt.UserRole + 1, rank)
        if name in self.groups:
            gi = list(self.groups).index(name) + 1
            f = node.font(0)
            f.setBold(True)
            node.setFont(0, f)
            node.setForeground(0, QBrush(QColor(theme.TEXT)))
            pm = QPixmap(10, 10)
            pm.fill(QColor(theme.series_color(gi - 1)))
            node.setIcon(0, QIcon(pm))
        group = self._group_of.get(name)
        if group is not None:
            container = self._node(group)
            kids = [container.child(i) for i in range(container.childCount())]
            pos = next((i for i, k in enumerate(kids)
                        if k.data(0, Qt.UserRole) is None and k.data(0, Qt.UserRole + 1) > rank),
                       len(kids))
            container.insertChild(pos, node)
        else:
            pos = next((i for i in range(self.tree.topLevelItemCount())
                        if self.tree.topLevelItem(i).data(0, Qt.UserRole + 1) > rank),
                       self.tree.topLevelItemCount())
            self.tree.insertTopLevelItem(pos, node)
        node.setExpanded(name != "pipeline")
        self._stage_items[name] = node
        return node

    def stage_label(self, stage: str) -> str:
        if stage in self.groups:
            return f"[{list(self.groups).index(stage) + 1}] {stage}"
        n = self.numbers.get(stage)
        return f"[{n}] {stage}" if n is not None else stage

    def channel_label(self, channel: str) -> str:
        stage, _, rest = channel.partition(".")
        return f"{self.stage_label(stage)}.{rest}" if rest else self.stage_label(stage)

    def _on_item_changed(self, item, _col):
        if self._muted:
            return
        ch = item.data(0, Qt.UserRole)
        if ch is None:
            return
        self.recorder.select(ch, item.checkState(0) == Qt.Checked)
        self.rebuild_plots()
        self.changed.emit()

    def set_recorded(self, channels: list[str]) -> None:
        self.recorder.set_selected(channels)
        self.refresh_channels()
        self._muted = True
        sel = set(channels)
        for ch, it in self._items.items():
            it.setCheckState(0, Qt.Checked if ch in sel else Qt.Unchecked)
        self._muted = False
        self.rebuild_plots()

    # ----------------------------------------------------------------- plots
    def rebuild_plots(self) -> None:
        self.plots.clear()
        self._curves.clear()
        self._plot_items.clear()
        groups: dict[str, list[str]] = {}
        for ch in self.recorder.selected():
            groups.setdefault(group_key(ch, self.group_box.isChecked()), []).append(ch)
        first = None
        for row, (gname, chans) in enumerate(groups.items()):
            plot = self.plots.addPlot(row=row, col=0)
            plot.showGrid(x=True, y=True, alpha=0.25)
            plot.setLabel("left", self.channel_label(gname), color=theme.TEXT_2)
            plot.getAxis("left").setWidth(70)
            plot.setMenuEnabled(True)
            if row == len(groups) - 1:
                plot.setLabel("bottom", "seconds (0 = now)", color=theme.TEXT_2)
            if first is None:
                first = plot
            else:
                plot.setXLink(first)
            if len(chans) > 1:
                plot.addLegend(offset=(-10, 5), labelTextColor=theme.TEXT_2)
            for i, ch in enumerate(chans):
                name = ch.split(".")[-1] if len(chans) > 1 else self.channel_label(ch)
                curve = plot.plot(pen=pg.mkPen(theme.series_color(i), width=2), name=name,
                                  connect="finite")
                self._curves[ch] = curve
            vline = pg.InfiniteLine(angle=90, movable=False, pen=pg.mkPen(theme.AXIS, width=1))
            vline.setVisible(False)
            plot.addItem(vline, ignoreBounds=True)
            text = pg.TextItem(color=theme.TEXT, fill=pg.mkBrush(0, 0, 0, 170), anchor=(0, 1))
            text.setVisible(False)
            plot.addItem(text, ignoreBounds=True)
            self._plot_items.append((plot, chans, vline, text))

    def update_plots(self, now: float) -> None:
        if self.pause_box.isChecked():
            return
        self._now = now
        for ch, curve in self._curves.items():
            t, v = self.recorder.series(ch)
            if len(t):
                curve.setData(t - now, v, connect="finite")
            else:
                curve.setData([], [])

    # ----------------------------------------------------------------- hover
    def _on_mouse(self, pos):
        hovered = next((p for p, *_ in self._plot_items if p.sceneBoundingRect().contains(pos)), None)
        if hovered is None:
            for _, _, vline, text in self._plot_items:
                vline.setVisible(False)
                text.setVisible(False)
            return
        x = hovered.getViewBox().mapSceneToView(pos).x()   # plots are x-linked
        for plot, chans, vline, text in self._plot_items:
            vline.setPos(x)
            vline.setVisible(True)
            lines = [f"t = {x:+.2f} s"]
            for ch in chans:
                cx, cy = self._curves[ch].getData()
                if cx is None or not len(cx):
                    continue
                i = int(np.clip(np.searchsorted(cx, x), 0, len(cx) - 1))
                if i > 0 and abs(cx[i - 1] - x) < abs(cx[i] - x):
                    i -= 1
                label = ch.split(".")[-1] if len(chans) > 1 else self.channel_label(ch)
                lines.append(f"{label} = {cy[i]:.4g}")
            (x0, x1), (_, y1) = plot.getViewBox().viewRange()
            text.setText("\n".join(lines))
            text.setAnchor((0, 0) if x < (x0 + x1) / 2 else (1, 0))
            text.setPos(x, y1)
            text.setVisible(True)

    def leaveEvent(self, e):
        for _, _, vline, text in self._plot_items:
            vline.setVisible(False)
            text.setVisible(False)
        super().leaveEvent(e)

    def _export(self):
        path, _ = QFileDialog.getSaveFileName(self, "Export recorded statistics",
                                              "recordings/stats.csv", "CSV (*.csv)")
        if path:
            self.recorder.export_csv(path)
