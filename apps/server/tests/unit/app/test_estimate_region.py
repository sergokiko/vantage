import numpy as np

from locator.app.coarse.estimate_region_service import EstimateRegionService, name_variants
from locator.app.coarse.port.geo_guesser import CameraHints, GeoGuess, PlaceGuess
from locator.app.coarse.port.geocoder import Place
from locator.core.errors import AppError
from locator.domain.geo.frames import Geodetic
from locator.domain.localization.region import RegionSource
from tests.fakes import FakeGeocoder, FakeGeoGuesser

IMG = [np.zeros((10, 10, 3), dtype=np.uint8)]
CASTLE = Place("Prague Castle", Geodetic(50.0909, 14.4005), 250.0, is_landmark=True)
PRAGUE = Place("Prague", Geodetic(50.0755, 14.4378), 9000.0, is_landmark=False)
BUDAPEST = Place("Budapest", Geodetic(47.4979, 19.0402), 9000.0, is_landmark=False)
PARLIAMENT = Place("Hungarian Parliament", Geodetic(47.5071, 19.0456), 150.0, is_landmark=True)


def _guess(*places: PlaceGuess) -> GeoGuess:
    return GeoGuess(places=places, visible_text=("Hradčany",))


def test_precise_hint_needs_no_model() -> None:
    guesser = FakeGeoGuesser(_guess())
    result = EstimateRegionService(FakeGeocoder({"castle": [CASTLE]}), guesser).execute(IMG, hint="Prague Castle")
    assert result.region is not None
    assert result.region.label == "Prague Castle"
    assert guesser.calls == []


def test_confident_landmark_that_agrees_with_the_hint_city_is_used() -> None:
    guesser = FakeGeoGuesser(
        _guess(PlaceGuess("Prague Castle", "Prague", "Czechia", ("Prague Castle",), 50.09, 14.40, 0.9))
    )
    geocoder = FakeGeocoder({"castle": [CASTLE], "prague": [PRAGUE]})
    result = EstimateRegionService(geocoder, guesser).execute(IMG, hint="Prague")
    assert result.region is not None
    assert result.region.source is RegionSource.LANDMARK
    assert result.region.is_precise
    assert guesser.calls[0][1] == ("Prague",)


def test_landmark_contradicting_the_hint_is_not_trusted() -> None:
    guesser = FakeGeoGuesser(
        _guess(PlaceGuess("Parliament", "Budapest", "Hungary", ("Hungarian Parliament",), None, None, 0.9))
    )
    geocoder = FakeGeocoder({"parliament": [PARLIAMENT], "prague": [PRAGUE], "budapest": [BUDAPEST]})
    result = EstimateRegionService(geocoder, guesser).execute(IMG, hint="Prague")
    assert result.region is None
    labels = [c.label for c in result.candidates]
    assert "Hungarian Parliament" in labels
    assert "Prague" in labels


def test_unsure_model_leads_to_a_question_with_candidates() -> None:
    guesser = FakeGeoGuesser(_guess(PlaceGuess("old town", "Prague", "Czechia", ("Prague Castle",), 50.09, 14.40, 0.3)))
    geocoder = FakeGeocoder({"castle": [CASTLE], "prague": [PRAGUE]})
    result = EstimateRegionService(geocoder, guesser).execute(IMG)
    assert result.region is None
    assert result.candidates[0].label == "Prague Castle"


def test_model_coordinates_alone_are_weak_evidence() -> None:
    guesser = FakeGeoGuesser(_guess(PlaceGuess("somewhere", None, None, (), 50.0, 14.0, 0.95)))
    result = EstimateRegionService(FakeGeocoder(), guesser).execute(IMG)
    assert result.region is None
    assert result.candidates[0].source is RegionSource.MODEL_GUESS
    assert not result.candidates[0].is_precise


def test_ai_can_be_switched_off_and_failures_degrade_gracefully() -> None:
    guesser = FakeGeoGuesser(_guess())
    assert EstimateRegionService(FakeGeocoder(), guesser).execute(IMG, allow_ai=False).candidates == ()
    assert guesser.calls == []
    broken = FakeGeoGuesser(AppError("down", code="geoguess_failed"))
    assert EstimateRegionService(FakeGeocoder(), broken).execute(IMG).region is None


def test_a_question_says_whether_the_model_was_unsure_or_never_looked() -> None:
    def last_message(service: EstimateRegionService, **kw: bool) -> str:
        said: list[str] = []
        service.execute(IMG, progress=lambda message, **_: said.append(message), **kw)
        return said[-1]

    assert last_message(EstimateRegionService(FakeGeocoder(), None)).endswith("not set up on this server")
    guesser = FakeGeoGuesser(_guess())
    assert last_message(EstimateRegionService(FakeGeocoder(), guesser), allow_ai=False).endswith(
        "turned off for this file"
    )
    broken = FakeGeoGuesser(AppError("down", code="geoguess_failed"))
    assert last_message(EstimateRegionService(FakeGeocoder(), broken)).endswith("the vision model did not answer")
    assert last_message(EstimateRegionService(FakeGeocoder(), guesser)) == "not sure where this is"


def test_the_models_view_of_the_camera_travels_with_the_anchor() -> None:
    vitus = Place("St. Vitus Cathedral", Geodetic(50.0908, 14.4004), 120.0, is_landmark=True)
    guess = GeoGuess(
        places=(PlaceGuess("castle", "Prague", "Czechia", ("St. Vitus Cathedral", "Prague Castle"), None, None, 0.9),),
        hints=CameraHints(altitude_m=80.0, distance_to_subject_m=300.0, heading_deg=270.0),
    )
    geocoder = FakeGeocoder({"vitus": [vitus], "castle": [CASTLE]})
    result = EstimateRegionService(geocoder, FakeGeoGuesser(guess)).execute(IMG)
    assert result.region is not None
    view = result.view
    assert (view.heading_deg, view.altitude_m, view.distance_m) == (270.0, 80.0, 300.0)
    assert view.landmarks[0] == result.region.center  # the subject first
    assert set(view.landmarks) == {vitus.center, CASTLE.center}


