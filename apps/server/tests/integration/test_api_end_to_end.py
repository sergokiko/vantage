"""The whole backend through its HTTP API, in demo mode (synthetic city, no keys).

Covers the main journeys: a DJI photo with GPS, a DJI video with an SRT flight log (the
user first chooses the flight to locate), and a photo without metadata that needs a user
pin and then auto-matches.
"""

from __future__ import annotations

import json
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from locator.domain.geo.frames import Geodetic, haversine_m
from locator.i12e.config.settings import Settings
from locator.i12e.geoid.pyproj.pyproj_geoid import PyprojGeoid
from locator.i12e.telemetry.srt.dji_srt_reader import DjiSrtReader
from locator.i12e.tiles.synthetic.demo_media import write_demo_media
from locator.root.container import GEOID_DIR, build_container

pytestmark = pytest.mark.slow


@pytest.fixture(scope="module")
def media(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, dict[str, Any]]:
    out = tmp_path_factory.mktemp("demo media")  # a space in the path on purpose
    truth = write_demo_media(out, PyprojGeoid(GEOID_DIR), video_seconds=4.0, fps=5)
    return out, truth


@pytest.fixture(scope="module")
def client(tmp_path_factory: pytest.TempPathFactory) -> Iterator[TestClient]:
    settings = Settings(demo=True, data_dir=tmp_path_factory.mktemp("var"), youtube_enabled=False, geocoder="none")
    container = build_container(settings)
    with TestClient(container.app) as c:
        yield c


def _wait(client: TestClient, job_id: str, until: set[str], timeout: float = 240.0) -> dict[str, Any]:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        job: dict[str, Any] = client.get(f"/api/jobs/{job_id}").json()
        if job["status"] in until:
            return job
        time.sleep(0.3)
    raise AssertionError(f"job {job_id} stuck in {job['status']}: {job['events'][-3:]}")


def _upload(client: TestClient, path: Path, sidecar: Path | None = None, **form: str) -> dict[str, Any]:
    files: dict[str, Any] = {
        "file": (path.name, path.read_bytes(), "image/jpeg" if path.suffix.lower() == ".jpg" else "video/mp4")
    }
    if sidecar is not None:
        files["sidecar"] = (sidecar.name, sidecar.read_bytes(), "application/x-subrip")
    r = client.post("/api/jobs", files=files, data=form)
    assert r.status_code == 201, r.text
    body: dict[str, Any] = r.json()
    return body


def test_photo_with_gps_is_located_from_metadata(client: TestClient, media: tuple[Path, dict[str, Any]]) -> None:
    folder, truth = media
    job = _wait(client, _upload(client, folder / "DJI_0001.JPG")["id"], {"done", "failed"})
    assert job["status"] == "done", job["error"]
    photo = job["result"]["photo"]
    assert photo["provenance"] == "gps_metadata"
    assert photo["confidence"]["level"] == "high"
    pos = photo["pose"]["position"]
    t = truth["photo"]
    assert haversine_m(Geodetic(pos["lat"], pos["lon"]), Geodetic(t["lat"], t["lon"])) < 0.5
    assert pos["height"] == pytest.approx(t["height"], abs=0.5)  # MSL → ellipsoid via EGM96
    assert photo["pose"]["heading"] == pytest.approx(36.0, abs=0.2)
    assert photo["pose"]["pitch"] == pytest.approx(-28.0, abs=0.2)
    # AGL is measured to whatever mesh is below (here a rooftop), so at most the height above street level
    assert 0.0 < photo["altitude"]["aglM"] <= t["height"] - 171.0 + 0.5
    assert photo["altitude"]["groundM"] >= 171.0 - 0.5
    assert job["capture"]["model"] == "FC3582"
    assert client.get(job["media"]["url"]).status_code == 200


def test_video_with_srt_becomes_a_flight_track(client: TestClient, media: tuple[Path, dict[str, Any]]) -> None:
    folder, truth = media
    job = _upload(client, folder / "DJI_0002.MP4", folder / "DJI_0002.SRT")
    assert job["clip"] is None
    job = _wait(client, job["id"], {"awaiting_input", "failed"})
    assert job["status"] == "awaiting_input", job["error"]
    ask = job["pendingInput"]
    assert ask["kind"] == "choose_clip"
    assert ask["durationS"] == pytest.approx(truth["video"]["seconds"], abs=0.3)
    assert ask["takes"] == [[0.0, ask["durationS"]]]  # one continuous flight
    assert ask["suggested"] is None  # the whole video to begin with
    # The browser's trimmer seeks in the video: it must be served in byte ranges.
    part = client.get(ask["videoUrl"], headers={"Range": "bytes=0-99"})
    assert part.status_code == 206
    assert len(part.content) == 100

    r = client.post(f"/api/jobs/{job['id']}/input", json={"kind": "clip", "startS": 0})
    assert r.status_code == 200, r.text
    assert r.json()["clip"] == {"startS": 0.0, "endS": None}
    job = _wait(client, job["id"], {"done", "failed"})
    assert job["status"] == "done", job["error"]
    track = job["result"]["track"]
    assert len(track["samples"]) == truth["video"]["samples"]
    assert track["durationS"] == pytest.approx(truth["video"]["seconds"] - 1 / truth["video"]["fps"], abs=0.05)
    assert all(s["provenance"] == "telemetry" for s in track["samples"])
    assert track["samples"][0]["confidence"]["level"] == "high"  # gimbal angles present in the SRT
    agl = [s["altitude"]["aglM"] for s in track["samples"] if s["altitude"]["aglM"] is not None]
    assert agl  # the arc partly leaves the 640 m city, where there is no mesh (and no AGL)
    assert min(agl) > 0


