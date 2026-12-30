"""Air Synth stage [2]: skin, clean, candidates, hand_check and roles blocks, on drawn images only."""
import cv2
import numpy as np
import pytest

from dip.blocks import CleanMask, HandCandidate, HandCheck, HandRoles, HandSkin, PalmCandidates, hog
from dip.config import ConfigStore
from dip.core.block import BlockContext
from dip.core.registry import PIPELINES, discover
from dip.core.runner import PipelineRunner


def run(block, **inputs):
    """One frame. The inputs are read-only, as in a pipeline. Returns (result, measurements)."""
    ctx = BlockContext(0, 0.0, 1 / 30)
    ctx._sink = {}
    for value in inputs.values():
        if isinstance(value, np.ndarray):
            value.setflags(write=False)
    return block.process(ctx, **inputs), ctx._sink


def build():
    discover("pipelines")
    p = PIPELINES["air_synth"]("synthetic")
    p.validate()
    return p


def skin_block():
    """The skin block with the values the real pipeline gives it."""
    return build().nodes["skin"].block


def is_skin(block, bgr):
    out, _ = run(block, image=np.full((8, 8, 3), bgr, np.uint8))
    assert len(np.unique(out["image"])) == 1
    return out["image"][0, 0] == 255


def mask(*boxes, size=(200, 300)):
    """Black mask with white (x, y, w, h) boxes."""
    m = np.zeros(size, np.uint8)
    for x, y, w, h in boxes:
        m[y:y + h, x:x + w] = 255
    return m


@pytest.mark.parametrize("bgr,expected", [
    ((150, 180, 230), True),        # light, hue 11
    ((50, 70, 110), True),          # dark, hue 10
    ((150, 140, 220), True),        # pinkish, hue 176: the other side of 0
    ((112, 92, 120), True),         # a palm in cool light, hue 158
    ((150, 170, 180), False),       # beige wall, hue 20
    ((200, 120, 30), False),        # blue
    ((60, 180, 60), False),         # green
    ((128, 128, 128), False),       # gray
    ((10, 15, 25), False),          # almost black
], ids=["light", "dark", "pink", "cool", "beige", "blue", "green", "gray", "black"])
def test_skin_colors(bgr, expected):
    assert is_skin(skin_block(), bgr) == expected


def test_skin_each_half_has_its_own_range():
    picture = np.full((8, 20, 3), (150, 180, 230), np.uint8)        # hue 11 everywhere
    out, meas = run(HandSkin(), image=picture)
    assert (out["image"] == 255).all() and meas["coverage"].value == 1
    out, meas = run(HandSkin(left_hue_to=5), image=picture)
    assert not out["image"][:, :10].any() and (out["image"][:, 10:] == 255).all()
    assert meas["coverage"].value == 0.5
    out, _ = run(HandSkin(right_hue_from=8, right_hue_to=14), image=picture)    # not through 0
    assert (out["image"] == 255).all()
    out, _ = run(HandSkin(right_sat=(120, 200)), image=picture)
    assert (out["image"][:, :10] == 255).all() and not out["image"][:, 10:].any()


def test_clean_removes_specks_and_fills_holes():
    shape = mask((100, 50, 80, 100))
    dirty = shape.copy()
    dirty[10:40:10, 10:290:10] = 255                # specks
    dirty[70:140:20, 115:170:20] = 0                # one-pixel holes
    dirty[100:103, 130:133] = 0                     # a 3x3 hole
    out, meas = run(CleanMask(), mask=dirty)
    assert set(np.unique(out)) == {0, 255}
    assert np.count_nonzero(out != shape) <= 12     # only the corners get rounder
    assert meas["regions"].value == 1


def test_clean_keeps_finger_gap():
    fingers = mask((100, 50, 20, 100), (130, 50, 20, 100), (100, 150, 50, 40))
    out, _ = run(CleanMask(), mask=fingers)
    assert not out[50:140, 121:129].any()


