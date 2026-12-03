"""Geocoder adapters: what a search hit is called, how far it reaches, and what tells same-named
places apart.

Seen on a real photo of the Church of Sts. Olha and Elizabeth in Lviv: OpenStreetMap found no
church under the model's spellings ("Sts.", a romanised Ukrainian name), but did find one piece of
Horodotska Street, 4.9 km away; taken as a precise point, it sent the 3D search to the wrong place.
"""

from __future__ import annotations

from typing import Any

import httpx
import pytest

from locator.app.coarse.port.geocoder import Place
from locator.core.errors import AppError
from locator.domain.geo.frames import Geodetic
from locator.i12e.geocode.errors import GeocodingError
from locator.i12e.geocode.fallback_geocoder import FallbackGeocoder
from locator.i12e.geocode.google_geocoder import GoogleGeocoder
from locator.i12e.geocode.ion_geocoder import IonGeocoder
from locator.i12e.geocode.nominatim_geocoder import NominatimGeocoder


def _client(body: Any, status: int = 200) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(lambda _: httpx.Response(status, json=body)))


def test_openstreetmap_hits_keep_the_last_parts_of_the_address() -> None:
    body = [
        {
            "display_name": "Karlův most, Malá Strana, Praha 1, Hlavní město Praha, Praha, 118 00, Česko",
            "lat": "50.0865",
            "lon": "14.4114",
            "boundingbox": ["50.0862", "50.0869", "14.4065", "14.4137"],
            "category": "man_made",
        }
    ]
    (hit,) = NominatimGeocoder(client=_client(body)).search("Charles Bridge")
    assert hit.label == "Karlův most"
    assert hit.detail == "Praha, 118 00, Česko"
    assert hit.center.lat == pytest.approx(50.0865)


def test_google_hits_split_the_formatted_address() -> None:
    body = {
        "status": "OK",
        "results": [
            {
                "formatted_address": "Prague, Czechia",
                "geometry": {
                    "location": {"lat": 50.0755, "lng": 14.4378},
                    "viewport": {
                        "southwest": {"lat": 49.94, "lng": 14.22},
                        "northeast": {"lat": 50.18, "lng": 14.71},
                    },
                },
                "types": ["locality", "political"],
            }
        ],
    }
    (hit,) = GoogleGeocoder("key", client=_client(body)).search("Prague")
    assert (hit.label, hit.detail, hit.is_landmark) == ("Prague", "Czechia", False)
    assert hit.radius_m > 5_000


def test_google_finding_nothing_is_not_an_error() -> None:
    assert GoogleGeocoder("key", client=_client({"status": "ZERO_RESULTS", "results": []})).search("xq") == []


def test_an_openstreetmap_street_is_a_wide_area_not_a_point() -> None:
    # OpenStreetMap splits a street into short pieces and returns one of them; the street itself
    # may run for kilometres, so the hit says where to look roughly, not where the camera was.
    body = [
        {
            "display_name": "Horodotska Street, Lviv, Lviv Urban Hromada, Lviv Oblast, Ukraine",
            "lat": "49.8248864",
            "lon": "23.9368202",
            "boundingbox": ["49.8246", "49.8252", "23.9360", "23.9376"],
            "category": "highway",
            "type": "primary",
            "place_rank": 26,
        }
    ]
    (hit,) = NominatimGeocoder(client=_client(body)).search("Horodotska Street, Lviv")
    assert not hit.is_landmark
    assert hit.radius_m >= 2_000


def test_an_openstreetmap_square_stays_a_point() -> None:
    body = [
        {
            "display_name": "Kropyvnytskoho Square, Lviv, Ukraine",
            "lat": "49.8369",
            "lon": "24.0049",
            "boundingbox": ["49.8362", "49.8376", "24.0036", "24.0062"],
            "category": "place",
            "type": "square",
            "place_rank": 26,
        }
    ]
    (hit,) = NominatimGeocoder(client=_client(body)).search("Kropyvnytskoho Square, Lviv")
    assert hit.radius_m < 200


