"""Daily AI use by weight and paid searches (``core/paid_usage.py``)."""

import asyncio
import uuid
from datetime import UTC, datetime

import pytest

from app.core import ai_quota, llm, paid_usage
from app.core.config import settings
from app.core.errors import ApiError
from app.db import oauth_db, users_db
from app.db.database import get_connection
from app.services import account_data, serp_flights


@pytest.fixture(autouse=True)
def _on(client, monkeypatch):
    monkeypatch.setattr(settings, "ai_daily_quota_enabled", True)
    with get_connection() as conn:
        conn.execute("DELETE FROM ai_usage_daily")
    yield
    paid_usage._caller.set(None)


def _user(email=None):
    name = f"p{uuid.uuid4().hex[:10]}"
    return users_db.create_user(name, "pw-long-enough-123", email=email)


def _answer(tokens_in, tokens_out=0, **extra):
    llm._log_usage(
        "t",
        "agent",
        llm.LLMResponse(
            text="", usage={"input_tokens": tokens_in, "output_tokens": tokens_out}
        ),
        0.0,
        extra=extra,
    )


def test_a_large_request_uses_more_than_a_small_one():
    small, large = "user:small", "user:large"
    paid_usage.set_caller(small, False)
    _answer(1000, 100)
    paid_usage.set_caller(large, False)
    _answer(100_000, 100)
    _answer(0, search_queries=1)
    assert paid_usage.used(small, "ai_units") == 1600
    assert paid_usage.used(large, "ai_units") == 100_600 + 30_000
    assert paid_usage.used("site", "ai_units") == 1600 + 130_600


def test_new_requests_stop_at_the_allowance(monkeypatch):
    monkeypatch.setattr(settings, "ai_daily_units_user", 1000)
    monkeypatch.setattr(settings, "ai_daily_units_site", 0)
    user = _user()
    key = f"user:{user['id']}"
    ai_quota.consume_key("chat", key, user)
    paid_usage.set_caller(key, False)
    _answer(1000)
    with pytest.raises(ApiError) as exc:
        ai_quota.consume_key("chat", key, user)
    assert exc.value.code == "ai_daily_quota" and exc.value.status == 429
    assert ai_quota.usage(user)["buckets"]["chat"]["used"] == 1  # not counted
    ai_quota.consume_key("chat", key, {**user, "is_admin": 1})
    other = _user()
    ai_quota.consume_key("chat", f"user:{other['id']}", other)


@pytest.mark.parametrize(
    "spent,allowed",
    [(0, 1000), (5000, 1000), (7500, 500), (10_000, 100), (99_000, 100)],
)
def test_allowances_shrink_as_the_site_budget_goes(monkeypatch, spent, allowed):
    monkeypatch.setattr(settings, "ai_daily_units_user", 1000)
    monkeypatch.setattr(settings, "ai_daily_units_site", 10_000)
    if spent:
        _answer(spent)
    assert paid_usage.ai_allowance(paid_usage._day()) == allowed


def test_the_route_and_its_tasks_know_the_caller(client, monkeypatch, admin_headers):
    from app.agents.visa_agent import VisaAgent

    async def run(self, request):
        await asyncio.create_task(asyncio.sleep(0))
        _answer(500)
        return {"requirement": {}}

    monkeypatch.setattr(VisaAgent, "run", run)
    trip = {
        "origin": "New York",
        "destination": "Tokyo, Japan",
        "departure_date": "2027-09-01",
        "return_date": "2027-09-08",
        "nationality": "American",
    }
    assert client.post("/api/visa", json=trip, headers=admin_headers).status_code == 200
    admin = users_db.get_user_by_username("admin")
    for _ in range(50):  # counted in a worker thread
        if paid_usage.used(f"user:{admin['id']}", "ai_units"):
            break
        asyncio.run(asyncio.sleep(0.02))
    assert paid_usage.used(f"user:{admin['id']}", "ai_units") == 500


def _take(n=1, extra=False):
    return asyncio.run(paid_usage.take_searches(n, extra=extra))


def test_paid_searches_are_reserved_whole_and_fares_keep_half(monkeypatch):
    monkeypatch.setattr(settings, "serpapi_user_daily_calls", 6)
    monkeypatch.setattr(settings, "serpapi_daily_call_budget", 8)
    assert _take(50)  # nobody is asking: a watch, with its own budget
    paid_usage.set_caller("user:a", False)
    assert _take(3, extra=True) and not _take(1, extra=True)
    assert not _take(4)  # all or none
    assert _take(3) and not _take(1)
    paid_usage.set_caller("user:b", False)
    assert not _take(3) and _take(2)  # the site's budget
    assert paid_usage.used("user:b", "paid_searches") == 2


def test_a_flight_search_over_budget_makes_no_call(monkeypatch):
    from app.schemas.request import TravelSearchRequest

    async def call(_params):
        raise AssertionError("called")

    monkeypatch.setattr(serp_flights, "_call", call)
    monkeypatch.setattr(settings, "serpapi_user_daily_calls", 3)
    paid_usage.set_caller("user:c", False)
    trip = TravelSearchRequest(
        origin="JFK",
        destination="LHR",
        departure_date="2027-03-01",
        return_date="2027-03-08",
        nationality="American",
    )
    with pytest.raises(serp_flights.SerpAPIError) as exc:
        asyncio.run(serp_flights.search("k", trip))
    assert exc.value.quota_exceeded


def _link(user_id, subject):
    oauth_db.add_identity(
        user_id,
        "google",
        subject,
        email=None,
        email_verified=False,
        display_name=None,
        picture_url=None,
        secret_enc=None,
    )


def test_usage_survives_deleting_and_recreating_the_account():
    subject = f"sub-{uuid.uuid4().hex}"
    first = _user()
    _link(first["id"], subject)
    paid_usage.set_caller(f"user:{first['id']}", False)
    _answer(700)
    ai_quota.consume_key("search", f"user:{first['id']}", first)
    account_data.delete_rows(first)
    with get_connection() as conn:
        keys = [r[0] for r in conn.execute("SELECT user_key FROM ai_usage_daily")]
    assert not any(first["id"] in k or subject in k for k in keys)

    second = _user()
    assert paid_usage.used(f"user:{second['id']}", "ai_units") == 0
    _link(second["id"], subject)
    assert paid_usage.used(f"user:{second['id']}", "ai_units") == 700
    assert ai_quota.usage(second)["buckets"]["search"]["used"] == 1
    # somebody else starts at zero
    third = _user()
    _link(third["id"], subject + "x")
    assert paid_usage.used(f"user:{third['id']}", "ai_units") == 0


def test_kept_usage_goes_the_next_day():
    from app.db import accounts_schema

    with get_connection() as conn:
        for day, key in (("2020-01-01", "kept:x"), (paid_usage._day(), "kept:x")):
            paid_usage._add(conn, day, key, "ai_units", 1)
    accounts_schema.purge_expired(datetime.now(UTC))
    assert paid_usage.used("kept:x", "ai_units", "2020-01-01") == 0
    assert paid_usage.used("kept:x", "ai_units") == 1
