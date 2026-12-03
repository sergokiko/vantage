"""Place-name → coordinates from OpenStreetMap.

``NominatimGeocoder`` uses OpenStreetMap's free service (max 1 request/s, generic
User-Agent, no personal data).
"""

from __future__ import annotations

import threading
import time
from typing import Any

import httpx

from locator.app.coarse.port.geocoder import Place
from locator.domain.geo.frames import Geodetic
from locator.i12e.geocode.errors import GeocodingError
from locator.i12e.geocode.place_fields import radius_from_box, split_address

USER_AGENT = "drone-locator/0.1 (open-source prototype)"

_OSM_LANDMARK_CLASSES = {"tourism", "historic", "building", "amenity", "man_made", "leisure", "bridge", "railway"}
# Nominatim ranks streets and paths 26-27 (squares are class "place", bus stops rank 30). It
# splits a street into short pieces and answers with one of them, maybe kilometres from the view.
_OSM_STREET_RANKS = {26, 27}
STREET_RADIUS_M = 2_000.0


class NominatimGeocoder:
    def __init__(
        self, base_url: str = "https://nominatim.openstreetmap.org", client: httpx.Client | None = None
    ) -> None:
        self._base = base_url.rstrip("/")
        self._client = client or httpx.Client(timeout=15.0, headers={"User-Agent": USER_AGENT})
        self._lock = threading.Lock()
        self._last = 0.0

    def search(self, query: str, near: Geodetic | None = None, limit: int = 3) -> list[Place]:
        # English names, like the rest of the app ("Prague, Czechia", not "Praha, Česko")
        params: dict[str, Any] = {"q": query, "format": "jsonv2", "limit": limit, "accept-language": "en"}
        if near is not None:  # bias, not restrict, towards the neighbourhood
            d = 0.25
            params["viewbox"] = f"{near.lon - d},{near.lat + d},{near.lon + d},{near.lat - d}"
        with self._lock:  # usage policy: at most one request per second
            wait = 1.0 - (time.monotonic() - self._last)
            if wait > 0:
                time.sleep(wait)
            try:
                r = self._client.get(f"{self._base}/search", params=params)
            except httpx.HTTPError as exc:
                raise GeocodingError("OpenStreetMap geocoding is unreachable") from exc
            finally:
                self._last = time.monotonic()
        if r.status_code >= 400:
            raise GeocodingError(f"OpenStreetMap geocoding failed (HTTP {r.status_code})")
        places = []
        for item in r.json():
            s, n, w, e = (float(v) for v in item["boundingbox"])
            label, detail = split_address(str(item.get("display_name", "")), query)
            category = item.get("category", item.get("class"))
            radius = radius_from_box(s, n, w, e)
            if category == "highway" and item.get("place_rank") in _OSM_STREET_RANKS:
                radius = max(radius, STREET_RADIUS_M)
            places.append(
                Place(
                    label=label,
                    center=Geodetic(float(item["lat"]), float(item["lon"])),
                    radius_m=radius,
                    is_landmark=category in _OSM_LANDMARK_CLASSES,
                    detail=detail,
                )
            )
        return places
