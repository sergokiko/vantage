"""Locates a video without telemetry: anchor one keyframe, then track the rest.

1. Sample frames (about 2 per second, capped), find the cuts between takes, and pick an
   anchor frame in the longest take.
2. Anchor it absolutely: the full render-and-match search around the job's region, or the
   pose the cascade solved from the user's point pairs. When matching is not convincing the
   result says so, and the cascade asks for the pairs (its one pairing question, which knows
   about flat 3D maps).
3. Track outwards from the anchor in both directions. Each frame is matched against
   renders around its neighbour's pose with the focal length fixed, which is fast and
   keeps the trajectory consistent. After a few lost frames the tracker searches once
   around the last good position (rings only, no wide sweep); if the thread stays lost it
   gives up in that direction rather than searching on every remaining frame.
4. Edited videos (montages) jump between places at every cut. Up to a few more of the
   longest takes are each located on their own: the place in the take's keyframe is
   recognised again (vision model + geocoding, constrained by the video's text clues),
   anchored, and tracked within the take. The result is one track with a break per take.
5. The track keeps only frames that were actually localized; playback interpolates
   within a take, never across a cut.

Structure-from-Motion over all frames would give a smoother relative path; it is the
documented next step (see docs/LIMITATIONS.md), not needed for the result to be useful.
"""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from locator.app.coarse.estimate_region_service import EstimateRegionService
from locator.app.fine.localize_image_service import Correspondences, LocalizeImageService, scene_radius
from locator.app.fine.port.reference_scene import ReferenceScene, SceneView
from locator.app.jobs.port.media_store import MediaStore
from locator.app.video.port.frame_extractor import FrameExtractor, VideoFrame
from locator.app.video.shots import cut_times, shot_ids
from locator.core.cancellation import CancelToken
from locator.core.errors import AppError
from locator.core.progress import Progress
from locator.domain.camera.intrinsics import Intrinsics
from locator.domain.camera.lens_priors import intrinsics_from_tags
from locator.domain.geo.frames import Geodetic, haversine_m
from locator.domain.job.job import Job
from locator.domain.localization.confidence import ConfidencePolicy
from locator.domain.localization.region import Region, RegionSource
from locator.domain.localization.result import FlightTrack, PoseEstimate, Provenance
from locator.domain.media.clip import Clip


@dataclass(frozen=True, slots=True)
class VideoSettings:
    every_s: float = 0.5
    max_frames: int = 120
    frame_width: int = 1280
    max_lost: int = 3  # consecutive failures before searching around the last good position
    give_up_after: int = 8  # consecutive failures that end the track in that direction
    max_searches: int = 3  # searches around the last good position, per direction
    track_radius_m: float = 250.0
    scene_reach_m: float = 2_000.0
    # Other takes of an edited video (each costs a vision-model call and a 3D-tiles load):
    extra_takes: int = 4
    min_take_frames: int = 2
    extra_take_reach_m: float = 800.0
    extra_takes_budget_s: float = 480.0
    max_take_distance_m: float = 50_000.0  # a take recognised farther than this from the main one is ignored


@dataclass(frozen=True, slots=True)
class AnchorNeedsPairs:
    """No take could be matched automatically: the user pairs points on the anchor frame (the keyframe)."""

    correspondences: Correspondences | None  # the best partial matches, for suggestions
    flat_reference: bool  # the 3D map shows buildings only in an aerial photo on the ground


@dataclass(frozen=True, slots=True)
class VideoOutcome:
    result: FlightTrack | AnchorNeedsPairs
    warnings: tuple[str, ...] = ()


