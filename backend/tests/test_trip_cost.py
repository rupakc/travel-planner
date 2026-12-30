"""The money ledger (services/trip_cost.py) against the shared hand-worked
cases, plus the parts only the server has."""

import json
import math
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.services import carbon, trip_cost

CASES = json.loads(
    (Path(__file__).parent / "fixtures" / "trip_cost" / "cases.json").read_text()
)["cases"]


def check(out: dict, expect: dict) -> None:
    for key, want in expect.items():
        if key == "total":
            got = out["total"]
            if want is None:
                assert got is None
            else:
                assert got is not None
                assert {k: got[k] for k in want} == want
                assert got["unit"] == "USD/trip"
        elif key in ("verdict", "by_estimates", "limit", "covers"):
            assert out["budget"][key] == want
        elif key == "budget":
            assert out["budget"] is want
        elif key == "unknown":
            # each entry on the keys the case lists (kind, reason, and the
            # city of a stay nobody priced)
            assert len(out[key]) == len(want)
            assert [{k: u.get(k) for k in w} for u, w in zip(out[key], want)] == want
        elif key == "assumptions":
            assert sorted(a["code"] for a in out[key]) == sorted(want)
        elif key == "notes":
            assert [n["code"] for n in out[key]] == want
        elif key == "lines":
            got = [{k: ln[k] for k in ("kind", "lo", "hi", "basis")} for ln in out[key]]
            assert got == want
        else:
            assert out[key] == want


@pytest.mark.parametrize("case", CASES, ids=[c["name"] for c in CASES])
def test_shared_cases(case):
    check(trip_cost.compute(case["req"]), case["expect"])


_PLAN_CASES = [c for c in CASES if isinstance(c["req"].get("selections"), dict)]


@pytest.mark.parametrize("case", _PLAN_CASES, ids=[c["name"] for c in _PLAN_CASES])
def test_plan_parts_is_the_same_ledger_item_by_item(case):
    """The per-item view (used by the trip price watch) is the plan ledger
    itself: the same lines, the same unknowns, the same party, in order."""
    whole, parts = trip_cost.compute(case["req"]), trip_cost.plan_parts(case["req"])
    assert [p["line"] for p in parts["parts"] if p["line"]] == whole["lines"]
    assert [p["unknown"] for p in parts["parts"] if p["unknown"]] == whole["unknown"]
    assert all((p["line"] is None) != (p["unknown"] is None) for p in parts["parts"])
    assert parts["party"] == whole["party"]


def test_plan_parts_keeps_each_item_and_never_raises():
    act = {"name": "Walk", "price_usd": 10}
    out = trip_cost.plan_parts(
        {"search": {"num_travelers": 2}, "selections": {"activities": [act, "x"]}}
    )
    assert [(p["kind"], p["item"] is act) for p in out["parts"]] == [("activity", True)]
    assert out["parts"][0]["line"]["lo"] == 20.0
    for bad in (None, [], {"selections": "x"}, {"search": 3}):
        assert trip_cost.plan_parts(bad)["parts"] == []


def test_cases_cover_both_modes():
    assert {c["mode"] for c in CASES} == {"plan", "search"}
    assert len({c["name"] for c in CASES}) == len(CASES)


@pytest.mark.parametrize(
    "req",
    [
        None,
        [],
        {},
        {"search": "x", "selections": {"flight": 3, "activities": "no"}},
        {
            "selections": {
                "hotel": {"price_per_night_usd": math.nan},
                "flights": [None, 4],
            }
        },
        {
            "search": {"num_travelers": True, "budget_usd": "3000"},
            "results": {
                "flights": 7,
                "hotels": [],
                "itinerary": {"days": [3, {"slots": "x"}]},
            },
        },
    ],
)
def test_never_raises(req):
    out = trip_cost.compute(req)
    assert out["total"] is None or out["total"]["lo"] >= 0


