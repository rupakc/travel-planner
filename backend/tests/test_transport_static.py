"""get_static_transport — Phase 3 Task 3 (Phase-0 static seed, pure, no network)."""

from app.agents.static_results import get_static_transport
from app.db import places_db
from app.db.places_db import Place
from app.schemas.request import TravelSearchRequest

BASE = {
    "origin": "London, UK",
    "destination": "Paris, France",
    "departure_date": "2027-03-01",
    "return_date": "2027-03-08",
    "nationality": "British",
}

_RAIL = {
    "station_id": "s1",
    "source": "geonames",
    "kind": "rail",
    "name": "Gare du Nord",
    "country": "France",
    "country_code": "FR",
    "lat": 48.88,
    "lng": 2.35,
    "distance_km": 1.2,
}


def test_seed_has_rail_access_points(monkeypatch):
    monkeypatch.setattr(
        places_db,
        "resolve_place",
        lambda text, conn=None: Place(
            name="x", country_code="FR", airports=(), lat=48.8, lng=2.3
        ),
    )
    monkeypatch.setattr(places_db, "nearest_stations", lambda *a, **k: [dict(_RAIL)])
    req = TravelSearchRequest(**BASE, transport_modes=["train"])
    out = get_static_transport(req)
    assert out["source"] == "static"
    assert out["modes"] == ["train"]
    ap = out["legs"][0]["access_points"]
    assert ap["train"]["from"] and ap["train"]["to"]
    assert ap["train"]["from"][0]["name"] == "Gare du Nord"
    # options are seeded empty (filled by the AI/live pass)
    assert out["legs"][0]["options"] == []


def test_seed_unresolvable_place_never_raises(monkeypatch):
    monkeypatch.setattr(places_db, "resolve_place", lambda text, conn=None: None)
    monkeypatch.setattr(places_db, "nearest_stations", lambda *a, **k: [])
    req = TravelSearchRequest(**BASE, transport_modes=["train", "bus"])
    out = get_static_transport(req)  # must not raise
    assert out["source"] == "static"
    ap = out["legs"][0]["access_points"]
    assert ap["train"] == {"from": [], "to": []}


def test_car_mode_has_no_station_access_points(monkeypatch):
    monkeypatch.setattr(
        places_db,
        "resolve_place",
        lambda text, conn=None: Place(
            name="x", country_code="FR", airports=(), lat=48.8, lng=2.3
        ),
    )
    monkeypatch.setattr(places_db, "nearest_stations", lambda *a, **k: [dict(_RAIL)])
    req = TravelSearchRequest(**BASE, transport_modes=["car"])
    out = get_static_transport(req)
    assert "car" not in out["legs"][0]["access_points"]


def test_seed_on_unseeded_db_is_empty_not_error():
    # No monkeypatch: real resolve_place/nearest_stations against the test DB.
    # Pure DB-only path — proves no network and no crash.
    req = TravelSearchRequest(**BASE, transport_modes=["train"])
    out = get_static_transport(req)
    assert out["source"] == "static" and isinstance(out["legs"], list)
