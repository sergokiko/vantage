"""The canonical camera pose: ECEF position + camera(OpenCV)→ECEF rotation."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

from locator.domain.camera.conventions import (
    HeadingPitchRoll,
    enu_rotation_to_hpr,
    hpr_to_enu_rotation,
    rotation_angle_deg,
)
from locator.domain.camera.intrinsics import Intrinsics
from locator.domain.geo.frames import EnuFrame, Geodetic, Mat3, Vec3, enu_to_ecef_rotation


@dataclass(frozen=True, slots=True)
class CameraPose:
    position_ecef: Vec3
    rotation_ecef: Mat3

    def __post_init__(self) -> None:
        r = np.asarray(self.rotation_ecef, dtype=np.float64)
        if r.shape != (3, 3) or not np.allclose(r.T @ r, np.eye(3), atol=1e-6):
            raise ValueError("rotation must be orthonormal")
        if np.linalg.det(r) < 0:
            raise ValueError("rotation must be right-handed")

    # --- construction -------------------------------------------------
    @staticmethod
    def from_geodetic_hpr(position: Geodetic, hpr: HeadingPitchRoll) -> CameraPose:
        r_enu = hpr_to_enu_rotation(hpr)
        r_ecef = enu_to_ecef_rotation(position.lat, position.lon) @ r_enu
        return CameraPose(position.to_ecef(), r_ecef)

    @staticmethod
    def from_local(frame: EnuFrame, position_local: Vec3, rotation_local: Mat3) -> CameraPose:
        return CameraPose(frame.local_to_ecef(position_local), frame.local_rotation_to_ecef(rotation_local))

    @staticmethod
    def look_at(frame: EnuFrame, eye_local: Vec3, target_local: Vec3, world_up: Vec3 | None = None) -> CameraPose:
        up = np.array([0.0, 0.0, 1.0]) if world_up is None else np.asarray(world_up, dtype=np.float64)
        forward = np.asarray(target_local, dtype=np.float64) - np.asarray(eye_local, dtype=np.float64)
        forward /= np.linalg.norm(forward)
        right = np.cross(forward, up)
        if np.linalg.norm(right) < 1e-9:  # looking straight up/down: pick north as image-up
            right = np.cross(forward, np.array([0.0, 1.0, 0.0]))
        right /= np.linalg.norm(right)
        down = np.cross(forward, right)
        return CameraPose.from_local(
            frame, np.asarray(eye_local, dtype=np.float64), np.column_stack([right, down, forward])
        )

    # --- views of the pose --------------------------------------------
    @property
    def geodetic(self) -> Geodetic:
        return Geodetic.from_ecef(self.position_ecef)

    @property
    def direction_ecef(self) -> Vec3:
        return np.asarray(self.rotation_ecef[:, 2], dtype=np.float64)

    @property
    def up_ecef(self) -> Vec3:
        return -np.asarray(self.rotation_ecef[:, 1], dtype=np.float64)

    def hpr(self) -> HeadingPitchRoll:
        """Heading/pitch/roll relative to the local ENU frame at the camera."""
        g = self.geodetic
        r_enu = enu_to_ecef_rotation(g.lat, g.lon).T @ self.rotation_ecef
        return enu_rotation_to_hpr(r_enu)

    def in_frame(self, frame: EnuFrame) -> tuple[Vec3, Mat3]:
        return frame.ecef_to_local(self.position_ecef), frame.ecef_rotation_to_local(self.rotation_ecef)

    # --- geometry -------------------------------------------------------
    def project_ecef(
        self, points_ecef: NDArray[np.float64], intrinsics: Intrinsics
    ) -> tuple[NDArray[np.float64], NDArray[np.float64]]:
        """Pixel coordinates (N, 2) and camera-space depth (N,) of ECEF points."""
        pts_cam = (np.asarray(points_ecef, dtype=np.float64) - self.position_ecef) @ self.rotation_ecef
        depth = pts_cam[:, 2]
        with np.errstate(divide="ignore", invalid="ignore"):
            uv = pts_cam[:, :2] / depth[:, None] * intrinsics.focal_px + np.array([intrinsics.cx, intrinsics.cy])
        return uv, depth

    def distance_to(self, other: CameraPose) -> float:
        return float(np.linalg.norm(self.position_ecef - other.position_ecef))

    def angle_to(self, other: CameraPose) -> float:
        return rotation_angle_deg(self.rotation_ecef, other.rotation_ecef)
