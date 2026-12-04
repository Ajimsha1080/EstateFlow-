"""Fixed-window rate limiter. Uses Redis when REDIS_URL is set, else in-process memory."""
import threading
import time

from fastapi import HTTPException, Request, status

from app.core.config import get_settings
from app.core.logging import get_logger

log = get_logger(__name__)


class RateLimiter:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._memory: dict[str, tuple[int, float]] = {}
        self._redis = None
        url = get_settings().redis_url
        if url:
            try:
                import redis

                self._redis = redis.Redis.from_url(url, socket_timeout=1)
                self._redis.ping()
            except Exception as exc:  # fall back rather than take the API down
                log.warning("Redis unavailable for rate limiting, using memory: %s", type(exc).__name__)
                self._redis = None

    def hit(self, key: str, limit: int, window: int = 60) -> bool:
        """Returns True if the request is allowed."""
        bucket = f"rl:{key}:{int(time.time() // window)}"
        if self._redis is not None:
            try:
                count = self._redis.incr(bucket)
                if count == 1:
                    self._redis.expire(bucket, window)
                return count <= limit
            except Exception:
                pass
        with self._lock:
            now = time.time()
            count, expires = self._memory.get(bucket, (0, now + window))
            count += 1
            self._memory[bucket] = (count, expires)
            if len(self._memory) > 10_000:
                self._memory = {k: v for k, v in self._memory.items() if v[1] > now}
            return count <= limit

    def reset(self) -> None:
        with self._lock:
            self._memory.clear()


limiter = RateLimiter()


def client_ip(request: Request) -> str:
    fwd = request.headers.get("x-forwarded-for")
    if fwd:
        return fwd.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def enforce(request: Request, scope: str, limit: int, identity: str | None = None) -> None:
    key = f"{scope}:{identity or client_ip(request)}"
    if not limiter.hit(key, limit):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many requests. Please wait a minute and try again.")
