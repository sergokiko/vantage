"""Which solved poses could be a real drone camera.

A straight-down shot was rejected as "camera rolled": a fraction of a degree off nadir, heading and
roll turn about the same axis, so a correct solve carries its heading in a large roll.
"""

from __future__ import annotations

import math

import numpy as np

from locator.app.fine.localize_image_service import implausibility
from locator.app.fine.port.reference_scene import RenderedView
from locator.domain.camera.conventions import HeadingPitchRoll, hpr_to_enu_rotation
from locator.domain.camera.intrinsics import Intrinsics
from locator.domain.camera.pose import CameraPose
from locator.domain.geo.frames import EnuFrame, Geodetic, enu_to_ecef_rotation
from locator.domain.localization.region import Region, RegionSource

SPOT = Geodetic(49.8419, 24.0315, 0.0)
REGION = Region(SPOT, 300.0, "Rynok Square", RegionSource.USER_PIN)
LENS = Intrinsics.from_horizontal_fov(4000, 3000, 73.0)


class FlatGround:
    frame = EnuFrame(SPOT)
    attributions: tuple[str, ...] = ()

    def render(self, pose: CameraPose, intrinsics: Intrinsics) -> RenderedView:
        raise NotImplementedError

    def ground_height(self, lat: float, lon: float) -> float | None:
        return 0.0

    def close(self) -> None:
        pass


def _pose(r_enu: np.ndarray, height: float = 120.0) -> CameraPose:
    at = Geodetic(SPOT.lat, SPOT.lon, height)
    return CameraPose(at.to_ecef(), enu_to_ecef_rotation(at.lat, at.lon) @ r_enu)


def _tilted(r_enu: np.ndarray, deg: float) -> np.ndarray:
    """Tipped about the east axis by a fraction of a degree, as a solve's noise does."""
    a = math.radians(deg)
    tip = np.array([[1.0, 0.0, 0.0], [0.0, math.cos(a), -math.sin(a)], [0.0, math.sin(a), math.cos(a)]])
    return tip @ r_enu


def test_a_straight_down_shot_slightly_off_nadir_is_plausible() -> None:
    nadir = hpr_to_enu_rotation(HeadingPitchRoll(heading=40.0, pitch=-90.0))
    pose = _pose(_tilted(nadir, 0.5))
    hpr = pose.hpr()
    assert hpr.pitch < -89.0
    assert abs(hpr.roll) > 35.0
    assert implausibility(pose, LENS, FlatGround(), REGION, 1000.0) is None


def test_an_oblique_camera_rolled_on_its_side_is_not() -> None:
    pose = _pose(hpr_to_enu_rotation(HeadingPitchRoll(heading=40.0, pitch=-30.0, roll=50.0)))
    assert implausibility(pose, LENS, FlatGround(), REGION, 1000.0) == "camera rolled 50 degrees"


def test_an_ordinary_oblique_drone_shot_is_plausible() -> None:
    pose = _pose(hpr_to_enu_rotation(HeadingPitchRoll(heading=40.0, pitch=-35.0, roll=2.0)))
    assert implausibility(pose, LENS, FlatGround(), REGION, 1000.0) is None


def test_a_camera_under_the_ground_is_not() -> None:
    pose = _pose(hpr_to_enu_rotation(HeadingPitchRoll(heading=40.0, pitch=-35.0)), height=-5.0)
    assert implausibility(pose, LENS, FlatGround(), REGION, 1000.0) == "camera below the 3D surface"
