"""Live config editor generated from Param metadata."""
from __future__ import annotations

from typing import Any

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QCheckBox, QColorDialog, QComboBox, QDoubleSpinBox, QFileDialog,
                               QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QMessageBox,
                               QPushButton, QScrollArea, QSlider, QSpinBox, QToolButton,
                               QVBoxLayout, QWidget)

from dip.config.store import ConfigStore
from dip.core import params as P
from dip.core.pipeline import number_key

from .. import theme

MAX_SLIDER_STEPS = 10000


class Editor(QWidget):
    value_changed = Signal(object)

    def set_value(self, v: Any) -> None:
        raise NotImplementedError


class NumberEditor(Editor):
    def __init__(self, param: P.Param, value):
        super().__init__()
        is_int = isinstance(param, P.Int)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self._p = param
        self._step = param.step
        self._steps = int(round((param.max - param.min) / param.step))
        self.slider = None
        if 0 < self._steps <= MAX_SLIDER_STEPS:
            self.slider = QSlider(Qt.Horizontal)
            self.slider.setRange(0, self._steps)
            self.slider.valueChanged.connect(self._from_slider)
            lay.addWidget(self.slider, 1)
        if is_int:
            self.spin = QSpinBox()
            self.spin.setRange(int(max(param.min, -2**31 + 1)), int(min(param.max, 2**31 - 1)))
        else:
            self.spin = QDoubleSpinBox()
            self.spin.setDecimals(param.decimals)
            self.spin.setRange(param.min, param.max)
        self.spin.setSingleStep(param.step)
        self.spin.setKeyboardTracking(False)
        self.spin.setMinimumWidth(80)
        self.spin.valueChanged.connect(self._from_spin)
        lay.addWidget(self.spin)
        self.set_value(value)

    def _from_slider(self, i):
        v = self._p.validate(self._p.min + i * self._step)
        self.spin.blockSignals(True)
        self.spin.setValue(v)
        self.spin.blockSignals(False)
        self.value_changed.emit(v)

    def _from_spin(self, v):
        if self.slider:
            self.slider.blockSignals(True)
            self.slider.setValue(int(round((v - self._p.min) / self._step)))
            self.slider.blockSignals(False)
        self.value_changed.emit(v)

    def set_value(self, v):
        for w in (self.spin, self.slider):
            if w:
                w.blockSignals(True)
        self.spin.setValue(v)
        if self.slider:
            self.slider.setValue(int(round((v - self._p.min) / self._step)))
        for w in (self.spin, self.slider):
            if w:
                w.blockSignals(False)


class BoolEditor(Editor):
    def __init__(self, param, value):
        super().__init__()
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.box = QCheckBox()
        self.box.toggled.connect(self.value_changed.emit)
        lay.addWidget(self.box)
        lay.addStretch(1)
        self.set_value(value)

    def set_value(self, v):
        self.box.blockSignals(True)
        self.box.setChecked(bool(v))
        self.box.blockSignals(False)


class ChoiceEditor(Editor):
    def __init__(self, param: P.Choice, value):
        super().__init__()
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.combo = QComboBox()
        self.combo.addItems(param.choices)
        self.combo.currentTextChanged.connect(self.value_changed.emit)
        lay.addWidget(self.combo, 1)
        self.set_value(value)

    def set_value(self, v):
        self.combo.blockSignals(True)
        self.combo.setCurrentText(v)
        self.combo.blockSignals(False)


class StrEditor(Editor):
    def __init__(self, param, value):
        super().__init__()
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.edit = QLineEdit()
        self.edit.editingFinished.connect(lambda: self.value_changed.emit(self.edit.text()))
        lay.addWidget(self.edit, 1)
        self.set_value(value)

    def set_value(self, v):
        self.edit.blockSignals(True)
        self.edit.setText(v)
        self.edit.blockSignals(False)


class ColorEditor(Editor):
    def __init__(self, param, value):
        super().__init__()
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.button = QPushButton()
        self.button.clicked.connect(self._pick)
        lay.addWidget(self.button, 1)
        self._bgr = (0, 0, 0)
        self.set_value(value)

    def _pick(self):
        b, g, r = self._bgr
        c = QColorDialog.getColor(QColor(r, g, b), self, "Pick color")
        if c.isValid():
            self.set_value((c.blue(), c.green(), c.red()))
            self.value_changed.emit(self._bgr)

    def set_value(self, v):
        self._bgr = tuple(v)
        b, g, r = self._bgr
        fg = "#000000" if (0.299 * r + 0.587 * g + 0.114 * b) > 140 else "#ffffff"
        self.button.setText(f"BGR {b}, {g}, {r}")
        self.button.setStyleSheet(f"background: rgb({r},{g},{b}); color: {fg};")


