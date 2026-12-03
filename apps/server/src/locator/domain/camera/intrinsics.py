"""Pinhole camera intrinsics (square pixels, no distortion)."""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

FULL_FRAME_DIAGONAL_MM = math.hypot(36.0, 24.0)


@dataclass(frozen=True, slots=True)
class Intrinsics:
    width: int
    height: int
    focal_px: float
    cx: float
    cy: float

    def __post_init__(self) -> None:
        if self.width <= 0 or self.height <= 0:
            raise ValueError("image size must be positive")
        if self.focal_px <= 0:
            raise ValueError("focal length must be positive")

    @staticmethod
    def centered(width: int, height: int, focal_px: float) -> Intrinsics:
        return Intrinsics(width, height, focal_px, width / 2.0, height / 2.0)

    @staticmethod
    def from_horizontal_fov(width: int, height: int, hfov_deg: float) -> Intrinsics:
        if not 1.0 < hfov_deg < 179.0:
            raise ValueError(f"horizontal FOV out of range: {hfov_deg}")
        focal = (width / 2.0) / math.tan(math.radians(hfov_deg) / 2.0)
        return Intrinsics.centered(width, height, focal)

    @staticmethod
    def from_35mm_equivalent(width: int, height: int, focal_35mm: float) -> Intrinsics:
        """35 mm-equivalent focal lengths are defined on the image diagonal."""
        if focal_35mm <= 0:
            raise ValueError("35mm-equivalent focal length must be positive")
        diagonal_px = math.hypot(width, height)
        return Intrinsics.centered(width, height, focal_35mm * diagonal_px / FULL_FRAME_DIAGONAL_MM)

    @property
    def hfov_deg(self) -> float:
        return math.degrees(2.0 * math.atan(self.width / (2.0 * self.focal_px)))

    @property
    def vfov_deg(self) -> float:
        return math.degrees(2.0 * math.atan(self.height / (2.0 * self.focal_px)))

    @property
    def matrix(self) -> NDArray[np.float64]:
        return np.array(
            [[self.focal_px, 0.0, self.cx], [0.0, self.focal_px, self.cy], [0.0, 0.0, 1.0]],
            dtype=np.float64,
        )

    def scaled_to(self, width: int, height: int) -> Intrinsics:
        """The same camera resampled to another resolution (aspect ratio may round)."""
        sx = width / self.width
        sy = height / self.height
        return Intrinsics(width, height, self.focal_px * (sx + sy) / 2.0, self.cx * sx, self.cy * sy)

    def with_focal(self, focal_px: float) -> Intrinsics:
        return Intrinsics(self.width, self.height, focal_px, self.cx, self.cy)