def test_one_room_rule_everywhere():
    """Carbon, price watches, Compare and the ledger share one room rule."""
    from app.services import compare, hotel_prices

    factors = carbon.factors()
    for n in range(1, 13):
        want = math.ceil(n / 2)
        assert trip_cost.default_rooms(n) == want
        assert hotel_prices.rooms_for(n) == want
        assert (
            max(1, math.ceil(n * factors["assumptions"]["rooms_per_traveller"])) == want
        )
        req = SimpleNamespace(
            num_travelers=n, adults=1, seniors=0, model_fields_set={"adults"}
        )
        assert compare._rooms(req) == want
    assert trip_cost.default_rooms(0) == 1
    assert trip_cost.default_rooms("4") == 1


def _request(**kw):
    base = dict(
        departure_date=date(2027, 4, 1),
        return_date=date(2027, 4, 7),
        num_travelers=2,
        budget_usd=3000.0,
        destinations=None,
        children=0,
        infants=0,
    )
    base.update(kw)
    return SimpleNamespace(**base)


FARE = {"price_usd": 1700, "outbound": {"origin": "JFK", "destination": "HND"}}
HOTELS = {"results": [{"name": "A", "price_per_night_usd": 100}]}
ITIN = {"days": [{"day_number": 1, "slots": [{"estimated_cost_usd": 50}]}]}


def test_ledger_finding_by_estimates():
    led = trip_cost.search_ledger(
        _request(), {"flights": {"results": [FARE]}, "hotels": HOTELS}, ITIN
    )
    assert led["budget"]["verdict"] == "may_be_over"
    (f,) = trip_cost.ledger_findings(led)
    assert (f["id"], f["severity"], f["category"]) == (
        "budget-over-budget-ledger",
        "medium",
        "budget",
    )
    assert (f["origin"], f["certainty"], f["code"]) == (
        "engine",
        "may_clash",
        "over_budget",
    )
    # 1,700 x 2 + 100 x 6 nights + 50 x 2 = 4,100; nothing of it is observed
    assert f["params"] == {
        "total": 4100.0,
        "limit": 3000.0,
        "over": 1100.0,
        "basis": "agent",
        "sure_lo": 0.0,
        "unknown": 0,
        "travellers": 2,
    }
    assert "$4,100" in f["detail"] and "$3,000" in f["detail"]


def test_ledger_finding_by_live_fares():
    live = dict(FARE, price_usd=3400, live_fare=True)
    led = trip_cost.search_ledger(
        _request(), {"flights": {"results": [live]}, "hotels": HOTELS}, None
    )
    (f,) = trip_cost.ledger_findings(led)
    assert f["certainty"] == "clashes"
    assert trip_cost.budget_check(led)["verdict"] == "over"


def test_no_finding_without_budget_or_within():
    res = {"flights": {"results": [dict(FARE, price_usd=500)]}, "hotels": HOTELS}
    led = trip_cost.search_ledger(_request(), res, ITIN)
    assert led["budget"]["verdict"] == "within" and trip_cost.ledger_findings(led) == []
    led = trip_cost.search_ledger(_request(budget_usd=None), res, ITIN)
    assert trip_cost.budget_check(led) is None and trip_cost.ledger_findings(led) == []


def test_recheck_without_hotels_cannot_be_within():
    """A re-check that sends no hotels has no stay line; flights alone fit,
    but the ledger must not call the trip 'within'."""
    led = trip_cost.search_ledger(
        _request(),
        {"flights": {"results": [dict(FARE, price_usd=500)]}, "hotels": None},
        None,
    )
    assert led["budget"]["verdict"] == "cannot_tell"


def test_prompt_block_states_units():
    led = trip_cost.search_ledger(
        _request(),
        {"flights": {"results": [FARE]}, "hotels": HOTELS},
        {"days": [{"day_number": 1, "slots": [{"estimated_cost_usd": 50}]}]},
    )
    text = trip_cost.prompt_block(led)
    assert "whole party of 2" in text
    assert "Flight: $3,400 (AI estimate)" in text
    assert "Hotel: $600 (AI estimate)" in text
    assert "Stated budget: $3,000 for the whole party" in text
    assert "over the budget even with the cheapest options" in text


# ── From the independent review ──────────────────────────────────────────


