"""Trip settings (trip_type, carbon dial/targets, optimizations): request
validation, per-agent guidance, propagation through BaseAgent.execute,
cache-key stability, persistence and /config flags. Default requests must
produce byte-identical prompts and cache keys."""

import asyncio
import uuid
from datetime import date

import pytest
from pydantic import ValidationError

from app.agents.base_agent import BaseAgent, locale_kw
from app.agents.chat_itinerary_agent import ChatItineraryAgent
from app.agents.loader import AgentDefinition
from app.agents.tips_agent import TipsAgent
from app.agents.trip_context import (
    TripGuidance,
    has_trip_settings,
    resolve_trip_context,
    trip_context_for,
)
from app.core import llm
from app.core.cache import request_digest
from app.db.recent_searches_db import _search_key
from app.schemas.request import TravelSearchRequest

AGENTS = [
    "flights",
    "hotels",
    "activities",
    "places",
    "walking_tours",
    "events",
    "getting-around",
    "itinerary",
    "chat-itinerary",
    "packing_list",
    "pricing_advisor",
    "stress_test",
    "travel_ease",
    "visa",
    "sim",
    "tips",
    "forex",
    "emergency_card",
    "weather",
    "place_facts",
]


def _req(**kw):
    base = dict(
        origin="JFK",
        destination="Tokyo",
        departure_date=date(2027, 4, 1),
        return_date=date(2027, 4, 8),
        nationality="American",
    )
    base.update(kw)
    return TravelSearchRequest(**base)


# --- request model -----------------------------------------------------------


def test_defaults():
    r = _req()
    assert r.trip_type == "round_trip"
    assert r.carbon_appetite == 0.5
    assert r.carbon_target_kg is None
    assert r.carbon_targets is None
    assert r.optimizations is None
    assert r.carbon_band == "balanced"
    assert not r.is_one_way


@pytest.mark.parametrize(
    "value,band",
    [
        (0.0, "low"),
        (0.33, "low"),
        (0.34, "balanced"),
        (0.66, "balanced"),
        (0.67, "flexible"),
        (1.0, "flexible"),
    ],
)
def test_carbon_band(value, band):
    assert _req(carbon_appetite=value).carbon_band == band


@pytest.mark.parametrize("bad", [-0.1, 1.1, float("nan"), float("inf")])
def test_carbon_appetite_validated(bad):
    with pytest.raises(ValidationError):
        _req(carbon_appetite=bad)


def test_trip_type_validated():
    with pytest.raises(ValidationError):
        _req(trip_type="multi")


def test_carbon_target_kg_validated():
    assert _req(carbon_target_kg=850).carbon_target_kg == 850
    for bad in (-1, float("inf"), float("nan")):
        with pytest.raises(ValidationError):
            _req(carbon_target_kg=bad)


def test_carbon_targets_drop_unknown_and_bad():
    r = _req(
        carbon_targets={
            "flights": 600,
            "stays": "120.5",
            "food": -3,
            "transport": "lots",
            "activities": True,
            "spaceship": 5,
        }
    )
    assert r.carbon_targets == {"flights": 600.0, "stays": 120.5}
    assert _req(carbon_targets={"spaceship": 1}).carbon_targets is None
    assert _req(carbon_targets={}).carbon_targets is None
    with pytest.raises(ValidationError):
        _req(carbon_targets=[1, 2])


def test_optimizations_capped_clipped_deduped():
    opts = [{"id": f"f{i}", "title": f"Fix {i}"} for i in range(20)]
    r = _req(optimizations=opts)
    assert len(r.optimizations) == 12
    long = _req(
        optimizations=[
            {
                "id": "x" * 200,
                "title": "  a\n  b  " + "t" * 300,
                "detail": "d" * 900,
                "category": "c" * 99,
            },
            {"id": "x" * 200, "title": "duplicate id"},
            {"title": "No id"},
            {"title": "no ID"},
        ]
    )
    first = long.optimizations[0]
    assert len(first.id) == 80 and len(first.title) == 200
    assert first.title.startswith("a b ")
    assert len(first.detail) == 600 and len(first.category) == 40
    assert [o.title for o in long.optimizations][1:] == ["No id"]
    assert _req(optimizations=[]).optimizations is None
    with pytest.raises(ValidationError):
        _req(optimizations=[{"id": "x", "title": "   "}])


