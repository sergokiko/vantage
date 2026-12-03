"""Wire format of the HTTP API (camelCase JSON). Separate from the domain on purpose:
the frontend gets exactly what it renders (geodetic + ECEF direction/up vectors, so
Cesium never re-derives orientation from angles)."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field
from pydantic.alias_generators import to_camel
from pydantic_core import PydanticCustomError

from locator.i12e.transport.http.youtube_link import youtube_video_url


class Dto(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True, frozen=True)


class GeoPointDto(Dto):
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)
    height: float = 0.0


class PoseDto(Dto):
    position: GeoPointDto
    ecef: tuple[float, float, float]
    direction: tuple[float, float, float]  # unit view direction, ECEF
    up: tuple[float, float, float]  # unit image-up, ECEF
    heading: float
    pitch: float
    roll: float
    hfov: float
    vfov: float
    image_width: int
    image_height: int


class AltitudeDto(Dto):
    ellipsoid_m: float
    msl_m: float | None
    ground_m: float | None
    agl_m: float | None


class QualityDto(Dto):
    inliers: int
    reprojection_px: float
    coverage: float
    uncertainty_m: float | None


class ConfidenceDto(Dto):
    level: Literal["high", "medium", "low"]
    label: str
    reasons: list[str]


class EstimateDto(Dto):
    pose: PoseDto
    provenance: str
    confidence: ConfidenceDto
    altitude: AltitudeDto | None
    quality: QualityDto | None
    look_at: GeoPointDto | None
    t: float | None


class TrackDto(Dto):
    samples: list[EstimateDto]
    breaks: list[int] = Field(
        description="indices of samples that start a new take (an edited video); never interpolate across one"
    )
    duration_s: float
    length_m: float


class ResultDto(Dto):
    photo: EstimateDto | None
    track: TrackDto | None
    warnings: list[str]
    attributions: list[str]


class RegionDto(Dto):
    center: GeoPointDto
    radius_m: float
    label: str
    source: str
    confidence: float


class PlaceDto(Dto):
    """A place-search hit: where to fly the map, and whether it is precise enough to pin."""

    label: str
    detail: str = Field(description="The rest of the address, to tell same-named places apart")
    center: GeoPointDto
    radius_m: float
    is_landmark: bool


class ClipDto(Dto):
    start_s: float = Field(ge=0)
    end_s: float | None = Field(default=None, gt=0, description="None: to the end of the video")


class ChooseClipRequestDto(Dto):
    kind: Literal["choose_clip"] = "choose_clip"
    question: str
    video_url: str
    duration_s: float
    takes: list[tuple[float, float]] = Field(description="Continuous takes (start, end) between the cuts found")
    suggested: ClipDto | None


class ChooseRegionRequestDto(Dto):
    kind: Literal["choose_region"] = "choose_region"
    question: str
    candidates: list[RegionDto]


class SuggestionDto(Dto):
    pixel: tuple[float, float]
    world: GeoPointDto
    score: float


class PairPointsRequestDto(Dto):
    kind: Literal["pair_points"] = "pair_points"
    question: str
    image_url: str
    image_width: int
    image_height: int
    region: RegionDto
    suggestions: list[SuggestionDto]
    min_pairs: int


InputRequestDto = Annotated[
    ChooseClipRequestDto | ChooseRegionRequestDto | PairPointsRequestDto, Field(discriminator="kind")
]


class EventDto(Dto):
    seq: int
    at: datetime
    stage: str
    kind: str
    message: str
    data: dict[str, Any]


class MediaDto(Dto):
    id: str
    kind: Literal["photo", "video"]
    filename: str
    url: str


class ErrorDto(Dto):
    code: str
    message: str


class CaptureDto(Dto):
    make: str | None
    model: str | None
    captured_at: datetime | None
    has_gps: bool
    has_telemetry: bool
    intrinsics_note: str | None = None


class JobDto(Dto):
    id: str
    status: Literal["queued", "running", "awaiting_input", "done", "failed", "cancelled"]
    stage: str
    created_at: datetime
    updated_at: datetime
    media: MediaDto | None
    source_url: str | None
    hint: str | None
    allow_ai: bool
    clip: ClipDto | None = Field(description="The part of the video being located; None: not chosen yet")
    capture: CaptureDto | None
    pending_input: InputRequestDto | None
    result: ResultDto | None
    error: ErrorDto | None
    events: list[EventDto]
    artifacts: dict[str, str]


# ---------------------------------------------------------------- requests
def _youtube_video(url: str) -> str:
    canonical = youtube_video_url(url)
    if canonical is None:
        raise PydanticCustomError(
            "youtube_video_link",
            "only YouTube video links can be fetched (youtube.com/watch?v=…, youtu.be/… or youtube.com/shorts/…); "
            "upload other videos as a file",
        )
    return canonical


class CreateLinkJobDto(Dto):
    # Never handed to the downloader as sent: only the canonical link to the same YouTube video (SSRF).
    url: Annotated[str, Field(min_length=8, max_length=500, pattern=r"^https?://"), AfterValidator(_youtube_video)]
    hint: str | None = Field(default=None, max_length=200)
    allow_ai: bool = True


class ClipAnswerDto(Dto):
    kind: Literal["clip"] = "clip"
    start_s: float = Field(ge=0)
    end_s: float | None = Field(default=None, gt=0, description="None: to the end of the video")


class RegionAnswerDto(Dto):
    kind: Literal["region"] = "region"
    center: GeoPointDto
    radius_m: float = Field(default=400.0, gt=10, le=50_000)
    label: str = Field(default="your pin", max_length=200)


class PointPairDto(Dto):
    pixel: tuple[float, float]
    world: GeoPointDto


class PointPairsAnswerDto(Dto):
    kind: Literal["point_pairs"] = "point_pairs"
    pairs: list[PointPairDto] = Field(min_length=4, max_length=40)


InputAnswerDto = Annotated[ClipAnswerDto | RegionAnswerDto | PointPairsAnswerDto, Field(discriminator="kind")]


class TilesetConfigDto(Dto):
    kind: str
    url: str | None = None
    google_api_key: str | None = None
    ion_token: str | None = None


class SampleDto(Dto):
    id: str
    title: str
    description: str
    files: list[str]  # URLs; the first is the media file, then any sidecars
    truth: GeoPointDto | None = None  # demo ground truth, to show the real error


class ConfigDto(Dto):
    tileset: TilesetConfigDto
    ai_geolocation: bool
    ai_provider: str | None
    youtube: bool
    max_upload_mb: int
    demo: bool
    place_search: bool = Field(default=False, description="GET /api/places can answer")
    samples: list[SampleDto] = []