def test_a_search_without_itinerary_costs_is_never_within():
    """Flights and a hotel that fit say nothing about activities and meals."""
    res = {"flights": {"results": [dict(FARE, price_usd=500)]}, "hotels": HOTELS}
    unpriced = {"days": [{"day_number": 1, "slots": [{"activity": "walk"}]}]}
    for itinerary in (None, {}, unpriced, {"error": "x"}):
        led = trip_cost.search_ledger(_request(), res, itinerary)
        assert led["budget"]["verdict"] == "cannot_tell"
        assert {
            "kind": "itinerary",
            "label": "Activities and meals",
            "reason": "no_price",
        } in led["unknown"]
        assert all(n["code"] != "activities_in_itinerary" for n in led["notes"])
        assert "Activities and meals: no price known" in trip_cost.prompt_block(led)


def test_template_itinerary_costs_are_placeholders_not_estimates():
    res = {"flights": {"results": [dict(FARE, price_usd=500)]}, "hotels": HOTELS}
    led = trip_cost.search_ledger(_request(), res, dict(ITIN, source="template"))
    assert led["budget"]["verdict"] == "cannot_tell"
    assert all(ln["kind"] != "itinerary" for ln in led["lines"])


def test_the_servers_own_fallback_itinerary_is_not_counted():
    """From the third review: the orchestrator's template (itinerary timeout
    or error) carries fixed $20-$40 slot costs; a budget must not read
    "within" on those."""
    from app.agents.orchestrator import TravelOrchestrator
    from app.core.config import settings
    from app.schemas.request import TravelSearchRequest

    req = TravelSearchRequest(
        origin="NYC",
        destination="Tokyo",
        departure_date="2027-04-01",
        return_date="2027-04-08",
        nationality="American",
        budget_usd=3000,
        num_travelers=2,
    )
    orch = TravelOrchestrator(settings.agents_dir)
    itin = orch._build_fallback_itinerary(req, {"results": []}, HOTELS)
    assert itin["price_basis"] == "placeholder" and "source" not in itin
    assert any(s.get("estimated_cost_usd") for d in itin["days"] for s in d["slots"])
    res = {"flights": {"results": [dict(FARE, price_usd=500)]}, "hotels": HOTELS}
    led = trip_cost.search_ledger(req, res, itin)
    assert led["budget"]["verdict"] == "cannot_tell"
    assert all(ln["kind"] != "itinerary" for ln in led["lines"])


def test_a_recheck_never_proves_over_on_fares_of_unknown_age():
    live = dict(FARE, price_usd=3400, live_fare=True)
    res = {"flights": {"results": [live]}, "hotels": HOTELS}
    fresh = trip_cost.search_ledger(_request(), res, ITIN)
    stale = trip_cost.search_ledger(_request(), res, ITIN, fares_fresh=False)
    assert fresh["budget"]["verdict"] == "over" and fresh["sure_lo"] == 3400.0
    assert stale["budget"]["verdict"] == "may_be_over" and stale["sure_lo"] == 0.0
    (f,) = trip_cost.ledger_findings(stale)
    assert f["certainty"] == "may_clash"
    assert trip_cost.budget_check(fresh)["sure_lo"] == 3400.0


def test_prompt_says_who_reports_an_overrun():
    over = trip_cost.search_ledger(
        _request(), {"flights": {"results": [FARE]}, "hotels": HOTELS}, ITIN
    )
    assert (
        "do NOT add a finding that the trip is over budget"
        in trip_cost.prompt_block(over)
    )
    # the checks are off: the agent may judge, from the app's figures
    assert "you may report it as a budget finding" in trip_cost.prompt_block(
        over, app_reports=False
    )
    # a part has no price: the app cannot settle it, so the agent may flag it
    cheap = {"results": [dict(FARE, price_usd=500)]}
    blind = trip_cost.search_ledger(
        _request(), {"flights": cheap, "hotels": None}, ITIN
    )
    assert "you may report it as a budget finding" in trip_cost.prompt_block(blind)
    partly = {
        "days": [
            {"day_number": 1, "slots": [{"estimated_cost_usd": 50}, {"activity": "x"}]}
        ]
    }
    text = trip_cost.prompt_block(
        trip_cost.search_ledger(
            _request(), {"flights": {"results": [FARE]}, "hotels": HOTELS}, partly
        )
    )
    assert "1 stop(s) have no cost and are not counted" in text


