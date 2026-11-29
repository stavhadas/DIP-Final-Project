"""Main window: prod mode (final output only) and debug mode (all the tools)."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QByteArray, QSettings, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import (QDockWidget, QFileDialog, QLabel, QMainWindow, QMessageBox,
                               QStackedWidget, QTabWidget, QVBoxLayout, QWidget)

from dip.core.runner import PipelineRunner

from . import theme
from .debug.config_panel import ConfigPanel
from .debug.dataflow import DataflowView
from .debug.overlay_panel import OverlayPanel
from .debug.overrun_dialog import OverrunDialog
from .debug.presets import Preset
from .debug.stages import APP, StageSidebar, StageView, stage_ids
from .debug.stats_panel import StatsPanel
from .debug.timing_bar import TimingBar
from .image_widget import ImageView

GUI_HZ = 30
SETTINGS = ("dip-final-project", "gui")


class ClickableLabel(QLabel):
    """A status-bar label that acts like a link."""
    clicked = Signal()

    def __init__(self, text: str = ""):
        super().__init__(text)
        self.setTextFormat(Qt.RichText)
        self.setCursor(Qt.PointingHandCursor)

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.clicked.emit()
        super().mousePressEvent(e)


class MainWindow(QMainWindow):
    def __init__(self, runner: PipelineRunner, pipeline_name: str, mode: str = "debug",
                 preset_path: str | None = None, app_runner=None):
        super().__init__()
        self.runner = runner
        self.store = runner.store
        self.recorder = runner.recorder
        self.pipeline_name = pipeline_name
        self.app_runner = app_runner            # active app (or None)
        self._last_app_tick = -1
        self.mode = "debug"
        self.preset_path: Path | None = None
        self._debug_state: QByteArray | None = None
        self._last_frame = -1
        self._forced = True
        self._tick = 0
        self._overrun_dialog: OverrunDialog | None = None
        self.settings = QSettings(*SETTINGS)
        self.resize(1500, 950)

        ids = stage_ids(runner.pipeline)
        if app_runner is not None:
            ids.append((f"{APP}.image", APP, "image"))      # the app's rendered frame
        self._ids = ids
        numbers = dict(runner.pipeline.numbers)
        groups = {g.name: list(g.stages) for g in runner.pipeline.groups.values()}

        # ---------------------------------------------------------- central
        self.stack = QStackedWidget()
        self.prod_view = ImageView(show_header=False)
        self.prod_view.placeholder = "waiting for the pipeline…"
        self.prod_view.setFocusPolicy(Qt.StrongFocus)
        self.prod_view.clicked.connect(self._prod_clicked)
        debug_central = QWidget()
        dl = QVBoxLayout(debug_central)
        dl.setContentsMargins(0, 0, 0, 0)
        dl.setSpacing(0)
        self.timing_bar = TimingBar()
        self.timing_bar.overruns_clicked.connect(self.show_overrun_diagnostics)
        self.timing_bar.mode_changed.connect(self._timing_mode_changed)
        dl.addWidget(self.timing_bar)
        self.stage_view = StageView(ids, numbers)
        self.stage_view.tile_clicked.connect(self._tile_clicked)
        self.dataflow = DataflowView(runner.pipeline)
        self.dataflow.stage_activated.connect(self._toggle_stage)
        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        self.tabs.addTab(self.stage_view, "Stages")
        self.tabs.addTab(self.dataflow, "Dataflow")
        self.tabs.currentChanged.connect(lambda _: self._force_refresh())
        dl.addWidget(self.tabs, 1)
        self.stack.addWidget(self.prod_view)
        self.stack.addWidget(debug_central)
        self.setCentralWidget(self.stack)

        # ------------------------------------------------------------ docks
        self.sidebar = StageSidebar(ids, numbers, groups)
        self.sidebar.selection_changed.connect(self.stage_view.set_stages)
        self.sidebar.selection_changed.connect(lambda _: self._force_refresh())
        self.overlay_panel = OverlayPanel()
        self.overlay_panel.changed.connect(self._force_refresh)
        self.config_panel = ConfigPanel(self.store, numbers, groups)
        self.config_panel.status_changed.connect(self._update_title)
        self.stats_panel = StatsPanel(self.recorder, numbers, groups)
        self.docks = [
            self._dock("Stages", self.sidebar, Qt.LeftDockWidgetArea),
            self._dock("Overlays & labels", self.overlay_panel, Qt.LeftDockWidgetArea),
            self._dock("Config", self.config_panel, Qt.RightDockWidgetArea),
            self._dock("Statistics", self.stats_panel, Qt.BottomDockWidgetArea),
        ]
        self.resizeDocks([self.docks[0], self.docks[2]], [230, 380], Qt.Horizontal)
        self.resizeDocks([self.docks[3]], [260], Qt.Vertical)

        self._build_actions()
        self._build_status()

        self.timer = QTimer(self)
        self.timer.timeout.connect(self._on_timer)
        self.timer.start(int(1000 / GUI_HZ))

        # ----------------------------------------------------------- preset
        preset_path = preset_path or self.settings.value("last_preset", None)
        if preset_path and Path(preset_path).is_file():
            self.load_preset(preset_path, quiet=True)
        else:
            self.sidebar.set_selected([ids[0][0], ids[-1][0]] if ids else [])
        self.set_mode(mode)
        self._update_title()

    def _dock(self, title, widget, area) -> QDockWidget:
        d = QDockWidget(title, self)
        d.setObjectName(f"dock_{title}")
        d.setWidget(widget)
        d.setFeatures(QDockWidget.DockWidgetMovable | QDockWidget.DockWidgetFloatable |
                      QDockWidget.DockWidgetClosable)
        self.addDockWidget(area, d)
        return d

    # ---------------------------------------------------------------- actions
    def _action(self, text, shortcut, fn, menu=None, debug_only=False, checkable=False):
        a = QAction(text, self)
        if shortcut:
            a.setShortcut(QKeySequence(shortcut))
        a.setCheckable(checkable)
        a.triggered.connect(fn)
        self.addAction(a)              # keeps shortcuts alive when the menu bar is hidden
        if menu is not None:
            menu.addAction(a)
        if debug_only:
            self._debug_actions.append(a)
        return a

    def _build_actions(self):
        self._debug_actions: list[QAction] = []
        mb = self.menuBar()
        f = mb.addMenu("&File")
        self._action("Load config…", "Ctrl+O", self.config_panel.load_dialog, f, True)
        self._action("Save config", "Ctrl+S", self.config_panel.save, f, True)
        self._action("Save config as…", "Ctrl+Shift+S", self.config_panel.save_as_dialog, f, True)
        f.addSeparator()
        self._action("Load preset…", "Ctrl+P", self.load_preset_dialog, f, True)
        self._action("Save preset", "Ctrl+Alt+P", self.save_preset, f, True)
        self._action("Save preset as…", "Ctrl+Shift+P", self.save_preset_dialog, f, True)
        f.addSeparator()
        self._action("Quit", "Ctrl+Q", self.close, f)

        run = mb.addMenu("&Run")
        self.pause_action = self._action("Pause", "Space", self.toggle_pause, run, True, True)
        self._action("Step one frame", "Right", self.step, run, True)
        self._action("Reset blocks (and app)", "Ctrl+R", self.reset_all, run, True)

        view = mb.addMenu("&View")
        self._action("Toggle prod / debug", "F1", self.toggle_mode, view)
        self._action("Fullscreen", "F11", self.toggle_fullscreen, view)
        view.addSeparator()
        for d in self.docks:
            view.addAction(d.toggleViewAction())

        tb = self.addToolBar("Run")
        tb.setObjectName("toolbar_run")
        tb.addAction(self.pause_action)
        for a in self._debug_actions:
            if a.text() in ("Step one frame", "Reset blocks (and app)"):
                tb.addAction(a)
        self.toolbar = tb

    def _build_status(self):
        sb = self.statusBar()
        self.status_frame = QLabel()
        self.status_perf = QLabel()
        self.status_state = QLabel()
        self.status_overruns = ClickableLabel()
        self.status_overruns.setToolTip("Click for overrun diagnostics: which blocks are slow "
                                        "in the frames that overran")
        self.status_overruns.clicked.connect(self.show_overrun_diagnostics)
        self.status_app = QLabel()
        self.status_app.setVisible(self.app_runner is not None)
        for w in (self.status_app, self.status_state, self.status_frame, self.status_perf,
                  self.status_overruns):
            sb.addPermanentWidget(w)

    def show_overrun_diagnostics(self):
        if self._overrun_dialog is None:
            self._overrun_dialog = OverrunDialog(self.runner, self)
            self._overrun_dialog.set_by_group(self.timing_bar.by_group)
        self._overrun_dialog.show()
        self._overrun_dialog.raise_()
        self._overrun_dialog.activateWindow()

    # ------------------------------------------------------------------- mode
    def set_mode(self, mode: str):
        if mode not in ("prod", "debug"):
            mode = "debug"
        if mode == "prod" and self.mode == "debug":
            self._debug_state = self.saveState()
        self.mode = mode
        prod = mode == "prod"
        for d in self.docks:
            d.setVisible(not prod)
        if not prod and self._debug_state is not None:
            self.restoreState(self._debug_state)
        self.menuBar().setVisible(not prod)
        self.toolbar.setVisible(not prod)
        self.statusBar().setVisible(not prod)
        for a in self._debug_actions:
            a.setEnabled(not prod)
        self.stack.setCurrentWidget(self.prod_view if prod else self.stack.widget(1))
        if prod:
            self.prod_view.setFocus()
        self._last_frame = -1
        self._last_app_tick = -1
        self._update_title()

    def toggle_mode(self):
        self.set_mode("debug" if self.mode == "prod" else "prod")

    def toggle_fullscreen(self):
        self.showNormal() if self.isFullScreen() else self.showFullScreen()

    def toggle_pause(self):
        paused = self.runner.toggle_pause()
        self.pause_action.setChecked(paused)

    def step(self):
        if not self.runner.paused:
            self.runner.pause()
            self.pause_action.setChecked(True)
        self.runner.step()

    # ----------------------------------------------------------------- events
    def reset_all(self):
        self.runner.request_reset()
        if self.app_runner is not None:
            self.app_runner.request_reset()

    def _post_event(self, event: dict):
        """Keyboard / mouse input goes to the app if there is one, else to the pipeline."""
        (self.app_runner or self.runner).post_event(event)

    def _post_key(self, e, down: bool):
        self._post_event({"type": "key", "down": down, "key": int(e.key()),
                                "text": e.text(), "repeat": e.isAutoRepeat()})

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape and self.isFullScreen():
            self.showNormal()
            return
        self._post_key(e, True)
        super().keyPressEvent(e)

    def keyReleaseEvent(self, e):
        self._post_key(e, False)
        super().keyReleaseEvent(e)

    def _prod_clicked(self, x, y, button):
        # x, y are in the shown image's pixels: the app's frame if it has one
        a = self.app_runner.latest() if self.app_runner else None
        disp = (APP, "image") if a is not None and a.image is not None else self.runner.pipeline.display
        self._post_event({"type": "mouse", "x": x, "y": y, "button": button,
                          "stage": disp[0] if disp else None,
                          "port": disp[1] if disp else None})

    def _toggle_stage(self, stage: str):
        """Dataflow double-click: show/hide all outputs of ``stage`` in the Stages tab."""
        mine = [sid for sid, st, _ in self._ids if st == stage]
        sel = self.sidebar.selected()
        if all(s in sel for s in mine):
            self.sidebar.set_selected([s for s in sel if s not in mine])
            self.statusBar().showMessage(f"{self.runner.pipeline.label(stage)} hidden from Stages", 3000)
        else:
            self.sidebar.set_selected(sel + mine)
            self.tabs.setCurrentWidget(self.stage_view)

    def _timing_mode_changed(self, by_group: bool):
        if self._overrun_dialog is not None:
            self._overrun_dialog.set_by_group(by_group)

    def _force_refresh(self):
        """Redraw views on the next timer tick even if no new frame arrived (paused)."""
        self._last_frame = -1
        self._forced = True

    def _tile_clicked(self, stage, port, x, y, button):
        self._post_event({"type": "mouse", "x": x, "y": y, "button": button,
                          "stage": stage, "port": port})

    # --------------------------------------------------------------- refresh
    def _on_timer(self):
        self._tick += 1
        snap = self.runner.latest()
        if self.runner.fatal_error:
            self.status_state.setText("⚠ pipeline stopped (see console)")
            self.status_state.setStyleSheet(f"color: {theme.CRITICAL};")
            self.prod_view.placeholder = "pipeline stopped:\n" + self.runner.fatal_error.strip().splitlines()[-1]
            self.prod_view.update()
        if snap is None:
            return
        new = snap.frame_id != self._last_frame
        self._last_frame = snap.frame_id
        app_snap = self.app_runner.latest() if self.app_runner else None
        app_new = app_snap is not None and app_snap.tick != self._last_app_tick
        if app_new:
            self._last_app_tick = app_snap.tick
        if self.mode == "prod":
            if app_snap is not None and app_snap.image is not None:
                if app_new:
                    self.prod_view.set_image(app_snap.image)
            elif new:
                self.prod_view.set_image(snap.display_image())   # no app (or no app image yet)
            return
        if new:
            self.overlay_panel.update_from(snap)
        if new or app_new:
            if self.tabs.currentWidget() is self.stage_view:
                self.stage_view.update_from(snap, self.overlay_panel.active(),
                                            self.overlay_panel.target(),
                                            self.overlay_panel.active_labels(), app_snap)
        forced, self._forced = self._forced, False
        if self.tabs.currentWidget() is self.dataflow and (forced or self._tick % 15 == 0):
            self.dataflow.update_from(snap)
        if self._tick % 3 == 0:
            self.timing_bar.set_timing(snap.timing, snap.order, snap.errors,
                                       snap.numbers, snap.groups)
            self._update_status(snap)
            self._update_app_status(app_snap)
        if self._tick % 15 == 0:
            self._update_title()
        if self._tick % 6 == 0:
            self.sidebar.update_from(snap, app_snap)
        if self._tick % 2 == 0:
            self.stats_panel.update_plots(snap.t)
        if self._tick % 15 == 0:
            self.stats_panel.refresh_channels()

    def _update_status(self, snap):
        tm = snap.timing
        work = tm.get("work") or {}
        self.status_frame.setText(f"frame {snap.frame_id}")
        self.status_perf.setText(f"fps {tm.get('fps', 0):.1f} · loop {work.get('avg', 0):.1f} ms ·")
        ovr = tm.get("overruns", 0)
        color = theme.CRITICAL if ovr else theme.TEXT_2
        self.status_overruns.setText(f"<a style='color:{color}' href='#'>overruns {ovr}</a>")
        if not self.runner.fatal_error:
            if self.runner.paused:
                self.status_state.setText("⏸ paused")
                self.status_state.setStyleSheet(f"color: {theme.SERIES[3]};")
            elif snap.errors:
                self.status_state.setText(f"⚠ {len(snap.errors)} stage error(s)")
                self.status_state.setStyleSheet(f"color: {theme.CRITICAL};")
            else:
                self.status_state.setText("● running")
                self.status_state.setStyleSheet(f"color: {theme.GOOD};")

    def _update_app_status(self, a):
        if self.app_runner is None:
            return
        name = self.app_runner.app.name
        if self.app_runner.fatal_error:
            text, color = f"app {name}: stopped (see console) ·", theme.CRITICAL
        elif a is None:
            text, color = f"app {name}: starting… ·", theme.TEXT_2
        else:
            up = (a.timing or {}).get("update") or {}
            text = (f"app {name} · {(a.timing or {}).get('fps', 0):.1f} fps · "
                    f"{up.get('avg', 0):.1f} ms · latency {a.latency_ms:.0f} ms")
            color = theme.TEXT_2
            if a.error:
                text += " · ⚠ error"
                color = theme.CRITICAL
            elif a.waiting_for:
                text += " · waiting for " + ", ".join(a.waiting_for)
            text += " ·"
        self.status_app.setText(text)
        self.status_app.setStyleSheet(f"color: {color};")
        self.status_app.setToolTip(a.error if a is not None and a.error else
                                   (self.app_runner.fatal_error or ""))

    def _update_title(self):
        dirty = " *" if self.store.is_dirty() else ""
        preset = f" · preset {self.preset_path.stem}" if self.preset_path else ""
        app = f" · app {self.app_runner.app.name}" if self.app_runner else ""
        self.setWindowTitle(f"DIP · {self.pipeline_name}{app} · {self.mode}{preset}{dirty}")

    # ---------------------------------------------------------------- presets
    def current_preset(self) -> Preset:
        state = self.saveState() if self.mode == "debug" else self._debug_state
        return Preset(
            mode=self.mode,
            selected_stages=self.sidebar.selected(),
            focused_stage=self.stage_view.focused,
            overlays=self.overlay_panel.enabled(),
            labels=self.overlay_panel.labels_enabled(),
            overlay_target=self.overlay_panel.target(),
            central_tab="dataflow" if self.tabs.currentWidget() is self.dataflow else "stages",
            recorded=self.recorder.selected(),
            group_plots=self.stats_panel.group_box.isChecked(),
            collapsed_groups=self.sidebar.collapsed_groups(),
            timing_by_group=self.timing_bar.by_group,
            window_state=bytes(state.toBase64()).decode() if state is not None else None,
        )

    def apply_preset(self, preset: Preset) -> list[str]:
        warnings = []
        missing = self.sidebar.set_selected(preset.selected_stages)
        warnings += [f"stage '{m}' does not exist; skipped" for m in missing]
        self.stage_view.set_focused(preset.focused_stage)
        self.overlay_panel.set_target(preset.overlay_target)
        self.overlay_panel.set_enabled(preset.overlays)
        self.overlay_panel.set_labels_enabled(preset.labels)
        self.tabs.setCurrentWidget(self.dataflow if preset.central_tab == "dataflow"
                                   else self.stage_view)
        self.stats_panel.group_box.setChecked(preset.group_plots)
        self.sidebar.set_collapsed_groups(preset.collapsed_groups)
        self.timing_bar.set_by_group(preset.timing_by_group)
        self.stats_panel.set_recorded(preset.recorded)
        if preset.window_state:
            state = QByteArray.fromBase64(preset.window_state.encode())
            if self.mode == "debug":
                self.restoreState(state)
            self._debug_state = state
        self.set_mode(preset.mode)
        return warnings

    def load_preset(self, path, quiet=False):
        try:
            preset, warnings = Preset.load(path)
        except Exception as e:
            QMessageBox.warning(self, "Preset", f"Could not load {path}:\n{e}")
            return
        warnings += self.apply_preset(preset)
        self.preset_path = Path(path)
        self.settings.setValue("last_preset", str(Path(path).resolve()))
        self._update_title()
        if warnings:
            print("[preset] " + "\n[preset] ".join(warnings))
            if not quiet:
                QMessageBox.information(self, "Preset loaded with warnings", "\n".join(warnings))

    def load_preset_dialog(self):
        path, _ = QFileDialog.getOpenFileName(self, "Load preset", "presets", "YAML (*.yaml *.yml)")
        if path:
            self.load_preset(path)

    def save_preset(self):
        if self.preset_path is None:
            return self.save_preset_dialog()
        self.current_preset().save(self.preset_path)
        self.statusBar().showMessage(f"preset saved to {self.preset_path}", 3000)

    def save_preset_dialog(self):
        path, _ = QFileDialog.getSaveFileName(self, "Save preset",
                                              str(self.preset_path or "presets/preset.yaml"),
                                              "YAML (*.yaml *.yml)")
        if path:
            self.preset_path = Path(path)
            self.save_preset()
            self.settings.setValue("last_preset", str(Path(path).resolve()))
            self._update_title()

    # ------------------------------------------------------------------ close
    def closeEvent(self, e):
        if self.store.is_dirty():
            r = QMessageBox.question(self, "Unsaved config",
                                     "The config has unsaved changes. Save before quitting?",
                                     QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel)
            if r == QMessageBox.Cancel:
                e.ignore()
                return
            if r == QMessageBox.Save:
                self.config_panel.save()
        self.timer.stop()
        self.runner.stop()
        e.accept()
