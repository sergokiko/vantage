"""In-process publish/subscribe of job snapshots for Server-Sent Events.

Jobs run on worker threads; subscribers are asyncio tasks. Publishing hands the
snapshot to each subscriber's event loop thread-safely. Slow subscribers only ever
need the latest state, so each queue keeps just the newest snapshot.

``subscribe`` registers immediately (before the caller reads the current state), so
no update published in between can be missed.
"""

from __future__ import annotations

import asyncio
import contextlib
import threading
from collections import defaultdict
from collections.abc import Callable
from typing import Any

from locator.domain.job.job import Job

Snapshot = dict[str, Any]


class Subscription:
    def __init__(self, broker: MemoryJobBroker, job_id: str) -> None:
        self._broker = broker
        self._job_id = job_id
        self.loop = asyncio.get_running_loop()
        self.queue: asyncio.Queue[Snapshot] = asyncio.Queue(maxsize=1)

    def __aiter__(self) -> Subscription:
        return self

    async def __anext__(self) -> Snapshot:
        return await self.queue.get()

    def close(self) -> None:
        self._broker._remove(self._job_id, self)

    async def __aenter__(self) -> Subscription:
        return self

    async def __aexit__(self, *exc: object) -> None:
        self.close()


class MemoryJobBroker:
    def __init__(self, render: Callable[[Job], Snapshot]) -> None:
        self._render = render
        self._subs: dict[str, set[Subscription]] = defaultdict(set)
        self._lock = threading.Lock()

    def publish(self, job: Job) -> None:
        with self._lock:
            subs = list(self._subs.get(job.id, ()))
        if not subs:
            return
        snapshot = self._render(job)
        for sub in subs:
            sub.loop.call_soon_threadsafe(_replace_latest, sub.queue, snapshot)

    def subscribe(self, job_id: str) -> Subscription:
        sub = Subscription(self, job_id)
        with self._lock:
            self._subs[job_id].add(sub)
        return sub

    def _remove(self, job_id: str, sub: Subscription) -> None:
        with self._lock:
            subs = self._subs.get(job_id)
            if subs is not None:
                subs.discard(sub)
                if not subs:
                    del self._subs[job_id]


def _replace_latest(queue: asyncio.Queue[Snapshot], item: Snapshot) -> None:
    if queue.full():
        with contextlib.suppress(asyncio.QueueEmpty):
            queue.get_nowait()
    queue.put_nowait(item)