@pytest.mark.parametrize(
    "req",
    [
        {
            "search": {"num_travelers": 10**400},
            "selections": {"flight": {"price_usd": 5}},
        },
        {
            "search": {"num_travelers": 2},
            "rooms": 10**400,
            "selections": {"hotel": {"total_price_usd": 5}},
        },
        {
            "search": {},
            "results": {
                "itinerary": {
                    "days": [
                        {
                            "day_number": float("nan"),
                            "daily_estimated_cost_usd": 9,
                            "slots": [{"estimated_cost_usd": 1}],
                        }
                    ]
                }
            },
        },
    ],
)
def test_absurd_counts_never_raise_and_stay_json(req):
    out = trip_cost.compute(req)
    json.dumps(out, allow_nan=False)
    assert out["party"]["travellers"] <= trip_cost.MAX_COUNT
    assert out["party"]["rooms"] <= trip_cost.MAX_COUNT


def test_strict_dates_and_ascii_digits_like_the_apps():
    """The web and Android read only YYYY-MM-DD and ASCII digits."""
    hotel = {"selections": {"hotel": {"name": "H", "price_per_night_usd": 100}}}
    for dep, ret in (
        ("20270401", "20270407"),
        ("2027-W01-1", "2027-W02-1"),
        ("2027-04-01", "2027-4-7"),
    ):
        out = trip_cost.compute(
            {
                "search": {
                    "departure_date": dep,
                    "return_date": ret,
                    "num_travelers": 1,
                },
                **hotel,
            }
        )
        assert out["party"]["nights"] is None
    out = trip_cost.compute(
        {
            "search": {"num_travelers": 1},
            "selections": {"activities": [{"name": "A", "price_usd": "٤٥"}]},
        }
    )
    assert out["unknown"] and out["total"] is None


def test_a_budget_too_small_to_be_one_is_no_budget():
    out = trip_cost.compute(
        {
            "search": {"num_travelers": 1, "budget_usd": 0.001},
            "selections": {"flight": {"price_usd": 5}},
        }
    )
    assert out["budget"] is None


# ── Multi-city stays ─────────────────────────────────────────────────────


def test_nights_per_city_are_the_servers_own_split():
    """The ledger prices a city's stay for the nights the planner gave that
    city (TravelSearchRequest.city_stays), ties and asked nights included."""
    from app.schemas.request import TravelSearchRequest

    for days, asked in [(5, None), (7, None), (7, [3, None]), (6, [9, None])]:
        req = TravelSearchRequest(
            origin="JFK",
            destination="Rome",
            destinations=["Paris", "Rome"],
            destination_nights=asked,
            departure_date=date(2027, 4, 1),
            return_date=date(2027, 4, 1 + days),
            nationality="American",
        )
        search = trip_cost._search_fields(req)
        got = trip_cost._stop_nights(search, search["destinations"], days)
        assert got == [s["nights"] for s in req.city_stays]
    # 2.5 rounds to the even 2: 2 + 3, never 3 + 2
    assert trip_cost._stop_nights({}, ["A", "B"], 5) == [2, 3]
    # junk nights are "not asked", never a count
    assert trip_cost._stop_nights(
        {"destination_nights": [True, "3", -1, 2.0]}, ["A", "B"], 6
    ) == [3, 3]
    assert trip_cost._stop_nights({}, ["A", "B"], None) is None


def test_a_hotel_is_tied_to_its_city_or_not_at_all():
    stops = ["Paris, France", "São Paulo", "CDG"]
    assert trip_cost.stop_of({"city": "paris"}, stops) == 0
    assert trip_cost.stop_of({"city": "Sao Paulo, Brazil"}, stops) == 1
    # the name wins over a stale index; the index stands in for a code
    assert trip_cost.stop_of({"city": "Paris", "stop_index": 2}, stops) == 0
    assert trip_cost.stop_of({"city": "Lyon", "stop_index": 2}, stops) == 2
    assert trip_cost.stop_of({"city": "Lyon"}, stops) == "city_not_in_trip"
    assert trip_cost.stop_of({"city": "Lyon", "stop_index": 3}, stops) == (
        "city_not_in_trip"
    )
    assert trip_cost.stop_of({"stop_index": True}, stops) == "no_city"
    assert trip_cost.stop_of({"city": ["Paris"]}, stops) == "no_city"
    assert trip_cost.stop_of({}, stops) == "no_city"


