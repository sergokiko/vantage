"""Place-name → coordinates from Google's geocoder, through Cesium ion.

``IonGeocoder`` reaches the same Google geocoder as ``GoogleGeocoder`` through Cesium ion,
with the ion token the 3D tiles use.
"""

from __future__ import annotations

import httpx

from locator.app.coarse.port.geocoder import Place
from locator.domain.geo.frames import Geodetic
from locator.i12e.geocode.errors import GeocodingError
from locator.i12e.geocode.place_fields import radius_from_box, split_address

# ion's hits carry only a box. Google frames a building or a bridge in a few hundred metres,
# a street or a town in kilometres.
_ION_LANDMARK_MAX_RADIUS_M = 500.0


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
            radius = radius_from_box(south, north, west, east)
            label, detail = split_address(str(feature.get("properties", {}).get("label", "")), query)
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
