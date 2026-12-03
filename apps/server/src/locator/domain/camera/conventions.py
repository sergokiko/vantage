"""Orientation conventions, all converging on one canonical form.

Canonical: a rotation whose columns are the camera's OpenCV axes (x right, y down,
z forward) expressed in some world frame (local ENU or ECEF).

Human-facing heading/pitch/roll follow drone and Cesium usage:
  * heading - clockwise from true north, degrees
  * pitch   - 0 at the horizon, negative looking down (-90 = nadir)
  * roll    - positive when the image's right side tips down

DJI gimbal angles (``GimbalYawDegree`` etc.) are already in this convention.
Cesium is driven with direction/up vectors instead of HPR so that no second
convention exists on the frontend.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from locator.domain.geo.frames import Mat3, Vec3

_NADIR_EPS = 1e-6  # ~0.00006 deg from straight down


@dataclass(frozen=True, slots=True)
class HeadingPitchRoll:
    heading: float
    pitch: float
    roll: float = 0.0

    def normalized(self) -> HeadingPitchRoll:
        return HeadingPitchRoll(normalize_heading(self.heading), self.pitch, wrap_180(self.roll))


def normalize_heading(deg: float) -> float:
    h = deg % 360.0
    return 0.0 if math.isclose(h, 360.0) else h


def wrap_180(deg: float) -> float:
    return (deg + 180.0) % 360.0 - 180.0


def _basis(heading_rad: float, pitch_rad: float) -> tuple[Vec3, Vec3, Vec3]:
    ch, sh = math.cos(heading_rad), math.sin(heading_rad)
    cp, sp = math.cos(pitch_rad), math.sin(pitch_rad)
    forward = np.array([sh * cp, ch * cp, sp])
    right0 = np.array([ch, -sh, 0.0])
    up0 = np.cross(right0, forward)
    return forward, right0, up0


def hpr_to_enu_rotation(hpr: HeadingPitchRoll) -> Mat3:
    """Camera (OpenCV axes) → local ENU rotation."""
    forward, right0, up0 = _basis(math.radians(hpr.heading), math.radians(hpr.pitch))
    cr, sr = math.cos(math.radians(hpr.roll)), math.sin(math.radians(hpr.roll))
    right = right0 * cr - up0 * sr
    up = up0 * cr + right0 * sr
    return np.column_stack([right, -up, forward])


def enu_rotation_to_hpr(r_cam_to_enu: Mat3) -> HeadingPitchRoll:
    r = np.asarray(r_cam_to_enu, dtype=np.float64)
    right, down, forward = r[:, 0], r[:, 1], r[:, 2]
    up = -down
    pitch = math.asin(max(-1.0, min(1.0, float(forward[2]))))
    if math.cos(pitch) < _NADIR_EPS:
        # Looking straight down/up: heading is carried by the image's up vector, roll is 0.
        sign = 1.0 if forward[2] < 0 else -1.0
        heading = math.atan2(sign * up[0], sign * up[1])
        return HeadingPitchRoll(normalize_heading(math.degrees(heading)), math.degrees(pitch), 0.0)
    heading = math.atan2(float(forward[0]), float(forward[1]))
    _, right0, up0 = _basis(heading, pitch)
    roll = math.atan2(-float(right @ up0), float(right @ right0))
    return HeadingPitchRoll(normalize_heading(math.degrees(heading)), math.degrees(pitch), math.degrees(roll))


_CV_TO_GL = np.diag([1.0, -1.0, -1.0])


def opencv_to_opengl(r_cam_to_world: Mat3) -> Mat3:
    """OpenGL cameras look down -z with y up; same world frame, flipped camera axes."""
    return np.asarray(r_cam_to_world, dtype=np.float64) @ _CV_TO_GL


def opengl_to_opencv(r_cam_to_world: Mat3) -> Mat3:
    return np.asarray(r_cam_to_world, dtype=np.float64) @ _CV_TO_GL


def from_dji_gimbal(yaw_deg: float, pitch_deg: float, roll_deg: float = 0.0) -> HeadingPitchRoll:
    """DJI gimbal angles are already heading/pitch/roll in our convention."""
    return HeadingPitchRoll(normalize_heading(yaw_deg), pitch_deg, roll_deg)


def rotation_angle_deg(a: Mat3, b: Mat3) -> float:
    """Geodesic angle between two rotations."""
    cos_theta = (float(np.trace(np.asarray(a).T @ np.asarray(b))) - 1.0) / 2.0
    return math.degrees(math.acos(max(-1.0, min(1.0, cos_theta))))
