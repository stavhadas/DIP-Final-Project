"""Skin color calibration: the blocks, the file and the settings layer, on drawn images only."""
import sys

import cv2
import numpy as np
import pytest
import yaml

import main
from dip.blocks import CleanMask, HandSkin, PalmCandidates, PalmSamples, SkinFit
from dip.config import ConfigStore
from dip.config.calibration import apply_calibration, save_calibration
from dip.core.block import BlockContext
from dip.core.registry import PIPELINES, discover
from dip.core.runner import PipelineRunner

SPOTS = {"left": (205, 264), "right": (435, 264)}       # the default circles
COOL, WARM, NORMAL = (158, 60), (8, 90), (176, 80)      # hue, saturation
ENTER = {"type": "key", "down": True, "key": 0x01000004, "text": "\r", "repeat": False}


def bgr(hue, sat, val=170):
    return tuple(int(v) for v in cv2.cvtColor(np.uint8([[[hue, sat, val]]]), cv2.COLOR_HSV2BGR)[0, 0])


def picture(**hands):
    """Gray room with a palm and fingers of the given (hue, saturation) at the circles."""
    img = np.full((480, 640, 3), 120, np.uint8)
    for hand, tone in hands.items():
        x, y = SPOTS[hand]
        cv2.circle(img, (x, y), 15, bgr(*tone), -1)
        for dx in (-12, -4, 4, 12):
            cv2.line(img, (x + dx, y - 7), (x + dx, y - 40), bgr(*tone), 5)
    noise = np.random.default_rng(0).normal(0, 3, img.shape)
    return np.clip(img + noise, 0, 255).astype(np.uint8)


class Player:
    """Runs palm_samples and skin_fit with a clock of its own, 10 frames a second."""

    def __init__(self, path):
        self.samples, self.fit = PalmSamples(), SkinFit(path)
        self.fit.name, self.t = "skin_fit", 0.0

    def frame(self, image, *events):
        ctx = BlockContext(0, self.t, 0.1, list(events))
        ctx._sink = {}
        image.setflags(write=False)
        s = self.samples.process(ctx, image=image)
        self.out = self.fit.process(ctx, image=image, left=s["left"], right=s["right"], circles=s["circles"])
        self.meas = {k: v.value for k, v in ctx._sink.items() if hasattr(v, "value")}
        self.t = round(self.t + 0.1, 3)
        return self.out

    def play(self, image, seconds, *events):
        for i in range(round(seconds * 10)):
            self.frame(image, *(events if i == 0 else ()))
        return self.out["result"]


def palms_found(image, skin):
    """Hands that the real blocks find with these saved values."""
    ctx = BlockContext(0, 0.0, 0.1)
    ctx._sink = {}
    mask = CleanMask().process(ctx, mask=HandSkin(**skin).process(ctx, image=image)["image"])
    found = PalmCandidates().process(ctx, mask=mask)["candidates"]
    return {h for h, (x, y) in SPOTS.items()
            if any(np.hypot(c.center[0] - x, c.center[1] - y) < 8 for c in found)}


@pytest.mark.parametrize("left,right", [(COOL, COOL), (WARM, WARM), (NORMAL, NORMAL), (COOL, WARM), ((0, 80), (150, 60))],
                         ids=["cool", "warm", "normal", "mixed", "around0"])
def test_calibration_finds_both_hands(tmp_path, left, right):
    path, image = tmp_path / "c.yaml", picture(left=left, right=right)
    player = Player(path)
    result = player.play(image, 8.5, ENTER)
    assert result["left"] and result["right"]
    assert player.meas["left_ok"] == player.meas["right_ok"] == player.meas["progress"] == 1
    data = yaml.safe_load(path.read_text())
    assert data["info"]["left"] == data["info"]["right"] == "calibrated"
    assert palms_found(image, data["skin"]) == {"left", "right"}


def test_a_hand_that_fails_is_not_saved(tmp_path):
    path = tmp_path / "c.yaml"
    player = Player(path)
    player.play(picture(right=COOL), 8.5, ENTER)
    data = yaml.safe_load(path.read_text())
    assert data["info"]["left"] == "not found" and data["info"]["right"] == "calibrated"
    assert data["skin"] and all(k.startswith("right_") for k in data["skin"])
    # an old result isn't kept after a failure
    player.play(picture(), 8.5, ENTER)
    assert yaml.safe_load(path.read_text())["skin"] == {}


def test_a_skin_colored_wall_is_not_a_hand(tmp_path):
    player = Player(tmp_path / "c.yaml")
    wall = np.full((480, 640, 3), bgr(*WARM), np.uint8)
    assert player.play(wall, 8.5, ENTER) == {"left": None, "right": None}


