"""Runs the detection cascade for one job, resuming where it paused.

    ingest? → metadata → (located?) ─────────────────────────────▶ verify → done
       (video: ask which flight)  └─▶ coarse ─(ask region)─▶ fine ─(ask pairs)─┘
                                                     └ video: track ┘

Each stage is a method that returns the next stage, or ``None`` after asking the
user a question (the job then waits in ``awaiting_input``). After every stage the
job is saved and published, so a page refresh or a restart sees its progress.

The cascade is the one place that asks questions: services return what they found
(a track, or "the anchor frame needs point pairs") and the cascade decides what to ask.
Point pairs are solved here for photos and videos alike, and pairs that do not agree
are asked for again rather than failing the job.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

import numpy as np
from numpy.typing import NDArray

from locator.app.coarse.estimate_region_service import EstimateRegionService, likeliest_landmark
from locator.app.fine.localize_image_service import Correspondences, LocalizeImageService
from locator.app.fine.suggestions import pair_suggestions
from locator.app.ingest.ingest_youtube_service import IngestYoutubeService
from locator.app.jobs.port.job_events import JobEvents
from locator.app.jobs.port.job_store import JobStore
from locator.app.jobs.port.media_store import MediaStore
from locator.app.manual.solve_from_pairs_service import SolveFromPairsService
from locator.app.metadata.extract_metadata_service import ExtractMetadataService
from locator.app.verify.verify_altitude_service import VerifyAltitudeService
from locator.app.video.localize_video_service import LocalizeVideoService
from locator.app.video.port.frame_extractor import FrameExtractor
from locator.app.video.shots import find_takes
from locator.core.cancellation import CancelledError, CancelToken
from locator.core.clock import Clock
from locator.core.errors import AppError, InvalidInputError
from locator.domain.camera.intrinsics import Intrinsics
from locator.domain.camera.lens_priors import intrinsics_from_tags
from locator.domain.geo.frames import Geodetic
from locator.domain.job.input_request import (
    ChooseClipRequest,
    ChooseRegionRequest,
    PairPointsRequest,
    PointPairsAnswer,
    PointPairSuggestion,
)
from locator.domain.job.job import EventKind, Job, JobStatus, Stage
from locator.domain.localization.region import Region, RegionSource
from locator.domain.localization.result import FlightTrack, LocalizationResult, PoseEstimate
from locator.domain.media.capture import MediaKind
from locator.domain.media.clip import Clip

log = logging.getLogger(__name__)

QUERY_MAX_SIDE = 2048


@dataclass(frozen=True, slots=True)
class CascadeServices:
    metadata: ExtractMetadataService
    coarse: EstimateRegionService
    manual: SolveFromPairsService
    altitude: VerifyAltitudeService
    fine: LocalizeImageService | None = None
    frames: FrameExtractor | None = None
    video: LocalizeVideoService | None = None
    ingest: IngestYoutubeService | None = None


class RunCascadeService:
    def __init__(
        self, jobs: JobStore, events: JobEvents, media: MediaStore, clock: Clock, services: CascadeServices
    ) -> None:
        self._jobs = jobs
        self._events = events
        self._media = media
        self._clock = clock
        self._s = services
        self._stages: dict[Stage, Callable[[Job, CancelToken], Stage | None]] = {
            Stage.INGEST: self._ingest,
            Stage.METADATA: self._metadata,
            Stage.COARSE: self._coarse,
            Stage.FINE: self._fine,
            Stage.TRACK: self._track,
            Stage.VERIFY: self._verify,
        }

    # ------------------------------------------------------------------ loop
    def execute(self, job_id: str, token: CancelToken) -> None:
        job = self._jobs.get(job_id)
        if job is None or job.status is not JobStatus.QUEUED:
            return
        job.start(self._now())
        stage: Stage | None = job.stage
        try:
            while stage is not None and _running(job):
                token.raise_if_cancelled()
                job.enter(stage, self._now())
                self._persist(job)
                stage = self._stages[stage](job, token)
                self._persist(job)
        except CancelledError:
            job.cancel(self._now())
        except AppError as exc:
            job.fail(exc.code, exc.message, self._now())
        except Exception:  # an unexpected bug must not leave the job hanging
            log.exception("job %s crashed", job_id)
            job.fail("internal_error", "something went wrong on our side while processing this file", self._now())
        self._persist(job)

    def _persist(self, job: Job) -> None:
        self._jobs.save(job)
        self._events.publish(job)

    def _now(self) -> Any:
        return self._clock.now()

    def _progress(self, job: Job) -> Callable[..., None]:
        def report(message: str, *, fraction: float | None = None, evidence: dict[str, Any] | None = None) -> None:
            data: dict[str, Any] = dict(evidence or {})
            if fraction is not None:
                data["fraction"] = round(fraction, 3)
            kind = EventKind.EVIDENCE if evidence else EventKind.PROGRESS
            job.log(kind, message, self._now(), data)
            self._persist(job)

        return report

    # ------------------------------------------------------------------ inputs
    def _media_path(self, media_id: str) -> Path:
        stored = self._media.get(media_id)
        if stored is None:
            raise AppError("the uploaded file is no longer available", code="media_missing")
        return stored.path

    def _query_image(self, job: Job) -> tuple[NDArray[np.uint8], str]:
        """The image to localize: the photo itself, or a keyframe of the video."""
        assert job.media is not None
        if job.media.kind is MediaKind.PHOTO:
            return self._media.load_image(
                self._media_path(job.media.media_id), QUERY_MAX_SIDE
            ), f"media:{job.media.media_id}"
        if job.context.keyframe is None:
            path = self._media_path(job.media.media_id)
            if self._s.video is not None:  # the same frame the video will be anchored on
                image = self._media.load_image(self._s.video.keyframe(job, path), QUERY_MAX_SIDE)
                job.context.keyframe = self._media.save_artifact(job.id, "keyframe", image)
            elif self._s.frames is not None:
                info = self._s.frames.probe(path)
                clip = job.options.clip or Clip()
                frame = self._s.frames.frame_at(
                    path,
                    clip.start_s + 0.15 * (clip.end_within(info.duration_s) - clip.start_s),
                    self._media.work_dir(job.id) / "keyframe.jpg",
                    max_width=QUERY_MAX_SIDE,
                )
                job.context.keyframe = frame.path.name
            else:
                raise AppError("video frames cannot be read on this server", code="video_unsupported")
            job.context.artifacts["keyframe"] = job.context.keyframe
        path = self._media.work_dir(job.id) / job.context.keyframe
        return self._media.load_image(path, QUERY_MAX_SIDE), f"artifact:{job.context.keyframe}"

    def _intrinsics_prior(self, job: Job, image: NDArray[np.uint8]) -> tuple[Intrinsics, bool]:
        meta = job.context.metadata
        h, w = image.shape[:2]
        focal_tag = meta.focal_35mm if meta else None
        k, _ = intrinsics_from_tags(
            w,
            h,
            focal_35mm=focal_tag,
            model=meta.model if meta else None,
            video=job.media is not None and job.media.kind is MediaKind.VIDEO,
        )
        # A photo's own focal tag is trustworthy; spec-sheet guesses and video crops are not.
        known = bool(focal_tag) and job.media is not None and job.media.kind is MediaKind.PHOTO
        return k, known

    # ------------------------------------------------------------------ stages
    def _ingest(self, job: Job, token: CancelToken) -> Stage | None:
        if self._s.ingest is None or job.options.source_url is None:
            raise AppError("links are not supported on this server; upload the file instead", code="ingest_unavailable")
        result = self._s.ingest.execute(job.id, job.options.source_url, self._progress(job), token)
        job.attach_media(result.media, self._now())
        job.context.text_clues = result.text_clues
        return Stage.METADATA

    def _metadata(self, job: Job, _token: CancelToken) -> Stage | None:
        assert job.media is not None
        is_video = job.media.kind is MediaKind.VIDEO
        if is_video and self._s.frames is not None:
            if job.options.clip is None:
                self._ask_clip(job)
                return None
            duration = self._s.frames.probe(self._media_path(job.media.media_id)).duration_s
            if not job.options.clip.fits(duration):
                raise AppError(
                    f"the chosen part lies outside the video, which is {duration:.0f} s long", code="invalid_clip"
                )
        sidecars = [self._media_path(i) for i in job.media.sidecar_ids]
        outcome = self._s.metadata.execute(
            self._media_path(job.media.media_id), job.media.kind, sidecars, self._progress(job)
        )
        job.context.metadata = outcome.metadata
        job.context.warn(*outcome.warnings)
        if outcome.photo is not None:
            job.context.estimate = outcome.photo
            if job.options.refine_gps and self._s.fine is not None:
                g = outcome.photo.pose.geodetic
                job.context.region = Region(Geodetic(g.lat, g.lon), 200.0, "GPS position", RegionSource.METADATA)
                return Stage.FINE
            return Stage.VERIFY
        if outcome.track is not None:
            clip = job.options.clip or Clip()
            track = outcome.track if clip.is_whole else outcome.track.within(clip.start_s, clip.end_s)
            if track is not None:
                if track is not outcome.track:
                    self._progress(job)(
                        f"kept the {len(track.samples)} flight-log samples inside the chosen part",
                        evidence={"samples": len(track.samples)},
                    )
                job.context.track = track
                return Stage.VERIFY
            job.context.warn("the flight log does not cover the chosen part of the video; locating it visually")
        if outcome.region is not None:
            job.context.region = outcome.region  # a GPS tag with no pose: the search starts there
        return Stage.COARSE

    def _ask_clip(self, job: Job) -> None:
        """Which flight to locate: edited videos are montages of flights filmed in different places."""
        assert job.media is not None
        assert self._s.frames is not None
        self._progress(job)("finding the takes in the video")
        path = self._media_path(job.media.media_id)
        duration, takes = find_takes(self._s.frames, path, self._media.work_dir(job.id) / "takes")
        # The whole video is selected to begin with; the user narrows it, or picks one of the takes.
        if len(takes) > 1:
            question = (
                f"This video has {len(takes)} takes. Choose one flight to locate: drag the handles to its first "
                "and last moment, or pick a take below."
            )
        else:
            question = "Choose the part of the flight to locate: drag the handles, or keep the whole video."
        self._progress(job)(
            f"found {len(takes)} take{'s' if len(takes) != 1 else ''}",
            evidence={"takes": len(takes), "duration_s": round(duration, 1)},
        )
        job.ask(ChooseClipRequest(question, f"media:{job.media.media_id}", duration, takes), self._now())

    def _coarse(self, job: Job, _token: CancelToken) -> Stage | None:
        nxt = Stage.TRACK if job.media is not None and job.media.kind is MediaKind.VIDEO else Stage.FINE
        if job.context.region is not None:
            return nxt
        image, _ = self._query_image(job)
        estimate = self._s.coarse.execute(
            [image],
            hint=job.options.hint,
            text_clues=job.context.text_clues,
            allow_ai=job.options.allow_ai,
            progress=self._progress(job),
        )
        if estimate.region is not None:
            job.context.region = estimate.region
            job.context.view_hints = estimate.view
            return nxt
        likeliest = likeliest_landmark(estimate.candidates)
        can_match = self._s.video is not None if nxt is Stage.TRACK else self._s.fine is not None
        if likeliest is not None and can_match:
            # A wrong place cannot produce a confident 3D match, so trying the likeliest landmark
            # costs time, never correctness; the user is asked only if it does not match.
            self._progress(job)(
                f"not sure; trying the likeliest place first: {likeliest.label}",
                evidence={"trying": likeliest.label, "confidence": round(likeliest.confidence, 2)},
            )
            job.context.region = likeliest
            job.context.view_hints = estimate.view
            job.context.tentative_candidates = estimate.candidates
            return nxt
        self._ask_region(job, estimate.candidates)
        return None

    def _ask_region(self, job: Job, candidates: tuple[Region, ...], tried: Region | None = None) -> None:
        if tried is not None:
            question = (
                f"It doesn't match {tried.label}. Where was this taken? "
                "Pick a place or drop a pin near the main building in the picture."
            )
        elif candidates:
            question = "Where was this taken? Pick a place or drop a pin near the main building in the picture."
        else:
            question = "Where was this taken? Drop a pin near the main building in the picture."
        job.context.region = None
        job.context.tentative_candidates = ()
        job.ask(ChooseRegionRequest(question, candidates), self._now())

    def _tentative_failed(self, job: Job) -> bool:
        """If the region was only a guess, matching failing means the guess was wrong: ask where."""
        candidates = job.context.tentative_candidates
        if not candidates:
            return False
        tried = job.context.region
        self._progress(job)(f"no confident match at {tried.label if tried else 'the likeliest place'}")
        self._ask_region(job, tuple(c for c in candidates if c != tried) or candidates, tried)
        return True

    def _fine(self, job: Job, token: CancelToken) -> Stage | None:
        region = job.context.region
        assert region is not None
        image, image_ref = self._query_image(job)
        if job.context.pairs_answer is not None:
            estimate = self._pose_from_pairs(job, image)
            if estimate is None:
                return None  # the pairs did not agree: asked again
            job.context.estimate = estimate
            return Stage.VERIFY
        if self._s.fine is None:
            self._ask_pairs(job, image, image_ref, None)
            return None

        k_prior, focal_known = self._intrinsics_prior(job, image)
        progress = self._progress(job)
        gps = job.context.estimate if job.options.refine_gps else None
        prior = None
        if gps is not None:
            prior = gps.pose
            if job.context.metadata is not None:
                # Start from the altitude the 3D ground supports: DJI's absolute one can be tens of metres off.
                start = self._s.altitude.starting_pose(prior, job.context.metadata, progress)
                job.context.warn(*start.warnings)
                prior = start.value
            outcome = self._s.fine.refine(
                image, prior, region, k_prior, focal_known=focal_known, progress=progress, cancel=token
            )
        else:
            outcome = self._s.fine.anchor(
                image,
                region,
                k_prior,
                focal_known=focal_known,
                hints=job.context.view_hints,
                progress=progress,
                cancel=token,
            )
        for name, img in outcome.debug_images.items():
            job.context.artifacts[name] = self._media.save_artifact(job.id, name, img)
        if outcome.accepted and outcome.estimate is not None:
            job.context.estimate = outcome.estimate
            job.context.tentative_candidates = ()
            return Stage.VERIFY
        if self._tentative_failed(job):
            return None
        if prior is not None:
            job.context.warn("visual refinement of the GPS pose was not confident; showing the GPS pose")
            return Stage.VERIFY
        self._ask_pairs(job, image, image_ref, outcome.best_correspondences, flat=outcome.flat_reference)
        return None

    def _ask_pairs(
        self,
        job: Job,
        image: NDArray[np.uint8],
        image_ref: str,
        corr: Correspondences | None,
        *,
        flat: bool = False,
    ) -> None:
        request = self._pairs_question(job, image, image_ref, corr, flat=flat)
        job.context.pairs_request = request
        job.ask(request, self._now())

    def _pairs_question(
        self,
        job: Job,
        image: NDArray[np.uint8],
        image_ref: str,
        corr: Correspondences | None,
        *,
        flat: bool = False,
    ) -> PairPointsRequest:
        assert job.context.region is not None
        h, w = image.shape[:2]
        video = job.media is not None and job.media.kind is MediaKind.VIDEO
        # On a flat map the matched features are mostly roofs and towers, the spots the question rules out.
        suggestions = pair_suggestions(corr, w, h) if corr is not None and not flat else ()
        lead = (
            "We couldn't anchor the video automatically; the rest of the flight is tracked from this frame."
            if video
            else "Automatic matching wasn't sure."
        )
        picture = "frame" if video else "photo"
        instructions = (
            " The 3D map here is flat: buildings appear only in an aerial photo on the ground. Mark 4-6 spots"
            f" at street level that you can find both in the {picture} and on the map (street corners, crossings,"
            " the foot of a wall), spread across the picture. Avoid roofs and tower tops: on this map they are"
            " pictures lying on the ground."
            if flat
            else f" Mark 4-6 spots you can find both in the {picture} and on the 3D map (building corners, tower"
            " tops), spread across the picture and at different heights."
        )
        return PairPointsRequest(lead + instructions, image_ref, (w, h), job.context.region, suggestions)

    def _pose_from_pairs(self, job: Job, image: NDArray[np.uint8]) -> PoseEstimate | None:
        """The pose from the user's point pairs, or None after asking again when they do not agree."""
        answer = job.context.pairs_answer
        assert answer is not None
        job.context.pairs_answer = None  # consumed
        k_prior, focal_known = self._intrinsics_prior(job, image)
        try:
            estimate = self._s.manual.execute(answer.pairs, k_prior, focal_known=focal_known)
        except InvalidInputError as exc:
            self._ask_pairs_again(job, answer, exc.message)
            return None
        job.context.pairs_request = None
        self._progress(job)(
            "pose solved from your point pairs",
            evidence={
                "pairs": len(answer.pairs),
                "reprojection_px": round(estimate.quality.median_reprojection_px, 1) if estimate.quality else None,
            },
        )
        return estimate

    def _ask_pairs_again(self, job: Job, rejected: PointPairsAnswer, why: str) -> None:
        """The same question, saying what was wrong, with the user's pairs offered back to fix one."""
        self._progress(job)(f"your point pairs were not accepted: {why}")
        asked = job.context.pairs_request
        if asked is None:  # a job that paused before the question was kept
            image, image_ref = self._query_image(job)
            asked = self._pairs_question(job, image, image_ref, None)
            job.context.pairs_request = asked
        mine = tuple(PointPairSuggestion(p.pixel, p.world, 1.0) for p in rejected.pairs)
        question = (
            f"Those pairs didn't give a camera position: {why}. They are offered again as suggestions: "
            "use them, fix or remove the one that is off, and solve again."
        )
        job.ask(replace(asked, question=question, suggestions=mine), self._now())

    def _track(self, job: Job, token: CancelToken) -> Stage | None:
        if self._s.video is None:
            raise AppError("locating videos without telemetry is not enabled on this server", code="video_unsupported")
        assert job.media is not None
        anchor = None
        if job.context.pairs_answer is not None:  # pairs marked on the keyframe, the frame the video is anchored on
            image, _ = self._query_image(job)
            anchor = self._pose_from_pairs(job, image)
            if anchor is None:
                return None  # the pairs did not agree: asked again
        outcome = self._s.video.execute(
            job, self._media_path(job.media.media_id), self._progress(job), token, anchor=anchor
        )
        job.context.warn(*outcome.warnings)
        if isinstance(outcome.result, FlightTrack):
            job.context.track = outcome.result
            job.context.tentative_candidates = ()
            return Stage.VERIFY
        if self._tentative_failed(job):
            return None
        image, image_ref = self._query_image(job)
        self._ask_pairs(job, image, image_ref, outcome.result.correspondences, flat=outcome.result.flat_reference)
        return None

    def _verify(self, job: Job, _token: CancelToken) -> Stage | None:
        progress = self._progress(job)
        meta = job.context.metadata
        if job.context.estimate is not None:
            photo = self._s.altitude.photo(job.context.estimate, meta, progress)
            job.context.warn(*photo.warnings)
            result = LocalizationResult(
                photo=photo.value, warnings=job.context.warnings, attributions=photo.attributions
            )
        elif job.context.track is not None:
            track = self._s.altitude.track(job.context.track, meta, progress)
            job.context.warn(*track.warnings)
            result = LocalizationResult(
                track=track.value, warnings=job.context.warnings, attributions=track.attributions
            )
        else:
            raise AppError("nothing to verify", code="internal_error")
        job.succeed(result, self._now())
        return None


def _running(job: Job) -> bool:
    return job.status is JobStatus.RUNNING
