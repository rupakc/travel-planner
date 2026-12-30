"""Per-user / per-IP rate limits on the AI endpoints."""

import uuid
from unittest.mock import AsyncMock, patch

import pytest

from app.core import rate_limit
from app.core.auth import create_access_token
from app.core.config import settings
from app.core.rate_limit import SlidingWindowLimiter


def _headers_for(*, is_admin: bool) -> dict:
    """A verified (so AI-eligible) user, admin or not, with an auth header."""
    from app.db.users_db import create_user

    u = create_user(
        f"rl-{uuid.uuid4().hex[:8]}",
        "pw-123456789",
        is_admin=is_admin,
        email_verified=True,
    )
    return {"Authorization": f"Bearer {create_access_token({'sub': u['username']})}"}


@pytest.fixture
def user_headers():
    return _headers_for(is_admin=False)


@pytest.fixture
def exempt_admin_headers():
    return _headers_for(is_admin=True)


class FakeClock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


# ── Limiter ──────────────────────────────────────────────────────────────────


def test_allows_limit_then_blocks_with_retry_after():
    clock = FakeClock()
    limiter = SlidingWindowLimiter(clock=clock)
    for _ in range(3):
        assert limiter.hit("user:a", limit=3, window=600) is None
    clock.now += 100
    assert limiter.hit("user:a", limit=3, window=600) == 500


def test_window_expiry_frees_slots_one_by_one():
    clock = FakeClock()
    limiter = SlidingWindowLimiter(clock=clock)
    limiter.hit("k", limit=2, window=60)
    clock.now += 30
    limiter.hit("k", limit=2, window=60)
    assert limiter.hit("k", limit=2, window=60) == 30
    clock.now += 30  # first hit has left the window
    assert limiter.hit("k", limit=2, window=60) is None
    assert limiter.hit("k", limit=2, window=60) == 30


def test_blocked_attempts_do_not_extend_the_wait():
    clock = FakeClock()
    limiter = SlidingWindowLimiter(clock=clock)
    limiter.hit("k", limit=1, window=60)
    for _ in range(5):
        limiter.hit("k", limit=1, window=60)
    clock.now += 60
    assert limiter.hit("k", limit=1, window=60) is None


def test_zero_limit_blocks_for_a_full_window():
    limiter = SlidingWindowLimiter(clock=FakeClock())
    assert limiter.hit("k", limit=0, window=60) == 60


def test_keys_do_not_share_buckets():
    limiter = SlidingWindowLimiter(clock=FakeClock())
    assert limiter.hit("user:a", limit=1, window=60) is None
    assert limiter.hit("user:a", limit=1, window=60) is not None
    assert limiter.hit("user:b", limit=1, window=60) is None
    assert limiter.hit("ip:1.2.3.4", limit=1, window=60) is None


def test_stale_keys_are_pruned():
    clock = FakeClock()
    limiter = SlidingWindowLimiter(clock=clock)
    limiter.hit("old", limit=5, window=60)
    clock.now += 61
    limiter.prune(window=60)
    assert "old" not in limiter._hits


def test_idle_keys_are_swept_once_a_window_passes():
    clock = FakeClock()
    limiter = SlidingWindowLimiter(clock=clock)
    limiter.hit("idle", limit=5, window=60)
    clock.now += 30
    limiter.hit("other", limit=5, window=60)
    assert "idle" in limiter._hits  # still inside its window
    clock.now += 31
    limiter.hit("other", limit=5, window=60)
    assert "idle" not in limiter._hits  # swept without any size threshold
    assert "other" in limiter._hits


def test_sweep_runs_at_most_once_per_window(monkeypatch):
    clock = FakeClock()
    limiter = SlidingWindowLimiter(clock=clock)
    sweeps = []
    real = limiter._prune_locked
    monkeypatch.setattr(
        limiter, "_prune_locked", lambda now, w: (sweeps.append(now), real(now, w))
    )
    for i in range(50):
        clock.now += 1
        limiter.hit(f"k{i}", limit=5, window=60)
    assert len(sweeps) == 0
    for i in range(20):
        clock.now += 1
        limiter.hit(f"j{i}", limit=5, window=60)
    assert len(sweeps) == 1


def test_retry_after_when_limit_lowered_below_recorded_hits():
    clock = FakeClock()
    limiter = SlidingWindowLimiter(clock=clock)
    for _ in range(3):
        limiter.hit("k", limit=3, window=60)
        clock.now += 10  # hits at 1000, 1010, 1020; now 1030
    # Limit drops to 1: a slot frees only when the newest hit (1020) expires.
    assert limiter.hit("k", limit=1, window=60) == 50
    # Limit 2: the slot frees when the middle hit (1010) expires.
    assert limiter.hit("k", limit=2, window=60) == 40