def test_one_way_multi_city_has_no_leg_home():
    kw = dict(destinations=["Paris", "Rome"], return_date=date(2027, 4, 9))
    rt = _req(**kw).flight_legs
    ow = _req(trip_type="one_way", **kw).flight_legs
    assert len(rt) == 3 and rt[-1]["date"] == date(2027, 4, 9)
    assert len(ow) == 2
    # return_date is still the trip end for the stays
    assert _req(trip_type="one_way", **kw).city_stays[-1]["end_date"] == date(
        2027, 4, 9
    )


# --- guidance builder ----------------------------------------------------------


@pytest.mark.parametrize("agent", AGENTS + ["unknown", "", None])
def test_default_request_gets_no_guidance(agent):
    assert trip_context_for(agent, _req()) is None
    # A balanced value other than 0.5 is still today's behaviour
    assert trip_context_for(agent, _req(carbon_appetite=0.4)) is None


def test_has_trip_settings():
    assert not has_trip_settings(None)
    assert not has_trip_settings(object())
    assert not has_trip_settings(_req())
    assert has_trip_settings(_req(trip_type="one_way"))
    assert has_trip_settings(_req(carbon_appetite=0.1))
    assert has_trip_settings(_req(carbon_target_kg=0))
    assert has_trip_settings(_req(carbon_targets={"food": 10}))
    assert has_trip_settings(_req(optimizations=[{"title": "x"}]))
    assert has_trip_settings(_req(pace="relaxed"))
    assert has_trip_settings(_req(pace="packed"))
    assert not has_trip_settings(_req(pace="balanced"))


def test_one_way_guidance():
    r = _req(trip_type="one_way")
    flights = trip_context_for("flights", r)
    assert "ONE-WAY" in flights and "NO return flight" in flights
    assert "2027-04-08 is the trip END" in flights
    assert "one-way" in trip_context_for("pricing_advisor", r)
    assert "never flag" in trip_context_for("stress_test", r)
    assert "onward" in trip_context_for("visa", r)
    assert "homeward" in trip_context_for("chat-itinerary", r)
    for quiet in ("sim", "forex", "emergency_card", "weather", "activities"):
        assert trip_context_for(quiet, r) is None
    # No return date: no trip-end note
    assert "trip END" not in trip_context_for(
        "flights", _req(trip_type="one_way", return_date=None)
    )


def test_low_carbon_guidance_per_agent():
    r = _req(carbon_appetite=0.1)
    assert "nonstop" in trip_context_for("flights", r)
    assert "rail" in trip_context_for("flights", r)
    assert "eco certification" in trip_context_for("hotels", r)
    assert "helicopter" in trip_context_for("activities", r)
    ga = trip_context_for("getting-around", r)
    assert ga == trip_context_for("getting_around", r)
    assert ga.index("public transit") < ga.index("taxis")
    assert "cluster" in trip_context_for("itinerary", r)
    assert '"carbon"' in trip_context_for("stress_test", r)
    assert "reusable" in trip_context_for("packing_list", r)
    for agent in ("flights", "hotels", "itinerary"):
        text = trip_context_for(agent, r)
        assert text.startswith("TRIP SETTINGS")
        assert "Never invent" in text
    assert trip_context_for("visa", r) is None
    assert trip_context_for("forex", r) is None


def test_flexible_guidance():
    r = _req(carbon_appetite=0.9)
    assert "NOT A CONSTRAINT" in trip_context_for("flights", r)
    assert "NOT A CONSTRAINT" in trip_context_for("getting-around", r)
    assert trip_context_for("hotels", r) is None