class RangeEditor(Editor):
    def __init__(self, param: P.IntRange, value):
        super().__init__()
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.lo, self.hi = QSpinBox(), QSpinBox()
        for s in (self.lo, self.hi):
            s.setRange(param.min, param.max)
            s.setKeyboardTracking(False)
            s.valueChanged.connect(lambda _: self.value_changed.emit((self.lo.value(), self.hi.value())))
        lay.addWidget(QLabel("lo"))
        lay.addWidget(self.lo, 1)
        lay.addWidget(QLabel("hi"))
        lay.addWidget(self.hi, 1)
        self.set_value(value)

    def set_value(self, v):
        for s, x in zip((self.lo, self.hi), v):
            s.blockSignals(True)
            s.setValue(x)
            s.blockSignals(False)


def make_editor(param: P.Param, value) -> Editor:
    if isinstance(param, (P.Int, P.Float)):
        return NumberEditor(param, value)
    if isinstance(param, P.Bool):
        return BoolEditor(param, value)
    if isinstance(param, P.Choice):
        return ChoiceEditor(param, value)
    if isinstance(param, P.Color):
        return ColorEditor(param, value)
    if isinstance(param, P.IntRange):
        return RangeEditor(param, value)
    return StrEditor(param, value)


class Section(QWidget):
    """Collapsible group: header button + form."""

    def __init__(self, title: str, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        head = QHBoxLayout()
        self.toggle = QToolButton()
        self.toggle.setText(title)
        self.toggle.setCheckable(True)
        self.toggle.setChecked(True)
        self.toggle.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.toggle.setArrowType(Qt.DownArrow)
        self.toggle.setStyleSheet("QToolButton { border: none; font-weight: bold; }")
        self.toggle.toggled.connect(self._on_toggle)
        head.addWidget(self.toggle)
        head.addStretch(1)
        self.reset_btn = QToolButton()
        self.reset_btn.setText("reset")
        self.reset_btn.setToolTip("Reset this section to its defaults")
        head.addWidget(self.reset_btn)
        lay.addLayout(head)
        self.body = QWidget()
        self.grid = QGridLayout(self.body)
        self.grid.setContentsMargins(14, 2, 2, 8)
        self.grid.setColumnStretch(1, 1)
        lay.addWidget(self.body)
        line = QFrame()
        line.setFrameShape(QFrame.HLine)
        line.setStyleSheet(f"color: {theme.GRID};")
        lay.addWidget(line)

    def _on_toggle(self, on):
        self.body.setVisible(on)
        self.toggle.setArrowType(Qt.DownArrow if on else Qt.RightArrow)


class GroupSection(QWidget):
    """Collapsible group header (``[1] preprocessing``) holding its stages' sections."""

    def __init__(self, title: str, color: str, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 4, 0, 4)
        lay.setSpacing(0)
        head = QHBoxLayout()
        swatch = QFrame()
        swatch.setFixedSize(4, 18)
        swatch.setStyleSheet(f"background: {color}; border-radius: 2px;")
        head.addWidget(swatch)
        self.toggle = QToolButton()
        self.toggle.setText(title)
        self.toggle.setCheckable(True)
        self.toggle.setChecked(True)
        self.toggle.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.toggle.setArrowType(Qt.DownArrow)
        self.toggle.setStyleSheet("QToolButton { border: none; font-weight: bold; font-size: 11pt; }")
        self.toggle.toggled.connect(self._on_toggle)
        head.addWidget(self.toggle)
        head.addStretch(1)
        self.reset_btn = QToolButton()
        self.reset_btn.setText("reset group")
        self.reset_btn.setToolTip("Reset every stage in this group to its defaults")
        head.addWidget(self.reset_btn)
        lay.addLayout(head)
        self.body = QWidget()
        self.inner = QVBoxLayout(self.body)
        self.inner.setContentsMargins(10, 0, 0, 0)
        self.inner.setSpacing(0)
        lay.addWidget(self.body)

    def _on_toggle(self, on):
        self.body.setVisible(on)
        self.toggle.setArrowType(Qt.DownArrow if on else Qt.RightArrow)


class ConfigPanel(QWidget):
    status_changed = Signal()     # dirty state / path changed

    def __init__(self, store: ConfigStore, numbers: dict[str, str] | None = None,
                 groups: dict[str, list[str]] | None = None, parent=None):
        super().__init__(parent)
        self.store = store
        numbers = numbers or {}
        groups = groups or {}
        lay = QVBoxLayout(self)
        lay.setContentsMargins(4, 4, 4, 4)

        bar = QHBoxLayout()
        for text, fn, tip in [("Load…", self.load_dialog, "Load a config YAML"),
                              ("Save", self.save, "Save to the current file (Ctrl+S)"),
                              ("Save as…", self.save_as_dialog, "Save to a new file"),
                              ("Revert", self.revert, "Reload the current file"),
                              ("Defaults", self.reset_all, "Reset every value to its default")]:
            b = QPushButton(text)
            b.setToolTip(tip)
            b.clicked.connect(fn)
            bar.addWidget(b)
        lay.addLayout(bar)
        self.path_label = QLabel()
        self.path_label.setStyleSheet(f"color: {theme.TEXT_2};")
        self.path_label.setWordWrap(True)
        lay.addWidget(self.path_label)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        inner = QWidget()
        self._inner = QVBoxLayout(inner)
        self._inner.setContentsMargins(0, 0, 0, 0)
        scroll.setWidget(inner)
        lay.addWidget(scroll, 1)

        self._editors: dict[tuple[str, str], Editor] = {}
        # "pipeline" first (unnumbered), then stages in run order (under their groups)
        sections = sorted(store.sections().items(),
                          key=lambda kv: (0,) if kv[0] == "pipeline" else (1, *number_key(numbers.get(kv[0]))))
        group_of = {s: g for g, stages in groups.items() for s in stages}
        group_boxes: dict[str, GroupSection] = {}
        for section, ps in sections:
            g = group_of.get(section)
            target = self._inner
            if g is not None:
                box = group_boxes.get(g)
                if box is None:
                    gi = list(groups).index(g) + 1
                    box = group_boxes[g] = GroupSection(f"[{gi}] {g}", theme.series_color(gi - 1))
                    box.reset_btn.clicked.connect(
                        lambda _=False, stages=list(groups[g]): self._reset_stages(stages))
                    self._inner.addWidget(box)
                target = box.inner
            n = numbers.get(section)
            sec = Section(f"[{n}] {section}" if n is not None else section)
            sec.reset_btn.clicked.connect(lambda _=False, s=section: self._reset_section(s))
            values = store.values(section)
            for row, (name, param) in enumerate(ps.params().items()):
                label = QLabel(name)
                tip = param.description or name
                label.setToolTip(f"{tip}\ndefault: {ps.defaults()[name]!r}")
                ed = make_editor(param, values[name])
                ed.setToolTip(tip)
                ed.value_changed.connect(lambda v, s=section, n=name: self._on_edit(s, n, v))
                rb = QToolButton()
                rb.setText("↺")
                rb.setToolTip(f"Reset to default ({ps.defaults()[name]!r})")
                rb.clicked.connect(lambda _=False, s=section, n=name: self._reset_one(s, n))
                sec.grid.addWidget(label, row, 0)
                sec.grid.addWidget(ed, row, 1)
                sec.grid.addWidget(rb, row, 2)
                self._editors[(section, name)] = ed
            target.addWidget(sec)
        self._inner.addStretch(1)
        store.add_listener(self.refresh)
        self._update_status()

    # ---------------------------------------------------------------- editing
    def _on_edit(self, section, name, value):
        try:
            v = self.store.set(section, name, value)
        except ValueError as e:
            QMessageBox.warning(self, "Invalid value", str(e))
            v = self.store.get(section, name)
        if v != value:
            self._editors[(section, name)].set_value(v)
        self._update_status()

    def _reset_one(self, section, name):
        v = self.store.set(section, name, self.store.defaults(section)[name])
        self._editors[(section, name)].set_value(v)
        self._update_status()

    def _reset_section(self, section):
        self.store.reset_defaults(section)

    def _reset_stages(self, stages):
        for s in stages:
            if s in self.store.sections():
                self.store.reset_defaults(s)

    def refresh(self):
        """Pull every value from the store (after load/revert/reset)."""
        for (section, name), ed in self._editors.items():
            ed.set_value(self.store.get(section, name))
        self._update_status()

    def _update_status(self):
        path = self.store.path
        dirty = self.store.is_dirty()
        self.path_label.setText(f"{'● unsaved changes · ' if dirty else ''}"
                                f"{path if path else 'no file'}")
        self.status_changed.emit()

    # ----------------------------------------------------------------- files
    def save(self):
        if self.store.path is None:
            return self.save_as_dialog()
        self.store.save()

    def save_as_dialog(self):
        path, _ = QFileDialog.getSaveFileName(self, "Save config", str(self.store.path or "configs"),
                                              "YAML (*.yaml *.yml)")
        if path:
            self.store.save(path)

    def load_dialog(self):
        path, _ = QFileDialog.getOpenFileName(self, "Load config", str(self.store.path or "configs"),
                                              "YAML (*.yaml *.yml)")
        if path:
            self._show_warnings(self.store.load(path))

    def revert(self):
        self._show_warnings(self.store.revert())

    def reset_all(self):
        self.store.reset_defaults()

    def _show_warnings(self, warnings):
        if warnings:
            QMessageBox.warning(self, "Config warnings", "\n".join(warnings))
