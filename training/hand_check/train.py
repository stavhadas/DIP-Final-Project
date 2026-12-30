"""Stage B: train the hand / not hand classifier on the labeled dataset.

Uses only the development part. 5-fold cross-validation, split by person, chooses
C and the score limit; the final model is then trained on all of it.

"False accepts" below: the part of the non-hands that is accepted when the limit
lets --pass-rate of the hands pass. Lower is better.
"""
from __future__ import annotations

import argparse
import datetime
import json
from pathlib import Path

import cv2
import numpy as np

from dip.blocks import hog
from dip.blocks.hands import MODEL

from . import svm
from .common import DATASET


def load(part: str) -> dict:
    """The hands and non-hands of one part. Hands that don't gesture (resting on a
    table, hanging down) are left out: the player's hands are raised."""
    with np.load(DATASET / "examples.npz") as f:
        if tuple(f["layout"]) != hog.LAYOUT:
            raise SystemExit("the dataset was made with other HOG sizes: run make_dataset again")
        keep = (f["part"] == part) & (f["label"] >= 0) & (f["gesture"] != "no_gesture")
        data = {k: f[k][keep] for k in ("cut", "wide", "label", "gesture", "photo", "person")}
        data["settings"] = str(f["settings"])
    data["label"] = data["label"] == 1
    data["hog"] = features(data["cut"])
    return data


def features(cuts: np.ndarray) -> np.ndarray:
    return np.concatenate([hog.hog(cuts[i:i + 2000]) for i in range(0, max(1, len(cuts)), 2000)])


def alter(wide: np.ndarray, rng) -> np.ndarray:
    """A mirrored (or not), rotated copy with another brightness."""
    side = len(wide)
    turn = cv2.getRotationMatrix2D(((side - 1) / 2,) * 2, rng.uniform(-40, 40), 1)
    turn[:, 2] -= (side - hog.SIZE) / 2         # keep the middle
    out = cv2.warpAffine(wide, turn, (hog.SIZE, hog.SIZE), borderMode=cv2.BORDER_REPLICATE)
    if rng.random() < 0.5:
        out = out[:, ::-1]
    return np.clip(out * rng.uniform(0.6, 1.4) + rng.uniform(-20, 20), 0, 255).astype(np.uint8)


def altered(wides: np.ndarray, copies: int, rng) -> np.ndarray:
    return features(np.array([alter(w, rng) for w in wides for _ in range(copies)],
                             np.uint8).reshape(-1, hog.SIZE, hog.SIZE))


def folds_by_person(person: np.ndarray, count: int, seed: int = 0) -> np.ndarray:
    """The fold of every example. All examples of a person are in one fold."""
    people, index = np.unique(person, return_inverse=True)
    return (np.random.default_rng(seed).permutation(len(people)) % count)[index]


def limit_for(scores: np.ndarray, hand: np.ndarray, pass_rate: float) -> float:
    return float(np.quantile(scores[hand], 1 - pass_rate))


def false_accepts(scores: np.ndarray, hand: np.ndarray, pass_rate: float) -> float:
    return float((scores[~hand] >= limit_for(scores, hand, pass_rate)).mean())


def best_is_hand(scores: np.ndarray, hand: np.ndarray, photo: np.ndarray, among: int = 1) -> float:
    """In how many photos is a hand among the best places? Photos without a proposed
    hand don't count."""
    right = []
    for i in np.split(np.argsort(photo, kind="stable"),
                      np.cumsum(np.unique(photo, return_counts=True)[1])[:-1]):
        if hand[i].any():
            right.append(hand[i[np.argsort(-scores[i])[:among]]].any())
    return float(np.mean(right))


