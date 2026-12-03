"""Hand-written fakes, one per port (the reference project's ``__mock__`` convention)."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, BinaryIO

import numpy as np
from numpy.typing import NDArray

from locator.app.coarse.port.geo_guesser import GeoGuess
from locator.app.coarse.port.geocoder import Place
from locator.app.jobs.port.media_store import StoredMedia
from locator.domain.geo.frames import Geodetic
from locator.domain.job.job import Job
from locator.domain.media.capture import CaptureMetadata, TelemetrySample


class FakeClock:
    def __init__(self) -> None:
        self.t = datetime(2026, 11, 30, 12, tzinfo=UTC)

    def now(self) -> datetime:
        self.t += timedelta(seconds=1)
        return self.t


class FakeJobStore:
    def __init__(self) -> None:
        self.jobs: dict[str, Job] = {}
        self.saves = 0

    def save(self, job: Job) -> None:
        self.saves += 1
        self.jobs[job.id] = job

    def get(self, job_id: str) -> Job | None:
        return self.jobs.get(job_id)

    def recent(self, limit: int = 20) -> list[Job]:
        return list(self.jobs.values())[-limit:]

    def fail_interrupted(self, now: datetime) -> int:
        return 0


class FakeEvents:
    def __init__(self) -> None:
        self.published: list[tuple[str, str]] = []

    def publish(self, job: Job) -> None:
        self.published.append((job.id, job.status.value))


class FakeRunner:
    def __init__(self) -> None:
        self.submitted: list[str] = []
        self.cancelled: list[str] = []
        self.running: set[str] = set()

    def submit(self, job_id: str) -> None:
        self.submitted.append(job_id)

    def cancel(self, job_id: str) -> bool:
        self.cancelled.append(job_id)
        return job_id in self.running


class FakeMediaStore:
    def __init__(self, root: Path, image: NDArray[np.uint8] | None = None) -> None:
        self.root = root
        self.image = image if image is not None else np.zeros((300, 400, 3), dtype=np.uint8)
        self.items: dict[str, StoredMedia] = {}
        self.artifacts: dict[tuple[str, str], NDArray[np.uint8]] = {}

    def add(self, media_id: str, filename: str, content_type: str = "image/jpeg") -> StoredMedia:
        path = self.root / filename
        path.write_bytes(b"x")
        stored = StoredMedia(media_id, filename, content_type, 1, path)
        self.items[media_id] = stored
        return stored

    def save_upload(self, filename: str, content_type: str, stream: BinaryIO, max_bytes: int) -> StoredMedia:
        return self.add(f"med_{len(self.items):016d}", filename, content_type)

    def adopt_file(self, source: Path, filename: str, content_type: str) -> StoredMedia:
        return self.add(f"med_{len(self.items):016d}", filename, content_type)

    def get(self, media_id: str) -> StoredMedia | None:
        return self.items.get(media_id)

    def load_image(self, path: Path, max_side: int | None = None) -> NDArray[np.uint8]:
        return self.image

    def save_artifact(self, job_id: str, name: str, image: NDArray[np.uint8]) -> str:
        self.artifacts[(job_id, name)] = image
        return f"{name}.jpg"

    def artifact_path(self, job_id: str, name: str) -> Path | None:
        return None

    def work_dir(self, job_id: str) -> Path:
        path = self.root / job_id
        path.mkdir(exist_ok=True)
        return path

    def purge_expired(self, now: datetime) -> int:
        return 0


@dataclass
class FakeMetadataReader:
    metadata: CaptureMetadata = field(default_factory=CaptureMetadata)

    def read(self, path: Path) -> CaptureMetadata:
        return self.metadata


@dataclass
class FakeTelemetryReader:
    samples: tuple[TelemetrySample, ...] = ()

    def read(self, path: Path) -> tuple[TelemetrySample, ...]:
        return self.samples


@dataclass
class FakeGeoid:
    n: float = 45.0

    def undulation(self, lat: float, lon: float) -> float:
        return self.n


@dataclass
class FakeGeocoder:
    places: dict[str, list[Place]] = field(default_factory=dict)
    queries: list[str] = field(default_factory=list)

    def search(self, query: str, near: Geodetic | None = None, limit: int = 3) -> list[Place]:
        self.queries.append(query)
        for key, found in self.places.items():
            if key.lower() in query.lower():
                return found[:limit]
        return []


@dataclass
class FakeGeoGuesser:
    answer: GeoGuess | Exception
    calls: list[tuple[int, tuple[str, ...]]] = field(default_factory=list)

    def guess(self, images: Sequence[NDArray[np.uint8]], context: Sequence[str]) -> GeoGuess:
        self.calls.append((len(images), tuple(context)))
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer


@dataclass
class StubService:
    """Stands in for a concrete app service whose own logic is tested elsewhere."""

    result: Any = None
    raises: Exception | None = None
    calls: list[tuple[tuple[Any, ...], dict[str, Any]]] = field(default_factory=list)
    then: Callable[[], None] | None = None

    def execute(self, *args: Any, **kwargs: Any) -> Any:
        self.calls.append((args, kwargs))
        if self.then is not None:
            self.then()
        if self.raises is not None:
            raise self.raises
        return self.result


@dataclass
class StubFine(StubService):
    """Stands in for LocalizeImageService: both entry points answer with ``result``; ``methods``
    records which one each call used."""

    methods: list[str] = field(default_factory=list)

    def anchor(self, *args: Any, **kwargs: Any) -> Any:
        self.methods.append("anchor")
        return self.execute(*args, **kwargs)

    def refine(self, *args: Any, **kwargs: Any) -> Any:
        self.methods.append("refine")
        return self.execute(*args, **kwargs)
