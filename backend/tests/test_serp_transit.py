"""serp_transit — Phase 3 Task 2 (SerpAPI directions mapping, inert w/o key).

Honest live path: google_maps_directions cannot faithfully distinguish train vs
bus (both are travel_mode=transit), so the live overlay is restricted to the
unambiguous car (driving) mode until the numerics are validated in staging.
Train/bus keep labelled AI estimates — never a live transit route mislabelled as
one specific mode.
"""

import pytest

from app.schemas.request import TravelSearchRequest
from app.services import serp_transit

BASE = {
    "origin": "London, UK",
    "destination": "Paris, France",
    "departure_date": "2027-03-01",
    "return_date": "2027-03-08",
    "nationality": "British",
}


def test_map_directions_sets_live_basis():
    payload = {
        "directions": [
            {
                "formatted_duration": "4h 30m",
                "duration": 16200,
                "trips": [{"title": "A2 motorway"}],
            }
        ]
    }
    opts = serp_transit._map_directions(payload, "car", ("London, UK", "Paris, France"))
    assert opts and opts[0]["price"]["basis"] == "live"
    assert opts[0]["source"] == "live"
    assert opts[0]["booking_url"] is None
    assert opts[0]["mode"] == "car"


def test_map_directions_empty_without_routes():
    assert serp_transit._map_directions({}, "car", ("A", "B")) == []


@pytest.mark.anyio
async def test_search_skips_unvalidated_transit_modes(monkeypatch):
    # train/bus cannot be faithfully mapped from google_maps_directions, so the
    # live overlay must NOT query them (no mislabel, no wasted budget).
    calls = []

    async def spy_call(params):
        calls.append(params)
        return {"directions": []}

    monkeypatch.setattr(serp_transit, "_call", spy_call)
    monkeypatch.setattr(serp_transit, "_reserve", _noop)
    req = TravelSearchRequest(**BASE, transport_modes=["train", "bus"])
    out = await serp_transit.search("KEY", req, ["train", "bus"])
    assert out == []
    assert calls == []  # never issued a live query for train/bus


@pytest.mark.anyio
async def test_search_queries_only_car(monkeypatch):
    calls = []

    async def spy_call(params):
        calls.append(params)
        return {
            "directions": [
                {
                    "formatted_duration": "4h",
                    "duration": 14400,
                    "trips": [{"title": "M20"}],
                }
            ]
        }

    monkeypatch.setattr(serp_transit, "_call", spy_call)
    monkeypatch.setattr(serp_transit, "_reserve", _noop)
    req = TravelSearchRequest(**BASE, transport_modes=["car", "train"])
    out = await serp_transit.search("KEY", req, ["car", "train"])
    # exactly one leg × one usable mode (car); train skipped
    assert len(calls) == 1
    assert calls[0]["travel_mode"] == 0
    assert out and out[0]["option"]["mode"] == "car"


@pytest.mark.anyio
async def test_search_returns_empty_when_no_directions(monkeypatch):
    async def fake_call(params):
        return {"directions": []}

    monkeypatch.setattr(serp_transit, "_call", fake_call)
    monkeypatch.setattr(serp_transit, "_reserve", _noop)
    req = TravelSearchRequest(**BASE, transport_modes=["car"])
    out = await serp_transit.search("KEY", req, ["car"])
    assert out == []


async def _noop(*_a, **_k):
    return None
