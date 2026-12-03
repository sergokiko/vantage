"""Step 2 of the cascade: which neighbourhood is this?

Clues are fused in order of trust:
  1. the user's own hint (geocoded),
  2. text that travels with the media (video title/description/tags),
  3. a vision model naming the place and landmarks; only landmarks that geocode
     count as precise anchors, coordinates the model states itself are weak.
The cascade proceeds automatically only with a landmark-level anchor that does not
contradict other clues; otherwise it asks the user with the candidates found here.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

import numpy as np
from numpy.typing import NDArray

from locator.app.coarse.port.geo_guesser import GeoGuess, GeoGuesser
from locator.app.coarse.port.geocoder import Geocoder, Place
from locator.core.errors import AppError
from locator.core.progress import NullProgress, Progress
from locator.domain.geo.frames import Geodetic, haversine_m
from locator.domain.localization.region import Region, RegionSource
from locator.domain.localization.view_hints import ViewHints

LANDMARK_RADIUS_M = 350.0
MAX_LANDMARKS_PER_PLACE = 5  # the model lists the one it is aimed at first; OpenStreetMap allows 1 request/s
AGREEING_M = 600.0  # landmarks this close frame one view; a lone one may be a mountain kilometres behind
MIN_AUTO_CONFIDENCE = 0.55
TRY_FIRST_MIN_CONFIDENCE = 0.3  # an unsure landmark this likely is worth one matching attempt before asking
AGREEMENT_SLACK_M = 3_000.0


@dataclass(frozen=True, slots=True)
class RegionEstimate:
    region: Region | None  # set when confident enough to search automatically
    candidates: tuple[Region, ...]
    view: ViewHints = field(default_factory=ViewHints)  # where the model thinks the camera stood
    evidence: dict[str, Any] = field(default_factory=dict)


class EstimateRegionService:
    def __init__(self, geocoder: Geocoder | None, guesser: GeoGuesser | None) -> None:
        self._geocoder = geocoder
        self._guesser = guesser

    def execute(
        self,
        images: Sequence[NDArray[np.uint8]],
        *,
        hint: str | None = None,
        text_clues: Sequence[str] = (),
        allow_ai: bool = True,
        progress: Progress | None = None,
    ) -> RegionEstimate:
        report = progress or NullProgress()
        evidence: dict[str, Any] = {}

        hint_regions = self._geocode(hint, RegionSource.TEXT_CLUE, 1.0) if hint else []
        if hint_regions:
            best = hint_regions[0]
            report(f"your hint points to {best.label}", evidence={"hint": hint, "match": best.label})
            if best.is_precise:
                return RegionEstimate(best, tuple(hint_regions), evidence={"hint": best.label})

        guess: GeoGuess | None = None
        if allow_ai and self._guesser is not None and images:
            report("asking the vision model which place this is")
            try:
                guess = self._guesser.guess(images, [*([hint] if hint else []), *text_clues])
            except AppError as exc:
                report(f"vision model unavailable: {exc.message}")
            if guess is not None:
                evidence["model"] = [
                    {
                        "name": p.name,
                        "city": p.city,
                        "confidence": round(p.confidence, 2),
                        "landmarks": list(p.landmarks[:MAX_LANDMARKS_PER_PLACE]),
                    }
                    for p in guess.places
                ]
                if guess.visible_text:
                    evidence["visible_text"] = list(guess.visible_text[:8])
                report("vision model answered", evidence=evidence)

        landmark_regions: list[Region] = []
        coarse_regions: list[Region] = list(hint_regions)
        agreed: set[Region] = set()
        if guess is not None:
            for place in guess.places:
                near = self._near(place.lat, place.lon, coarse_regions)
                found_here: list[Region] = []
                for name in (place.landmarks or (place.name,))[:MAX_LANDMARKS_PER_PLACE]:
                    for variant in name_variants(name):
                        query = ", ".join(x for x in (variant, place.city, place.country) if x)
                        found = self._geocode(query, RegionSource.LANDMARK, place.confidence, near=near, limit=1)
                        for r in found:
                            (found_here if r.is_precise else coarse_regions).append(r)
                        if found:
                            break
                landmark_regions.extend(found_here)
                own = Geodetic(place.lat, place.lon) if place.lat is not None and place.lon is not None else None
                agreed.update(_agreeing(found_here, own))
                if place.city:
                    city_q = ", ".join(x for x in (place.city, place.country) if x)
                    coarse_regions.extend(
                        self._geocode(city_q, RegionSource.MODEL_GUESS, place.confidence * 0.8, limit=1)
                    )
                if place.lat is not None and place.lon is not None:
                    coarse_regions.append(
                        Region(
                            Geodetic(place.lat, place.lon),
                            2_500.0,
                            f"model estimate: {place.name}",
                            RegionSource.MODEL_GUESS,
                            min(0.5, place.confidence),
                        )
                    )

        text_regions = [r for c in text_clues for r in self._geocode(c, RegionSource.TEXT_CLUE, 0.7, limit=1)]
        coarse_regions.extend(text_regions)
        constraints = [*hint_regions, *text_regions]

        # Most likely place first; within it, the model's order, except that a landmark nothing else
        # agrees with yields to ones that do. Python's sort keeps the model's order among equals.
        landmark_regions.sort(key=lambda r: (r.confidence, r in agreed), reverse=True)
        for r in landmark_regions:
            agrees = all(haversine_m(r.center, c.center) <= c.radius_m + AGREEMENT_SLACK_M for c in constraints)
            if agrees and r.confidence >= MIN_AUTO_CONFIDENCE:
                report(f"anchored on {r.label}", evidence={"anchor": r.label, "confidence": round(r.confidence, 2)})
                return RegionEstimate(
                    r, _dedupe([*landmark_regions, *coarse_regions]), _view(guess, landmark_regions, r), evidence
                )
        candidates = _dedupe([*landmark_regions, *coarse_regions])
        report(self._unsure_why(guess, images, allow_ai), evidence={"candidates": [c.label for c in candidates[:4]]})
        return RegionEstimate(None, candidates[:4], _view(guess, landmark_regions), evidence)

    # ------------------------------------------------------------------
    def _unsure_why(self, guess: GeoGuess | None, images: Sequence[NDArray[np.uint8]], allow_ai: bool) -> str:
        """Says whether the model was unsure or never looked, so "not sure" is not mistaken for a verdict."""
        if guess is not None or not images:
            return "not sure where this is"
        if self._guesser is None:
            return "not sure where this is: AI place recognition is not set up on this server"
        if not allow_ai:
            return "not sure where this is: AI place recognition was turned off for this file"
        return "not sure where this is: the vision model did not answer"

    def _geocode(
        self,
        query: str | None,
        source: RegionSource,
        confidence: float,
        *,
        near: Geodetic | None = None,
        limit: int = 3,
    ) -> list[Region]:
        if not query or self._geocoder is None:
            return []
        try:
            places = self._geocoder.search(query, near=near, limit=limit)
        except AppError:
            return []
        return [_region(p, source, confidence) for p in places]

    @staticmethod
    def _near(lat: float | None, lon: float | None, regions: list[Region]) -> Geodetic | None:
        if lat is not None and lon is not None:
            return Geodetic(lat, lon)
        return regions[0].center if regions else None


def _agreeing(landmarks: Sequence[Region], own: Geodetic | None) -> set[Region]:
    """The landmarks with another one, or the model's own coordinates, within ``AGREEING_M``.

    A drone photo frames a few hundred metres around its subject; the model also names what it sees
    far behind (a mountain, a harbour). The same place found under two names agrees with nothing.
    """
    points = list(dict.fromkeys(r.center for r in landmarks))
    out: set[Region] = set()
    for r in landmarks:
        others = [p for p in points if p != r.center]
        if own is not None:
            others.append(own)
        if any(haversine_m(r.center, p) <= AGREEING_M for p in others):
            out.add(r)
    return out


def _view(guess: GeoGuess | None, landmarks: Sequence[Region], subject: Region | None = None) -> ViewHints:
    """The model's camera hints plus every landmark it named that geocoded, the subject first."""
    if guess is None:
        return ViewHints()
    seen = [subject, *(r for r in landmarks if r is not subject)] if subject is not None else list(landmarks)
    h = guess.hints
    return ViewHints(
        h.heading_deg, h.altitude_m, h.distance_to_subject_m, tuple(r.center for r in seen), hfov_deg=h.hfov_deg
    )