def text(values) -> str:
    return f"{100 * np.mean(values):5.1f}% (+-{100 * np.std(values):.1f})"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--folds", type=int, default=5)
    ap.add_argument("--c", type=float, nargs="+", default=[0.001, 0.01, 0.1, 1], help="values of C to try")
    ap.add_argument("--pass-rate", type=float, default=0.95, help="part of the hands that must pass (0.95)")
    ap.add_argument("--copies", type=int, default=2, help="altered copies of every hand (default 2)")
    ap.add_argument("--no-hard-negatives", action="store_true", help="skip learning from mistakes")
    ap.add_argument("--out", type=Path, default=MODEL)
    args = ap.parse_args()

    rng = np.random.default_rng(0)
    data = load("dev")
    x, y, rate = data["hog"], data["label"], args.pass_rate
    fold = folds_by_person(data["person"], args.folds)
    owner = np.repeat(np.flatnonzero(y), args.copies)       # the example each copy was made from
    copies = altered(data["wide"][y], args.copies, rng)
    print(f"{y.sum()} hands (+{len(copies)} altered copies), {(~y).sum()} not hands", flush=True)

    def fit(train: np.ndarray, c: float, extra=None, start=None) -> np.ndarray:
        """Train on these examples, the altered copies of their hands, and ``extra`` non-hands."""
        use = train[owner]
        parts = [x[train], copies[use]] + ([] if extra is None else [extra])
        labels = np.concatenate([y[train], np.ones(use.sum(), bool),
                                 np.zeros(0 if extra is None else len(extra), bool)])
        return svm.train(np.concatenate(parts), labels, c, start)

    def mistakes(train: np.ndarray, w: np.ndarray) -> np.ndarray:
        """Altered copies of the training non-hands that this model accepts."""
        scores = svm.score(x[train], w)
        wrong = ~y[train] & (scores >= limit_for(scores, y[train], rate))
        return altered(data["wide"][train][wrong], 1, rng)

    out_of_fold = {c: np.zeros(len(y)) for c in args.c}
    models = {}
    for k in range(args.folds):
        w = None
        for c in args.c:                        # each C starts from the previous answer
            w = models[k, c] = fit(fold != k, c, start=w)
            out_of_fold[c][fold == k] = svm.score(x[fold == k], w)
        print(f"  fold {k + 1} done", flush=True)

    def per_fold(scores) -> list[float]:
        return [false_accepts(scores[fold == k], y[fold == k], rate) for k in range(args.folds)]

    print(f"\nfalse accepts when {100 * rate:.0f}% of the hands pass, {args.folds}-fold:")
    for c in args.c:
        print(f"  C = {c:<6} {text(per_fold(out_of_fold[c]))}")
    best = min(args.c, key=lambda c: np.mean(per_fold(out_of_fold[c])))
    scores = out_of_fold[best]
    print(f"  -> C = {best}", flush=True)

    learned = False
    if not args.no_hard_negatives:
        again = np.zeros(len(y))
        for k in range(args.folds):
            w = models[k, best]
            w = fit(fold != k, best, mistakes(fold != k, w), start=w)
            again[fold == k] = svm.score(x[fold == k], w)
        learned = np.mean(per_fold(again)) < np.mean(per_fold(scores))
        print(f"\nafter learning from mistakes: {text(per_fold(again))} -> {'kept' if learned else 'not kept'}",
              flush=True)
        if learned:
            scores = again

    print("\namount of data (first fold):")
    lucky = np.random.default_rng(1).random(len(y))[np.unique(data["person"], return_inverse=True)[1]]
    here = fold == 0
    for part in (0.25, 0.5, 1):
        w = fit((fold != 0) & (lucky < part), best)
        print(f"  {100 * part:3.0f}% of the people: "
              f"{100 * false_accepts(svm.score(x[here], w), y[here], rate):.1f}%", flush=True)

    print("\nother pass rates: " + ", ".join(
        f"{100 * r:.0f}% of the hands -> {100 * false_accepts(scores, y, r):.0f}% false accepts"
        for r in (0.95, 0.9, 0.8, 0.7)))
    first, second = (best_is_hand(scores, y, data["photo"], n) for n in (1, 2))
    print(f"in a photo with a proposed hand: the best place is a hand in {100 * first:.0f}%, "
          f"one of the best two in {100 * second:.0f}%")

    everyone = np.ones(len(y), bool)
    w = fit(everyone, best)
    if learned:
        w = fit(everyone, best, mistakes(everyone, w), start=w)
    limit = limit_for(scores, y, rate)          # from cross-validation, not from the training scores
    info = dict(date=str(datetime.date.today()), c=best, folds=args.folds, pass_rate=rate,
                learned_from_mistakes=bool(learned), hands=int(y.sum()), not_hands=int((~y).sum()),
                false_accepts=per_fold(scores), settings=json.loads(data["settings"]))
    args.out.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(args.out, weights=w[:-1].astype(np.float32), bias=np.float32(w[-1] - limit),
                        layout=hog.LAYOUT, info=json.dumps(info))
    print(f"\nsaved {args.out}. Score 0 is the limit that lets {100 * rate:.0f}% of the hands pass.")


if __name__ == "__main__":
    main()
