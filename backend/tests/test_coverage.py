"""Multi-city coverage safety-net check (services/coverage.py)."""

import pytest

from app.schemas.request import TravelSearchRequest
from app.services import coverage

BASE = {
    "origin": "New York, USA",
    "destination": "Tokyo, Japan",
    "departure_date": "2026-08-10",
    "return_date": "2026-08-17",
    "nationality": "American",
}
MULTI = {
    **BASE,
    "destination": "Fiji",
    "destinations": ["Singapore", "Fiji"],
    "destination_nights": [3, 4],
}


def _req(d):
    return TravelSearchRequest(**d)


class TestMissingCities:
    def test_single_city_never_flags(self):
        data = {"results": [{"name": "X", "city": "Tokyo"}]}
        assert coverage.missing_cities(_req(BASE), data) == []

    def test_flags_the_stopover_with_no_items(self):
        # Only Fiji items came back; Singapore is missing.
        data = {"results": [{"name": "Governors", "city": "Nadi, Fiji"}]}
        # Nadi is in Fiji but not the requested city token; the check matches on
        # the city token the traveller entered, so an item tagged "Nadi" does
        # NOT satisfy "Fiji" — but here we tag the item with the requested city.
        data = {"results": [{"name": "Governors", "city": "Fiji"}]}
        assert coverage.missing_cities(_req(MULTI), data) == ["Singapore"]

    def test_all_cities_present_flags_nothing(self):
        data = {
            "results": [
                {"name": "Odette", "city": "Singapore"},
                {"name": "Governors", "city": "Fiji"},
            ]
        }
        assert coverage.missing_cities(_req(MULTI), data) == []

    def test_missing_cities_are_returned_in_trip_order(self):
        req = _req({**MULTI, "destinations": ["Paris", "Rome", "Barcelona"]})
        data = {"results": [{"name": "A", "city": "Rome"}]}
        # Paris and Barcelona both empty → trip order Paris, then Barcelona.
        assert coverage.missing_cities(req, data) == ["Paris", "Barcelona"]

    def test_no_city_tags_at_all_does_not_cry_wolf(self):
        # An older run with no city tags: don't flag every city.
        data = {"results": [{"name": "A"}, {"name": "B"}]}
        assert coverage.missing_cities(_req(MULTI), data) == []

    def test_street_food_markets_field_counts_as_coverage(self):
        data = {
            "results": [{"name": "Governors", "city": "Fiji"}],
            "street_food_markets": [{"name": "Lau Pa Sat", "city": "Singapore"}],
        }
        assert coverage.missing_cities(_req(MULTI), data) == []

    def test_city_as_list_and_with_country_suffix_matches(self):
        data = {
            "results": [
                {"name": "A", "city": ["Singapore", "SG"]},
                {"name": "B", "city": "Nadi, Fiji"},
            ]
        }
        # Singapore satisfied by the list form; Fiji NOT satisfied by "Nadi".
        assert coverage.missing_cities(_req(MULTI), data) == ["Fiji"]

    def test_error_payload_is_ignored(self):
        assert coverage.missing_cities(_req(MULTI), {"error": "boom"}) == []

    def test_non_dict_is_ignored(self):
        assert coverage.missing_cities(_req(MULTI), None) == []
        assert coverage.missing_cities(_req(MULTI), []) == []


class TestAttach:
    def test_attaches_only_when_missing(self):
        data = {"results": [{"name": "A", "city": "Fiji"}]}
        out = coverage.attach_missing_cities(_req(MULTI), data, section="gastronomy")
        assert out["missing_cities"] == ["Singapore"]

    def test_no_key_when_complete(self):
        data = {
            "results": [
                {"name": "A", "city": "Singapore"},
                {"name": "B", "city": "Fiji"},
            ]
        }
        out = coverage.attach_missing_cities(_req(MULTI), data, section="gastronomy")
        assert "missing_cities" not in out

    def test_no_key_for_single_city(self):
        data = {"results": [{"name": "A", "city": "Tokyo"}]}
        out = coverage.attach_missing_cities(_req(BASE), data, section="gastronomy")
        assert "missing_cities" not in out

    @pytest.mark.parametrize("bad", [None, [], {"error": "x"}])
    def test_attach_is_safe_on_bad_payloads(self, bad):
        assert coverage.attach_missing_cities(_req(MULTI), bad, section="s") is bad
