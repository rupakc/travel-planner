"""Gastronomy agent contract: prompt wiring + never-invent-data server guards.

The agent proposes eateries, markets, dishes and delivery apps; the server must
never trust AI-written ratings/reviews or links. Ratings/review counts are
forced null, map/learn-more/reservation links and delivery-app links are built
server-side, and the section's verification labels any price as an estimate.
"""

import json
from pathlib import Path
from unittest.mock import AsyncMock

import pytest

from app.agents.gastronomy_agent import GastronomyAgent
from app.agents.loader import load_agent_definition
from app.schemas.request import TravelSearchRequest
from app.services.verification import attach_verification

AGENTS_DIR = str(Path(__file__).resolve().parents[2] / ".agents")

BASE = {
    "origin": "New York, USA",
    "destination": "Tokyo, Japan",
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
    agent = GastronomyAgent.__new__(GastronomyAgent)
    agent.execute = AsyncMock(return_value=return_value)
    return agent


class TestGastronomyPrompt:
    def test_definition_loads_and_documents_contract(self):
        prompt = load_agent_definition(AGENTS_DIR, "gastronomy").system_prompt.lower()
        assert "json" in prompt
        assert "must_try" in prompt
        assert "street_food_markets" in prompt and "delivery_apps" in prompt
        assert "calorie_level" in prompt and "carbon_level" in prompt
        assert "never invent" in prompt or "fabricat" in prompt

    @pytest.mark.anyio
    async def test_run_prompt_mentions_dining(self):
        agent = _agent({"results": []})
        await agent.run(TravelSearchRequest(**BASE))
        prompt = agent.execute.call_args[0][0]
        assert "dining in Tokyo, Japan" in prompt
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
        """Regression: a lightweight model skipped intermediate stopovers when
        the coverage mandate was vague. The mandate must name a per-city
        minimum, explicitly demand the intermediate stopover(s) (not only the
        final destination), and ask for trip-order grouping — mirroring the
        activities / hotels / places agents."""
        agent = _agent({"results": []})
        await agent.run(TravelSearchRequest(**MULTI))
        prompt = agent.execute.call_args[0][0].lower()
        assert "at least 4" in prompt  # explicit per-city minimum count (≤3 cities)
        assert "stopover" in prompt  # intermediate cities, not only the last
        assert "trip order" in prompt  # journey-ordered, grouped by city

    @pytest.mark.anyio
    async def test_single_city_prompt_has_no_multi_city_mandate(self):
        """The multi-city coverage block must NOT leak into a single-city
        prompt (it is gated on multi_city_context)."""
        agent = _agent({"results": []})
        await agent.run(TravelSearchRequest(**BASE))
        prompt = agent.execute.call_args[0][0].lower()
        assert "mandatory coverage" not in prompt
        assert "stopover" not in prompt

    @pytest.mark.anyio
    async def test_multi_city_links_use_each_items_own_city(self):
        """Links for an intermediate-stopover item must point at that item's
        city, not the final destination (else a Paris eatery's learn-more link
        searches 'Rome')."""
        agent = _agent(
            {
                "results": [
                    {"name": "Le Comptoir du Relais", "city": "Paris, France"}
                ],
                "street_food_markets": [
                    {"name": "Marche des Enfants Rouges", "city": "Paris, France"}
                ],
            }
        )
        out = await agent.run(TravelSearchRequest(**MULTI))
        item = out["results"][0]
        market = out["street_food_markets"][0]
        # MULTI's final destination is Rome; the Paris items must not link to Rome.
        assert "Paris" in item["info_url"] and "Rome" not in item["info_url"]
        assert "Paris" in item["maps_url"]
        assert "Paris" in market["info_url"] and "Rome" not in market["info_url"]


class TestNeverInvent:
    @pytest.mark.anyio
    async def test_server_nulls_ai_ratings_and_builds_links(self):
        agent = _agent(
            {
                "results": [
                    {
                        "kind": "restaurant",
                        "name": "Sukiyabashi Jiro",
                        "cuisine": "Sushi",
                        "rating": 4.9,
                        "review_count": 12345,
                        "info_url": "http://made-up.example",
                        "maps_url": "http://made-up.example/map",
                        "reservation_url": "http://made-up.example/book",
                    }
                ],
                "street_food_markets": [
                    {
                        "name": "Tsukiji Outer Market",
                        "source": "ai",
                        "info_url": "http://made-up.example",
                    }
                ],
                "delivery_apps": [{"name": "Uber Eats"}, {"name": "Made Up App"}],
            }
        )
        out = await agent.run(TravelSearchRequest(**BASE))
        eatery = out["results"][0]
        assert eatery["rating"] is None and eatery["review_count"] is None
        assert eatery["source"] is None
        assert eatery["maps_url"].startswith("https://www.google.com/maps/search/")
        assert "Sukiyabashi" in eatery["maps_url"]
        assert eatery["info_url"].startswith("https://www.google.com/search?")
        assert "made-up.example" not in eatery["info_url"]
        assert eatery["reservation_url"].startswith("https://www.google.com/search?")
        # Market links built server-side too.
        mkt = out["street_food_markets"][0]
        assert mkt["source"] is None
        assert mkt["maps_url"].startswith("https://www.google.com/maps/search/")
        # Delivery apps resolved from the registry / web-search fallback.
        known, unknown = out["delivery_apps"][0], out["delivery_apps"][1]
        assert known["website_url"] == "https://www.ubereats.com"
        assert unknown["website_url"] is None
        assert unknown["info_url"].startswith("https://www.google.com/search?")

    @pytest.mark.anyio
    async def test_error_passthrough(self):
        agent = _agent({"error": "ai_limit"})
        out = await agent.run(TravelSearchRequest(**BASE))
        assert out["error"] == "ai_limit"

    @pytest.mark.anyio
    async def test_enrich_is_noop_without_serper(self, monkeypatch):
        import app.agents.gastronomy_agent as mod

        monkeypatch.setattr(mod.settings, "serper_key", "")
        agent = GastronomyAgent.__new__(GastronomyAgent)
        data = {"results": [{"name": "X"}], "_destination": "Tokyo"}
        out = await agent.enrich(data)
        assert "_destination" not in out
        assert out["results"][0]["name"] == "X"


class TestWiring:
    """Guard that the orchestrator keeps gastronomy wired into Phase 1."""

    def _source(self) -> str:
        import app.agents.orchestrator as orch

        return Path(orch.__file__).read_text(encoding="utf-8")

    def test_orchestrator_constructs_gastronomy(self):
        assert "self.gastronomy = GastronomyAgent(agents_dir)" in self._source()

    def test_gastronomy_is_a_phase1_streamed_section(self):
        src = self._source()
        assert '"gastronomy": self.gastronomy,' in src
        assert "self.gastronomy.run(request)" in src


class TestVerification:
    def test_gastronomy_section_labels_prices_as_estimates(self):
        req = TravelSearchRequest(**BASE)
        data = {
            "results": [
                {
                    "kind": "restaurant",
                    "name": "Ramen Shop",
                    "price_note": "~$10-20 per person (estimate)",
                    "info_url": "https://example.com",
                    "link_verified": True,
                    "rating": None,
                }
            ]
        }
        out = attach_verification("gastronomy", data, req)
        assert out["verification"]["level"]
        assert "estimate" in json.dumps(out["verification"]).lower()

    def test_verification_tolerates_empty(self):
        req = TravelSearchRequest(**BASE)
        out = attach_verification("gastronomy", {"results": []}, req)
        assert out["verification"]["level"]


class TestListNormalization:
    """The model may emit a list-typed field (dietary, must_try, highlights,
    specialties) as a bare string or null. The server coerces them to lists of
    strings so no client crashes rendering them (web did: `.join`/`.map`)."""

    @pytest.mark.anyio
    async def test_scalar_and_null_list_fields_become_string_lists(self):
        agent = _agent(
            {
                "results": [
                    {
                        "kind": "restaurant",
                        "name": "Street Ramen",
                        "dietary": "Vegan",  # bare string
                        "must_try": "Shoyu ramen",  # bare string
                        "highlights": None,  # null
                    }
                ],
                "street_food_markets": [
                    {"name": "Night Market", "specialties": "Takoyaki"}
                ],
                "must_try_dishes": [{"name": "Takoyaki", "dietary": "Pescatarian"}],
            }
        )
        out = await agent.run(TravelSearchRequest(**BASE))
        eatery = out["results"][0]
        assert eatery["dietary"] == ["Vegan"]
        assert eatery["must_try"] == ["Shoyu ramen"]
        assert eatery["highlights"] == []
        assert out["street_food_markets"][0]["specialties"] == ["Takoyaki"]
        assert out["must_try_dishes"][0]["dietary"] == ["Pescatarian"]

    @pytest.mark.anyio
    async def test_clean_lists_are_preserved_and_trimmed(self):
        agent = _agent(
            {
                "results": [
                    {
                        "name": "Sushi Bar",
                        "dietary": ["Pescatarian", " Gluten-free ", "", None],
                    }
                ]
            }
        )
        out = await agent.run(TravelSearchRequest(**BASE))
        assert out["results"][0]["dietary"] == ["Pescatarian", "Gluten-free"]
