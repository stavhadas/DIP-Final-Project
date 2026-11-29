"""Timing bar: how one pipeline period is spent.

100% width = the fixed period (1 / frequency). Segments: each block's average
time (topological order), framework overhead, then the free time left. If the
loop is slower than the period, the period sits at a marker and the overrun
past it is drawn in red.
"""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QSizePolicy, QToolTip, QWidget

from .. import theme

GAP = 2.0          # px surface gap between segments
BAR_H = 24.0


def _fmt_stat(name: str, st: dict, period: float | None) -> str:
    pct = f"   {100 * st['avg'] / period:.1f}% of period" if period else ""
    return (f"<b>{name}</b><br>avg {st['avg']:.2f} ms{pct}<br>"
            f"min {st['min']:.2f} · max {st['max']:.2f} · p95 {st['p95']:.2f} ms<br>"
            f"last {st['last']:.2f} ms  (n={st['n']})")


class TimingBar(QWidget):
    overruns_clicked = Signal()      # the "overruns N" text was clicked

    def __init__(self, parent=None, clickable_overruns: bool = True):
        super().__init__(parent)
        self.setMouseTracking(True)
        self.setMinimumHeight(int(BAR_H) + 30)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self._timing: dict | None = None
        self._order: list[str] = []
        self._errors: set[str] = set()
        self._hits: list[tuple[QRectF, str]] = []
        self._clickable = clickable_overruns
        self._overrun_rect = QRectF()

    def set_timing(self, timing: dict, order: list[str], errors=()) -> None:
        self._timing = timing
        self._order = order
        self._errors = set(errors)
        self.update()

    # ---------------------------------------------------------------- drawing
    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.fillRect(self.rect(), QColor(theme.SURFACE))
        self._hits = []
        tm = self._timing
        fm = p.fontMetrics()
        bar = QRectF(8, 6, self.width() - 16, BAR_H)
        if not tm or not tm.get("blocks"):
            p.setPen(QColor(theme.TEXT_2))
            p.drawText(bar, Qt.AlignVCenter | Qt.AlignLeft, "waiting for timing data…")
            p.end()
            return

        period = tm.get("period_ms")
        free_running = not period
        interval = tm.get("interval")
        if free_running:
            period = interval["avg"] if interval else None
        blocks = [(n, tm["blocks"][n]) for n in self._order if n in tm["blocks"]]
        overhead = tm.get("overhead")
        number = {n: i + 1 for i, n in enumerate(self._order)}
        segs = [(f"[{number[n]}] {n}", st["avg"], theme.series_color(number[n] - 1), st, n)
                for n, st in blocks]
        if overhead:
            segs.append(("framework overhead", overhead["avg"], theme.AXIS, overhead, None))
        for label, st in tm.get("extra", ()):     # e.g. "late start" in the overrun diagnostics
            segs.append((label, st["avg"], theme.OTHER, st, None))
        used = sum(s[1] for s in segs)
        # short label when a segment is narrow: just the number
        short = {s[0]: (f"[{number[s[4]]}]" if s[4] else "") for s in segs}
        if not period:
            period = used or 1.0
        total = max(period, used)
        scale = bar.width() / total if total > 0 else 0

        # track
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(theme.PAGE))
        p.drawRoundedRect(bar, 4, 4)

        x = bar.x()
        for name, ms, color, st, stage in segs:
            w = ms * scale
            r = QRectF(x, bar.y(), max(0.0, w - GAP), bar.height())
            if r.width() > 0.5:
                p.setBrush(QColor(color))
                p.drawRoundedRect(r, 3, 3)
                if stage in self._errors:
                    p.setPen(QPen(QColor(theme.CRITICAL), 2))
                    p.setBrush(Qt.NoBrush)
                    p.drawRoundedRect(r.adjusted(1, 1, -1, -1), 3, 3)
                    p.setPen(Qt.NoPen)
                label = f"{name}  {ms:.1f}ms"
                if fm.horizontalAdvance(label) + 8 < r.width():
                    p.setPen(QColor("#ffffff"))
                    p.drawText(r.adjusted(4, 0, -2, 0), Qt.AlignVCenter | Qt.AlignLeft, label)
                    p.setPen(Qt.NoPen)
                else:
                    for text in (name, short[name]):
                        if text and fm.horizontalAdvance(text) + 8 < r.width():
                            p.setPen(QColor("#ffffff"))
                            p.drawText(r.adjusted(4, 0, -2, 0), Qt.AlignVCenter | Qt.AlignLeft, text)
                            p.setPen(Qt.NoPen)
                            break
            self._hits.append((QRectF(x, bar.y(), max(w, 3.0), bar.height()),
                               _fmt_stat(name, st, None if free_running else period)))
            x += w

        free = period - used
        if not free_running and free > 0:
            r = QRectF(x, bar.y(), bar.right() - x, bar.height())
            p.setBrush(QBrush(QColor(theme.TEXT_2), Qt.BDiagPattern))
            p.drawRoundedRect(r, 3, 3)
            label = f"free  {free:.1f}ms"
            if fm.horizontalAdvance(label) + 8 < r.width():
                p.setPen(QColor(theme.TEXT))
                p.drawText(r.adjusted(4, 0, -2, 0), Qt.AlignVCenter | Qt.AlignLeft, label)
                p.setPen(Qt.NoPen)
            sl = tm.get("sleep")
            tip = f"<b>free time</b><br>{free:.2f} ms ({100 * free / period:.1f}% of period)"
            if sl:
                tip += f"<br>measured sleep avg {sl['avg']:.2f} ms"
            self._hits.append((r, tip))

        if not free_running and used > period:
            mx = bar.x() + period * scale
            over = QRectF(mx, bar.y(), bar.right() - mx, bar.height())
            p.setBrush(QBrush(QColor(theme.CRITICAL), Qt.FDiagPattern))
            p.drawRect(over)
            p.setPen(QPen(QColor(theme.CRITICAL), 2))
            p.drawLine(QPointF(mx, bar.y() - 4), QPointF(mx, bar.bottom() + 4))
            p.setPen(Qt.NoPen)
            self._hits.insert(0, (over, f"<b>overrun</b><br>+{used - period:.2f} ms past the "
                                        f"{period:.2f} ms period"))

        # summary line
        fps = tm.get("fps")
        fps_text = f" · fps {fps:.1f}" if fps is not None else ""
        y = bar.bottom() + 4
        if free_running:
            text = f"free-running · loop {period:.1f}ms · used {used:.1f}ms{fps_text}"
        else:
            text = (f"period {period:.1f}ms · used {used:.1f}ms ({100 * used / period:.0f}%) · "
                    f"free {max(free, 0):.1f}ms{fps_text}")
        text += f" · avg over {tm.get('window', 0)} frames"
        line = QRectF(bar.x(), y, bar.width(), fm.height() + 4)
        p.setPen(QColor(theme.TEXT_2))
        p.drawText(line, Qt.AlignLeft | Qt.AlignVCenter, text)
        ovr = tm.get("overruns", 0)
        right = ""
        if not free_running and used > period:
            right = f"⚠ over budget +{used - period:.1f}ms · overruns {ovr}"
            p.setPen(QColor(theme.CRITICAL))
        elif ovr:
            right = f"overruns {ovr}"
        if right:
            if self._clickable:
                right += "  ›"
                font = QFont(p.font())
                font.setUnderline(True)
                p.setFont(font)
            w = p.fontMetrics().horizontalAdvance(right)
            p.drawText(line, Qt.AlignRight | Qt.AlignVCenter, right)
            self._overrun_rect = QRectF(line.right() - w - 4, line.y(), w + 8, line.height())
        else:
            self._overrun_rect = QRectF()
        p.end()

    def _on_overrun_text(self, pos) -> bool:
        return self._clickable and self._overrun_rect.contains(pos)

    def mouseMoveEvent(self, e):
        if self._on_overrun_text(e.position()):
            self.setCursor(Qt.PointingHandCursor)
            QToolTip.showText(e.globalPosition().toPoint(),
                              "Click for overrun diagnostics: which blocks are slow "
                              "in the frames that overran", self)
            return
        self.unsetCursor()
        for r, tip in self._hits:
            if r.contains(e.position()):
                QToolTip.showText(e.globalPosition().toPoint(), tip, self)
                return
        QToolTip.hideText()

    def mousePressEvent(self, e):
        if self._on_overrun_text(e.position()):
            self.overruns_clicked.emit()
        else:
            super().mousePressEvent(e)
