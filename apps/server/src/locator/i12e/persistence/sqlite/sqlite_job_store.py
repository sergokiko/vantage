"""Jobs persisted as JSON documents in SQLite (one file, no server to run)."""

from __future__ import annotations

import json
import sqlite3
import threading
from datetime import datetime
from pathlib import Path

from locator.domain.job.job import Job, JobStatus
from locator.i12e.persistence.codec import decode, encode

_SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
    id TEXT PRIMARY KEY,
    status TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    doc TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS jobs_created ON jobs(created_at);
"""


class SqliteJobStore:
    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(path), check_same_thread=False, isolation_level=None)
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.executescript(_SCHEMA)
        self._lock = threading.Lock()

    def save(self, job: Job) -> None:
        doc = json.dumps(encode(job), separators=(",", ":"))
        with self._lock:
            self._conn.execute(
                "INSERT INTO jobs(id, status, created_at, updated_at, doc) VALUES (?, ?, ?, ?, ?) "
                "ON CONFLICT(id) DO UPDATE SET status=excluded.status, updated_at=excluded.updated_at, doc=excluded.doc",
                (job.id, job.status.value, job.created_at.isoformat(), job.updated_at.isoformat(), doc),
            )

    def get(self, job_id: str) -> Job | None:
        with self._lock:
            row = self._conn.execute("SELECT doc FROM jobs WHERE id = ?", (job_id,)).fetchone()
        return None if row is None else self._load(row[0])

    def recent(self, limit: int = 20) -> list[Job]:
        with self._lock:
            rows = self._conn.execute("SELECT doc FROM jobs ORDER BY created_at DESC LIMIT ?", (limit,)).fetchall()
        return [self._load(r[0]) for r in rows]

    def fail_interrupted(self, now: datetime) -> int:
        with self._lock:
            rows = self._conn.execute(
                "SELECT doc FROM jobs WHERE status IN (?, ?)", (JobStatus.RUNNING.value, JobStatus.QUEUED.value)
            ).fetchall()
        jobs = [self._load(r[0]) for r in rows]
        for job in jobs:
            job.fail("interrupted", "the server restarted while this job was running; please try again", now)
            self.save(job)
        return len(jobs)

    def close(self) -> None:
        self._conn.close()

    @staticmethod
    def _load(doc: str) -> Job:
        job: Job = decode(Job, json.loads(doc))
        return job
