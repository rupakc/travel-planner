"""The Alerts feature stays usable with no SerpAPI key.

Without live prices a client must still be able to discover the feature, list
watches of every kind, and read the story / savings / suggestions models —
only *creating* a watch (which needs a live baseline) is honestly refused with
503. This locks in the "live prices off vs pending" UX the frontend relies on.
"""

import uuid
from datetime import UTC, datetime, timedelta

import pytest

from app.core.auth import create_access_token
from app.core.config import settings
from app.db import (
    alerts_db,
    fare_watch_db,
    notifications_db,
    plans_db,
    price_watch_db,
)
from app.db.database import get_connection
from app.db.users_db import create_user

NOW = datetime.now(UTC)


@pytest.fixture(autouse=True)
def _env(monkeypatch, client):
    monkeypatch.setattr("app.db.users_db._hash", lambda pw: "unused")
    monkeypatch.setattr(settings, "serpapi_key", "")  # no live prices anywhere
    alerts_db.create_alert_tables()
    notifications_db.create_notifications_table()
    fare_watch_db.create_fare_watch_tables()
    price_watch_db.create_price_watch_tables()
    plans_db.create_plans_table()
    with get_connection() as conn:
        conn.execute("DELETE FROM fare_watch_quota")
        conn.execute("DELETE FROM fare_watch_user_quota")


def _user():
    u = create_user(f"kl-{uuid.uuid4().hex[:8]}", "pw-123456789")
    h = {"Authorization": f"Bearer {create_access_token({'sub': u['username']})}"}
    return u, h


def _flight_row(user):
    return fare_watch_db.create_watch(
        user["id"],
        {
            "origin_code": "BER",
            "destination_code": "LIS",
            "origin_label": "Berlin",
            "destination_label": "Lisbon",
            "departure_date": (NOW + timedelta(days=40)).date().isoformat(),
            "num_travelers": 1,
        },
        now=NOW,
    )


def _price_row(user, kind):
    return price_watch_db.create_watch(
        user["id"],
        {
            "kind": kind,
            "title": f"A {kind}",
            "subject": {"name": "x"},
            "expires_on": (NOW + timedelta(days=40)).date().isoformat(),
        },
        now=NOW,
    )


def test_config_advertises_all_kinds_without_key(client):
    alerts = client.get("/api/config").json()["alerts"]
    assert alerts["live_prices"] is False
    assert alerts["kinds"] == ["flight", "hotel", "activity", "trip"]


def test_lists_work_without_key(client):
    _, h = _user()
    assert client.get("/api/fare-watches", headers=h).status_code == 200
    assert client.get("/api/price-watches", headers=h).status_code == 200
    for kind in ("hotel", "activity", "trip"):
        r = client.get(f"/api/price-watches?kind={kind}", headers=h)
        assert r.status_code == 200 and r.json() == []


def test_summary_works_without_key(client):
    _, h = _user()
    r = client.get("/api/alerts/summary", headers=h)
    assert r.status_code == 200
    body = r.json()
    assert body["total_usd"] == 0.0 and body["watches_active"] == 0


def test_story_works_without_key_for_every_kind(client):
    u, h = _user()
    fid = _flight_row(u)["id"]
    r = client.get(f"/api/alerts/watches/flight/{fid}/story", headers=h)
    assert r.status_code == 200 and r.json()["live_prices"] is False
    for kind in ("hotel", "activity", "trip"):
        wid = _price_row(u, kind)["id"]
        r = client.get(f"/api/alerts/watches/{kind}/{wid}/story", headers=h)
        assert r.status_code == 200, r.text
        assert r.json()["live_prices"] is False


def test_suggestions_work_without_key(client):
    u, h = _user()
    pid = plans_db.save_plan(
        u["username"],
        "Trip",
        {
            "origin": "LIS",
            "destination": "JFK",
            "departure_date": (NOW + timedelta(days=40)).date().isoformat(),
            "return_date": (NOW + timedelta(days=47)).date().isoformat(),
            "num_travelers": 2,
        },
        {},
    )
    pid = pid if isinstance(pid, int) else pid["id"]
    r = client.get(f"/api/alerts/suggestions?plan_id={pid}", headers=h)
    assert r.status_code == 200
    assert r.json()["live_prices"] is False


def test_creating_a_watch_is_honestly_refused_without_key(client):
    _, h = _user()
    # One-tap quick watch for every kind: 503 with the shared error code.
    for kind, spec in (
        (
            "flight",
            {
                "origin": "LIS",
                "destination": "JFK",
                "departure_date": "2027-01-01",
                "return_date": "2027-01-08",
            },
        ),
        ("hotel", {"name": "Lumen"}),
        ("activity", {"name": "Walk", "city": "Lisbon"}),
        ("trip", {"plan_id": 1}),
    ):
        r = client.post(
            "/api/alerts/quick-watch",
            json={"kind": kind, "title": "t", "spec": spec, "surface": "results"},
            headers=h,
        )
        assert r.status_code == 503, (kind, r.text)
        assert r.json()["error_code"] == "live_prices_off"
    # The legacy create routes are refused the same way.
    assert (
        client.post(
            "/api/fare-watches",
            json={
                "origin": "LIS",
                "destination": "JFK",
                "departure_date": "2027-01-01",
            },
            headers=h,
        ).status_code
        == 503
    )
    assert (
        client.post(
            "/api/price-watches",
            json={"kind": "hotel", "hotel": {"name": "Lumen"}},
            headers=h,
        ).status_code
        == 503
    )
