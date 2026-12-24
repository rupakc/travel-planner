"""Tests for the Trip Stress-Test agent and route."""

from datetime import date, timedelta
from unittest.mock import AsyncMock, patch

import pytest

from app.agents.stress_test_agent import StressTestAgent
from app.schemas.request import TravelSearchRequest

_DEP = date.today() + timedelta(days=30)
_RET = _DEP + timedelta(days=5)


def _request(**overrides) -> TravelSearchRequest:
    data = {
        "origin": "New York",
        "destination": "Tokyo, Japan",
        "departure_date": _DEP.isoformat(),
        "return_date": _RET.isoformat(),
        "nationality": "American",
        "budget_usd": 3000,
        "num_travelers": 2,
    }
    data.update(overrides)
    return TravelSearchRequest(**data)


def _itinerary() -> dict:
    return {
        "days": [
            {
                "day_number": 1,
                "date": _DEP.isoformat(),
                "theme": "Arrival",
                "slots": [
                    {
                        "time_of_day": "morning",
                        "activity": "Arrive at Tokyo",
                        "location": "Narita",
                        "duration_hours": 3.0,
                        "estimated_cost_usd": 30.0,
                    }
                ],
            }
        ],
        "total_estimated_cost_usd": 900.0,
    }


class TestBuildPrompt:
    def test_includes_trip_facts_and_weekdays(self):
        prompt = StressTestAgent.build_prompt(
            _request(), _itinerary(), None, None, None
        )
        assert "New York" in prompt
        assert "Tokyo" in prompt
        assert _DEP.strftime("%A") in prompt
        assert "Stated budget: $3,000 for the whole party" in prompt
        assert "Day 1" in prompt
        assert "Arrive at Tokyo" in prompt

    def test_cost_check_states_units_and_is_never_per_person_guesswork(self):
        """The agent used to get a total budget, a per-person itinerary sum
        and a fare called "per person" even when it was the party's total."""
        req = _request()
        n = req.num_travelers
        ai = {"results": [{"price_usd": 700.0, "outbound": {"airline": "X"}}]}
        live = {
            "results": [
                {"price_usd": 700.0, "live_fare": True, "outbound": {"airline": "X"}}
            ]
        }
        hotels = {"results": [{"name": "H", "price_per_night_usd": 100.0}]}
        p_ai = StressTestAgent.build_prompt(req, _itinerary(), ai, None, None, hotels)
        p_live = StressTestAgent.build_prompt(
            req, _itinerary(), live, None, None, hotels
        )
        assert f"whole party of {n}" in p_ai
        assert f"- Flight: ${700 * n:,.0f} (AI estimate)" in p_ai
        assert "- Flight: $700 (a live fare)" in p_live
        assert "per person" not in p_live.split("Cost check")[1]
        assert "Price: $" not in p_ai
        assert "- Hotel: $" in p_ai
        # without hotels the stay is an unknown part, not a free one
        p_none = StressTestAgent.build_prompt(req, _itinerary(), ai, None, None)
        assert "- Hotel: no price known" in p_none
        assert "cannot be told" in p_none

    def test_a_recheck_prompt_never_says_surely_over(self):
        req = _request()
        live = {
            "results": [
                {"price_usd": 99999.0, "live_fare": True, "outbound": {"airline": "X"}}
            ]
        }
        fresh = StressTestAgent.build_prompt(req, _itinerary(), live, None, None)
        stale = StressTestAgent.build_prompt(
            req, _itinerary(), live, None, None, fares_fresh=False
        )
        assert "Result: over the budget." in fresh
        assert "Result: over the budget." not in stale
        assert "Result: over the budget even with the cheapest options" in stale

    def test_includes_deterministic_transit_when_stops_are_located(self):
        itin = {
            "days": [
                {
                    "day_number": 1,
                    "date": _DEP.isoformat(),
                    "slots": [
                        {
                            "time_of_day": "morning",
                            "activity": "Senso-ji",
                            "lat": 35.7148,
                            "lng": 139.7967,
                        },
                        {
                            "time_of_day": "afternoon",
                            "activity": "Shibuya",
                            "lat": 35.6595,
                            "lng": 139.7005,
                        },
                    ],
                }
            ],
            "total_estimated_cost_usd": 100.0,
        }
        prompt = StressTestAgent.build_prompt(_request(), itin, None, None, None)
        assert "Straight-line transit between consecutive located stops" in prompt
        assert "Senso-ji → Shibuya" in prompt
        assert "min walk" in prompt and "km)" in prompt

    def test_no_transit_block_without_coordinates(self):
        # the default itinerary slots carry no lat/lng
        prompt = StressTestAgent.build_prompt(
            _request(), _itinerary(), None, None, None
        )
        assert "Straight-line transit between consecutive located stops" not in prompt

    def test_transit_skips_days_with_fewer_than_two_located_stops(self):
        itin = {
            "days": [
                {
                    "day_number": 1,
                    "date": _DEP.isoformat(),
                    "slots": [{"activity": "Only one", "lat": 35.7, "lng": 139.8}],
                },
            ],
            "total_estimated_cost_usd": 50.0,
        }
        assert StressTestAgent._summarize_transit(itin) == ""

    def test_includes_flight_visa_weather_context(self):
        flights = {
            "results": [
                {
                    "price_usd": 1200.0,
                    "outbound": {
                        "airline": "JAL",
                        "departure_date": _DEP.isoformat(),
                        "departure_time": "11:00",
                        "arrival_time": "23:40",
                        "stops": 0,
                    },
                }
            ]
        }
        visa = {"requirement": {"visa_type": "visa-free", "max_stay_days": 90}}
        weather = {
            "days": [
                {"date": _DEP.isoformat(), "description": "Heavy rain", "is_poor": True}
            ]
        }
        prompt = StressTestAgent.build_prompt(
            _request(), _itinerary(), flights, visa, weather
        )
        assert "23:40" in prompt
        assert "visa-free" in prompt
        assert "Heavy rain" in prompt

    def test_multi_city_destination_label(self):
        req = _request(destinations=["Paris", "Rome"])
        prompt = StressTestAgent.build_prompt(req, _itinerary(), None, None, None)
        assert "Paris → Rome" in prompt

    def test_handles_malformed_slots_and_dates(self):
        itinerary = {
            "days": [
                {"day_number": 1, "date": "not-a-date", "slots": [{}]},
                {"day_number": 2, "slots": None},
            ]
        }
        prompt = StressTestAgent.build_prompt(_request(), itinerary, {}, {}, {})
        assert "Day 1" in prompt


