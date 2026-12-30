"""Stage A, steps 2-5: photos -> our own pipeline -> labeled dataset.

Every photo is shrunk until its hand is as small as the player's at playing
distance, and goes through the blocks of the air_synth pipeline with their live
settings, and every place that [2.3] proposes becomes one labeled example.
Writes data/hand_check/examples.npz, hands.json and sample sheets.
"""
from __future__ import annotations

import argparse
import json
import os
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import cv2
import numpy as np

from dip.blocks import hog
from dip.blocks.basic import to_gray
from dip.config import ConfigStore
from dip.core.block import BlockContext
from dip.core.registry import PIPELINES, discover

from .common import DATASET, HAGRID, PHOTOS, POSE_OF, ROOT, playing_scale

# [1.3] steady is left out: it averages several frames, and a photo is only one
STAGES = ("median", "skin", "clean", "candidates")
WIDE = 1.5                                      # the wide cut, in box sides: room to rotate
WIDE_SIZE = int(hog.SIZE * WIDE)
NOT_HAND, HAND, UNCLEAR = 0, 1, -1


def live_blocks(config: Path | None) -> dict:
    discover("pipelines")
    pipeline = PIPELINES["air_synth"]("synthetic")
    pipeline.validate()
    if config is not None:
        for warning in ConfigStore(pipeline).load(config):
            print(f"[config] {warning}")
    return {name: pipeline.nodes[name].block for name in STAGES}


def propose(blocks: dict, photo: np.ndarray, f: float):
    """The photo resized by ``f``, and the places [2.3] proposes on it."""
    ctx = BlockContext(0, 0.0, 1 / 30)
    ctx._sink = {}
    image = cv2.resize(photo, None, fx=f, fy=f,
                       interpolation=cv2.INTER_AREA if f < 1 else cv2.INTER_LINEAR)
    image = blocks["median"].process(ctx, image=image)
    skin = blocks["skin"].process(ctx, image=image)["image"]
    clean = blocks["clean"].process(ctx, mask=skin)
    return image, blocks["candidates"].process(ctx, mask=clean)["candidates"]


def fits(place, box) -> bool:
    """Is this place the palm of the hand in the labeled box? With raised fingers
    the palm is in the lower part of the box."""
    x, y, w, h = box
    px, py = (place.center[0] - x) / w, (place.center[1] - y) / h
    return 0.1 <= px <= 0.9 and 0.2 <= py <= 1.0 and 0.15 <= place.radius / min(w, h) <= 0.65


def outside(place, box) -> bool:
    """Outside the box enlarged by 10%?"""
    x, y, w, h = box
    return (abs(place.center[0] - x - w / 2) > 0.55 * w or
            abs(place.center[1] - y - h / 2) > 0.55 * h)


def examples_of(blocks, key: str, info: dict):
    photo = cv2.imread(str(HAGRID / f"{key}.jpg"))
    f = playing_scale(key, info["boxes"], photo.shape[1], photo.shape[0])
    image, places = propose(blocks, photo, f)
    rows, cols = image.shape[:2]
    boxes = [(x * cols, y * rows, w * cols, h * rows) for x, y, w, h in info["boxes"]]
    gray = to_gray(image)
    found, examples = [False] * len(boxes), []
    for place in places:
        hits = [i for i, box in enumerate(boxes) if fits(place, box)]
        if hits:
            label, gesture = HAND, info["labels"][hits[0]]
            for i in hits:
                found[i] = True
        else:
            label = NOT_HAND if all(outside(place, box) for box in boxes) else UNCLEAR
            gesture = ""
        x, y, side, _ = place.box
        extra = round(side * (WIDE - 1) / 2)
        wide = (x - extra, y - extra, side + 2 * extra, side + 2 * extra)
        examples.append(dict(cut=hog.cut(gray, place.box), wide=hog.cut(gray, wide, WIDE_SIZE),
                             label=label, gesture=gesture, photo=key, person=info["user"],
                             part=info["part"], radius=place.radius))
    hands = [dict(photo=key, part=info["part"], gesture=g, size=min(b[2], b[3]), found=f)
             for g, b, f in zip(info["labels"], boxes, found)]
    return examples, hands