def _ion_feature(label: str, west: float, south: float, east: float, north: float) -> dict[str, Any]:
    return {"properties": {"label": label}, "bbox": [west, south, east, north]}


def test_cesium_ion_finds_a_landmark_under_a_loose_spelling_and_frames_it_in_its_box() -> None:
    # What ion's Google geocoder answered for "Church of Sts. Olha and Elizabeth, Lviv, Ukraine":
    # the church's address, framed in a box a few hundred metres across. Its hits carry no
    # coordinates or place types of their own, only that box.
    body = {
        "features": [
            _ion_feature(
                "Kropyvnyts'koho Square, 1, L'viv, L'vivs'ka oblast, Ukraine, 79000",
                24.0037291,
                49.8357281,
                24.0064270,
                49.8384261,
            ),
        ]
    }
    (hit,) = IonGeocoder("token", client=_client(body)).search("Church of Sts. Olha and Elizabeth, Lviv")
    assert hit.label == "Kropyvnyts'koho Square"
    assert hit.detail == "L'vivs'ka oblast, Ukraine, 79000"
    assert (hit.center.lat, hit.center.lon) == pytest.approx((49.8370771, 24.0050781))
    assert hit.is_landmark
    assert hit.radius_m < 200


def test_cesium_ion_frames_a_street_in_a_box_as_long_as_the_street() -> None:
    body = {"features": [_ion_feature("Horodotska St, L'viv, Ukraine, 79000", 23.9441, 49.8302, 24.0098, 49.8414)]}
    (hit,) = IonGeocoder("token", client=_client(body)).search("Horodotska Street, Lviv")
    assert not hit.is_landmark
    assert hit.radius_m > 2_000


def test_cesium_ion_sends_the_token_and_asks_for_google() -> None:
    seen: list[httpx.Request] = []

    def answer(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"features": []})

    IonGeocoder("secret-token", client=httpx.Client(transport=httpx.MockTransport(answer))).search("Lviv")
    (request,) = seen
    assert request.headers["Authorization"] == "Bearer secret-token"
    assert request.url.params["text"] == "Lviv"
    assert request.url.params["geocoder"] == "google"


@pytest.mark.parametrize("status", [401, 403, 429, 500])
def test_cesium_ion_refusing_is_an_error_the_fallback_can_skip(status: int) -> None:
    with pytest.raises(GeocodingError):
        IonGeocoder("token", client=_client({"message": "no"}, status)).search("Lviv")


class _Answers:
    def __init__(self, *places: Place, fails: bool = False) -> None:
        self.places, self.fails, self.asked = list(places), fails, 0

    def search(self, query: str, near: Geodetic | None = None, limit: int = 3) -> list[Place]:
        self.asked += 1
        if self.fails:
            raise GeocodingError("refused")
        return self.places[:limit]


_CHURCH = Place("Church of St. Olha and Elizabeth", Geodetic(49.8369, 24.0047), 60.0, True)


def test_the_fallback_asks_the_next_geocoder_when_one_refuses_or_finds_nothing() -> None:
    refuses, finds_nothing, finds = _Answers(fails=True), _Answers(), _Answers(_CHURCH)
    assert FallbackGeocoder(refuses, finds_nothing, finds).search("Church of Sts. Olha and Elizabeth") == [_CHURCH]
    assert (refuses.asked, finds_nothing.asked, finds.asked) == (1, 1, 1)


def test_the_fallback_stops_at_the_first_geocoder_that_finds_something() -> None:
    first, second = _Answers(_CHURCH), _Answers(_CHURCH)
    assert FallbackGeocoder(first, second).search("Lviv") == [_CHURCH]
    assert second.asked == 0


def test_the_fallback_finding_nothing_anywhere_is_an_answer_but_failing_everywhere_is_an_error() -> None:
    assert FallbackGeocoder(_Answers(fails=True), _Answers()).search("xq") == []
    with pytest.raises(AppError):
        FallbackGeocoder(_Answers(fails=True), _Answers(fails=True)).search("xq")
