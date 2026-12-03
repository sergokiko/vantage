"""Questions a job can ask the user, and the answers it accepts.

The cascade asks for the smallest useful hint: for a video without a chosen part, which
flight to locate; then a region (pick a candidate or drop a pin), and only if automatic
matching fails, a handful of point pairs.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from locator.domain.geo.frames import Geodetic
from locator.domain.localization.region import Region
from locator.domain.media.clip import Clip


@dataclass(frozen=True, slots=True)
class ChooseClipRequest:
    question: str
    video_ref: str  # media path of the video to trim
    duration_s: float
    takes: tuple[tuple[float, float], ...] = ()  # continuous takes between the cuts that were found
    suggested: Clip | None = None  # None: the whole video
    kind: Literal["choose_clip"] = "choose_clip"


@dataclass(frozen=True, slots=True)
class ChooseRegionRequest:
    question: str
    candidates: tuple[Region, ...] = ()
    kind: Literal["choose_region"] = "choose_region"


@dataclass(frozen=True, slots=True)
class PointPairSuggestion:
    pixel: tuple[float, float]
    world: Geodetic
    score: float


@dataclass(frozen=True, slots=True)
class PairPointsRequest:
    question: str
    image_ref: str  # media path of the frame the user pairs against
    image_size: tuple[int, int]
    region: Region
    suggestions: tuple[PointPairSuggestion, ...] = ()
    min_pairs: int = 4
    kind: Literal["pair_points"] = "pair_points"


InputRequest = ChooseClipRequest | ChooseRegionRequest | PairPointsRequest


@dataclass(frozen=True, slots=True)
class ClipAnswer:
    clip: Clip
    kind: Literal["clip"] = "clip"


@dataclass(frozen=True, slots=True)
class RegionAnswer:
    region: Region
    kind: Literal["region"] = "region"


@dataclass(frozen=True, slots=True)
class PointPair:
    pixel: tuple[float, float]
    world: Geodetic


@dataclass(frozen=True, slots=True)
class PointPairsAnswer:
    pairs: tuple[PointPair, ...]
    kind: Literal["point_pairs"] = "point_pairs"


InputAnswer = ClipAnswer | RegionAnswer | PointPairsAnswer

ANSWER_FOR_REQUEST: dict[str, str] = {"choose_clip": "clip", "choose_region": "region", "pair_points": "point_pairs"}
