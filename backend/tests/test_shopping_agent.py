"""Shopping agent contract: prompt wiring + never-invent-data server guards.

The agent proposes shopping spots and things to buy; the server must never
trust AI-written ratings/reviews or links. Ratings/review counts are forced
null, spot map/learn-more links are built server-side, and the section's
verification labels any price as an estimate.
"""

import json
from pathlib import Path
from unittest.mock import AsyncMock

import pytest

from app.agents.loader import load_agent_definition
from app.agents.shopping_agent import ShoppingAgent
from app.schemas.request import TravelSearchRequest
from app.services.verification import attach_verification

AGENTS_DIR = str(Path(__file__).resolve().parents[2] / ".agents")

BASE = {
    "origin": "New York, USA",
    "destination": "Vienna, Austria",
    "departure_date": "2026-08-10",
    "return_date": "2026-08-17",
    "nationality": "American",
}
MULTI = {
    **BASE,
    "destination": "Paris, France",
    "destinations": ["Paris, France", "Rome, Italy"],
    "destination_nights": [3, 4],
}


def _agent(return_value):
    agent = ShoppingAgent.__new__(ShoppingAgent)
    agent.execute = AsyncMock(return_value=return_value)
    return agent


class TestShoppingPrompt:
    def test_definition_loads_and_documents_contract(self):
        prompt = load_agent_definition(AGENTS_DIR, "shopping").system_prompt.lower()
        assert "json" in prompt
        assert "spot" in prompt and "item" in prompt
        assert "local_impact" in prompt
        assert "never invent" in prompt or "fabricat" in prompt

    @pytest.mark.anyio
    async def test_run_prompt_mentions_shopping(self):
        agent = _agent({"results": []})
        await agent.run(TravelSearchRequest(**BASE))
        prompt = agent.execute.call_args[0][0]
        assert "shopping in Vienna, Austria" in prompt
        assert "JSON only" in prompt

    @pytest.mark.anyio
    async def test_multi_city_prompt_covers_each_city(self):
        agent = _agent({"results": []})
        await agent.run(TravelSearchRequest(**MULTI))
        prompt = agent.execute.call_args[0][0]
        assert "MANDATORY COVERAGE" in prompt
        assert "Paris, France" in prompt and "Rome, Italy" in prompt

    @pytest.mark.anyio
    async def test_multi_city_mandate_is_strong_per_city(self):
        """Regression (sibling of the gastronomy stopover bug): the coverage
        mandate must name a per-city minimum, explicitly demand the
        intermediate stopover(s), and ask for trip-order grouping."""
        agent = _agent({"results": []})
        await agent.run(TravelSearchRequest(**MULTI))
        prompt = agent.execute.call_args[0][0].lower()
        assert "at least 3" in prompt
        assert "stopover" in prompt
        assert "trip order" in prompt

    @pytest.mark.anyio
    async def test_single_city_prompt_has_no_multi_city_mandate(self):
        agent = _agent({"results": []})
        await agent.run(TravelSearchRequest(**BASE))
        prompt = agent.execute.call_args[0][0].lower()
        assert "mandatory coverage" not in prompt
        assert "stopover" not in prompt

    @pytest.mark.anyio
    async def test_multi_city_links_use_each_items_own_city(self):
        """An intermediate-stopover spot must link to its own city, not the
        final destination."""
        agent = _agent(
            {
                "results": [
                    {
                        "name": "Marche aux Puces",
                        "kind": "spot",
                        "city": "Paris, France",
                    }
                ]
            }
        )
        out = await agent.run(TravelSearchRequest(**MULTI))
        item = out["results"][0]
        assert "Paris" in item["info_url"] and "Rome" not in item["info_url"]
        assert "Paris" in item["maps_url"]


class TestNeverInvent:
    @pytest.mark.anyio
    async def test_server_nulls_ai_ratings_and_builds_links(self):
        agent = _agent(
            {
                "results": [
                    {
                        "kind": "spot",
                        "name": "Naschmarkt",
                        "category": "Market",
                        "rating": 4.9,
                        "review_count": 12345,
                        "info_url": "http://made-up.example",
                        "maps_url": "http://made-up.example/map",
                    },
                    {
                        "kind": "item",
                        "name": "Mozartkugel",
                        "category": "Food & drink",
                        "rating": 5.0,
                        "review_count": 999,
                    },
                ]
            }
        )
        out = await agent.run(TravelSearchRequest(**BASE))
        spot, item = out["results"][0], out["results"][1]
        # AI-written ratings/reviews are never trusted.
        assert spot["rating"] is None and spot["review_count"] is None
        assert item["rating"] is None and item["review_count"] is None
        # A spot gets a real Google Maps *search* and a learn-more search URL,
        # both built server-side (the model's links are discarded).
        assert spot["maps_url"].startswith("https://www.google.com/maps/search/")
        assert "Naschmarkt" in spot["maps_url"]
        assert spot["info_url"].startswith("https://www.google.com/search?")
        assert "made-up.example" not in spot["info_url"]
        # An item is a thing, not a place: no map/learn-more link is invented.
        assert item["maps_url"] is None and item["info_url"] is None

    @pytest.mark.anyio
    async def test_error_passthrough(self):
        agent = _agent({"error": "ai_limit"})
        out = await agent.run(TravelSearchRequest(**BASE))
        assert out["error"] == "ai_limit"

    @pytest.mark.anyio
    async def test_enrich_is_noop_without_serper(self, monkeypatch):
        import app.agents.shopping_agent as mod

        monkeypatch.setattr(mod.settings, "serper_key", "")
        agent = ShoppingAgent.__new__(ShoppingAgent)
        data = {"results": [{"kind": "spot", "name": "X"}], "_destination": "Vienna"}
        out = await agent.enrich(data)
        assert "_destination" not in out  # always popped
        assert out["results"][0]["name"] == "X"


class TestWiring:
    """Guard that the orchestrator keeps the shopping agent wired into Phase 1."""

    def _source(self) -> str:
        import app.agents.orchestrator as orch

        return Path(orch.__file__).read_text(encoding="utf-8")

    def test_orchestrator_constructs_shopping(self):
        assert "self.shopping = ShoppingAgent(agents_dir)" in self._source()

    def test_shopping_is_a_phase1_streamed_section(self):
        src = self._source()
        assert '"shopping": self.shopping,' in src  # streaming phase1_agents
        assert "self.shopping.run(request)" in src  # sync gather


class TestVerification:
    def test_shopping_section_labels_prices_as_estimates(self):
        req = TravelSearchRequest(**BASE)
        data = {
            "results": [
                {
                    "kind": "spot",
                    "name": "Naschmarkt",
                    "price_note": "~$5-20 per item (estimate)",
                    "info_url": "https://example.com",
                    "link_verified": True,
                    "rating": None,
                }
            ]
        }
        out = attach_verification("shopping", data, req)
        assert out["verification"]["level"]
        assert "estimate" in json.dumps(out["verification"]).lower()

    def test_verification_tolerates_empty(self):
        req = TravelSearchRequest(**BASE)
        out = attach_verification("shopping", {"results": []}, req)
        assert out["verification"]["level"]
