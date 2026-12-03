"""Place-name → coordinates from Google's Geocoding API.

``GoogleGeocoder`` needs the Geocoding API enabled on a key without referrer restrictions.
"""

from __future__ import annotations

from typing import Any

import httpx

from locator.app.coarse.port.geocoder import Place
from locator.domain.geo.frames import Geodetic
from locator.i12e.geocode.errors import GeocodingError
from locator.i12e.geocode.place_fields import radius_from_box, split_address

_GOOGLE_LANDMARK_TYPES = {
    "tourist_attraction", "point_of_interest", "establishment", "premise", "church", "place_of_worship",
    "museum", "stadium", "park", "natural_feature", "airport", "university", "subpremise", "landmark",
}  # fmt: skip


class GoogleGeocoder:
    def __init__(self, api_key: str, client: httpx.Client | None = None) -> None:
        self._key = api_key
        self._client = client or httpx.Client(timeout=15.0)

    def search(self, query: str, near: Geodetic | None = None, limit: int = 3) -> list[Place]:
        params: dict[str, Any] = {"address": query, "key": self._key, "language": "en"}
        if near is not None:
            d = 0.25
            params["bounds"] = f"{near.lat - d},{near.lon - d}|{near.lat + d},{near.lon + d}"
        try:
            r = self._client.get("https://maps.googleapis.com/maps/api/geocode/json", params=params)
        except httpx.HTTPError as exc:
            raise GeocodingError("Google geocoding is unreachable") from exc
        body = r.json() if r.status_code < 500 else {}
        status = body.get("status")
        if status == "ZERO_RESULTS":
            return []
        if status != "OK":
            raise GeocodingError(f"Google geocoding returned {status or r.status_code}")
        places = []
        for item in body["results"][:limit]:
            loc = item["geometry"]["location"]
            vp = item["geometry"].get("viewport")
            radius = (
                radius_from_box(
                    vp["southwest"]["lat"], vp["northeast"]["lat"], vp["southwest"]["lng"], vp["northeast"]["lng"]
                )
                if vp
                else 200.0
            )
            types = set(item.get("types", []))
            label, detail = split_address(str(item.get("formatted_address", "")), query)
            places.append(
                Place(
                    label=label,
                    center=Geodetic(float(loc["lat"]), float(loc["lng"])),
                    radius_m=radius,
                    is_landmark=bool(types & _GOOGLE_LANDMARK_TYPES) and radius < 1_500,
                    detail=detail,
                )
            )
        return places
