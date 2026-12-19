"""Failed sign-in throttling (in-process, deterministic, no external store).

Counts failed sign-ins per account and per client address in a sliding
window.  The address limit is higher than the account limit, because many
students can share one address (a campus network): one student's typos must
not lock out everyone behind it.  Once either key reaches its limit, sign-in answers 429 until the
oldest failure leaves the window, even with the right password, so guessing
is slow.  A successful sign-in clears the account's failures.

State lives in this process: run one API worker, or put a shared limiter
(reverse proxy or Redis) in front when scaling out.
"""

from __future__ import annotations

import math
import threading
import time
from collections import deque
from collections.abc import Callable

from app.core.exceptions import AppError

_MAX_KEYS = 10_000


class SignInRateLimitedError(AppError):
    status_code = 429
    code = "SIGN_IN_RATE_LIMITED"
    message = "Too many failed sign-in attempts. Try again later."

    def __init__(self, retry_after_seconds: int) -> None:
        super().__init__(details={"retry_after_seconds": retry_after_seconds})
        self.headers = {"Retry-After": str(retry_after_seconds)}


class SignInLimiter:
    def __init__(
        self,
        *,
        max_failures: int,
        window_seconds: float,
        address_max_failures: int | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._max = max_failures
        self._address_max = address_max_failures or max_failures
        self._window = window_seconds
        self._clock = clock
        self._failures: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def _prune(self, key: str, now: float) -> deque[float]:
        hits = self._failures.get(key)
        if hits is None:
            return deque()
        while hits and now - hits[0] >= self._window:
            hits.popleft()
        if not hits:
            del self._failures[key]
        return hits

    def check(self, keys: list[str]) -> None:
        """Raise 429 when any key is at the limit."""

        with self._lock:
            now = self._clock()
            wait = 0.0
            for key in keys:
                hits = self._prune(key, now)
                limit = self._address_max if key.startswith("ip:") else self._max
                if len(hits) >= limit:
                    wait = max(wait, self._window - (now - hits[0]))
            if wait > 0:
                raise SignInRateLimitedError(max(1, math.ceil(wait)))

    def record_failure(self, keys: list[str]) -> None:
        with self._lock:
            now = self._clock()
            if len(self._failures) >= _MAX_KEYS:
                for key in list(self._failures):
                    self._prune(key, now)
                if len(self._failures) >= _MAX_KEYS:
                    self._failures.clear()
            for key in keys:
                self._failures.setdefault(key, deque()).append(now)

    def clear(self, key: str) -> None:
        with self._lock:
            self._failures.pop(key, None)
