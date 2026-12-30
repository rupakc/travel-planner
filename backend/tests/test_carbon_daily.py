"""Estimated daily carbon footprint (services/carbon_daily.py, #12) and the
Carbon planner additions to POST /api/carbon/trip (#8).

Golden numbers come from backend/app/data/carbon_factors.json (DESNZ 2026),
so a factor refresh that moves them fails here on purpose."""

import copy
import json
from datetime import date

import pytest

from app.schemas.request import TravelSearchRequest
from app.services import carbon
from app.services.carbon_daily import attach_daily_carbon

G = carbon.factors()["ground"]
METRO, BUS, TAXI = (G[k]["value"] for k in ("metro", "bus_local", "taxi_vehicle"))
FR_HOTEL = carbon.factors()["hotel"]["by_country"]["FR"]["value"]  # 6.7

TRIP = {
    "origin": "London",
    "destination": "Paris",
    "departure_date": "2026-05-01",
    "return_date": "2026-05-04",  # 3 nights, 4 days
    "num_travelers": 2,
}
KM_0_1_LAT = 11.1195  # 0.1 degree of latitude


def slot(activity, lat=None, lng=None, **kw):
    s = {"activity": activity, **kw}
    if lat is not None:
        s.update(lat=lat, lng=lng)
    return s


def itin(*days, city="Paris"):
    return {
        "days": [
            {"day_number": i + 1, "city": city, "slots": list(slots)}
            for i, slots in enumerate(days)
        ]
    }


def leg(o, d, **kw):
    return {"origin": o, "destination": d, "stops": 0, "layovers": [], **kw}


def bd(day):
    return day["carbon"]["breakdown"]


# ── Shape, sums, totals ─────────────────────────────────────────────────────


def test_every_day_gets_carbon_and_parts_add_up():
    it = itin(
        [slot("Louvre", 48.80, 2.30), slot("Lunch", 48.90, 2.30)],
        [slot("Orsay", 48.86, 2.32)],
        [],
        [slot("Leave")],
    )
    out = attach_daily_carbon(it, TRIP)
    assert out is it  # in place
    for day in out["days"]:
        c = day["carbon"]
        assert set(c) == {"kg", "breakdown", "method", "basis"}
        assert set(c["breakdown"]) == {"transport", "activities", "stay", "flights"}
        assert c["method"] == "estimate"
        assert c["kg"] == pytest.approx(sum(c["breakdown"].values()), abs=1e-9)
        assert isinstance(c["basis"], str) and "meals not included" in c["basis"]
    assert out["carbon_total_kg"] == pytest.approx(
        sum(d["carbon"]["kg"] for d in out["days"]), abs=1e-6
    )


def test_stay_is_a_night_per_day_before_the_trip_end():
    it = itin([], [], [], [])
    attach_daily_carbon(it, TRIP)
    stays = [bd(d)["stay"] for d in it["days"]]
    # 2 travellers -> 1 room; France 6.7 kg per room-night; last day no night
    assert stays == [FR_HOTEL, FR_HOTEL, FR_HOTEL, 0.0]


def test_measured_transport_uses_default_mix_and_stated_modes():
    it = itin(
        [slot("Start", 48.80, 2.30), slot("Museum", 48.90, 2.30)],
        [slot("Start", 48.80, 2.30), slot("Take the metro to Montmartre", 48.90, 2.30)],
        [slot("Start", 48.80, 2.30), slot("Walk to the Marais", 48.90, 2.30)],
        [slot("Start", 48.80, 2.30), slot("Walking tour", 48.90, 2.30)],
    )
    attach_daily_carbon(it, TRIP)
    n = 2
    mix = 0.4 * METRO * n + 0.4 * BUS * n + 0.2 * TAXI  # one taxi for two
    t = [bd(d)["transport"] for d in it["days"]]
    assert t[0] == pytest.approx(round(KM_0_1_LAT * mix, 1))
    assert t[1] == pytest.approx(round(KM_0_1_LAT * METRO * n, 1))
    assert t[2] == 0.0  # walked
    # "Walking tour" says what you do there, not how you got there
    assert t[3] == t[0]
    assert "11.1 km local trips" in it["days"][0]["carbon"]["basis"]


