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
