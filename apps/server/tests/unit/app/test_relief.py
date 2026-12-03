"""Telling a 3D city from an aerial photo draped over the terrain.

Google's tiles of Lviv's Old Town rise 2.7 m above the street (90th percentile), Vienna's 29 m and
a village's 8 m. A smooth hill is not a building, even when it rises more than a house: the plane
fit tried first called the hilltop village of Perouges and a Dutch polder "rough".
"""

from __future__ import annotations

from collections.abc import Callable

import numpy as np
import pytest
from numpy.typing import NDArray

from locator.app.fine.relief import FLAT_RELIEF_M, is_flat, relief_m
from locator.domain.camera.intrinsics import Intrinsics
from locator.domain.camera.pose import CameraPose
from locator.domain.geo.frames import EnuFrame, Geodetic

ORIGIN = Geodetic(49.8427, 24.0339)
Field = Callable[[NDArray[np.float64], NDArray[np.float64]], NDArray[np.float64]]


class HeightFieldView:
    """A reference whose surface is ``z = field(east, north)`` in its own frame."""

    def __init__(self, field: Field, *, covered: bool = True) -> None:
        self.frame = EnuFrame(ORIGIN)
        self.attributions: tuple[str, ...] = ()
        self._field = field
        self._covered = covered

    def ground_height(self, lat: float, lon: float) -> float | None:
        if not self._covered:
            return None
        east, north, _ = self.frame.geodetic_to_local(Geodetic(lat, lon))
        return float(self._field(np.array([east]), np.array([north]))[0])

    def render(self, pose: CameraPose, intrinsics: Intrinsics) -> _Rendered:
        return _Rendered(self, pose, intrinsics)

    def close(self) -> None:
        pass


class _Rendered:
    def __init__(self, view: HeightFieldView, pose: CameraPose, k: Intrinsics) -> None:
        self._view, self.pose, self.intrinsics = view, pose, k
        self.image = np.zeros((k.height, k.width, 3), dtype=np.uint8)
        self.valid = np.full((k.height, k.width), view._covered)

    def lift(self, pixels: NDArray[np.float64]) -> tuple[NDArray[np.float64], NDArray[np.bool_]]:
        k, frame = self.intrinsics, self._view.frame
        position, rotation = self.pose.in_frame(frame)
        rays = np.c_[(pixels[:, 0] - k.cx) / k.focal_px, (pixels[:, 1] - k.cy) / k.focal_px, np.ones(len(pixels))]
        rays = rays @ rotation.T
        t = -position[2] / rays[:, 2]  # the camera looks straight down: where each ray crosses z = 0
        east, north = position[0] + t * rays[:, 0], position[1] + t * rays[:, 1]
        local = np.c_[east, north, self._view._field(east, north)]
        return frame.local_to_ecef(local), np.full(len(pixels), self._view._covered)


def _noise(east: NDArray[np.float64], north: NDArray[np.float64]) -> NDArray[np.float64]:
    return 0.4 * np.sin(east / 3.1) * np.cos(north / 2.3)


def _blocks(height_m: float, period_m: float = 60.0, size_m: float = 30.0) -> Field:
    """Buildings ``height_m`` tall on a quarter of the ground, on a gentle slope."""

    def field(east: NDArray[np.float64], north: NDArray[np.float64]) -> NDArray[np.float64]:
        built = (np.mod(east, period_m) < size_m) & (np.mod(north, period_m) < size_m)
        return 320.0 + 0.05 * east + _noise(east, north) + np.where(built, height_m, 0.0)

    return field


def test_an_aerial_photo_on_sloping_ground_is_flat() -> None:
    relief = relief_m(HeightFieldView(_blocks(0.0)), ORIGIN)
    assert relief is not None
    assert relief < 2.0
    assert is_flat(relief)


def test_a_smooth_hill_is_not_a_building() -> None:
    def hill(east: NDArray[np.float64], north: NDArray[np.float64]) -> NDArray[np.float64]:
        return 320.0 + 25.0 * np.exp(-(east**2 + north**2) / 150.0**2) + _noise(east, north)

    assert is_flat(relief_m(HeightFieldView(hill), ORIGIN))


@pytest.mark.parametrize(("height_m", "label"), [(8.0, "a village"), (15.0, "an estate"), (30.0, "a city")])
def test_modelled_buildings_stand_up(height_m: float, label: str) -> None:
    relief = relief_m(HeightFieldView(_blocks(height_m)), ORIGIN)
    assert relief is not None, label
    assert height_m <= relief <= height_m + 2.5, label  # plus the slope across the ~40 m ground window
    assert not is_flat(relief), label


def test_an_area_the_mesh_does_not_cover_says_nothing() -> None:
    view = HeightFieldView(_blocks(0.0), covered=False)
    assert relief_m(view, ORIGIN) is None
    assert not is_flat(None)


def test_the_threshold_sits_between_the_measured_cities() -> None:
    assert 2.7 < FLAT_RELIEF_M < 8.0  # Lviv's Old Town, the least built-up modelled place (Perouges)
