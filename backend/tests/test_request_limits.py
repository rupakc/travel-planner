"""Limits on what a request may carry: body size, field sizes, stored JSON."""

import json
import re
import time
import uuid

import pytest
from pydantic import ValidationError

from app.core import rate_limit
from app.core.body_limit import DEFAULT_MAX_BYTES, MB, BodyRule, BodySizeLimits
from app.core.config import settings
from app.core.json_guard import MAX_DEPTH, check_json, load_json_object
from app.schemas.request import MAX_TRIP_DAYS, DiscoveryRequest, TravelSearchRequest

BIG = "x" * (DEFAULT_MAX_BYTES + 1)


def _nested(levels: int) -> dict:
    value: dict = {}
    for _ in range(levels - 1):
        value = {"a": value}
    return value


# ── Request body size ────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "path", ["/api/auth/login", "/api/search", "/api/feedback", "/api/trips", "/nope"]
)
def test_every_route_has_a_default_limit(client, path):
    r = client.post(path, json={"username": BIG, "password": "x"})
    assert r.status_code == 413
    assert isinstance(r.json()["detail"], str)


def test_a_chunked_body_is_counted_as_it_arrives(client):
    def chunks():
        for _ in range(10):
            yield b"x" * 64 * 1024

    assert client.post("/api/auth/login", content=chunks()).status_code == 413


@pytest.mark.parametrize(
    "method,path", [("post", "/api/chat"), ("put", "/api/plans/1")]
)
def test_a_large_body_needs_a_sign_in(client, admin_headers, method, path):
    body = json.dumps({"messages": [], "selections": {"n": BIG}})
    send = getattr(client, method)
    assert send(path, content=body).status_code == 401
    bad = {"Authorization": "Bearer nonsense"}
    assert send(path, content=body, headers=bad).status_code == 401

    def chunks():
        yield body[:1000].encode()
        yield body[1000:].encode()

    assert send(path, content=chunks()).status_code == 401
    # signed in, it reaches the route
    headers = {**admin_headers, "Content-Type": "application/json"}
    assert send(path, content=body, headers=headers).status_code in (200, 404)


def test_a_real_sized_plan_is_saved_whole(client, admin_headers):
    selections = {"activities": [{"name": "Café Zoé 🎒", "about": BIG}]}
    r = client.post(
        "/api/plans",
        json={"name": "Big", "search_data": {}, "selections": selections},
        headers=admin_headers,
    )
    assert r.status_code == 200
    assert r.json()["selections"] == selections
    client.delete(f"/api/plans/{r.json()['id']}", headers=admin_headers)


def test_a_plan_over_its_own_limit_is_refused(client, admin_headers):
    r = client.post("/api/plans", content=b"x" * (2 * MB + 1), headers=admin_headers)
    assert (r.status_code, r.json()["detail"]) == (413, "That plan is too big to save.")


async def _call(app, body: bytes, *, path="/big", size=64):
    sent = []
    parts = [body[i : i + size] for i in range(0, len(body), size)] or [b""]

    async def receive():
        return {
            "type": "http.request",
            "body": parts.pop(0),
            "more_body": bool(parts),
        }

    async def send(message):
        sent.append(message)

    scope = {"type": "http", "method": "POST", "path": path, "headers": []}
    await app(scope, receive, send)
    return sent


async def test_large_bodies_share_one_budget_that_is_given_back():
    seen, held = [], []

    async def inner(scope, receive, send):
        body = b""
        while True:
            m = await receive()
            body += m["body"]
            if not m["more_body"]:
                break
        seen.append(body)
        held.append(limits.held)
        if len(seen) == 1:  # a second upload while the first is being handled
            answers.append(await _call(limits, b"b" * 900))

    answers: list = []
    limits = BodySizeLimits(
        inner,
        rules=[BodyRule("/big", 1000, signed_in=False)],
        default_max=100,
        budget=1500,
    )
    await _call(limits, b"a" * 900)
    assert seen == [b"a" * 900]
    assert answers[0][0]["status"] == 503
    assert (b"retry-after", b"5") in answers[0][0]["headers"]
    assert held == [900] and limits.held == 0
    await _call(limits, b"b" * 900)
    assert seen[-1] == b"b" * 900 and limits.held == 0
    # small bodies never wait
    limits.held = 1500
    await _call(limits, b"c" * 100)
    assert seen[-1] == b"c" * 100


# ── Validation errors ────────────────────────────────────────────────────────


def test_a_validation_error_never_repeats_the_input(client):
    secret = "hunter2" * 200
    r = client.post("/api/auth/login", json={"username": "u", "password": secret})
    assert r.status_code == 422
    assert "hunter2" not in r.text
    (error,) = r.json()["detail"]
    assert error["loc"] == ["body", "password"]
    assert set(error) == {"type", "loc", "msg"}


