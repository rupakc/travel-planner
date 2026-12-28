"""Destination grounding: the resolved country reaches every listing agent,
and the server-side guard drops results that sit in a different country than
the destination (Berlin → Pyongyang must never show South-Korea results),
without over-dropping legitimate items whose location is sparse or unknown."""

from datetime import date

import pytest

from app.schemas.request import TravelSearchRequest
from app.services import grounding


def _req(destination, origin="Berlin", destinations=None):
    return TravelSearchRequest(
        origin=origin,
        destination=destination,
        destinations=destinations,
        departure_date=date(2026, 4, 1),
        return_date=date(2026, 4, 8),
        nationality="German",
    )


# --- resolution reaches the right country ----------------------------------


@pytest.mark.usefixtures("place_data")
class TestDestinationGeo:
    def test_pyongyang_resolves_to_north_korea_not_south(self):
        geo = grounding.destination_geo(_req("Pyongyang"))
        assert geo.resolved
        assert geo.countries == frozenset({"KP"})
        assert "KR" not in geo.countries
        assert "pyongyang" in geo.city_folded

    def test_ordinary_destinations_resolve(self):
        assert grounding.destination_geo(_req("Tokyo")).countries == frozenset({"JP"})
        assert grounding.destination_geo(_req("Paris")).countries == frozenset({"FR"})
        assert grounding.destination_geo(_req("Seoul")).countries == frozenset({"KR"})

    def test_multi_city_unions_countries(self):
        geo = grounding.destination_geo(_req("Rome", destinations=["Paris", "Rome"]))
        assert geo.countries == frozenset({"FR", "IT"})

    @pytest.mark.parametrize(
        "city,cc",
        [
            ("Pyongyang", "KP"),
            ("Tehran", "IR"),
            ("Havana", "CU"),
            ("Caracas", "VE"),
            ("Damascus", "SY"),
            ("Naypyidaw", "MM"),
        ],
    )
    def test_less_common_destinations_never_collapse(self, city, cc):
        # Less-common / sanctioned destinations must resolve to their OWN
        # country, never to a better-known namesake or neighbour.
        geo = grounding.destination_geo(_req(city))
        assert geo.countries == frozenset({cc})


# --- the guard drops foreign items, keeps correct / unknown ones ------------


