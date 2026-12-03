from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from locator.app.ingest.ingest_youtube_service import IngestYoutubeService, text_clues
from locator.app.ingest.port.video_downloader import DownloadedVideo
from locator.core.cancellation import CancelledError, CancelToken
from locator.domain.media.capture import MediaKind
from tests.fakes import FakeMediaStore


@dataclass
class FakeDownloader:
    video: DownloadedVideo
    progress_points: list[float] = field(default_factory=lambda: [0.5, 1.0])

    def download(self, url: str, dest_dir: Path, on_progress: Callable[[float], None] | None = None) -> DownloadedVideo:
        for p in self.progress_points:
            if on_progress:
                on_progress(p)
        return self.video


def test_text_clues_prefer_the_location_and_strip_noise() -> None:
    clues = text_clues(
        "Vienna by drone #4K #dji https://x.y/z",
        "https://link.example\nFlying over the Stephansdom at sunset. More: https://a.b",
        ("vienna", "4k", "drone", "dji"),
        "VIENNA",
    )
    assert clues[0] == "VIENNA"
    assert clues[1] == "Vienna by drone 4K dji"
    assert "Stephansdom" in clues[2]
    assert "https" not in " ".join(clues)
    assert "4k" not in clues  # tags shorter than three characters are noise


def test_ingest_adopts_the_download_and_reports_truncation(tmp_path: Path) -> None:
    video_file = tmp_path / "source.mp4"
    video_file.write_bytes(b"mp4")
    video = DownloadedVideo(video_file, "Prague from above", "", ("prague",), None, None, 1200.0, 300.0)
    media = FakeMediaStore(tmp_path)
    events: list[tuple[str, dict[str, object] | None]] = []
    result = IngestYoutubeService(FakeDownloader(video), media).execute(
        "job_0000000000000001",
        "https://youtu.be/x",
        lambda m, fraction=None, evidence=None: events.append((m, evidence)),
        CancelToken(),
    )
    assert result.media.kind is MediaKind.VIDEO
    assert result.text_clues == ("Prague from above", "prague")
    assert events[-1][1] is not None
    assert events[-1][1]["used_first_s"] == 300


def test_cancelling_stops_the_download(tmp_path: Path) -> None:
    token = CancelToken()
    token.cancel()
    video = DownloadedVideo(tmp_path / "v.mp4")
    with pytest.raises(CancelledError):
        IngestYoutubeService(FakeDownloader(video), FakeMediaStore(tmp_path)).execute(
            "job_0000000000000001", "https://youtu.be/x", lambda *a, **k: None, token
        )


def test_download_progress_is_reported_every_few_percent_not_every_chunk(tmp_path: Path) -> None:
    """yt-dlp calls back many times a second; each report is saved and pushed to the browser."""
    video_file = tmp_path / "source.mp4"
    video_file.write_bytes(b"mp4")
    video = DownloadedVideo(video_file, "Hong Kong", "", (), None, None, 520.0, None)
    chunks = [i / 1000 for i in range(1, 1001)]
    reports: list[tuple[str, float | None]] = []
    IngestYoutubeService(FakeDownloader(video, chunks), FakeMediaStore(tmp_path)).execute(
        "job_0000000000000001",
        "https://youtu.be/x",
        lambda m, fraction=None, evidence=None: reports.append((m, fraction)),
        CancelToken(),
    )
    fractions = [f for _, f in reports if f is not None]
    assert 40 <= len(fractions) <= 51  # every 2%
    assert fractions[-1] == 1.0  # and always the end
    assert any(m.startswith("downloading the video: 5") and 0.49 <= (f or 0) <= 0.53 for m, f in reports)
