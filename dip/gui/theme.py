"""Dark theme + chart colors (validated categorical palette, dark-surface steps)."""
from __future__ import annotations

from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication

SURFACE = "#191919"
PAGE = "#0b0b0b"
PANEL = "#222222"
TEXT = "#efefef"
TEXT_2 = "#9c9c9c"
GRID = "#303030"
AXIS = "#474747"
CRITICAL = "#dc3c3d"
GOOD = "#0aac23"

# Categorical slots in fixed order - assigned by entity index, never cycled.
SERIES = ["#338ced", "#e76624", "#00a888", "#d28e05", "#e24d8b", "#0aac23", "#9887ef", "#eb6263"]
OTHER = "#6b6b6b"   # neutral for entities past the 8th slot


def series_color(index: int) -> str:
    return SERIES[index] if 0 <= index < len(SERIES) else OTHER


def number_color(number: str | int | None) -> str:
    """Series color for a stage number: ``"3"`` -> 3rd color; ``"2.1"`` -> its group's (2nd) color.

    So in a grouped pipeline every stage takes its group's color.
    """
    if number is None:
        return OTHER
    head = str(number).split(".")[0]
    return series_color(int(head) - 1) if head.isdigit() else OTHER


def number_bgr(number: str | int | None) -> tuple[int, int, int]:
    c = QColor(number_color(number))
    return c.blue(), c.green(), c.red()


def series_bgr(index: int) -> tuple[int, int, int]:
    c = QColor(series_color(index))
    return c.blue(), c.green(), c.red()


def apply_dark_theme(app: QApplication) -> None:
    app.setStyle("Fusion")
    pal = QPalette()
    pal.setColor(QPalette.Window, QColor(PANEL))
    pal.setColor(QPalette.WindowText, QColor(TEXT))
    pal.setColor(QPalette.Base, QColor(SURFACE))
    pal.setColor(QPalette.AlternateBase, QColor(PANEL))
    pal.setColor(QPalette.ToolTipBase, QColor(SURFACE))
    pal.setColor(QPalette.ToolTipText, QColor(TEXT))
    pal.setColor(QPalette.Text, QColor(TEXT))
    pal.setColor(QPalette.Button, QColor("#2c2c2c"))
    pal.setColor(QPalette.ButtonText, QColor(TEXT))
    pal.setColor(QPalette.Highlight, QColor(SERIES[0]))
    pal.setColor(QPalette.HighlightedText, QColor("#ffffff"))
    pal.setColor(QPalette.PlaceholderText, QColor(TEXT_2))
    pal.setColor(QPalette.Disabled, QPalette.Text, QColor(TEXT_2))
    pal.setColor(QPalette.Disabled, QPalette.ButtonText, QColor(TEXT_2))
    pal.setColor(QPalette.Disabled, QPalette.WindowText, QColor(TEXT_2))
    app.setPalette(pal)
    app.setStyleSheet(
        f"QToolTip {{ color: {TEXT}; background: {SURFACE}; border: 1px solid {AXIS}; }}"
        f"QDockWidget::title {{ background: {PAGE}; padding: 4px; }}"
    )
