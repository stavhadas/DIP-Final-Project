"""Scripts that train the hand / not hand classifier. No downloads, drawn images only."""
import cv2
import numpy as np
import pytest

from dip.blocks import HandCandidate, hog
from training.hand_check import make_dataset as md
from training.hand_check import svm, train
from training.hand_check.common import OTHER, POSE_OF, playing_scale
from training.hand_check.download import is_big_enough, parse_labels

BOX = (100, 50, 80, 160)                        # a tall box: fingers up, the palm is low


def place(x, y, r=26):
    return HandCandidate((x, y), r, (x - 83, y - 83, 166, 166))


@pytest.mark.parametrize("p,fits,outside", [
    (place(140, 170), True, False),             # palm in the lower part
    (place(140, 130), True, False),             # in the middle (a fist)
    (place(140, 60), False, False),             # at the fingertips: unclear
    (place(140, 212), False, False),            # just below the box: unclear
    (place(140, 240), False, True),             # on the arm
    (place(300, 130), False, True),             # a face next to it
    (place(140, 170, r=70), False, False),      # far too big for this hand
], ids=["palm", "middle", "tips", "wrist", "arm", "face", "too-big"])
def test_labeling_rule(p, fits, outside):
    assert (md.fits(p, BOX), md.outside(p, BOX)) == (fits, outside)


def test_photo_becomes_labeled_examples(tmp_path, monkeypatch):
    photo = np.full((480, 640, 3), (140, 120, 90), np.uint8)
    skin = (120, 150, 200)
    cv2.circle(photo, (150, 220), 38, skin, -1)                     # hand with fingers
    for dx in (-27, -9, 9, 27):
        cv2.line(photo, (150 + dx, 210), (150 + int(dx * 1.6), 120), skin, 12)
    cv2.circle(photo, (450, 200), 38, skin, -1)                     # face
    monkeypatch.setattr(md, "HAGRID", tmp_path)
    cv2.imwrite(str(tmp_path / "a.jpg"), photo)
    info = {"user": "u", "part": "dev", "labels": ["four"],
            "boxes": [[95 / 640, 112 / 480, 110 / 640, 150 / 480]]}
    examples, hands = md.examples_of(md.live_blocks(None), "a", info)
    assert sorted(e["label"] for e in examples) == [md.NOT_HAND, md.HAND]
    hand, = (e for e in examples if e["label"] == md.HAND)
    assert hand["gesture"] == "four" and hand["person"] == "u"
    # shrunk to playing distance: a palm of 11-20 px, a third of the labeled box
    assert hands[0]["found"] and 33 <= hands[0]["size"] <= 60
    # the wide cut shows the same place with more around it, at the same scale
    m = (md.WIDE_SIZE - hog.SIZE) // 2
    middle = hand["wide"][m:-m, m:-m]
    assert middle.shape == hand["cut"].shape
    assert np.abs(middle.astype(int) - hand["cut"]).mean() < 8


def test_label_file_may_be_cut_off():
    text = '{"a": {"bboxes": [[0, 0, 1, 1]], "user_id": "x"}, "b": {"bboxes": [[0, 0'
    assert parse_labels(text) == {"a": {"bboxes": [[0, 0, 1, 1]], "user_id": "x"}}
    assert list(parse_labels('{"a": {"k": 1}, "b": {"k": 2}}')) == ["a", "b"]


def test_hand_size_is_measured_on_the_live_picture():
    label = {"bboxes": [[0.1, 0.1, 0.25, 0.3]]}
    assert is_big_enough(label, (910, 512), 60)             # 270 px wide live: 67 px
    assert not is_big_enough(label, (910, 512), 70)


def test_photos_are_shrunk_to_playing_distance():
    small, big = [0.5, 0.5, 0.1, 0.1], [0.1, 0.1, 0.3, 0.4]
    scales = [playing_scale(f"p{i}", [small, big], 500, 500) for i in range(200)]
    radii = np.array(scales) * 150 / 3
    assert 11 <= radii.min() < 12 and 19 < radii.max() <= 20
    assert scales[0] == playing_scale("p0", [small, big], 500, 500)     # always the same
    assert playing_scale("a", [[0, 0, 0.01, 0.01]], 640, 480) == 1      # never enlarged


def test_classes():
    assert len(POSE_OF) == 9 and len(OTHER) == 17
    assert not set(POSE_OF) & set(OTHER)


def test_svm_separates_with_the_widest_margin():
    # the known answer: the middle between the closest points (-1 and 3) is x = 1
    x = np.array([[-1, 0], [-3, 2], [-2, -5], [3, 0], [5, 4], [4, -3]], np.float32)
    y = np.array([0, 0, 0, 1, 1, 1], bool)
    w = svm.train(x, y, 100)
    assert -w[2] / w[0] == pytest.approx(1, abs=0.05)
    assert abs(w[1]) < 0.02 * w[0]
    assert ((svm.score(x, w) > 0) == y).all()


def test_svm_gives_both_classes_equal_weight():
    rng = np.random.default_rng(0)                  # overlapping classes, 20 times more non-hands
    x = np.concatenate([rng.normal(-1, 1, (4000, 1)), rng.normal(1, 1, (200, 1))]).astype(np.float32)
    w = svm.train(x, np.arange(4200) >= 4000, 1)
    assert -w[1] / w[0] == pytest.approx(0, abs=0.15)


def test_a_person_is_in_one_fold_only():
    person = np.random.default_rng(0).integers(0, 50, 1000).astype(str)
    fold = train.folds_by_person(person, 5)
    assert set(fold) == set(range(5))
    assert all(len(set(fold[person == p])) == 1 for p in set(person))


def test_training_measures():
    scores = np.array([5., 4, 3, 2, 1, 0])
    hand = np.array([True, False, True, False, False, True])
    assert train.false_accepts(scores, hand, 1.0) == 1
    assert train.false_accepts(scores, hand, 0.5) == pytest.approx(1 / 3)
    photo = np.array(["a", "b", "b", "c", "c", "a"])        # c has no hand
    assert train.best_is_hand(scores, hand, photo) == 0.5
    assert train.best_is_hand(scores, hand, photo, 2) == 1


def test_altered_copy_keeps_size_and_place():
    wide = np.full((96, 96), 100, np.uint8)
    cv2.circle(wide, (48, 48), 10, 200, -1)
    rng = np.random.default_rng(0)
    for _ in range(20):
        ys, xs = np.nonzero((a := train.alter(wide, rng)) > a.min() + 20)
        assert a.shape == (64, 64)
        assert (xs.mean(), ys.mean()) == pytest.approx((31.5, 31.5), abs=1)
