"""Stage sidebar (thumbnails) and stage view (grid of selected stages)."""
from __future__ import annotations

import math

import cv2
import numpy as np
from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QIcon, QPixmap
from PySide6.QtWidgets import QGridLayout, QListWidget, QListWidgetItem, QWidget

from dip.core.snapshot import FrameSnapshot

from .. import theme
from ..image_widget import ImageView, is_image, to_bgr, to_qimage

THUMB = QSize(144, 108)


def stage_ids(pipeline) -> list[tuple[str, str, str]]:
    """All (id, stage, port) image candidates in run order. id = 'stage.port'."""
    out = []
    for stage in pipeline.order:
        for port in pipeline.nodes[stage].block.outputs:
            out.append((f"{stage}.{port}", stage, port))
    return out


def label_for(stage: str, port: str, numbers: dict[str, int] | None = None) -> str:
    """``[3] blur`` (port ``image``) or ``[3] mask.hsv``."""
    name = stage if port == "image" else f"{stage}.{port}"
    n = (numbers or {}).get(stage)
    return f"[{n}] {name}" if n is not None else name


def label_lines(snap: FrameSnapshot, labels, tile_stage: str, target: str,
                shown_stages: set[str], is_first_tile: bool):
    """Text lines for a tile's label box: [(text, QColor)].

    target 'all': every label on every tile. 'own': a label goes on its own
    stage's tile and on the display stage's tile; a label with no such tile
    shown (e.g. the loop's ``pipeline.fps``) goes on the first tile so it is
    never lost."""
    display_stage = snap.display[0] if snap.display else None
    out = []
    for stage, mname, color in labels:
        own = stage == tile_stage or tile_stage == display_stage
        homeless = stage not in shown_stages and display_stage not in shown_stages
        if target != "all" and not own and not (homeless and is_first_tile):
            continue
        m = snap.measurements.get(stage, {}).get(mname)
        try:
            value = m.label_text() if m is not None else "—"
        except Exception as e:  # a broken label must not break the view
            value = f"<{type(e).__name__}>"
        out.append((f"{snap.label(stage)}.{mname}: {value}", color))
    return out


def stage_status(snap: FrameSnapshot, stage: str) -> str:
    if stage in snap.errors:
        return snap.errors[stage]
    if stage in snap.skipped:
        return "skipped: an upstream stage failed"
    return ""


class StageSidebar(QListWidget):
    """Checkable thumbnail list. Checked stages are shown in the main view."""

    selection_changed = Signal(list)

    def __init__(self, ids: list[tuple[str, str, str]], numbers: dict[str, int], parent=None):
        super().__init__(parent)
        self.setIconSize(THUMB)
        self.setSpacing(2)
        self.setUniformItemSizes(True)
        self._items: dict[str, QListWidgetItem] = {}
        self._ids = ids
        self._numbers = numbers
        self._muted = False
        for sid, stage, port in ids:
            it = QListWidgetItem(label_for(stage, port, numbers))
            it.setData(Qt.UserRole, sid)
            it.setFlags(Qt.ItemIsEnabled | Qt.ItemIsUserCheckable | Qt.ItemIsSelectable)
            it.setCheckState(Qt.Unchecked)
            blank = QPixmap(THUMB)
            blank.fill(QColor(theme.PAGE))
            it.setIcon(QIcon(blank))
            self.addItem(it)
            self._items[sid] = it
        self.itemChanged.connect(self._on_changed)
        self.itemClicked.connect(self._on_clicked)

    def _on_clicked(self, item: QListWidgetItem):
        # clicking anywhere on the row toggles it (the checkbox toggles itself)
        if self._last_check_state == item.checkState():
            item.setCheckState(Qt.Unchecked if item.checkState() == Qt.Checked else Qt.Checked)

    def mousePressEvent(self, e):
        item = self.itemAt(e.position().toPoint())
        self._last_check_state = item.checkState() if item else None
        super().mousePressEvent(e)

    _last_check_state = None

    def _on_changed(self, _item):
        if not self._muted:
            self.selection_changed.emit(self.selected())

    def selected(self) -> list[str]:
        return [sid for sid, _, _ in self._ids if self._items[sid].checkState() == Qt.Checked]

    def set_selected(self, ids: list[str]) -> list[str]:
        """Returns ids that do not exist (for preset warnings)."""
        self._muted = True
        for sid, it in self._items.items():
            it.setCheckState(Qt.Checked if sid in ids else Qt.Unchecked)
        self._muted = False
        self.selection_changed.emit(self.selected())
        return [i for i in ids if i not in self._items]

    def update_from(self, snap: FrameSnapshot):
        self._muted = True
        for sid, stage, port in self._ids:
            it = self._items[sid]
            arr = snap.get(stage, port)
            if is_image(arr):
                h, w = arr.shape[:2]
                s = min(THUMB.width() / w, THUMB.height() / h)
                small = cv2.resize(np.ascontiguousarray(arr), (max(1, int(w * s)), max(1, int(h * s))),
                                   interpolation=cv2.INTER_AREA)
                q = to_qimage(small)
                if q is not None:
                    it.setIcon(QIcon(QPixmap.fromImage(q)))
            ms = snap.block_ms.get(stage)
            status = stage_status(snap, stage)
            text = label_for(stage, port, self._numbers) + (f"\n{ms:.2f} ms" if ms is not None else "")
            if status:
                text += "\n⚠ error" if stage in snap.errors else "\n⤫ skipped"
            it.setText(text)
            it.setForeground(QBrush(QColor(theme.CRITICAL if status else theme.TEXT)))
            it.setToolTip(status or "")
        self._muted = False