def sheet(cuts, path: Path, columns: int = 20, count: int = 200) -> None:
    pick = np.random.default_rng(0).permutation(len(cuts))[:count]
    tiles = [cv2.copyMakeBorder(cuts[i], 1, 1, 1, 1, cv2.BORDER_CONSTANT, value=0) for i in pick]
    tiles += [np.zeros((hog.SIZE + 2,) * 2, np.uint8)] * (-len(tiles) % columns)
    if tiles:
        cv2.imwrite(str(path), np.vstack([np.hstack(tiles[i:i + columns])
                                          for i in range(0, len(tiles), columns)]))


def report(data: dict, hands: list[dict], min_hand: float) -> None:
    for part in ("dev", "test"):
        here = data["part"] == part
        n = Counter(data["label"][here].tolist())
        people = len(set(data["person"][here].tolist()))
        print(f"\n{part}: {n[HAND]} hands, {n[NOT_HAND]} not hands, {n[UNCLEAR]} unclear (skipped), "
              f"{people} people")
        rows = defaultdict(lambda: [0, 0])
        for h in hands:
            if h["part"] == part and h["size"] >= min_hand:
                for key in (POSE_OF.get(h["gesture"], "other gestures"), "all"):
                    rows[key][0] += h["found"]
                    rows[key][1] += 1
        print(f"  hands of at least {min_hand:.0f} px that [2.3] proposed:")
        for key, (a, b) in sorted(rows.items(), key=lambda r: (r[0] == "all", r[0])):
            print(f"    {key:15} {a:5} of {b:5}   {100 * a / b:3.0f}%")


def main() -> None:
    default = ROOT / "configs" / "air_synth.yaml"       # what main.py uses, if it exists
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--limit", type=int, help="use only this many photos, for a quick try")
    ap.add_argument("--config", type=Path, default=default if default.is_file() else None,
                    help="settings file (default: configs/air_synth.yaml if it exists, else the "
                         "values in the pipeline)")
    ap.add_argument("--min-hand", type=float, default=30,
                    help="smallest hand to count in the report, pixels (default 30)")
    args = ap.parse_args()

    photos = [(k, p) for k, p in json.loads(PHOTOS.read_text())["photos"].items()
              if p["user"]]                     # without a person id it can't be split by person
    if args.limit:
        photos = photos[::max(1, len(photos) // args.limit)][:args.limit]
    blocks = live_blocks(args.config)
    settings = {name: block.p.values() for name, block in blocks.items()}
    print(f"{len(photos)} photos, settings: {settings}", flush=True)

    cv2.setNumThreads(1)
    examples, hands = [], []
    with ThreadPoolExecutor(max(2, (os.cpu_count() or 4) // 2)) as pool:
        for i, (e, h) in enumerate(pool.map(lambda p: examples_of(blocks, *p), photos), 1):
            examples += e
            hands += h
            if i % 1000 == 0:
                print(f"  {i} photos", flush=True)
    data = {k: np.array([e[k] for e in examples]) for k in examples[0]}

    DATASET.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(DATASET / "examples.npz", **data, layout=hog.LAYOUT,
                        settings=json.dumps(settings))
    (DATASET / "hands.json").write_text(json.dumps(hands))
    dev = data["part"] == "dev"                 # the test photos are not looked at
    for name, label in (("hands", HAND), ("not_hands", NOT_HAND), ("unclear", UNCLEAR)):
        sheet(data["cut"][dev & (data["label"] == label)], DATASET / f"sheet_{name}.png")
    report(data, hands, args.min_hand)
    print(f"\nsaved in {DATASET}: examples.npz, hands.json and sheet_*.png (look at the sheets)")


if __name__ == "__main__":
    main()
