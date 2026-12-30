"""option_carbon_kg — Phase 3 Task 4 (per-leg CO2e from DESNZ ground factors)."""

from app.services.carbon import factors
from app.services.transport_carbon import cheapest_option, option_carbon_kg


def _ground(key):
    return factors()["ground"][key]["value"]


def test_train_uses_rail_national_factor():
    kg, basis = option_carbon_kg("train", 300.0, travelers=1)
    assert basis == "factor"
    assert kg == round(300.0 * _ground("rail_national"), 1)


def test_train_international_uses_rail_international():
    kg, _ = option_carbon_kg("train", 300.0, travelers=1, international=True)
    assert kg == round(300.0 * _ground("rail_international"), 1)


def test_bus_uses_coach_factor():
    kg, _ = option_carbon_kg("bus", 300.0, travelers=1)
    assert kg == round(300.0 * _ground("coach"), 1)


def test_rail_scales_with_travelers_party_total():
    four = option_carbon_kg("train", 300.0, travelers=4)[0]
    assert four == round(300.0 * _ground("rail_national") * 4, 1)


def test_car_is_vehicle_basis_not_multiplied_by_travelers():
    one = option_carbon_kg("car", 300.0, travelers=1)[0]
    four = option_carbon_kg("car", 300.0, travelers=4)[0]
    assert one == four == round(300.0 * _ground("car_average"), 1)


def test_unknown_mode_returns_none():
    assert option_carbon_kg("teleport", 300.0) == (None, None)


def test_no_distance_returns_none():
    assert option_carbon_kg("train", None) == (None, None)
    assert option_carbon_kg("train", 0.0) == (None, None)


# --- Phase 4b Task 1: cheapest_option(leg) ---


def test_cheapest_option_picks_min_price_amount():
    leg = {
        "options": [
            {"mode": "car", "price": {"amount": 120, "currency": "USD"}},
            {"mode": "train", "price": {"amount": 90, "currency": "USD"}},
            {"mode": "bus", "price": {"amount": 110, "currency": "USD"}},
        ]
    }
    assert cheapest_option(leg)["mode"] == "train"


def test_cheapest_option_unpriced_falls_back_to_first():
    leg = {
        "options": [
            {"mode": "mixed", "price": {"amount": None, "currency": "USD"}},
            {"mode": "car", "price": {"amount": 0, "currency": "USD"}},
        ]
    }
    assert cheapest_option(leg)["mode"] == "mixed"


def test_cheapest_option_no_options_returns_none():
    assert cheapest_option({"options": []}) is None
    assert cheapest_option({}) is None


def test_cheapest_option_skips_non_dict_options():
    leg = {
        "options": [
            "bogus",
            {"mode": "train", "price": {"amount": 90}, "carbon_kg": 12.0},
        ]
    }
    assert cheapest_option(leg)["mode"] == "train"
