"""Flight booking deep links (services/flight_links.py) and their use.

Covers exact URLs (round trip, one way, passengers, encoding, multi-airport
codes), the flights agent's post-processing (booking_url / booking_links on
every result and multi-city leg, airline_url kept separate, model URLs never
win) and one-way enforcement in SerpAPI params and the fare calendar.
No network: model calls and SerpAPI are mocked.
"""

from datetime import date
from unittest.mock import AsyncMock, patch

import pytest

from app.agents import flights_agent as fa
from app.agents.flights_agent import FlightsAgent, attach_booking_links
from app.core.cache import get_cache
from app.core.config import settings
from app.schemas.request import TravelSearchRequest
from app.services import flight_links as fl
from app.services import serp_flights
from app.services.serp_flights import _build_params, flight_return_date

CODES = {
    "JFK": "JFK",
    "NRT": "NRT",
    "Paris": "CDG,ORY,BVA",
    "Rome": "FCO,CIA",
    "New York": "JFK,LGA,EWR",
    "Tokyo": "HND,NRT",
}


@pytest.fixture(autouse=True)
def _isolated(monkeypatch):
    monkeypatch.setattr("app.db.database.lookup_iata", lambda code: None)
    monkeypatch.setattr(
        "app.db.database.lookup_city_iata", lambda v, *a, **k: CODES.get(v.strip())
    )
    monkeypatch.setattr(serp_flights, "_today", lambda: date(2026, 12, 1))
    get_cache().clear()
    yield
    get_cache().clear()


def _req(origin="JFK", destination="NRT", ret="2027-02-17", **extra):
    return TravelSearchRequest(
        origin=origin,
        destination=destination,
        departure_date=date(2027, 2, 10),
        return_date=date.fromisoformat(ret) if ret else None,
        nationality="American",
        **extra,
    )


GF_RT = (
    "https://www.google.com/travel/flights?q=Flights%20to%20NRT%20from%20JFK"
    "%20on%202027-02-10%20through%202027-02-17&hl=en"
)
GF_OW = (
    "https://www.google.com/travel/flights?q=Flights%20to%20NRT%20from%20JFK"
    "%20on%202027-02-10%20oneway&hl=en"
)


# ── Pure builders: exact URLs ─────────────────────────────────────────────────


def test_google_flights_round_trip_and_one_way_exact():
    assert fl.google_flights("JFK", "NRT", "2027-02-10", "2027-02-17") == GF_RT
    assert fl.google_flights("JFK", "NRT", "2027-02-10") == GF_OW
    assert fl.google_flights("jfk", "nrt", date(2027, 2, 10), None) == GF_OW


def test_google_flights_passengers():
    assert fl.google_flights("JFK", "NRT", "2027-02-10", "2027-02-17", 3) == (
        "https://www.google.com/travel/flights?q=Flights%20to%20NRT%20from%20JFK"
        "%20on%202027-02-10%20through%202027-02-17%20for%203%20adults&hl=en"
    )
    # 1 adult (the default) is not spelled out; silly counts are clamped
    assert fl.google_flights("JFK", "NRT", "2027-02-10", None, 1) == GF_OW
    assert "for%209%20adults" in fl.google_flights("JFK", "NRT", "2027-02-10", None, 40)
    assert fl.google_flights("JFK", "NRT", "2027-02-10", None, "x") == GF_OW


def test_skyscanner_exact():
    assert fl.skyscanner("JFK", "NRT", "2027-02-10", "2027-02-17", 2) == (
        "https://www.skyscanner.com/transport/flights/jfk/nrt/270210/270217/?adultsv2=2"
    )
    assert fl.skyscanner("JFK", "NRT", "2027-02-10") == (
        "https://www.skyscanner.com/transport/flights/jfk/nrt/270210/?adultsv2=1"
    )


def test_kayak_exact():
    assert fl.kayak("JFK", "NRT", "2027-02-10", "2027-02-17", 2) == (
        "https://www.kayak.com/flights/JFK-NRT/2027-02-10/2027-02-17/2adults"
        "?sort=bestflight_a"
    )
    assert fl.kayak("JFK", "NRT", "2027-02-10") == (
        "https://www.kayak.com/flights/JFK-NRT/2027-02-10?sort=bestflight_a"
    )


