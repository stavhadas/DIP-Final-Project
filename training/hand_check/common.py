"""Names and paths shared by the hand_check scripts."""
import zlib
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
HAGRID = ROOT / "data" / "hagrid"               # downloaded photos
PHOTOS = HAGRID / "photos.json"                 # their labels
DATASET = ROOT / "data" / "hand_check"          # the labeled dataset

LIVE_SIZE = (640, 480)                          # the camera picture of the live pipeline

# our poses -> HaGRIDv2 classes ("Re" may be shown with the fingers together or apart)
POSES = {
    "Do": ["one"], "Re": ["two_up", "peace"], "Mi": ["three"], "Fa": ["four"], "Sol": ["palm"],
    "La": ["thumb_index"], "Ti": ["call"], "fist": ["fist"],
}
OTHER = [
    "dislike", "grabbing", "grip", "like", "little_finger", "middle_finger", "mute", "ok",
    "peace_inverted", "point", "rock", "stop", "stop_inverted", "three2", "three3", "three_gun",
    "two_up_inverted",
]
# left out: two-handed gestures, because touching hands become one shape
# (hand_heart, hand_heart2, holy, take_picture, thumb_index2, timeout, xsign)
POSE_OF = {c: pose for pose, classes in POSES.items() for c in classes}


PALM_RADIUS = (11, 20)                          # palms in the live picture, about 2-1.1 m away
PALM_PART = 1 / 3                               # palm radius / shorter side of a labeled hand box


def live_scale(width: int, height: int) -> float:
    """How much to resize a photo so that it fits in the live picture."""
    return min(LIVE_SIZE[0] / width, LIVE_SIZE[1] / height)


def playing_scale(key: str, boxes, width: int, height: int) -> float:
    """How much to resize a photo so that its largest hand is as small as the player's.
    The size is random within PALM_RADIUS, but always the same for the same photo."""
    side = max(min(w * width, h * height) for _, _, w, h in boxes)
    radius = np.random.default_rng(zlib.crc32(key.encode())).uniform(*PALM_RADIUS)
    return min(radius / (PALM_PART * side), live_scale(width, height))
