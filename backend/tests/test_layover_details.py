"""Tests for the Layover Details feature — POST /api/layover/details, the
grounding/honesty guarantees in services/layover_details.py, and the My Plan
``layovers`` selection round-trip. Models and network are stubbed (conftest);
``gather_sources`` is patched so no test touches the real web."""

from unittest.mock import AsyncMock, patch

import pytest

# A representative model reply. It deliberately includes a FABRICATED source
# URL and grounded=true to prove the server never trusts either.
_MODEL_REPLY = {
    "overview": "Incheon is a large, modern hub well set up for layovers.",
    "sections": [
        {
            "key": "transit_terminals",
            "title": "Switching terminals",
            "body": "A free shuttle train connects the terminals in a few minutes.",
            "tips": ["Follow the Transfer signs", "Keep your boarding pass"],
            "grounded": True,
        },
        {
            "key": "regulations",
            "title": "Rules & connection time",
            "body": "Transit and entry rules vary by nationality — confirm officially.",
            "grounded": False,
        },
        {
            "key": "shopping_dining",
            "title": "Shopping & dining",
            "body": "Large hubs usually have plenty of shops and restaurants airside.",
            "grounded": False,
        },
        {
            "key": "lounges",
            "title": "Lounges",
            "body": "Paid lounges are common.",
            "grounded": False,
        },
        {
            "key": "amenities",
            "title": "Amenities",
            "body": "Family rooms, nurseries and rest zones are typical at big hubs.",
            "grounded": False,
        },
        {
            "key": "accessibility",
            "title": "Accessibility",
            "body": "Request special assistance from your airline in advance.",
            "grounded": False,
        },
        {
            "key": "other",
            "title": "Good to know",
            "body": "Mind the time zone.",
            "grounded": False,
        },
    ],
    "sources": [{"title": "FAKE", "url": "https://totally-made-up.example/never"}],
    "plan": {
        "title": "Layover at ICN (3h)",
        "summary": "A 3h layover at Incheon.",
        "bullets": ["Check bags are through-checked", "Allow security buffer"],
    },
}

_REAL_SOURCES = [
    {
        "title": "Incheon Airport — Transit",
        "url": "https://www.airport.kr/transit",
        "publisher": "airport.kr",
        "as_of": None,
    }
]


def _post(client, body, *, reply=_MODEL_REPLY, sources=None):
    if sources is None:
        sources = list(_REAL_SOURCES)
    with (
        patch(
            "app.services.layover_details.gather_sources",
            new=AsyncMock(return_value=(sources, "ref" if sources else "")),
        ),
        patch(
            "app.agents.layover_details_agent.LayoverDetailsAgent.execute",
            new=AsyncMock(return_value=reply),
        ),
    ):
        return client.post("/api/layover/details", json=body)


class TestResolveAirport:
    def test_known_code_fills_name_from_db(self):
        from app.services.layover_details import resolve_airport

        rec = resolve_airport("JFK")
        assert rec["code"] == "JFK"
        assert rec["name"]  # a real airport name from the committed table
        assert rec["city"]

    def test_unknown_code_uses_client_values_never_invents(self):
        from app.services.layover_details import resolve_airport

        rec = resolve_airport("ZZZ", name="Nowhere Intl", city="Nowhere", country="X")
        assert rec == {
            "code": "ZZZ",
            "name": "Nowhere Intl",
            "city": "Nowhere",
            "country": "X",
        }

    def test_unknown_code_no_hints_is_honest_none(self):
        from app.services.layover_details import resolve_airport

        rec = resolve_airport("ZZZ")
        assert rec["code"] == "ZZZ"
        assert rec["name"] is None and rec["city"] is None


