"""Carbon target check (services/carbon_targets.py): smallest sufficient
levers and the met / missed / cannot-tell verdicts."""

import random

from app.services import carbon, carbon_targets
from app.services.carbon_targets import smallest_levers, target_check


def lever(code, saving, **params):
    return {"code": code, "label": code.title(), "saving_kg": saving, "params": params}


def cat(key, current, floor, *levers):
    target_key = "transport" if key == "ground" else key
    return {
        "key": key,
        "target_key": target_key,
        "current_kg": current,
        "floor_kg": floor,
        "levers": list(levers),
    }


def codes(result):
    return [(e["category"], e["code"]) for e in result]


def test_one_lever_is_preferred_to_two():
    hint = {
        "categories": [
            cat("flights", 100, 70, lever("economy_cabin", 30)),
            cat(
                "food",
                100,
                60,
                lever("diet", 20, diet="vegetarian"),
                lever("diet", 40, diet="vegan"),
            ),
        ]
    }
    assert codes(smallest_levers(hint, 35)) == [("food", "diet")]
    assert smallest_levers(hint, 35)[0]["params"] == {"diet": "vegan"}


def test_gentlest_sufficient_diet():
    hint = {
        "categories": [
            cat(
                "food",
                101.2,
                40.1,
                lever("diet", 26.3, diet="pescatarian"),
                lever("diet", 40.1, diet="vegetarian"),
                lever("diet", 61.1, diet="vegan"),
            )
        ]
    }
    assert smallest_levers(hint, 30)[0]["params"] == {"diet": "vegetarian"}
    assert smallest_levers(hint, 20)[0]["params"] == {"diet": "pescatarian"}
    assert smallest_levers(hint, 41.2)[0]["params"] == {"diet": "vegan"}


def test_floor_counts_as_its_levers():
    """Flights 10, 9, 9 with a floor of 25 (three changes), two other
    categories with one lever of 8 each; need 27. The floor plus the earlier
    lever of 8 is four changes and the only way."""
    hint = {
        "categories": [
            cat(
                "flights",
                100,
                75,
                lever("economy_cabin", 10),
                lever("nonstop", 9),
                lever("rail", 9),
            ),
            cat("stays", 50, 42, lever("share_rooms", 8)),
            cat("activities", 8, 0, lever("skip_motorised", 8)),
        ]
    }
    got = smallest_levers(hint, 27)
    assert codes(got) == [("flights", "all"), ("stays", "share_rooms")]
    assert [x["code"] for x in got[0]["levers"]] == ["economy_cabin", "nonstop", "rail"]
    assert (
        got[0]["saving_kg"] == 25.0
        and got[0]["label"] == "Economy_Cabin + Nonstop + Rail"
    )
    # 10 + 8 + 8 = 26 is not enough without the floor; 18 needs two levers
    assert codes(smallest_levers(hint, 18)) == [
        ("flights", "economy_cabin"),
        ("stays", "share_rooms"),
    ]


def test_ground_floor_is_walk_and_rail_only():
    hint = {
        "categories": [
            cat(
                "ground",
                60,
                20,
                lever("public_transport", 7),
                lever("walk_cycle", 10),
                lever("intercity_rail", 30),
            )
        ]
    }
    got = smallest_levers(hint, 35)
    assert codes(got) == [("ground", "all")]
    assert sorted(x["code"] for x in got[0]["levers"]) == [
        "intercity_rail",
        "walk_cycle",
    ]


def test_no_floor_option_for_food_or_on_rounding_only():
    food = {"categories": [cat("food", 100, 38.8, lever("diet", 61.1, diet="vegan"))]}
    assert smallest_levers(food, 61.2) is None
    flights = {"categories": [cat("flights", 100, 69.9, lever("economy_cabin", 30))]}
    assert smallest_levers(flights, 30.1) is None  # floor differs by 0.1 kg only


def test_nothing_needed_and_unreachable():
    hint = {"categories": [cat("food", 100, 60, lever("diet", 40, diet="vegan"))]}
    assert smallest_levers(hint, 0) == []
    assert smallest_levers(hint, 0.04) == []
    assert smallest_levers(hint, 41) is None
    assert smallest_levers({}, 5) is None
    assert (
        smallest_levers({"categories": [3, {"key": "food", "levers": "x"}]}, 5) is None
    )


