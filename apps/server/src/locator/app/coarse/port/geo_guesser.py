from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Protocol

import numpy as np
from numpy.typing import NDArray


@dataclass(frozen=True, slots=True)
class PlaceGuess:
    name: str  # what the model thinks the scene is, e.g. "Prague Castle"
    city: str | None
    country: str | None
    landmarks: tuple[str, ...]  # specific, geocodable names visible in the image
    lat: float | None
    lon: float | None
    confidence: float  # 0..1, the model's own estimate


@dataclass(frozen=True, slots=True)
class CameraHints:
    altitude_m: float | None = None
    distance_to_subject_m: float | None = None
    heading_deg: float | None = None  # direction the camera looks, clockwise from north
    description: str | None = None
    hfov_deg: float | None = None  # horizontal field of view: ~75 for a drone's lens, far less zoomed in


@dataclass(frozen=True, slots=True)
class GeoGuess:
    places: tuple[PlaceGuess, ...]
    visible_text: tuple[str, ...] = ()
    hints: CameraHints = field(default_factory=CameraHints)
    reasoning: str = ""


class GeoGuesser(Protocol):
    """A vision model that names the place an image shows."""

    def guess(self, images: Sequence[NDArray[np.uint8]], context: Sequence[str]) -> GeoGuess: ...
