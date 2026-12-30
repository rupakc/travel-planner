"""TransportAgent — Phase 3 Task 1 (AI-estimate core).

Mirrors the getting_around agent-test pattern: build the agent via __new__,
stub .execute with a canned model result, drive run(), and assert on the
post-processed dict + the prompt. Never reaches a model (conftest blocks it).
"""

from pathlib import Path

import pytest
from unittest.mock import AsyncMock

from app.agents.loader import load_agent_definition
from app.schemas.request import TravelSearchRequest

AGENTS_DIR = str(Path(__file__).resolve().parents[2] / ".agents")

BASE = {
    "origin": "London, UK",
    "destination": "Paris, France",
    "departure_date": "2027-03-01",
    "return_date": "2027-03-08",
    "nationality": "British",
}

CANNED = {
    "legs": [
        {
            "from": "London, UK",
            "to": "Paris, France",
            "options": [
                {
                    "mode": "train",
                    "summary": "Eurostar direct",
                    "duration": "2h20m",
                    "booking_url": "http://model.example/book",  # must be stripped
                    "price": {"amount": 80, "currency": "USD", "per": "person"},
                },
                {
                    "mode": "bus",
                    "summary": "FlixBus overnight",
                    "duration": "9h",
                    "booking_url": None,
                    "price": {
                        "amount": 40,
                        "currency": "USD",
                        "per": "person",
                        "basis": "estimate",
                    },
                },
            ],
        }
    ],
    "notes": "Indicative options.",
}


def _agent():
    from app.agents.transport_agent import TransportAgent

    agent = TransportAgent.__new__(TransportAgent)
    agent.execute = AsyncMock(return_value={k: v for k, v in _deep(CANNED).items()})
    return agent


def _deep(d):
    import copy

    return copy.deepcopy(d)


def test_agent_markdown_loads():
    defn = load_agent_definition(AGENTS_DIR, "transport")
    assert defn.system_prompt.strip()


@pytest.mark.anyio
async def test_run_covers_requested_ground_modes():
    agent = _agent()
    req = TravelSearchRequest(**BASE, transport_modes=["flight", "train", "bus"])
    out = await agent.run(req)
    # "flight" is dropped; ground modes preserved in first-seen order.
    assert out["modes"] == ["train", "bus"]
    assert out["source"] == "ai"


@pytest.mark.anyio
async def test_every_option_has_null_booking_url_pre_enrichment():
    agent = _agent()
    req = TravelSearchRequest(**BASE, transport_modes=["train", "bus"])
    out = await agent.run(req)
    for leg in out["legs"]:
        for opt in leg["options"]:
            assert opt["booking_url"] is None


@pytest.mark.anyio
async def test_prices_are_labelled_with_a_basis():
    agent = _agent()
    req = TravelSearchRequest(**BASE, transport_modes=["train", "bus"])
    out = await agent.run(req)
    for leg in out["legs"]:
        for opt in leg["options"]:
            assert opt["price"]["basis"] in {"estimate", "live"}


@pytest.mark.anyio
async def test_prompt_names_the_ground_modes_and_route():
    agent = _agent()
    req = TravelSearchRequest(**BASE, transport_modes=["train"])
    await agent.run(req)
    prompt = agent.execute.call_args[0][0]
    assert "train" in prompt.lower()
    assert "Paris" in prompt
