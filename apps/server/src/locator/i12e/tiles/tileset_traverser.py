"""Selects which tiles to load for one job's area of interest.

Instead of per-view screen-space-error traversal, one region is loaded per job:
tiles are refined until their geometric error is below a target that grows with
distance from the area's centre (fine near the anchor, coarse for the skyline).
All candidate views are then rendered from the same merged mesh.
"""

from __future__ import annotations

import concurrent.futures
import json
import math
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import numpy as np
from numpy.typing import NDArray

from locator.core.errors import AppError
from locator.domain.geo.frames import ecef_to_geodetic, enu_to_ecef_rotation, geodetic_to_ecef
from locator.i12e.tiles.tileset_source import TilesetSource


class TileBudgetExceededError(AppError):
    code = "tile_budget_exceeded"


@dataclass(frozen=True, slots=True)
class LodPolicy:
    radius_m: float = 1_500.0  # nothing farther than this from the centre is loaded
    # Calibrated on Google Photorealistic 3D Tiles (finest level ~2 m geometric error, ~130 kB per tile):
    # a 1.2 km area is ~600 tiles / ~80 MB and loads in a few seconds.
    near_error_m: float = 2.0  # target geometric error at the centre
    error_per_m: float = 0.015  # target grows by this many metres per metre of distance
    max_tiles: int = 2_500

    def target_error(self, distance_m: float) -> float:
        return self.near_error_m + self.error_per_m * distance_m


@dataclass(frozen=True, slots=True)
class SelectedTile:
    uri: str
    transform: NDArray[np.float64]  # tile → ECEF
    geometric_error: float
    distance_m: float


@dataclass(slots=True)
class _Pending:
    tile: dict[str, Any]
    transform: NDArray[np.float64]
    base_uri: str


def _bounding_sphere(volume: dict[str, Any], transform: NDArray[np.float64]) -> tuple[NDArray[np.float64], float]:
    if "box" in volume:
        b = np.asarray(volume["box"], dtype=np.float64)
        center = transform @ np.r_[b[:3], 1.0]
        axes = b[3:].reshape(3, 3)
        scale = float(np.max(np.linalg.norm(transform[:3, :3], axis=0)))
        radius = float(np.sqrt((np.linalg.norm(axes, axis=1) ** 2).sum())) * scale
        return center[:3], radius
    if "sphere" in volume:
        s = np.asarray(volume["sphere"], dtype=np.float64)
        center = transform @ np.r_[s[:3], 1.0]
        scale = float(np.max(np.linalg.norm(transform[:3, :3], axis=0)))
        return center[:3], float(s[3]) * scale
    if "region" in volume:
        w, s_, e, n, h0, h1 = (float(v) for v in volume["region"])
        corners = np.array(
            [
                geodetic_to_ecef(math.degrees(lat), math.degrees(lon), h)
                for lat in (s_, n)
                for lon in (w, e)
                for h in (h0, h1)
            ]
        )
        center = corners.mean(axis=0)
        return center, float(np.max(np.linalg.norm(corners - center, axis=1)))
    raise ValueError(f"unsupported bounding volume: {sorted(volume)}")


def _tile_transform(tile: dict[str, Any], parent: NDArray[np.float64]) -> NDArray[np.float64]:
    if "transform" not in tile:
        return parent
    local = np.asarray(tile["transform"], dtype=np.float64).reshape(4, 4).T
    return parent @ local


def _content_uri(tile: dict[str, Any]) -> str | None:
    content = tile.get("content") or (tile.get("contents") or [None])[0]
    if not content:
        return None
    return str(content.get("uri") or content.get("url"))


