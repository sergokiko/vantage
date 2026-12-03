"""Link jobs fetch one YouTube video and nothing else (SSRF).

POST /api/jobs/link took any http(s) URL and yt-dlp's Generic extractor fetched it: a link to
http://169.254.169.254/... or a LAN address made the server request it from inside the network,
and a media file found there was stored and served back.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from locator.app.jobs.cancel_job_service import CancelJobService
from locator.app.jobs.create_job_service import CreateJobService
from locator.app.jobs.get_job_service import GetJobService
from locator.app.jobs.submit_input_service import SubmitInputService
from locator.i12e.events.memory_broker import MemoryJobBroker
from locator.i12e.transport.http import mappers
from locator.i12e.transport.http.app import HttpDeps, create_http_app
from locator.i12e.transport.http.schemas import ConfigDto, TilesetConfigDto
from locator.i12e.transport.http.youtube_link import youtube_video_url
from tests.fakes import FakeClock, FakeEvents, FakeJobStore, FakeMediaStore, FakeRunner

VIDEO = "https://www.youtube.com/watch?v=k7Fd2pQx9Lm"


@pytest.mark.parametrize(
    "link",
    [
        "https://www.youtube.com/watch?v=k7Fd2pQx9Lm",
        "http://youtube.com/watch?v=k7Fd2pQx9Lm&t=42s",
        "https://m.youtube.com/watch?v=k7Fd2pQx9Lm",
        "https://music.youtube.com/watch?v=k7Fd2pQx9Lm",
        "https://WWW.YouTube.com/watch?v=k7Fd2pQx9Lm",
        "https://www.youtube.com/watch?v=k7Fd2pQx9Lm&list=PLx7Hq2",  # opened from a playlist: just the video
        "https://youtu.be/k7Fd2pQx9Lm",
        "https://youtu.be/k7Fd2pQx9Lm?si=Qw8pZr3",  # the share button's link
        "https://www.youtube.com/shorts/k7Fd2pQx9Lm",
        "https://www.youtube.com/live/k7Fd2pQx9Lm?feature=share",
        "https://www.youtube.com/embed/k7Fd2pQx9Lm",
        "https://www.youtube-nocookie.com/embed/k7Fd2pQx9Lm",
        "https://www.youtube.com:443/watch?v=k7Fd2pQx9Lm",
        "  https://youtu.be/k7Fd2pQx9Lm  ",
    ],
)
def test_a_youtube_video_link_becomes_its_canonical_watch_url(link: str) -> None:
    assert youtube_video_url(link) == VIDEO


@pytest.mark.parametrize(
    "link",
    [
        "http://169.254.169.254/latest/meta-data/",  # cloud metadata
        "http://10.0.0.5/internal/report.mp4",
        "http://localhost:8000/api/media/med_1",
        "http://127.0.0.1/watch?v=k7Fd2pQx9Lm",
        "http://[::1]/watch?v=k7Fd2pQx9Lm",
        "https://youtube.com@10.0.0.5/watch?v=k7Fd2pQx9Lm",  # credentials trick: the host is 10.0.0.5
        "https://user:pass@www.youtube.com/watch?v=k7Fd2pQx9Lm",
        "https://www.youtube.com:8080/watch?v=k7Fd2pQx9Lm",
        "https://www.youtube.com:notaport/watch?v=k7Fd2pQx9Lm",
        "https://youtube.com.evil.example/watch?v=k7Fd2pQx9Lm",
        "https://evil.example/?u=https://youtu.be/k7Fd2pQx9Lm",
        "https://vimeo.com/123456789",
        "https://yewtu.be/watch?v=k7Fd2pQx9Lm",  # yt-dlp would take it; we do not need to
        "ftp://youtube.com/watch?v=k7Fd2pQx9Lm",
        "https://www.youtube.com/playlist?list=PLx7Hq2",
        "https://www.youtube.com/@somechannel",
        "https://www.youtube.com/watch?v=short",
        "https://www.youtube.com/watch?v=k7Fd2pQx9Lm%2F..%2F",
        "https://youtu.be/k7Fd2pQx9Lm/extra",
        "not a link",
    ],
)
def test_anything_else_is_refused(link: str) -> None:
    assert youtube_video_url(link) is None


@pytest.fixture
def client(tmp_path: Path) -> TestClient:
    store, runner, events, clock = FakeJobStore(), FakeRunner(), FakeEvents(), FakeClock()
    deps = HttpDeps(
        create_job=CreateJobService(store, runner, events, clock),
        get_job=GetJobService(store),
        submit_input=SubmitInputService(store, runner, events, clock),
        cancel_job=CancelJobService(store, runner, events, clock),
        media=FakeMediaStore(tmp_path),
        broker=MemoryJobBroker(lambda job: mappers.job(job).model_dump(mode="json", by_alias=True)),
        config=ConfigDto(
            tileset=TilesetConfigDto(kind="none"),
            ai_geolocation=False,
            ai_provider=None,
            youtube=True,
            max_upload_mb=10,
            demo=False,
        ),
        max_upload_bytes=10 * 1024**2,
        cors_origins=[],
    )
    return TestClient(create_http_app(deps))


def test_the_job_keeps_only_the_canonical_link(client: TestClient) -> None:
    response = client.post("/api/jobs/link", json={"url": "https://youtu.be/k7Fd2pQx9Lm?si=Qw8pZr3"})
    assert response.status_code == 201
    assert response.json()["sourceUrl"] == VIDEO


@pytest.mark.parametrize("url", ["http://169.254.169.254/latest/meta-data/", "http://10.0.0.5/internal/report.mp4"])
def test_an_internal_address_is_refused_before_any_job_exists(client: TestClient, url: str) -> None:
    response = client.post("/api/jobs/link", json={"url": url})
    assert response.status_code == 422
    body = response.json()
    assert body["code"] == "invalid_request"
    assert body["message"].startswith("url: only YouTube video links can be fetched")  # shown as is in the panel
