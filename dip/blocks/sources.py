"""Source blocks: camera, video file, image(s), synthetic test scene."""
from __future__ import annotations

import sys
from pathlib import Path

import cv2
import numpy as np

from dip.core import Block, Bool, Choice, Float, Int, ParamSet, Point, Str, register_block

VIDEO_EXT = {".mp4", ".avi", ".mov", ".mkv", ".webm", ".m4v"}
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff", ".webp"}


@register_block
class CameraSource(Block):
    outputs = ("image",)

    class Params(ParamSet):
        index = Int(0, min=0, max=9, description="Camera index")
        width = Int(640, min=160, max=3840, step=16, description="Requested frame width")
        height = Int(480, min=120, max=2160, step=8, description="Requested frame height")
        mirror = Bool(True, description="Flip horizontally (selfie view)")
        backend = Choice("auto", ["auto", "dshow", "msmf", "any"],
                         description="Capture backend (auto = DirectShow on Windows)")

    def __init__(self, **params):
        super().__init__(**params)
        self._cap = None
        self._opened_with = None

    def _key(self):
        p = self.p
        return (p.index, p.width, p.height, p.backend)

    def _open(self):
        self._close()
        p = self.p
        backend = p.backend
        if backend == "auto":
            backend = "dshow" if sys.platform == "win32" else "any"
        api = {"dshow": cv2.CAP_DSHOW, "msmf": cv2.CAP_MSMF, "any": cv2.CAP_ANY}[backend]
        cap = cv2.VideoCapture(p.index, api)
        if not cap.isOpened():
            raise RuntimeError(f"cannot open camera {p.index} (backend {backend})")
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, p.width)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, p.height)
        cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        self._cap = cap
        self._opened_with = self._key()

    def _close(self):
        if self._cap is not None:
            self._cap.release()
            self._cap = None

    def setup(self):
        self._open()

    def teardown(self):
        self._close()

    def process(self, ctx):
        if self._cap is None or self._opened_with != self._key():
            self._open()
        ok, frame = self._cap.read()
        if not ok or frame is None:
            raise RuntimeError("camera read failed")
        if self.p.mirror:
            frame = cv2.flip(frame, 1)
        return frame


@register_block
class VideoFileSource(Block):
    outputs = ("image",)

    class Params(ParamSet):
        path = Str("", description="Video file path")
        loop = Bool(True, description="Restart at the end")
        mirror = Bool(False)

    def __init__(self, **params):
        super().__init__(**params)
        self._cap = None
        self._path = None

    def _open(self):
        self.teardown()
        if not Path(self.p.path).is_file():
            raise FileNotFoundError(self.p.path)
        self._cap = cv2.VideoCapture(self.p.path)
        self._path = self.p.path

    def setup(self):
        self._open()

    def teardown(self):
        if self._cap is not None:
            self._cap.release()
            self._cap = None

    def reset(self):
        if self._cap is not None:
            self._cap.set(cv2.CAP_PROP_POS_FRAMES, 0)

    def process(self, ctx):
        if self._cap is None or self._path != self.p.path:
            self._open()
        ok, frame = self._cap.read()
        if not ok and self.p.loop:
            self._cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
            ok, frame = self._cap.read()
        if not ok:
            raise RuntimeError("end of video")
        ctx.measure("position", self._cap.get(cv2.CAP_PROP_POS_FRAMES))
        return cv2.flip(frame, 1) if self.p.mirror else frame


@register_block
class ImageSource(Block):
    """A single image file, or every image in a folder (cycled)."""
    outputs = ("image",)

    class Params(ParamSet):
        path = Str("", description="Image file or folder")
        advance_every = Int(30, min=1, max=100000, description="Frames per image (folder mode)")

    def __init__(self, **params):
        super().__init__(**params)
        self._images: list[np.ndarray] = []
        self._path = None
        self._count = 0

    def _load(self):
        path = Path(self.p.path)
        files = sorted(f for f in path.iterdir() if f.suffix.lower() in IMAGE_EXT) \
            if path.is_dir() else [path]
        self._images = [img for f in files if (img := cv2.imread(str(f))) is not None]
        if not self._images:
            raise FileNotFoundError(f"no images found at {path}")
        self._path = self.p.path

    def setup(self):
        self._load()

    def reset(self):
        self._count = 0

    def process(self, ctx):
        if self._path != self.p.path:
            self._load()
        idx = (self._count // self.p.advance_every) % len(self._images)
        self._count += 1
        ctx.measure("index", idx)
        return self._images[idx]


@register_block
class SyntheticSource(Block):
    """A bright ball moving on a noisy dark background. Exports the true position
    (``truth``) so detection blocks can be checked against ground truth."""
    outputs = ("image",)

    class Params(ParamSet):
        width = Int(640, min=64, max=1920, step=16)
        height = Int(480, min=64, max=1080, step=8)
        radius = Int(30, min=2, max=200)
        speed = Float(0.5, min=0, max=5, step=0.05, description="Ball revolutions per second")
        noise = Float(12.0, min=0, max=100, step=1, decimals=1, description="Gaussian noise sigma")

    def __init__(self, **params):
        super().__init__(**params)
        self._rng = np.random.default_rng(0)
        self._phase = 0.0

    def reset(self):
        self._phase = 0.0

    def process(self, ctx):
        p = self.p
        self._phase += 2 * np.pi * p.speed * max(ctx.dt, 0.0)
        cx = p.width / 2 + 0.35 * p.width * np.cos(self._phase)
        cy = p.height / 2 + 0.3 * p.height * np.sin(2 * self._phase)
        img = np.full((p.height, p.width, 3), 40, np.uint8)
        cv2.rectangle(img, (20, 20), (p.width // 4, p.height // 5), (90, 60, 30), -1)
        cv2.circle(img, (int(cx), int(cy)), p.radius, (60, 200, 255), -1, cv2.LINE_AA)
        if p.noise > 0:
            noise = np.empty(img.shape, np.int16)
            cv2.randn(noise, 0, p.noise)
            img = np.clip(img.astype(np.int16) + noise, 0, 255).astype(np.uint8)
        ctx.measure("truth", Point(cx, cy, label="truth"))
        return img


def make_source(spec: str | None) -> Block:
    """Build a source from a CLI string: ``camera``, ``camera:1``, ``synthetic``,
    a video file, an image file or a folder of images."""
    spec = (spec or "camera").strip()
    low = spec.lower()
    if low == "camera" or low.startswith("camera:"):
        idx = int(low.split(":", 1)[1]) if ":" in low else 0
        return CameraSource(index=idx)
    if low == "synthetic":
        return SyntheticSource()
    path = Path(spec)
    if path.is_dir() or path.suffix.lower() in IMAGE_EXT:
        return ImageSource(path=str(path))
    if path.suffix.lower() in VIDEO_EXT:
        return VideoFileSource(path=str(path))
    raise ValueError(f"unknown source {spec!r}")