def test_explicit_transport_field_wins():
    it = itin([slot("A", 48.80, 2.30), slot("B", 48.90, 2.30, transport="taxi")])
    attach_daily_carbon(it, {**TRIP, "num_travelers": 5})
    # 5 travellers need 2 taxis (taxi is per vehicle)
    assert bd(it["days"][0])["transport"] == pytest.approx(
        round(KM_0_1_LAT * TAXI * 2, 1)
    )


def test_missing_coordinates_degrade_to_the_per_day_estimate():
    it = itin([slot("No coords"), slot("Still none")], [{"activity": None}])
    attach_daily_carbon(it, TRIP)
    per_day = carbon.factors()["assumptions"]["ground_default_km_per_day"]
    mix = 0.4 * METRO * 2 + 0.4 * BUS * 2 + 0.2 * TAXI
    for d in it["days"]:
        assert bd(d)["transport"] == pytest.approx(round(per_day * mix, 1))
        assert "no stops located" in d["carbon"]["basis"]


def test_far_apart_stops_are_not_local():
    it = itin([slot("Paris", 48.85, 2.35), slot("Lyon", 45.75, 4.85)])
    attach_daily_carbon(it, TRIP)
    assert bd(it["days"][0])["transport"] == 0.0


def test_unknown_activities_are_zero_never_invented():
    it = itin(
        [
            slot("Louvre museum"),
            slot("Cooking class"),
            slot("Helicopter tour over Paris"),  # no factor: left out
            slot("Seine river cruise"),
        ],
        [slot("Seine river cruise")],  # same activity again: counted once
    )
    attach_daily_carbon(it, TRIP)
    ferry = carbon.factors()["ground"]["ferry_foot"]["value"]
    assert bd(it["days"][0])["activities"] == pytest.approx(round(20 * ferry * 2, 1))
    assert bd(it["days"][1])["activities"] == 0.0


def test_measured_day_trip_is_not_counted_twice():
    it = itin(
        [slot("Hotel", 48.80, 2.30), slot("Day trip to Versailles", 48.80, 2.12)],
        [slot("Day trip to Giverny")],
    )
    attach_daily_carbon(it, TRIP)
    coach = G["coach"]["value"]
    assert bd(it["days"][0])["activities"] == 0.0
    assert bd(it["days"][1])["activities"] == pytest.approx(round(100 * coach * 2, 1))


# ── Flights on travel days ──────────────────────────────────────────────────


def _card_flight_kg(result, n=2):
    out = carbon.compute(
        {"search": {**TRIP, "num_travelers": n}, "selections": {"flight": result}}
    )
    return [ln["kg"] for ln in out["lines"] if ln["category"] == "flights"]


def test_flights_on_first_and_last_day_match_the_trip_card():
    result = {"outbound": leg("LHR", "CDG"), "return": leg("CDG", "LHR")}
    it = itin([], [], [], [])
    attach_daily_carbon(it, TRIP, flights={"results": [result]})
    out_kg, back_kg = _card_flight_kg(result)
    f = [bd(d)["flights"] for d in it["days"]]
    assert f == [
        pytest.approx(out_kg, abs=0.05),
        0.0,
        0.0,
        pytest.approx(back_kg, abs=0.05),
    ]
    assert out_kg > 0
    assert "Flight LHR–CDG" in it["days"][0]["carbon"]["basis"]


def test_flights_prefer_tim_and_take_the_cheapest_result():
    tim = {"by_class": {"economy": 50.0}, "kg_co2e_per_pax": 50.0}
    cheap = {"price_usd": 100, "outbound": leg("LHR", "CDG", emissions=tim)}
    dear = {"price_usd": 900, "outbound": leg("LHR", "JFK")}
    it = itin([], [])
    attach_daily_carbon(it, TRIP, flights={"results": [dear, cheap]})
    assert bd(it["days"][0])["flights"] == pytest.approx(100.0)  # 50 kg x 2
    assert "Google TIM" in it["days"][0]["carbon"]["basis"]


def test_one_way_has_no_return_flight():
    result = {"outbound": leg("LHR", "CDG"), "return": leg("CDG", "LHR")}
    it = itin([], [], [], [])
    attach_daily_carbon(
        it, {**TRIP, "trip_type": "one_way"}, flights={"results": [result]}
    )
    assert bd(it["days"][0])["flights"] > 0
    assert bd(it["days"][-1])["flights"] == 0.0


