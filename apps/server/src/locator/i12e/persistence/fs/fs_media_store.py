"""Uploads, downloads and per-job artifacts on the local filesystem, with a TTL.

Layout::

    <root>/media/<media_id>/<sanitised filename>     uploaded or downloaded media
    <root>/jobs/<job_id>/                             work dir: keyframes, frames, artifacts
"""

from __future__ import annotations

import json
import re
import shutil
from datetime import datetime, timedelta
from pathlib import Path
from typing import BinaryIO

import numpy as np
from numpy.typing import NDArray
from PIL import Image, ImageOps

from locator.app.jobs.errors import UploadTooLargeError
from locator.app.jobs.port.media_store import StoredMedia
from locator.core.errors import InvalidInputError
from locator.core.runtime import new_id

_SAFE = re.compile(r"[^A-Za-z0-9._-]+")
_ARTIFACT = re.compile(r"^[a-z0-9_-]{1,40}$")
CHUNK = 1 << 20


def _safe_name(filename: str) -> str:
    name = _SAFE.sub("_", Path(filename).name).strip("._") or "upload"
    return name[-120:]


class FsMediaStore:
    def __init__(self, root: Path, ttl: timedelta) -> None:
        self._media = root / "media"
        self._jobs = root / "jobs"
        self._media.mkdir(parents=True, exist_ok=True)
        self._jobs.mkdir(parents=True, exist_ok=True)
        self._ttl = ttl

    # ------------------------------------------------------------------ media
    def save_upload(self, filename: str, content_type: str, stream: BinaryIO, max_bytes: int) -> StoredMedia:
        media_id = new_id("med")
        folder = self._media / media_id
        folder.mkdir()
        target = folder / _safe_name(filename)
        size = 0
        try:
            with target.open("wb") as out:
                while chunk := stream.read(CHUNK):
                    size += len(chunk)
                    if size > max_bytes:
                        raise UploadTooLargeError(f"file is larger than {max_bytes // (1 << 20)} MB")
                    out.write(chunk)
        except BaseException:
            shutil.rmtree(folder, ignore_errors=True)
            raise
        if size == 0:
            shutil.rmtree(folder, ignore_errors=True)
            raise InvalidInputError("the uploaded file is empty")
        return self._register(media_id, target, content_type, size)

    def adopt_file(self, source: Path, filename: str, content_type: str) -> StoredMedia:
        media_id = new_id("med")
        folder = self._media / media_id
        folder.mkdir()
        target = folder / _safe_name(filename)
        shutil.move(str(source), target)
        return self._register(media_id, target, content_type, target.stat().st_size)

    def _register(self, media_id: str, path: Path, content_type: str, size: int) -> StoredMedia:
        meta = {"filename": path.name, "content_type": content_type, "size": size}
        (path.parent / ".meta.json").write_text(json.dumps(meta))
        return StoredMedia(media_id, path.name, content_type, size, path)

    def get(self, media_id: str) -> StoredMedia | None:
        if not re.fullmatch(r"med_[0-9a-f]{16}", media_id):
            return None
        folder = self._media / media_id
        meta_file = folder / ".meta.json"
        if not meta_file.is_file():
            return None
        meta = json.loads(meta_file.read_text())
        path = folder / meta["filename"]
        if not path.is_file():
            return None
        return StoredMedia(media_id, meta["filename"], meta["content_type"], int(meta["size"]), path)

    def load_image(self, path: Path, max_side: int | None = None) -> NDArray[np.uint8]:
        try:
            with Image.open(path) as img:
                upright = ImageOps.exif_transpose(img).convert("RGB")
        except (OSError, ValueError) as exc:
            raise InvalidInputError(f"cannot decode image {path.name}") from exc
        if max_side and max(upright.size) > max_side:
            upright.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)
        return np.asarray(upright, dtype=np.uint8)

    # ------------------------------------------------------------------ jobs
    def work_dir(self, job_id: str) -> Path:
        if not re.fullmatch(r"job_[0-9a-f]{16}", job_id):
            raise InvalidInputError("bad job id")
        path = self._jobs / job_id
        path.mkdir(parents=True, exist_ok=True)
        return path

    def save_artifact(self, job_id: str, name: str, image: NDArray[np.uint8]) -> str:
        if not _ARTIFACT.fullmatch(name):
            raise ValueError(f"bad artifact name {name!r}")
        Image.fromarray(image).save(self.work_dir(job_id) / f"{name}.jpg", quality=88)
        return f"{name}.jpg"

    def artifact_path(self, job_id: str, name: str) -> Path | None:
        if not re.fullmatch(r"[a-z0-9_-]{1,40}\.(jpg|png)", name):
            return None
        try:
            path = self.work_dir(job_id) / name
        except InvalidInputError:
            return None
        return path if path.is_file() else None

    def purge_expired(self, now: datetime) -> int:
        cutoff = now.timestamp() - self._ttl.total_seconds()
        removed = 0
        for folder in [*self._media.iterdir(), *self._jobs.iterdir()]:
            if folder.is_dir() and folder.stat().st_mtime < cutoff:
                shutil.rmtree(folder, ignore_errors=True)
                removed += 1
        return removed
