"""Step 3 of the cascade: exact pose by render-and-match against the 3D reference.

Two entry points, one per situation:

* ``anchor``: no pose to start from (a region only). Candidate views on rings around the region,
  and where they do not convince, a wider sweep.
* ``refine``: a pose to start from (GPS metadata, the previous video frame). Small
  perturbations around it.

Both then do the same:

1. Match each candidate render against the photo; verify geometrically with PnP; keep the best.
2. Solve PnP on the best correspondences (focal length too, unless known).
3. Re-render from the estimate at a higher resolution, re-match, re-solve (a few rounds).
4. Grade the result; if it is not convincing, hand back the best partial matches so the
   user can confirm a few point pairs instead of clicking them from scratch.
"""

from __future__ import annotations

import itertools
import math
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from typing import Any

import cv2
import numpy as np
from numpy.typing import NDArray

from locator.app.fine.candidate_views import (
    CandidateView,
    HintGrid,
    SearchGrid,
    SweepGrid,
    hinted_candidates,
    perturbations,
    ring_candidates,
    sweep_candidates,
)
from locator.app.fine.port.feature_matcher import FeatureMatcher, Matches
from locator.app.fine.port.reference_scene import ReferenceScene, RenderedView, SceneView
from locator.app.fine.pose_solver import PnpSolution, solve_pnp
from locator.app.fine.relief import is_flat, relief_m
from locator.core.cancellation import CancelToken
from locator.core.progress import NullProgress, Progress
from locator.domain.camera.intrinsics import Intrinsics
from locator.domain.camera.pose import CameraPose
from locator.domain.geo.frames import Geodetic, haversine_m
from locator.domain.localization.confidence import ConfidencePolicy
from locator.domain.localization.region import Region
from locator.domain.localization.result import AltitudeReport, PoseEstimate, PoseQuality, Provenance
from locator.domain.localization.view_hints import ViewHints


@dataclass(frozen=True, slots=True)
class FineSettings:
    search_width: int = 640
    refine_width: int = 1024
    grid: SearchGrid = field(default_factory=SearchGrid)
    hint_grid: HintGrid = field(default_factory=HintGrid)
    min_verified_inliers: int = 15
    early_stop_inliers: int = 60  # PnP-verified at search resolution; refinement does the rest
    # A promising candidate is confirmed by re-rendering from its solved pose; a wrong pose
    # (e.g. fooled by repetitive facades) loses its matches, a right one gains them.
    confirm_from_inliers: int = 30
    confirm_max_error_px: float = 2.0  # median reprojection after re-rendering, search-resolution pixels
    # ...or this loose, when re-rendering gave at least twice the early-stop count: a wrong pose loses
    # its matches, it does not double them. A sunset skyline through a long lens fits at 3-4 px.
    confirm_loose_error_px: float = 4.0
    max_candidates: int = 160  # ring cameras; the few placed from the model's hints come on top
    refine_rounds: int = 3
    min_refine_inliers: int = 25
    ransac_px: float = 6.0
    scene_margin_m: float = 900.0
    # When nothing convincing is found: a second, wider search before the user is asked for points.
    wide_search: bool = True
    sweep: SweepGrid = field(default_factory=SweepGrid)


@dataclass(frozen=True, slots=True)
class _Search:
    """What every search attempt for one photo shares."""

    image: NDArray[np.uint8]
    region: Region
    k_prior: Intrinsics
    focal_known: bool
    provenance: Provenance  # what an accepted pose is labelled
    view: SceneView
    report: Progress
    token: CancelToken
    reach: float
    flat: bool


@dataclass(frozen=True, slots=True)
class Correspondences:
    """2D (query, full-resolution pixels) ↔ 3D (ECEF) pairs from one render."""

    query_px: NDArray[np.float64]
    world_ecef: NDArray[np.float64]
    scores: NDArray[np.float64]

    def __len__(self) -> int:
        return len(self.query_px)

    @staticmethod
    def concat(parts: list[Correspondences]) -> Correspondences:
        if not parts:
            return Correspondences(np.zeros((0, 2)), np.zeros((0, 3)), np.zeros(0))
        return Correspondences(
            np.vstack([p.query_px for p in parts]),
            np.vstack([p.world_ecef for p in parts]),
            np.concatenate([p.scores for p in parts]),
        )