def test_clean_deletes_small_regions():
    two = mask((20, 20, 30, 30), (100, 50, 80, 100))        # 900 and 8000 px
    out, meas = run(CleanMask(), mask=two)
    assert out[35, 35] == 255
    assert meas["regions"].value == 2
    out, meas = run(CleanMask(min_area=1500), mask=two)
    assert not out[:, :90].any() and out[100, 140] == 255
    assert meas["regions"].value == 1
    out, meas = run(CleanMask(), mask=mask((20, 20, 15, 15)))
    assert not out.any() and meas["regions"].value == 0


@pytest.mark.parametrize("value,regions", [(0, 0), (255, 1)], ids=["empty", "full"])
def test_clean_uniform_mask_is_unchanged(value, regions):
    m = np.full((200, 300), value, np.uint8)
    out, meas = run(CleanMask(), mask=m)
    assert np.array_equal(out, m)
    assert meas["regions"].value == regions


def test_clean_steps_can_be_switched_off():
    dirty = mask((100, 50, 80, 100), (10, 10, 1, 1))
    dirty[100, 140] = 0
    out, _ = run(CleanMask(open_ksize=1, close_ksize=1, min_area=0), mask=dirty)
    assert np.array_equal(out, dirty)
    out, _ = run(CleanMask(open_ksize=1, min_area=0), mask=dirty)       # only closing
    assert out[10, 10] == 255 and out[100, 140] == 255
    out, _ = run(CleanMask(close_ksize=1, min_area=0), mask=dirty)      # only opening
    assert out[10, 10] == 0 and out[100, 140] == 0


def discs(*xyr, size=(480, 640)):
    m = np.zeros(size, np.uint8)
    for x, y, r in xyr:
        cv2.circle(m, (x, y), r, 255, -1)
    return m


def places(m, **params):
    out, meas = run(PalmCandidates(**params), mask=m)
    assert out["distance"].shape == m.shape
    assert meas["count"].value == len(out["candidates"]) == len(meas["centers"].circles)
    return out["candidates"]


def near(place, x, y, tol=3):
    return np.hypot(place.center[0] - x, place.center[1] - y) <= tol


def drawn_hand(r):
    """An open hand at (300, 250) with palm radius r and spread fingers."""
    m = np.zeros((960, 1280), np.uint8)
    k = 2                                           # drawn larger, for smooth edges
    cv2.circle(m, (300 * k, 250 * k), round(r * k), 255, -1)
    for a in (-30, -10, 10, 30):
        tip = 2.7 * r * k * np.array([np.sin(np.radians(a)), -np.cos(np.radians(a))])
        cv2.line(m, (300 * k, 250 * k), (round(300 * k + tip[0]), round(250 * k + tip[1])), 255, round(0.42 * r * k))
    return np.where(cv2.resize(m, (640, 480), interpolation=cv2.INTER_AREA) > 127, 255, 0).astype(np.uint8)


@pytest.mark.parametrize("r", [10, 15, 22])         # about 2.3, 1.5 and 1 m away
def test_open_hand_at_playing_distance(r):
    clean, _ = run(CleanMask(), mask=drawn_hand(r))
    row = clean[round(250 - 2.2 * r)] > 0
    assert np.count_nonzero(np.diff(row.astype(int)) == 1) == 4         # the gaps stay open
    place = places(clean)[0]
    assert near(place, 300, 250, tol=0.35 * r) and place.radius == pytest.approx(r, rel=0.25)


def test_candidates_skip_shapes_wider_than_a_palm():
    assert places(discs((320, 200, 28))) == ()
    face = discs((320, 200, 28))
    cv2.ellipse(face, (320, 200), (28, 38), 0, 0, 360, 255, -1)         # a longer face
    assert places(face) == ()
    hand, = places(face | discs((380, 230, 15)))                        # beside it
    assert near(hand, 380, 230)
    assert len(places(face, max_radius=40)) == 1


def test_candidates_disc_gives_center_radius_and_box():
    place, = places(discs((300, 200, 15)))
    assert near(place, 300, 200)
    assert place.radius == pytest.approx(15, abs=2)
    x, y, w, h = place.box
    assert w == h == pytest.approx(2 * 3.2 * place.radius, abs=1)
    assert (x + w / 2, y + h / 2) == pytest.approx(place.center, abs=1)
    assert place.score is None