def test_steps_start_timer_collect_and_try_again(tmp_path):
    path, image = tmp_path / "c.yaml", picture(left=COOL, right=COOL)
    player = Player(path)
    player.play(image, 20)                                          # waits for START
    x, y, w, h = SkinFit._button(image.shape)
    click = dict(type="mouse", x=x + 5, y=y + 5, button=1, stage="skin_fit", port="image")
    player.frame(image, {**click, "x": 5, "y": 100}, {**click, "stage": "cam"}, {**ENTER, "down": False})
    assert player.fit._step == 0
    player.play(image, 4.9, click)
    assert player.fit._step == 1 and player.meas["progress"] == 0
    player.play(image, 1.5)
    assert player.fit._step == 2 and 0 < player.meas["progress"] < 1
    player.play(image, 1, ENTER)                                    # ignored while collecting
    assert player.fit._step == 2 and not path.exists()
    player.play(image, 2)
    assert player.fit._step == 3 and path.exists()
    path.unlink()
    player.play(image, 1)
    assert not path.exists()                                        # written once
    player.play(image, 8.5, click)                                  # TRY AGAIN
    assert player.fit._step == 3 and path.exists()
    player.fit.reset()
    assert player.frame(image)["result"] is None and player.fit._step == 0


def test_hands_before_the_timer_ends_are_not_sampled(tmp_path):
    player = Player(tmp_path / "c.yaml")
    player.play(picture(left=WARM, right=WARM), 4.9, ENTER)
    result = player.play(picture(left=COOL, right=COOL), 4)
    assert result["left"]["hue_from"] > 140 and 140 < result["left"]["hue_to"] < 180


def test_save_failure_is_shown(tmp_path):
    (tmp_path / "file").write_text("")
    player = Player(tmp_path / "file" / "c.yaml")
    player.play(picture(left=COOL, right=COOL), 8.5, ENTER)
    assert player.fit._texts()[0] == "Could not save"


# -------------------------------------------------- settings layer and main
def build(name="air_synth"):
    discover("pipelines")
    p = PIPELINES[name]("synthetic")
    p.validate()
    return p


def test_calibration_is_on_top_of_the_config_but_not_saved_with_it(tmp_path):
    p = build()
    store, cal, config = ConfigStore(p), tmp_path / "cal.yaml", tmp_path / "config.yaml"
    config.write_text(yaml.safe_dump({"skin": {"left_hue_from": 130, "left_hue_to": 12}}))
    save_calibration(cal, {"skin": {"left_hue_from": 150, "left_hue_to": 170}}, {"made": "now"})
    store.load(config)
    message, = apply_calibration(store, cal)
    assert "made now" in message
    store.apply_pending()
    assert p.nodes["skin"].block.p.left_hue_from == 150 and not store.is_dirty()
    store.set("skin", "left_hue_to", 160)                           # moved by hand
    assert store.is_dirty()
    store.save()
    assert not store.is_dirty() and store.get("skin", "left_hue_from") == 150
    saved = yaml.safe_load(config.read_text())["skin"]
    assert saved["left_hue_from"] == 130 and saved["left_hue_to"] == 160
    store.revert()                                                  # back to the start: with calibration
    assert store.get("skin", "left_hue_from") == 150 and store.get("skin", "left_hue_to") == 170


@pytest.mark.parametrize("content", [None, "", "a: [", "skin: {left_hue_to: 3}", "- 1"],
                         ids=["missing", "empty", "broken", "no_info", "list"])
def test_missing_or_broken_calibration_keeps_the_normal_values(tmp_path, content):
    store, path = ConfigStore(build()), tmp_path / "c.yaml"
    if content is not None:
        path.write_text(content)
    messages = apply_calibration(store, path)
    assert len(messages) == (content is not None)
    assert store.get("skin", "left_hue_to") == 15


def test_main_reads_the_calibration_unless_told_not_to(tmp_path, monkeypatch, capsys):
    path = tmp_path / "c.yaml"
    save_calibration(path, {"skin": {"left_hue_to": 3}}, {"made": "now"})
    monkeypatch.setattr(main, "calibration_path", lambda name: path)
    args = ["main.py", "--headless", "--source", "synthetic", "--frames", "1", "--pipeline", "air_synth"]
    for extra, expected in (([], True), (["--no-calibration"], False)):
        monkeypatch.setattr(sys, "argv", args + extra)
        assert main.main() == 0
        assert ("[calibration] using c.yaml" in capsys.readouterr().out) == expected


def test_calibration_pipeline_runs_and_opens_in_prod_mode():
    p = build("air_synth_calibration")
    assert p.start_mode == "prod" and build().start_mode == "debug"
    assert p.label("skin_fit") == "[2.2] skin_fit" and p.display == ("skin_fit", "image")
    runner = PipelineRunner(p, ConfigStore(p))
    runner.run_frames(3)
    assert not runner.latest().errors