@pytest.mark.parametrize(
    "body",
    [
        b'{"username": NaN, "password": "x"}',
        b'{"username": "\\ud800", "password": "x"}',
        b'{"username": ["\\ud800"], "password": 1e999}',
        b"[" * 5000,
    ],
)
def test_odd_json_is_a_client_error(client, body):
    r = client.post(
        "/api/auth/login", content=body, headers={"Content-Type": "application/json"}
    )
    assert r.status_code in (400, 422)


# ── Limiter keys ─────────────────────────────────────────────────────────────


def test_long_limiter_keys_are_shortened_and_still_told_apart():
    limiter = rate_limit.SlidingWindowLimiter()
    a, b = "login:" + "a" * 5000, "login:" + "a" * 4999 + "b"
    assert limiter.hit(a, limit=1, window=60) is None
    assert limiter.hit(b, limit=1, window=60) is None
    assert limiter.hit(a, limit=1, window=60) is not None
    assert limiter.peek(a, limit=1, window=60) is not None
    assert max(len(k) for k in limiter._hits) <= rate_limit.MAX_KEY_LENGTH


def test_the_number_of_limiter_keys_is_capped():
    limiter = rate_limit.SlidingWindowLimiter(max_keys=3)
    for key in ("a", "b", "c", "a", "d"):
        limiter.hit(key, limit=9, window=60)
    assert list(limiter._hits) == ["c", "a", "d"]  # the longest unused one went


# ── Free-form JSON ───────────────────────────────────────────────────────────


def test_check_json_keeps_ordinary_values():
    value = {"a": [1, 2.5, None, True, "Zürich 🎒"], "b": {"c": {}}}
    assert check_json(value) == value
    assert check_json(_nested(MAX_DEPTH)) == _nested(MAX_DEPTH)


def test_check_json_refuses_what_json_cannot_carry():
    for bad in ({"n": float("nan")}, {"n": [float("inf")]}, _nested(MAX_DEPTH + 1)):
        with pytest.raises(ValueError):
            check_json(bad)
    assert check_json({"k\ud83c": "half \ud83c"}) == {"k\ufffd": "half \ufffd"}


@pytest.mark.parametrize("raw", ["", None, "nope", "[1]", "null", "[" * 100_000])
def test_unreadable_stored_json_loads_as_empty(raw):
    assert load_json_object(raw) == {}


@pytest.mark.parametrize(
    "raw",
    [
        '{"price": NaN}',
        '{"price": -Infinity}',
        '{"name": "half \\ud83c"}',
        json.dumps(_nested(900)),
    ],
)
def test_stored_json_can_always_be_sent(raw):
    json.dumps(load_json_object(raw), allow_nan=False, ensure_ascii=False).encode()


def _plan(client, headers, **extra):
    body = {"name": "P", "search_data": {}, "selections": {}, **extra}
    return client.post(
        "/api/plans",
        content=json.dumps(body),
        headers={**headers, "Content-Type": "application/json"},
    )


def test_plans_refuse_values_that_cannot_be_read_back(client, admin_headers):
    for bad in ({"n": float("nan")}, {"n": float("inf")}, _nested(200)):
        assert _plan(client, admin_headers, selections=bad).status_code == 422
        assert _plan(client, admin_headers, search_data=bad).status_code == 422
    r = _plan(client, admin_headers, name="Trip \ud83c", selections={"t": "\ud83c"})
    assert r.status_code == 200, r.text
    assert (r.json()["name"], r.json()["selections"]) == (
        "Trip \ufffd",
        {"t": "\ufffd"},
    )
    client.delete(f"/api/plans/{r.json()['id']}", headers=admin_headers)


def test_one_bad_stored_plan_does_not_hide_the_others(client, admin_headers):
    from app.db.database import get_connection

    good = _plan(client, admin_headers, name="Good").json()["id"]
    bad = _plan(client, admin_headers, name="Bad").json()["id"]
    raws = ['{"n": NaN}', "not json", '{"t": "\\ud83c"}', json.dumps(_nested(900))]
    try:
        for raw in raws:
            with get_connection() as conn:
                conn.execute(
                    "UPDATE plans SET selections = ?, search_data = ? WHERE id = ?",
                    (raw, raw, bad),
                )
            for path in ("/api/plans", "/api/trips", "/api/account/export"):
                r = client.get(path, headers=admin_headers)
                assert r.status_code == 200, (path, raw[:20])
            ids = {
                p["id"] for p in client.get("/api/plans", headers=admin_headers).json()
            }
            assert {good, bad} <= ids
            assert (
                client.get(f"/api/plans/{bad}", headers=admin_headers).status_code
                == 200
            )
    finally:
        for pid in (good, bad):
            client.delete(f"/api/plans/{pid}", headers=admin_headers)