@pytest.mark.parametrize("tilt", [-30, 0, 30])
def test_candidates_find_palm_on_bare_arm(tilt):
    m = discs((300, 150, 18))
    dx, dy = np.sin(np.radians(tilt)), np.cos(np.radians(tilt))
    cv2.line(m, (300, 150), (int(300 + 500 * dx), int(150 + 500 * dy)), 255, 23)     # the arm
    for a in (-24, -8, 8, 24):                      # the fingers point away from it
        t = np.radians(tilt + a)
        cv2.line(m, (300, 150), (int(300 - 48 * np.sin(t)), int(150 - 48 * np.cos(t))), 255, 6)
    found = places(m)
    assert near(found[0], 300, 150, tol=6)
    assert len(found) <= 10


def test_candidates_are_sorted_and_limited():
    m = discs((120, 200, 15), (450, 200, 22), (300, 400, 7))        # the last is too small
    big, small = places(m)
    assert near(big, 450, 200) and near(small, 120, 200)
    only, = places(m, max_count=1)
    assert near(only, 450, 200)
    assert len(places(m, min_radius=5)) == 3


def test_candidates_image_shows_circles_on_the_picture():
    m = discs((300, 200, 20))
    picture = np.full((480, 640, 3), 90, np.uint8)
    out, _ = run(PalmCandidates(), mask=m, draw_on=picture)
    changed = (out["image"] != 90).any(axis=2)
    ys, xs = np.nonzero(changed)
    dist = np.hypot(xs - 300, ys - 200)
    r = out["candidates"][0].radius
    assert changed.any() and ((dist < 6) | (abs(dist - r) < 5)).all()       # center dot and circle
    assert (picture == 90).all()
    out, _ = run(PalmCandidates(), mask=m)          # without a picture: on the mask
    assert out["image"].shape == (480, 640, 3)


def test_candidates_boxes_are_drawn_on_the_picture():
    m = discs((300, 200, 20), (620, 240, 15))       # the second box reaches outside
    picture = np.full((480, 640, 3), 90, np.uint8)
    out, _ = run(PalmCandidates(), mask=m, draw_on=picture)
    changed = (out["boxes"] != 90).any(axis=2)
    for c in out["candidates"]:
        x, y, w, h = c.box
        assert changed[y, x] and changed[y + h, x]                          # left corners
        assert not changed[c.center[1], c.center[0]]                        # no circles here
    out, _ = run(PalmCandidates(), mask=m)          # without a picture: on the mask
    assert out["boxes"].shape == (480, 640, 3)


def test_candidates_empty_and_full_mask():
    assert places(discs()) == ()
    white = np.full((480, 640), 255, np.uint8)
    assert places(white) == ()                      # far too wide for a palm
    assert places(white, max_radius=300)


