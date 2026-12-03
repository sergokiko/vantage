"""Absolute pose from 2D-3D correspondences (PnP), optionally with unknown focal length.

Not behind a port: OpenCV + SciPy are the implementation and nothing varies here.
Everything runs in a local ENU frame for numerical conditioning.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

import cv2
import numpy as np
from numpy.typing import NDArray
from scipy.optimize import least_squares
from scipy.spatial import ConvexHull, QhullError

from locator.domain.camera.intrinsics import Intrinsics
from locator.domain.camera.pose import CameraPose
from locator.domain.geo.frames import EnuFrame
from locator.domain.localization.result import PoseQuality

# Degrees. Down to 15: a skyline zoomed in from kilometres away (London, 2 km: 24 degrees).
DEFAULT_HFOV_GRID = tuple(range(15, 115, 5))


@dataclass(frozen=True, slots=True)
class PnpSolution:
    pose: CameraPose
    intrinsics: Intrinsics
    inliers: NDArray[np.bool_]
    residuals_px: NDArray[np.float64]  # per correspondence, all points

    @property
    def inlier_count(self) -> int:
        return int(self.inliers.sum())

    @property
    def median_error_px(self) -> float:
        return float(np.median(self.residuals_px[self.inliers])) if self.inlier_count else math.inf

    def quality(self, image_px: NDArray[np.float64], *, reference_width: int = 1024) -> PoseQuality:
        scale = reference_width / self.intrinsics.width
        return PoseQuality(
            inliers=self.inlier_count,
            median_reprojection_px=self.median_error_px * scale,
            coverage=inlier_coverage(image_px[self.inliers], self.intrinsics.width, self.intrinsics.height),
            uncertainty_m=None,
        )


def inlier_coverage(points: NDArray[np.float64], width: int, height: int) -> float:
    if len(points) < 3:
        return 0.0
    try:
        return float(ConvexHull(points).volume / (width * height))  # "volume" is the area in 2D
    except QhullError:
        return 0.0


def _project(
    rvec: NDArray[np.float64], tvec: NDArray[np.float64], k: NDArray[np.float64], pts: NDArray[np.float64]
) -> NDArray[np.float64]:
    proj, _ = cv2.projectPoints(pts, rvec, tvec, k, None)
    return np.asarray(proj.reshape(-1, 2), dtype=np.float64)


def _ransac(
    pts_local: NDArray[np.float64], px: NDArray[np.float64], k: Intrinsics, threshold_px: float, min_points: int
) -> tuple[NDArray[np.float64], NDArray[np.float64], NDArray[np.bool_]] | None:
    ok, rvec, tvec, idx = cv2.solvePnPRansac(
        pts_local,
        px,
        k.matrix,
        None,
        iterationsCount=4000,
        reprojectionError=threshold_px,
        confidence=0.9999,
        flags=cv2.SOLVEPNP_SQPNP,
    )
    if not ok or idx is None or len(idx) < min_points:
        return None
    inliers = np.zeros(len(px), dtype=bool)
    inliers[idx.reshape(-1)] = True
    rvec, tvec = cv2.solvePnPRefineLM(pts_local[inliers], px[inliers], k.matrix, None, rvec, tvec)
    return np.asarray(rvec, dtype=np.float64).reshape(3), np.asarray(tvec, dtype=np.float64).reshape(3), inliers


def _refine_with_focal(
    pts: NDArray[np.float64],
    px: NDArray[np.float64],
    k: Intrinsics,
    rvec: NDArray[np.float64],
    tvec: NDArray[np.float64],
    threshold_px: float,
) -> tuple[NDArray[np.float64], NDArray[np.float64], float]:
    def residuals(x: NDArray[np.float64]) -> NDArray[np.float64]:
        kk = k.with_focal(float(np.exp(x[6]))).matrix
        return (_project(x[:3], x[3:6], kk, pts) - px).reshape(-1)

    x0 = np.r_[rvec, tvec, math.log(k.focal_px)]
    res = least_squares(residuals, x0, loss="huber", f_scale=threshold_px / 2, max_nfev=200)
    x = np.asarray(res.x, dtype=np.float64)
    return x[:3], x[3:6], float(np.exp(x[6]))


def solve_pnp(
    image_px: NDArray[np.float64],
    world_ecef: NDArray[np.float64],
    intrinsics: Intrinsics,
    frame: EnuFrame,
    *,
    focal_known: bool,
    threshold_px: float = 6.0,
    hfov_grid: Sequence[float] = DEFAULT_HFOV_GRID,
    min_points: int = 6,
) -> PnpSolution | None:
    """Pose (and focal, unless known) that best explains the correspondences.

    ``min_points`` agreeing correspondences are required: 6 for automatic matches, where a few
    agreeing by chance must not count; as few as 4 for hand-placed point pairs with a known lens
    (OpenCV then solves 4 with P3P, checked by the fourth, and 5 directly).
    """
    px = np.ascontiguousarray(image_px, dtype=np.float64).reshape(-1, 2)
    local = frame.ecef_to_local(np.asarray(world_ecef, dtype=np.float64).reshape(-1, 3))
    centroid = local.mean(axis=0)
    pts = np.ascontiguousarray(local - centroid)  # better conditioned for the solver
    if len(px) < max(4, min_points):
        return None

    candidates = (
        [intrinsics]
        if focal_known
        else [Intrinsics.from_horizontal_fov(intrinsics.width, intrinsics.height, f) for f in hfov_grid]
    )
    best: tuple[int, float, Intrinsics, NDArray[np.float64], NDArray[np.float64], NDArray[np.bool_]] | None = None
    for k in candidates:
        found = _ransac(pts, px, k, threshold_px, max(4, min_points))
        if found is None:
            continue
        rvec, tvec, inliers = found
        err = np.linalg.norm(_project(rvec, tvec, k.matrix, pts[inliers]) - px[inliers], axis=1)
        key = (int(inliers.sum()), -float(np.median(err)))
        if best is None or key > (best[0], best[1]):
            best = (key[0], key[1], k, rvec, tvec, inliers)
    if best is None:
        return None
    _, _, k, rvec, tvec, inliers = best

    if not focal_known:
        rvec, tvec, focal = _refine_with_focal(pts[inliers], px[inliers], k, rvec, tvec, threshold_px)
        if 0.2 * k.width < focal < 5.0 * k.width:
            k = k.with_focal(focal)
    residuals = np.linalg.norm(_project(rvec, tvec, k.matrix, pts) - px, axis=1)
    inliers = residuals < threshold_px
    if inliers.sum() >= max(4, min_points):
        refined = cv2.solvePnPRefineLM(pts[inliers], px[inliers], k.matrix, None, rvec, tvec)
        rvec = np.asarray(refined[0], dtype=np.float64).reshape(3)
        tvec = np.asarray(refined[1], dtype=np.float64).reshape(3)
        residuals = np.linalg.norm(_project(rvec, tvec, k.matrix, pts) - px, axis=1)
        inliers = residuals < threshold_px

    r_world_to_cam = np.asarray(cv2.Rodrigues(rvec)[0], dtype=np.float64)
    r_cam_to_local = r_world_to_cam.T
    position_local = -r_cam_to_local @ tvec + centroid
    pose = CameraPose.from_local(frame, position_local, r_cam_to_local)
    return PnpSolution(pose, k, inliers, residuals)
