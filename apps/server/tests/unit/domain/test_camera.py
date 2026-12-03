import math

import numpy as np
import pytest
from hypothesis import assume, given, settings
from hypothesis import strategies as st

from locator.domain.camera.conventions import (
    HeadingPitchRoll,
    enu_rotation_to_hpr,
    from_dji_gimbal,
    hpr_to_enu_rotation,
    opencv_to_opengl,
    opengl_to_opencv,
    rotation_angle_deg,
    wrap_180,
)
from locator.domain.camera.intrinsics import Intrinsics
from locator.domain.camera.pose import CameraPose
from locator.domain.geo.frames import EnuFrame, Geodetic

heading_s = st.floats(min_value=0.0, max_value=359.999)
pitch_s = st.floats(min_value=-89.0, max_value=89.0)
roll_s = st.floats(min_value=-170.0, max_value=170.0)


@given(heading_s, pitch_s, roll_s)
@settings(max_examples=500)
def test_hpr_round_trip(h: float, p: float, r: float) -> None:
    out = enu_rotation_to_hpr(hpr_to_enu_rotation(HeadingPitchRoll(h, p, r)))
    assert wrap_180(out.heading - h) == pytest.approx(0.0, abs=1e-6)
    assert out.pitch == pytest.approx(p, abs=1e-6)
    assert wrap_180(out.roll - r) == pytest.approx(0.0, abs=1e-6)


@given(heading_s, pitch_s, roll_s)
def test_rotation_is_proper(h: float, p: float, r: float) -> None:
    rot = hpr_to_enu_rotation(HeadingPitchRoll(h, p, r))
    assert np.allclose(rot.T @ rot, np.eye(3), atol=1e-12)
    assert np.linalg.det(rot) == pytest.approx(1.0)


@pytest.mark.parametrize(
    ("hpr", "forward"),
    [
        (HeadingPitchRoll(0, 0), [0, 1, 0]),  # north
        (HeadingPitchRoll(90, 0), [1, 0, 0]),  # east
        (HeadingPitchRoll(180, 0), [0, -1, 0]),  # south
        (HeadingPitchRoll(270, 0), [-1, 0, 0]),  # west
        (HeadingPitchRoll(0, -90), [0, 0, -1]),  # nadir
        (HeadingPitchRoll(45, -45), [0.5, 0.5, -math.sqrt(0.5)]),
    ],
)
def test_forward_vector_semantics(hpr: HeadingPitchRoll, forward: list[float]) -> None:
    assert np.allclose(hpr_to_enu_rotation(hpr)[:, 2], forward, atol=1e-12)


def test_positive_roll_tips_right_side_down() -> None:
    right = hpr_to_enu_rotation(HeadingPitchRoll(0, 0, 10))[:, 0]
    assert right[2] < 0


@given(heading_s)
def test_nadir_heading_is_carried_by_image_up(h: float) -> None:
    out = enu_rotation_to_hpr(hpr_to_enu_rotation(HeadingPitchRoll(h, -90.0)))
    assert wrap_180(out.heading - h) == pytest.approx(0.0, abs=1e-6)
    assert out.roll == 0.0


def test_dji_gimbal_maps_directly() -> None:
    hpr = from_dji_gimbal(-30.0, -45.0, 0.0)
    assert hpr.heading == pytest.approx(330.0)
    assert hpr.pitch == -45.0


def test_opengl_conversion_round_trip() -> None:
    rot = hpr_to_enu_rotation(HeadingPitchRoll(30, -20, 5))
    gl = opencv_to_opengl(rot)
    assert np.allclose(-gl[:, 2], rot[:, 2])  # GL looks down -z
    assert np.allclose(opengl_to_opencv(gl), rot)


@given(st.floats(-60, 60), st.floats(-170, 170), heading_s, pitch_s, roll_s)
@settings(max_examples=200)
def test_pose_hpr_round_trip_anywhere_on_earth(lat: float, lon: float, h: float, p: float, r: float) -> None:
    pose = CameraPose.from_geodetic_hpr(Geodetic(lat, lon, 250.0), HeadingPitchRoll(h, p, r))
    out = pose.hpr()
    assert wrap_180(out.heading - h) == pytest.approx(0.0, abs=1e-5)
    assert out.pitch == pytest.approx(p, abs=1e-5)
    assert wrap_180(out.roll - r) == pytest.approx(0.0, abs=1e-5)
    assert pose.geodetic.height == pytest.approx(250.0, abs=1e-3)


def test_projection_of_point_straight_ahead_hits_principal_point() -> None:
    frame = EnuFrame(Geodetic(48.2, 16.37, 0.0))
    pose = CameraPose.look_at(frame, np.array([0.0, -300.0, 150.0]), np.array([0.0, 0.0, 0.0]))
    k = Intrinsics.from_horizontal_fov(1000, 750, 70.0)
    target = frame.local_to_ecef(np.array([[0.0, 0.0, 0.0], [10.0, 0.0, 0.0]]))
    uv, depth = pose.project_ecef(target, k)
    assert np.allclose(uv[0], [500.0, 375.0], atol=1e-6)
    assert depth[0] == pytest.approx(math.hypot(300.0, 150.0))
    assert uv[1, 0] > 500.0  # a point to the east appears to the right when looking north


def test_look_at_nadir_has_north_up() -> None:
    frame = EnuFrame(Geodetic(10.0, 10.0, 0.0))
    pose = CameraPose.look_at(frame, np.array([0.0, 0.0, 100.0]), np.array([0.0, 0.0, 0.0]))
    hpr = pose.hpr()
    assert hpr.pitch == pytest.approx(-90.0, abs=1e-4)
    assert wrap_180(hpr.heading) == pytest.approx(0.0, abs=1e-4)


def test_pose_rejects_reflection() -> None:
    with pytest.raises(ValueError, match="right-handed"):
        CameraPose(np.zeros(3), np.diag([1.0, 1.0, -1.0]))


@given(heading_s, pitch_s, heading_s, pitch_s)
def test_rotation_angle_is_symmetric_and_bounded(h1: float, p1: float, h2: float, p2: float) -> None:
    a = hpr_to_enu_rotation(HeadingPitchRoll(h1, p1))
    b = hpr_to_enu_rotation(HeadingPitchRoll(h2, p2))
    assume(not np.allclose(a, b))
    assert rotation_angle_deg(a, b) == pytest.approx(rotation_angle_deg(b, a))
    assert 0.0 <= rotation_angle_deg(a, b) <= 180.0


def test_intrinsics_from_35mm_equivalent() -> None:
    # A 24 mm-equivalent lens has an 84 degree diagonal FOV.
    k = Intrinsics.from_35mm_equivalent(4000, 3000, 24.0)
    diag_fov = math.degrees(2 * math.atan(math.hypot(4000, 3000) / 2 / k.focal_px))
    assert diag_fov == pytest.approx(84.1, abs=0.1)
    assert Intrinsics.from_horizontal_fov(1000, 500, k.hfov_deg).focal_px == pytest.approx(k.focal_px / 4, rel=1e-9)