class LocalizeVideoService:
    def __init__(
        self,
        frames: FrameExtractor,
        fine: LocalizeImageService,
        scene: ReferenceScene,
        media: MediaStore,
        confidence: ConfidencePolicy,
        settings: VideoSettings | None = None,
        *,
        regions: EstimateRegionService | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._frames = frames
        self._fine = fine
        self._scene = scene
        self._media = media
        self._confidence = confidence
        self._s = settings or VideoSettings()
        self._regions = regions  # recognises the place of further takes; None = main take only
        self._clock = clock

    # ------------------------------------------------------------------ sampling
    def _sample(self, job: Job, video: Path) -> tuple[list[VideoFrame], list[int], float]:
        """Sampled frames of the chosen part, their shot ids and the sampling interval (cached on disk per job)."""
        work = self._media.work_dir(job.id) / "frames"
        work.mkdir(parents=True, exist_ok=True)
        manifest = work / "frames.json"
        clip = job.options.clip or Clip()
        wanted = [clip.start_s, clip.end_s]
        data = json.loads(manifest.read_text()) if manifest.is_file() else {}
        if "cuts" in data and data.get("clip", [0.0, None]) == wanted:
            frames = [VideoFrame(f["t"], work / f["file"]) for f in data["frames"]]
            cuts = [float(c) for c in data["cuts"]]
            every = float(data["every"])
        else:
            info = self._frames.probe(video)
            span = clip.end_within(info.duration_s) - clip.start_s
            every = max(self._s.every_s, span / self._s.max_frames) if span > 0 else self._s.every_s
            extraction = self._frames.extract(
                video,
                work,
                every_s=every,
                max_frames=self._s.max_frames,
                max_width=self._s.frame_width,
                start_s=clip.start_s,
                end_s=clip.end_s,
            )
            frames = list(extraction.frames)
            cuts = cut_times(extraction.thumbnails)
            manifest.write_text(
                json.dumps(
                    {
                        "clip": wanted,
                        "every": every,
                        "cuts": cuts,
                        "frames": [{"t": f.t, "file": f.path.name} for f in frames],
                    }
                )
            )
        return frames, shot_ids([f.t for f in frames], cuts), every

    @staticmethod
    def _anchor_index(shots: list[int]) -> int:
        """A frame a third of the way into the longest shot: the main take, not an intro montage."""
        longest = max(set(shots), key=lambda sid: (shots.count(sid), -shots.index(sid)))
        members = [i for i, sid in enumerate(shots) if sid == longest]
        return members[len(members) // 3]

    def keyframe(self, job: Job, video: Path) -> Path:
        """The frame the whole video is anchored on (also used to recognise the place)."""
        frames, shots, _ = self._sample(job, video)
        if not frames:
            raise AppError("the video has no readable frames", code="video_too_short")
        return frames[self._anchor_index(shots)].path

    # ------------------------------------------------------------------ main
    def execute(
        self, job: Job, video: Path, progress: Progress, cancel: CancelToken, *, anchor: PoseEstimate | None = None
    ) -> VideoOutcome:
        """The flight path of the job's chosen part. ``anchor``: the keyframe's pose, solved from the
        user's point pairs; without it the keyframe is matched automatically."""
        region = job.context.region
        if region is None:
            raise AppError("the video's area is unknown", code="internal_error")
        frames, shots, every = self._sample(job, video)
        if len(frames) < 2:
            raise AppError("the video has too few readable frames", code="video_too_short")
        n_shots = len(set(shots))
        progress(
            f"sampled {len(frames)} frames, one every {every:.1f} s, in {n_shots} take{'s' if n_shots > 1 else ''}",
            evidence={"frames": len(frames), "shots": n_shots},
        )

        meta = job.context.metadata
        first = self._media.load_image(frames[0].path)
        k_prior, _ = intrinsics_from_tags(
            first.shape[1],
            first.shape[0],
            focal_35mm=meta.focal_35mm if meta else None,
            model=meta.model if meta else None,
            video=True,
        )
        anchor_index = self._anchor_index(shots)
        warnings: list[str] = []

        progress("loading the 3D reference for the flight area")
        main: list[PoseEstimate] = []
        radius = max(
            region.radius_m + self._s.scene_reach_m,
            scene_radius(region, job.context.view_hints, self._s.scene_reach_m),
        )
        view = self._scene.open(region.center, radius, progress)
        try:
            anchored = (
                replace(anchor, t=frames[anchor_index].t)
                if anchor is not None
                else self._anchor(job, frames[anchor_index], region, k_prior, view, progress, cancel)
            )
            if isinstance(anchored, PoseEstimate):
                progress(
                    f"anchored the frame at {frames[anchor_index].t:.1f} s; tracking the rest",
                    evidence={"anchor_t": round(frames[anchor_index].t, 2)},
                )
                shot = shots[anchor_index]
                after = list(zip(frames[anchor_index + 1 :], shots[anchor_index + 1 :], strict=True))
                before = list(zip(frames[:anchor_index], shots[:anchor_index], strict=True))[::-1]
                forward = self._track(after, shot, anchored, view, progress, cancel, len(frames))
                backward = self._track(before, shot, anchored, view, progress, cancel, len(frames))
                main = [*reversed(backward), anchored, *forward]
        finally:
            view.close()

        if isinstance(anchored, AnchorNeedsPairs):
            # An edited video has other chances: try its other takes before asking the user.
            others = (
                self._other_takes(job, frames, shots, {shots[anchor_index]}, k_prior, progress, cancel, warnings)
                if n_shots > 1
                else []
            )
            if not others:
                return VideoOutcome(anchored, tuple(warnings))
            warnings.append("the longest take could not be matched automatically; the path shows the takes that could")
            segments = others
        else:
            covered = {shots[i] for i, f in enumerate(frames) if any(abs((x.t or 0.0) - f.t) < 1e-6 for x in main)}
            others = (
                self._other_takes(job, frames, shots, covered, anchored.intrinsics, progress, cancel, warnings)
                if n_shots > 1
                else []
            )
            segments = [main, *others]
        track = FlightTrack.from_segments(segments)
        if len(track.samples) < 2:
            raise AppError("could not follow the camera beyond the first frame", code="tracking_failed")
        if n_shots > 1:
            spans = ", ".join(f"{seg[0].t or 0:.0f}-{seg[-1].t or 0:.0f} s" for seg in track.segments())
            located = len(track.segments())
            warnings.append(
                f"the video is edited: {n_shots} takes; {located} {'was' if located == 1 else 'were'} located ({spans})"
            )
        progress(
            f"localized {len(track.samples)} of {len(frames)} frames",
            evidence={"localized": len(track.samples), "frames": len(frames), "takes": len(track.segments())},
        )
        return VideoOutcome(track, tuple(warnings))

    # ------------------------------------------------------------------ other takes
    def _other_takes(
        self,
        job: Job,
        frames: list[VideoFrame],
        shots: list[int],
        covered: set[int],
        k: Intrinsics,
        progress: Progress,
        cancel: CancelToken,
        warnings: list[str],
    ) -> list[list[PoseEstimate]]:
        """Locate the longest takes the main track did not reach, each on its own."""
        if self._regions is None or self._s.extra_takes <= 0:
            return []
        if not job.options.allow_ai:
            warnings.append("only one take was located: recognising the other takes needs the vision model")
            return []
        members: dict[int, list[int]] = {}
        for i, sid in enumerate(shots):
            members.setdefault(sid, []).append(i)
        takes = sorted(
            (m for sid, m in members.items() if sid not in covered and len(m) >= self._s.min_take_frames),
            key=lambda m: (-len(m), m[0]),
        )[: self._s.extra_takes]
        deadline = self._clock() + self._s.extra_takes_budget_s
        found: list[list[PoseEstimate]] = []
        for n, take in enumerate(takes, start=1):
            cancel.raise_if_cancelled()
            if self._clock() > deadline:
                warnings.append("stopped locating more takes: the time budget for them ran out")
                break
            label = f"take {n}/{len(takes)} ({frames[take[0]].t:.0f}-{frames[take[-1]].t:.0f} s)"
            segment = self._locate_take(job, [(i, frames[i]) for i in take], k, _prefixed(progress, label), cancel)
            if segment:
                found.append(segment)
                progress(f"{label}: located", evidence={"take_t": round(segment[0].t or 0.0, 1)})
            else:
                progress(f"{label}: not located")
        return found

    def _locate_take(
        self,
        job: Job,
        take: list[tuple[int, VideoFrame]],
        k: Intrinsics,
        progress: Progress,
        cancel: CancelToken,
    ) -> list[PoseEstimate]:
        assert self._regions is not None
        key = len(take) // 3
        image = self._media.load_image(take[key][1].path)
        estimate = self._regions.execute(
            [image],
            hint=job.options.hint,
            text_clues=job.context.text_clues,
            allow_ai=True,
            progress=progress,
        )
        if estimate.region is None:
            return []
        region = estimate.region
        home = job.context.region
        if home is not None and haversine_m(region.center, home.center) > self._s.max_take_distance_m:
            progress(f"recognised as {region.label}, far from the rest of the video; skipped")
            return []
        view = self._scene.open(region.center, region.radius_m + self._s.extra_take_reach_m, progress)
        try:
            outcome = self._fine.anchor(
                image,
                region,
                k.scaled_to(image.shape[1], image.shape[0]),
                focal_known=False,
                hints=estimate.view,
                progress=progress,
                cancel=cancel,
                view=view,
            )
            if not outcome.accepted or outcome.estimate is None:
                return []
            anchor = replace(outcome.estimate, t=take[key][1].t)
            shot = -1  # frames are all inside this take: never stop at a "cut"
            after = [(f, shot) for _, f in take[key + 1 :]]
            before = [(f, shot) for _, f in take[:key]][::-1]
            forward = self._track(after, shot, anchor, view, progress, cancel, len(take))
            backward = self._track(before, shot, anchor, view, progress, cancel, len(take))
        finally:
            view.close()
        return [*reversed(backward), anchor, *forward]

    # ------------------------------------------------------------------
    def _anchor(
        self,
        job: Job,
        frame: VideoFrame,
        region: Region,
        k_prior: Intrinsics,
        view: SceneView,
        progress: Progress,
        cancel: CancelToken,
    ) -> PoseEstimate | AnchorNeedsPairs:
        image = self._media.load_image(frame.path)
        outcome = self._fine.anchor(
            image,
            region,
            k_prior,
            focal_known=False,
            hints=job.context.view_hints,
            progress=progress,
            cancel=cancel,
            view=view,
        )
        if outcome.accepted and outcome.estimate is not None:
            return replace(outcome.estimate, t=frame.t)
        return AnchorNeedsPairs(outcome.best_correspondences, outcome.flat_reference)

    def _track(
        self,
        frames: list[tuple[VideoFrame, int]],
        anchor_shot: int,
        anchor: PoseEstimate,
        view: SceneView,
        progress: Progress,
        cancel: CancelToken,
        total: int,
    ) -> list[PoseEstimate]:
        """Follow the camera frame by frame. Past a cut, the first failure ends the track: across an
        edit the camera may be anywhere, so no search is attempted there.

        Inside the take, after ``max_lost`` failures in a row the frame is searched for once around
        the last good position; ``give_up_after`` failures in a row end the track in this direction.
        """
        out: list[PoseEstimate] = []
        last = anchor
        lost = 0
        searched = False  # whether this loss already had its search
        searches = 0
        for i, (frame, shot) in enumerate(frames):
            cancel.raise_if_cancelled()
            image = self._media.load_image(frame.path)
            k = last.intrinsics.scaled_to(image.shape[1], image.shape[0])
            g = last.pose.geodetic
            near = Region(Geodetic(g.lat, g.lon), self._s.track_radius_m, "previous frame", RegionSource.METADATA)
            in_anchor_shot = shot == anchor_shot
            if in_anchor_shot and lost >= self._s.max_lost and not searched and searches < self._s.max_searches:
                # Lost the thread inside the take: look around the last good position, once for this loss.
                outcome = self._fine.anchor(image, near, k, focal_known=True, wide=False, cancel=cancel, view=view)
                searched, searches = True, searches + 1
            else:
                outcome = self._fine.refine(
                    image, last.pose, near, k, focal_known=True, provenance=Provenance.TRACKED, cancel=cancel, view=view
                )
            if outcome.accepted and outcome.estimate is not None:
                estimate = outcome.estimate
                tracked = replace(
                    estimate,
                    t=frame.t,
                    provenance=Provenance.TRACKED,
                    confidence=self._confidence.assess(Provenance.TRACKED, estimate.quality),
                )
                out.append(tracked)
                last, lost, searched = tracked, 0, False
                anchor_shot = shot  # it matched, so this take continues the flight
            else:
                lost += 1
                if not in_anchor_shot or lost >= self._s.give_up_after:
                    break
            if (i + 1) % 5 == 0:
                progress(f"tracked {len(out)} more frames", fraction=min(1.0, (len(out) + 1) / max(1, total)))
        return out


def _prefixed(progress: Progress, label: str) -> Progress:
    def report(
        message: str,
        *,
        fraction: float | None = None,  # noqa: ARG001 - the overall fraction is the main track's
        evidence: dict[str, Any] | None = None,
    ) -> None:
        progress(f"{label}: {message}", evidence=evidence)

    return report
