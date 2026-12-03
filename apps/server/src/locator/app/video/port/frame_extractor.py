from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

import numpy as np
from numpy.typing import NDArray


@dataclass(frozen=True, slots=True)
class VideoInfo:
    duration_s: float
    width: int
    height: int
    fps: float


@dataclass(frozen=True, slots=True)
class VideoFrame:
    t: float  # seconds from the start
    path: Path  # an image file on disk


@dataclass(frozen=True, slots=True)
class Thumbnail:
    t: float
    image: NDArray[np.uint8]  # tiny RGB frame (about 96 px wide), for finding cuts


@dataclass(frozen=True, slots=True)
class Extraction:
    frames: tuple[VideoFrame, ...]  # regular samples, full size, on disk
    thumbnails: tuple[Thumbnail, ...]  # dense samples over the whole video, in memory


class FrameExtractor(Protocol):
    def probe(self, path: Path) -> VideoInfo: ...

    def extract(
        self,
        path: Path,
        out_dir: Path,
        *,
        every_s: float,
        max_frames: int,
        max_width: int,
        thumb_every_s: float = 0.25,
        start_s: float = 0.0,
        end_s: float | None = None,
    ) -> Extraction:
        """Frames at a regular interval (capped), written as image files, plus dense thumbnails,
        between ``start_s`` and ``end_s`` (None: the end of the video). ``max_frames=0``: thumbnails only."""
        ...

    def frame_at(self, path: Path, t: float, out_path: Path, *, max_width: int) -> VideoFrame: ...