# ── Endpoints ────────────────────────────────────────────────────────────────


@pytest.fixture
def limits(monkeypatch):
    """Enable limiting with a fresh limiter on a fake clock."""
    clock = FakeClock()
    monkeypatch.setattr(settings, "rate_limit_enabled", True)
    monkeypatch.setattr(rate_limit, "limiter", SlidingWindowLimiter(clock=clock))
    return clock


_TRIP = {
    "origin": "New York",
    "destination": "Tokyo, Japan",
    "departure_date": "2026-09-01",
    "return_date": "2026-09-08",
    "nationality": "American",
}


def _visa_calls(client, n, headers=None):
    with patch("app.api.routes.visa.VisaAgent") as agent_cls:
        agent_cls.return_value.run = AsyncMock(return_value={"requirement": {}})
        return [client.post("/api/visa", json=_TRIP, headers=headers) for _ in range(n)]


def test_light_ai_limit_returns_429_with_retry_after(client, limits, monkeypatch):
    monkeypatch.setattr(settings, "rate_limit_light_ai", 2)
    responses = _visa_calls(client, 3)
    assert [r.status_code for r in responses] == [200, 200, 429]
    blocked = responses[-1]
    assert blocked.headers["Retry-After"] == "600"
    assert blocked.json() == {
        "detail": "Too many requests — please wait 600 seconds and try again."
    }


def test_limit_resets_after_window(client, limits, monkeypatch):
    monkeypatch.setattr(settings, "rate_limit_light_ai", 1)
    assert [r.status_code for r in _visa_calls(client, 2)] == [200, 429]
    limits.now += settings.rate_limit_window_seconds
    assert _visa_calls(client, 1)[0].status_code == 200


def test_signed_in_user_and_anonymous_ip_have_separate_buckets(
    client, limits, monkeypatch, user_headers
):
    monkeypatch.setattr(settings, "rate_limit_light_ai", 1)
    assert _visa_calls(client, 1)[0].status_code == 200  # ip:testclient
    assert _visa_calls(client, 1)[0].status_code == 429
    assert _visa_calls(client, 1, user_headers)[0].status_code == 200  # user:<regular>
    assert _visa_calls(client, 1, user_headers)[0].status_code == 429


# ── Admins are exempt from per-user rate limits ─────────────────────────────


def test_admin_is_exempt_from_rate_limits(
    client, limits, monkeypatch, exempt_admin_headers
):
    """An admin never hits a 429, however low the bucket (mirrors the daily
    AI-quota admin exemption). Regular users and anonymous IPs are unchanged."""
    monkeypatch.setattr(settings, "rate_limit_light_ai", 1)
    codes = [r.status_code for r in _visa_calls(client, 5, exempt_admin_headers)]
    assert codes == [200, 200, 200, 200, 200]


def test_admin_exemption_does_not_leak_to_regular_users(
    client, limits, monkeypatch, user_headers, exempt_admin_headers
):
    """The admin's unlimited calls must not consume or waive a regular user's
    bucket: the regular user is still blocked at the limit."""
    monkeypatch.setattr(settings, "rate_limit_light_ai", 1)
    for _ in range(3):
        assert _visa_calls(client, 1, exempt_admin_headers)[0].status_code == 200
    assert _visa_calls(client, 1, user_headers)[0].status_code == 200
    assert _visa_calls(client, 1, user_headers)[0].status_code == 429


def test_buckets_are_independent(client, limits, monkeypatch):
    monkeypatch.setattr(settings, "rate_limit_light_ai", 1)
    monkeypatch.setattr(settings, "rate_limit_discover", 1)
    assert _visa_calls(client, 2)[1].status_code == 429
    with patch("app.api.routes.discover.get_discovery_agent") as factory:
        factory.return_value.run = AsyncMock(return_value={"destinations": []})
        r = client.post(
            "/api/discover",
            json={
                "origin": "New York",
                "nationality": "American",
                "departure_date": "2026-08-01",
                "return_date": "2026-08-08",
                "budget_usd": 3000,
                "interests": ["food"],
            },
        )
    assert r.status_code == 200


def test_disabled_by_default_in_tests(client):
    assert settings.rate_limit_enabled is False
    assert all(r.status_code == 200 for r in _visa_calls(client, 5))


