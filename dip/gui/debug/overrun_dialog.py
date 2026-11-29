"""Overrun diagnostics dialog: which blocks are slow in the frames that overran?"""
from __future__ import annotations

from typing import Callable

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QBrush, QColor, QFont
from PySide6.QtWidgets import (QAbstractItemView, QDialog, QFileDialog, QHBoxLayout,
                               QHeaderView, QLabel, QPushButton, QTableWidget, QTableWidgetItem,
                               QVBoxLayout)

from .. import theme
from .timing_bar import TimingBar

SUSPECT_COLS = ["Stage", "Normal avg ms", "Overrun avg ms", "Δ ms", "Max in overruns",
                "% of excess", "Top suspect ×"]
RECENT_COLS = ["Frame", "t (s)", "Frame ms", "Period ms", "Late by ms", "Top suspect"]


def _num(v, fmt="{:.2f}") -> str:
    return "—" if v is None else fmt.format(v)


def _item(text: str, align=Qt.AlignRight | Qt.AlignVCenter) -> QTableWidgetItem:
    it = QTableWidgetItem(text)
    it.setTextAlignment(align)
    return it


class OverrunDialog(QDialog):
    """Live (2 Hz) view of ``runner.overrun_report()``."""

    def __init__(self, runner, parent=None):
        super().__init__(parent)
        self.runner = runner
        self.setWindowTitle("Overrun diagnostics")
        self.setModal(False)
        self.resize(900, 720)
        lay = QVBoxLayout(self)

        intro = QLabel("An <b>overrun</b> is a frame that did not finish within its period "
                       "(1 / frequency). Below, block times are averaged <b>only over the frames "
                       "that overran</b>, and compared with the frames that were on time. "
                       "The block whose time grows most (Δ) is the likely cause.")
        intro.setWordWrap(True)
        intro.setStyleSheet(f"color: {theme.TEXT_2};")
        lay.addWidget(intro)

        self.summary = QLabel()
        self.summary.setTextFormat(Qt.RichText)
        lay.addWidget(self.summary)
        self.verdict = QLabel()
        self.verdict.setTextFormat(Qt.RichText)
        self.verdict.setWordWrap(True)
        lay.addWidget(self.verdict)

        lay.addWidget(self._title("In overrun frames"))
        self.bar_over = TimingBar(clickable_overruns=False)
        lay.addWidget(self.bar_over)
        lay.addWidget(self._title("In normal (on-time) frames"))
        self.bar_normal = TimingBar(clickable_overruns=False)
        lay.addWidget(self.bar_normal)

        lay.addWidget(self._title("Suspects (sorted by Δ = overrun avg − normal avg)"))
        self.table = self._table(SUSPECT_COLS)
        lay.addWidget(self.table, 2)
        lay.addWidget(self._title("Recent overruns"))
        self.recent = self._table(RECENT_COLS, stretch=len(RECENT_COLS) - 1)
        lay.addWidget(self.recent, 1)

        buttons = QHBoxLayout()
        self.pause_btn = QPushButton("Freeze")
        self.pause_btn.setCheckable(True)
        self.pause_btn.setToolTip("Stop refreshing this window (recording continues)")
        clear = QPushButton("Clear")
        clear.setToolTip("Reset the overrun counter and the diagnostics")
        clear.clicked.connect(self._clear)
        export = QPushButton("Export CSV…")
        export.setToolTip("One row per overrun frame with every block's time")
        export.clicked.connect(self._export)
        close = QPushButton("Close")
        close.clicked.connect(self.close)
        buttons.addWidget(self.pause_btn)
        buttons.addStretch(1)
        buttons.addWidget(clear)
        buttons.addWidget(export)
        buttons.addWidget(close)
        lay.addLayout(buttons)

        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh)
        self.timer.start(500)
        self.refresh()

    # ---------------------------------------------------------------- widgets
    @staticmethod
    def _title(text: str) -> QLabel:
        lbl = QLabel(text)
        f = QFont(lbl.font())
        f.setBold(True)
        lbl.setFont(f)
        return lbl

    @staticmethod
    def _table(cols: list[str], stretch: int = 0) -> QTableWidget:
        t = QTableWidget(0, len(cols))
        t.setHorizontalHeaderLabels(cols)
        t.verticalHeader().setVisible(False)
        t.setEditTriggers(QAbstractItemView.NoEditTriggers)
        t.setSelectionBehavior(QAbstractItemView.SelectRows)
        t.setAlternatingRowColors(True)
        hdr = t.horizontalHeader()
        for c in range(len(cols)):
            hdr.setSectionResizeMode(c, QHeaderView.Stretch if c == stretch
                                     else QHeaderView.ResizeToContents)
        return t

    # ---------------------------------------------------------------- refresh
    def refresh(self) -> None:
        if self.pause_btn.isChecked():     # frozen (the timer stops while hidden)
            return
        rep = self.runner.overrun_report()
        order = self.runner.pipeline.order
        if not rep["count"]:
            self.summary.setText(f"No overruns recorded yet ({rep['frames']} paced frames checked).")
            self.verdict.setText("")
        else:
            late = rep["late"]
            since = rep["since_last"]
            self.summary.setText(
                f"<b>{rep['count']}</b> overruns in {rep['frames']} frames "
                f"(<b>{rep['pct']:.1f}%</b>) · late by avg {late['avg']:.2f} ms, "
                f"max {late['max']:.2f} ms · last one {since} frame(s) ago")
            v = rep["verdict"]
            if v is not None:
                if v["is_block"]:
                    text = (f"Most likely cause: <b>{v['label']}</b>, which is "
                            f"+{v['delta']:.2f} ms slower in overrun frames "
                            f"({v['pct_excess']:.0f}% of the extra time).")
                else:
                    text = (f"Most of the extra time is <b>outside the blocks</b> "
                            f"({v['label']}, +{v['delta']:.2f} ms): the OS, the GUI thread or the "
                            f"sleep woke up late. Usually harmless jitter; if it is frequent, "
                            f"lower the frequency or the GUI load.")
                self.verdict.setText(text)
        for bar, tm in ((self.bar_over, rep["timing_overrun"]), (self.bar_normal, rep["timing_normal"])):
            if tm is not None:
                bar.set_timing(tm, order)
            else:
                bar.set_timing({}, order)
        self._fill_suspects(rep)
        self._fill_recent(rep)

    def _fill_suspects(self, rep):
        rows = rep["rows"]
        self.table.setRowCount(len(rows))
        top = rep["verdict"]["key"] if rep["verdict"] else None
        for i, r in enumerate(rows):
            cells = [
                _item(r["label"], Qt.AlignLeft | Qt.AlignVCenter),
                _item(_num(r["avg_normal"])),
                _item(_num(r["avg_overrun"])),
                _item(_num(r["delta"], "{:+.2f}")),
                _item(_num(r["max_overrun"])),
                _item(_num(r["pct_excess"], "{:.0f}%") if r["delta"] is not None else "—"),
                _item(str(r["top_suspect"]) if rep["count"] else "—"),
            ]
            for c, it in enumerate(cells):
                if r["key"] == top and rep["count"]:
                    it.setForeground(QBrush(QColor(theme.CRITICAL)))
                    f = it.font()
                    f.setBold(True)
                    it.setFont(f)
                elif not r["is_block"]:
                    it.setForeground(QBrush(QColor(theme.TEXT_2)))
                self.table.setItem(i, c, it)

    def _fill_recent(self, rep):
        recent = rep["recent"]
        self.recent.setRowCount(len(recent))
        for i, r in enumerate(recent):
            for c, text in enumerate([str(r["frame_id"]), f"{r['t']:.2f}", f"{r['frame_ms']:.2f}",
                                      f"{r['period_ms']:.2f}", f"{r['late_ms']:.2f}", r["suspect"]]):
                self.recent.setItem(i, c, _item(text, Qt.AlignLeft | Qt.AlignVCenter if c == 5
                                                else Qt.AlignRight | Qt.AlignVCenter))

    # ---------------------------------------------------------------- actions
    def _clear(self):
        self.runner.clear_overruns()
        self.refresh()

    def _export(self):
        path, _ = QFileDialog.getSaveFileName(self, "Export overrun frames",
                                              "recordings/overruns.csv", "CSV (*.csv)")
        if path:
            self.runner.overrun_log.export_csv(path, self.runner.pipeline.order)

    def showEvent(self, e):
        super().showEvent(e)
        self.timer.start(500)
        self.refresh()

    def hideEvent(self, e):
        self.timer.stop()
        super().hideEvent(e)
