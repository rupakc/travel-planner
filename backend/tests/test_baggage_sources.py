"""Curated baggage sources + constitution-safe packing enrichment (#7 sources).

The packing agent must never ship a model-invented URL: the backend strips any
link the model emitted in `baggage` and attaches only curated, verified
official baggage-policy sources.
"""

import re
from unittest.mock import AsyncMock

import pytest

from app.agents.packing_list_agent import PackingListAgent
from app.schemas.request import TravelSearchRequest
from app.services import baggage_sources as bs

BASE = {
    "origin": "New York, USA",
    "destination": "Tokyo, Japan",
    "departure_date": "2026-09-01",
    "return_date": "2026-09-10",
    "nationality": "American",
}

_URL_RE = re.compile(r"^https://[^\s]+$")


def _req(**over):
    return TravelSearchRequest(**{**BASE, **over})


# ── Curated map is well-formed ────────────────────────────────────────────
class TestCuratedMapWellFormed:
    def test_every_airline_url_is_https_and_well_formed(self):
        for _display, url, _aliases in bs._RAW_AIRLINES:
            assert _URL_RE.match(url), url
            assert " " not in url
            assert url == url.strip()

    def test_every_authority_url_is_https_and_well_formed(self):
        assert bs._AUTHORITY_SOURCES  # at least one
        for src in bs._AUTHORITY_SOURCES:
            assert set(src) == {"label", "url", "kind"}
            assert src["kind"] == "authority"
            assert _URL_RE.match(src["url"]), src["url"]
            assert src["label"]

    def test_iata_and_tsa_authority_sources_present(self):
        urls = {s["url"] for s in bs._AUTHORITY_SOURCES}
        assert "https://www.iata.org/en/youandiata/travelers/baggage/" in urls
        assert "https://www.tsa.gov/travel/security-screening/whatcanibring" in urls

    def test_airline_urls_are_unique(self):
        urls = [u for _d, u, _a in bs._RAW_AIRLINES]
        assert len(urls) == len(set(urls))

    def test_map_covers_a_broad_set_of_carriers(self):
        assert len(bs._RAW_AIRLINES) >= 25


# ── Matching ──────────────────────────────────────────────────────────────
class TestMatching:
    @pytest.mark.parametrize(
        "name,expected_url",
        [
            ("United Airlines", "https://www.united.com"),
            ("United", "https://www.united.com"),
            ("UNITED AIRLINES INC.", "https://www.united.com"),
            ("ANA", "https://www.ana.co.jp"),
            ("All Nippon Airways", "https://www.ana.co.jp"),
            ("JAL", "https://www.jal.com"),
            ("Japan Airlines", "https://www.jal.com"),
            ("British Airways", "https://www.britishairways.com"),
            ("Ryanair", "https://www.ryanair.com"),
            ("easyJet", "https://www.easyjet.com"),
            ("Emirates", "https://www.emirates.com"),
            ("Singapore Airlines", "https://www.singaporeair.com"),
            ("KLM", "https://www.klm.com"),
        ],
    )
    def test_known_carriers_match(self, name, expected_url):
        entry = bs.match_airline(name)
        assert entry is not None
        assert entry["url"] == expected_url

    def test_unknown_carrier_does_not_match(self):
        assert bs.match_airline("Totally Made Up Air") is None
        assert bs.match_airline("") is None
        assert bs.match_airline("   ") is None

    def test_short_alias_does_not_match_inside_unrelated_word(self):
        # "ana" is an ANA alias but must not match "Lufthansa" (single token).
        assert bs.match_airline("Lufthansa") is not None  # matches Lufthansa
        assert bs.match_airline("Lufthansa")["url"] == "https://www.lufthansa.com"
        # A name containing the letters but not the token must not match ANA.
        assert bs.match_airline("Montana Air Charter") is None


# ── baggage_sources() assembly ─────────────────────────────────────────────
class TestBaggageSources:
    def test_matching_airlines_plus_authority(self):
        sources = bs.baggage_sources(["ANA", "Japan Airlines"])
        airline = [s for s in sources if s["kind"] == "airline"]
        authority = [s for s in sources if s["kind"] == "authority"]
        assert {s["url"] for s in airline} == {
            "https://www.ana.co.jp",
            "https://www.jal.com",
        }
        assert all(s["label"].endswith("— baggage policy") for s in airline)
        assert len(authority) == len(bs._AUTHORITY_SOURCES)
        # airlines come before authority sources
        assert sources[: len(airline)] == airline

    def test_no_match_still_yields_authority_sources(self):
        sources = bs.baggage_sources(["Totally Made Up Air"])
        assert sources
        assert all(s["kind"] == "authority" for s in sources)

    def test_empty_or_none_yields_authority_sources(self):
        assert bs.baggage_sources(None) == bs.baggage_sources([])
        assert all(s["kind"] == "authority" for s in bs.baggage_sources(None))

    def test_duplicate_airlines_deduped_by_url(self):
        sources = bs.baggage_sources(["United", "United Airlines", "UNITED"])
        urls = [s["url"] for s in sources if s["kind"] == "airline"]
        assert urls == ["https://www.united.com"]

    def test_every_shipped_source_has_contract_shape(self):
        for src in bs.baggage_sources(["Emirates"]):
            assert set(src) == {"label", "url", "kind"}
            assert src["kind"] in {"airline", "authority"}
            assert _URL_RE.match(src["url"])