def test_multi_airport_city_uses_first_code_and_is_encoded():
    url = fl.google_flights("LHR,LGW,STN", "CDG,ORY", "2027-02-10", None)
    assert "from%20LHR" in url and "to%20CDG" in url
    assert "," not in url and " " not in url and "%2C" not in url


@pytest.mark.parametrize(
    "args",
    [
        ("JFK", None, "2027-02-10"),
        ("New York", "NRT", "2027-02-10"),  # not a code: no guessed link
        ("JFK", "NRT", "10/02/2027"),
        ("JFK", "NRT", "2027-02-30"),
        ("JFK", "JFK", "2027-02-10"),
        ("J1K", "NRT", "2027-02-10"),
        ("JFK", "NRT", None),
    ],
)
def test_unusable_inputs_give_no_link(args):
    assert fl.google_flights(*args) is None
    assert fl.skyscanner(*args) is None
    assert fl.kayak(*args) is None
    assert fl.booking_links(*args) == []


def test_return_before_departure_is_linked_as_one_way():
    assert fl.google_flights("JFK", "NRT", "2027-02-10", "2027-02-01") == GF_OW


def test_booking_links_order_and_shape():
    links = fl.booking_links("JFK", "NRT", "2027-02-10", "2027-02-17", 2)
    assert [lk["provider"] for lk in links] == ["google_flights", "skyscanner", "kayak"]
    assert [lk["label"] for lk in links] == ["Google Flights", "Skyscanner", "Kayak"]
    assert all(lk["url"].startswith("https://") for lk in links)


def test_serp_google_flights_url_delegates_to_verified_form():
    assert (
        serp_flights.google_flights_url("JFK", "NRT", "2027-02-10", "2027-02-17")
        == GF_RT
    )
    assert "#flt=" not in serp_flights.google_flights_url(
        "JFK", "NRT", "2027-02-10", None
    )


# ── One way: request → flight return date → SerpAPI params ────────────────────


def test_flight_return_date_one_way_ignores_trip_end():
    assert flight_return_date(_req()) == date(2027, 2, 17)
    assert flight_return_date(_req(trip_type="one_way")) is None
    assert flight_return_date(_req(ret=None)) is None


def test_serp_params_one_way_even_with_trip_end():
    params = _build_params("k", _req(trip_type="one_way"), None)
    assert params["type"] == "2"
    assert "return_date" not in params
    rt = _build_params("k", _req(), None)
    assert rt["type"] == "1" and rt["return_date"] == "2027-02-17"


def _serp_item(price=500):
    return {
        "flights": [
            {
                "airline": "JAL",
                "flight_number": "JL5",
                "departure_airport": {"id": "JFK", "time": "2027-02-10 11:00"},
                "arrival_airport": {"id": "NRT", "time": "2027-02-11 15:00"},
                "duration": 800,
            }
        ],
        "layovers": [],
        "price": price,
        "departure_token": f"t{price}",
    }


@pytest.mark.asyncio
async def test_serp_search_one_way_single_call_and_links():
    calls = []

    async def fake_call(params):
        calls.append(params)
        return {"best_flights": [_serp_item()], "other_flights": []}

    with patch.object(serp_flights, "_call", side_effect=fake_call):
        out = await serp_flights.search("k", _req(trip_type="one_way", num_travelers=2))
    assert len(calls) == 1 and calls[0]["type"] == "2"
    assert "return_date" not in calls[0]
    r = out["results"][0]
    assert r["trip_type"] == "one_way" and r["return"] is None
    assert r["live_fare"] is True
    assert r["booking_url"] == (
        "https://www.google.com/travel/flights?q=Flights%20to%20NRT%20from%20JFK"
        "%20on%202027-02-10%20oneway%20for%202%20adults&hl=en"
    )
    assert [lk["provider"] for lk in r["booking_links"]] == [
        "google_flights",
        "skyscanner",
        "kayak",
    ]


@pytest.mark.asyncio
async def test_fare_calendar_one_way_shifts_departure_only():
    calls = []

    async def fake_call(params):
        calls.append(params)
        return {"best_flights": [{"price": 300}], "other_flights": []}

    with patch.object(serp_flights, "_call", side_effect=fake_call):
        out = await serp_flights.search_calendar(
            "k", _req(trip_type="one_way"), window=1
        )
    assert calls and all(c["type"] == "2" for c in calls)
    assert all("return_date" not in c for c in calls)
    assert all(d["return_date"] is None for d in out["dates"])
    assert [d["departure_date"] for d in out["dates"]] == [
        "2027-02-09",
        "2027-02-10",
        "2027-02-11",
    ]


