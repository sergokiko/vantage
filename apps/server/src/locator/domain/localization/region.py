"""A search region: where we believe the scene is, and how sure we are."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from locator.domain.geo.frames import Geodetic


class RegionSource(StrEnum):
    METADATA = "metadata"
    USER_PIN = "user_pin"
    USER_CHOICE = "user_choice"
    LANDMARK = "landmark"  # a named landmark, geocoded
    MODEL_GUESS = "model_guess"  # coordinates a vision model stated directly
    TEXT_CLUE = "text_clue"  # title/description/hint geocoded to a place


@dataclass(frozen=True, slots=True)
class Region:
    center: Geodetic
    radius_m: float
    label: str
    source: RegionSource
    confidence: float = 1.0  # 0..1

    def __post_init__(self) -> None:
        if self.radius_m <= 0:
            raise ValueError("radius must be positive")
        if not 0.0 <= self.confidence <= 1.0:
            raise ValueError("confidence must be within 0..1")

    @property
    def is_precise(self) -> bool:
        """Small enough to search by rendering candidate views around it."""
        return self.radius_m <= 600.0
