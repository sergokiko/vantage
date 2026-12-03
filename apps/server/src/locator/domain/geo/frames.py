"""WGS84 geodetic, ECEF and local ENU frames.

All maths runs in float64. Google 3D Tiles, Cesium and our solver meet in ECEF;
the solver itself works in a local East-North-Up frame anchored near the scene so
that float32 GPU buffers keep millimetre precision.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

WGS84_A = 6_378_137.0
WGS84_F = 1.0 / 298.257223563
WGS84_B = WGS84_A * (1.0 - WGS84_F)
WGS84_E2 = WGS84_F * (2.0 - WGS84_F)
WGS84_EP2 = WGS84_E2 / (1.0 - WGS84_E2)

Vec3 = NDArray[np.float64]
Mat3 = NDArray[np.float64]


@dataclass(frozen=True, slots=True)
class Geodetic:
    """Latitude/longitude in degrees, height in metres above the WGS84 ellipsoid."""

    lat: float
    lon: float
    height: float = 0.0

    def __post_init__(self) -> None:
        if not -90.0 <= self.lat <= 90.0:
            raise ValueError(f"latitude out of range: {self.lat}")
        if not -180.0 <= self.lon <= 180.0:
            raise ValueError(f"longitude out of range: {self.lon}")

    def to_ecef(self) -> Vec3:
        return geodetic_to_ecef(self.lat, self.lon, self.height)

    @staticmethod
    def from_ecef(xyz: Vec3) -> Geodetic:
        lat, lon, h = ecef_to_geodetic(xyz)
        return Geodetic(lat, lon, h)

    def with_height(self, height: float) -> Geodetic:
        return Geodetic(self.lat, self.lon, height)


def geodetic_to_ecef(lat_deg: float, lon_deg: float, height: float) -> Vec3:
    lat = math.radians(lat_deg)
    lon = math.radians(lon_deg)
    sin_lat, cos_lat = math.sin(lat), math.cos(lat)
    n = WGS84_A / math.sqrt(1.0 - WGS84_E2 * sin_lat * sin_lat)
    return np.array(
        [
            (n + height) * cos_lat * math.cos(lon),
            (n + height) * cos_lat * math.sin(lon),
            (n * (1.0 - WGS84_E2) + height) * sin_lat,
        ],
        dtype=np.float64,
    )


def ecef_to_geodetic(xyz: Vec3) -> tuple[float, float, float]:
    """Closed-form conversion (Bowring) refined with two Newton steps; sub-millimetre."""
    x, y, z = (float(v) for v in xyz)
    lon = math.atan2(y, x)
    p = math.hypot(x, y)
    if p < 1e-9:  # on the polar axis
        lat = math.copysign(math.pi / 2.0, z)
        return math.degrees(lat), math.degrees(lon), abs(z) - WGS84_B
    theta = math.atan2(z * WGS84_A, p * WGS84_B)
    lat = math.atan2(
        z + WGS84_EP2 * WGS84_B * math.sin(theta) ** 3,
        p - WGS84_E2 * WGS84_A * math.cos(theta) ** 3,
    )
    for _ in range(2):
        sin_lat = math.sin(lat)
        n = WGS84_A / math.sqrt(1.0 - WGS84_E2 * sin_lat * sin_lat)
        h = p / math.cos(lat) - n
        lat = math.atan2(z, p * (1.0 - WGS84_E2 * n / (n + h)))
    sin_lat = math.sin(lat)
    n = WGS84_A / math.sqrt(1.0 - WGS84_E2 * sin_lat * sin_lat)
    h = p / math.cos(lat) - n if abs(lat) < math.radians(89.0) else z / sin_lat - n * (1.0 - WGS84_E2)
    return math.degrees(lat), math.degrees(lon), h


def enu_to_ecef_rotation(lat_deg: float, lon_deg: float) -> Mat3:
    """Columns are the local East, North and Up unit vectors expressed in ECEF."""
    lat = math.radians(lat_deg)
    lon = math.radians(lon_deg)
    sl, cl = math.sin(lat), math.cos(lat)
    so, co = math.sin(lon), math.cos(lon)
    return np.array(
        [
            [-so, -sl * co, cl * co],
            [co, -sl * so, cl * so],
            [0.0, cl, sl],
        ],
        dtype=np.float64,
    )


@dataclass(frozen=True, slots=True)
class EnuFrame:
    """A local tangent frame. Use one per job, anchored near the scene of interest."""

    origin: Geodetic

    @property
    def origin_ecef(self) -> Vec3:
        return self.origin.to_ecef()

    @property
    def rotation(self) -> Mat3:
        """ENU → ECEF rotation."""
        return enu_to_ecef_rotation(self.origin.lat, self.origin.lon)

    def ecef_to_local(self, points: NDArray[np.float64]) -> NDArray[np.float64]:
        """Map ECEF points (..., 3) into this frame."""
        return (np.asarray(points, dtype=np.float64) - self.origin_ecef) @ self.rotation

    def local_to_ecef(self, points: NDArray[np.float64]) -> NDArray[np.float64]:
        return np.asarray(points, dtype=np.float64) @ self.rotation.T + self.origin_ecef

    def geodetic_to_local(self, point: Geodetic) -> Vec3:
        return self.ecef_to_local(point.to_ecef())

    def local_to_geodetic(self, point: Vec3) -> Geodetic:
        return Geodetic.from_ecef(self.local_to_ecef(point))

    def local_rotation_to_ecef(self, r_local: Mat3) -> Mat3:
        return self.rotation @ r_local

    def ecef_rotation_to_local(self, r_ecef: Mat3) -> Mat3:
        return self.rotation.T @ r_ecef


def haversine_m(a: Geodetic, b: Geodetic) -> float:
    """Great-circle distance on a mean-radius sphere; fine for clue agreement checks."""
    r = 6_371_008.8
    p1, p2 = math.radians(a.lat), math.radians(b.lat)
    dp = p2 - p1
    dl = math.radians(b.lon - a.lon)
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(min(1.0, math.sqrt(h)))