def test_flight_matched_by_day_date():
    result = {"outbound": leg("LHR", "CDG"), "return": leg("CDG", "LHR")}
    it = itin([], [], [], [])
    for i, d in enumerate(it["days"]):
        d["date"] = f"2026-05-0{i + 1}"
    attach_daily_carbon(it, TRIP, flights=result)  # a picked result
    assert bd(it["days"][3])["flights"] > 0
    assert sum(bd(d)["flights"] for d in it["days"][1:3]) == 0.0


def test_unknown_airport_flight_is_left_out():
    it = itin([], [])
    attach_daily_carbon(
        it, TRIP, flights={"results": [{"outbound": leg("ZZZ", "QQQ")}]}
    )
    assert all(bd(d)["flights"] == 0.0 for d in it["days"])


def test_multi_city_legs_and_unflown_moves_by_train():
    req = {
        **TRIP,
        "num_travelers": 1,
        "destination": "Paris",
        "destinations": ["Paris", "Lyon"],
        "destination_nights": [2, 1],
    }
    it = {
        "days": [
            {"city": "Paris", "slots": []},
            {"city": "Paris", "slots": []},
            {"city": "Lyon", "slots": []},
            {"city": "Lyon", "slots": []},
        ]
    }
    flights = {
        "legs": [
            {"leg_index": 0, "results": [{"outbound": leg("LHR", "CDG")}]},
            {"leg_index": 2, "results": [{"outbound": leg("LYS", "LHR")}]},
        ]
    }
    attach_daily_carbon(it, req, flights=flights)
    f = [bd(d)["flights"] for d in it["days"]]
    assert f[0] > 0 and f[3] > 0 and f[1] == f[2] == 0.0
    km = carbon._km(carbon.place("Paris"), carbon.place("Lyon")) * 1.2
    per_day = carbon.factors()["assumptions"]["ground_default_km_per_day"]
    mix = 0.4 * METRO + 0.4 * BUS + 0.2 * TAXI
    train = km * G["rail_national"]["value"]
    assert bd(it["days"][2])["transport"] == pytest.approx(
        round(per_day * mix + train, 1), abs=0.05
    )
    assert "Paris–Lyon by train" in it["days"][2]["carbon"]["basis"]
    # Lyon nights use the French factor too
    assert bd(it["days"][2])["stay"] == FR_HOTEL


# ── Robustness and determinism ──────────────────────────────────────────────


def test_accepts_the_request_model():
    req = TravelSearchRequest(
        origin="LHR",
        destination="Paris",
        departure_date=date(2026, 5, 1),
        return_date=date(2026, 5, 4),
        num_travelers=2,
        nationality="British",
    )
    it = itin([], [], [], [])
    attach_daily_carbon(it, req)
    assert [bd(d)["stay"] for d in it["days"]] == [FR_HOTEL] * 3 + [0.0]


def test_deterministic():
    base = itin(
        [slot("A", 48.80, 2.30), slot("Boat trip", 48.90, 2.30)],
        [slot("Day trip to Reims")],
    )
    flights = {
        "results": [{"outbound": leg("LHR", "CDG"), "return": leg("CDG", "LHR")}]
    }
    a = attach_daily_carbon(copy.deepcopy(base), TRIP, flights)
    b = attach_daily_carbon(json.loads(json.dumps(base)), dict(TRIP), flights)
    assert a == b


@pytest.mark.parametrize(
    "itinerary",
    [None, "x", {}, {"days": None}, {"days": "x"}],
)
def test_non_itineraries_come_back_untouched(itinerary):
    before = copy.deepcopy(itinerary)
    assert attach_daily_carbon(itinerary, TRIP) == before


def test_junk_fields_never_raise():
    it = {
        "days": [
            "junk",
            {"slots": "nope"},
            {"city": 5, "slots": [None, {"lat": "x", "lng": 999}, {"activity": 7}]},
        ]
    }
    attach_daily_carbon(it, {"num_travelers": "lots"}, flights={"results": "bad"})
    assert all("carbon" in d for d in it["days"] if isinstance(d, dict))
    assert it["carbon_total_kg"] >= 0


