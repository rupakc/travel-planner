"""GET /api/airports/resolve: IATA airport / metropolitan codes → real city
names, from local place/airport data only (no web lookup)."""

from app.db.database import resolve_iata_codes


def test_resolve_helper_airport_and_metro_codes(place_data):
    out = resolve_iata_codes(iter(["JFK", "LHR", "NYC", "TYO"]))
    assert out["JFK"] == {
        "code": "JFK",
        "city": "New York",
        "country": "United States",
    }
    # Metropolitan codes resolve through a member airport, keeping their code.
    assert out["NYC"] == {
        "code": "NYC",
        "city": "New York",
        "country": "United States",
    }
    assert out["TYO"]["city"] == "Tokyo" and out["TYO"]["code"] == "TYO"


def test_resolve_helper_unknown_code_omitted(place_data):
    out = resolve_iata_codes(iter(["LHR", "ZZZ", "123", ""]))
    assert set(out) == {"LHR"}
    assert out["LHR"]["city"] == "London"


def test_resolve_helper_takes_first_of_a_code_list(place_data):
    out = resolve_iata_codes(iter(["JFK,LGA,EWR"]))
    assert out["JFK,LGA,EWR"]["city"] == "New York"


def test_resolve_endpoint(client):
    r = client.get("/api/airports/resolve", params={"codes": "NYC,TYO,ZZZ"})
    assert r.status_code == 200
    body = r.json()
    assert body["NYC"] == {
        "code": "NYC",
        "city": "New York",
        "country": "United States",
    }
    assert body["TYO"]["city"] == "Tokyo"
    assert "ZZZ" not in body  # unknown code omitted
    assert r.headers["cache-control"] == "max-age=86400"


def test_resolve_endpoint_is_public(client):
    # No Authorization header — the endpoint is public.
    assert (
        client.get("/api/airports/resolve", params={"codes": "LHR"}).status_code == 200
    )


def test_resolve_endpoint_caps_codes(client):
    codes = ",".join(["JFK"] * 40)
    r = client.get("/api/airports/resolve", params={"codes": codes})
    assert r.status_code == 200
    # Deduplicated to one entry regardless of the repeat count / cap.
    assert list(r.json()) == ["JFK"]


def test_resolve_endpoint_requires_codes(client):
    assert client.get("/api/airports/resolve").status_code == 422
