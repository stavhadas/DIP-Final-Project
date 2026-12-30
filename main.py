"""Entry point.

    python main.py                                  # default app (apps.DEFAULT_APP) on its pipeline
    python main.py --app blob_trail                 # another app (on its own pipeline)
    python main.py --pipeline example               # a pipeline alone, no app
    python main.py --pipeline air_synth_calibration   # skin color calibration, with a START button
    python main.py --mode prod                      # final output only
    python main.py --source synthetic               # no camera needed
    python main.py --source clip.mp4 --preset presets/default.yaml
    python main.py --headless --source synthetic --frames 200
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from dip.config import ConfigStore            # noqa: E402
from dip.config.calibration import apply_calibration, calibration_path  # noqa: E402
from dip.core.app_runner import AppRunner     # noqa: E402
from dip.core.registry import APPS, PIPELINES, discover  # noqa: E402
from dip.core.runner import PipelineRunner    # noqa: E402

FALLBACK_PIPELINE = "example"


def parse_args(argv=None):
    ap = argparse.ArgumentParser(description="DIP pipeline runner")
    ap.add_argument("--app", default=None,
                    help="registered app (default: apps.DEFAULT_APP; 'none' = pipeline only)")
    ap.add_argument("--pipeline", default=None,
                    help="registered pipeline (default: the app's pipeline)")
    ap.add_argument("--source", default=None,
                    help="camera | camera:N | synthetic | video file | image file/folder")
    ap.add_argument("--mode", choices=["debug", "prod"], default=None,
                    help="view to open (default: the pipeline's own, usually debug)")
    ap.add_argument("--config", default=None, help="config YAML (default: configs/<pipeline>.yaml)")
    ap.add_argument("--no-calibration", action="store_true",
                    help="ignore configs/calibration/<pipeline>.yaml")
    ap.add_argument("--preset", default=None, help="GUI preset YAML (default: last used)")
    ap.add_argument("--headless", action="store_true", help="no GUI; run --frames and print timing")
    ap.add_argument("--frames", type=int, default=200)
    ap.add_argument("--list", action="store_true", help="list registered pipelines and apps")
    return ap.parse_args(argv)


def resolve_run(app_arg: str | None, pipeline_arg: str | None,
                default_app: str | None) -> tuple[str, str | None]:
    """Which (pipeline, app) to run.

    * no arguments          -> the default app, on its pipeline
    * --pipeline X          -> pipeline X alone (no app)
    * --app Y               -> app Y on its pipeline
    * --app Y --pipeline X  -> app Y on pipeline X
    * --app none            -> no app (pipeline: --pipeline or the fallback)
    """
    if app_arg is not None and app_arg.lower() == "none":
        app = None
    elif app_arg is not None:
        app = app_arg
    elif pipeline_arg is None:
        app = default_app
    else:
        app = None
    if app is not None and app not in APPS:
        raise ValueError(f"unknown app {app!r}; available: {sorted(APPS)}")
    pipeline = pipeline_arg or (APPS[app].pipeline if app else None) or FALLBACK_PIPELINE
    if pipeline not in PIPELINES:
        raise ValueError(f"unknown pipeline {pipeline!r}; available: {sorted(PIPELINES)}")
    return pipeline, app


def print_timing(runner: PipelineRunner) -> None:
    snap = runner.latest()
    if snap is None:
        print("no frames were run")
        return
    tm = snap.timing
    w = max([16] + [len(snap.label(n)) + 4 for n in tm["blocks"]]
            + [len(snap.group_label(g)) + 2 for g in snap.groups])

    def row(label, st):
        print(f"{label:<{w}}{st['avg']:>10.3f}{st['p95']:>10.3f}{st['max']:>10.3f}")

    print(f"\n{'stage':<{w}}{'avg ms':>10}{'p95 ms':>10}{'max ms':>10}")
    if snap.groups:
        for g, stages in snap.groups.items():
            if g in tm["groups"]:
                row(snap.group_label(g), tm["groups"][g])
            for name in stages:
                if name in tm["blocks"]:
                    row("  " + snap.label(name), tm["blocks"][name])
    else:
        for name, st in tm["blocks"].items():
            row(snap.label(name), st)
    row("(all blocks)", tm["work"])
    period = f"{tm['period_ms']:.1f} ms" if tm["period_ms"] else "free-running"
    print(f"\nperiod {period} · fps {tm['fps']:.1f} · overruns {tm['overruns']} · "
          f"frames {snap.frame_id + 1}")
    if snap.errors:
        print("\nerrors in last frame:")
        for stage, err in snap.errors.items():
            print(f"  {snap.label(stage)}: {err.strip().splitlines()[-1]}")


def print_app(app_runner: AppRunner) -> None:
    a = app_runner.latest()
    print(f"\napp {app_runner.app.name}: ", end="")
    if a is None:
        print("no updates")
        return
    timing = a.timing or {}
    up = timing.get("update") or {}
    print(f"{a.tick + 1} updates · update avg {up.get('avg', 0):.2f} ms · "
          f"latency {a.latency_ms:.1f} ms · fps {timing.get('fps', 0):.1f}")
    if a.waiting_for:
        print(f"  waiting for: {', '.join(a.waiting_for)}")
    if a.error:
        print(f"  error: {a.error.strip().splitlines()[-1]}")


def main() -> int:
    args = parse_args()
    discover("pipelines")
    discover("apps")
    import apps
    default_app = getattr(apps, "DEFAULT_APP", None)
    if args.list:
        print("pipelines:\n  " + "\n  ".join(sorted(PIPELINES)))
        print("apps:")
        for name, cls in sorted(APPS.items()):
            mark = "   (default)" if name == default_app else ""
            print(f"  {name}  -> pipeline {cls.pipeline}{mark}")
        return 0
    try:
        pipeline_name, app_name = resolve_run(args.app, args.pipeline, default_app)
    except ValueError as e:
        print(e)
        return 2

    pipeline = PIPELINES[pipeline_name](args.source)
    pipeline.validate()
    app = APPS[app_name]() if app_name else None
    if app is not None:
        try:
            app.validate(pipeline)
        except Exception as e:
            print(e)
            return 2
    store = ConfigStore(pipeline, app)
    config = Path(args.config) if args.config else ROOT / "configs" / f"{pipeline_name}.yaml"
    if config.is_file():
        for w in store.load(config):
            print(f"[config] {w}")
    else:
        store.path = config      # "Save" will create it
    if not args.no_calibration:
        for line in apply_calibration(store, calibration_path(pipeline_name)):
            print(f"[calibration] {line}")
    runner = PipelineRunner(pipeline, store)
    app_runner = AppRunner(app, runner) if app is not None else None

    if args.headless:
        if app_runner:
            app_runner.start()
        try:
            runner.run_frames(args.frames)
        finally:
            if app_runner:
                app_runner.stop()
        print_timing(runner)
        if app_runner:
            print_app(app_runner)
        return 0

    import pyqtgraph as pg
    from PySide6.QtWidgets import QApplication

    from dip.gui import theme
    from dip.gui.main_window import MainWindow

    qt_app = QApplication(sys.argv)
    theme.apply_dark_theme(qt_app)
    pg.setConfigOptions(antialias=True, background=theme.SURFACE, foreground=theme.TEXT_2)
    win = MainWindow(runner, pipeline_name, args.mode or pipeline.start_mode, args.preset, app_runner=app_runner)
    runner.start()
    if app_runner:
        app_runner.start()
    win.show()
    try:
        return qt_app.exec()
    finally:
        if app_runner:
            app_runner.stop()
        runner.stop()


if __name__ == "__main__":
    sys.exit(main())