@pytest.mark.usefixtures("place_data")
class TestFilterSection:
    def test_drops_south_korea_hotel_for_pyongyang(self):
        data = {
            "results": [
                {"name": "Yanggakdo Hotel", "location": "Central District, Pyongyang"},
                {"name": "Lotte Hotel", "location": "Jung-gu, Seoul, South Korea"},
                {"name": "Signiel", "location": "Gangnam, Seoul"},
            ]
        }
        out = grounding.filter_section("hotels", data, _req("Pyongyang"))
        names = [h["name"] for h in out["results"]]
        assert names == ["Yanggakdo Hotel"]

    def test_keeps_item_with_unknown_location(self):
        data = {
            "results": [
                {"name": "Local guesthouse", "location": "Potonggang District"},
                {"name": "No location at all"},
            ]
        }
        out = grounding.filter_section("hotels", data, _req("Pyongyang"))
        assert len(out["results"]) == 2  # never over-drop the unknown

    def test_keeps_same_country_other_city(self):
        # A Kyoto activity on a Tokyo trip is still in Japan — keep it.
        data = {"results": [{"name": "Fushimi Inari", "location": "Fushimi, Kyoto"}]}
        out = grounding.filter_section("activities", data, _req("Tokyo", origin="NYC"))
        assert len(out["results"]) == 1

    def test_drops_by_explicit_country_field(self):
        data = {
            "results": [
                {"name": "A", "country": "South Korea"},
                {"name": "B", "country": "North Korea"},
            ]
        }
        out = grounding.filter_section("activities", data, _req("Pyongyang"))
        assert [a["name"] for a in out["results"]] == ["B"]

    def test_noop_on_error_or_empty(self):
        err = {"error": "x"}
        assert grounding.filter_section("hotels", err, _req("Pyongyang")) is err
        empty = {"results": []}
        assert grounding.filter_section("hotels", empty, _req("Pyongyang")) == {
            "results": []
        }

    def test_enclave_kept_for_surrounding_destination(self):
        # The Vatican is an enclave of Rome — a Vatican sight on a Rome trip
        # must not be dropped as "off-country".
        data = {
            "results": [
                {"name": "St Peter's Basilica", "location": "Vatican City"},
                {"name": "Colosseum", "location": "Rome"},
            ]
        }
        out = grounding.filter_section("places", data, _req("Rome", origin="NYC"))
        assert len(out["results"]) == 2

    def test_ordinary_destination_not_over_dropped(self):
        data = {
            "results": [
                {"name": "Louvre", "location": "1st arrondissement, Paris"},
                {"name": "Eiffel Tower", "location": "Champ de Mars, Paris"},
                {"name": "Versailles", "location": "Versailles"},
            ]
        }
        out = grounding.filter_section("places", data, _req("Paris"))
        assert len(out["results"]) == 3

    @pytest.mark.parametrize(
        "item,dest,origin",
        [
            # A neighbourhood that is a >=100k foreign-city namesake, as the
            # SOLE bare location token — must be kept (real over-drop cases).
            ({"name": "x", "location": "Palermo"}, "Buenos Aires", "NYC"),
            ({"name": "x", "location": "Victoria"}, "London", "NYC"),
            ({"name": "x", "location": "Memphis"}, "Cairo", "NYC"),
            ({"name": "x", "neighborhood": "Medina"}, "Istanbul", "NYC"),
            # A venue named after a far-off city must never drop the item.
            ({"name": "x", "venue": "Florence"}, "Paris", "NYC"),
            ({"name": "x", "venue": "Tokyo"}, "Paris", "NYC"),
        ],
    )
    def test_bare_namesake_in_weak_field_is_kept(self, item, dest, origin):
        data = {"results": [item]}
        out = grounding.filter_section("activities", data, _req(dest, origin=origin))
        assert len(out["results"]) == 1

    def test_city_field_namesake_still_dropped(self):
        # Under-drop preserved: an item whose own `city` field is a foreign
        # city is still dropped (kept alongside a legit item so it is not a
        # 100%-drop handled by the safety net).
        data = {
            "results": [
                {"name": "Legit", "location": "Central District, Pyongyang"},
                {"name": "SeoulCity", "city": "Seoul"},
                {"name": "SeoulExplicit", "location": "Myeongdong, Seoul, South Korea"},
            ]
        }
        out = grounding.filter_section("hotels", data, _req("Pyongyang"))
        assert [h["name"] for h in out["results"]] == ["Legit"]

    def test_last_segment_namesake_dropped(self):
        # The last segment of a multi-part location DOES still infer a city.
        data = {
            "results": [
                {"name": "Legit", "location": "Pyongyang"},
                {"name": "Foreign", "location": "Gangnam, Seoul"},
            ]
        }
        out = grounding.filter_section("hotels", data, _req("Pyongyang"))
        assert [h["name"] for h in out["results"]] == ["Legit"]

    def test_cross_border_day_trip_is_kept(self):
        # User-approved exemption: a day-trip item flagged day_trip/cross_border
        # whose location sits in a neighbouring country is KEPT, not dropped.
        data = {
            "results": [
                {"name": "Eiffel Tower", "location": "Champ de Mars, Paris"},
                {
                    "name": "Bruges Day Trip",
                    "location": "Bruges, Belgium",
                    "day_trip": True,
                    "cross_border": True,
                },
            ]
        }
        out = grounding.filter_section("activities", data, _req("Paris", origin="NYC"))
        names = {a["name"] for a in out["results"]}
        assert names == {"Eiffel Tower", "Bruges Day Trip"}

    def test_non_day_trip_foreign_item_still_dropped(self):
        # Control: the guard is intact for ordinary items — a foreign item that
        # is NOT a day trip is still dropped (kept alongside a legit item so the
        # all-drop safety net does not fire).
        data = {
            "results": [
                {"name": "Eiffel Tower", "location": "Champ de Mars, Paris"},
                {"name": "Brussels Tour", "location": "Brussels, Belgium"},
            ]
        }
        out = grounding.filter_section("activities", data, _req("Paris", origin="NYC"))
        assert [a["name"] for a in out["results"]] == ["Eiffel Tower"]

    def test_non_bool_day_trip_value_does_not_exempt_foreign_item(self):
        # Hardening: the exemption is strict (``day_trip is True``). A stray
        # non-bool value (e.g. the string "true") must NOT keep a foreign item;
        # it falls through to the normal foreign-country drop.
        data = {
            "results": [
                {"name": "Eiffel Tower", "location": "Champ de Mars, Paris"},
                {
                    "name": "Brussels Tour",
                    "location": "Brussels, Belgium",
                    "day_trip": "true",
                },
            ]
        }
        out = grounding.filter_section("activities", data, _req("Paris", origin="NYC"))
        assert [a["name"] for a in out["results"]] == ["Eiffel Tower"]

    def test_safety_net_keeps_all_when_every_item_would_drop(self):
        # A resolution misfire / over-broad rule that would wipe the whole
        # section keeps the items instead (better than an empty section).
        data = {
            "results": [
                {"name": "A", "location": "Jung-gu, Seoul, South Korea"},
                {"name": "B", "city": "Seoul"},
            ]
        }
        out = grounding.filter_section("hotels", data, _req("Pyongyang"))
        assert len(out["results"]) == 2  # all would-drop → kept by the net


