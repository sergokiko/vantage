"""Searching for a place by name, for the person asked to drop a pin."""

from __future__ import annotations

import pytest

from locator.app.coarse.port.geocoder import Place
from locator.app.coarse.search_places_service import SearchPlacesService
from locator.core.errors import InvalidInputError
from locator.domain.geo.frames import Geodetic
from tests.fakes import FakeGeocoder

PRAGUE = Place("Prague", Geodetic(50.0755, 14.4378), 9000.0, is_landmark=False, detail="Czechia")


def test_finds_places_by_name() -> None:
    geocoder = FakeGeocoder({"prague": [PRAGUE]})
    assert SearchPlacesService(geocoder).execute("  Prague \n") == [PRAGUE]
    assert geocoder.queries == ["Prague"]


def test_a_query_too_short_to_mean_anything_is_refused() -> None:
    with pytest.raises(InvalidInputError):
        SearchPlacesService(FakeGeocoder()).execute(" P ")


def test_without_a_geocoder_there_is_nothing_to_search() -> None:
    service = SearchPlacesService(None)
    assert not service.available
    assert service.execute("Prague") == []


def test_pieces_of_one_place_are_one_hit() -> None:
    pieces = [
        Place("Karlův most", Geodetic(50.08663, 14.41015), 254.0, is_landmark=True, detail="Praha"),
        Place("Karlův most", Geodetic(50.08649, 14.41137), 158.0, is_landmark=False, detail="Praha"),
        Place("Karlův most", Geodetic(49.19, 16.61), 80.0, is_landmark=False, detail="Brno"),  # another bridge
    ]
    hits = SearchPlacesService(FakeGeocoder({"karl": pieces})).execute("Karlův most")
    assert [h.detail for h in hits] == ["Praha", "Brno"]
