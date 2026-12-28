"""Near Me v2 enrichment: Google Places Details (services/nearby_places.py).

The enrichment is gated on GOOGLE_PLACES_API_KEY, caches by place_id, and is
bounded by a hard monthly budget. Pure mapping is honest: only fields the API
returned appear. No real network call is ever made (``_fetch_place`` stubbed).
"""

import asyncio

from app.core.config import settings
from app.services import nearby_places

RAW = {
    "id": "ChIJxyz",
    "location": {"latitude": 38.7139, "longitude": -9.1334},
    "rating": 4.6,
    "userRatingCount": 1234,
    "priceLevel": "PRICE_LEVEL_MODERATE",
    "shortFormattedAddress": "R. de Santa Justa, Lisbon",
    "regularOpeningHours": {"openNow": True, "weekdayDescriptions": ["Monday: 9–18"]},
    "websiteUri": "https://example.com",
    "googleMapsUri": "https://maps.google.com/?cid=9",
    "editorialSummary": {"text": "A historic street elevator."},
    "primaryTypeDisplayName": {"text": "Tourist attraction"},
    "businessStatus": "OPERATIONAL",
}


def _key(monkeypatch):
    monkeypatch.setattr(settings, "google_places_api_key", "test-key")


def test_map_place_is_honest_and_complete():
    m = nearby_places._map_place(RAW)
    assert m["rating"] == 4.6
    assert m["review_count"] == 1234
    assert m["price_level"] == 2 and m["price_label"] == "$$"
    assert m["lat"] == 38.7139 and m["lng"] == -9.1334
    assert m["address"].startswith("R. de Santa")
    assert m["open_now"] is True and m["hours"] == ["Monday: 9–18"]
    assert m["website"] == "https://example.com"
    assert m["editorial"].startswith("A historic")
    assert m["primary_type"] == "Tourist attraction"
    assert "business_status" not in m  # OPERATIONAL is not surfaced


def test_map_place_drops_absent_or_unspecified_fields():
    assert nearby_places._map_place({}) == {}
    only_price = nearby_places._map_place({"priceLevel": "PRICE_LEVEL_UNSPECIFIED"})
    assert only_price == {}
    free = nearby_places._map_place({"priceLevel": "PRICE_LEVEL_FREE"})
    assert free == {"price_level": 0, "price_label": "Free"}
    closed = nearby_places._map_place({"businessStatus": "CLOSED_PERMANENTLY"})
    assert closed == {"business_status": "CLOSED_PERMANENTLY"}


def test_enrich_is_off_without_a_key(monkeypatch):
    monkeypatch.setattr(settings, "google_places_api_key", "")
    out = asyncio.run(nearby_places.enrich(["ChIJxyz"], user_lat=38.72, user_lng=-9.14))
    assert out == {}


def test_enrich_merges_fields_and_computes_distance(client, monkeypatch):
    _key(monkeypatch)
    nearby_places._cache.clear()

    async def fake_fetch(pid, lang, http):
        return {**RAW, "id": pid}

    monkeypatch.setattr(nearby_places, "_fetch_place", fake_fetch)
    out = asyncio.run(
        nearby_places.enrich(["ChIJxyz"], user_lat=38.72, user_lng=-9.14, language="en")
    )
    item = out["ChIJxyz"]
    assert item["rating"] == 4.6 and item["review_count"] == 1234
    assert item["price_label"] == "$$"
    assert isinstance(item["distance_m"], int) and item["distance_m"] >= 0


def test_enrich_caches_by_place_id(client, monkeypatch):
    _key(monkeypatch)
    nearby_places._cache.clear()
    calls: list[str] = []

    async def fake_fetch(pid, lang, http):
        calls.append(pid)
        return {**RAW, "id": pid}

    monkeypatch.setattr(nearby_places, "_fetch_place", fake_fetch)
    asyncio.run(nearby_places.enrich(["A"], user_lat=1, user_lng=2))
    asyncio.run(nearby_places.enrich(["A"], user_lat=1, user_lng=2))
    assert calls == ["A"]  # the second lookup is served from cache


def test_enrich_stops_at_the_budget_cap(client, monkeypatch):
    _key(monkeypatch)
    nearby_places._cache.clear()
    monkeypatch.setattr(settings, "nearby_places_budget_cap", 0)
    calls: list[str] = []

    async def fake_fetch(pid, lang, http):
        calls.append(pid)
        return {**RAW, "id": pid}

    monkeypatch.setattr(nearby_places, "_fetch_place", fake_fetch)
    out = asyncio.run(nearby_places.enrich(["X", "Y"], user_lat=1, user_lng=2))
    assert calls == [] and out == {}


def test_enrich_refunds_an_unbilled_failed_call(client, monkeypatch):
    _key(monkeypatch)
    nearby_places._cache.clear()

    async def fake_fetch(pid, lang, http):
        return None  # non-2xx / network: card keeps grounded fields

    monkeypatch.setattr(nearby_places, "_fetch_place", fake_fetch)
    before = nearby_places.budget_status()["used"]
    out = asyncio.run(nearby_places.enrich(["Z"], user_lat=1, user_lng=2))
    assert out == {}
    assert nearby_places.budget_status()["used"] == before  # reservation refunded


def test_enrich_caps_how_many_places_it_looks_up(client, monkeypatch):
    _key(monkeypatch)
    nearby_places._cache.clear()
    monkeypatch.setattr(settings, "nearby_places_max_enrich", 2)
    calls: list[str] = []

    async def fake_fetch(pid, lang, http):
        calls.append(pid)
        return {**RAW, "id": pid}

    monkeypatch.setattr(nearby_places, "_fetch_place", fake_fetch)
    asyncio.run(nearby_places.enrich(["A", "B", "C", "D"], user_lat=1, user_lng=2))
    assert len(calls) == 2