class StageView(QWidget):
    """Grid of ImageViews for the selected stages. Double-click a tile to focus it."""

    tile_clicked = Signal(str, str, float, float, int)   # stage, port, x, y, button

    def __init__(self, ids: list[tuple[str, str, str]], numbers: dict[str, int], parent=None):
        super().__init__(parent)
        self._numbers = numbers
        self._meta = {sid: (stage, port) for sid, stage, port in ids}
        self._order = [sid for sid, _, _ in ids]
        self._grid = QGridLayout(self)
        self._grid.setContentsMargins(0, 0, 0, 0)
        self._grid.setSpacing(2)
        self._tiles: dict[str, ImageView] = {}
        self._selected: list[str] = []
        self.focused: str | None = None
        self._empty = ImageView(show_header=False)
        self._empty.placeholder = "Select stages in the sidebar"
        self._grid.addWidget(self._empty, 0, 0)

    def set_stages(self, ids: list[str]) -> None:
        self._selected = [i for i in self._order if i in ids]
        if self.focused not in self._selected:
            self.focused = None
        self._relayout()

    def set_focused(self, sid: str | None) -> None:
        self.focused = sid if sid in self._selected else None
        self._relayout()

    def _relayout(self):
        while self._grid.count():
            w = self._grid.takeAt(0).widget()
            if w is not None:
                w.setParent(None)
        shown = [self.focused] if self.focused else self._selected
        for k in range(16):
            self._grid.setRowStretch(k, 0)
            self._grid.setColumnStretch(k, 0)
        if not shown:
            self._grid.addWidget(self._empty, 0, 0)
            self._empty.show()
            return
        cols = math.ceil(math.sqrt(len(shown)))
        rows = math.ceil(len(shown) / cols)
        for i, sid in enumerate(shown):
            tile = self._tiles.get(sid)
            if tile is None:
                stage, port = self._meta[sid]
                tile = ImageView(label_for(stage, port, self._numbers))
                tile.double_clicked.connect(lambda s=sid: self._toggle_focus(s))
                tile.clicked.connect(lambda x, y, b, st=stage, po=port: self.tile_clicked.emit(st, po, x, y, b))
                self._tiles[sid] = tile
            self._grid.addWidget(tile, i // cols, i % cols)
            tile.show()
        for r in range(rows):
            self._grid.setRowStretch(r, 1)
        for c in range(cols):
            self._grid.setColumnStretch(c, 1)

    def _toggle_focus(self, sid: str):
        self.set_focused(None if self.focused == sid else sid)

    def update_from(self, snap: FrameSnapshot, overlays: list[tuple[str, str, tuple]],
                    target: str, labels=()) -> None:
        """``overlays`` = [(stage, measurement, bgr)], ``labels`` = [(stage, measurement,
        QColor)]; target 'all' or 'own' (own stage + the display stage)."""
        shown = [self.focused] if self.focused else self._selected
        display_stage = snap.display[0] if snap.display else None
        shown_stages = {self._meta[s][0] for s in shown}
        for k, sid in enumerate(shown):
            stage, port = self._meta[sid]
            tile = self._tiles[sid]
            arr = snap.get(stage, port)
            drawn = arr
            ovs = [o for o in overlays if target == "all" or o[0] == stage or stage == display_stage]
            if ovs and is_image(arr):
                drawn = to_bgr(arr)
                for ostage, mname, color in ovs:
                    m = snap.measurements.get(ostage, {}).get(mname)
                    if m is not None and m.overlay:
                        try:
                            m.draw(drawn, color)
                        except Exception:
                            pass
            ms = snap.block_ms.get(stage)
            tile.title = label_for(stage, port, self._numbers) + (f" · {ms:.2f} ms" if ms is not None else "")
            tile.labels = label_lines(snap, labels, stage, target, shown_stages, k == 0)
            tile.error = stage_status(snap, stage)
            tile.placeholder = "no image output" if arr is not None else "no output"
            tile.set_image(drawn, raw=arr)