class TestSummarizeTimes:
    def _prompt(self, slots):
        itinerary = {
            "days": [{"day_number": 1, "date": _DEP.isoformat(), "slots": slots}]
        }
        return StressTestAgent.build_prompt(_request(), itinerary, None, None, None)

    def test_prints_estimated_times_and_travel(self):
        prompt = self._prompt(
            [
                {
                    "time_of_day": "morning",
                    "activity": "Castle",
                    "start_time": "09:00",
                    "end_time": "12:00",
                    "transit_from_prev": None,
                },
                {
                    "time_of_day": "afternoon",
                    "activity": "Tram 28",
                    "start_time": "13:30",
                    "end_time": "15:30",
                    "transit_from_prev": {"minutes": 25, "mode": "transit", "km": 4},
                },
            ]
        )
        assert "morning 09:00–12:00: Castle" in prompt
        assert "afternoon 13:30–15:30: Tram 28" in prompt
        assert "(25 min transit from previous stop)" in prompt
        assert "Castle (" not in prompt

    def test_without_times_keeps_the_old_format(self):
        prompt = self._prompt([{"time_of_day": "morning", "activity": "Castle"}])
        assert "morning: Castle" in prompt

    def test_ignores_malformed_time_fields(self):
        prompt = self._prompt(
            [
                {
                    "time_of_day": "morning",
                    "activity": "Castle",
                    "start_time": 9,
                    "end_time": None,
                    "transit_from_prev": {"minutes": "lots"},
                }
            ]
        )
        assert "morning: Castle" in prompt
        assert "min" not in prompt.split("Castle", 1)[1].split("\n", 1)[0]


