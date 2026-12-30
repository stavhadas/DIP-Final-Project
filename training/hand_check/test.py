"""Stage B, last step: the final test, on people the training never saw.

Run it ONCE, when the model is final. If you change the model because of this
result, the test photos are no longer a fair test.
"""
from __future__ import annotations

import argparse
import json
from collections import defaultdict
from pathlib import Path

import numpy as np

from dip.blocks.hands import MODEL

from .common import DATASET, POSE_OF
from .train import best_is_hand, load


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--model", type=Path, default=MODEL)
    ap.add_argument("--min-hand", type=float, default=30, help="smallest hand that counts, pixels")
    args = ap.parse_args()

    with np.load(args.model) as f:
        weights, bias, info = f["weights"], float(f["bias"]), str(f["info"])
    data = load("test")
    hand, scores = data["label"], data["hog"] @ weights + bias
    accepted = scores >= 0
    print(f"model: {info}\n")
    print(f"precision: {100 * hand[accepted].mean():.1f}% of the accepted places are hands")
    print(f"recall:    {100 * accepted[hand].mean():.1f}% of the proposed hands are accepted")
    print(f"non-hands accepted: {100 * accepted[~hand].mean():.1f}% of {(~hand).sum()}")
    first = best_is_hand(scores, hand, data["photo"])
    print(f"the best place is a hand in {100 * first:.0f}% of the photos with a proposed hand")

    poses = defaultdict(list)
    for gesture, ok in zip(data["gesture"][hand], accepted[hand]):
        poses[POSE_OF.get(str(gesture), "other gestures")].append(ok)
    print("\nrecall per pose:")
    for pose, ok in sorted(poses.items()):
        print(f"  {pose:15} {100 * np.mean(ok):4.0f}% of {len(ok)}")

    hands = [h for h in json.loads((DATASET / "hands.json").read_text())
             if h["part"] == "test" and h["size"] >= args.min_hand and h["gesture"] != "no_gesture"]
    missed = sum(not h["found"] for h in hands)
    print(f"\nnever proposed by [2.3], so not in the numbers above: {missed} of {len(hands)} hands")


if __name__ == "__main__":
    main()
