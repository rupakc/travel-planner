"""Getting Around v2 — Rental Cars + Airport↔City Center subsections.

Additive `rental_cars` and `airport_transfers` keys on the getting_around
section. No network. Covers: the agent definition and runtime prompt, URL
enrichment (model-written booking URLs are dropped; only a real search match
fills one), the static seed shape, labelled estimates, and multi-airport.
"""

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app.agents.loader import load_agent_definition
from app.agents.static_results import (
    _GETTING_AROUND_EXTRAS,
    _GETTING_AROUND_TABLE,
    get_static_getting_around,
)
from app.schemas.request import TravelSearchRequest

AGENTS_DIR = str(Path(__file__).resolve().parents[2] / ".agents")

BASE = {
    "origin": "New York, USA",
    "destination": "Paris, France",
    "departure_date": "2026-08-10",
    "return_date": "2026-08-17",
    "nationality": "American",
}


def _req(dest, dests=None):
    return SimpleNamespace(destination=dest, destinations=dests)


class TestAgentDefinition:
    def test_prompt_documents_rental_cars_and_transfers(self):
        prompt = load_agent_definition(AGENTS_DIR, "getting-around").system_prompt
        assert "`rental_cars`" in prompt
        assert "`airport_transfers`" in prompt
        # booking URLs must never be model-written for the new keys
        assert "set `booking_url` to `null` for EVERY `rental_cars` item" in prompt
        # both directions
        assert "city → airport in reverse" in prompt


class TestRuntimePrompt:
    @pytest.mark.anyio
    async def test_run_prompt_asks_for_new_keys_and_airports(self):
        from app.agents.getting_around_agent import GettingAroundAgent

        agent = GettingAroundAgent.__new__(GettingAroundAgent)
        agent.execute = AsyncMock(return_value={"options": []})
        req = TravelSearchRequest(**BASE)
        await agent.run(req)
        prompt = agent.execute.call_args[0][0]
        assert "'rental_cars'" in prompt
        assert "'airport_transfers'" in prompt
        assert "city\u2192airport in reverse" in prompt
        assert "booking_url MUST be null" in prompt
        # Paris resolves to CDG/ORY — the airport codes are handed to the model
        assert req.destination_iata
        assert req.destination_iata.split(",")[0] in prompt

    @pytest.mark.anyio
    async def test_run_strips_model_booking_urls_before_enrichment(self):
        """Even without enrichment (single /getting-around route, first paint)
        a model-written booking URL for the new keys never surfaces."""
        from app.agents.getting_around_agent import GettingAroundAgent

        agent = GettingAroundAgent.__new__(GettingAroundAgent)
        agent.execute = AsyncMock(
            return_value={
                "options": [],
                "rental_cars": {
                    "available": True,
                    "items": [
                        {"name": "Hertz", "booking_url": "https://model.example"}
                    ],
                    "notes": "",
                },
                "airport_transfers": [
                    {
                        "airport": "CDG",
                        "options": [
                            {
                                "mode": "train",
                                "name": "RER B",
                                "booking_url": "https://model.example/2",
                            }
                        ],
                        "notes": "reverse",
                    }
                ],
            }
        )
        out = await agent.run(TravelSearchRequest(**BASE))
        assert out["rental_cars"]["items"][0]["booking_url"] is None
        assert out["airport_transfers"][0]["options"][0]["booking_url"] is None


class TestEnrichment:
    def _agent(self):
        from app.agents.getting_around_agent import GettingAroundAgent

        agent = GettingAroundAgent.__new__(GettingAroundAgent)
        agent._destination = "Paris, France"
        return agent

    @pytest.mark.anyio
    async def test_model_written_booking_urls_are_dropped(self):
        agent = self._agent()
        # Never match → every booking_url must end up null, including a model URL
        agent._search_url = AsyncMock(return_value=None)
        data = {
            "options": [],
            "rental_cars": {
                "available": True,
                "items": [
                    {"name": "Hertz", "booking_url": "https://evil.example/model"},
                ],
                "notes": "Drives on the right.",
            },
            "airport_transfers": [
                {
                    "airport": "CDG",
                    "airport_name": "Paris Charles de Gaulle",
                    "options": [
                        {
                            "mode": "train",
                            "name": "RER B",
                            "booking_url": "https://evil.example/model2",
                        }
                    ],
                    "notes": "Runs in reverse too.",
                }
            ],
        }
        out = await agent._enrich_urls(data)
        assert out["rental_cars"]["items"][0]["booking_url"] is None
        assert out["airport_transfers"][0]["options"][0]["booking_url"] is None

    @pytest.mark.anyio
    async def test_real_search_match_fills_rental_url(self):
        agent = self._agent()
        agent._search_url = AsyncMock(return_value="https://www.hertz.com/")
        data = {
            "options": [],
            "rental_cars": {
                "available": True,
                "items": [{"name": "Hertz", "booking_url": None}],
                "notes": "",
            },
        }
        out = await agent._enrich_urls(data)
        assert out["rental_cars"]["items"][0]["booking_url"] == "https://www.hertz.com/"

    @pytest.mark.anyio
    async def test_enrichment_tolerates_absent_new_keys(self):
        agent = self._agent()
        agent._search_url = AsyncMock(return_value=None)
        out = await agent._enrich_urls({"options": []})
        assert "rental_cars" not in out
        assert "airport_transfers" not in out


class TestStaticSeed:
    def test_every_extras_key_is_a_valid_table_key(self):
        assert set(_GETTING_AROUND_EXTRAS) <= set(_GETTING_AROUND_TABLE)

    def test_static_shape_and_labelled_estimates(self):
        out = get_static_getting_around(_req("Tokyo, Japan"))
        rc = out["rental_cars"]
        assert set(rc) == {"available", "items", "notes"}
        assert isinstance(rc["available"], bool)
        for it in rc["items"]:
            assert {
                "name",
                "location",
                "price_info",
                "requirements",
                "booking_url",
                "tips",
            } <= set(it)
            # no model/curated booking URL leaks in static — always null
            assert it["booking_url"] is None
            # price bands are labelled estimates
            assert any(tok in it["price_info"] for tok in ("\u2248", "typical", "from"))
        transfers = out["airport_transfers"]
        assert transfers and all(e.get("airport") for e in transfers)
        for entry in transfers:
            assert {"airport", "airport_name", "options", "notes"} <= set(entry)
            assert "reverse" in entry["notes"].lower()
            for opt in entry["options"]:
                assert {
                    "mode",
                    "name",
                    "duration",
                    "price_info",
                    "frequency",
                    "hours",
                    "how_to",
                    "booking_url",
                } <= set(opt)
                assert opt["booking_url"] is None

    def test_unseeded_country_omits_new_keys(self):
        out = get_static_getting_around(_req("Lima, Peru"))
        assert "rental_cars" not in out
        assert "airport_transfers" not in out
        # existing contract intact
        assert "options" in out

    def test_multi_city_one_entry_per_airport(self):
        out = get_static_getting_around(
            _req("Paris", ["Paris, France", "Tokyo, Japan"])
        )
        codes = [e["airport"] for e in out["airport_transfers"]]
        assert codes == ["CDG", "NRT"]
        # rental_cars comes from the first match (France) and stays single
        assert out["rental_cars"]["available"] is True

    def test_impractical_rental_is_flagged_not_invented(self):
        out = get_static_getting_around(_req("Singapore"))
        assert out["rental_cars"]["available"] is False
        assert out["rental_cars"]["items"] == []
        assert out["rental_cars"]["notes"]