def test_video_title_clues_are_geocoded() -> None:
    geocoder = FakeGeocoder({"castle": [CASTLE]})
    result = EstimateRegionService(geocoder, None).execute(IMG, text_clues=("Drone over Prague Castle 4K",))
    assert any(c.label == "Prague Castle" for c in result.candidates)


def test_bilingual_landmark_names_are_geocoded_one_spelling_at_a_time() -> None:
    assert name_variants("Zielona Brama (Green Gate)") == ["Zielona Brama", "Green Gate"]
    assert name_variants("Lombard Street") == ["Lombard Street"]
    guesser = FakeGeoGuesser(
        _guess(PlaceGuess("Main Town", "Gdańsk", "Poland", ("Zielona Brama (Green Gate)",), None, None, 0.8))
    )
    gate = Place("Zielona Brama", Geodetic(54.3485, 18.6560), 40.0, is_landmark=True)
    geocoder = FakeGeocoder({"zielona brama, gdańsk": [gate]})
    result = EstimateRegionService(geocoder, guesser).execute(IMG)
    assert result.region is not None
    assert result.region.label == "Zielona Brama"
    assert geocoder.queries[0] == "Zielona Brama, Gdańsk, Poland"  # never the combined form


# Seen on a real drone photo over Central, Hong Kong, looking west: the model named the mountain
# and the harbour behind the city as well as the towers in front of the camera. The mountain was
# geocoded first and became the anchor, 1.3 km from the camera; no viewpoint around it matched.
PEAK = Place("Victoria Peak", Geodetic(22.27588, 114.14553), 204.0, is_landmark=True)
ENTERTAINMENT = Place("30 Queen's Road Central", Geodetic(22.28141, 114.15655), 204.0, is_landmark=True)
CENTRIUM = Place("60 Wyndham St", Geodetic(22.28062, 114.15453), 204.0, is_landmark=True)
HARBOUR = Place("Admiralty", Geodetic(22.29388, 114.17292), 204.0, is_landmark=True)
CENTRAL = FakeGeocoder({"peak": [PEAK], "entertainment": [ENTERTAINMENT], "centrium": [CENTRIUM], "harbour": [HARBOUR]})


def _central(*landmarks: str, lat: float | None = None, lon: float | None = None) -> FakeGeoGuesser:
    return FakeGeoGuesser(_guess(PlaceGuess("Central skyline", "Hong Kong", "China", landmarks, lat, lon, 0.8)))


def test_landmarks_that_agree_anchor_the_search_over_a_lone_one_listed_first() -> None:
    guesser = _central("Victoria Peak (太平山)", "Entertainment Building", "The Centrium")
    result = EstimateRegionService(CENTRAL, guesser).execute(IMG)
    assert result.region is not None
    assert result.region.label == ENTERTAINMENT.label  # the first of the two that agree
    assert result.view.landmarks[0] == ENTERTAINMENT.center


def test_the_models_own_coordinates_side_with_one_of_two_lone_landmarks() -> None:
    guesser = _central("Victoria Peak", "Entertainment Building", lat=22.281, lon=114.154)
    result = EstimateRegionService(CENTRAL, guesser).execute(IMG)
    assert result.region is not None
    assert result.region.label == ENTERTAINMENT.label


def test_with_nothing_to_tell_lone_landmarks_apart_the_models_order_stands() -> None:
    result = EstimateRegionService(CENTRAL, _central("Victoria Peak", "Entertainment Building")).execute(IMG)
    assert result.region is not None
    assert result.region.label == PEAK.label


def test_landmarks_listed_after_the_third_are_geocoded_too() -> None:
    guesser = _central("Victoria Peak", "Victoria Harbour", "Mid-Levels", "Entertainment Building", "The Centrium")
    result = EstimateRegionService(CENTRAL, guesser).execute(IMG)
    assert result.region is not None
    assert result.region.label == ENTERTAINMENT.label


def test_the_first_landmark_keeps_the_anchor_while_anything_agrees_with_it() -> None:
    # Charles Bridge geocodes to one end; the towers at either end agree with it and with each other.
    # The model put the bridge first, and one neighbour is enough to keep it there.
    bridge = Place("Karlův most", Geodetic(50.0865, 14.4114), 300.0, is_landmark=True)
    old_town_tower = Place("Staroměstská mostecká věž", Geodetic(50.0862, 14.4136), 30.0, is_landmark=True)
    museum = Place("Smetana Museum", Geodetic(50.0849, 14.4128), 40.0, is_landmark=True)
    geocoder = FakeGeocoder({"most": [bridge], "tower": [old_town_tower], "museum": [museum]})
    guesser = FakeGeoGuesser(
        _guess(PlaceGuess("Charles Bridge", "Prague", "Czechia", ("Karlův most", "Tower", "Museum"), None, None, 0.9))
    )
    result = EstimateRegionService(geocoder, guesser).execute(IMG)
    assert result.region is not None
    assert result.region.label == "Karlův most"


def test_the_same_place_found_twice_does_not_agree_with_itself() -> None:
    guesser = _central("Victoria Peak", "Victoria Peak (Peak Tower)", "Entertainment Building", "The Centrium")
    result = EstimateRegionService(CENTRAL, guesser).execute(IMG)
    assert result.region is not None
    assert result.region.label == ENTERTAINMENT.label
