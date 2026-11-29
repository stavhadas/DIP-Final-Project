"""Overlays & labels: pick measurements to draw on views and/or show as text labels.

* **Draw** - the measurement draws itself on the image (points, boxes, contours...).
  Only overlay-able types have this checkbox.
* **Label** - the measurement's value is shown as text in the view's label box
  (any measurement, e.g. a light-intensity Scalar).
"""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QIcon, QPixmap
from PySide6.QtWidgets import (QComboBox, QHBoxLayout, QHeaderView, QLabel, QTreeWidget,
                               QTreeWidgetItem, QVBoxLayout, QWidget)

from dip.core.pipeline import number_key
from dip.core.snapshot import FrameSnapshot

from .. import theme

TARGETS = {"own": "Own stage + display", "all": "All shown stages"}
COL_NAME, COL_DRAW, COL_LABEL = 0, 1, 2
PIPELINE = "pipeline"   # pseudo-stage of the automatic loop measurements


class OverlayPanel(QWidget):
    changed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(4, 4, 4, 4)
        row = QHBoxLayout()
        row.addWidget(QLabel("Show on:"))
        self.target_combo = QComboBox()
        for key, text in TARGETS.items():
            self.target_combo.addItem(text, key)
        self.target_combo.setToolTip(
            "Which views get the overlays and labels. Overlays use the pixel coordinates "
            "of the stage that measured them; drawing on a stage of a different size "
            "will be misplaced.")
        self.target_combo.currentIndexChanged.connect(lambda _: self.changed.emit())
        row.addWidget(self.target_combo, 1)
        lay.addLayout(row)

        self.tree = QTreeWidget()
        self.tree.setColumnCount(3)
        self.tree.setHeaderLabels(["Measurement", "Draw", "Label"])
        hdr = self.tree.header()
        hdr.setStretchLastSection(False)
        hdr.setSectionResizeMode(COL_NAME, QHeaderView.Stretch)
        hdr.setSectionResizeMode(COL_DRAW, QHeaderView.ResizeToContents)
        hdr.setSectionResizeMode(COL_LABEL, QHeaderView.ResizeToContents)
        self.tree.itemChanged.connect(self._on_item_changed)
        lay.addWidget(self.tree, 1)

        self._stage_items: dict[str, QTreeWidgetItem] = {}
        self._items: dict[str, QTreeWidgetItem] = {}
        self._overlayable: set[str] = set()
        self._index: dict[str, int] = {}       # stable color slot per measurement id
        self._draw: set[str] = set()           # enabled overlays (incl. not-yet-seen)
        self._labels: set[str] = set()         # enabled labels (incl. not-yet-seen)
        self._muted = False

    # ------------------------------------------------------------------ data
    def update_from(self, snap: FrameSnapshot) -> None:
        new = []
        for stage in [*snap.order, *snap.groups, PIPELINE]:
            for name, m in snap.measurements.get(stage, {}).items():
                mid = f"{stage}.{name}"
                if mid not in self._items:
                    new.append((stage, name, mid, m))
        if not new:
            return
        self._muted = True
        for stage, name, mid, m in new:
            parent = self._node(snap, stage)
            it = QTreeWidgetItem([f"{name}  ({type(m).__name__})"])
            it.setData(0, Qt.UserRole, mid)
            it.setFlags(Qt.ItemIsEnabled | Qt.ItemIsUserCheckable)
            if m.overlay:
                self._overlayable.add(mid)
                it.setCheckState(COL_DRAW, Qt.Checked if mid in self._draw else Qt.Unchecked)
            it.setCheckState(COL_LABEL, Qt.Checked if mid in self._labels else Qt.Unchecked)
            # measurements first, then (in a group node) its stages
            pos = next((i for i in range(parent.childCount())
                        if parent.child(i).data(0, Qt.UserRole) is None), parent.childCount())
            parent.insertChild(pos, it)
            parent.setExpanded(stage != PIPELINE)
            self._items[mid] = it
            self._update_swatch(mid)
        self._muted = False

    def _assign_color(self, mid: str) -> None:
        """Give a measurement its color slot the first time it is enabled; it keeps
        that slot for the session (color follows the entity)."""
        if mid not in self._index:
            self._index[mid] = len(self._index)
            self._update_swatch(mid)

    def _update_swatch(self, mid: str) -> None:
        it = self._items.get(mid)
        if it is None:
            return
        pm = QPixmap(12, 12)
        pm.fill(self._color(mid) if mid in self._index else QColor(0, 0, 0, 0))
        it.setIcon(COL_NAME, QIcon(pm))

    def _node(self, snap: FrameSnapshot, stage: str) -> QTreeWidgetItem:
        """Tree node of a stage / group / the loop, created in run order on first use.
        In a grouped pipeline, stage nodes sit inside their group's node."""
        node = self._stage_items.get(stage)
        if node is not None:
            return node
        if stage == PIPELINE:
            text, rank = "pipeline (loop)", (10**9,)
        elif stage in snap.groups:
            text, rank = snap.group_label(stage), (snap.group_index[stage],)
        else:
            text, rank = snap.label(stage), number_key(snap.numbers.get(stage))
        node = QTreeWidgetItem([text])
        node.setFlags(Qt.ItemIsEnabled)
        node.setData(0, Qt.UserRole + 1, list(rank))
        if stage in snap.groups:
            f = node.font(0)
            f.setBold(True)
            node.setFont(0, f)
        group = snap.group_of(stage)
        if group is not None:
            container = self._node(snap, group)
            kids = [container.child(i) for i in range(container.childCount())]
            pos = next((i for i, k in enumerate(kids) if k.data(0, Qt.UserRole) is None
                        and k.data(0, Qt.UserRole + 1) > list(rank)), len(kids))
            container.insertChild(pos, node)
        else:
            pos = next((i for i in range(self.tree.topLevelItemCount())
                        if self.tree.topLevelItem(i).data(0, Qt.UserRole + 1) > list(rank)),
                       self.tree.topLevelItemCount())
            self.tree.insertTopLevelItem(pos, node)
        node.setExpanded(stage != PIPELINE)
        self._stage_items[stage] = node
        return node

    def _color(self, mid: str) -> QColor:
        return QColor(theme.series_color(self._index.get(mid, -1)))

    def _on_item_changed(self, item: QTreeWidgetItem, col: int):
        if self._muted:
            return
        mid = item.data(0, Qt.UserRole)
        if mid is None or col not in (COL_DRAW, COL_LABEL):
            return
        target = self._draw if col == COL_DRAW else self._labels
        if item.checkState(col) == Qt.Checked:
            target.add(mid)
            self._assign_color(mid)
        else:
            target.discard(mid)
        self.changed.emit()

    def _sync_checks(self):
        for mid in sorted(self._draw | self._labels):
            self._assign_color(mid)
        self._muted = True
        for mid, it in self._items.items():
            if mid in self._overlayable:
                it.setCheckState(COL_DRAW, Qt.Checked if mid in self._draw else Qt.Unchecked)
            it.setCheckState(COL_LABEL, Qt.Checked if mid in self._labels else Qt.Unchecked)
        self._muted = False
        self.changed.emit()

    # --------------------------------------------------------------- queries
    def enabled(self) -> list[str]:
        return sorted(self._draw)

    def set_enabled(self, ids: list[str]) -> None:
        self._draw = set(ids)
        self._sync_checks()

    def labels_enabled(self) -> list[str]:
        return sorted(self._labels)

    def set_labels_enabled(self, ids: list[str]) -> None:
        self._labels = set(ids)
        self._sync_checks()

    def target(self) -> str:
        return self.target_combo.currentData()

    def set_target(self, key: str) -> None:
        idx = self.target_combo.findData(key)
        if idx >= 0:
            self.target_combo.setCurrentIndex(idx)

    def _split(self, ids) -> list[tuple[str, str, int]]:
        out = []
        for mid in ids:
            if mid in self._index and mid in self._items:
                stage, name = mid.split(".", 1)
                out.append((stage, name, self._index[mid]))
        return sorted(out, key=lambda o: o[2])

    def active(self) -> list[tuple[str, str, tuple]]:
        """[(stage, measurement, bgr)] for enabled overlays that have been seen."""
        return [(s, n, theme.series_bgr(i)) for s, n, i in self._split(self._draw)]

    def active_labels(self) -> list[tuple[str, str, QColor]]:
        """[(stage, measurement, color)] for enabled labels that have been seen."""
        return [(s, n, QColor(theme.series_color(i))) for s, n, i in self._split(self._labels)]
