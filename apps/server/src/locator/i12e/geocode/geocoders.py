"""Place-name → coordinates, for user hints and landmarks named by the vision model.

``GoogleGeocoder`` needs the Geocoding API enabled on a key without referrer restrictions;
``IonGeocoder`` reaches the same Google geocoder through Cesium ion with the ion token the 3D
tiles use; ``NominatimGeocoder`` uses OpenStreetMap's free service (max 1 request/s, generic
User-Agent, no personal data). ``FallbackGeocoder`` tries them in order.

Google matches loose spellings ("Sts." for "St.", a romanised local name); OpenStreetMap
finds a place only when every word of the query is in its name.
"""

from __future__ import annotations

import threading
import time
from typing import Any

import httpx

from locator.app.coarse.port.geocoder import Geocoder, Place
from locator.core.errors import AppError
from locator.domain.geo.frames import Geodetic, haversine_m

USER_AGENT = "drone-locator/0.1 (open-source prototype)"


class GeocodingError(AppError):
    code = "geocoding_failed"


def _radius_from_box(south: float, north: float, west: float, east: float) -> float:
    return max(30.0, haversine_m(Geodetic(south, west), Geodetic(north, east)) / 2.0)


_OSM_LANDMARK_CLASSES = {"tourism", "historic", "building", "amenity", "man_made", "leisure", "bridge", "railway"}
# Nominatim ranks streets and paths 26-27 (squares are class "place", bus stops rank 30). It
# splits a street into short pieces and answers with one of them, maybe kilometres from the view.
_OSM_STREET_RANKS = {26, 27}
STREET_RADIUS_M = 2_000.0
# ion's hits carry only a box. Google frames a building or a bridge in a few hundred metres,
# a street or a town in kilometres.
_ION_LANDMARK_MAX_RADIUS_M = 500.0
_GOOGLE_LANDMARK_TYPES = {
    "tourist_attraction", "point_of_interest", "establishment", "premise", "church", "place_of_worship",
    "museum", "stadium", "park", "natural_feature", "airport", "university", "subpremise", "landmark",
}  # fmt: skip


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
            label, detail = _split_address(str(item.get("display_name", "")), query)
            category = item.get("category", item.get("class"))
            radius = _radius_from_box(s, n, w, e)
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


class IonGeocoder:
    """Google's geocoder through Cesium ion's REST API (``/v1/geocode/search``)."""

    def __init__(
        self, token: str, client: httpx.Client | None = None, base_url: str = "https://api.cesium.com"
    ) -> None:
        self._url = f"{base_url.rstrip('/')}/v1/geocode/search"
        self._headers = {"Authorization": f"Bearer {token}"}
        self._client = client or httpx.Client(timeout=15.0)

    def search(
        self,
        query: str,
        near: Geodetic | None = None,  # noqa: ARG002 - ion takes no location bias; queries name the city
        limit: int = 3,
    ) -> list[Place]:
        try:
            r = self._client.get(self._url, params={"text": query, "geocoder": "google"}, headers=self._headers)
        except httpx.HTTPError as exc:
            raise GeocodingError("Cesium ion geocoding is unreachable") from exc
        if r.status_code in (401, 403):
            raise GeocodingError(f"Cesium ion refused the token for geocoding (HTTP {r.status_code})")
        if r.status_code >= 400:
            raise GeocodingError(f"Cesium ion geocoding failed (HTTP {r.status_code})")
        places = []
        for feature in r.json().get("features", []):
            box = feature.get("bbox") or []
            if len(box) < 4:
                continue
            west, south, east, north = (float(v) for v in box[:4])
            radius = _radius_from_box(south, north, west, east)
            label, detail = _split_address(str(feature.get("properties", {}).get("label", "")), query)
            places.append(
                Place(
                    label=label,
                    center=Geodetic((south + north) / 2.0, (west + east) / 2.0),
                    radius_m=radius,
                    is_landmark=radius <= _ION_LANDMARK_MAX_RADIUS_M,
                    detail=detail,
                )
            )
            if len(places) == limit:
                break
        return places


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
                _radius_from_box(
                    vp["southwest"]["lat"], vp["northeast"]["lat"], vp["southwest"]["lng"], vp["northeast"]["lng"]
                )
                if vp
                else 200.0
            )
            types = set(item.get("types", []))
            label, detail = _split_address(str(item.get("formatted_address", "")), query)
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


def _split_address(address: str, query: str) -> tuple[str, str]:
    """("Karlův most", "Prague 1, Czechia") from a full address; the query when there is none."""
    parts = [p.strip() for p in address.split(",") if p.strip()]
    if not parts:
        return query, ""
    rest = parts[1:]
    if len(rest) > 3:  # OpenStreetMap lists every district; the last few are what tell places apart
        rest = rest[-3:]
    return parts[0], ", ".join(rest)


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