def test_the_server_writes_each_hotels_stop_and_never_guesses():
    data = {
        "results": [
            {"name": "A", "city": "Rome"},
            {"name": "B", "city": "paris, france", "stop_index": 7},
            {"name": "C", "city": "Milan", "stop_index": 0},
            {"name": "D"},
            "junk",
        ]
    }
    trip_cost.stamp_hotel_stops(data, ["Paris, France", "Rome, Italy"])
    assert [h.get("stop_index") for h in data["results"][:4]] == [1, 0, None, None]
    # one city, an error or junk: nothing is written and nothing raises
    single = {"results": [{"name": "A", "city": "Rome"}]}
    trip_cost.stamp_hotel_stops(single, ["Rome"])
    trip_cost.stamp_hotel_stops(single, None)
    assert "stop_index" not in single["results"][0]
    for junk in (None, [], {"error": "x"}, {"results": "no"}):
        trip_cost.stamp_hotel_stops(junk, ["A", "B"])


def test_a_multi_city_search_prices_each_citys_stay():
    request = _request(
        return_date=date(2027, 4, 8),
        destinations=["Paris, France", "Rome, Italy"],
        destination_nights=[3, None],
    )
    hotels = {
        "results": [
            {"name": "P", "city": "Paris", "price_per_night_usd": 100},
            {"name": "R", "city": "Rome", "price_per_night_usd": 50},
        ]
    }
    led = trip_cost.search_ledger(
        request,
        {"flights": {"results": [dict(FARE, price_usd=500)]}, "hotels": hotels},
        ITIN,
    )
    stays = [ln for ln in led["lines"] if ln["kind"] == "hotel"]
    # 3 nights in Paris and the other 4 in Rome, 1 room for 2 travellers
    assert [(s["label"], s["lo"], s["params"]["nights"]) for s in stays] == [
        ("Hotel in Paris", 300.0, 3),
        ("Hotel in Rome", 200.0, 4),
    ]
    assert led["unknown"] == []
    # 1,000 fares + 500 stays + 100 itinerary
    assert led["total"]["lo"] == 1600.0 and led["budget"]["verdict"] == "within"
    check = trip_cost.budget_check(led)
    assert check["unknown"] == 0 and check["unknown_parts"] == []
    text = trip_cost.prompt_block(led)
    assert "Hotel in Paris: $300 (AI estimate)" in text
    assert "Hotel in Rome: $200 (AI estimate)" in text


def test_the_budget_check_names_the_stay_that_has_no_price():
    request = _request(destinations=["Paris, France", "Rome, Italy"])
    hotels = {"results": [{"name": "P", "city": "Paris", "price_per_night_usd": 100}]}
    led = trip_cost.search_ledger(
        request,
        {"flights": {"results": [dict(FARE, price_usd=500)]}, "hotels": hotels},
        ITIN,
    )
    check = trip_cost.budget_check(led)
    assert check["verdict"] == "cannot_tell" and check["unknown"] == 1
    assert check["unknown_parts"] == [
        {"kind": "hotel", "reason": "no_hotel", "city": "Rome, Italy", "stop": 1}
    ]
    assert trip_cost.ledger_findings(led) == []
    assert "- Stay in Rome: no price known (no_hotel)" in trip_cost.prompt_block(led)
    # a part without a city carries none
    led = trip_cost.search_ledger(_request(), {"flights": None, "hotels": HOTELS}, ITIN)
    assert trip_cost.budget_check(led)["unknown_parts"] == [
        {"kind": "flight", "reason": "no_results"}
    ]