def stripes(vertical, low=60, high=180):
    """64x64 picture with 4 px stripes."""
    line = np.where(np.arange(64) // 4 % 2, high, low).astype(np.uint8)
    return np.tile(line, (64, 1)) if vertical else np.tile(line[:, None], (1, 64))


def test_hog_directions_contrast_and_length():
    f = hog.hog(np.array([stripes(True), stripes(False), stripes(True, 90, 150)]))
    assert f.shape == (3, 1764) == (3, hog.LENGTH)
    direction = f.reshape(3, -1, 9).sum(axis=1)
    assert direction[0].argmax() == 0               # vertical edges: change goes sideways
    assert direction[1].argmax() in (4, 5)          # horizontal edges: 90 degrees
    assert np.allclose(f[0], f[2], atol=0.02)       # half the contrast, same numbers
    assert hog.hog(np.zeros((0, 64, 64), np.uint8)).shape == (0, 1764)
    assert not hog.hog(np.full((1, 64, 64), 90, np.uint8)).any()


def test_hog_cut_repeats_the_edge_and_batch_equals_single():
    rng = np.random.default_rng(0)
    gray = rng.integers(0, 255, (100, 120), np.uint8)
    out = hog.cut(gray, (-64, 10, 64 + 20, 84))
    assert out.shape == (64, 64)
    assert (out[:, 0] == out[:, 40]).all()          # everything left of the picture is alike
    boxes = [(5, 5, 64, 64), (-20, 40, 90, 90), (10, 10, 30, 30)]
    together = hog.hog(hog.cuts(gray, boxes))
    for row, box in zip(together, boxes):
        assert np.allclose(row, hog.hog(hog.cuts(gray, [box]))[0])


@pytest.fixture
def model(tmp_path):
    """Accepts vertical stripes and rejects horizontal ones."""
    a, b = hog.hog(np.array([stripes(True), stripes(False)]))
    np.savez(tmp_path / "m.npz", weights=a - b, bias=0.0, layout=hog.LAYOUT)
    return tmp_path / "m.npz"


def striped_picture():
    """Vertical stripes on the left (a "hand"), horizontal ones on the right."""
    picture = np.full((200, 400, 3), 120, np.uint8)
    picture[50:114, 50:114] = stripes(True)[..., None]
    picture[50:114, 250:314] = stripes(False)[..., None]
    return picture


HAND = HandCandidate((82, 82), 10.0, (50, 50, 64, 64))
FACE = HandCandidate((282, 82), 10.0, (250, 50, 64, 64))


def test_hand_check_keeps_hands_and_draws_debug_views(model):
    picture = striped_picture()
    out, meas = run(HandCheck(model), image=picture, candidates=(FACE, HAND))
    hand, = out["hands"]
    assert hand.center == HAND.center and hand.score > 0 and HAND.score is None
    assert meas["count"].value == 1 and meas["best_score"].value == pytest.approx(hand.score)
    changed = lambda view: (out[view] != picture).any(axis=2)
    assert changed("image")[:, :200].any() and not changed("image")[:, 200:].any()
    assert out["cuts"].shape == (256, 640, 3)
    assert tuple(out["cuts"][126, 60]) == (0, 255, 0)
    assert not out["cuts"][:, 128:].any()                           # only the accepted hand
    out, _ = run(HandCheck(model, threshold=-3), image=picture, candidates=(FACE, HAND))
    assert [h.center for h in out["hands"]] == [HAND.center]        # its score is below -3


def test_hand_check_removes_doubles(model):
    second = HandCandidate((90, 82), 10.0, (58, 50, 64, 64))        # 0.8 radii away
    out, _ = run(HandCheck(model), image=striped_picture(), candidates=(second, HAND))
    assert len(out["hands"]) == 1
    out, _ = run(HandCheck(model, min_distance=0), image=striped_picture(), candidates=(second, HAND))
    assert len(out["hands"]) == 2
    assert out["hands"][0].score >= out["hands"][1].score


def test_hand_check_box_outside_and_no_candidates(model):
    outside = HandCandidate((5, 5), 30.0, (-91, -91, 192, 192))
    out, _ = run(HandCheck(model), image=striped_picture(), candidates=(outside,))
    assert out["cuts"].any()
    out, meas = run(HandCheck(model), image=striped_picture(), candidates=())
    assert out["hands"] == () and meas["count"].value == 0


def test_hand_check_missing_or_wrong_model(tmp_path):
    with pytest.raises(FileNotFoundError, match="train the classifier"):
        run(HandCheck(tmp_path / "no.npz"), image=striped_picture(), candidates=(HAND,))
    np.savez(tmp_path / "old.npz", weights=np.zeros(5), bias=0.0, layout=(32, 8, 9, 2))
    with pytest.raises(ValueError, match="train again"):
        run(HandCheck(tmp_path / "old.npz"), image=striped_picture(), candidates=(HAND,))


def hand(x, score, y=240, r=40):
    return HandCandidate((x, y), float(r), (x - 100, y - 100, 200, 200), score)


class Roles:
    """Runs HandRoles frame after frame on a gray 640x480 picture."""
    def __init__(self, fps=30, **params):
        self.block, self.fps, self.t = HandRoles(**params), fps, 0.0

    def __call__(self, *hands):
        ctx = BlockContext(0, self.t, 1 / self.fps)
        ctx._sink = {}
        self.t += 1 / self.fps
        picture = np.full((480, 640, 3), 90, np.uint8)
        picture.setflags(write=False)
        out = self.block.process(ctx, image=picture, hands=hands)
        self.image, self.meas = out["image"], ctx._sink
        for role in ("left", "right"):
            assert self.meas[f"{role}_found"].value == (out[role] is not None)
            assert (f"{role}_box" in self.meas) == (out[role] is not None)
        return out["left"], out["right"]


def test_roles_best_place_of_each_half():
    left, right = hand(130, 0.9), hand(500, 1.2)
    roles = Roles()
    assert roles(right, left, hand(560, 0.6, y=60), hand(60, 0.7, y=60)) == (left, right)
    assert roles.meas["left_box"].label == "LEFT" and roles.meas["right_box"].x == 400
    assert Roles()(right) == (None, right)
    assert Roles()() == (None, None)


def test_roles_ignore_the_middle():
    assert Roles()(hand(320, 3), hand(290, 3), hand(350, 3)) == (None, None)
    assert Roles(middle_gap=0)(hand(290, 3), hand(350, 3)) != (None, None)


def test_roles_two_limits():
    weak, strong = hand(130, 0.1), hand(130, 0.6)
    roles = Roles()
    assert roles(weak)[0] is None
    assert roles(strong)[0] is strong
    for _ in range(20):                                 # longer than the memory
        assert roles(weak)[0] is weak
    far = hand(130, 0.1, y=440)                         # a weak place elsewhere isn't this hand
    for _ in range(10):
        last = roles(far)[0]
    assert last is None


def test_roles_known_hand_is_kept_until_another_is_clearly_better():
    known, similar, better = hand(130, 0.8), hand(130, 1.1, y=440), hand(130, 1.5, y=440)
    roles = Roles()
    roles(known)
    assert roles(similar, known)[0] is known
    assert roles(better, known)[0] is better


@pytest.mark.parametrize("fps,frames", [(10, 1), (30, 4)])
def test_roles_memory_is_measured_in_seconds(fps, frames):
    roles, known = Roles(fps), hand(500, 0.8)
    roles(known)
    for _ in range(frames):
        assert roles()[1] is known
    assert roles()[1] is None
    assert roles(hand(500, 0.1))[1] is None             # forgotten: it needs the high limit again


def test_roles_warn_about_two_hands_in_one_half():
    roles = Roles()
    roles(hand(130, 0.8), hand(130, 0.7, y=440))
    assert roles.meas["both_in_one_zone"].value == 1
    roles(hand(130, 0.8), hand(130, 0.7, y=440), hand(500, 0.6))
    assert roles.meas["both_in_one_zone"].value == 0
    roles(hand(130, 0.8), hand(130, 0.2, y=440))
    assert roles.meas["both_in_one_zone"].value == 0


def test_roles_reset_forgets():
    roles = Roles()
    roles(hand(130, 0.8), hand(500, 0.8))
    roles.block.reset()
    assert roles() == (None, None)


def test_roles_draws_named_boxes():
    roles = Roles()
    roles(hand(130, 0.8), hand(500, 0.8))
    colors = HandRoles._COLORS
    has = lambda color, part: (part == color).all(axis=2).any()
    left, right = roles.image[:, :240], roles.image[:, 400:]
    assert has(colors["left"], left) and not has(colors["left"], right)
    assert has(colors["right"], right) and not has(colors["right"], left)
    roles()                                             # both are only remembered
    assert has(HandRoles._HELD, roles.image[:, :240])
    assert not has(colors["left"], roles.image) and not has(colors["right"], roles.image)


def test_air_synth_hand_detection_runs():
    p = build()
    assert [p.label(n) for n in ("skin", "clean", "candidates", "hand_check", "roles")] == \
        ["[2.1] skin", "[2.2] clean", "[2.3] candidates", "[2.4] hand_check", "[2.5] roles"]
    runner = PipelineRunner(p, ConfigStore(p))
    runner.run_frames(5)
    snap = runner.latest()
    assert not snap.errors
    assert {"skin.coverage", "clean.regions", "candidates.count", "hand_check.count",
            "roles.left_found", "roles.right_found", "roles.both_in_one_zone"} <= set(snap.channels)