# ── strip_model_urls() ─────────────────────────────────────────────────────
class TestStripModelUrls:
    def test_removes_link_bearing_keys(self):
        baggage = {
            "carry_on": "one bag",
            "sources": [{"url": "https://evil.example/made-up"}],
            "source": "https://evil.example",
            "url": "https://evil.example",
            "links": ["https://evil.example"],
        }
        bs.strip_model_urls(baggage)
        assert "sources" not in baggage
        assert "source" not in baggage
        assert "url" not in baggage
        assert "links" not in baggage

    def test_scrubs_urls_from_text_fields(self):
        baggage = {
            "carry_on": "Usual cabin bag (see https://fake.example/bag for details)",
            "checked": "Often an add-on https://fake.example/checked",
            "notes": [
                "100ml liquids rule https://fake.example/liquids",
                "Customs limits",
            ],
        }
        bs.strip_model_urls(baggage)
        joined = baggage["carry_on"] + baggage["checked"] + " ".join(baggage["notes"])
        assert "http" not in joined
        assert "Usual cabin bag" in baggage["carry_on"]
        assert "Customs limits" in baggage["notes"]

    def test_non_dict_is_noop(self):
        bs.strip_model_urls(None)  # must not raise
        bs.strip_model_urls("nope")


# ── attach_sources() + agent integration ──────────────────────────────────
class TestAttachAndAgent:
    def test_attach_sources_strips_then_attaches(self):
        baggage = {
            "carry_on": "cabin bag https://fake.example/x",
            "airlines": ["Emirates"],
            "url": "https://fake.example",
        }
        bs.attach_sources(baggage, ["Emirates"])
        assert "url" not in baggage
        assert "http" not in baggage["carry_on"]
        urls = {s["url"] for s in baggage["sources"]}
        assert "https://www.emirates.com" in urls
        assert "https://fake.example" not in urls

    @pytest.mark.asyncio
    async def test_agent_run_attaches_verified_sources_and_drops_model_url(self):
        agent = PackingListAgent.__new__(PackingListAgent)
        # Model returns a baggage object WITH a fabricated url + sources.
        agent.execute = AsyncMock(
            return_value={
                "categories": [],
                "total_items": 0,
                "baggage": {
                    "carry_on": "One cabin bag — confirm at https://fake.example",
                    "checked": "Usually an add-on",
                    "notes": ["100ml liquids rule"],
                    "airlines": ["ANA"],
                    "url": "https://fake.example/invented",
                    "sources": [{"label": "x", "url": "https://fake.example/also"}],
                },
            }
        )
        flights = {"results": [{"airline": "JAL"}]}
        result = await agent.run(_req(), flights=flights)

        baggage = result["baggage"]
        # fabricated model links are gone
        assert "url" not in baggage
        assert "http" not in baggage["carry_on"]
        # verified sources attached: JAL (from flights) + ANA (from model) + authority
        urls = {s["url"] for s in baggage["sources"]}
        assert "https://www.jal.com" in urls
        assert "https://www.ana.co.jp" in urls
        assert "https://fake.example/invented" not in urls
        assert "https://fake.example/also" not in urls
        assert any(s["kind"] == "authority" for s in baggage["sources"])
        assert all(set(s) == {"label", "url", "kind"} for s in baggage["sources"])

    @pytest.mark.asyncio
    async def test_agent_run_with_no_airlines_still_has_authority_sources(self):
        agent = PackingListAgent.__new__(PackingListAgent)
        agent.execute = AsyncMock(
            return_value={
                "categories": [],
                "total_items": 0,
                "baggage": {
                    "carry_on": "a",
                    "checked": "b",
                    "notes": [],
                    "airlines": [],
                },
            }
        )
        result = await agent.run(_req(), flights=None)
        sources = result["baggage"]["sources"]
        assert sources
        assert all(s["kind"] == "authority" for s in sources)

    @pytest.mark.asyncio
    async def test_agent_run_error_result_untouched(self):
        agent = PackingListAgent.__new__(PackingListAgent)
        agent.execute = AsyncMock(return_value={"error": "boom"})
        result = await agent.run(_req(), flights={"results": [{"airline": "JAL"}]})
        assert result == {"error": "boom"}

    @pytest.mark.asyncio
    async def test_agent_run_missing_baggage_is_additive_noop(self):
        agent = PackingListAgent.__new__(PackingListAgent)
        agent.execute = AsyncMock(return_value={"categories": [], "total_items": 0})
        result = await agent.run(_req(), flights=None)
        assert "baggage" not in result  # we don't fabricate the whole object