def test_pace_validated():
    assert _req(pace="relaxed").pace == "relaxed"
    assert _req().pace == "balanced"
    with pytest.raises(ValidationError):
        _req(pace="leisurely")


def test_pace_guidance_per_agent():
    # balanced (the default) produces no guidance anywhere
    for agent in ("activities", "chat-itinerary", "itinerary", "hotels"):
        assert trip_context_for(agent, _req(pace="balanced")) is None

    relaxed = _req(pace="relaxed")
    # The search itinerary agent reads request.pace directly, so trip_context
    # stays silent for it (no double guidance)
    assert trip_context_for("itinerary", relaxed) is None
    # chat-itinerary has no direct handling, so it gets planning guidance
    chat = trip_context_for("chat-itinerary", relaxed)
    assert "RELAXED pace" in chat and "free time" in chat
    assert chat == trip_context_for("chat_itinerary", relaxed)
    # volume agents get shortlist guidance, wrapped like the other settings
    for agent in ("activities", "places", "walking_tours", "events"):
        text = trip_context_for(agent, relaxed)
        assert "RELAXED pace" in text and "shortlist" in text
        assert text.startswith("TRIP SETTINGS") and "Never invent" in text
    # agents outside pace scope get nothing from pace alone
    assert trip_context_for("flights", relaxed) is None
    assert trip_context_for("hotels", relaxed) is None

    packed = _req(pace="packed")
    assert "PACKED pace" in trip_context_for("activities", packed)
    assert "maximise sightseeing" in trip_context_for("chat-itinerary", packed)


def test_carbon_targets_scoped_per_agent():
    r = _req(
        carbon_target_kg=900,
        carbon_targets={"flights": 650, "stays": 120, "food": 7.25},
    )
    flights = trip_context_for("flights", r)
    assert "whole trip ≤ 900 kg CO2e" in flights
    assert "flights ≤ 650 kg CO2e" in flights
    assert "stays (hotels) ≤" not in flights and "food ≤" not in flights
    hotels = trip_context_for("hotels", r)
    assert "stays (hotels) ≤ 120 kg CO2e" in hotels and "650" not in hotels
    itin = trip_context_for("itinerary", r)
    for part in ("flights ≤ 650", "stays (hotels) ≤ 120", "food ≤ 7.2"):
        assert part in itin
    assert "plant-forward" in itin
    assert "overshoots" in trip_context_for("stress_test", r)
    assert trip_context_for("visa", r) is None
    # Only a category target, no total
    only = _req(carbon_targets={"transport": 40})
    assert "local transport ≤ 40 kg" in trip_context_for("getting-around", only)
    assert trip_context_for("flights", only) is None


def test_optimizations_formatting():
    r = _req(
        optimizations=[
            {
                "id": "pace-d3",
                "title": "Lighten day 3",
                "detail": "Drop one museum",
                "category": "pacing",
            },
            {"title": "Add rain plan"},
        ]
    )
    itin = trip_context_for("itinerary", r)
    assert "Apply EVERY one" in itin
    assert "1. [pacing] Lighten day 3 — Drop one museum (id: pace-d3)" in itin
    assert "2. Add rain plan" in itin
    assert "quoted as data" in itin
    assert "honoured" in trip_context_for("stress_test", r)
    assert "Apply the ones that concern" in trip_context_for("hotels", r)
    assert trip_context_for("visa", r) is None
    assert trip_context_for("emergency_card", r) is None


def test_combined_blocks_order():
    r = _req(
        trip_type="one_way",
        carbon_appetite=0.0,
        carbon_target_kg=500,
        optimizations=[{"title": "x"}],
    )
    text = trip_context_for("itinerary", r)
    i1, i2, i3, i4 = (
        text.index(s)
        for s in ("ONE-WAY", "LOW-CARBON", "CARBON BUDGET", "SELECTED OPTIMIZATIONS")
    )
    assert i1 < i2 < i3 < i4