class TestRouteShape:
    def test_contract_shape_and_section_order(self, client):
        resp = _post(
            client,
            {"airport_code": "ICN", "layover_minutes": 180},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["airport"]["code"] == "ICN"
        assert data["layover_minutes"] == 180
        assert data["overview"]
        assert data["disclaimer"]
        keys = [s["key"] for s in data["sections"]]
        assert keys == [
            "transit_terminals",
            "regulations",
            "shopping_dining",
            "lounges",
            "amenities",
            "accessibility",
            "other",
        ]
        assert data["plan"]["title"] and data["plan"]["bullets"]

    def test_tiny_or_absent_layover_still_returns_guidance(self, client):
        resp = _post(client, {"airport_code": "ICN"})
        assert resp.status_code == 200
        assert resp.json()["sections"]


class TestGroundingHonesty:
    def test_fabricated_source_is_dropped(self, client):
        data = _post(client, {"airport_code": "ICN"}).json()
        urls = [s["url"] for s in data["sources"]]
        assert "https://totally-made-up.example/never" not in urls
        # the real retrieved source is kept
        assert "https://www.airport.kr/transit" in urls

    def test_official_site_search_link_always_present(self, client):
        # Even with NO retrieved sources, an honest official-site search link
        # is offered and it never claims to be the official page.
        data = _post(client, {"airport_code": "ICN"}, sources=[]).json()
        official = [s for s in data["sources"] if s.get("official_search")]
        assert len(official) == 1
        assert official[0]["url"].startswith("https://www.google.com/search?")
        assert official[0]["publisher"] == "Web search"

    def test_no_retrieval_forces_every_section_ungrounded(self, client):
        data = _post(client, {"airport_code": "ICN"}, sources=[]).json()
        assert all(s["grounded"] is False for s in data["sections"])

    def test_grounded_true_only_with_a_real_source(self, client):
        # With a real source, a section the model marked grounded stays grounded.
        data = _post(client, {"airport_code": "ICN"}).json()
        transit = next(s for s in data["sections"] if s["key"] == "transit_terminals")
        assert transit["grounded"] is True
        # a section the model marked false stays false
        reg = next(s for s in data["sections"] if s["key"] == "regulations")
        assert reg["grounded"] is False

    def test_all_shown_sources_are_http(self, client):
        data = _post(client, {"airport_code": "ICN"}).json()
        assert all(
            s["url"].startswith(("http://", "https://")) for s in data["sources"]
        )

    def test_sources_without_snippets_do_not_ground(self):
        # A retrieved LINK alone is not grounding: if no snippet reached the
        # model (reference_text empty), every section must be general guidance,
        # even the one the model marked grounded=true. The official-site search
        # link is still appended.
        from app.api.routes.layover import LayoverDetailsRequest
        from app.services import layover_details

        airport = {"code": "ICN", "name": "Incheon", "city": "Seoul", "country": "KR"}
        body = LayoverDetailsRequest(airport_code="ICN")
        out = layover_details.finalize(
            dict(_MODEL_REPLY), airport, body, list(_REAL_SOURCES), reference_text=""
        )
        assert all(s["grounded"] is False for s in out["sections"])
        assert any(s.get("official_search") for s in out["sources"])

    def test_sources_with_snippets_can_ground(self):
        from app.api.routes.layover import LayoverDetailsRequest
        from app.services import layover_details

        airport = {"code": "ICN", "name": "Incheon", "city": "Seoul", "country": "KR"}
        body = LayoverDetailsRequest(airport_code="ICN")
        out = layover_details.finalize(
            dict(_MODEL_REPLY), airport, body, list(_REAL_SOURCES), reference_text="ref"
        )
        transit = next(s for s in out["sections"] if s["key"] == "transit_terminals")
        assert transit["grounded"] is True


class TestErrorsAndLocale:
    def test_spend_cap_passthrough(self, client):
        err = {"error": "AI limit reached for this month.", "error_code": "ai_limit"}
        resp = _post(client, {"airport_code": "ICN"}, reply=err)
        assert resp.status_code == 200
        assert resp.json()["error_code"] == "ai_limit"

    @pytest.mark.anyio
    async def test_locale_is_passed_to_execute(self):
        from app.agents.layover_details_agent import LayoverDetailsAgent
        from app.api.routes.layover import LayoverDetailsRequest

        agent = LayoverDetailsAgent.__new__(LayoverDetailsAgent)
        agent.execute = AsyncMock(return_value=dict(_MODEL_REPLY))
        with patch(
            "app.services.layover_details.gather_sources",
            new=AsyncMock(return_value=([], "")),
        ):
            await agent.run(LayoverDetailsRequest(airport_code="ICN", locale="es"))
        assert agent.execute.call_args.kwargs.get("locale") == "es"

    def test_disabled_returns_404(self, client, monkeypatch):
        from app.core.config import settings

        monkeypatch.setattr(settings, "layover_details_enabled", False)
        assert (
            client.post(
                "/api/layover/details", json={"airport_code": "ICN"}
            ).status_code
            == 404
        )

    def test_validation_requires_code(self, client):
        assert client.post("/api/layover/details", json={}).status_code == 422


class TestGatherSources:
    @pytest.mark.anyio
    async def test_relevant_real_results_kept_wrong_airport_dropped(self, monkeypatch):
        from app.services import layover_details

        raw = (
            "Title: Incheon International Airport Transfer Guide\n"
            "URL: https://www.airport.kr/transfer\n"
            "Snippet: How to move between terminals at Incheon.\n"
            "\n"
            "Title: Gimpo Airport shopping\n"
            "URL: https://unrelated.example/gimpo\n"
            "Snippet: Not this airport.\n"
            "\n"
        )
        # execute_tool is imported lazily inside gather_sources from web_tools
        monkeypatch.setattr(
            "app.agents.web_tools.execute_tool", AsyncMock(return_value=raw)
        )
        airport = {
            "code": "ICN",
            "name": "Incheon International",
            "city": "Seoul",
            "country": "South Korea",
        }
        sources, ref = await layover_details.gather_sources(airport)
        urls = [s["url"] for s in sources]
        assert "https://www.airport.kr/transfer" in urls
        assert "https://unrelated.example/gimpo" not in urls
        assert "ICN" in ref or "Incheon" in ref

    @pytest.mark.anyio
    async def test_search_failure_degrades_to_empty(self, monkeypatch):
        from app.services import layover_details

        monkeypatch.setattr(
            "app.agents.web_tools.execute_tool",
            AsyncMock(side_effect=RuntimeError("offline")),
        )
        sources, ref = await layover_details.gather_sources(
            {"code": "ICN", "name": "Incheon", "city": "Seoul", "country": "KR"}
        )
        assert sources == [] and ref == ""

    @pytest.mark.anyio
    async def test_relevant_result_without_snippet_yields_no_reference_text(
        self, monkeypatch
    ):
        # A relevant link with an EMPTY snippet is kept as a source (the user
        # can click it) but contributes no reference text, so finalize will not
        # let any section claim grounding.
        from app.services import layover_details

        raw = (
            "Title: Incheon International Airport Transfer Guide\n"
            "URL: https://www.airport.kr/transfer\n"
            "Snippet: \n"
            "\n"
        )
        monkeypatch.setattr(
            "app.agents.web_tools.execute_tool", AsyncMock(return_value=raw)
        )
        sources, ref = await layover_details.gather_sources(
            {
                "code": "ICN",
                "name": "Incheon International",
                "city": "Seoul",
                "country": "South Korea",
            }
        )
        assert [s["url"] for s in sources] == ["https://www.airport.kr/transfer"]
        assert ref == ""


class TestMyPlanRoundTrip:
    def test_layovers_selection_persists_and_dedupes(self):
        from app.db import plans_db

        plans_db.create_plans_table()
        # Canonical cross-platform shape (matches the Android client exactly):
        # no `id`, leg_key "<dir>|<origin>-<destination>", sources[] array.
        layover_sel = {
            "airport_code": "ICN",
            "leg_key": "out|JFK-ICN",
            "title": "Layover at ICN (3h)",
            "summary": "A 3h layover at Incheon.",
            "bullets": ["Check bags are through-checked"],
            "sources": [
                {
                    "title": "Incheon",
                    "url": "https://www.airport.kr/transit",
                    "publisher": "airport.kr",
                    "as_of": None,
                }
            ],
        }
        selections = {"flights": [], "layovers": [layover_sel]}
        saved = plans_db.save_plan(
            "admin", "Trip", {"destination": "Tokyo"}, selections
        )
        loaded = plans_db.get_plan(saved["id"])
        assert loaded["selections"]["layovers"] == [layover_sel]
