"""The 3D reference the photo is matched against (Google 3D Tiles, synthetic city...).

The seam is "render a view and lift its pixels to 3D", so a headless-browser
renderer could replace the OpenGL one without touching the matching logic.
"""

from __future__ import annotations

from typing import Protocol

import numpy as np
from numpy.typing import NDArray

from locator.core.progress import Progress
from locator.domain.camera.intrinsics import Intrinsics
from locator.domain.camera.pose import CameraPose
from locator.domain.geo.frames import EnuFrame, Geodetic


class RenderedView(Protocol):
    @property
    def image(self) -> NDArray[np.uint8]: ...  # (H, W, 3) RGB, row 0 = top

    @property
    def valid(self) -> NDArray[np.bool_]: ...  # (H, W) True where the mesh was hit (False = sky)

    @property
    def pose(self) -> CameraPose: ...

    @property
    def intrinsics(self) -> Intrinsics: ...

    def lift(self, pixels: NDArray[np.float64]) -> tuple[NDArray[np.float64], NDArray[np.bool_]]:
        """ECEF points (N, 3) seen at pixel coordinates (N, 2), and which of them hit geometry."""
        ...


class SceneView(Protocol):
    @property
    def frame(self) -> EnuFrame: ...

    @property
    def attributions(self) -> tuple[str, ...]: ...

    def render(self, pose: CameraPose, intrinsics: Intrinsics) -> RenderedView: ...

    def ground_height(self, lat: float, lon: float) -> float | None:
        """Ellipsoidal height of the mesh surface below a point, if the mesh covers it."""
        ...

    def close(self) -> None: ...


class ReferenceScene(Protocol):
    def open(self, center: Geodetic, radius_m: float, progress: Progress | None = None) -> SceneView: ...