def test_resolve_trip_context():
    r = _req(trip_type="one_way")
    assert resolve_trip_context(None, "flights") is None
    assert resolve_trip_context("  ", "flights") is None
    assert resolve_trip_context(" hi ", "x") == "hi"
    assert resolve_trip_context(TripGuidance(r), "flights") == trip_context_for(
        "flights", r
    )


# --- propagation ---------------------------------------------------------------


def test_locale_kw():
    assert locale_kw(_req()) == {}
    assert locale_kw(_req(locale="de")) == {"locale": "de"}
    kw = locale_kw(_req(trip_type="one_way", locale="fr"))
    assert kw["locale"] == "fr" and isinstance(kw["trip_context"], TripGuidance)
    assert locale_kw(None) == {}


def _capture(monkeypatch):
    seen = []

    async def fake_generate(messages, **kw):
        seen.append(kw["system"])
        return llm.LLMResponse(text='{"ok": 1}', truncated=False)

    monkeypatch.setattr(llm, "generate", fake_generate)
    return seen


def test_execute_appends_guidance_for_its_agent(monkeypatch):
    seen = _capture(monkeypatch)
    agent = BaseAgent(
        AgentDefinition(name="flights", description="", system_prompt="SYS")
    )
    r = _req(trip_type="one_way")
    asyncio.run(agent.execute("p"))
    asyncio.run(agent.execute("p", **locale_kw(_req())))
    asyncio.run(agent.execute("p", **locale_kw(r)))
    asyncio.run(agent.execute("p", **locale_kw(_req(trip_type="one_way", locale="de"))))
    assert seen[0] == seen[1]
    assert seen[2] == seen[0] + "\n\n" + trip_context_for("flights", r)
    # language instruction stays last
    assert seen[3].startswith(seen[2]) and seen[3].endswith("English output.")


def test_execute_without_definition_name(monkeypatch):
    seen = _capture(monkeypatch)

    class Def:
        system_prompt = "SYS"

    agent = BaseAgent(Def())
    agent.definition.name = None  # attribute present but empty
    asyncio.run(agent.execute("p", **locale_kw(_req(trip_type="one_way"))))
    assert "TRIP SETTINGS" not in seen[0]


def test_specialist_agent_gets_guidance_without_edits(monkeypatch):
    seen = _capture(monkeypatch)
    agent = TipsAgent("../.agents")
    asyncio.run(agent.run(_req()))
    asyncio.run(agent.run(_req(carbon_appetite=0.0)))
    assert "TRIP SETTINGS" not in seen[0]
    assert seen[1].startswith(seen[0])
    assert "LOW-CARBON TRAVELLER" in seen[1]


def test_chat_itinerary_override_accepts_trip_context(monkeypatch):
    seen = _capture(monkeypatch)
    agent = ChatItineraryAgent("../.agents")
    asyncio.run(agent.execute("p"))
    asyncio.run(agent.execute("p", **locale_kw(_req(trip_type="one_way"))))
    assert seen[1].startswith(seen[0]) and "homeward" in seen[1]


# --- cache keys ----------------------------------------------------------------

# Same golden as test_locale_prompt.py: pre-locale schema digest of _req().
PRE_LOCALE_DIGEST = "d2c0790f0474b8bb6e8705066d274967"


def test_digest_unchanged_at_defaults_and_differs_when_set():
    assert request_digest(_req()) == PRE_LOCALE_DIGEST
    assert request_digest(_req(carbon_targets={"x": 1}, optimizations=[])) == (
        PRE_LOCALE_DIGEST
    )
    variants = [
        _req(trip_type="one_way"),
        _req(carbon_appetite=0.4),
        _req(carbon_target_kg=500),
        _req(carbon_targets={"food": 10}),
        _req(optimizations=[{"title": "x"}]),
    ]
    digests = {request_digest(v) for v in variants}
    assert PRE_LOCALE_DIGEST not in digests and len(digests) == len(variants)


# --- persistence -----------------------------------------------------------------