class TilesetTraverser:
    def __init__(self, source: TilesetSource, *, max_workers: int = 16) -> None:
        self._source = source
        self._workers = max_workers
        self.skipped = 0  # external tilesets that could not be fetched (their area is left out)

    def select(
        self,
        center_ecef: NDArray[np.float64],
        policy: LodPolicy,
        on_progress: Callable[[int, int], None] | None = None,
    ) -> list[SelectedTile]:
        # Distance is measured from the vertical line through the centre, so the terrain height
        # (unknown before tiles load: ~200 m in Vienna, ~1600 m in Denver) does not matter.
        up = vertical_at(center_ecef)
        root_json = self._load_json(self._source.root_uri)
        frontier = [_Pending(root_json["root"], np.eye(4), self._source.root_uri)]
        selected: list[SelectedTile] = []
        visited = 0
        with concurrent.futures.ThreadPoolExecutor(self._workers) as pool:
            while frontier:
                next_frontier: list[_Pending] = []
                external: list[tuple[str, NDArray[np.float64]]] = []
                for item in frontier:
                    visited += 1
                    transform = _tile_transform(item.tile, item.transform)
                    center, radius = _bounding_sphere(item.tile["boundingVolume"], transform)
                    distance = max(0.0, _horizontal_distance(center, center_ecef, up) - radius)
                    if distance > policy.radius_m:
                        continue
                    uri = _content_uri(item.tile)
                    resolved = self._source.resolve(item.base_uri, uri) if uri else None
                    is_external = resolved is not None and _is_json(resolved)
                    children = item.tile.get("children") or []
                    fine_enough = float(item.tile.get("geometricError", 0.0)) <= policy.target_error(distance)
                    if is_external:
                        assert resolved is not None
                        external.append((resolved, transform))
                        continue
                    if fine_enough or not children:
                        if resolved is not None:
                            selected.append(
                                SelectedTile(resolved, transform, float(item.tile.get("geometricError", 0.0)), distance)
                            )
                        continue
                    if resolved is not None and str(item.tile.get("refine", "REPLACE")).upper() == "ADD":
                        selected.append(SelectedTile(resolved, transform, float(item.tile["geometricError"]), distance))
                    next_frontier.extend(_Pending(c, transform, item.base_uri) for c in children)
                if len(selected) > policy.max_tiles:
                    raise TileBudgetExceededError(
                        f"more than {policy.max_tiles} tiles selected; narrow the search area"
                    )
                for (uri, transform), doc in zip(
                    external, pool.map(self._try_load_json, [u for u, _ in external]), strict=True
                ):
                    if doc is None:
                        self.skipped += 1
                        continue
                    next_frontier.append(_Pending(doc["root"], transform, uri))
                if on_progress is not None:
                    on_progress(visited, len(selected))
                frontier = next_frontier
        return selected

    def _load_json(self, uri: str) -> dict[str, Any]:
        data: dict[str, Any] = json.loads(self._source.fetch(uri))
        return data

    def _try_load_json(self, uri: str) -> dict[str, Any] | None:
        """A nested tileset that keeps failing costs its area, not the whole job."""
        try:
            return self._load_json(uri)
        except (AppError, ValueError):
            return None


def vertical_at(ecef: NDArray[np.float64]) -> NDArray[np.float64]:
    """The local (geodetic) up direction - not the geocentric one, which is ~0.2 degrees off."""
    lat, lon, _ = ecef_to_geodetic(ecef)
    return enu_to_ecef_rotation(lat, lon)[:, 2]


VERTICAL_REACH_M = 15_000.0  # covers any terrain and the highest buildings, not the antipode


def _horizontal_distance(point: NDArray[np.float64], centre: NDArray[np.float64], up: NDArray[np.float64]) -> float:
    """Distance to a vertical segment through the centre (±15 km), i.e. horizontal distance near the
    surface - an infinite line would also pass through the antipode."""
    d = point - centre
    along = float(np.clip(d @ up, -VERTICAL_REACH_M, VERTICAL_REACH_M))
    return float(np.linalg.norm(d - along * up))


def _is_json(uri: str) -> bool:
    path = uri.split("?", 1)[0].lower()
    return path.endswith(".json")
