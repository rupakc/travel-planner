"""places_db.nearest_stations: fast, antimeridian-safe nearest rail/bus
station lookup over the committed station layer. Runs against a throwaway DB
seeded from small fixtures (shared with test_place_data_seeding)."""

import pytest

from app.db import database, places_db, seed_airports
from tests.test_place_data_seeding import _write_data, _write_stations


def _seed(tmp_path, monkeypatch, stations=None):
    path = tmp_path / "db" / "airports.db"
    path.parent.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(database, "_db_path", lambda: path)
    data = _write_data(tmp_path / "data")
    if stations is None:
        _write_stations(data)
    else:
        _write_stations(data, stations=stations)
    seed_airports.seed(data)
    return data


@pytest.fixture
def seeded(tmp_path, monkeypatch):
    return _seed(tmp_path, monkeypatch)


def test_returns_nearest_rail_station_within_range(seeded):
    # Berlin Hauptbahnhof is at 52.525, 13.369 in the fixture.
    out = places_db.nearest_stations(52.52, 13.41)
    assert out, "expected a station near Berlin"
    assert out[0]["name"] == "Berlin Hauptbahnhof"
    assert out[0]["kind"] == "rail"
    assert out[0]["country_code"] == "DE"
    assert out[0]["distance_km"] < 10


def test_kind_filter_restricts_to_one_mode(seeded):
    # No bus station near Berlin; the Phnom Penh bus station is far.
    assert places_db.nearest_stations(52.52, 13.41, kind="bus") == []
    bus = places_db.nearest_stations(11.56, 104.92, kind="bus")
    assert bus and bus[0]["kind"] == "bus"
    assert bus[0]["name"] == "Phnom Penh Bus Terminal"


def test_no_station_in_range_returns_empty(seeded):
    assert places_db.nearest_stations(0.0, 0.0) == []


def test_wraps_the_antimeridian(tmp_path, monkeypatch):
    _seed(
        tmp_path,
        monkeypatch,
        stations=[
            [
                "9001",
                "geonames",
                "rail",
                "Edge Halt",
                "Edge Halt",
                "FJ",
                "00",
                "-16.0",
                "179.9",
            ],
        ],  # fmt: skip
    )
    # A point ~21 km west across the antimeridian still finds it.
    out = places_db.nearest_stations(-16.0, -179.9, max_km=50)
    assert out and out[0]["name"] == "Edge Halt"


def test_unseeded_db_returns_empty_not_error(tmp_path, monkeypatch):
    path = tmp_path / "empty.db"
    monkeypatch.setattr(database, "_db_path", lambda: path)
    assert places_db.nearest_stations(52.5, 13.4) == []


def test_lookup_uses_the_coordinate_index(seeded, monkeypatch):
    # Capture the EXACT query nearest_stations issues (not a hand-written
    # stand-in) and prove the planner uses the coordinate index for it, so a
    # rewrite into a full-table scan would fail this test. "Blazingly fast."
    import contextlib

    real_get_connection = places_db.get_connection
    seen: list[str] = []

    @contextlib.contextmanager
    def recording():
        with real_get_connection() as conn:
            conn.set_trace_callback(seen.append)
            try:
                yield conn
            finally:
                conn.set_trace_callback(None)

    monkeypatch.setattr(places_db, "get_connection", recording)
    places_db.nearest_stations(52.52, 13.41, kind="rail")

    station_sql = [s for s in seen if "FROM stations" in s]
    assert station_sql, f"nearest_stations issued no stations query; saw {seen}"
    with real_get_connection() as conn:
        plan = conn.execute("EXPLAIN QUERY PLAN " + station_sql[0]).fetchall()
    detail = " ".join(str(r["detail"]) for r in plan)
    assert "idx_stations_lat_lng" in detail, detail
    assert "SCAN stations" not in detail, detail