@dataclass(frozen=True, slots=True)
class FineOutcome:
    estimate: PoseEstimate | None
    accepted: bool
    quality: PoseQuality | None
    candidates_tried: int
    best_correspondences: Correspondences | None
    debug_images: dict[str, NDArray[np.uint8]] = field(default_factory=dict)
    attributions: tuple[str, ...] = ()
    notes: tuple[str, ...] = ()
    flat_reference: bool = False  # the 3D map shows buildings only in an aerial photo on the ground


MAX_SCENE_RADIUS_M = 6_000.0


def scene_radius(region: Region, hints: ViewHints | None, margin_m: float) -> float:
    """How far around the anchor the 3D reference is loaded, and a camera may stand.

    A drone a few hundred metres from its subject is well inside the anchor's area plus a margin.
    A zoomed-in skyline shot is taken from kilometres away, and the model's distance is rough
    (London: it said 1.3 km, the camera was 2.0 km away), so twice that distance is allowed.
    """
    radius = region.radius_m + margin_m
    if hints is not None and hints.distance_m:
        radius = max(radius, min(MAX_SCENE_RADIUS_M, 2.0 * hints.distance_m + 300.0))
    return radius


MAX_ROLL_DEG = 35.0
# Below this pitch the camera looks almost straight down, where heading and roll turn about the same
# axis: a correct solve a fraction of a degree off nadir carries its heading in the "roll".
ROLL_CHECK_BELOW_PITCH_DEG = -80.0


def implausibility(pose: CameraPose, k: Intrinsics, view: SceneView, region: Region, max_reach_m: float) -> str | None:
    """Why a solved pose cannot be a real drone/rooftop camera, or None if it could be."""
    hpr = pose.hpr()
    if hpr.pitch > ROLL_CHECK_BELOW_PITCH_DEG and abs(hpr.roll) > MAX_ROLL_DEG:
        return f"camera rolled {hpr.roll:.0f} degrees"
    if not -90.5 <= hpr.pitch <= 20.0:
        return f"camera pitched {hpr.pitch:.0f} degrees"
    if not 10.0 <= k.hfov_deg <= 130.0:
        return f"implausible field of view ({k.hfov_deg:.0f} degrees)"
    g = pose.geodetic
    if haversine_m(g, region.center) > max_reach_m:
        return "camera far outside the search area"
    ground = view.ground_height(g.lat, g.lon)
    if ground is not None and g.height < ground + 1.0:
        return "camera below the 3D surface"
    return None


def resize_to_width(img: NDArray[np.uint8], width: int) -> NDArray[np.uint8]:
    h, w = img.shape[:2]
    if w == width:
        return img
    height = max(1, round(h * width / w))
    interp = cv2.INTER_AREA if width < w else cv2.INTER_LINEAR
    return np.asarray(cv2.resize(img, (width, height), interpolation=interp), dtype=np.uint8)


