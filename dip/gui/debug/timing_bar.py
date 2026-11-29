"""Timing bar: how one pipeline period is spent.

100% width = the fixed period (1 / frequency). Segments: each block's average
time (topological order), framework overhead, then the free time left. If the
loop is slower than the period, the period sits at a marker and the overrun
past it is drawn in red.

Grouped pipelines: blocks are colored by group and a labeled bracket above
the bar marks each group's span. Right-click (or click a bracket) to switch to
one segment per group.
"""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QMenu, QSizePolicy, QToolTip, QWidget

from .. import theme

GAP = 2.0          # px surface gap between segments
BAR_H = 24.0
BRACKET_H = 18.0   # group brackets above the bar (grouped pipelines only)


def _fmt_stat(name: str, st: dict, period: float | None) -> str:
    pct = f"   {100 * st['avg'] / period:.1f}% of period" if period else ""
    return (f"<b>{name}</b><br>avg {st['avg']:.2f} ms{pct}<br>"
            f"min {st['min']:.2f} · max {st['max']:.2f} · p95 {st['p95']:.2f} ms<br>"
            f"last {st['last']:.2f} ms  (n={st['n']})")


class TimingBar(QWidget):
    overruns_clicked = Signal()      # the "overruns N" text was clicked
    mode_changed = Signal(bool)      # True = one segment per group

    def __init__(self, parent=None, clickable_overruns: bool = True):
        super().__init__(parent)
        self.setMouseTracking(True)
        self.setMinimumHeight(int(BAR_H) + 30)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self._timing: dict | None = None
        self._order: list[str] = []
        self._errors: set[str] = set()
        self._hits: list[tuple[QRectF, str]] = []
        self._group_hits: list[QRectF] = []      # brackets / group segments (click = toggle)
        self._clickable = clickable_overruns
        self._numbers: dict[str, str] = {}
        self._groups: dict[str, list[str]] = {}
        self.by_group = False
        self._overrun_rect = QRectF()

    def set_timing(self, timing: dict, order: list[str], errors=(),
                   numbers: dict[str, str] | None = None,
                   groups: dict[str, list[str]] | None = None) -> None:
        """``numbers``/``groups`` as in ``FrameSnapshot`` (default: flat run order)."""
        self._timing = timing
        self._order = order
        self._errors = set(errors)
        self._numbers = numbers or {n: str(i + 1) for i, n in enumerate(order)}
        if bool(groups) != bool(self._groups):
            self.setMinimumHeight(int(BAR_H + 30 + (BRACKET_H if groups else 0)))
        self._groups = dict(groups or {})
        self.update()

    def set_by_group(self, on: bool) -> None:
        on = bool(on)
        if on != self.by_group:
            self.by_group = on
            self.mode_changed.emit(on)
            self.update()

    # ---------------------------------------------------------------- drawing
    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.fillRect(self.rect(), QColor(theme.SURFACE))
        self._hits = []
        self._group_hits = []
        tm = self._timing
        fm = p.fontMetrics()
        grouped = bool(self._groups)
        top = 6 + (BRACKET_H if grouped else 0)
        bar = QRectF(8, top, self.width() - 16, BAR_H)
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
        overhead = tm.get("overhead")
        num = self._numbers
        group_stats = tm.get("groups") or {}
        by_group = grouped and self.by_group
        # segment: (label, ms, color, stats, short label, errored, group)
        segs = []
        if by_group:
            for gi, (g, stages) in enumerate(self._groups.items(), start=1):
                st = group_stats.get(g)
                if st:
                    segs.append((f"[{gi}] {g}", st["avg"], theme.series_color(gi - 1), st,
                                 f"[{gi}]", bool(self._errors & set(stages)), g))
        else:
            group_of = {s: g for g, stages in self._groups.items() for s in stages}
            for n in self._order:
                st = tm["blocks"].get(n)
                if st:
                    segs.append((f"[{num.get(n, '?')}] {n}", st["avg"],
                                 theme.number_color(num.get(n)), st, f"[{num.get(n, '?')}]",
                                 n in self._errors, group_of.get(n)))
        if overhead:
            segs.append(("framework overhead", overhead["avg"], theme.AXIS, overhead, "", False, None))
        for label, st in tm.get("extra", ()):     # e.g. "late start" in the overrun diagnostics
            segs.append((label, st["avg"], theme.OTHER, st, "", False, None))
        used = sum(s[1] for s in segs)
        if not period:
            period = used or 1.0
        total = max(period, used)
        scale = bar.width() / total if total > 0 else 0

        # track
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(theme.PAGE))
        p.drawRoundedRect(bar, 4, 4)

        x = bar.x()
        spans: dict[str, list[float]] = {}            # group -> [x0, x1] (blocks mode)
        for name, ms, color, st, short, errored, group in segs:
            w = ms * scale
            r = QRectF(x, bar.y(), max(0.0, w - GAP), bar.height())
            if r.width() > 0.5:
                p.setBrush(QColor(color))
                p.drawRoundedRect(r, 3, 3)
                if errored:
                    p.setPen(QPen(QColor(theme.CRITICAL), 2))
                    p.setBrush(Qt.NoBrush)
                    p.drawRoundedRect(r.adjusted(1, 1, -1, -1), 3, 3)
                    p.setPen(Qt.NoPen)
                for text in (f"{name}  {ms:.1f}ms", name, short):
                    if text and fm.horizontalAdvance(text) + 8 < r.width():
                        p.setPen(QColor("#ffffff"))
                        p.drawText(r.adjusted(4, 0, -2, 0), Qt.AlignVCenter | Qt.AlignLeft, text)
                        p.setPen(Qt.NoPen)
                        break
            hit = QRectF(x, bar.y(), max(w, 3.0), bar.height())
            tip = _fmt_stat(name, st, None if free_running else period)
            if by_group and group:
                tip += "<br><i>click: show per block</i>"
                self._group_hits.append(hit)
            self._hits.append((hit, tip))
            if grouped and not by_group and group:
                sp = spans.setdefault(group, [x, x + w])
                sp[1] = x + w
            x += w

        # group brackets above the bar
        if spans:
            small = QFont(p.font())
            small.setPointSizeF(max(6.0, small.pointSizeF() - 1))
            p.setFont(small)
            sfm = p.fontMetrics()
            gindex = {g: i for i, g in enumerate(self._groups, start=1)}
            for g, (x0, x1) in spans.items():
                gi = gindex[g]
                x1 -= GAP
                if x1 - x0 < 2:
                    continue
                yl = bar.y() - 4
                p.setPen(QPen(QColor(theme.series_color(gi - 1)), 2))
                p.drawLine(QPointF(x0 + 1, yl), QPointF(x1 - 1, yl))
                p.drawLine(QPointF(x0 + 1, yl), QPointF(x0 + 1, yl + 3))
                p.drawLine(QPointF(x1 - 1, yl), QPointF(x1 - 1, yl + 3))
                st = group_stats.get(g)
                label = f"[{gi}] {g}"
                full = f"{label}  {st['avg']:.1f}ms" if st else label
                text_r = QRectF(x0 + 2, 3, x1 - x0 - 4, yl - 5)
                p.setPen(QColor(theme.TEXT_2))
                for text in (full, label, f"[{gi}]"):
                    if sfm.horizontalAdvance(text) <= text_r.width():
                        p.drawText(text_r, Qt.AlignLeft | Qt.AlignVCenter, text)
                        break
                hit = QRectF(x0, 2, x1 - x0, bar.y() - 2)
                self._group_hits.append(hit)
                tip = (_fmt_stat(label, st, None if free_running else period) if st
                       else f"<b>{label}</b>")
                self._hits.append((hit, tip + "<br><i>click: show per group</i>"))
            p.setFont(QFont(self.font()))
            p.setPen(Qt.NoPen)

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

    def _on_group_hit(self, pos) -> bool:
        return any(r.contains(pos) for r in self._group_hits)

    def contextMenuEvent(self, e):
        if not self._groups:
            return
        menu = QMenu(self)
        for text, on in (("Show per block", False), ("Show per group", True)):
            a = menu.addAction(text)
            a.setCheckable(True)
            a.setChecked(self.by_group == on)
            a.triggered.connect(lambda _=False, on=on: self.set_by_group(on))
        menu.exec(e.globalPos())

    def mouseMoveEvent(self, e):
        if self._on_overrun_text(e.position()):
            self.setCursor(Qt.PointingHandCursor)
            QToolTip.showText(e.globalPosition().toPoint(),
                              "Click for overrun diagnostics: which blocks are slow "
                              "in the frames that overran", self)
            return
        if self._on_group_hit(e.position()):
            self.setCursor(Qt.PointingHandCursor)
        else:
            self.unsetCursor()
        for r, tip in self._hits:
            if r.contains(e.position()):
                QToolTip.showText(e.globalPosition().toPoint(), tip, self)
                return
        QToolTip.hideText()

    def mousePressEvent(self, e):
        if self._on_overrun_text(e.position()):
            self.overruns_clicked.emit()
        elif e.button() == Qt.LeftButton and self._on_group_hit(e.position()):
            self.set_by_group(not self.by_group)
        else:
            super().mousePressEvent(e)
