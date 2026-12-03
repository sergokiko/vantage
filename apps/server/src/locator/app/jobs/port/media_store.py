from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import BinaryIO, Protocol

import numpy as np
from numpy.typing import NDArray


@dataclass(frozen=True, slots=True)
class StoredMedia:
    media_id: str
    filename: str
    content_type: str
    size_bytes: int
    path: Path


class MediaStore(Protocol):
    def save_upload(self, filename: str, content_type: str, stream: BinaryIO, max_bytes: int) -> StoredMedia: ...

    def adopt_file(self, source: Path, filename: str, content_type: str) -> StoredMedia:
        """Move a file produced elsewhere (e.g. a download) into the store."""
        ...

    def get(self, media_id: str) -> StoredMedia | None: ...

    def load_image(self, path: Path, max_side: int | None = None) -> NDArray[np.uint8]:
        """RGB pixels, upright (EXIF orientation applied)."""
        ...

    def save_artifact(self, job_id: str, name: str, image: NDArray[np.uint8]) -> str:
        """Persist a debug/preview image for a job; returns its artifact name."""
        ...

    def artifact_path(self, job_id: str, name: str) -> Path | None: ...

    def work_dir(self, job_id: str) -> Path:
        """Scratch directory for one job (frames, downloads)."""
        ...

    def purge_expired(self, now: datetime) -> int: ...