@pytest.mark.asyncio
async def test_fare_calendar_round_trip_keeps_trip_length():
    async def fake_call(params):
        return {"best_flights": [{"price": 300}], "other_flights": []}

    with patch.object(serp_flights, "_call", side_effect=fake_call):
        out = await serp_flights.search_calendar("k", _req(), window=1)
    assert [d["return_date"] for d in out["dates"]] == [
        "2027-02-16",
        "2027-02-17",
        "2027-02-18",
    ]


# ── Flights agent post-processing ─────────────────────────────────────────────


def _ai_result(**extra):
    return {
        "price_usd": 900.0,
        "trip_type": "round_trip",
        "source": "google_flights",
        "booking_url": "https://www.google.com/travel/flights",  # a landing page
        "outbound": {"airline": "JAL", "origin": "JFK", "destination": "NRT"},
        **extra,
    }


def test_attach_replaces_model_url_with_route_deep_link():
    data = attach_booking_links({"results": [_ai_result()]}, _req(num_travelers=1))
    r = data["results"][0]
    assert r["booking_url"] == GF_RT
    assert [lk["url"] for lk in r["booking_links"]] == [
        GF_RT,
        "https://www.skyscanner.com/transport/flights/jfk/nrt/270210/270217/?adultsv2=1",
        "https://www.kayak.com/flights/JFK-NRT/2027-02-10/2027-02-17?sort=bestflight_a",
    ]


def test_attach_one_way_links_outbound_only():
    data = attach_booking_links(
        {"results": [_ai_result(trip_type="one_way")]}, _req(trip_type="one_way")
    )
    r = data["results"][0]
    assert r["booking_url"] == GF_OW
    assert all("270217" not in lk["url"] for lk in r["booking_links"])
    assert all("2027-02-17" not in lk["url"] for lk in r["booking_links"])


def test_attach_keeps_live_serp_url_and_is_idempotent():
    live = _ai_result(live_fare=True, booking_url="https://www.google.com/travel/x")
    data = attach_booking_links({"results": [live]}, _req())
    assert data["results"][0]["booking_url"] == "https://www.google.com/travel/x"
    assert data["results"][0]["booking_links"][0]["url"] == GF_RT
    again = attach_booking_links(data, _req())
    assert again["results"][0]["booking_url"] == "https://www.google.com/travel/x"


def test_attach_falls_back_to_result_codes_then_model_url():
    req = _req(origin="Atlantis", destination="Lemuria")  # no airport codes
    data = attach_booking_links({"results": [_ai_result()]}, req)
    assert data["results"][0]["booking_url"] == GF_RT  # from the outbound codes
    bare = _ai_result(outbound={}, booking_url="javascript:alert(1)")
    data = attach_booking_links({"results": [bare]}, req)
    assert "booking_url" not in data["results"][0]
    assert "booking_links" not in data["results"][0]


def test_attach_leaves_errors_alone():
    assert attach_booking_links({"error": "x"}, _req()) == {"error": "x"}


def test_attach_multi_city_legs_and_results():
    req = TravelSearchRequest(
        origin="New York",
        destination="Rome",
        destinations=["Paris", "Rome"],
        departure_date=date(2027, 2, 10),
        return_date=date(2027, 2, 20),
        nationality="American",
        num_travelers=2,
    )
    legs = req.flight_legs
    data = {
        "trip_type": "multi_city",
        "legs": [
            {
                "leg_index": i,
                "from": lg["from"],
                "to": lg["to"],
                "date": str(lg["date"]),
                "results": [],
            }
            for i, lg in enumerate(legs)
        ],
        "results": [
            _ai_result(trip_type="one_way", leg_index=1, outbound={}),
        ],
    }
    out = attach_booking_links(data, req)
    urls = [lg["booking_url"] for lg in out["legs"]]
    assert len(urls) == 3
    assert "from%20JFK" in urls[0] and "to%20CDG" in urls[0] and "oneway" in urls[0]
    assert "from%20CDG" in urls[1] and "to%20FCO" in urls[1]
    assert "from%20FCO" in urls[2] and "to%20JFK" in urls[2]
    assert all("for%202%20adults" in u for u in urls)
    r = out["results"][0]
    assert r["booking_url"] == urls[1]
    assert r["booking_links"][1]["url"].startswith(
        "https://www.skyscanner.com/transport/flights/cdg/fco/"
    )