def test_a_city_visited_twice_gets_a_price_for_each_stay():
    """Rome, Florence, Rome (or two airports of one city): a Rome hotel is an
    option for both Rome stays, each for its own nights, so the budget can
    be judged; the two lines and a missing stay can be told apart."""
    stops = ["Rome, Italy", "Florence, Italy", "Rome, Italy"]
    assert trip_cost.stops_of({"city": "rome"}, stops) == [0, 2]
    assert trip_cost.stops_of({"city": "Florence"}, stops) == [1]
    assert trip_cost.stops_of({"city": "Pisa"}, stops) == "city_not_in_trip"
    assert trip_cost.stops_of({}, stops) == "no_city"
    # codes: the index names one stop, and the other visit of that city follows
    codes = ["FCO", "FLR", "FCO"]
    assert trip_cost.stops_of({"city": "Rome", "stop_index": 0}, codes) == [0, 2]
    assert trip_cost.stops_of({"city": "Rome"}, ["ORY", "CDG"], ["Paris", "Paris"]) == (
        "city_not_in_trip"
    )
    assert trip_cost.stops_of(
        {"city": "Paris"}, ["ORY", "CDG"], ["Paris", "Paris"]
    ) == [
        0,
        1,
    ]
    # a picked hotel is one stay: the first
    assert trip_cost.stop_of({"city": "Rome"}, stops) == 0
    assert trip_cost.visits(trip_cost.stop_keys(stops)) == [1, None, 2]

    request = _request(
        return_date=date(2027, 4, 8),
        destinations=stops,
        destination_nights=[1, None, None],
    )
    hotels = {
        "results": [
            {"name": "R", "city": "Rome", "price_per_night_usd": 100},
            {"name": "F", "city": "Florence", "price_per_night_usd": 80},
        ]
    }
    led = trip_cost.search_ledger(request, {"flights": None, "hotels": hotels}, ITIN)
    stays = [ln for ln in led["lines"] if ln["kind"] == "hotel"]
    # 7 nights: 1 asked, then 3 + 3
    assert [(s["label"], s["lo"], s["params"].get("visit")) for s in stays] == [
        ("Hotel in Rome (stop 1)", 100.0, 1),
        ("Hotel in Florence", 240.0, None),
        ("Hotel in Rome (stop 3)", 300.0, 2),
    ]
    assert [u["kind"] for u in led["unknown"]] == ["flight"]
    # only Florence has a hotel: both Rome stays are named, each by its stop
    led = trip_cost.search_ledger(
        request, {"flights": None, "hotels": {"results": hotels["results"][1:]}}, ITIN
    )
    parts = trip_cost.budget_check(led)["unknown_parts"]
    assert parts[1:] == [
        {
            "kind": "hotel",
            "reason": "no_hotel",
            "city": "Rome, Italy",
            "stop": 0,
            "visit": 1,
        },
        {
            "kind": "hotel",
            "reason": "no_hotel",
            "city": "Rome, Italy",
            "stop": 2,
            "visit": 2,
        },
    ]
    assert (
        "- Stay in Rome (stop 3): no price known (no_hotel)"
        in trip_cost.prompt_block(led)
    )


def test_the_card_total_is_only_written_when_it_is_true_of_the_stay():
    """A city visited twice for different lengths has no one "stay total":
    the model's figure is removed, never replaced by one of the two. The
    same without the nights (no return date)."""
    stops = ["Rome", "Florence", "Rome"]

    def stamped(nights):
        data = {
            "results": [
                {
                    "name": "R",
                    "city": "Rome",
                    "price_per_night_usd": 100,
                    "total_price_usd": 700,
                },
                {
                    "name": "F",
                    "city": "Florence",
                    "price_per_night_usd": 80,
                    "total_price_usd": 560,
                },
                {"name": "T", "city": "Rome", "total_price_usd": 500},
            ]
        }
        trip_cost.stamp_hotel_stops(data, stops, nights)
        return [
            (h.get("stop_index"), h.get("total_price_usd")) for h in data["results"]
        ]

    assert stamped([1, 3, 3]) == [(0, None), (1, 240.0), (0, 500)]
    assert stamped([2, 3, 2]) == [(0, 200.0), (1, 240.0), (0, 500)]
    assert stamped(None) == [(0, None), (1, None), (0, 500)]


