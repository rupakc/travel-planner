"""POST /api/transport — Phase 3 Task 6 (single-agent route)."""

from unittest.mock import AsyncMock, patch

_BODY = {
    "origin": "London, UK",
    "destination": "Paris, France",
    "departure_date": "2027-03-01",
    "return_date": "2027-03-08",
    "nationality": "British",
    "transport_modes": ["flight", "train"],
}


def test_transport_route_returns_agent_json(client):
    canned = {"legs": [{"from": "London", "to": "Paris", "options": []}], "notes": ""}
    with patch("app.api.routes.transport.TransportAgent") as cls:
        cls.return_value.run = AsyncMock(return_value=canned)
        r = client.post("/api/transport", json=_BODY)
    assert r.status_code == 200
    assert r.json()["legs"][0]["to"] == "Paris"
