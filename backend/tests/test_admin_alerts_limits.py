"""Admins are exempt from every per-user limit on the Alerts features, while
regular users are unchanged.

Three exemptions, matching the existing daily-AI-quota admin exemption
(``ai_quota._unlimited``):

  1. Per-user rate limits (covered end-to-end in ``test_rate_limit.py``).
  2. The active-watch cap (fare + price watches together,
     ``FARE_WATCH_MAX_ACTIVE_PER_USER``).
  3. The background SerpAPI call budget — admins bypass it entirely (both the
     per-user daily share and the shared daily cap), so their watches are never
     postponed for budget and their calls don't draw from the shared pool.
     Regular users are unchanged (per-user share + shared cap).
"""

import uuid

import pytest

from app.core.auth import create_access_token
from app.core.cache import get_cache
from app.core.config import settings
from app.db import alerts_db, fare_watch_db, notifications_db, users_db
from app.db.database import get_connection
from app.db.users_db import create_user
from app.services import fare_watch, price_watch

from .price_watch_fakes import FakeSource


@pytest.fixture(autouse=True)
def _env(monkeypatch, client):
    monkeypatch.setattr("app.db.users_db._hash", lambda pw: "unused")
    monkeypatch.setattr(settings, "serpapi_key", "test-key")
    monkeypatch.setattr(settings, "smtp_host", "")
    monkeypatch.setattr(settings, "fare_watch_max_active_per_user", 3)
    alerts_db.create_alert_tables()
    notifications_db.create_notifications_table()
    with get_connection() as conn:
        conn.execute("DELETE FROM fare_watch_quota")
        conn.execute("DELETE FROM fare_watch_user_quota")
    get_cache().clear()


@pytest.fixture
def src():
    s = FakeSource()
    s.kind = "hotel"
    old = price_watch.get_source("hotel")
    price_watch.register_source(s)
    yield s
    price_watch.unregister_source("hotel")
    if old is not None:
        price_watch.register_source(old)


def _mk(*, is_admin: bool):
    u = create_user(
        f"al-{uuid.uuid4().hex[:8]}",
        "pw-123456789",
        is_admin=is_admin,
        email_verified=True,
    )
    return u, {"Authorization": f"Bearer {create_access_token({'sub': u['username']})}"}


def _quick(client, h, name):
    body = {
        "kind": "hotel",
        "title": name,
        "spec": {"name": name, "price": 400.0},
        "surface": "results",
    }
    return client.post("/api/alerts/quick-watch", json=body, headers=h)


# ── users_db.is_admin ───────────────────────────────────────────────────────


def test_is_admin_true_for_admin_false_otherwise():
    admin, _ = _mk(is_admin=True)
    regular, _ = _mk(is_admin=False)
    assert users_db.is_admin(admin["id"]) is True
    assert users_db.is_admin(regular["id"]) is False
    assert users_db.is_admin("no-such-id") is False
    assert users_db.is_admin(None) is False


# ── Active-watch cap (price_watch.limit_reached_for) ────────────────────────


def test_limit_reached_for_never_true_for_admins(monkeypatch):
    """An admin dict is never capped, whatever the active count or the cap."""
    monkeypatch.setattr(settings, "fare_watch_max_active_per_user", 0)
    assert price_watch.limit_reached_for({"id": "x", "is_admin": True}) is False


def test_limit_reached_for_still_caps_regular_users(client, monkeypatch, src):
    """A non-admin is capped exactly as before (shared fare + price count)."""
    monkeypatch.setattr(settings, "fare_watch_max_active_per_user", 2)
    regular, h = _mk(is_admin=False)
    assert price_watch.limit_reached_for(regular) is False
    for n in range(2):
        assert _quick(client, h, f"H{n}").status_code == 201
    # At the cap now: the service gate reports it.
    assert price_watch.limit_reached_for(regular) is True


# ── Active-watch cap end to end (quick-watch) ───────────────────────────────


def test_admin_creates_watches_past_the_cap(client, src):
    """The cap is 3. A regular user is blocked at it; an admin sails past."""
    _, reg_h = _mk(is_admin=False)
    for n in range(3):
        assert _quick(client, reg_h, f"R{n}").status_code == 201
    blocked = _quick(client, reg_h, "R-over")
    assert blocked.status_code == 409 and blocked.json()["error_code"] == "watch_limit"

    _, admin_h = _mk(is_admin=True)
    for n in range(8):  # well past the cap of 3
        r = _quick(client, admin_h, f"A{n}")
        assert r.status_code == 201, r.text


# ── SerpAPI budget bypass (fare_watch.budget_exempt) ────────────────────────
# Admins bypass the SerpAPI call budget entirely — both the per-user daily
# share and the shared daily cap. The scheduler consults budget_exempt before
# reserving; the end-to-end "never postponed / never counted" behaviour is
# covered in test_price_watch_check.py and test_fare_watch_check.py.


def test_budget_exempt_true_for_admins_only(monkeypatch):
    admin, _ = _mk(is_admin=True)
    regular, _ = _mk(is_admin=False)
    assert fare_watch.budget_exempt(admin["id"]) is True
    assert fare_watch.budget_exempt(regular["id"]) is False
    assert fare_watch.budget_exempt("no-such-id") is False
    assert fare_watch.budget_exempt(None) is False


def test_regular_users_are_still_bound_by_share_and_total(monkeypatch):
    """The reserve path is unchanged for non-admins: the per-user share throttles
    first, and the shared daily budget caps everyone."""
    monkeypatch.setattr(settings, "fare_watch_daily_call_budget", 10)
    monkeypatch.setattr(settings, "fare_watch_user_daily_share", 0.2)  # share = 2
    regular, _ = _mk(is_admin=False)
    other, _ = _mk(is_admin=False)
    day = "2026-11-04"
    budget = settings.fare_watch_daily_call_budget

    def reserve(uid, n):
        assert fare_watch.budget_exempt(uid) is False  # the scheduler would reserve
        return fare_watch_db.reserve_calls(
            day, n, budget, user_id=uid, user_cap=fare_watch.user_daily_cap()
        )

    # Per-user share of 2 throttles the regular user even with pool to spare.
    assert reserve(regular["id"], 2) is True
    assert reserve(regular["id"], 1) is False
    # The shared daily budget still caps a second regular user (8 left → 8 ok).
    assert reserve(other["id"], 2) is True  # other's own share
    assert fare_watch_db.calls_used(day) == 4