def test_unexpected_error_leaves_no_partial_fields(monkeypatch):
    from app.services import carbon_daily

    def boom(*a, **k):
        raise RuntimeError("x")

    monkeypatch.setattr(carbon_daily, "_compute", boom)
    it = itin([], [])
    attach_daily_carbon(it, TRIP)
    assert "carbon_total_kg" not in it and "carbon" not in it["days"][0]


# ── /api/carbon/trip: targets_hint + suggested_appetite (#8) ────────────────


PLAN = {
    "search": TRIP,
    "selections": {
        "flight": {
            # Via Frankfurt: longer than non-stop, so non-stop is a lever
            "outbound": leg("LHR", "CDG", layovers=[{"airport": "FRA"}]),
            "return": leg("CDG", "LHR"),
        },
        "hotel": {"name": "x", "country_code": "FR"},
    },
    "itinerary": itin([slot("A", 48.80, 2.30), slot("Seine cruise", 48.90, 2.30)]),
    "cabin": "business",
    "rooms": 2,
}


def test_targets_hint_ranges_are_sane():
    out = carbon.compute(copy.deepcopy(PLAN))
    h = out["targets_hint"]
    assert [c["key"] for c in h["categories"]] == list(carbon.CATEGORIES)
    assert [c["target_key"] for c in h["categories"]] == [
        "flights",
        "stays",
        "transport",
        "food",
        "activities",
    ]
    cats = {c["key"]: c for c in out["categories"]}
    for c in h["categories"]:
        assert 0 <= c["floor_kg"] <= c["current_kg"] + 1e-9
        assert c["current_kg"] == pytest.approx(cats[c["key"]]["kg"], abs=0.05)
        for lv in c["levers"]:
            assert c["floor_kg"] - 0.05 <= lv["kg_after"] <= c["current_kg"] + 1e-9
            assert lv["saving_kg"] == pytest.approx(
                c["current_kg"] - lv["kg_after"], abs=0.1
            )
    assert h["current_kg"] == pytest.approx(out["total_kg"], abs=0.05)
    assert h["floor_kg"] < h["current_kg"]
    fl = next(c for c in h["categories"] if c["key"] == "flights")
    codes = {lv["code"] for lv in fl["levers"]}
    assert {"economy_cabin", "nonstop", "rail"} <= codes
    st = next(c for c in h["categories"] if c["key"] == "stays")
    # 2 travellers fit one room: half the hotel figure
    assert st["floor_kg"] == pytest.approx(st["current_kg"] / 2, abs=0.05)
    food = next(c for c in h["categories"] if c["key"] == "food")
    assert {lv["params"]["diet"] for lv in food["levers"]} == {
        "pescatarian",
        "vegetarian",
        "vegan",
    }
    assert out["diet"] == "mixed"


def test_economy_cabin_lever_equals_an_economy_run():
    biz = carbon.compute(copy.deepcopy(PLAN))
    eco = carbon.compute({**copy.deepcopy(PLAN), "cabin": "economy"})
    fl = next(c for c in biz["targets_hint"]["categories"] if c["key"] == "flights")
    lv = next(lv for lv in fl["levers"] if lv["code"] == "economy_cabin")
    eco_fl = next(c["kg"] for c in eco["categories"] if c["key"] == "flights")
    assert lv["kg_after"] == pytest.approx(eco_fl, abs=0.1)


def test_rail_lever_uses_the_lower_carbon_hint():
    out = carbon.compute(
        {
            "search": TRIP,
            "selections": {
                "flight": {"outbound": leg("LHR", "CDG"), "return": leg("CDG", "LHR")}
            },
        }
    )
    (hint,) = out["lower_carbon"]
    fl = next(c for c in out["targets_hint"]["categories"] if c["key"] == "flights")
    lv = next(lv for lv in fl["levers"] if lv["code"] == "rail")
    assert lv["kg_after"] == pytest.approx(hint["rail_kg"], abs=0.1)
    assert fl["floor_kg"] == pytest.approx(hint["rail_kg"], abs=0.1)