def _reference(hint, need_kg):
    """Written separately: every subset of single levers (one per category)
    and floors, scored the same way."""
    need = round(need_kg * 10)
    if need < 1:
        return 0, 0
    per_cat = []
    for i, c in enumerate(hint["categories"]):
        opts = [(0, 0)]
        levers = sorted(
            (
                round(lv["saving_kg"] * 10)
                for lv in c["levers"]
                if round(lv["saving_kg"] * 10) > 0
            ),
            reverse=True,
        )[:4]
        opts += [(s, 1) for s in levers]
        floor_set = {
            "flights": None,
            "stays": None,
            "ground": ("walk_cycle", "intercity_rail"),
        }
        if c["key"] in floor_set and levers:
            top4 = sorted(
                (lv for lv in c["levers"] if round(lv["saving_kg"] * 10) > 0),
                key=lambda lv: -round(lv["saving_kg"] * 10),
            )[:4]
            made = [
                lv
                for lv in top4
                if floor_set[c["key"]] is None or lv["code"] in floor_set[c["key"]]
            ]
            fs = round((c["current_kg"] - c["floor_kg"]) * 10)
            if made and fs > levers[0] + 1:
                opts.append((fs, len(made)))
        per_cat.append(opts)
    best = None

    def walk(i, saving, changes):
        nonlocal best
        if i == len(per_cat):
            if saving >= need and (best is None or (changes, saving) < best):
                best = (changes, saving)
            return
        for s, ch in per_cat[i]:
            walk(i + 1, saving + s, changes + ch)

    walk(0, 0, 0)
    return best


def test_matches_a_try_everything_reference():
    rng = random.Random(3)
    names = {
        "flights": ["economy_cabin", "nonstop", "rail"],
        "stays": ["share_rooms"],
        "ground": ["public_transport", "walk_cycle", "intercity_rail"],
        "food": ["diet", "diet", "diet"],
        "activities": ["skip_motorised"],
    }
    for _ in range(2000):
        cats = []
        for key in carbon.CATEGORIES:
            levers = [
                lever(code, round(rng.uniform(0, 60), 1))
                for code in names[key]
                if rng.random() < 0.8
            ]
            current = round(rng.uniform(80, 300), 1)
            top = max((lv["saving_kg"] for lv in levers), default=0)
            floor = round(current - top - rng.choice([0, 0, rng.uniform(0, 40)]), 1)
            cats.append(cat(key, current, max(0.0, floor), *levers))
        hint = {"categories": cats}
        need = round(rng.uniform(0, 220), 1)
        got, want = smallest_levers(hint, need), _reference(hint, need)
        if want is None:
            assert got is None
            continue
        changes = sum(len(e.get("levers", [1])) for e in got)
        saving = sum(round(e["saving_kg"] * 10) for e in got)
        assert (changes, saving) == want
        assert saving >= round(need * 10)
        assert len({e["category"] for e in got}) == len(got)


# ── target_check on real answers ─────────────────────────────────────────

REQ = {
    "search": {
        "origin": "LHR",
        "destination": "Paris",
        "departure_date": "2027-04-01",
        "return_date": "2027-04-08",
        "num_travelers": 2,
    },
    "results": {
        "flights": {
            "results": [
                {
                    "outbound": {
                        "origin": "LHR",
                        "destination": "CDG",
                        "stops": 0,
                        "layovers": [],
                    }
                }
            ]
        },
        "hotels": {"results": [{"name": "H", "price_per_night_usd": 100}]},
    },
    "diet": "mixed",
}


def run(**extra):
    return carbon.compute({**REQ, **extra}, check_targets=True)


def test_no_inputs_or_switch_off_means_no_key():
    assert "target_check" not in run()
    assert "target_check" not in carbon.compute({**REQ, "target_kg": 100})
    assert carbon.compute({**REQ, "target_kg": 100}) == {
        k: v for k, v in run(target_kg=100).items() if k != "target_check"
    }


def test_total_met_missed_and_tolerance():
    base = run()["total_kg"]
    met = run(target_kg=base + 100)["target_check"]
    assert met["total"] == {
        "target_kg": base + 100,
        "actual_kg": base,
        "over_kg": 0.0,
        "state": "met",
        "met": True,
    }
    assert met["levers"] == [] and met["reachable"] is True and met["categories"] == []
    assert run(target_kg=base - 0.4)["target_check"]["total"]["state"] == "met"
    missed = run(target_kg=base - 30)["target_check"]
    assert missed["total"]["state"] == "missed" and missed["total"]["over_kg"] == 30.0
    assert missed["reachable"] is True
    assert sum(e["saving_kg"] for e in missed["levers"]) >= 30
    assert len(missed["levers"]) == 1


