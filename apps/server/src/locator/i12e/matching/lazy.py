"""Defers loading model weights until the first match (keeps start-up fast)."""

from __future__ import annotations

import threading
from collections.abc import Callable

import numpy as np
from numpy.typing import NDArray

from locator.app.fine.port.feature_matcher import FeatureMatcher, Matches


class LazyMatcher:
    def __init__(self, factory: Callable[[], FeatureMatcher]) -> None:
        self._factory = factory
        self._instance: FeatureMatcher | None = None
        self._lock = threading.Lock()

    def _get(self) -> FeatureMatcher:
        with self._lock:
            if self._instance is None:
                self._instance = self._factory()
            return self._instance

    def match(
        self,
        query: NDArray[np.uint8],
        reference: NDArray[np.uint8],
        reference_mask: NDArray[np.bool_] | None = None,
    ) -> Matches:
        return self._get().match(query, reference, reference_mask)
