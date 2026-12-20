"""Weather travel-advice merge (#10) and packing baggage carriers (#7)."""

from unittest.mock import AsyncMock

import pytest

from app.agents.packing_list_agent import PackingListAgent
from app.agents.weather_agent import WeatherAgent
from app.schemas.request import TravelSearchRequest

BASE = {
    "origin": "New York, USA",
    "destination": "Paris, France",
    "departure_date": "2026-09-01",
    "return_date": "2026-09-10",
    "nationality": "American",
}
MULTI = {**BASE, "destinations": ["Paris, France", "Rome, Italy"]}


def _req(**over):
    return TravelSearchRequest(**{**BASE, **over})


class TestPackingCarriers:
    def test_extracts_and_dedupes_airlines_single_trip(self):
        flights = {
            "results": [
                {"outbound": {"airline": "ANA"}, "return": {"airline": "ANA"}},
                {"airline": "JAL"},
                {"outbound": {"airline": "ANA"}},
            ]
        }
        assert PackingListAgent._carriers(flights) == ["ANA", "JAL"]

    def test_extracts_airlines_across_multi_city_legs(self):
        flights = {
            "legs": [
                {"results": [{"outbound": {"airline": "Iberia"}}]},
                {"results": [{"airline": "Vueling"}]},
            ]
        }
        assert PackingListAgent._carriers(flights) == ["Iberia", "Vueling"]

    def test_none_or_errored_flights_give_no_airlines(self):
        assert PackingListAgent._carriers(None) == []
        assert PackingListAgent._carriers({"error": "x"}) == []
        assert PackingListAgent._carriers({"results": [{"price_usd": 1}]}) == []


class TestWeatherAdviceMerge:
    @pytest.mark.anyio
    async def test_single_city_advice_merged(self):
        agent = WeatherAgent.__new__(WeatherAgent)
        agent.definition = object()  # enables the advice path
        agent._run_single = AsyncMock(
            return_value={"days": [{"date": "2026-09-01"}], "source": "open-meteo"}
        )
        agent.execute = AsyncMock(
            return_value={
                "advice": {
                    "seasonal": "Mild",
                    "adjacent": "Cooler",
                    "best_time": "Spring",
                }
            }
        )
        result = await agent.run(_req())
        assert result["source"] == "open-meteo"
        assert result["advice"] == {
            "seasonal": "Mild",
            "adjacent": "Cooler",
            "best_time": "Spring",
        }

    @pytest.mark.anyio
    async def test_multi_city_advice_by_city_merged(self):
        agent = WeatherAgent.__new__(WeatherAgent)
        agent.definition = object()
        agent._run_multi_city = AsyncMock(
            return_value={"days": [], "cities": ["Paris, France", "Rome, Italy"]}
        )
        by_city = {
            "Paris, France": {"seasonal": "a", "adjacent": "b", "best_time": "c"},
            "Rome, Italy": {"seasonal": "d", "adjacent": "e", "best_time": "f"},
        }
        agent.execute = AsyncMock(return_value={"advice_by_city": by_city})
        result = await agent.run(_req(**MULTI))
        assert result["advice_by_city"] == by_city

    @pytest.mark.anyio
    async def test_advice_error_is_omitted(self):
        agent = WeatherAgent.__new__(WeatherAgent)
        agent.definition = object()
        agent._run_single = AsyncMock(
            return_value={"days": [], "source": "llm-estimate"}
        )
        agent.execute = AsyncMock(return_value={"error": "boom"})
        result = await agent.run(_req())
        assert "advice" not in result

    @pytest.mark.anyio
    async def test_no_definition_skips_advice(self):
        # Unit-built agent (no definition) must not attempt a model call.
        agent = WeatherAgent.__new__(WeatherAgent)
        agent._run_single = AsyncMock(return_value={"days": [], "source": "open-meteo"})
        result = await agent.run(_req())
        assert "advice" not in result
