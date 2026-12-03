"""Runs cascade work off the request path.

``ThreadJobRunner``: a small worker pool in-process. Localization is CPU/GPU-bound and
memory-hungry, so concurrency is deliberately low; scaling out means swapping this
adapter for a queue (Redis/arq, Celery) with GPU workers - the app layer is unchanged.
``InlineJobRunner``: runs synchronously, for tests.
"""

from __future__ import annotations

import concurrent.futures
import logging
import threading
from collections.abc import Callable

from locator.core.runtime import CancelToken

log = logging.getLogger(__name__)

Work = Callable[[str, CancelToken], None]


class ThreadJobRunner:
    def __init__(self, work: Work, *, workers: int = 1) -> None:
        self._work = work
        self._pool = concurrent.futures.ThreadPoolExecutor(max_workers=workers, thread_name_prefix="job")
        self._tokens: dict[str, CancelToken] = {}
        self._lock = threading.Lock()

    def submit(self, job_id: str) -> None:
        token = CancelToken()
        with self._lock:
            self._tokens[job_id] = token
        self._pool.submit(self._run, job_id, token)

    def _run(self, job_id: str, token: CancelToken) -> None:
        try:
            self._work(job_id, token)
        except Exception:
            log.exception("job runner crashed on %s", job_id)
        finally:
            with self._lock:
                if self._tokens.get(job_id) is token:
                    del self._tokens[job_id]

    def cancel(self, job_id: str) -> bool:
        with self._lock:
            token = self._tokens.get(job_id)
        if token is None:
            return False
        token.cancel()
        return True

    def shutdown(self) -> None:
        with self._lock:
            for token in self._tokens.values():
                token.cancel()
        self._pool.shutdown(wait=True, cancel_futures=True)


class InlineJobRunner:
    def __init__(self, work: Work | None = None) -> None:
        self.work = work
        self.submitted: list[str] = []

    def submit(self, job_id: str) -> None:
        self.submitted.append(job_id)
        if self.work is not None:
            self.work(job_id, CancelToken())

    def cancel(self, job_id: str) -> bool:  # noqa: ARG002 - nothing runs in the background
        return False
