"""Insurance agent contract: prompt wiring + never-invent-data server guards.

The agent proposes ranked, personalized travel-insurance plans; the server must
never trust AI-written ratings/reviews or links. Ratings/review counts are
forced null, booking URLs are always null from the model and are resolved only
by background URL enrichment, ungrounded sources/contacts are dropped, plans are
ranked best-match-first by relevance, and the section's verification labels any
price as an estimate.
"""

import json
from pathlib import Path
from unittest.mock import AsyncMock

import pytest

from app.agents.insurance_agent import InsuranceAgent
from app.agents.loader import load_agent_definition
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
    agent = InsuranceAgent.__new__(InsuranceAgent)
    agent.execute = AsyncMock(return_value=return_value)
    return agent


class TestInsurancePrompt:
    def test_definition_loads_and_documents_contract(self):
        prompt = load_agent_definition(AGENTS_DIR, "insurance").system_prompt.lower()
        assert "json" in prompt
        # kind token + domain words the item schema documents
        assert "plan" in prompt and "insurance" in prompt
        assert "coverage" in prompt and "deductible" in prompt
        assert "relevance_score" in prompt
        assert "never invent" in prompt or "fabricat" in prompt

    @pytest.mark.anyio
    async def test_run_prompt_mentions_insurance_and_destination(self):
        agent = _agent({"results": []})
        await agent.run(TravelSearchRequest(**BASE))
        prompt = agent.execute.call_args[0][0]
        assert "insurance" in prompt
        assert "Vienna, Austria" in prompt
        assert "JSON only" in prompt

    @pytest.mark.anyio
    async def test_multi_city_prompt_covers_each_city(self):
        agent = _agent({"results": []})
        await agent.run(TravelSearchRequest(**MULTI))
        prompt = agent.execute.call_args[0][0]
        assert "MANDATORY COVERAGE" in prompt
        assert "Paris, France" in prompt and "Rome, Italy" in prompt


class TestNeverInvent:
    @pytest.mark.anyio
    async def test_server_nulls_ai_ratings_and_model_booking_urls(self):
        agent = _agent(
            {
                "results": [
                    {
                        "name": "Explorer Plan",
                        "provider": "World Nomads",
                        "relevance_score": 0.9,
                        "rating": 4.8,
                        "review_count": 54321,
                        "booking_url": "http://made-up.example/buy",
                        "info_url": "https://made-up.example/plan",
                    }
                ]
            }
        )
        out = await agent.run(TravelSearchRequest(**BASE))
        plan = out["results"][0]
        # AI-written ratings/reviews are never trusted.
        assert plan["rating"] is None and plan["review_count"] is None
        # The model never supplies a booking or info URL (both filled only by
        # verified enrichment — never a model-written link).
        assert plan["booking_url"] is None
        assert plan["info_url"] is None

    @pytest.mark.anyio
    async def test_error_passthrough(self):
        agent = _agent({"error": "ai_limit"})
        out = await agent.run(TravelSearchRequest(**BASE))
        assert out["error"] == "ai_limit"

    @pytest.mark.anyio
    async def test_enrich_noop_is_safe_without_a_match(self):
        """Enrichment with no search match leaves the section intact and never
        keeps a model-written booking URL."""
        agent = InsuranceAgent.__new__(InsuranceAgent)
        agent._destination = "Vienna, Austria"
        agent._search_url = AsyncMock(return_value=None)
        data = {
            "results": [
                {
                    "name": "P",
                    "provider": "Prov",
                    "booking_url": "https://model.example",
                }
            ]
        }
        out = await agent.enrich(data)
        assert out["results"][0]["name"] == "P"
        assert out["results"][0]["booking_url"] is None


class TestRanking:
    @pytest.mark.anyio
    async def test_plans_sorted_best_match_first(self):
        agent = _agent(
            {
                "results": [
                    {"name": "B", "provider": "P2", "relevance_score": 0.4},
                    {"name": "A", "provider": "P1", "relevance_score": 0.95},
                    {"name": "C", "provider": "P3", "relevance_score": 0.7},
                    {"name": "D", "provider": "P4"},  # unscored sorts last
                ]
            }
        )
        out = await agent.run(TravelSearchRequest(**BASE))
        assert [p["name"] for p in out["results"]] == ["A", "C", "B", "D"]


class TestEnrichment:
    def _agent(self):
        agent = InsuranceAgent.__new__(InsuranceAgent)
        agent._destination = "Vienna, Austria"
        return agent

    @pytest.mark.anyio
    async def test_model_written_booking_urls_are_dropped(self):
        agent = self._agent()
        agent._search_url = AsyncMock(return_value=None)  # never match
        data = {
            "results": [
                {
                    "name": "Explorer Plan",
                    "provider": "World Nomads",
                    "booking_url": "https://evil.example/model",
                }
            ]
        }
        out = await agent._enrich_urls(data)
        assert out["results"][0]["booking_url"] is None

    @pytest.mark.anyio
    async def test_real_search_match_fills_booking_url(self):
        agent = self._agent()
        agent._search_url = AsyncMock(return_value="https://www.worldnomads.com/")
        data = {
            "results": [
                {
                    "name": "Explorer Plan",
                    "provider": "World Nomads",
                    "booking_url": None,
                }
            ]
        }
        out = await agent._enrich_urls(data)
        assert out["results"][0]["booking_url"] == "https://www.worldnomads.com/"

    @pytest.mark.anyio
    async def test_enrichment_tolerates_absent_results(self):
        agent = self._agent()
        agent._search_url = AsyncMock(return_value=None)
        out = await agent._enrich_urls({})
        assert out == {}


