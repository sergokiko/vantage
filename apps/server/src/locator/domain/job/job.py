"""The localization job: a resumable state machine around the detection cascade.

    queued ──start──▶ running ──succeed──▶ done
       ▲                │  └──fail──▶ failed
       │              ask
       │                ▼
       └──answer── awaiting_input        (any non-terminal) ──cancel──▶ cancelled

``stage`` names the cascade step that is running, or that runs next after an answer.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import datetime
from enum import StrEnum
from typing import Any

from locator.core.errors import ConflictError, InvalidInputError
from locator.domain.job.input_request import (
    ANSWER_FOR_REQUEST,
    ChooseClipRequest,
    ClipAnswer,
    InputAnswer,
    InputRequest,
    PairPointsRequest,
    PointPairsAnswer,
    RegionAnswer,
)
from locator.domain.localization.region import Region
from locator.domain.localization.result import FlightTrack, LocalizationResult, PoseEstimate
from locator.domain.localization.view_hints import ViewHints
from locator.domain.media.capture import CaptureMetadata, MediaKind
from locator.domain.media.clip import MIN_CLIP_S, Clip


class JobStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    AWAITING_INPUT = "awaiting_input"
    DONE = "done"
    FAILED = "failed"
    CANCELLED = "cancelled"

    @property
    def is_terminal(self) -> bool:
        return self in (JobStatus.DONE, JobStatus.FAILED, JobStatus.CANCELLED)


class Stage(StrEnum):
    INGEST = "ingest"
    METADATA = "metadata"
    COARSE = "coarse"
    FINE = "fine"
    TRACK = "track"
    VERIFY = "verify"


class EventKind(StrEnum):
    STARTED = "started"
    PROGRESS = "progress"
    EVIDENCE = "evidence"
    COMPLETED = "completed"
    SKIPPED = "skipped"
    WARNING = "warning"
    ASKED = "asked"
    ANSWERED = "answered"
    FAILED = "failed"


class InvalidTransitionError(ConflictError):
    code = "invalid_transition"


class AnswerMismatchError(InvalidInputError):
    code = "answer_mismatch"


@dataclass(frozen=True, slots=True)
class JobEvent:
    seq: int
    at: datetime
    stage: Stage
    kind: EventKind
    message: str
    data: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class JobError:
    code: str
    message: str


@dataclass(frozen=True, slots=True)
class MediaRef:
    media_id: str
    kind: MediaKind
    filename: str
    sidecar_ids: tuple[str, ...] = ()  # e.g. a DJI .SRT uploaded next to the video


@dataclass(frozen=True, slots=True)
class JobOptions:
    hint: str | None = None
    allow_ai: bool = True
    refine_gps: bool = False
    source_url: str | None = None  # YouTube link, when the media came from one
    clip: Clip | None = None  # the part of a video to locate; None: not chosen yet


@dataclass(slots=True)
class JobContext:
    """What earlier stages learned; survives a pause for user input."""

    metadata: CaptureMetadata | None = None
    region: Region | None = None
    region_answer: RegionAnswer | None = None
    pairs_answer: PointPairsAnswer | None = None
    text_clues: tuple[str, ...] = ()
    estimate: PoseEstimate | None = None  # photo pose awaiting verification
    track: FlightTrack | None = None  # video track awaiting verification
    keyframe: str | None = None  # path of the frame a video is anchored on
    pairs_request: PairPointsRequest | None = None  # the pairing question asked; asked again if its pairs fail
    warnings: tuple[str, ...] = ()
    view_hints: ViewHints = field(default_factory=ViewHints)  # where a vision model thinks the camera stood
    # Set while `region` is only the likeliest suggestion being tried: if matching fails there,
    # these are offered to the user instead of point pairing.
    tentative_candidates: tuple[Region, ...] = ()
    artifacts: dict[str, str] = field(default_factory=dict)  # name -> artifact name (debug renders etc.)

    def warn(self, *messages: str) -> None:
        self.warnings = tuple(dict.fromkeys((*self.warnings, *messages)))


@dataclass(slots=True)
class Job:
    id: str
    media: MediaRef | None
    options: JobOptions
    created_at: datetime
    updated_at: datetime
    status: JobStatus = JobStatus.QUEUED
    stage: Stage = Stage.METADATA
    context: JobContext = field(default_factory=JobContext)
    pending_input: InputRequest | None = None
    result: LocalizationResult | None = None
    error: JobError | None = None
    events: list[JobEvent] = field(default_factory=list)

    @staticmethod
    def create(job_id: str, media: MediaRef | None, options: JobOptions, now: datetime) -> Job:
        stage = Stage.INGEST if media is None else Stage.METADATA
        if media is None and options.source_url is None:
            raise InvalidInputError("a job needs either uploaded media or a source URL")
        return Job(id=job_id, media=media, options=options, created_at=now, updated_at=now, stage=stage)

    # ---- transitions ---------------------------------------------------
    def start(self, now: datetime) -> None:
        self._require(JobStatus.QUEUED, action="start")
        self.status = JobStatus.RUNNING
        self.updated_at = now

    def enter(self, stage: Stage, now: datetime) -> JobEvent:
        self._require(JobStatus.RUNNING, action="enter a stage")
        self.stage = stage
        return self.log(EventKind.STARTED, f"{stage.value} started", now)

    def attach_media(self, media: MediaRef, now: datetime) -> None:
        self._require(JobStatus.RUNNING, action="attach media")
        if self.media is not None:
            raise InvalidTransitionError("media is already attached")
        self.media = media
        self.updated_at = now

    def ask(self, request: InputRequest, now: datetime) -> JobEvent:
        self._require(JobStatus.RUNNING, action="ask for input")
        self.status = JobStatus.AWAITING_INPUT
        self.pending_input = request
        return self.log(EventKind.ASKED, request.question, now, {"request": request.kind})

    def answer(self, answer: InputAnswer, now: datetime) -> JobEvent:
        self._require(JobStatus.AWAITING_INPUT, action="answer")
        assert self.pending_input is not None
        expected = ANSWER_FOR_REQUEST[self.pending_input.kind]
        if answer.kind != expected:
            raise AnswerMismatchError(f"expected a {expected} answer, got {answer.kind}")
        if isinstance(answer, ClipAnswer):
            asked = self.pending_input
            if isinstance(asked, ChooseClipRequest) and not answer.clip.fits(asked.duration_s):
                raise InvalidInputError(
                    f"the chosen part must lie inside the video ({asked.duration_s:.0f} s) "
                    f"and be at least {MIN_CLIP_S:.0f} s long"
                )
            self.options = replace(self.options, clip=answer.clip)
        elif isinstance(answer, RegionAnswer):
            self.context.region_answer = answer
            self.context.region = answer.region
            self.context.tentative_candidates = ()
        else:
            self.context.pairs_answer = answer
        self.pending_input = None
        self.status = JobStatus.QUEUED
        return self.log(EventKind.ANSWERED, f"received {answer.kind.replace('_', ' ')}", now)

    def succeed(self, result: LocalizationResult, now: datetime) -> JobEvent:
        self._require(JobStatus.RUNNING, action="complete")
        self.result = result
        self.status = JobStatus.DONE
        return self.log(EventKind.COMPLETED, "localization finished", now)

    def fail(self, code: str, message: str, now: datetime) -> JobEvent:
        if self.status.is_terminal:
            raise InvalidTransitionError(f"job is already {self.status.value}")
        self.status = JobStatus.FAILED
        self.error = JobError(code, message)
        self.pending_input = None
        return self.log(EventKind.FAILED, message, now, {"code": code})

    def cancel(self, now: datetime) -> JobEvent:
        if self.status.is_terminal:
            raise InvalidTransitionError(f"job is already {self.status.value}")
        self.status = JobStatus.CANCELLED
        self.pending_input = None
        return self.log(EventKind.FAILED, "cancelled by user", now, {"code": "cancelled"})

    # ---- events --------------------------------------------------------
    def log(self, kind: EventKind, message: str, now: datetime, data: dict[str, Any] | None = None) -> JobEvent:
        event = JobEvent(len(self.events) + 1, now, self.stage, kind, message, data or {})
        self.events.append(event)
        self.updated_at = now
        return event

    def _require(self, status: JobStatus, *, action: str) -> None:
        if self.status is not status:
            raise InvalidTransitionError(f"cannot {action} while {self.status.value}")
