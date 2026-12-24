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
            assert [
                {"kind": u["kind"], "reason": u["reason"]} for u in out[key]
            ] == want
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


def test_ledger_finding_by_estimates():
    led = trip_cost.search_ledger(
        _request(), {"flights": {"results": [FARE]}, "hotels": HOTELS}, None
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
    assert f["params"] == {
        "total": 4000.0,
        "limit": 3000.0,
        "over": 1000.0,
        "basis": "agent",
        "unknown": 0,
        "travellers": 2,
    }
    assert "$4,000" in f["detail"] and "$3,000" in f["detail"]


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
    led = trip_cost.search_ledger(_request(), res, None)
    assert led["budget"]["verdict"] == "within" and trip_cost.ledger_findings(led) == []
    led = trip_cost.search_ledger(_request(budget_usd=None), res, None)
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