# --- flights never invent a route to the wrong country ----------------------


@pytest.mark.usefixtures("place_data")
class TestFilterFlights:
    def test_drops_flight_arriving_in_south_korea(self):
        data = {
            "results": [
                {"price_usd": 900, "outbound": {"origin": "BER", "destination": "ICN"}},
                {"price_usd": 800, "outbound": {"origin": "BER", "destination": "FNJ"}},
            ]
        }
        out = grounding.filter_flights(data, _req("Pyongyang"))
        dests = [f["outbound"]["destination"] for f in out["results"]]
        assert dests == ["FNJ"]

    def test_empty_when_all_foreign(self):
        data = {"results": [{"outbound": {"origin": "BER", "destination": "GMP"}}]}
        out = grounding.filter_flights(data, _req("Pyongyang"))
        assert out["results"] == []  # honest empty, client shows "No flights found"

    def test_keeps_correct_country_flights(self):
        data = {
            "results": [
                {"outbound": {"origin": "JFK", "destination": "NRT"}},
                {"outbound": {"origin": "JFK", "destination": "HND"}},
            ]
        }
        out = grounding.filter_flights(data, _req("Tokyo", origin="NYC"))
        assert len(out["results"]) == 2


# --- the prompt now states the country --------------------------------------


@pytest.mark.usefixtures("place_data")
class TestGroundingLine:
    def test_states_country_and_forbids_substitution(self):
        line = grounding.grounding_line(_req("Pyongyang"))
        assert line is not None
        assert "North Korea" in line
        assert "Pyongyang" in line
        assert "NEVER substitute" in line

    def test_multi_city_line_pairs_each_city_with_own_country(self):
        line = grounding.grounding_line(_req("Paris", destinations=["Tokyo", "Paris"]))
        assert line is not None
        assert "Tokyo (Japan)" in line
        assert "Paris (France)" in line

    def test_flights_line_states_country(self):
        line = grounding.flights_grounding_line(_req("Pyongyang"))
        assert line is not None
        assert "North Korea" in line
        assert "empty results array" in line
