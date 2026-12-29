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
        # Rental cards must ALWAYS have a "More Info" link: the model's URL is
        # dropped and replaced by a deterministic search link (never null).
        rental_url = out["rental_cars"]["items"][0]["booking_url"]
        assert rental_url and rental_url.startswith("https://www.google.com/search")
        assert "model.example" not in rental_url
        # airport_transfers keep the null-until-enriched contract (unchanged).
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
        # No clean match → a deterministic search link, NOT the model URL and
        # NOT null (every rental card keeps a working "More Info" link).
        rental_url = out["rental_cars"]["items"][0]["booking_url"]
        assert rental_url and rental_url.startswith("https://www.google.com/search")
        assert "evil.example" not in rental_url
        assert out["airport_transfers"][0]["options"][0]["booking_url"] is None

    @pytest.mark.anyio
    async def test_every_rental_item_has_a_more_info_link_without_a_match(self):
        """The core guarantee: with no search match at all, EVERY rental card
        still has a working More Info link (the reported bug)."""
        agent = self._agent()
        agent._search_url = AsyncMock(return_value=None)
        data = {
            "options": [],
            "rental_cars": {
                "available": True,
                "items": [
                    {"name": "Hertz"},
                    {"name": "Avis"},
                    {"name": "Island Car Rentals"},
                    {"name": ""},  # even a nameless card gets a link
                ],
                "notes": "",
            },
        }
        out = await agent._enrich_urls(data)
        for item in out["rental_cars"]["items"]:
            url = item["booking_url"]
            assert url and url.startswith("https://"), item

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
            # No hand-written provider URL leaks in static, but every rental
            # card still gets a deterministic search link for "More Info".
            assert it["booking_url"].startswith("https://www.google.com/search")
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

    def test_static_transfers_demonstrate_grounded_sources_and_contact(self):
        """The static path demonstrates the v2.1 sources/contact fields with
        clean URLs and no fabricated phone/email."""
        out = get_static_getting_around(_req("Tokyo, Japan"))
        opts = out["airport_transfers"][0]["options"]
        with_src = [o for o in opts if o.get("sources")]
        assert with_src, "at least one static option should demonstrate sources"
        for opt in with_src:
            for src in opt["sources"]:
                assert {"title", "url", "publisher", "as_of"} <= set(src)
                assert src["url"].startswith("http")
            contact = opt.get("contact")
            assert contact and contact.get("website", "").startswith("http")
            # grounded-only: static never fabricates phone/email
            assert contact.get("phone") is None
            assert contact.get("email") is None


class TestTypedDecode:
    """Additive v2.1 fields decode via the typed Pydantic models, and an old
    payload (no rental_cars / airport_transfers / sources / contact) still
    decodes — independent SPA/backend deploy safety."""

    def test_full_v21_payload_decodes(self):
        from app.schemas.travel import GettingAroundResponse

        resp = GettingAroundResponse.model_validate(
            {
                "options": [{"name": "Metro", "type": "metro", "scope": "intra_city"}],
                "rental_cars": {
                    "available": True,
                    "items": [
                        {
                            "name": "Hertz",
                            "location": "Airport desk",
                            "price_info": "from ≈$45/day",
                            "requirements": "IDP; age 21",
                            "booking_url": None,
                            "tips": "Book ahead.",
                        }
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
                                "duration": "≈35 min",
                                "price_info": "≈€11.80",
                                "frequency": "every 10–15 min",
                                "hours": "05:00–23:50",
                                "how_to": "Follow the signs.",
                                "booking_url": None,
                                "sources": [
                                    {
                                        "title": "RER B fares",
                                        "url": "https://www.ratp.fr/en/titres-et-tarifs",
                                        "publisher": "RATP",
                                        "as_of": "2026",
                                    }
                                ],
                                "contact": {
                                    "website": "https://www.ratp.fr/en",
                                    "phone": None,
                                    "email": None,
                                },
                            }
                        ],
                        "notes": "Runs in reverse.",
                    }
                ],
            }
        )
        assert resp.rental_cars.items[0].name == "Hertz"
        opt = resp.airport_transfers[0].options[0]
        assert opt.sources[0].publisher == "RATP"
        assert opt.sources[0].as_of == "2026"
        assert opt.contact.website == "https://www.ratp.fr/en"
        assert opt.contact.phone is None

    def test_old_payload_without_new_keys_decodes(self):
        from app.schemas.travel import GettingAroundResponse

        resp = GettingAroundResponse.model_validate(
            {"options": [{"name": "Metro", "type": "metro", "scope": "intra_city"}]}
        )
        assert resp.rental_cars is None
        assert resp.airport_transfers == []

    def test_transfer_option_tolerates_absent_sources_and_contact(self):
        from app.schemas.travel import TransferOption

        opt = TransferOption.model_validate(
            {"mode": "bus", "name": "Shuttle", "booking_url": None}
        )
        assert opt.sources == []
        assert opt.contact is None


