"""Finds the cuts in a video: where one continuous take ends and the next begins.

Drone videos on YouTube are usually edited montages; tracking across a cut would
"follow" the camera into an unrelated place. Cuts are found on tiny frames sampled
densely (4 per second): inside a take consecutive thumbnails barely change, while a cut
is a spike of change far above its neighbourhood. (Comparing the frames used for
tracking, seconds apart, mistakes fast camera motion for cuts: on a real 5-minute
Vienna montage that found 66 "shots" instead of the ~32 actual takes found here.)

Gradual transitions (cross-dissolves) are not detected as cuts; the tracker then simply
loses the camera there and the take ends.
"""

from __future__ import annotations

import bisect
import itertools
from collections.abc import Sequence
from pathlib import Path

import cv2
import numpy as np
from numpy.typing import NDArray

from locator.app.video.port.frame_extractor import FrameExtractor, Thumbnail
from locator.domain.media.clip import takes_between

THUMB = (48, 27)
WINDOW = 6  # neighbours on each side that a cut must stand out from (1.5 s at 4 per second)
MIN_CHANGE = 0.12  # absolute floor: below this nothing is a cut, however calm the surroundings
CONTRAST = 3.0  # a cut is this many times the typical change around it...
MARGIN = 0.04  # ...plus this


def _signature(img: NDArray[np.uint8]) -> tuple[NDArray[np.float32], NDArray[np.float32]]:
    gray = cv2.cvtColor(img, cv2.COLOR_RGB2GRAY)
    small = cv2.resize(gray, THUMB, interpolation=cv2.INTER_AREA).astype(np.float32)
    small = (small - small.mean()) / (small.std() + 1e-6)
    hsv = cv2.cvtColor(cv2.resize(img, (160, 90), interpolation=cv2.INTER_AREA), cv2.COLOR_RGB2HSV)
    hist = cv2.calcHist([hsv], [0, 1], None, [16, 8], [0, 180, 0, 256]).astype(np.float32)
    cv2.normalize(hist, hist)
    return small, hist


def change_scores(images: Sequence[NDArray[np.uint8]]) -> list[float]:
    """How different each image is from the previous one, 0..1 (one score per consecutive pair)."""
    sigs = [_signature(np.ascontiguousarray(img)) for img in images]
    scores: list[float] = []
    for (a_small, a_hist), (b_small, b_hist) in itertools.pairwise(sigs):
        hist_change = 1.0 - float(cv2.compareHist(a_hist, b_hist, cv2.HISTCMP_CORREL))
        structure_change = float(np.mean(np.abs(a_small - b_small))) / 2.0
        scores.append(max(0.0, min(1.0, 0.5 * hist_change + 0.5 * structure_change)))
    return scores


def cut_times(thumbnails: Sequence[Thumbnail]) -> list[float]:
    """Start time of every take after the first."""
    scores = change_scores([t.image for t in thumbnails])
    cuts: list[float] = []
    for i, score in enumerate(scores):
        lo, hi = max(0, i - WINDOW), min(len(scores), i + WINDOW + 1)
        if score < MIN_CHANGE or score < max(scores[lo:hi]):
            continue
        around = scores[lo:i] + scores[i + 1 : hi]
        typical = float(np.median(around)) if around else 0.0
        if score > CONTRAST * typical + MARGIN:
            cuts.append(thumbnails[i + 1].t)
    return cuts


def shot_ids(times: Sequence[float], cuts: Sequence[float]) -> list[int]:
    """Take number of each time: how many cuts come at or before it."""
    ordered = sorted(cuts)
    return [bisect.bisect_right(ordered, t + 1e-6) for t in times]


def find_takes(frames: FrameExtractor, video: Path, work_dir: Path) -> tuple[float, tuple[tuple[float, float], ...]]:
    """The video's duration and its continuous takes: one decoding pass over tiny frames."""
    info = frames.probe(video)
    scan = frames.extract(video, work_dir, every_s=max(1.0, info.duration_s), max_frames=0, max_width=320)
    return info.duration_s, takes_between(cut_times(scan.thumbnails), info.duration_s)