class TestSummarizeTransitBool:
    def test_rejects_bool_minutes(self):
        itinerary = {
            "days": [
                {
                    "day_number": 1,
                    "slots": [
                        {
                            "time_of_day": "morning",
                            "activity": "Castle",
                            "transit_from_prev": {"minutes": True, "mode": "walk"},
                        }
                    ],
                }
            ]
        }
        prompt = StressTestAgent.build_prompt(_request(), itinerary, None, None, None)
        assert "from previous stop" not in prompt


class TestRunGuards:
    @pytest.mark.anyio
    async def test_no_itinerary_returns_error(self):
        from app.core.config import settings

        agent = StressTestAgent(settings.agents_dir)
        result = await agent.run(_request(), itinerary=None)
        assert "error" in result
        result = await agent.run(_request(), itinerary={"days": []})
        assert "error" in result


class TestStressTestRoute:
    def test_route_returns_agent_verdict(self, client):
        verdict = {
            "overall": "amber",
            "summary": "One timing risk.",
            "score": 78,
            "findings": [
                {
                    "severity": "high",
                    "category": "timing",
                    "day_number": 1,
                    "issue": "Late arrival",
                    "suggestion": "Shift Day 1 morning",
                }
            ],
        }
        with patch.object(
            StressTestAgent, "execute", new=AsyncMock(return_value=verdict)
        ):
            r = client.post(
                "/api/stress-test",
                json={
                    "origin": "New York",
                    "destination": "Tokyo",
                    "departure_date": _DEP.isoformat(),
                    "return_date": _RET.isoformat(),
                    "nationality": "American",
                    "itinerary": _itinerary(),
                },
            )
        assert r.status_code == 200
        assert r.json()["overall"] == "amber"
        assert r.json()["findings"][0]["category"] == "timing"

    def _post(self, client, verdict, **extra):
        body = {
            "origin": "New York",
            "destination": "Tokyo",
            "departure_date": _DEP.isoformat(),
            "return_date": _RET.isoformat(),
            "nationality": "American",
            "num_travelers": 2,
            "itinerary": _itinerary(),
            **extra,
        }
        with patch.object(
            StressTestAgent, "execute", new=AsyncMock(return_value=verdict)
        ):
            r = client.post("/api/stress-test", json=body)
        assert r.status_code == 200
        return r.json()

    def test_route_derives_the_score_and_checks_the_budget(self, client):
        nights = (_RET - _DEP).days
        verdict = {
            "overall": "green",
            "score": 99,
            "findings": [
                {
                    "severity": "high",
                    "category": "timing",
                    "issue": "Late arrival",
                    "origin": "engine",
                    "certainty": "clashes",
                }
            ],
        }
        flights = {"results": [{"price_usd": 900.0, "outbound": {"airline": "X"}}]}
        hotels = {"results": [{"name": "H", "price_per_night_usd": 200.0}]}
        out = self._post(
            client, verdict, budget_usd=2000, flights=flights, hotels=hotels
        )
        assert out["score"] == 100 - 20 - 8 and out["overall"] == "amber"
        agent, engine = out["findings"]
        assert agent["origin"] == "agent" and "certainty" not in agent
        assert (
            engine["id"] == "budget-over-budget-ledger" and engine["origin"] == "engine"
        )
        low = 900 * 2 + 200 * nights + 30 * 2  # fare x 2, one room, one $30 slot x 2
        assert engine["params"]["total"] == low
        assert out["budget_check"] == {
            "verdict": "may_be_over",
            "limit": 2000.0,
            "covers": "party",
            "by_estimates": True,
            "lo": low,
            "hi": low,
            "basis": "agent",
            "unknown": 0,
            "unknown_parts": [],
            "sure_lo": 0.0,
            "travellers": 2,
            "rooms": 1,
        }

    def test_route_prices_each_citys_stay_on_a_multi_city_trip(self, client):
        """5 nights over Tokyo and Kyoto split 2 + 3. A hotel is priced for
        its own city's nights: by its city's name, else by the stop the
        search wrote on it. A city with no hotel is named as the missing part."""
        flights = {"results": [{"price_usd": 900.0, "outbound": {"airline": "X"}}]}
        tokyo = {"name": "T", "city": "Tokyo", "price_per_night_usd": 200.0}
        kyoto = {
            "name": "K",
            "city": "Kioto",
            "stop_index": 1,
            "price_per_night_usd": 100,
        }
        trip = dict(budget_usd=5000, flights=flights, destinations=["Tokyo", "Kyoto"])
        out = self._post(
            client, {"findings": []}, hotels={"results": [tokyo, kyoto]}, **trip
        )
        # fare x 2 + 200 x 2 nights + 100 x 3 nights (1 room) + one $30 slot x 2
        total = 900 * 2 + 200 * 2 + 100 * 3 + 30 * 2
        check = out["budget_check"]
        assert (check["verdict"], check["lo"], check["hi"]) == ("within", total, total)
        assert check["unknown"] == 0 and check["unknown_parts"] == []
        out = self._post(client, {"findings": []}, hotels={"results": [tokyo]}, **trip)
        check = out["budget_check"]
        assert check["verdict"] == "cannot_tell" and check["lo"] == total - 300
        assert check["unknown_parts"] == [
            {"kind": "hotel", "reason": "no_hotel", "city": "Kyoto", "stop": 1}
        ]

    def test_route_without_hotels_cannot_tell(self, client):
        flights = {"results": [{"price_usd": 100.0, "outbound": {"airline": "X"}}]}
        out = self._post(client, {"findings": []}, budget_usd=5000, flights=flights)
        assert out["budget_check"]["verdict"] == "cannot_tell"
        assert out["budget_check"]["unknown"] == 1
        assert out["findings"] == [] and out["score"] == 100

    def test_recheck_never_says_a_sure_over_and_bad_verdicts_are_errors(self, client):
        live = {
            "results": [
                {"price_usd": 9000.0, "live_fare": True, "outbound": {"airline": "X"}}
            ]
        }
        hotels = {"results": [{"name": "H", "price_per_night_usd": 200.0}]}
        out = self._post(
            client, {"findings": []}, budget_usd=2000, flights=live, hotels=hotels
        )
        assert out["budget_check"]["verdict"] == "may_be_over"
        assert out["findings"][0]["certainty"] == "may_clash"
        # no findings list: an error, not a flawless 100
        out = self._post(
            client, {"score": 100, "overall": "green"}, budget_usd=2000, flights=live
        )
        assert out == {"error": "Invalid stress-test result"}

    def test_prompt_lets_the_agent_judge_when_the_checks_are_off(self, monkeypatch):
        from app.core.config import settings

        flights = {"results": [{"price_usd": 900.0, "outbound": {"airline": "X"}}]}
        hotels = {"results": [{"name": "H", "price_per_night_usd": 200.0}]}
        on = StressTestAgent.build_prompt(
            _request(), _itinerary(), flights, None, None, hotels
        )
        monkeypatch.setattr(settings, "trip_ledgers_enabled", False)
        off = StressTestAgent.build_prompt(
            _request(), _itinerary(), flights, None, None, hotels
        )
        assert "you may report it as a budget finding" in off
        assert (
            "you may report it as a budget finding" not in on or "cannot be told" in on
        )

    def test_route_without_budget_or_with_the_switch_off(self, client, monkeypatch):
        out = self._post(client, {"findings": []})
        assert "budget_check" not in out
        from app.core.config import settings

        monkeypatch.setattr(settings, "trip_ledgers_enabled", False)
        out = self._post(client, {"findings": []}, budget_usd=1)
        assert "budget_check" not in out and out["findings"] == []

    def test_route_rejects_missing_itinerary(self, client):
        r = client.post(
            "/api/stress-test",
            json={
                "origin": "New York",
                "destination": "Tokyo",
                "departure_date": _DEP.isoformat(),
                "nationality": "American",
            },
        )
        assert r.status_code == 422