def test_one_way_multi_city_has_no_return_leg():
    req = TravelSearchRequest(
        origin="New York",
        destination="Rome",
        destinations=["Paris", "Rome"],
        departure_date=date(2027, 2, 10),
        return_date=date(2027, 2, 20),
        nationality="American",
        trip_type="one_way",
    )
    assert len(req.flight_legs) == 2


@pytest.mark.asyncio
async def test_agent_run_ai_path_one_way_prompt_and_links(monkeypatch):
    monkeypatch.setattr(settings, "serpapi_key", "")
    agent = FlightsAgent(settings.agents_dir)
    agent.execute = AsyncMock(return_value={"results": [_ai_result()]})
    out = await agent.run(_req(trip_type="one_way"))
    prompt = agent.execute.call_args.args[0]
    assert "one-way flights" in prompt
    assert "ONE-WAY" in prompt and "NO return flight" in prompt
    assert "Return date: 2027-02-17" not in prompt
    assert out["results"][0]["booking_url"] == GF_OW


@pytest.mark.asyncio
async def test_agent_run_ai_path_round_trip_prompt(monkeypatch):
    monkeypatch.setattr(settings, "serpapi_key", "")
    agent = FlightsAgent(settings.agents_dir)
    agent.execute = AsyncMock(return_value={"results": [_ai_result()]})
    out = await agent.run(_req())
    prompt = agent.execute.call_args.args[0]
    assert "ROUND-TRIP" in prompt and "Return date: 2027-02-17" in prompt
    assert out["results"][0]["booking_url"] == GF_RT


@pytest.mark.asyncio
async def test_agent_run_serp_path_one_way(monkeypatch):
    monkeypatch.setattr(settings, "serpapi_key", "k")
    calls = []

    async def fake_call(params):
        calls.append(params)
        return {"best_flights": [_serp_item()], "other_flights": []}

    agent = FlightsAgent(settings.agents_dir)
    with patch.object(serp_flights, "_call", side_effect=fake_call):
        out = await agent.run(_req(trip_type="one_way"))
    assert calls[0]["type"] == "2" and "return_date" not in calls[0]
    assert out["results"][0]["booking_url"] == GF_OW
    assert len(out["results"][0]["booking_links"]) == 3


@pytest.mark.asyncio
async def test_enrich_sets_airline_url_without_touching_booking_url(monkeypatch):
    agent = FlightsAgent(settings.agents_dir)
    agent._origin, agent._destination = "New York", "Tokyo"
    agent._search_url = AsyncMock(return_value="https://www.jal.co.jp/en/")
    monkeypatch.setattr(
        fa.travel_impact, "annotate", AsyncMock(side_effect=lambda d, c: d)
    )
    data = attach_booking_links(
        {"results": [_ai_result(airline="JAL", source="estimate")]}, _req()
    )
    out = await agent.enrich(data)
    r = out["results"][0]
    assert r["airline_url"] == "https://www.jal.co.jp/en/"
    assert r["booking_url"] == GF_RT
    assert r["source"] == "estimate"  # the airline page never relabels it


@pytest.mark.asyncio
async def test_enrich_skips_airline_lookup_for_live_fares(monkeypatch):
    agent = FlightsAgent(settings.agents_dir)
    agent._search_url = AsyncMock(return_value="https://x.example/")
    monkeypatch.setattr(
        fa.travel_impact, "annotate", AsyncMock(side_effect=lambda d, c: d)
    )
    data = {"results": [_ai_result(live_fare=True, airline="JAL")]}
    out = await agent.enrich(data)
    agent._search_url.assert_not_called()
    assert "airline_url" not in out["results"][0]


def test_pricing_advisor_prompt_mentions_one_way():
    import asyncio

    from app.agents.pricing_advisor_agent import PricingAdvisorAgent

    agent = PricingAdvisorAgent(settings.agents_dir)
    agent.execute = AsyncMock(return_value={})
    with patch("app.services.crawler_client.configured", return_value=False):
        asyncio.run(agent.run(_req(trip_type="one_way")))
        one_way = agent.execute.call_args.args[0]
        asyncio.run(agent.run(_req()))
        round_trip = agent.execute.call_args.args[0]
    assert "Trip type: one-way" in one_way
    assert "Trip type: round trip (return flight on 2027-02-17)" in round_trip
