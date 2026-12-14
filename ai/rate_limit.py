
import os
import threading
import time

from collections import deque


DEFAULT_MAX_REQUESTS = 20
DEFAULT_WINDOW_SECONDS = 60.0


class SlidingWindowRateLimiter:
    """Per-key request counter over a sliding time window."""

    def __init__(
        self,
        max_requests: int = DEFAULT_MAX_REQUESTS,
        window_seconds: float = DEFAULT_WINDOW_SECONDS,
        clock=None
    ):

        if not isinstance(max_requests, int) or isinstance(
            max_requests, bool
        ) or max_requests < 1:
            raise ValueError(
                "max_requests must be a positive integer."
            )

        if window_seconds <= 0:
            raise ValueError(
                "window_seconds must be positive."
            )

        self.max_requests = max_requests
        self.window_seconds = float(window_seconds)

        self._clock = clock or time.monotonic
        self._hits: dict[str, deque] = {}
        self._lock = threading.Lock()

    def check(self, key: str) -> tuple:
        """Consume one slot. Returns (allowed, retry_after)."""

        if not isinstance(key, str) or not key:
            raise ValueError("key must be a non-empty string.")

        now = self._clock()

        with self._lock:

            hits = self._hits.setdefault(key, deque())

            cutoff = now - self.window_seconds

            while hits and hits[0] <= cutoff:
                hits.popleft()

            if len(hits) >= self.max_requests:

                retry_after = int(
                    hits[0] + self.window_seconds - now
                ) + 1

                return False, max(1, retry_after)

            hits.append(now)

            return True, 0

    def reset(self):

        with self._lock:
            self._hits.clear()


def default_limiter() -> SlidingWindowRateLimiter:
    """Build the limiter from environment configuration."""

    return SlidingWindowRateLimiter(
        max_requests=int(
            os.getenv(
                "AI_RATE_LIMIT_REQUESTS",
                str(DEFAULT_MAX_REQUESTS)
            )
        ),
        window_seconds=float(
            os.getenv(
                "AI_RATE_LIMIT_WINDOW_SECONDS",
                str(DEFAULT_WINDOW_SECONDS)
            )
        )
    )