def test_default_limits(monkeypatch):
    from app.core.config import Settings

    monkeypatch.delenv("RATE_LIMIT_ENABLED", raising=False)
    s = Settings(_env_file=None)
    assert s.rate_limit_enabled is True
    assert s.rate_limit_window_seconds == 600
    assert (
        s.rate_limit_search,
        s.rate_limit_chat,
        s.rate_limit_compare,
        s.rate_limit_discover,
        s.rate_limit_light_ai,
        s.rate_limit_import,
    ) == (10, 30, 30, 10, 60, 20)


# ── Wiring: every expensive route is limited in the right bucket ────────────


EXPECTED_BUCKETS = {
    ("POST", "/api/search"): "search",
    ("POST", "/api/search/sync"): "search",
    ("POST", "/api/chat"): "chat",
    ("POST", "/api/compare/destination"): "compare",
    ("POST", "/api/discover"): "discover",
    ("POST", "/api/stress-test"): "light_ai",
    ("POST", "/api/flights"): "light_ai",
    ("POST", "/api/flights/filtered"): "light_ai",
    ("POST", "/api/flights/fare-calendar"): "light_ai",
    ("POST", "/api/hotels"): "light_ai",
    ("POST", "/api/hotels/filtered"): "light_ai",
    ("POST", "/api/activities"): "light_ai",
    ("POST", "/api/activities/filtered"): "light_ai",
    ("POST", "/api/gastronomy"): "light_ai",
    ("POST", "/api/insurance"): "light_ai",
    ("POST", "/api/visa"): "light_ai",
    ("POST", "/api/sim"): "light_ai",
    ("POST", "/api/tips"): "light_ai",
    ("POST", "/api/getting-around"): "light_ai",
    ("POST", "/api/transport"): "light_ai",
    ("POST", "/api/forex"): "light_ai",
    ("POST", "/api/itinerary"): "light_ai",
    ("POST", "/api/events"): "light_ai",
    ("POST", "/api/place-facts"): "light_ai",
    ("POST", "/api/walking-tours"): "light_ai",
    ("POST", "/api/layover"): "light_ai",
    ("POST", "/api/layover/details"): "light_ai",
    ("POST", "/api/nearby"): "light_ai",
    # Catchy auto plan name: one light agent call
    ("POST", "/api/plan-name"): "light_ai",
    # "Search the web now": one Search-grounded Gemini call per click
    ("POST", "/api/live-check"): "light_ai",
    ("POST", "/api/alerts/watches/{kind}/{watch_id}/advice"): "light_ai",
    ("POST", "/api/import/extract"): "import",
    # The SSE import endpoint sits in the same `import` router bucket (it also
    # consumes a tighter `import_video` sub-budget inside the handler).
    ("POST", "/api/import/extract/stream"): "import",
    ("POST", "/api/import/booking"): "import",
    ("POST", "/api/import/resolve-place"): "import",
    # Fare watch: creating one and "Check now" each make a live fare lookup
    ("POST", "/api/fare-watches"): "light_ai",
    ("POST", "/api/fare-watches/{watch_id}/check"): "light_ai",
    ("POST", "/api/price-watches"): "light_ai",
    ("POST", "/api/price-watches/{watch_id}/check"): "light_ai",
    # Changing the alert email: authenticated, not verified, so rate-limited
    ("PUT", "/api/auth/email"): "light_ai",
    # bcrypt on a small VM: password guessing and CPU floods
    ("POST", "/api/auth/login"): "login",
}


def _write_operations():
    from app.main import app

    for path, ops in app.openapi()["paths"].items():
        for method in ops:
            if method.upper() in {"POST", "PUT", "PATCH", "DELETE"}:
                yield method.upper(), path


@pytest.mark.parametrize("bucket", sorted(set(EXPECTED_BUCKETS.values())))
def test_route_buckets(client, limits, monkeypatch, bucket):
    """With one bucket's limit at 0, exactly that bucket's routes return 429.

    Bodies are empty, so routes that are not blocked fail validation/auth
    before reaching any agent.
    """
    for name in set(EXPECTED_BUCKETS.values()):
        monkeypatch.setattr(settings, f"rate_limit_{name}", 0 if name == bucket else 99)
    blocked = set()
    for method, path in _write_operations():
        url = path.replace("{plan_id}", "1").replace("{username}", "nobody")
        if client.request(method, url, json={}).status_code == 429:
            blocked.add((method, path))
    assert blocked == {route for route, b in EXPECTED_BUCKETS.items() if b == bucket}


# ── Login ───────────────────────────────────────────────────────────────────


