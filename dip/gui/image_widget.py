"""numpy -> QImage conversion and an aspect-preserving image view widget."""
from __future__ import annotations

from typing import Any

import cv2
import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QImage, QPainter
from PySide6.QtWidgets import QSizePolicy, QWidget

from . import theme


def is_image(v: Any) -> bool:
    return (isinstance(v, np.ndarray) and v.size > 0 and
            (v.ndim == 2 or (v.ndim == 3 and v.shape[2] in (1, 3, 4))))


def to_display_array(arr: Any) -> np.ndarray | None:
    """Any image-like array -> contiguous uint8 gray or BGR."""
    if not is_image(arr):
        return None
    a = arr
    if a.dtype == bool:
        a = a.astype(np.uint8) * 255
    elif a.dtype != np.uint8:
        f = a.astype(np.float32)
        finite = np.isfinite(f)
        if finite.any():
            lo, hi = float(f[finite].min()), float(f[finite].max())
        else:
            lo = hi = 0.0
        f = np.where(finite, f, lo)
        a = ((f - lo) * (255.0 / (hi - lo))).astype(np.uint8) if hi > lo else np.zeros(f.shape, np.uint8)
    if a.ndim == 3 and a.shape[2] == 1:
        a = a[:, :, 0]
    elif a.ndim == 3 and a.shape[2] == 4:
        a = cv2.cvtColor(a, cv2.COLOR_BGRA2BGR)
    return np.ascontiguousarray(a)


def to_bgr(arr: Any) -> np.ndarray | None:
    a = to_display_array(arr)
    if a is None:
        return None
    return cv2.cvtColor(a, cv2.COLOR_GRAY2BGR) if a.ndim == 2 else a.copy()


def to_qimage(arr: Any) -> QImage | None:
    a = to_display_array(arr)
    if a is None:
        return None
    h, w = a.shape[:2]
    fmt = QImage.Format_Grayscale8 if a.ndim == 2 else QImage.Format_BGR888
    return QImage(a.data, w, h, a.strides[0], fmt).copy()


def pixel_text(arr: np.ndarray, x: int, y: int) -> str:
    v = arr[y, x]
    if np.ndim(v) == 0:
        return f"({x},{y}) {v}"
    return f"({x},{y}) [{', '.join(str(c) for c in np.asarray(v).tolist())}]"


class ImageView(QWidget):
    """Draws an image scaled to fit, with an optional title, info line and error."""

    clicked = Signal(float, float, int)        # image x, y, Qt button
    double_clicked = Signal()

    def __init__(self, title: str = "", show_header: bool = True, parent=None):
        super().__init__(parent)
        self.setMouseTracking(True)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setMinimumSize(80, 60)
        self.title = title
        self.show_header = show_header
        self.error = ""
        self.placeholder = "no image"
        self._arr: np.ndarray | None = None
        self._qimg: QImage | None = None
        self._hover = ""
        self.labels: list[tuple[str, QColor]] = []   # text readouts drawn top-left

    def set_image(self, arr: Any, raw: Any = None) -> None:
        """``arr`` is what is drawn; ``raw`` (default arr) is used for pixel readout."""
        self._qimg = to_qimage(arr)
        raw = arr if raw is None else raw
        self._arr = raw if is_image(raw) else None
        self.update()

    def image_rect(self) -> QRectF:
        if self._qimg is None:
            return QRectF()
        w, h = self._qimg.width(), self._qimg.height()
        s = min(self.width() / w, self.height() / h)
        return QRectF((self.width() - w * s) / 2, (self.height() - h * s) / 2, w * s, h * s)

    def widget_to_image(self, pos: QPointF) -> tuple[float, float] | None:
        r = self.image_rect()
        if r.isEmpty() or not r.contains(pos):
            return None
        s = r.width() / self._qimg.width()
        return (pos.x() - r.x()) / s, (pos.y() - r.y()) / s

    # ----------------------------------------------------------------- events
    def paintEvent(self, _):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(theme.PAGE))
        if self._qimg is not None:
            p.setRenderHint(QPainter.SmoothPixmapTransform, True)
            p.drawImage(self.image_rect(), self._qimg)
        else:
            p.setPen(QColor(theme.TEXT_2))
            p.drawText(self.rect(), Qt.AlignCenter, self.placeholder)
        font = QFont(self.font())
        font.setPointSizeF(max(8.0, font.pointSizeF() - 0.5))
        p.setFont(font)
        fm = p.fontMetrics()
        y0 = 0.0
        if self.show_header and (self.title or self._hover):
            text = self.title + (f"   {self._hover}" if self._hover else "")
            p.fillRect(QRectF(0, 0, fm.horizontalAdvance(text) + 12, fm.height() + 6),
                       QColor(0, 0, 0, 170))
            p.setPen(QColor(theme.TEXT))
            p.drawText(6, fm.ascent() + 3, text)
            y0 = fm.height() + 8
        if self.labels:
            line_h = fm.height() + 2
            sw = fm.ascent() - 2            # swatch size
            width = max(fm.horizontalAdvance(t) for t, _ in self.labels) + sw + 18
            box = QRectF(4, y0 + 2, width, line_h * len(self.labels) + 6)
            p.fillRect(box, QColor(0, 0, 0, 170))
            for i, (text, color) in enumerate(self.labels):
                y = box.y() + 3 + i * line_h
                p.fillRect(QRectF(box.x() + 5, y + (line_h - sw) / 2, sw, sw), color)
                p.setPen(QColor(theme.TEXT))
                p.drawText(QRectF(box.x() + sw + 11, y, width, line_h),
                           Qt.AlignLeft | Qt.AlignVCenter, text)
        if self.error:
            first = self.error.strip().splitlines()[-1] if self.error.strip() else "error"
            p.fillRect(QRectF(0, self.height() - fm.height() - 8, self.width(), fm.height() + 8),
                       QColor(theme.CRITICAL))
            p.setPen(QColor("#ffffff"))
            p.drawText(QRectF(6, self.height() - fm.height() - 6, self.width() - 12, fm.height() + 4),
                       Qt.AlignLeft | Qt.AlignVCenter, f"Error: {first}")
        p.end()

    def mouseMoveEvent(self, e):
        pt = self.widget_to_image(e.position())
        if pt is not None and self._arr is not None:
            x, y = int(pt[0]), int(pt[1])
            h, w = self._arr.shape[:2]
            self._hover = pixel_text(self._arr, x, y) if 0 <= x < w and 0 <= y < h else ""
        else:
            self._hover = ""
        self.update()

    def leaveEvent(self, _):
        self._hover = ""
        self.update()

    def mousePressEvent(self, e):
        pt = self.widget_to_image(e.position())
        if pt is not None:
            self.clicked.emit(pt[0], pt[1], int(e.button().value))

    def mouseDoubleClickEvent(self, _):
        self.double_clicked.emit()
