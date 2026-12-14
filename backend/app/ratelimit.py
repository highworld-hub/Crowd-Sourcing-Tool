"""Fixed-window rate limiting per minute. Uses Redis when configured, otherwise memory (one process only)."""

import logging
import threading
import time
from functools import lru_cache

from .config import get_settings

log = logging.getLogger(__name__)


class RateLimiter:
    def __init__(self, redis_url: str | None):
        self._redis = None
        if redis_url:
            try:
                import redis

                self._redis = redis.Redis.from_url(redis_url, socket_timeout=1)
            except Exception:  # pragma: no cover - only when the redis package is broken
                log.exception("Redis unavailable; using in-memory rate limits")
        self._mem: dict[str, tuple[int, int]] = {}
        self._lock = threading.Lock()

    def hit(self, key: str, limit: int) -> bool:
        """Count one request for key in the current minute. True if still within the limit."""
        window = int(time.time() // 60)
        bucket = f"kweli:rl:{key}:{window}"
        if self._redis is not None:
            try:
                pipe = self._redis.pipeline()
                pipe.incr(bucket)
                pipe.expire(bucket, 120)
                count = pipe.execute()[0]
                return int(count) <= limit
            except Exception:
                log.warning("Redis rate limit failed; falling back to memory", exc_info=True)
        with self._lock:
            w, n = self._mem.get(key, (window, 0))
            n = n + 1 if w == window else 1
            self._mem[key] = (window, n)
            if len(self._mem) > 50_000:
                self._mem = {k: v for k, v in self._mem.items() if v[0] == window}
            return n <= limit


@lru_cache
def get_rate_limiter() -> RateLimiter:
    return RateLimiter(get_settings().redis_url)