# ── Search fields ────────────────────────────────────────────────────────────

_TRIP = {
    "origin": "London",
    "destination": "Tokyo",
    "departure_date": "2027-03-01",
    "nationality": "Indian",
}


def test_an_ordinary_search_and_a_year_long_trip_pass():
    TravelSearchRequest(
        **_TRIP, return_date="2027-03-10", destinations=["Kyoto", "Tokyo"]
    )
    TravelSearchRequest(**_TRIP, return_date="2028-03-01")


@pytest.mark.parametrize(
    "extra",
    [
        {"return_date": "2028-03-03"},
        {"return_date": "9999-12-31"},
        {"departure_date": "9999-12-31"},
        {"departure_date": "0001-01-01"},
        {"destination": "a" * 201},
        {"origin": "a" * 201},
        {"nationality": "a" * 201},
        {"destinations": ["Rome"] * 21},
        {"destinations": ["Rome", "a" * 201]},
        {"destination_nights": [1] * 21},
        {"adults": 10**9},
        {"budget_usd": float("inf")},
    ],
)
def test_search_fields_have_limits(extra):
    with pytest.raises(ValidationError):
        TravelSearchRequest(**{**_TRIP, **extra})


def test_discovery_shares_the_limits():
    base = {k: v for k, v in _TRIP.items() if k != "destination"}
    DiscoveryRequest(**base)
    for extra in ({"return_date": "9999-12-31"}, {"origin": "a" * 201}):
        with pytest.raises(ValidationError):
            DiscoveryRequest(**{**base, **extra})


def test_long_profile_lists_are_cut_not_refused():
    req = TravelSearchRequest(**_TRIP, interests=["food" * 100] * 80)
    assert len(req.interests) == 50 and len(req.interests[0]) == 200


def test_the_template_itinerary_is_bounded():
    from datetime import date

    from app.agents.orchestrator import TravelOrchestrator

    req = TravelSearchRequest(**_TRIP, return_date="2027-03-10")
    req.return_date = date(2100, 1, 1)
    build = TravelOrchestrator._build_fallback_itinerary
    assert len(build(None, req, {}, {})["days"]) == MAX_TRIP_DAYS + 1


def test_place_lookups_stay_fast_on_long_text():
    from app.agents.static_results import normalise_place

    started = time.perf_counter()
    place = normalise_place("word " * 20_000)
    assert len(place["tokens"]) < 200
    assert time.perf_counter() - started < 1
    assert normalise_place("BCN — Barcelona, Spain")["city"] == "barcelona"


def test_prep_of_an_old_plan_with_long_places_stays_fast(client, admin_headers):
    long = "word " * 3000
    search = {"destination": long, "nationality": long, "destinations": [long] * 60}
    pid = _plan(client, admin_headers, search_data=search).json()["id"]
    started = time.perf_counter()
    r = client.get(f"/api/trips/{pid}/prep", headers=admin_headers)
    assert r.status_code == 200
    assert time.perf_counter() - started < 3
    client.delete(f"/api/plans/{pid}", headers=admin_headers)


# ── Airport codes ────────────────────────────────────────────────────────────


def _airport_count() -> int:
    from app.db.database import get_connection

    with get_connection() as conn:
        return conn.execute("SELECT COUNT(*) FROM airports").fetchone()[0]


def test_unknown_codes_are_kept_as_typed_and_never_stored(client, monkeypatch):
    import ddgs

    def fail(*_a, **_kw):
        raise AssertionError("no web lookup while checking a request")

    monkeypatch.setattr(ddgs, "DDGS", fail)
    before = _airport_count()
    req = TravelSearchRequest(
        **{**_TRIP, "origin": "QQX", "destination": "XQZ"}, destinations=["QXQ", "XQZ"]
    )
    assert (req.origin, req.destination, req.destinations) == (
        "QQX",
        "XQZ",
        ["QXQ", "XQZ"],
    )
    assert _airport_count() == before


def test_city_codes_still_resolve(client):
    from app.db.database import lookup_iata

    assert lookup_iata("nyc")["city"] == "New York"
    assert lookup_iata("LHR")["iata_code"] == "LHR"


def _auth_headers(*, is_admin: bool) -> dict:
    from app.core.auth import create_access_token
    from app.db.users_db import create_user

    u = create_user(
        f"mr-{uuid.uuid4().hex[:8]}",
        "pw-123456789",
        is_admin=is_admin,
        email_verified=True,
    )
    return {"Authorization": f"Bearer {create_access_token({'sub': u['username']})}"}


