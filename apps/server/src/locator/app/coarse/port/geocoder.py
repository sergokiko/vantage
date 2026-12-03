from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from locator.domain.geo.frames import Geodetic


@dataclass(frozen=True, slots=True)
class Place:
    label: str
    center: Geodetic
    radius_m: float  # rough extent: ~100 m for a building, km for a city
    is_landmark: bool
    detail: str = ""  # the rest of the address ("Czechia"), to tell same-named places apart


class Geocoder(Protocol):
    def search(self, query: str, near: Geodetic | None = None, limit: int = 3) -> list[Place]: ...