def test_photo_without_metadata_asks_for_a_pin_then_auto_matches(
    client: TestClient, media: tuple[Path, dict[str, Any]]
) -> None:
    folder, truth = media
    job = _wait(
        client, _upload(client, folder / "no_metadata.jpg", allowAi="false")["id"], {"awaiting_input", "failed"}
    )
    assert job["status"] == "awaiting_input", job["error"]
    assert job["pendingInput"]["kind"] == "choose_region"

    # The user drops a pin roughly on the scene (~100 m from what the camera looks at).
    pin = {"kind": "region", "center": {"lat": 48.20790, "lon": 16.37140, "height": 0}, "radiusM": 350}
    r = client.post(f"/api/jobs/{job['id']}/input", json=pin)
    assert r.status_code == 200, r.text
    job = _wait(client, job["id"], {"done", "failed", "awaiting_input"})
    assert job["status"] == "done", (job["error"], job["events"][-4:])
    photo = job["result"]["photo"]
    assert photo["provenance"] == "auto_matched"
    pos = photo["pose"]["position"]
    t = truth["photo"]
    err = haversine_m(Geodetic(pos["lat"], pos["lon"]), Geodetic(t["lat"], t["lon"]))
    assert err < 5.0
    assert pos["height"] == pytest.approx(t["height"], abs=5.0)
    assert set(job["artifacts"]) >= {"overlay", "render", "matches"}
    assert client.get(job["artifacts"]["overlay"]).status_code == 200


def test_video_without_telemetry_is_anchored_then_tracked(
    client: TestClient, media: tuple[Path, dict[str, Any]]
) -> None:
    folder, _ = media
    # The part to locate is chosen before the upload (here: from the start to the end).
    uploaded = _upload(client, folder / "flight_no_telemetry.mp4", allowAi="false", clipStart="0")
    assert uploaded["clip"] == {"startS": 0.0, "endS": None}
    job = _wait(client, uploaded["id"], {"awaiting_input", "failed"})
    assert job["status"] == "awaiting_input", job["error"]
    assert job["pendingInput"]["kind"] == "choose_region"  # not asked which flight again
    pin = {"kind": "region", "center": {"lat": 48.20849, "lon": 16.37208, "height": 0}, "radiusM": 400}
    assert client.post(f"/api/jobs/{job['id']}/input", json=pin).status_code == 200
    job = _wait(client, job["id"], {"done", "failed", "awaiting_input"})
    assert job["status"] == "done", (job["error"], job["events"][-4:])
    samples = job["result"]["track"]["samples"]
    truth = {round(s.t, 1): s for s in DjiSrtReader().read(folder / "DJI_0002.SRT")}
    errors = [
        haversine_m(Geodetic(s["pose"]["position"]["lat"], s["pose"]["position"]["lon"]), Geodetic(t.lat, t.lon))
        for s in samples
        if (t := truth.get(round(s["t"], 1))) is not None
    ]
    assert len(errors) >= 0.8 * len(samples) >= 4
    assert max(errors) < 3.0
    assert {s["provenance"] for s in samples} <= {"auto_matched", "tracked"}


def test_bad_requests_are_reported_with_codes(client: TestClient, tmp_path: Path) -> None:
    txt = tmp_path / "notes.txt"
    txt.write_text("hello")
    r = client.post("/api/jobs", files={"file": ("notes.txt", txt.read_bytes(), "text/plain")})
    assert r.status_code == 400
    assert r.json()["code"] == "unsupported_media"
    assert client.get("/api/jobs/job_ffffffffffffffff").json()["code"] == "job_not_found"
    bad = client.post("/api/jobs/job_ffffffffffffffff/input", json={"kind": "point_pairs", "pairs": []})
    assert bad.status_code == 422
    assert bad.json()["code"] == "invalid_request"
    video = tmp_path / "v.mp4"
    video.write_bytes(b"\x00" * 64)
    short = client.post(
        "/api/jobs", files={"file": ("v.mp4", video.read_bytes(), "video/mp4")}, data={"clipStart": "5", "clipEnd": "6"}
    )
    assert short.status_code == 400
    assert short.json()["code"] == "invalid_input"
    assert "at least 2 s" in short.json()["message"]


def test_place_search_says_when_it_cannot_answer(client: TestClient) -> None:
    assert client.get("/api/config").json()["placeSearch"] is False  # this server has no geocoder
    assert client.get("/api/places", params={"q": "Prague"}).json() == []
    short = client.get("/api/places", params={"q": " P "})
    assert short.status_code == 400
    assert short.json()["code"] == "invalid_input"


def test_events_stream_ends_with_the_final_state(client: TestClient, media: tuple[Path, dict[str, Any]]) -> None:
    folder, _ = media
    job_id = _upload(client, folder / "DJI_0001.JPG")["id"]
    last: dict[str, Any] = {}
    with client.stream("GET", f"/api/jobs/{job_id}/events") as stream:
        for line in stream.iter_lines():
            if line.startswith("data:"):
                last = json.loads(line[5:])
                if last["status"] in ("done", "failed"):
                    break
    assert last["status"] == "done"
