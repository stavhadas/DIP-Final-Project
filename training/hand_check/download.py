"""Stage A, step 1: download the chosen HaGRIDv2 photos and their labels.

The 119 GB archive is not downloaded. A zip file has an index at its end, so
single photos can be read with HTTP range requests. Stopping and starting again
continues where it stopped.
"""
from __future__ import annotations

import argparse
import http.client
import json
import random
import struct
import threading
import time
import zlib
from concurrent.futures import ThreadPoolExecutor

import cv2
import numpy as np

from .common import HAGRID, OTHER, PHOTOS, POSES, live_scale

HOST, FOLDER = "rndml-team-cv.obs.ru-moscow-1.hc.sbercloud.ru", "/datasets/hagrid_v2/"
IMAGES, LABELS = "hagridv2_512.zip", "annotations_with_landmarks/annotations.zip"
PARTS = {"dev": "train", "test": "test"}        # ours -> HaGRID's (already divided by person)
LABEL_BYTES = 4_000_000                         # the start of a label file is enough


_local = threading.local()                      # one open connection per worker


def request(method: str, name: str, headers: dict | None = None) -> tuple[http.client.HTTPResponse, bytes]:
    for attempt in range(4):
        try:
            if getattr(_local, "connection", None) is None:
                _local.connection = http.client.HTTPSConnection(HOST, timeout=30)
            _local.connection.request(method, FOLDER + name, headers=headers or {})
            response = _local.connection.getresponse()
            data = response.read()
            if response.status in (200, 206):
                return response, data
            error = f"status {response.status}"
        except (OSError, http.client.HTTPException) as e:
            error = repr(e)
        _local.connection = None                # start again with a new connection
        time.sleep(attempt)
    raise OSError(f"cannot read {name}: {error}")


def read(name: str, start: int, end: int) -> bytes:
    """Bytes start..end (inclusive) of a remote file."""
    response, data = request("GET", name, {"Range": f"bytes={start}-{end}"})
    if response.status != 206 or len(data) != end - start + 1:
        raise OSError(f"{name}: got {len(data)} bytes instead of {end - start + 1}")
    return data


def size_of(name: str) -> int:
    return int(request("HEAD", name)[0].headers["Content-Length"])


def read_index(name: str, pool: ThreadPoolExecutor) -> dict[str, tuple[int, int]]:
    """{file name: (offset, compressed size)} of a remote zip."""
    size = size_of(name)
    tail = read(name, size - 70_000, size - 1)
    i = tail.rfind(b"PK\x06\x06")               # zip64 end record, else the ordinary one
    if i >= 0:
        length, start = struct.unpack("<QQ", tail[i + 40:i + 56])
    else:
        i = tail.rfind(b"PK\x05\x06")
        length, start = struct.unpack("<II", tail[i + 12:i + 20])
    step = 8_000_000
    spans = [(a, min(a + step, start + length) - 1) for a in range(start, start + length, step)]
    data = b"".join(pool.map(lambda s: read(name, *s), spans))
    out, p = {}, 0
    while data[p:p + 4] == b"PK\x01\x02":
        packed, unpacked, n, extra, comment = struct.unpack("<IIHHH", data[p + 20:p + 34])
        offset, = struct.unpack("<I", data[p + 42:p + 46])
        fname = data[p + 46:p + 46 + n].decode(errors="replace")
        if offset == 0xFFFFFFFF:                # big archives keep the offset in an extra field
            q, end = p + 46 + n, p + 46 + n + extra
            while q < end:
                kind, width = struct.unpack("<HH", data[q:q + 4])
                if kind == 1:
                    skip = 8 * ((unpacked == 0xFFFFFFFF) + (packed == 0xFFFFFFFF))
                    offset, = struct.unpack("<Q", data[q + 4 + skip:q + 12 + skip])
                q += 4 + width
        out[fname] = (offset, packed)
        p += 46 + n + extra + comment
    return out


def read_file(name: str, entry: tuple[int, int], limit: int | None = None) -> bytes:
    """One unpacked file of a remote zip (or its beginning)."""
    offset, packed = entry
    n = min(packed, limit) if limit else packed
    data = read(name, offset, offset + 30 + 600 + n - 1)         # 600: names before the content
    start = 30 + sum(struct.unpack("<HH", data[26:30]))
    return zlib.decompressobj(-15).decompress(data[start:start + n])


