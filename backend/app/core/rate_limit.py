"""Per-user (or per-client-IP) rate limits for the AI endpoints.

In-process sliding window: each key keeps the timestamps of its accepted
requests inside the window. Single-process only — fine for one uvicorn
worker; a multi-instance deployment would need a shared store.
"""

import hashlib
import ipaddress
import math
import threading
import time
from collections import deque
from collections.abc import Callable

from fastapi import Depends, HTTPException, Request

from .auth import get_optional_user
from .config import settings
from .errors import ApiError
from .session_payload import user_payload

# Callers choose part of some keys (a login name): long ones are stored as a
# digest, and the number kept is capped, so keys can't use up memory.
MAX_KEY_LENGTH = 128
MAX_KEYS = 50_000


def _short(key: str) -> str:
    if len(key) <= MAX_KEY_LENGTH:
        return key
    digest = hashlib.sha256(key.encode("utf-8", "surrogatepass")).hexdigest()
    return f"{key[:40]}#{digest}"


class SlidingWindowLimiter:
    def __init__(
        self,
        clock: Callable[[], float] = time.monotonic,
        max_keys: int = MAX_KEYS,
    ) -> None:
        self._clock = clock
        self._max_keys = max_keys
        self._hits: dict[str, deque[float]] = {}
        self._lock = threading.Lock()
        self._last_sweep = clock()

    def hit(self, key: str, limit: int, window: float) -> int | None:
        """Record a request. Returns None if allowed, else seconds to wait."""
        key = _short(key)
        with self._lock:
            now = self._clock()
            if now - self._last_sweep >= window:  # drop idle keys once a window
                self._prune_locked(now, window)
            # Re-inserted at the end, so the first key is the longest unused
            hits = self._hits.pop(key, None) or deque()
            self._hits[key] = hits
            while len(self._hits) > self._max_keys:
                del self._hits[next(iter(self._hits))]
            while hits and hits[0] <= now - window:
                hits.popleft()
            if len(hits) >= limit:
                if limit <= 0:
                    return max(1, math.ceil(window))
                # A slot frees when the hit `limit` places from the end expires.
                freed_at = hits[len(hits) - limit] + window
                return max(1, math.ceil(freed_at - now))
            hits.append(now)
            return None

    def peek(self, key: str, limit: int, window: float) -> int | None:
        """Like hit(), without recording: None if a request would be allowed,
        else seconds to wait."""
        key = _short(key)
        with self._lock:
            now = self._clock()
            hits = [t for t in self._hits.get(key, ()) if t > now - window]
            if len(hits) < limit:
                return None
            if limit <= 0:
                return max(1, math.ceil(window))
            return max(1, math.ceil(hits[len(hits) - limit] + window - now))

    def prune(self, window: float) -> None:
        """Drop keys with no request inside the window."""
        with self._lock:
            self._prune_locked(self._clock(), window)

    def _prune_locked(self, now: float, window: float) -> None:
        self._last_sweep = now
        for key in [k for k, h in self._hits.items() if not h or h[-1] <= now - window]:
            del self._hits[key]


limiter = SlidingWindowLimiter()


def _bucket_limit(bucket: str) -> int:
    return getattr(settings, f"rate_limit_{bucket}")


def _ip_bucket(host: str) -> str:
    """IPv6 clients control a whole /64, so they share one budget per /64."""
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return host
    if ip.version == 6 and ip.ipv4_mapped is None:
        return str(ipaddress.ip_network(f"{host}/64", strict=False))
    return host


def caller_key(request: Request, user: dict | None) -> str:
    """Whose budget a request draws on: the signed-in user, else the client IP."""
    if user and user.get("username"):
        return f"user:{user['username']}"
    host = request.client.host if request.client else "unknown"
    return f"ip:{_ip_bucket(host)}"


def try_consume(bucket: str, key: str) -> int | None:
    """Take one ``bucket`` token for caller ``key`` (see caller_key).

    Returns None when allowed (or limiting is disabled), else the seconds
    until a token frees up.
    """
    if not settings.rate_limit_enabled:
        return None
    return limiter.hit(
        f"{bucket}:{key}", _bucket_limit(bucket), settings.rate_limit_window_seconds
    )


def too_many(wait: int) -> HTTPException:
    return HTTPException(
        status_code=429,
        detail=f"Too many requests — please wait {wait} seconds and try again.",
        headers={"Retry-After": str(wait)},
    )


async def require_ai_access(user: dict | None = Depends(get_optional_user)) -> None:
    """AI routes: with ALLOW_ANONYMOUS_AI=false (production) only signed-in
    users may spend model tokens."""
    if not settings.allow_anonymous_ai and not user:
        raise HTTPException(
            status_code=401,
            detail="Please sign in to use the AI planner.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if user and not user_payload(user)["account_verified"]:
        raise ApiError(
            403,
            "email_unverified",
            "Confirm your email to use the AI planner.",
        )


def _failure_keys(username: str, caller: str) -> list[tuple[str, int]]:
    """(limiter key, limit) pairs a failed login counts against: this
    username from this caller (IP), and this username from anywhere."""
    name = username.strip().lower()
    return [
        (f"login_failures:user:{name}:{caller}", settings.rate_limit_login_failures),
        (f"login_failures:user:{name}", settings.rate_limit_login_failures_global),
    ]


def login_locked(username: str, caller: str) -> int | None:
    """Seconds until ``username`` may try again from ``caller`` (an
    ``ip:...`` key), or None. Failures from other IPs only count towards the
    high global ceiling, so nobody can lock a user out cheaply."""
    if not settings.rate_limit_enabled:
        return None
    waits = [
        limiter.peek(key, limit, settings.rate_limit_window_seconds)
        for key, limit in _failure_keys(username, caller)
    ]
    waits = [w for w in waits if w is not None]
    return max(waits) if waits else None


def record_login_failure(username: str, caller: str) -> None:
    if settings.rate_limit_enabled:
        for key, limit in _failure_keys(username, caller):
            limiter.hit(key, limit, settings.rate_limit_window_seconds)


def rate_limit(bucket: str) -> Callable:
    """FastAPI dependency enforcing the ``rate_limit_<bucket>`` setting."""
    _bucket_limit(bucket)  # fail fast on a bucket with no setting

    async def enforce(
        request: Request, user: dict | None = Depends(get_optional_user)
    ) -> None:
        # Admins are exempt from per-user rate limits, exactly as they are from
        # the daily AI quota (see ai_quota._unlimited). Regular users are
        # unaffected. This lifts every interactive 429 for admins, including the
        # Alerts routes (live-check, watch match, …).
        if user and user.get("is_admin"):
            return
        wait = try_consume(bucket, caller_key(request, user))
        if wait is not None:
            raise too_many(wait)

    return enforce