class LocalizeImageService:
    def __init__(
        self,
        scene: ReferenceScene,
        matcher: FeatureMatcher,
        confidence: ConfidencePolicy,
        *,
        dense_matcher: FeatureMatcher | None = None,
        settings: FineSettings | None = None,
    ) -> None:
        self._scene = scene
        self._matcher = matcher
        self._dense = dense_matcher
        self._confidence = confidence
        self._s = settings or FineSettings()

    # ------------------------------------------------------------------ public
    def anchor(
        self,
        image: NDArray[np.uint8],
        region: Region,
        intrinsics_prior: Intrinsics,
        *,
        focal_known: bool = False,
        hints: ViewHints | None = None,
        wide: bool = True,
        progress: Progress | None = None,
        cancel: CancelToken | None = None,
        view: SceneView | None = None,
    ) -> FineOutcome:
        """The camera with no pose to start from: candidate views around ``region``, then (``wide``,
        and the settings allow it) a wider sweep if none of them convinces."""
        report = progress or NullProgress()
        token = cancel or CancelToken()
        with self._scene_view(region, hints, view, report) as (scene_view, reach):
            return self._search(
                image, region, intrinsics_prior, focal_known, hints, wide, scene_view, report, token, reach
            )

    def refine(
        self,
        image: NDArray[np.uint8],
        prior: CameraPose,
        region: Region,
        intrinsics_prior: Intrinsics,
        *,
        focal_known: bool = False,
        provenance: Provenance = Provenance.GPS_VISUAL_REFINED,
        progress: Progress | None = None,
        cancel: CancelToken | None = None,
        view: SceneView | None = None,
    ) -> FineOutcome:
        """A known pose (GPS metadata, the previous video frame) corrected by matching: small
        perturbations around ``prior``; ``region`` bounds where the camera may end up."""
        report = progress or NullProgress()
        token = cancel or CancelToken()
        with self._scene_view(region, None, view, report) as (scene_view, reach):
            candidates = list(perturbations(prior, scene_view.frame))
            report(f"searching {len(candidates)} candidate viewpoints", evidence={"candidates": len(candidates)})
            search = _Search(
                image, region, intrinsics_prior, focal_known, provenance, scene_view, report, token, reach, False
            )
            return self._attempt(candidates, search)

    @contextmanager
    def _scene_view(
        self, region: Region, hints: ViewHints | None, view: SceneView | None, report: Progress
    ) -> Iterator[tuple[SceneView, float]]:
        """The 3D reference to search in (the caller's, or loaded here) and how far a camera may stand."""
        reach = scene_radius(region, hints, self._s.scene_margin_m)
        if view is not None:
            yield view, reach
            return
        report("loading the 3D reference around the search area", evidence={"radius_m": round(reach)})
        own = self._scene.open(region.center, reach, report)
        try:
            yield own, reach
        finally:
            own.close()

    # ------------------------------------------------------------------ search
    def _search(
        self,
        image: NDArray[np.uint8],
        region: Region,
        k_prior: Intrinsics,
        focal_known: bool,
        hints: ViewHints | None,
        wide: bool,
        view: SceneView,
        report: Progress,
        token: CancelToken,
        reach: float,
    ) -> FineOutcome:
        frame = view.frame
        ground = view.ground_height(region.center.lat, region.center.lon)
        ground_z = ground if ground is not None else region.center.height
        target = frame.geodetic_to_local(Geodetic(region.center.lat, region.center.lon, ground_z + 15.0))
        ground_local_z = float(frame.geodetic_to_local(Geodetic(region.center.lat, region.center.lon, ground_z))[2])

        relief = relief_m(view, region.center)
        flat = is_flat(relief)
        if flat:
            assert relief is not None
            report(
                "the 3D map here is flat: buildings are not modelled, only seen in an aerial photo on the"
                f" ground (90% of it lies within {relief:.0f} m of the street). Photos looking steeply down can"
                " still match; a view across a skyline rarely does",
                evidence={"relief_m": round(relief, 1)},
            )
        hinted: list[CandidateView] = []
        if hints is not None:
            hints = with_assumed_lens(hints, focal_known)
            hinted = hinted_candidates(frame, hints, target, ground_local_z, self._s.hint_grid)
            if hinted and is_other_lens(hints.hfov_deg, k_prior.hfov_deg) and not focal_known:
                # The model's lens estimate may be wrong: the same places at the photo's own lens next.
                own = hinted_candidates(frame, replace(hints, hfov_deg=None), target, ground_local_z, self._s.hint_grid)
                hinted = [*hinted, *own]
        heading = hints.heading_deg if hints is not None else None
        ring = ring_candidates(frame, target, ground_local_z, self._s.grid, heading)
        candidates = [*hinted, *itertools.islice(ring, self._s.max_candidates)]
        evidence: dict[str, Any] = {"candidates": len(candidates)}
        if hinted:
            evidence["from_hints"] = len(hinted)
        report(
            f"searching {len(candidates)} candidate viewpoints"
            + (f", the first {len(hinted)} where the vision model's hints put the camera" if hinted else ""),
            evidence=evidence,
        )
        search = _Search(image, region, k_prior, focal_known, Provenance.AUTO_MATCHED, view, report, token, reach, flat)
        first = self._attempt(candidates, search)
        if first.accepted or flat or not (wide and self._s.wide_search):
            # A flat map: 600 more viewpoints around the right spot did not match Lviv's Old Town.
            return first

        sweep = sweep_candidates(frame, target, ground_local_z, hints, self._s.sweep)
        farthest = max((float(np.linalg.norm(c.pose.in_frame(frame)[0][:2] - target[:2])) for c in sweep), default=0.0)
        report(
            f"no convincing match yet; searching wider: {len(sweep)} viewpoints all around the landmark,"
            " nearer and farther, zoomed in and out",
            evidence={"candidates": len(sweep)},
        )
        second = self._attempt(sweep, replace(search, reach=max(reach, farthest + 300.0)))
        tried = first.candidates_tried + second.candidates_tried
        better = second if second.accepted or _inliers(second) > _inliers(first) else first
        return replace(better, candidates_tried=tried, notes=(*better.notes, "searched wider"))

    def _attempt(self, candidates: list[CandidateView], search: _Search) -> FineOutcome:
        """Match the candidates in order (stopping on a strong or confirmed one), solve, refine, grade."""
        image, region, k_prior, focal_known = search.image, search.region, search.k_prior, search.focal_known
        provenance, view, report, token, reach, flat = (
            search.provenance,
            search.view,
            search.report,
            search.token,
            search.reach,
            search.flat,
        )
        frame = view.frame
        full_w = image.shape[1]
        q_search = resize_to_width(image, self._s.search_width)
        k_search = k_prior.scaled_to(q_search.shape[1], q_search.shape[0])

        def k_for(cand: CandidateView) -> Intrinsics:
            """The candidate's own field of view (from the model), unless the photo's lens is known."""
            if cand.hfov_deg is None or focal_known:
                return k_search
            return Intrinsics.from_horizontal_fov(k_search.width, k_search.height, cand.hfov_deg)

        scored: list[tuple[int, CandidateView, Correspondences]] = []
        best_checked = 0
        for i, cand in enumerate(candidates):
            token.raise_if_cancelled()
            k_cand = k_for(cand)
            rendered = view.render(cand.pose, k_cand)
            corr = self._correspondences(self._matcher, q_search, rendered, scale=full_w / q_search.shape[1])
            verified = self._verify(corr, k_cand, frame, scale=full_w / q_search.shape[1])
            scored.append((verified, cand, corr))
            if (i + 1) % 12 == 0 or verified >= self._s.early_stop_inliers:
                best = max(s[0] for s in scored)
                report(
                    f"tried {i + 1}/{len(candidates)} viewpoints, best has {best} verified matches",
                    fraction=(i + 1) / len(candidates),
                )
            if verified >= self._s.early_stop_inliers:
                break
            if verified >= self._s.confirm_from_inliers and verified > best_checked:
                best_checked = verified
                confirmed = self._confirm(corr, q_search, k_cand, k_prior, focal_known, view, full_w, region, reach)
                if confirmed is not None and confirmed[0] >= self._s.early_stop_inliers:
                    report(f"viewpoint confirmed by re-rendering: {confirmed[0]} verified matches")
                    scored.append(confirmed)
                    break
        scored.sort(key=lambda s: s[0], reverse=True)
        top = scored[:3]

        notes: list[str] = []
        if (not top or top[0][0] < self._s.min_verified_inliers) and self._dense is not None:
            report("sparse matching was weak; trying dense matching on the best viewpoints")
            dense_scored = []
            for _, cand, _ in top:
                token.raise_if_cancelled()
                k_cand = k_for(cand)
                rendered = view.render(cand.pose, k_cand)
                corr = self._correspondences(self._dense, q_search, rendered, scale=full_w / q_search.shape[1])
                dense_scored.append((self._verify(corr, k_cand, frame, scale=full_w / q_search.shape[1]), cand, corr))
            dense_scored.sort(key=lambda s: s[0], reverse=True)
            if dense_scored and (not top or dense_scored[0][0] > top[0][0]):
                top = dense_scored
                notes.append("dense matcher used")

        if not top or top[0][0] < 6:
            return FineOutcome(
                None,
                False,
                None,
                len(scored),
                top[0][2] if top else None,
                attributions=view.attributions,
                notes=(*notes, "no viewpoint matched the photo"),
                flat_reference=flat,
            )

        # ---- solve from the best viewpoints' correspondences, then refine by re-rendering
        k_full = k_prior.scaled_to(image.shape[1], image.shape[0])
        solution: PnpSolution | None = None
        pool = top[0][2]
        # Two viewpoints' matches together, else the best one's alone: two views far apart can each be
        # right and still disagree, and a solve left with almost no inliers is no pose at all.
        for pool in (Correspondences.concat([c for _, _, c in top[:2]]), top[0][2]):
            solution = solve_pnp(
                pool.query_px,
                pool.world_ecef,
                k_full,
                frame,
                focal_known=focal_known,
                threshold_px=self._s.ransac_px * full_w / self._s.search_width,
            )
            if solution is not None and solution.inlier_count >= self._s.min_verified_inliers:
                break
            solution = None
        if solution is None:
            return FineOutcome(
                None,
                False,
                None,
                len(scored),
                top[0][2],
                attributions=view.attributions,
                notes=(*notes, "matches were not geometrically consistent"),
                flat_reference=flat,
            )
        report(
            "initial pose found; refining by re-rendering from it",
            evidence={"inliers": solution.inlier_count, "hfov_deg": round(solution.intrinsics.hfov_deg, 1)},
        )

        q_refine = resize_to_width(image, min(self._s.refine_width, full_w))
        best_corr = pool  # the correspondences `solution` was solved from
        for _ in range(self._s.refine_rounds):
            token.raise_if_cancelled()
            k_ref = solution.intrinsics.scaled_to(q_refine.shape[1], q_refine.shape[0])
            rendered = view.render(solution.pose, k_ref)
            corr = self._correspondences(self._matcher, q_refine, rendered, scale=full_w / q_refine.shape[1])
            if len(corr) < 6:
                break
            hfov = solution.intrinsics.hfov_deg
            new = solve_pnp(
                corr.query_px,
                corr.world_ecef,
                solution.intrinsics,
                frame,
                focal_known=focal_known,
                threshold_px=self._s.ransac_px * full_w / q_refine.shape[1],
                hfov_grid=(hfov - 2, hfov, hfov + 2),
            )
            # A render from (nearly) the photo's own viewpoint gives fewer but tighter matches than the
            # search pool, which merged two other viewpoints; judge it on its own terms, not by count.
            if (
                new is None
                or new.inlier_count < self._s.min_refine_inliers
                or new.median_error_px > max(solution.median_error_px, 1.0) * 1.5
            ):
                break
            moved = new.pose.distance_to(solution.pose)
            turned = new.pose.angle_to(solution.pose)
            solution, best_corr = new, corr
            if moved < 0.3 and turned < 0.05:
                break

        quality = solution.quality(best_corr.query_px)
        accepted = self._confidence.is_acceptable(provenance, quality)
        problem = implausibility(solution.pose, solution.intrinsics, view, region, reach)
        if problem is not None:
            accepted = False
            notes.append(f"rejected an implausible pose: {problem}")
        estimate = self._estimate(solution, quality, provenance, view)
        debug = self._debug_images(image, solution, view, best_corr)
        report(
            "pose graded",
            evidence={
                "inliers": quality.inliers,
                "reprojection_px": round(quality.median_reprojection_px, 2),
                "coverage": round(quality.coverage, 2),
                "accepted": accepted,
            },
        )
        return FineOutcome(
            estimate, accepted, quality, len(scored), best_corr, debug, view.attributions, tuple(notes), flat
        )

    # ------------------------------------------------------------------ helpers
    @staticmethod
    def _correspondences(
        matcher: FeatureMatcher, query: NDArray[np.uint8], rendered: RenderedView, *, scale: float
    ) -> Correspondences:
        matches: Matches = matcher.match(query, rendered.image, rendered.valid)
        if len(matches) == 0:
            return Correspondences.concat([])
        world, ok = rendered.lift(matches.reference_px)
        return Correspondences(matches.query_px[ok] * scale, world[ok], matches.scores[ok])

    def _confirm(
        self,
        corr: Correspondences,
        q_search: NDArray[np.uint8],
        k_search: Intrinsics,
        k_prior: Intrinsics,
        focal_known: bool,
        view: SceneView,
        full_width: int,
        region: Region,
        reach: float,
    ) -> tuple[int, CandidateView, Correspondences] | None:
        """Solve the candidate's pose, render from it and count what still matches."""
        scale = full_width / q_search.shape[1]
        k_full = k_prior.scaled_to(full_width, round(q_search.shape[0] * scale))
        sol = solve_pnp(
            corr.query_px,
            corr.world_ecef,
            k_full,
            view.frame,
            focal_known=focal_known,
            threshold_px=self._s.ransac_px * scale,
        )
        if sol is None or implausibility(sol.pose, sol.intrinsics, view, region, reach) is not None:
            return None
        k = sol.intrinsics.scaled_to(k_search.width, k_search.height)
        rendered = view.render(sol.pose, k)
        again = self._correspondences(self._matcher, q_search, rendered, scale=scale)
        inliers, error_px = self._verify_detail(again, k, view.frame, scale=scale)
        strong = inliers >= 2 * self._s.early_stop_inliers
        if error_px > (self._s.confirm_loose_error_px if strong else self._s.confirm_max_error_px):
            return None  # many matches but a loose fit: typical of repetitive facades fooling the matcher
        return inliers, CandidateView(sol.pose, "confirmed"), again

    def _verify(self, corr: Correspondences, k_search: Intrinsics, frame: Any, *, scale: float) -> int:
        """Cheap geometric check: PnP inliers at search resolution with the prior focal length."""
        return self._verify_detail(corr, k_search, frame, scale=scale)[0]

    def _verify_detail(
        self, corr: Correspondences, k_search: Intrinsics, frame: Any, *, scale: float
    ) -> tuple[int, float]:
        """(inliers, median reprojection error in search-resolution pixels)."""
        if len(corr) < 8:
            return 0, math.inf
        k_full = k_search.scaled_to(round(k_search.width * scale), round(k_search.height * scale))
        sol = solve_pnp(
            corr.query_px,
            corr.world_ecef,
            k_full,
            frame,
            focal_known=True,
            threshold_px=self._s.ransac_px * 1.5 * scale,
        )
        if sol is None:
            return 0, math.inf
        return sol.inlier_count, sol.median_error_px / scale

    def _estimate(
        self, sol: PnpSolution, quality: PoseQuality, provenance: Provenance, view: SceneView
    ) -> PoseEstimate:
        g = sol.pose.geodetic
        ground = view.ground_height(g.lat, g.lon)
        rendered = view.render(
            sol.pose, sol.intrinsics.scaled_to(64, max(1, round(64 * sol.intrinsics.height / sol.intrinsics.width)))
        )
        centre = np.array([[32.0, rendered.image.shape[0] / 2.0]])
        hit, ok = rendered.lift(centre)
        look_at = Geodetic.from_ecef(hit[0]) if ok[0] else None
        return PoseEstimate(
            pose=sol.pose,
            intrinsics=sol.intrinsics,
            provenance=provenance,
            confidence=self._confidence.assess(provenance, quality),
            altitude=AltitudeReport(ellipsoid_m=g.height, msl_m=None, ground_ellipsoid_m=ground),
            quality=quality,
            look_at=look_at,
        )

    def _debug_images(
        self, image: NDArray[np.uint8], sol: PnpSolution, view: SceneView, corr: Correspondences
    ) -> dict[str, NDArray[np.uint8]]:
        width = min(1024, image.shape[1])
        q = resize_to_width(image, width)
        k = sol.intrinsics.scaled_to(q.shape[1], q.shape[0])
        render = view.render(sol.pose, k).image
        overlay = cv2.addWeighted(q, 0.5, render, 0.5, 0.0)
        scale = q.shape[1] / image.shape[1]
        side = np.hstack([q, render]).copy()
        rng = np.random.default_rng(0)
        if len(corr):
            uv, depth = sol.pose.project_ecef(corr.world_ecef, sol.intrinsics)
            err = np.linalg.norm(uv - corr.query_px, axis=1)
            idx = np.flatnonzero((err < 8.0) & (depth > 0))
            for i in rng.choice(idx, min(80, len(idx)), replace=False) if len(idx) else []:
                p = (int(corr.query_px[i, 0] * scale), int(corr.query_px[i, 1] * scale))
                r = (int(uv[i, 0] * scale) + q.shape[1], int(uv[i, 1] * scale))
                color = tuple(int(c) for c in rng.integers(80, 255, 3))
                cv2.line(side, p, r, color, 1, cv2.LINE_AA)
                cv2.circle(side, p, 3, color, -1)
        return {"render": render, "overlay": overlay, "matches": side}


FAR_SHOT_M = 800.0  # the model put the camera this far from its subject or more...
FAR_SHOT_HFOV_DEG = 30.0  # ...and named no field of view: such a shot is usually zoomed in


def with_assumed_lens(hints: ViewHints, focal_known: bool) -> ViewHints:
    """The model's hints, with a zoomed-in lens assumed for a far shot it gave no field of view for."""
    if focal_known or hints.hfov_deg is not None or not hints.distance_m or hints.distance_m < FAR_SHOT_M:
        return hints
    return replace(hints, hfov_deg=FAR_SHOT_HFOV_DEG)


def _inliers(outcome: FineOutcome) -> int:
    return outcome.quality.inliers if outcome.quality is not None else 0


def is_other_lens(hinted_hfov: float | None, own_hfov: float) -> bool:
    """Whether the model's field of view differs from the photo's lens prior enough to matter."""
    return hinted_hfov is not None and abs(hinted_hfov - own_hfov) > 0.25 * own_hfov
