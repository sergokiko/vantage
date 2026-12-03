"""ReferenceScene backed by an OGC 3D Tiles tileset and the OpenGL renderer.

Tiles live only in memory for the lifetime of one opened scene (one job), which
keeps tile caching to the minimum a single run needs.
"""

from __future__ import annotations

import concurrent.futures
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

from locator.core.errors import AppError
from locator.core.progress import NullProgress, Progress
from locator.domain.camera.intrinsics import Intrinsics
from locator.domain.camera.pose import CameraPose
from locator.domain.geo.frames import EnuFrame, Geodetic
from locator.i12e.render.moderngl.gl_scene_renderer import GlFrame, GlSceneRenderer, SceneMesh
from locator.i12e.tiles.glb_decoder import decode_glb
from locator.i12e.tiles.tileset_source import TilesetAccessError, TilesetSource
from locator.i12e.tiles.tileset_traverser import LodPolicy, SelectedTile, TilesetTraverser

MAX_MISSING_FRACTION = 0.1  # more missing tiles than this and the area is not usable for matching


@dataclass(frozen=True, slots=True)
class GlRenderedView:
    frame_: GlFrame
    pose_: CameraPose
    intrinsics_: Intrinsics
    enu: EnuFrame

    @property
    def image(self) -> NDArray[np.uint8]:
        return self.frame_.color

    @property
    def valid(self) -> NDArray[np.bool_]:
        return self.frame_.valid

    @property
    def pose(self) -> CameraPose:
        return self.pose_

    @property
    def intrinsics(self) -> Intrinsics:
        return self.intrinsics_

    def lift(self, pixels: NDArray[np.float64]) -> tuple[NDArray[np.float64], NDArray[np.bool_]]:
        px = np.asarray(pixels, dtype=np.float64).reshape(-1, 2)
        h, w = self.frame_.valid.shape
        cols = np.clip(np.floor(px[:, 0]).astype(int), 0, w - 1)
        rows = np.clip(np.floor(px[:, 1]).astype(int), 0, h - 1)
        valid = self.frame_.valid[rows, cols].copy()
        local = self.frame_.xyz[rows, cols].astype(np.float64)
        local[~valid] = 0.0
        return self.enu.local_to_ecef(local), valid


class TilesSceneView:
    def __init__(self, renderer: GlSceneRenderer, frame: EnuFrame, attributions: tuple[str, ...]) -> None:
        self._renderer = renderer
        self._frame = frame
        self._attributions = attributions

    @property
    def frame(self) -> EnuFrame:
        return self._frame

    @property
    def attributions(self) -> tuple[str, ...]:
        return self._attributions

    def render(self, pose: CameraPose, intrinsics: Intrinsics) -> GlRenderedView:
        position, rotation = pose.in_frame(self._frame)
        gl = self._renderer.render(position, rotation, intrinsics)
        return GlRenderedView(gl, pose, intrinsics, self._frame)

    def ground_height(self, lat: float, lon: float) -> float | None:
        above = Geodetic(lat, lon, 0.0)
        local = self._frame.geodetic_to_local(above)
        eye = local + np.array([0.0, 0.0, 4_000.0])
        pose = CameraPose.look_at(self._frame, eye, local)
        k = Intrinsics.from_horizontal_fov(9, 9, 2.0)  # the centre pixel looks exactly at the point
        view = self.render(pose, k)
        if not view.valid[4, 4]:
            return None
        hit = view.frame_.xyz[4, 4].astype(np.float64)
        return self._frame.local_to_geodetic(hit).height

    def close(self) -> None:
        self._renderer.close()

    def __enter__(self) -> TilesSceneView:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()


class TilesReferenceScene:
    def __init__(
        self,
        source_factory: Callable[[], TilesetSource],
        *,
        policy: LodPolicy | None = None,
        fetch_workers: int = 16,
        gl_backend: str | None = None,
    ) -> None:
        self._source_factory = source_factory
        self._policy = policy or LodPolicy()
        self._workers = fetch_workers
        self._gl_backend = gl_backend

    def open(self, center: Geodetic, radius_m: float, progress: Progress | None = None) -> TilesSceneView:
        report = progress or NullProgress()
        source = self._source_factory()
        policy = LodPolicy(
            radius_m=radius_m,
            near_error_m=self._policy.near_error_m,
            error_per_m=self._policy.error_per_m,
            max_tiles=self._policy.max_tiles,
        )
        frame = EnuFrame(center.with_height(0.0))
        traverser = TilesetTraverser(source, max_workers=self._workers)
        tiles = traverser.select(center.with_height(0.0).to_ecef(), policy)
        report(f"selected {len(tiles)} 3D tiles within {radius_m:.0f} m", evidence={"tiles": len(tiles)})
        failed = traverser.skipped

        meshes: list[SceneMesh] = []
        credits: Counter[str] = Counter()

        def load(tile: SelectedTile) -> tuple[list[SceneMesh], str | None] | None:
            try:
                decoded = decode_glb(source.fetch(tile.uri))
            except (AppError, ValueError):  # unreachable or malformed
                return None  # counted below; a few missing tiles only leave small holes
            out = []
            for part in decoded.parts:
                ecef = np.c_[part.positions, np.ones(len(part.positions))] @ tile.transform.T
                local = frame.ecef_to_local(ecef[:, :3]).astype(np.float32)
                out.append(SceneMesh(local, part.uvs, part.indices, part.texture, part.color))
            return out, decoded.copyright

        with concurrent.futures.ThreadPoolExecutor(self._workers) as pool:
            for i, loaded in enumerate(pool.map(load, tiles), start=1):
                if loaded is None:
                    failed += 1
                else:
                    parts, credit = loaded
                    meshes.extend(parts)
                    for c in (credit or "").split(";"):
                        if c.strip():
                            credits[c.strip()] += 1
                if i % 50 == 0 or i == len(tiles):
                    report(f"loaded {i}/{len(tiles)} tiles", fraction=i / max(1, len(tiles)))

        if failed > MAX_MISSING_FRACTION * max(1, len(tiles)):
            raise TilesetAccessError(f"{failed} of the 3D tiles for this area could not be loaded")
        if failed:
            report(f"{failed} 3D tiles could not be loaded; their small areas are left out")
        renderer = GlSceneRenderer(backend=self._gl_backend)
        renderer.set_meshes(meshes)
        close = getattr(source, "close", None)
        if callable(close):
            close()
        return TilesSceneView(renderer, frame, tuple(c for c, _ in credits.most_common()))