class TestProvenanceVerification:
    """sources[].url + contact.website are kept only when clean (same bar as
    booking_url); phone/email survive only when a source survives. Pure (no
    network), so it holds on the single /getting-around route and first paint."""

    def _agent(self):
        from app.agents.getting_around_agent import GettingAroundAgent

        agent = GettingAroundAgent.__new__(GettingAroundAgent)
        agent._destination = "Paris, France"
        return agent

    def _data(self, option):
        return {
            "options": [],
            "airport_transfers": [
                {
                    "airport": "CDG",
                    "airport_name": "Paris Charles de Gaulle",
                    "options": [option],
                    "notes": "Runs in reverse.",
                }
            ],
        }

    def test_unclean_source_urls_are_dropped(self):
        data = self._data(
            {
                "mode": "train",
                "name": "RER B",
                "booking_url": None,
                "sources": [
                    {
                        "title": "Good",
                        "url": "https://www.ratp.fr/en",
                        "publisher": "RATP",
                        "as_of": "2026",
                    },
                    {
                        "title": "Social",
                        "url": "https://facebook.com/ratp",
                        "publisher": "FB",
                        "as_of": "2026",
                    },
                    {"title": "No url", "url": "", "publisher": "x", "as_of": "2026"},
                ],
                "contact": {
                    "website": "https://www.ratp.fr/en",
                    "phone": None,
                    "email": None,
                },
            }
        )
        self._agent()._verify_transfer_provenance(data)
        srcs = data["airport_transfers"][0]["options"][0]["sources"]
        assert [s["url"] for s in srcs] == ["https://www.ratp.fr/en"]

    def test_unclean_contact_website_is_nulled(self):
        data = self._data(
            {
                "mode": "taxi",
                "name": "City Taxi",
                "booking_url": None,
                "sources": [
                    {
                        "title": "T",
                        "url": "https://taxi.example/fares",
                        "publisher": "City",
                        "as_of": "2026",
                    }
                ],
                "contact": {
                    "website": "https://facebook.com/citytaxi",
                    "phone": None,
                    "email": None,
                },
            }
        )
        self._agent()._verify_transfer_provenance(data)
        assert data["airport_transfers"][0]["options"][0]["contact"]["website"] is None

    def test_ungrounded_phone_email_dropped_when_no_source_survives(self):
        data = self._data(
            {
                "mode": "shuttle",
                "name": "Airport Shuttle",
                "booking_url": None,
                "sources": [
                    {
                        "title": "bad",
                        "url": "https://pinterest.com/x",
                        "publisher": "p",
                        "as_of": "2026",
                    }
                ],
                "contact": {
                    "website": "https://pinterest.com/x",
                    "phone": "+33 1 23 45 67 89",
                    "email": "info@example.com",
                },
            }
        )
        self._agent()._verify_transfer_provenance(data)
        opt = data["airport_transfers"][0]["options"][0]
        assert opt["sources"] == []
        assert opt["contact"]["website"] is None
        assert opt["contact"]["phone"] is None
        assert opt["contact"]["email"] is None

    def test_phone_email_survive_only_when_traceable_to_a_source(self):
        """A contact value survives only when it is actually present in a
        surviving source (here, captured in the source title) — true grounding,
        not mere co-presence of an unrelated clean source."""
        data = self._data(
            {
                "mode": "shuttle",
                "name": "Airport Shuttle",
                "booking_url": None,
                "sources": [
                    {
                        "title": "Airport Shuttle — call +33 1 23 45 67 89, info@shuttle.example",
                        "url": "https://www.shuttle.example/contact",
                        "publisher": "Shuttle",
                        "as_of": "2026",
                    }
                ],
                "contact": {
                    "website": "https://www.shuttle.example",
                    "phone": "+33 1 23 45 67 89",
                    "email": "info@shuttle.example",
                },
            }
        )
        self._agent()._verify_transfer_provenance(data)
        contact = data["airport_transfers"][0]["options"][0]["contact"]
        assert contact["phone"] == "+33 1 23 45 67 89"
        assert contact["email"] == "info@shuttle.example"
        assert contact["website"] == "https://www.shuttle.example"

    def test_fabricated_phone_email_dropped_with_an_unrelated_clean_source(self):
        """never-invent-data: a phone/email that does NOT appear in any surviving
        source (nor the website) is dropped even though a clean source exists.
        The verified website still survives."""
        data = self._data(
            {
                "mode": "shuttle",
                "name": "Airport Shuttle",
                "booking_url": None,
                "sources": [
                    {
                        "title": "Schedule",
                        "url": "https://www.shuttle.example/contact",
                        "publisher": "Shuttle",
                        "as_of": "2026",
                    }
                ],
                "contact": {
                    "website": "https://www.shuttle.example",
                    "phone": "+33 1 23 45 67 89",
                    "email": "info@shuttle.example",
                },
            }
        )
        self._agent()._verify_transfer_provenance(data)
        contact = data["airport_transfers"][0]["options"][0]["contact"]
        assert contact["phone"] is None
        assert contact["email"] is None
        assert contact["website"] == "https://www.shuttle.example"

    @pytest.mark.anyio
    async def test_run_verifies_provenance_without_network(self):
        """The single-route path (run, no enrichment) already drops unverified
        provenance and ungrounded contacts."""
        from app.agents.getting_around_agent import GettingAroundAgent

        agent = GettingAroundAgent.__new__(GettingAroundAgent)
        agent.execute = AsyncMock(
            return_value={
                "options": [],
                "airport_transfers": [
                    {
                        "airport": "CDG",
                        "options": [
                            {
                                "mode": "train",
                                "name": "RER B",
                                "booking_url": "https://model.example",
                                "sources": [
                                    {
                                        "title": "junk",
                                        "url": "https://youtube.com/watch",
                                        "publisher": "y",
                                        "as_of": "2026",
                                    }
                                ],
                                "contact": {
                                    "website": "https://youtube.com/watch",
                                    "phone": "+33 100000000",
                                    "email": "x@example.com",
                                },
                            }
                        ],
                        "notes": "reverse",
                    }
                ],
            }
        )
        out = await agent.run(TravelSearchRequest(**BASE))
        opt = out["airport_transfers"][0]["options"][0]
        assert opt["booking_url"] is None
        assert opt["sources"] == []
        assert opt["contact"]["website"] is None
        assert opt["contact"]["phone"] is None
        assert opt["contact"]["email"] is None

    @pytest.mark.anyio
    async def test_enrichment_keeps_clean_provenance(self):
        agent = self._agent()
        agent._search_url = AsyncMock(return_value=None)
        data = self._data(
            {
                "mode": "train",
                "name": "RER B",
                "booking_url": None,
                "sources": [
                    {
                        "title": "RATP",
                        "url": "https://www.ratp.fr/en",
                        "publisher": "RATP",
                        "as_of": "2026",
                    }
                ],
                "contact": {
                    "website": "https://www.ratp.fr/en",
                    "phone": None,
                    "email": None,
                },
            }
        )
        out = await agent._enrich_urls(data)
        opt = out["airport_transfers"][0]["options"][0]
        assert [s["url"] for s in opt["sources"]] == ["https://www.ratp.fr/en"]
        assert opt["contact"]["website"] == "https://www.ratp.fr/en"