def test_frozen_fields_unchanged_and_suggested_appetite_only_with_target():
    base = carbon.compute(copy.deepcopy(PLAN))
    frozen = {
        "total_kg",
        "per_person_kg",
        "travellers",
        "nights",
        "diet",
        "cabin",
        "categories",
        "lines",
        "comparisons",
        "lower_carbon",
        "sources",
        "assumptions",
        "factors_version",
        "attribution",
    }
    assert frozen <= set(base)
    assert set(base) - frozen == {"targets_hint"}
    assert "suggested_appetite" not in base
    with_t = carbon.compute(
        {**copy.deepcopy(PLAN), "target_kg": base["total_kg"] * 0.7}
    )
    assert {k: with_t[k] for k in frozen} == {k: base[k] for k in frozen}
    assert with_t["suggested_appetite"] == pytest.approx(0.33, abs=0.01)


@pytest.mark.parametrize(
    "cur,tgt,expected",
    [
        (100, 100, 1.0),
        (100, 150, 1.0),
        (100, 85, 0.67),
        (100, 70, 0.33),
        (100, 55, 0.0),
        (100, 0, 0.0),
        (0, 10, None),
        (None, 10, None),
        (100, None, None),
        (100, float("nan"), None),
    ],
)
def test_carbon_appetite_from_targets(cur, tgt, expected):
    assert carbon.carbon_appetite_from_targets(cur, tgt) == expected


def test_api_targets_hint_and_suggested_appetite(client):
    r = client.post("/api/carbon/trip", json={**PLAN, "target_kg": 10})
    assert r.status_code == 200
    body = r.json()
    assert body["targets_hint"]["categories"][0]["key"] == "flights"
    assert body["suggested_appetite"] == 0.0
    r = client.post("/api/carbon/trip", json=PLAN)
    assert "suggested_appetite" not in r.json()
    assert (
        client.post("/api/carbon/trip", json={**PLAN, "target_kg": -1}).status_code
        == 422
    )


# ── Phase 4b: ground transport on travel days (flights deselected) ──────────


def _transport(*options_per_leg, frm="London", to="Paris"):
    return {
        "legs": [
            {"from": frm, "to": to, "options": list(opts)} for opts in options_per_leg
        ]
    }


def test_ground_only_leg_carbon_lands_on_arrival_day():
    base = itin([], [], [], [])
    attach_daily_carbon(base, TRIP, flights={"results": []})
    base_day0 = bd(base["days"][0])["transport"]

    it = itin([], [], [], [])
    transport = _transport(
        [{"mode": "train", "price": {"amount": 90}, "carbon_kg": 12.0}]
    )
    attach_daily_carbon(it, TRIP, flights={"results": []}, transport=transport)
    # the train leg's 12.0 kg is added on top of day 0's local trips
    assert bd(it["days"][0])["transport"] == pytest.approx(base_day0 + 12.0)
    assert all(bd(d)["flights"] == 0.0 for d in it["days"])
    assert "London–Paris by train" in it["days"][0]["carbon"]["basis"]
    # the four buckets still sum to the shown day kg
    d0 = it["days"][0]["carbon"]
    assert d0["kg"] == pytest.approx(round(sum(d0["breakdown"].values()), 1))


def test_ground_transport_ignored_when_a_flight_is_counted():
    result = {"outbound": leg("LHR", "CDG"), "return": leg("CDG", "LHR")}
    transport = _transport(
        [{"mode": "train", "price": {"amount": 90}, "carbon_kg": 999.0}]
    )
    flights_only = itin([], [], [], [])
    attach_daily_carbon(flights_only, TRIP, flights={"results": [result]})
    with_transport = itin([], [], [], [])
    attach_daily_carbon(
        with_transport, TRIP, flights={"results": [result]}, transport=transport
    )
    assert with_transport["carbon_total_kg"] == flights_only["carbon_total_kg"]
    assert [bd(d) for d in with_transport["days"]] == [
        bd(d) for d in flights_only["days"]
    ]


def test_ground_leg_with_none_carbon_is_skipped():
    base = itin([], [], [], [])
    attach_daily_carbon(base, TRIP, flights={"results": []})
    it = itin([], [], [], [])
    transport = _transport(
        [{"mode": "mixed", "price": {"amount": 90}, "carbon_kg": None}]
    )
    attach_daily_carbon(it, TRIP, flights={"results": []}, transport=transport)
    assert it["carbon_total_kg"] == base["carbon_total_kg"]
