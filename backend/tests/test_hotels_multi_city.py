"""The hotels agent on a multi-city trip: it is told each city's own nights,
and every hotel that names a city of the trip gets that stop's index."""

from datetime import date
from unittest.mock import AsyncMock

import pytest

from app.agents.hotels_agent import HotelsAgent
from app.schemas.request import TravelSearchRequest


def _request(**kw):
    base = dict(
        origin="JFK",
        destination="Rome",
        departure_date=date(2027, 4, 1),
        return_date=date(2027, 4, 8),
        nationality="American",
        num_travelers=2,
    )
    base.update(kw)
    return TravelSearchRequest(**base)


def _agent(result):
    agent = HotelsAgent.__new__(HotelsAgent)
    agent.execute = AsyncMock(return_value=result)
    return agent


@pytest.mark.asyncio
async def test_multi_city_prompt_gives_each_citys_nights_and_hotels_get_their_stop():
    agent = _agent(
        {
            "results": [
                {
                    "name": "P",
                    "city": "Paris",
                    "stop_index": 5,
                    "price_per_night_usd": 150,
                    "total_price_usd": 1050,
                },
                {"name": "R", "city": "Rome", "price_per_night_usd": "89.50"},
                {"name": "X", "city": "Lyon", "total_price_usd": 700},
                {"name": "Q", "city": "Rome", "total_price_usd": 700},
            ]
        }
    )
    request = _request(destinations=["Paris", "Rome"], destination_nights=[3, None])
    out = await agent.run(request)
    prompt = agent.execute.await_args.args[0]
    assert "STAY PER CITY: Paris: 3 night(s), 2027-04-01 to 2027-04-04; " in prompt
    assert "Rome: 4 night(s), 2027-04-04 to 2027-04-08." in prompt
    assert "that city's nights" in prompt
    assert [h.get("stop_index") for h in out["results"]] == [0, 1, None, 1]
    # a placed hotel's total is its rate x its own city's nights (150 x 3,
    # 89.50 x 4), never the whole trip's 7; no rate, or no city: left alone
    assert [h.get("total_price_usd") for h in out["results"]] == [
        450.0,
        358.0,
        700,
        700,
    ]


@pytest.mark.asyncio
async def test_without_a_return_date_no_total_is_worked_out():
    agent = _agent(
        {"results": [{"name": "P", "city": "Paris", "price_per_night_usd": 150}]}
    )
    out = await agent.run(_request(destinations=["Paris", "Rome"], return_date=None))
    assert out["results"] == [
        {"name": "P", "city": "Paris", "price_per_night_usd": 150, "stop_index": 0}
    ]


@pytest.mark.asyncio
async def test_single_city_is_unchanged_and_an_error_passes_through():
    agent = _agent({"results": [{"name": "R", "city": "Rome", "stop_index": 1}]})
    out = await agent.run(_request())
    assert "STAY PER CITY" not in agent.execute.await_args.args[0]
    assert out == {"results": [{"name": "R", "city": "Rome", "stop_index": 1}]}
    failed = _agent({"error": "AI limit reached"})
    assert await failed.run(_request(destinations=["Paris", "Rome"])) == {
        "error": "AI limit reached"
    }
