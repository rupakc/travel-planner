"""serp_transit — Phase 3 Task 2 (SerpAPI directions mapping, inert w/o key)."""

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
    # A minimal SerpAPI google_maps_directions-shaped payload.
    payload = {
        "directions": [
            {
                "formatted_duration": "2h 20m",
                "duration": 8400,
                "trips": [
                    {"travel_mode": "Train", "title": "Eurostar"},
                ],
            }
        ]
    }
    opts = serp_transit._map_directions(
        payload, "train", ("London, UK", "Paris, France")
    )
    assert opts and opts[0]["price"]["basis"] == "live"
    assert opts[0]["source"] == "live"
    assert opts[0]["booking_url"] is None


def test_map_directions_empty_without_routes():
    assert serp_transit._map_directions({}, "train", ("A", "B")) == []


@pytest.mark.anyio
async def test_search_returns_empty_when_no_directions(monkeypatch):
    async def fake_call(params):
        return {"directions": []}

    monkeypatch.setattr(serp_transit, "_call", fake_call)
    monkeypatch.setattr(serp_transit, "_reserve", _noop)
    req = TravelSearchRequest(**BASE, transport_modes=["train"])
    out = await serp_transit.search("KEY", req, ["train"])
    assert out == []


async def _noop(*_a, **_k):
    return None
