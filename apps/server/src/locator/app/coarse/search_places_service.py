"""Place search for the person asked to drop a pin ("Prague", "Charles Bridge").

A photorealistic globe has no names on it, so finding a city by eye is hard. The geocoder
that turns the vision model's landmark names into anchors also answers the user's own query.
"""

from __future__ import annotations

from locator.app.coarse.port.geocoder import Geocoder, Place
from locator.core.errors import InvalidInputError
from locator.domain.geo.frames import haversine_m

MAX_QUERY_CHARS = 200
MAX_RESULTS = 8
SAME_PLACE_M = 1_000.0  # OpenStreetMap maps a bridge or a street as several pieces with one name


class SearchPlacesService:
    def __init__(self, geocoder: Geocoder | None) -> None:
        self._geocoder = geocoder

    @property
    def available(self) -> bool:
        return self._geocoder is not None

    def execute(self, query: str, limit: int = 5) -> list[Place]:
        q = " ".join(query.split())[:MAX_QUERY_CHARS]
        if len(q) < 2:
            raise InvalidInputError("type at least 2 characters to search for a place")
        if self._geocoder is None:
            return []
        limit = max(1, min(limit, MAX_RESULTS))
        hits: list[Place] = []
        for place in self._geocoder.search(q, limit=limit + 3):
            if not any(_same(place, h) for h in hits):
                hits.append(place)
        return hits[:limit]


def _same(a: Place, b: Place) -> bool:
    return a.label == b.label and haversine_m(a.center, b.center) <= SAME_PLACE_M
