"""Place-name → coordinates, for user hints and landmarks named by the vision model.

``FallbackGeocoder`` tries several geocoders in order.

Google matches loose spellings ("Sts." for "St.", a romanised local name); OpenStreetMap
finds a place only when every word of the query is in its name.
"""

from __future__ import annotations

from locator.app.coarse.port.geocoder import Geocoder, Place
from locator.core.errors import AppError
from locator.domain.geo.frames import Geodetic


class FallbackGeocoder:
    """Asks each geocoder in turn until one finds something; one that refuses is skipped."""

    def __init__(self, *geocoders: Geocoder) -> None:
        self._geocoders = geocoders

    def search(self, query: str, near: Geodetic | None = None, limit: int = 3) -> list[Place]:
        last: AppError | None = None
        answered = False
        for g in self._geocoders:
            try:
                places = g.search(query, near=near, limit=limit)
            except AppError as exc:
                last = exc
                continue
            if places:
                return places
            answered = True
        if last is not None and not answered:
            raise last
        return []