def _login(client, username="admin", password="wrong-password"):
    return client.post(
        "/api/auth/login", json={"username": username, "password": password}
    )


def test_login_attempts_are_limited_per_ip(client, limits, monkeypatch):
    monkeypatch.setattr(settings, "rate_limit_login", 2)
    codes = [_login(client).status_code for _ in range(3)]
    assert codes == [401, 401, 429]
    assert _login(client).headers["Retry-After"] == "600"


def test_failed_logins_lock_that_username_from_that_ip(client, limits, monkeypatch):
    monkeypatch.setattr(settings, "rate_limit_login", 99)
    monkeypatch.setattr(settings, "rate_limit_login_failures", 2)
    assert [_login(client, "victim").status_code for _ in range(2)] == [401, 401]
    # Locked for this IP: even a correct password waits (no oracle)
    assert _login(client, "victim").status_code == 429
    assert _login(client, "admin", "test-admin-pw!").status_code == 200
    limits.now += settings.rate_limit_window_seconds
    assert _login(client, "victim").status_code == 401


def test_attackers_elsewhere_cannot_lock_out_the_real_user(client, limits, monkeypatch):
    """Failures from other IPs never lock the victim's own IP (no lockout DoS)."""
    monkeypatch.setattr(settings, "rate_limit_login", 99)
    monkeypatch.setattr(settings, "rate_limit_login_failures", 2)
    for i in range(25):  # 50 failures, 2 per attacker IP: each attacker locked
        for _ in range(2):
            rate_limit.record_login_failure("admin", f"ip:203.0.113.{i}")
    assert rate_limit.login_locked("admin", "ip:203.0.113.1") is not None
    assert _login(client, "admin", "test-admin-pw!").status_code == 200


def test_global_per_username_ceiling_stops_distributed_guessing(limits, monkeypatch):
    monkeypatch.setattr(settings, "rate_limit_login_failures", 5)
    monkeypatch.setattr(settings, "rate_limit_login_failures_global", 30)
    for i in range(30):
        rate_limit.record_login_failure("target", f"ip:198.51.100.{i}")
    # A fresh IP is now refused too: the botnet backstop
    assert rate_limit.login_locked("target", "ip:192.0.2.77") is not None
    assert rate_limit.login_locked("someone-else", "ip:192.0.2.77") is None


def test_default_login_limits(monkeypatch):
    from app.core.config import Settings

    s = Settings(_env_file=None)
    assert (
        s.rate_limit_login,
        s.rate_limit_login_failures,
        s.rate_limit_login_failures_global,
    ) == (10, 10, 200)


def test_successful_logins_do_not_count_as_failures(client, limits, monkeypatch):
    monkeypatch.setattr(settings, "rate_limit_login", 99)
    monkeypatch.setattr(settings, "rate_limit_login_failures", 1)
    for _ in range(3):
        assert _login(client, "admin", "test-admin-pw!").status_code == 200


def test_peek_does_not_record_a_hit():
    clock = FakeClock()
    limiter = SlidingWindowLimiter(clock=clock)
    assert limiter.peek("k", limit=1, window=60) is None
    assert limiter.peek("k", limit=1, window=60) is None
    limiter.hit("k", limit=1, window=60)
    clock.now += 10
    assert limiter.peek("k", limit=1, window=60) == 50


# ── ALLOW_ANONYMOUS_AI ─────────────────────────────────────────────────────


def test_anonymous_ai_allowed_by_default(client):
    assert settings.allow_anonymous_ai is True
    assert _visa_calls(client, 1)[0].status_code == 200


def test_anonymous_ai_refused_when_disabled(client, monkeypatch, admin_headers):
    monkeypatch.setattr(settings, "allow_anonymous_ai", False)
    r = _visa_calls(client, 1)[0]
    assert r.status_code == 401
    assert "sign in" in r.json()["detail"].lower()
    assert _visa_calls(client, 1, admin_headers)[0].status_code == 200


@pytest.mark.parametrize(
    "path", ["/api/search", "/api/discover", "/api/compare/destination", "/api/flights"]
)
def test_every_ai_router_requires_sign_in_when_disabled(client, monkeypatch, path):
    monkeypatch.setattr(settings, "allow_anonymous_ai", False)
    assert client.post(path, json={}).status_code == 401


def test_non_ai_routes_stay_public_when_disabled(client, monkeypatch):
    monkeypatch.setattr(settings, "allow_anonymous_ai", False)
    assert client.get("/health").status_code == 200
    assert client.get("/api/airports/search", params={"q": "ber"}).status_code == 200