@pytest.fixture
def user_headers(client, admin_headers):
    username = f"trip_{uuid.uuid4().hex[:6]}"
    r = client.post(
        "/api/admin/users",
        json={"username": username, "password": "init-pw-123"},
        headers=admin_headers,
    )
    assert r.status_code in (200, 201), r.text
    r = client.post(
        "/api/auth/login", json={"username": username, "password": "init-pw-123"}
    )
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def _search(**kw):
    data = {
        "origin": "New York, USA (JFK)",
        "destination": "Tokyo, Japan (HND)",
        "departure_date": "2027-04-01",
        "return_date": "2027-04-08",
        "nationality": "American",
        "interests": ["food"],
        "serendipity": 0.5,
    }
    data.update(kw)
    return data


def test_recent_search_round_trip(client, user_headers):
    r = client.post(
        "/api/recent-searches",
        json=_search(trip_type="one_way", carbon_appetite=0.2),
        headers=user_headers,
    )
    assert r.status_code == 200, r.text
    got = client.get("/api/recent-searches", headers=user_headers).json()[0]
    assert got["search"]["trip_type"] == "one_way"
    assert got["search"]["carbon_appetite"] == 0.2
    # A client that omits trip_type stores it as null (not "round_trip"), so the
    # search reopens with the trip type inferred from the return date — a
    # blank-return search then reopens as one way, not an unsubmittable round
    # trip with a now-required empty return. carbon_appetite still defaults.
    client.post("/api/recent-searches", json=_search(), headers=user_headers)
    got = client.get("/api/recent-searches", headers=user_headers).json()[0]
    assert got["search"]["trip_type"] is None
    assert got["search"]["carbon_appetite"] == 0.5
    bad = client.post(
        "/api/recent-searches", json=_search(carbon_appetite=2), headers=user_headers
    )
    assert bad.status_code == 422


def test_recent_search_key_stable_for_pre_field_rows():
    old = {"origin": "A", "interests": ["b", "a"], "serendipity": 0.5}
    new = {**old, "trip_type": "round_trip", "carbon_appetite": 0.5}
    assert _search_key(old) == _search_key(new)
    assert _search_key(old) != _search_key({**old, "trip_type": "one_way"})
    assert _search_key(old) != _search_key({**old, "carbon_appetite": 0.1})


def test_preferences_round_trip_and_old_client_keeps_values(client, user_headers):
    got = client.get("/api/preferences", headers=user_headers).json()
    assert got["trip_type"] == "round_trip" and got["carbon_appetite"] == 0.5
    r = client.put(
        "/api/preferences",
        json={"nationality": "German", "trip_type": "one_way", "carbon_appetite": 0.1},
        headers=user_headers,
    )
    assert r.status_code == 200, r.text
    assert r.json()["trip_type"] == "one_way" and r.json()["carbon_appetite"] == 0.1
    # An older client's PUT (no new fields) must not reset them
    r = client.put(
        "/api/preferences", json={"nationality": "French"}, headers=user_headers
    )
    body = r.json()
    assert body["nationality"] == "French"
    assert body["trip_type"] == "one_way" and body["carbon_appetite"] == 0.1
    assert (
        client.put(
            "/api/preferences", json={"trip_type": "multi"}, headers=user_headers
        ).status_code
        == 422
    )


# --- search route + config -------------------------------------------------------


def test_search_accepts_new_fields_and_rejects_bad(client):
    body = {
        "origin": "JFK",
        "destination": "Tokyo",
        "departure_date": "2027-04-01",
        "nationality": "American",
        "carbon_appetite": 5,
    }
    assert client.post("/api/search", json=body).status_code == 422
    body["carbon_appetite"] = 0.5
    body["trip_type"] = "sideways"
    assert client.post("/api/search", json=body).status_code == 422


def test_config_flags(client):
    features = client.get("/api/config").json()["features"]
    for flag in (
        "trip_type",
        "carbon_appetite",
        "carbon_replan",
        "optimization_replan",
    ):
        assert features[flag] is True