def parse_labels(text: str) -> dict[str, dict]:
    """The complete entries of a label file that may be cut off at the end."""
    decoder, out, p = json.JSONDecoder(), {}, text.index("{") + 1
    try:
        while True:
            p = text.index('"', p)
            key, p = decoder.raw_decode(text, p)
            p = text.index("{", p)
            out[key], p = decoder.raw_decode(text, p)
    except ValueError:                          # the end, or a cut-off entry
        return out


def may_be_big_enough(label: dict, min_hand: float) -> bool:
    """The photo's shape isn't known before the download, so try both."""
    return any(min(w * a, h * b) >= min_hand for _, _, w, h in label["bboxes"]
               for a, b in ((270, 480), (640, 360)))


def is_big_enough(label: dict, shape, min_hand: float) -> bool:
    rows, cols = shape[:2]
    f = live_scale(cols, rows)
    return any(min(w * cols, h * rows) * f >= min_hand for _, _, w, h in label["bboxes"])


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--per-pose", type=int, default=300, help="development photos per pose (default 300)")
    ap.add_argument("--per-other", type=int, default=100,
                    help="development photos per other gesture (default 100)")
    ap.add_argument("--min-hand", type=float, default=60,
                    help="shorter side of the hand box at the live picture size, pixels (default 60)")
    ap.add_argument("--workers", type=int, default=12, help="downloads at the same time (default 12)")
    ap.add_argument("--seed", type=int, default=0)
    args = ap.parse_args()

    wanted = {c: args.per_pose // len(classes) for classes in POSES.values() for c in classes}
    wanted |= {c: args.per_other for c in OTHER} | {"no_gesture": 10_000}       # all that fit
    HAGRID.mkdir(parents=True, exist_ok=True)
    state = json.loads(PHOTOS.read_text()) if PHOTOS.exists() else {"photos": {}, "too_small": []}
    photos, too_small = state["photos"], set(state["too_small"])
    people = {p["user"]: p["part"] for p in photos.values()}

    with ThreadPoolExecutor(args.workers) as pool:
        print("reading the archive indexes...", flush=True)
        label_index = read_index(LABELS, pool)
        image_index = read_index(IMAGES, pool)
        print(f"{len(image_index)} files in the image archive", flush=True)
        jobs = [(part, c) for part in PARTS for c in wanted]
        texts = pool.map(lambda j: read_file(LABELS, label_index[f"annotations/{PARTS[j[0]]}/{j[1]}.json"],
                                             LABEL_BYTES).decode(errors="ignore"), jobs)
        for (part, c), text in zip(jobs, texts):
            goal = wanted[c] if part == "dev" else -(-wanted[c] // 4)
            have = sum(p["part"] == part and p["class"] == c for p in photos.values())
            labels = [(k, v) for k, v in parse_labels(text).items() if k not in photos and
                      k not in too_small and may_be_big_enough(v, args.min_hand)]
            random.Random(args.seed).shuffle(labels)

            def fetch(item):
                key, label = item
                entry = image_index.get(f"HaGRIDv2_dataset_512/{c}/{key}.jpg")
                try:
                    data = read_file(IMAGES, entry) if entry else None
                except OSError as e:
                    print(e)
                    data = None
                return key, label, data

            while labels and have < goal:
                batch, seen = [], set()
                while labels and len(batch) < min(goal - have + 8, 60):
                    key, label = labels.pop()
                    user = label["user_id"]
                    if user and user not in people and user not in seen:
                        seen.add(user)
                        batch.append((key, label))
                for key, label, data in pool.map(fetch, batch):
                    if data is None or have >= goal:
                        continue
                    image = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
                    if image is None or not is_big_enough(label, image.shape, args.min_hand):
                        too_small.add(key)
                        continue
                    (HAGRID / f"{key}.jpg").write_bytes(data)
                    people[label["user_id"]] = part
                    photos[key] = {"class": c, "part": part, "user": label["user_id"],
                                   "boxes": label["bboxes"], "labels": label["labels"]}
                    have += 1
                saving = PHOTOS.with_suffix(".tmp")         # never leave a half-written file
                saving.write_text(json.dumps({"photos": photos, "too_small": sorted(too_small)}))
                saving.replace(PHOTOS)
            note = "" if have >= goal or c == "no_gesture" else f"   fewer than the {goal} wanted"
            print(f"{part:4} {c:16} {have:5}{note}", flush=True)

    both = {p["user"] for p in photos.values() if p["part"] == "dev"} & \
           {p["user"] for p in photos.values() if p["part"] == "test"}
    assert not both, f"{len(both)} people are in both parts"
    print(f"done: {len(photos)} photos of {len(people)} people, nobody in both parts")


if __name__ == "__main__":
    main()