_PARENTHESES = re.compile(r"\(([^)]*)\)")


def name_variants(name: str) -> list[str]:
    """Spellings to geocode, best first. The model writes "Karlův most (Charles Bridge)"; geocoders
    find "Karlův most" or "Charles Bridge" but not the two together (checked on OpenStreetMap)."""
    local = " ".join(_PARENTHESES.sub(" ", name).split())
    inner = [" ".join(m.split()) for m in _PARENTHESES.findall(name)]
    return list(dict.fromkeys(v for v in (local, *inner) if v)) or [name]


def likeliest_landmark(candidates: Sequence[Region]) -> Region | None:
    """The suggestion worth trying by matching before asking: a precise landmark, not a city."""
    return next(
        (
            c
            for c in candidates
            if c.source is RegionSource.LANDMARK and c.is_precise and c.confidence >= TRY_FIRST_MIN_CONFIDENCE
        ),
        None,
    )


def _region(place: Place, source: RegionSource, confidence: float) -> Region:
    radius = max(LANDMARK_RADIUS_M, place.radius_m) if place.is_landmark else max(600.0, place.radius_m)
    return Region(place.center, radius, place.label, source, max(0.0, min(1.0, confidence)))


def _dedupe(regions: list[Region]) -> tuple[Region, ...]:
    out: list[Region] = []
    for r in regions:
        if any(haversine_m(r.center, o.center) < 150.0 for o in out):
            continue
        out.append(r)
    return tuple(out)
