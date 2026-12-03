"""FastAPI application: routes, error mapping, SSE. No business logic lives here."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, FastAPI, File, Form, Query, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sse_starlette.sse import EventSourceResponse

from locator.app.coarse.search_places_service import SearchPlacesService
from locator.app.jobs.cancel_job_service import CancelJobService
from locator.app.jobs.create_job_service import CreateJobService
from locator.app.jobs.get_job_service import GetJobService
from locator.app.jobs.port.media_store import MediaStore, StoredMedia
from locator.app.jobs.submit_input_service import SubmitInputService
from locator.core.errors import AppError, ConflictError, InvalidInputError, NotFoundError
from locator.domain.job.job import JobOptions
from locator.domain.media.clip import Clip
from locator.i12e.events.memory_broker import MemoryJobBroker
from locator.i12e.transport.http import mappers
from locator.i12e.transport.http import schemas as s


@dataclass(frozen=True, slots=True)
class HttpDeps:
    create_job: CreateJobService
    get_job: GetJobService
    submit_input: SubmitInputService
    cancel_job: CancelJobService
    media: MediaStore
    broker: MemoryJobBroker
    config: s.ConfigDto
    max_upload_bytes: int
    cors_origins: list[str]
    search_places: SearchPlacesService | None = None
    demo_dir: Path | None = None
    client_dist: Path | None = None
    on_shutdown: Callable[[], None] | None = None


_TERMINAL = ("done", "failed", "cancelled")


def _status_for(exc: AppError) -> int:
    if isinstance(exc, NotFoundError):
        return 404
    if isinstance(exc, ConflictError):
        return 409
    if isinstance(exc, InvalidInputError):
        return 400
    return 500


def create_http_app(deps: HttpDeps) -> FastAPI:
    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        yield
        if deps.on_shutdown is not None:
            deps.on_shutdown()

    app = FastAPI(
        title="Drone Locator API",
        version="0.1.0",
        docs_url="/api/docs",
        openapi_url="/api/openapi.json",
        lifespan=lifespan,
    )
    app.add_middleware(
        CORSMiddleware, allow_origins=deps.cors_origins, allow_methods=["GET", "POST"], allow_headers=["*"]
    )

    @app.exception_handler(AppError)
    async def app_error(_: Request, exc: AppError) -> JSONResponse:
        return JSONResponse({"code": exc.code, "message": exc.message}, status_code=_status_for(exc))

    @app.exception_handler(RequestValidationError)
    async def validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
        first = exc.errors()[0] if exc.errors() else {}
        where = ".".join(str(p) for p in first.get("loc", ()) if p != "body")
        return JSONResponse(
            {"code": "invalid_request", "message": f"{where}: {first.get('msg', 'invalid request')}".strip(": ")},
            status_code=422,
        )

    api = APIRouter(prefix="/api")

    @api.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @api.get("/config", response_model=s.ConfigDto)
    def config() -> s.ConfigDto:
        return deps.config

    @api.get("/places", response_model=list[s.PlaceDto])
    def search_places(
        q: Annotated[str, Query(max_length=200, description="A place name: a city, a landmark, an address")],
        limit: Annotated[int, Query(ge=1, le=8)] = 5,
    ) -> list[s.PlaceDto]:
        if deps.search_places is None:
            return []
        return [mappers.place(p) for p in deps.search_places.execute(q, limit)]

    @api.post("/jobs", response_model=s.JobDto, status_code=201)
    def create_upload_job(
        file: Annotated[UploadFile, File(description="A photo or video")],
        sidecar: Annotated[UploadFile | None, File(description="Optional DJI .SRT flight log")] = None,
        hint: Annotated[str | None, Form(max_length=200)] = None,
        allow_ai: Annotated[bool, Form(alias="allowAi")] = True,
        refine_gps: Annotated[bool, Form(alias="refineGps")] = False,
        clip_start: Annotated[
            float | None, Form(alias="clipStart", ge=0, description="Video only: where the flight to locate starts (s)")
        ] = None,
        clip_end: Annotated[
            float | None, Form(alias="clipEnd", gt=0, description="Video only: where it ends (s); omit for the end")
        ] = None,
    ) -> s.JobDto:
        # Validate the clip before storing anything: a bad range must not leave an orphaned upload.
        clip = Clip(clip_start or 0.0, clip_end) if clip_start is not None or clip_end is not None else None
        media = _store(deps, file)
        sidecars: list[StoredMedia] = [_store(deps, sidecar)] if sidecar is not None and sidecar.filename else []
        options = JobOptions(hint=(hint or "").strip() or None, allow_ai=allow_ai, refine_gps=refine_gps, clip=clip)
        return mappers.job(deps.create_job.execute(media, sidecars, options))

    @api.post("/jobs/link", response_model=s.JobDto, status_code=201)
    def create_link_job(body: s.CreateLinkJobDto) -> s.JobDto:
        if not deps.config.youtube:
            raise InvalidInputError("links are disabled on this server; upload the file instead")
        options = JobOptions(hint=body.hint, allow_ai=body.allow_ai, source_url=body.url)
        return mappers.job(deps.create_job.execute(None, [], options))

    @api.get("/jobs/{job_id}", response_model=s.JobDto)
    def get_job(job_id: str) -> s.JobDto:
        return mappers.job(deps.get_job.execute(job_id))

    @api.get("/jobs/{job_id}/events")
    async def job_events(job_id: str, request: Request) -> EventSourceResponse:
        subscription = deps.broker.subscribe(job_id)  # before reading, so nothing slips through
        try:
            initial = mappers.job(deps.get_job.execute(job_id)).model_dump(mode="json", by_alias=True)
        except AppError:
            subscription.close()
            raise

        async def stream() -> AsyncIterator[dict[str, Any]]:
            async with subscription:
                yield {"event": "job", "data": json.dumps(initial)}
                if initial["status"] in _TERMINAL:
                    return
                async for snapshot in subscription:
                    if await request.is_disconnected():
                        break
                    yield {"event": "job", "data": json.dumps(snapshot)}
                    if snapshot["status"] in _TERMINAL:
                        break

        return EventSourceResponse(stream(), ping=15)

    @api.post("/jobs/{job_id}/input", response_model=s.JobDto)
    def submit_input(job_id: str, body: s.InputAnswerDto) -> s.JobDto:
        return mappers.job(deps.submit_input.execute(job_id, mappers.answer(body)))

    @api.post("/jobs/{job_id}/cancel", response_model=s.JobDto)
    def cancel_job(job_id: str) -> s.JobDto:
        return mappers.job(deps.cancel_job.execute(job_id))

    @api.get("/jobs/{job_id}/artifacts/{name}")
    def artifact(job_id: str, name: str) -> FileResponse:
        path = deps.media.artifact_path(job_id, name)
        if path is None:
            raise NotFoundError("no such artifact")
        return FileResponse(path, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=3600"})

    @api.get("/media/{media_id}")
    def media(media_id: str) -> FileResponse:
        stored = deps.media.get(media_id)
        if stored is None:
            raise NotFoundError("no such media (it may have expired)")
        return FileResponse(
            stored.path,
            media_type=stored.content_type,
            filename=stored.filename,
            headers={"Cache-Control": "private, max-age=3600"},
        )

    app.include_router(api)
    if deps.demo_dir is not None:
        app.mount("/api/demo", StaticFiles(directory=deps.demo_dir), name="demo")
    if deps.client_dist is not None and deps.client_dist.is_dir():
        app.mount("/", StaticFiles(directory=deps.client_dist, html=True), name="client")
    return app


def _store(deps: HttpDeps, upload: UploadFile) -> StoredMedia:
    filename = upload.filename or "upload"
    return deps.media.save_upload(filename, upload.content_type or "", upload.file, deps.max_upload_bytes)
