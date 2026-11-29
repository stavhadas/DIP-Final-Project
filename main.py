"""Entry point.

    python main.py                                  # debug GUI, example pipeline, webcam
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
from dip.core.registry import PIPELINES, discover  # noqa: E402
from dip.core.runner import PipelineRunner    # noqa: E402


def parse_args():
    ap = argparse.ArgumentParser(description="DIP pipeline runner")
    ap.add_argument("--pipeline", default="example", help="registered pipeline name")
    ap.add_argument("--source", default=None,
                    help="camera | camera:N | synthetic | video file | image file/folder")
    ap.add_argument("--mode", choices=["debug", "prod"], default="debug")
    ap.add_argument("--config", default=None, help="config YAML (default: configs/<pipeline>.yaml)")
    ap.add_argument("--preset", default=None, help="GUI preset YAML (default: last used)")
    ap.add_argument("--headless", action="store_true", help="no GUI; run --frames and print timing")
    ap.add_argument("--frames", type=int, default=200)
    ap.add_argument("--list", action="store_true", help="list registered pipelines and exit")
    return ap.parse_args()


def print_timing(runner: PipelineRunner) -> None:
    snap = runner.latest()
    if snap is None:
        print("no frames were run")
        return
    tm = snap.timing
    print(f"\n{'stage':<16}{'avg ms':>10}{'p95 ms':>10}{'max ms':>10}")
    for name, st in tm["blocks"].items():
        print(f"{snap.label(name):<16}{st['avg']:>10.3f}{st['p95']:>10.3f}{st['max']:>10.3f}")
    work = tm["work"]
    print(f"{'(all blocks)':<16}{work['avg']:>10.3f}{work['p95']:>10.3f}{work['max']:>10.3f}")
    period = f"{tm['period_ms']:.1f} ms" if tm["period_ms"] else "free-running"
    print(f"\nperiod {period} · fps {tm['fps']:.1f} · overruns {tm['overruns']} · "
          f"frames {snap.frame_id + 1}")
    if snap.errors:
        print("\nerrors in last frame:")
        for stage, err in snap.errors.items():
            print(f"  {snap.label(stage)}: {err.strip().splitlines()[-1]}")


def main() -> int:
    args = parse_args()
    discover("pipelines")
    if args.list:
        print("\n".join(sorted(PIPELINES)))
        return 0
    if args.pipeline not in PIPELINES:
        print(f"unknown pipeline {args.pipeline!r}; available: {sorted(PIPELINES)}")
        return 2

    pipeline = PIPELINES[args.pipeline](args.source)
    pipeline.validate()
    store = ConfigStore(pipeline)
    config = Path(args.config) if args.config else ROOT / "configs" / f"{args.pipeline}.yaml"
    if config.is_file():
        for w in store.load(config):
            print(f"[config] {w}")
    else:
        store.path = config      # "Save" will create it
    runner = PipelineRunner(pipeline, store)

    if args.headless:
        runner.run_frames(args.frames)
        print_timing(runner)
        return 0

    import pyqtgraph as pg
    from PySide6.QtWidgets import QApplication

    from dip.gui import theme
    from dip.gui.main_window import MainWindow

    app = QApplication(sys.argv)
    theme.apply_dark_theme(app)
    pg.setConfigOptions(antialias=True, background=theme.SURFACE, foreground=theme.TEXT_2)
    win = MainWindow(runner, args.pipeline, args.mode, args.preset)
    runner.start()
    win.show()
    try:
        return app.exec()
    finally:
        runner.stop()


if __name__ == "__main__":
    sys.exit(main())