def test_whole_numbers_whatever_their_spelling():
    assert [trip_cost._whole(v) for v in (2, 2.0, -3.0, 0)] == [2, 2, -3, 0]
    for junk in (2.5, "2", True, None, float("inf"), float("nan"), [2], {}):
        assert trip_cost._whole(junk) is None
    assert trip_cost.default_rooms(3.0) == 2 and trip_cost.default_rooms(2.5) == 1
    assert trip_cost.compute({"rooms": 2.0, "search": {}})["party"]["rooms"] == 2


# ── Phase 4c: ground transport in the budget ledger ─────────────────────────


def _topt(amount, per="party", basis="estimate", currency="USD", mode="train", **kw):
    return {
        "from": "London",
        "to": "Paris",
        "mode": mode,
        "price": {"amount": amount, "currency": currency, "per": per, "basis": basis},
        **kw,
    }


def _tlines(led):
    return [ln for ln in led["lines"] if ln["kind"] == "transport"]


def test_transport_fare_party_estimate_is_trip_total_agent():
    led = trip_cost._Ledger({"search": {"num_travelers": 2}})
    q = led.transport_fare(_topt(200, "party", "estimate"))
    assert (q.lo, q.unit, q.basis) == (20000, "USD/trip", "agent")


def test_transport_fare_person_times_travellers():
    led = trip_cost._Ledger({"search": {"num_travelers": 2}})
    q = led.transport_fare(_topt(200, "person", "estimate"))
    assert q.lo == 40000 and q.unit == "USD/trip"


def test_transport_fare_live_is_published_never_observed():
    led = trip_cost._Ledger({"search": {"num_travelers": 1}})
    q = led.transport_fare(_topt(100, "party", "live"))
    assert q.basis == "published"


def test_transport_fare_non_usd_or_missing_is_none():
    led = trip_cost._Ledger({"search": {"num_travelers": 1}})
    assert led.transport_fare(_topt(100, "party", "estimate", currency="EUR")) is None
    assert led.transport_fare(_topt(None)) is None


def test_ground_only_results_fare_replaces_flight_miss():
    res = {
        "flights": {"results": []},
        "transport": {
            "legs": [{"from": "A", "to": "B", "options": [_topt(120), _topt(90)]}]
        },
    }
    led = trip_cost.search_ledger(_request(), res, None)
    tl = _tlines(led)
    assert len(tl) == 1 and tl[0]["lo"] == 90.0  # cheapest option
    assert not any(u["kind"] == "flight" for u in led["unknown"])


def test_selections_transport_counted_in_plan():
    out = trip_cost.compute(
        {
            "search": {"num_travelers": 2},
            "selections": {"transport": [_topt(90, "party", "estimate")]},
        }
    )
    tl = [ln for ln in out["lines"] if ln["kind"] == "transport"]
    assert tl and tl[0]["lo"] == 90.0


def test_flights_present_transport_ignored_regression():
    res_base = {"flights": {"results": [dict(FARE, price_usd=500)]}, "hotels": HOTELS}
    res_t = {
        **res_base,
        "transport": {"legs": [{"from": "A", "to": "B", "options": [_topt(999)]}]},
    }
    base = trip_cost.search_ledger(_request(), res_base, ITIN)
    with_t = trip_cost.search_ledger(_request(), res_t, ITIN)
    assert _tlines(with_t) == []
    assert base["lines"] == with_t["lines"] and base["unknown"] == with_t["unknown"]


def test_ground_only_optionless_leg_is_listed_unknown_not_silent():
    # A leg with no options must be listed as unknown (never silently $0),
    # so the budget can't be called "within" on a missing main cost.
    res = {
        "flights": {"results": []},
        "hotels": HOTELS,
        "transport": {"legs": [{"from": "A", "to": "B", "options": []}]},
    }
    led = trip_cost.search_ledger(_request(budget_usd=100000), res, None)
    assert any(u["kind"] == "transport" for u in led["unknown"])
    assert led["budget"]["verdict"] != "within"
