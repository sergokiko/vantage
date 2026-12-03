"""Domain ↔ wire-format mapping, kept in one place."""

from __future__ import annotations

import math

from locator.app.coarse.port.geocoder import Place
from locator.domain.geo.frames import Geodetic
from locator.domain.job.input_request import (
    ChooseClipRequest,
    ChooseRegionRequest,
    ClipAnswer,
    InputAnswer,
    InputRequest,
    PointPair,
    PointPairsAnswer,
    RegionAnswer,
)
from locator.domain.job.job import Job
from locator.domain.localization.region import Region, RegionSource
from locator.domain.localization.result import FlightTrack, LocalizationResult, PoseEstimate
from locator.domain.media.clip import Clip
from locator.i12e.transport.http import schemas as s


def _finite(x: float | None) -> float | None:
    return None if x is None or not math.isfinite(x) else float(x)


def geo(g: Geodetic) -> s.GeoPointDto:
    return s.GeoPointDto(lat=g.lat, lon=g.lon, height=g.height)


def estimate(e: PoseEstimate) -> s.EstimateDto:
    pose = e.pose
    hpr = pose.hpr()
    k = e.intrinsics
    return s.EstimateDto(
        pose=s.PoseDto(
            position=geo(pose.geodetic),
            ecef=tuple(float(v) for v in pose.position_ecef),
            direction=tuple(float(v) for v in pose.direction_ecef),
            up=tuple(float(v) for v in pose.up_ecef),
            heading=hpr.heading,
            pitch=hpr.pitch,
            roll=hpr.roll,
            hfov=k.hfov_deg,
            vfov=k.vfov_deg,
            image_width=k.width,
            image_height=k.height,
        ),
        provenance=e.provenance.value,
        confidence=s.ConfidenceDto(
            level=e.confidence.level.value, label=e.confidence.label, reasons=list(e.confidence.reasons)
        ),
        altitude=None
        if e.altitude is None
        else s.AltitudeDto(
            ellipsoid_m=e.altitude.ellipsoid_m,
            msl_m=_finite(e.altitude.msl_m),
            ground_m=_finite(e.altitude.ground_ellipsoid_m),
            agl_m=_finite(e.altitude.agl_m),
        ),
        quality=None
        if e.quality is None
        else s.QualityDto(
            inliers=e.quality.inliers,
            reprojection_px=e.quality.median_reprojection_px,
            coverage=e.quality.coverage,
            uncertainty_m=e.quality.uncertainty_m,
        ),
        look_at=None if e.look_at is None else geo(e.look_at),
        t=e.t,
    )


def track(t: FlightTrack) -> s.TrackDto:
    return s.TrackDto(
        samples=[estimate(x) for x in t.samples],
        breaks=list(t.breaks),
        duration_s=t.duration_s,
        length_m=t.length_m(),
    )


def result(r: LocalizationResult) -> s.ResultDto:
    return s.ResultDto(
        photo=None if r.photo is None else estimate(r.photo),
        track=None if r.track is None else track(r.track),
        warnings=list(r.warnings),
        attributions=list(r.attributions),
    )


def region(r: Region) -> s.RegionDto:
    return s.RegionDto(
        center=geo(r.center), radius_m=r.radius_m, label=r.label, source=r.source.value, confidence=r.confidence
    )


def place(p: Place) -> s.PlaceDto:
    return s.PlaceDto(
        label=p.label, detail=p.detail, center=geo(p.center), radius_m=p.radius_m, is_landmark=p.is_landmark
    )


def image_url(job_id: str, ref: str) -> str:
    kind, _, name = ref.partition(":")
    return f"/api/media/{name}" if kind == "media" else f"/api/jobs/{job_id}/artifacts/{name}"


def clip(c: Clip) -> s.ClipDto:
    return s.ClipDto(start_s=c.start_s, end_s=c.end_s)


def input_request(
    job_id: str, req: InputRequest
) -> s.ChooseClipRequestDto | s.ChooseRegionRequestDto | s.PairPointsRequestDto:
    if isinstance(req, ChooseClipRequest):
        return s.ChooseClipRequestDto(
            question=req.question,
            video_url=image_url(job_id, req.video_ref),
            duration_s=req.duration_s,
            takes=list(req.takes),
            suggested=None if req.suggested is None else clip(req.suggested),
        )
    if isinstance(req, ChooseRegionRequest):
        return s.ChooseRegionRequestDto(question=req.question, candidates=[region(c) for c in req.candidates])
    return s.PairPointsRequestDto(
        question=req.question,
        image_url=image_url(job_id, req.image_ref),
        image_width=req.image_size[0],
        image_height=req.image_size[1],
        region=region(req.region),
        suggestions=[s.SuggestionDto(pixel=x.pixel, world=geo(x.world), score=x.score) for x in req.suggestions],
        min_pairs=req.min_pairs,
    )


def job(j: Job) -> s.JobDto:
    meta = j.context.metadata
    return s.JobDto(
        id=j.id,
        status=j.status.value,
        stage=j.stage.value,
        created_at=j.created_at,
        updated_at=j.updated_at,
        media=None
        if j.media is None
        else s.MediaDto(
            id=j.media.media_id,
            kind=j.media.kind.value,
            filename=j.media.filename,
            url=f"/api/media/{j.media.media_id}",
        ),
        source_url=j.options.source_url,
        hint=j.options.hint,
        allow_ai=j.options.allow_ai,
        clip=None if j.options.clip is None else clip(j.options.clip),
        capture=None
        if meta is None
        else s.CaptureDto(
            make=meta.make,
            model=meta.model,
            captured_at=meta.captured_at,
            has_gps=meta.has_position,
            has_telemetry=meta.has_track,
        ),
        pending_input=None if j.pending_input is None else input_request(j.id, j.pending_input),
        result=None if j.result is None else result(j.result),
        error=None if j.error is None else s.ErrorDto(code=j.error.code, message=j.error.message),
        events=[
            s.EventDto(seq=e.seq, at=e.at, stage=e.stage.value, kind=e.kind.value, message=e.message, data=e.data)
            for e in j.events
        ],
        artifacts={name: f"/api/jobs/{j.id}/artifacts/{ref}" for name, ref in j.context.artifacts.items()},
    )


def answer(dto: s.ClipAnswerDto | s.RegionAnswerDto | s.PointPairsAnswerDto) -> InputAnswer:
    if isinstance(dto, s.ClipAnswerDto):
        return ClipAnswer(Clip(dto.start_s, dto.end_s))
    if isinstance(dto, s.RegionAnswerDto):
        g = Geodetic(dto.center.lat, dto.center.lon, dto.center.height)
        return RegionAnswer(Region(g, dto.radius_m, dto.label, RegionSource.USER_PIN, 1.0))
    pairs = tuple(
        PointPair((p.pixel[0], p.pixel[1]), Geodetic(p.world.lat, p.world.lon, p.world.height)) for p in dto.pairs
    )
    return PointPairsAnswer(pairs)