def test_target_under_the_floor_is_unreachable():
    out = run(target_kg=1)
    check = out["target_check"]
    assert check["reachable"] is False and check["levers"] is None
    assert check["floor_kg"] == out["targets_hint"]["floor_kg"] > 1


def test_categories_and_unknown_keys():
    # A search without flights: that category cannot be judged
    req = {**REQ, "results": {"hotels": REQ["results"]["hotels"]}}
    food = next(
        c["kg"] for c in carbon.compute(req)["categories"] if c["key"] == "food"
    )
    check = carbon.compute(
        {
            **req,
            "targets": {
                "food": food - 20,
                "transport": 500,
                "flights": 10,
                "bogus": 1,
                "stays": -4,
            },
        },
        check_targets=True,
    )["target_check"]
    by = {c["key"]: c for c in check["categories"]}
    assert set(by) == {"flights", "ground", "food"}
    assert by["food"]["state"] == "missed" and by["food"]["over_kg"] == 20.0
    assert by["ground"]["state"] == "met" and by["ground"]["target_key"] == "transport"
    assert by["flights"]["state"] == "cannot_tell" and by["flights"]["met"] is False
    assert check["total"] is None
    assert [e["category"] for e in check["levers"]] == ["food"]


def test_category_missed_while_total_met_and_reverse():
    out = run()
    food = next(c["kg"] for c in out["categories"] if c["key"] == "food")
    check = run(target_kg=out["total_kg"] + 50, targets={"food": food - 10})[
        "target_check"
    ]
    assert check["total"]["state"] == "met"
    assert [e["category"] for e in check["levers"]] == ["food"]
    # a reachable total with an unreachable category
    check = run(target_kg=out["total_kg"] - 5, targets={"food": 1})["target_check"]
    assert check["total"]["state"] == "missed"
    assert check["reachable"] is False and check["levers"] is None


def test_not_higher():
    total = run()["total_kg"]
    assert run(previous_total_kg=total)["target_check"]["not_higher"] is True
    assert run(previous_total_kg=total - 1)["target_check"]["not_higher"] is False
    assert run(target_kg=total)["target_check"]["not_higher"] is None


def test_weakest_method_and_no_lines():
    assert run(target_kg=9999)["target_check"]["weakest_method"] in (
        "estimate",
        "factor",
    )
    empty = {
        "total_kg": 0.0,
        "lines": [],
        "categories": [],
        "assumptions": [],
        "targets_hint": {},
    }
    check = target_check(empty, {"target_kg": 10})
    assert check["total"]["state"] == "cannot_tell" and check["weakest_method"] is None
    assert check["flight_methods"] == [] and check["levers"] == []


def test_clean_targets():
    assert carbon_targets.clean_targets(
        {"food": 5, "x": 1, "stays": True, "flights": float("nan"), "transport": "3"}
    ) == {"food": 5.0}
    assert carbon_targets.clean_targets(None) == {}


def test_a_total_missing_the_flights_or_the_stay_is_never_met():
    """From the independent review: 'met' on a footprint that leaves out a
    whole part of the trip would present an incomplete sum as a met target."""
    answer = run()
    for code in carbon_targets.INCOMPLETE_CODES:
        partial = dict(answer, assumptions=[*answer["assumptions"], {"code": code}])
        check = target_check(partial, {"target_kg": 99999, "previous_total_kg": 99999})
        assert (
            check["total"]["state"] == "cannot_tell" and check["total"]["met"] is False
        )
        assert check["not_higher"] is None and check["left_out"] == [code]
        assert check["levers"] == []


def test_a_search_whose_flight_search_failed_is_never_met():
    """From the third review: a search result (unlike a plan) has no
    "flights_none" assumption when its flights are missing."""
    answer = run()
    cats = [
        dict(c, included=False, kg=0.0) if c["key"] == "flights" else c
        for c in answer["categories"]
    ]
    check = target_check(
        dict(answer, categories=cats), {"target_kg": 99999, "previous_total_kg": 99999}
    )
    assert check["total"]["state"] == "cannot_tell" and check["not_higher"] is None
    assert check["left_out"] == ["flights_none"]

    out = carbon.compute(
        {
            "search": REQ["search"],
            "results": {"flights": {"error": "timed out"}},
            "target_kg": 99999,
        },
        check_targets=True,
    )
    assert out["target_check"]["total"]["state"] == "cannot_tell"