def test_match_routes_are_rate_limited(client, monkeypatch):
    monkeypatch.setattr(settings, "rate_limit_enabled", True)
    monkeypatch.setattr(settings, "rate_limit_watch_match", 1)
    monkeypatch.setattr(rate_limit, "limiter", rate_limit.SlidingWindowLimiter())
    headers = _auth_headers(is_admin=False)  # a regular user is limited
    codes = [
        client.post("/api/fare-watches/match", json={}, headers=headers).status_code
        for _ in range(2)
    ]
    assert codes == [200, 429]


def test_match_routes_are_unlimited_for_admins(client, monkeypatch):
    monkeypatch.setattr(settings, "rate_limit_enabled", True)
    monkeypatch.setattr(settings, "rate_limit_watch_match", 1)
    monkeypatch.setattr(rate_limit, "limiter", rate_limit.SlidingWindowLimiter())
    headers = _auth_headers(is_admin=True)
    codes = [
        client.post("/api/fare-watches/match", json={}, headers=headers).status_code
        for _ in range(3)
    ]
    assert codes == [200, 200, 200]


# ── Chat ─────────────────────────────────────────────────────────────────────


def test_chat_refuses_a_very_long_message_in_plain_words(client, admin_headers):
    r = client.post(
        "/api/chat",
        json={"messages": [{"role": "user", "content": "a " * 10_001}]},
        headers=admin_headers,
    )
    assert r.status_code == 422
    assert "too long" in r.json()["detail"]


def test_a_long_chat_keeps_its_newest_turns():
    from app.api.routes.chat import MAX_HISTORY, ChatMessage, _bounded_history

    turns = [ChatMessage(role="user", content=str(i)) for i in range(200)]
    kept = _bounded_history(turns)
    assert len(kept) == MAX_HISTORY and kept[-1]["content"] == "199"
    old = [ChatMessage(role="assistant", content="z" * 50_000), turns[0]]
    assert len(_bounded_history(old)[0]["content"]) == 20_000


def test_every_chat_pattern_is_quick_on_repeated_text():
    from app.agents import chat_agent as ca

    patterns = {
        name: rx
        for name, rx in {**vars(ca), **ca._INTENT_MAP}.items()
        if isinstance(rx, re.Pattern)
    }
    assert len(patterns) > 12
    units = (
        "1 ",
        "1",
        " ",
        "plan ",
        "plan 1 ",
        "www.",
        "is ",
        "you are ",
        "from ",
        "-",
    )
    slowest = 0.0
    for unit in units:
        text = ca._one_line("1" + unit * (20_000 // len(unit)))
        for rx in patterns.values():
            started = time.perf_counter()
            rx.search(text)
            slowest = max(slowest, time.perf_counter() - started)
        started = time.perf_counter()
        ca.ChatAgent._infer_nights(text)
        slowest = max(slowest, time.perf_counter() - started)
    assert slowest < 0.5


def test_durations_are_still_understood_and_capped():
    from app.agents.chat_agent import ChatAgent

    nights = ChatAgent._infer_nights
    assert nights("a 10-day trip") == 9
    assert nights("a 10 –  day trip") == 9
    assert nights("2   weeks") == 14
    assert nights("3 days Barcelona, 4 days Paris, 3 days Rome") == 9
    assert nights("9999 weeks") == MAX_TRIP_DAYS
    assert nights("no dates yet") is None


def test_echoed_session_context_is_bounded():
    from app.agents.chat_agent import _bounded_context

    ctx = {
        "destination": "x" * 900,
        "num_travelers": 2,
        "destinations": ["Rome"] * 99,
        "nested": {"a": 1},
        "return_date": None,
    }
    out = _bounded_context(ctx)
    assert len(out["destination"]) == 300 and len(out["destinations"]) == 20
    assert "nested" not in out
    assert (out["num_travelers"], out["return_date"]) == (2, None)


# ── Password checks ──────────────────────────────────────────────────────────


def test_wrong_current_passwords_are_limited(client, monkeypatch):
    from app.db.users_db import create_user

    monkeypatch.setattr(settings, "rate_limit_enabled", True)
    monkeypatch.setattr(settings, "rate_limit_login_failures", 3)
    monkeypatch.setattr(rate_limit, "limiter", rate_limit.SlidingWindowLimiter())
    name, password = f"pw-{uuid.uuid4().hex[:8]}", "Correct-horse-9!"
    create_user(name, password)
    r = client.post("/api/auth/login", json={"username": name, "password": password})
    headers = {"Authorization": f"Bearer {r.json()['access_token']}"}

    def change(current):
        return client.post(
            "/api/auth/change-password",
            json={"current_password": current, "new_password": "Another-horse-9!"},
            headers=headers,
        ).status_code

    assert [change("wrong") for _ in range(4)] == [400, 400, 400, 429]
    assert change(password) == 429  # and the answer no longer depends on it
    r = client.request(
        "DELETE", "/api/account", json={"password": "wrong"}, headers=headers
    )
    assert r.status_code == 429