class TestProvenance:
    """sources[].url + contact.website are kept only when clean (same bar as
    booking_url); phone/email survive only when traceable to a surviving source.
    Pure (no network), so it holds on the single /insurance route and first paint."""

    def _data(self, plan):
        return {"results": [plan]}

    def test_unclean_source_urls_are_dropped(self):
        data = self._data(
            {
                "name": "Explorer Plan",
                "provider": "World Nomads",
                "sources": [
                    {
                        "title": "Good",
                        "url": "https://www.worldnomads.com/cover",
                        "publisher": "World Nomads",
                        "as_of": "2026",
                    },
                    {
                        "title": "Social",
                        "url": "https://facebook.com/worldnomads",
                        "publisher": "FB",
                        "as_of": "2026",
                    },
                    {"title": "No url", "url": "", "publisher": "x", "as_of": "2026"},
                ],
                "contact": {
                    "website": "https://www.worldnomads.com",
                    "phone": None,
                    "email": None,
                },
            }
        )
        InsuranceAgent._verify_provenance(data)
        srcs = data["results"][0]["sources"]
        assert [s["url"] for s in srcs] == ["https://www.worldnomads.com/cover"]

    def test_unclean_contact_website_is_nulled(self):
        data = self._data(
            {
                "name": "Standard",
                "provider": "Acme",
                "sources": [],
                "contact": {
                    "website": "https://facebook.com/acme",
                    "phone": None,
                    "email": None,
                },
            }
        )
        InsuranceAgent._verify_provenance(data)
        assert data["results"][0]["contact"]["website"] is None

    def test_ungrounded_phone_email_dropped(self):
        data = self._data(
            {
                "name": "Standard",
                "provider": "Acme",
                "sources": [
                    {
                        "title": "Schedule",
                        "url": "https://www.acme.example/cover",
                        "publisher": "Acme",
                        "as_of": "2026",
                    }
                ],
                "contact": {
                    "website": "https://www.acme.example",
                    "phone": "+1 800 555 0000",
                    "email": "help@acme.example",
                },
            }
        )
        InsuranceAgent._verify_provenance(data)
        contact = data["results"][0]["contact"]
        # phone/email are NOT in any surviving source nor the website → dropped
        assert contact["phone"] is None
        assert contact["email"] is None
        # the clean website survives
        assert contact["website"] == "https://www.acme.example"

    def test_phone_email_survive_only_when_traceable(self):
        data = self._data(
            {
                "name": "Standard",
                "provider": "Acme",
                "sources": [
                    {
                        "title": "Acme — call +1 800 555 0000, help@acme.example",
                        "url": "https://www.acme.example/contact",
                        "publisher": "Acme",
                        "as_of": "2026",
                    }
                ],
                "contact": {
                    "website": "https://www.acme.example",
                    "phone": "+1 800 555 0000",
                    "email": "help@acme.example",
                },
            }
        )
        InsuranceAgent._verify_provenance(data)
        contact = data["results"][0]["contact"]
        assert contact["phone"] == "+1 800 555 0000"
        assert contact["email"] == "help@acme.example"


class TestWiring:
    """Guard that the orchestrator keeps the insurance agent wired into Phase 1."""

    def _source(self) -> str:
        import app.agents.orchestrator as orch

        return Path(orch.__file__).read_text(encoding="utf-8")

    def test_orchestrator_constructs_insurance(self):
        assert "self.insurance = InsuranceAgent(agents_dir)" in self._source()

    def test_insurance_is_a_phase1_streamed_section(self):
        src = self._source()
        assert '"insurance": self.insurance,' in src  # streaming phase1_agents
        assert "self.insurance.run(request)" in src  # sync gather


class TestVerification:
    def test_insurance_section_labels_prices_as_estimates(self):
        req = TravelSearchRequest(**BASE)
        data = {
            "results": [
                {
                    "name": "Explorer Plan",
                    "provider": "World Nomads",
                    "price_info": "≈ $45 for the trip (estimate, whole trip)",
                    "info_url": "https://example.com",
                    "link_verified": True,
                    "rating": None,
                }
            ]
        }
        out = attach_verification("insurance", data, req)
        assert out["verification"]["level"]
        assert "estimate" in json.dumps(out["verification"]).lower()

    def test_verification_tolerates_empty(self):
        req = TravelSearchRequest(**BASE)
        out = attach_verification("insurance", {"results": []}, req)
        assert out["verification"]["level"]
