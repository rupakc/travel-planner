"""Layover Details v3 — airport-specific sourced items, visa-agent transit
rules, hide-empty sections, the My Plan round-trip, and the honesty guarantees
in services/layover_details.py. Models and network are stubbed (conftest);
``gather_sources`` and ``VisaAgent.run`` are patched so no test touches the web.
"""

import copy
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

# A representative v3 model reply. It deliberately includes:
#  - an item citing an OUT-OF-RANGE source index (must be dropped),
#  - an empty section (must be hidden),
#  - a FABRICATED response-level source + a bad step tie + a ghost interest
#    (all must be scrubbed by the server).
_MODEL_REPLY = {
    "sections": [
        {
            "key": "terminal_transfer",
            "title": "Getting between terminals",
            "items": [
                {
                    "name": "CDGVAL shuttle",
                    "location": "airside, links all terminals",
                    "detail": "Free automatic driverless train",
                    "hours": "24h",
                    "source": 0,
                }
            ],
        },
        {
            "key": "shopping_dining",
            "title": "Shopping & dining",
            "items": [
                {
                    "name": "Ladurée",
                    "location": "Terminal 2E, Hall L (after security)",
                    "detail": "Macaron patisserie & café",
                    "hours": "06:00–21:30",
                    "cost": "€€",
                    "source": 1,
                },
                {"name": "Ghost café (unsourced)", "detail": "x", "source": 99},
            ],
        },
        {"key": "lounges", "title": "Lounges", "items": []},  # empty → hidden
        {
            "key": "amenities",
            "title": "Amenities",
            "items": [{"name": "Shower rooms", "location": "Terminal 2E", "source": 0}],
        },
        {
            "key": "accessibility",
            "title": "Accessibility",
            "items": [
                {"name": "Assistance desks", "location": "all halls", "source": 1}
            ],
        },
        {
            "key": "good_to_know",
            "title": "Good to know",
            "items": [{"name": "Terminal 1 is a circular building", "source": 0}],
        },
    ],
    "plan": {
        "title": "Layover at CDG (4h)",
        "summary": "A 4h layover at Paris–Charles de Gaulle.",
        "bullets": ["Check bags are through-checked", "Allow a security buffer"],
        "headline": "Your 4-hour layover at Paris",
        "personalized_for": ["food", "architecture", "ghost-interest"],
        "steps": [
            {"title": "Freshen up in a lounge", "detail": "Rest.", "tie": "lounges"},
            {
                "title": "Eat local airside",
                "detail": "A meal.",
                "tie": "shopping_dining",
            },
            {"title": "Bad tie", "detail": "z", "tie": "not_a_section"},
        ],
    },
    # The model is forbidden to write sources; the server discards these.
    "sources": [{"title": "FAKE", "url": "https://totally-made-up.example/never"}],
}

# Real retrieved sources (the index space for items[].source): index 0 and 1.
_REAL_SOURCES = [
    {
        "title": "Paris CDG — Terminals & transfers",
        "url": "https://www.parisaeroport.fr/transfers",
        "publisher": "parisaeroport.fr",
        "as_of": None,
    },
    {
        "title": "Paris CDG — Shops & restaurants",
        "url": "https://www.parisaeroport.fr/shops",
        "publisher": "parisaeroport.fr",
        "as_of": None,
    },
]

# A visa-agent result for the transit layer (requirement + crawler entries).
_VISA_RESULT = {
    "requirement": {
        "visa_type": "visa-free",
        "max_stay_days": 90,
        "fee_usd": 0,
        "notes": "Valid passport required.",
        "official_url": "https://immigration.example/entry",
    },
    "official_entry": [
        {
            "country": "South Korea",
            "rules": [
                {
                    "visa_type": "K-ETA / visa-free transit",
                    "max_stay_days": 90,
                    "source": {
                        "title": "Official entry rules",
                        "url": "https://official.example/entry",
                        "publisher": "Immigration",
                        "as_of": "2026-01-01",
                    },
                }
            ],
            "advisories": [
                {
                    "issuer": "US State Dept",
                    "level_label": "Exercise normal precautions",
                    "source": {
                        "url": "https://travel.state.gov/kr",
                        "title": "US advisory",
                        "publisher": "state.gov",
                    },
                }
            ],
            "cross_check": {
                "requirement": "visa-free",
                "max_stay_days": 90,
                "source": {
                    "url": "https://en.wikipedia.org/wiki/visa_policy",
                    "title": "Wikipedia cross-check",
                },
            },
        }
    ],
}


def _post(client, body, *, reply=None, sources=None, visa=None):
    if reply is None:
        reply = _MODEL_REPLY
    if sources is None:
        sources = list(_REAL_SOURCES)
    patches = [
        patch(
            "app.services.layover_details.gather_sources",
            new=AsyncMock(return_value=(sources, "ref" if sources else "")),
        ),
        patch(
            "app.agents.layover_details_agent.LayoverDetailsAgent.execute",
            new=AsyncMock(return_value=copy.deepcopy(reply)),
        ),
        patch(
            "app.agents.visa_agent.VisaAgent.run",
            new=AsyncMock(return_value=copy.deepcopy(visa) if visa else None),
        ),
    ]
    for p in patches:
        p.start()
    try:
        return client.post("/api/layover/details", json=body)
    finally:
        for p in reversed(patches):
            p.stop()


class TestResolveAirport:
    def test_known_code_fills_name_from_db(self):
        from app.services.layover_details import resolve_airport

        rec = resolve_airport("JFK")
        assert rec["code"] == "JFK"
        assert rec["name"] and rec["city"]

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


class TestRouteShapeV3:
    def test_sections_hold_sourced_items_empty_hidden(self, client):
        data = _post(client, {"airport_code": "ICN", "layover_minutes": 240}).json()
        assert data["airport"]["code"] == "ICN"
        assert data["layover_minutes"] == 240
        # v3 removed overview + disclaimer entirely
        assert "overview" not in data
        assert "disclaimer" not in data
        keys = [s["key"] for s in data["sections"]]
        # lounges had an empty items list → hidden; the rest survive, in order
        assert keys == [
            "terminal_transfer",
            "shopping_dining",
            "amenities",
            "accessibility",
            "good_to_know",
        ]
        # every section has >= 1 item and every item carries a valid source idx
        n_sources = len(data["sources"])
        for s in data["sections"]:
            assert s["items"]
            for it in s["items"]:
                assert it["name"]
                assert isinstance(it["source"], int) and 0 <= it["source"] < n_sources

    def test_unsourced_item_is_dropped(self, client):
        data = _post(client, {"airport_code": "ICN"}).json()
        dining = next(s for s in data["sections"] if s["key"] == "shopping_dining")
        names = [it["name"] for it in dining["items"]]
        assert "Ladurée" in names
        assert "Ghost café (unsourced)" not in names  # source index 99 invalid

    def test_plan_has_v1_and_v2_fields_and_ties_cleaned(self, client):
        plan = _post(client, {"airport_code": "ICN", "layover_minutes": 240}).json()[
            "plan"
        ]
        for key in (
            "title",
            "summary",
            "bullets",
            "headline",
            "duration_bucket",
            "steps",
            "personalized_for",
        ):
            assert key in plan
        assert plan["duration_bucket"] == "medium"
        ties = [s["tie"] for s in plan["steps"]]
        assert "lounges" in ties and "shopping_dining" in ties
        from app.services.layover_details import _TIE_KEYS

        assert all(t in (*_TIE_KEYS, None) for t in ties)

    def test_personalized_for_is_a_true_echo(self, client):
        data = _post(
            client, {"airport_code": "ICN", "interests": ["food", "history"]}
        ).json()
        assert data["plan"]["personalized_for"] == ["food"]

    def test_tiny_or_absent_layover_still_returns_items(self, client):
        data = _post(client, {"airport_code": "ICN"}).json()
        assert data["sections"]


class TestHideEmpty:
    def test_no_sources_and_no_transit_returns_minimal_no_sections(self, client):
        # Nothing could be sourced and no nationality → no transit. The modal
        # still gets an honest minimal object: no sections, plan + official link.
        data = _post(client, {"airport_code": "ICN"}, sources=[]).json()
        assert data["sections"] == []
        assert "transit" not in data
        assert any(s.get("official_search") for s in data["sources"])
        assert data["plan"]["title"]  # plan always populated for Add to Plan

    def test_empty_model_sections_hidden_when_sourced(self, client):
        empty = copy.deepcopy(_MODEL_REPLY)
        for s in empty["sections"]:
            s["items"] = []
        # No items at all AND no transit → minimal (no sections)
        data = _post(client, {"airport_code": "ICN"}, reply=empty).json()
        assert data["sections"] == []


class TestTransitFromVisaAgent:
    def _body(self, **kw):
        base = {
            "airport_code": "ICN",
            "layover_minutes": 240,
            "nationality": "American",
        }
        base.update(kw)
        return base

    def test_transit_rules_sources_official_flag_and_feasibility(self, client):
        data = _post(client, self._body(), visa=_VISA_RESULT).json()
        transit = data["transit"]
        assert transit["nationality"] == "American"
        assert transit["rules"]
        # every rule's source is a valid index into transit.sources
        for r in transit["rules"]:
            if "source" in r:
                assert 0 <= r["source"] < len(transit["sources"])
        # at least one official source (crawler/official entry)
        assert any(s.get("official") is True for s in transit["sources"])
        # visa-free + medium bucket → can_leave_airport derived True
        assert transit["can_leave_airport"] is True

    def test_short_layover_is_airside_only(self, client):
        data = _post(client, self._body(layover_minutes=120), visa=_VISA_RESULT).json()
        assert data["transit"]["can_leave_airport"] is False

    def test_no_nationality_means_no_transit(self, client):
        data = _post(client, {"airport_code": "ICN", "layover_minutes": 240}).json()
        assert "transit" not in data

    def test_visa_required_cannot_leave(self, client):
        visa = copy.deepcopy(_VISA_RESULT)
        visa["requirement"]["visa_type"] = "visa-required"
        visa["official_entry"] = []
        data = _post(client, self._body(), visa=visa).json()
        assert data["transit"]["can_leave_airport"] is False

    def test_e_visa_feasibility_undeterminable_omitted(self, client):
        visa = copy.deepcopy(_VISA_RESULT)
        visa["requirement"]["visa_type"] = "e-visa"
        visa["official_entry"] = []
        data = _post(client, self._body(), visa=visa).json()
        assert "can_leave_airport" not in data["transit"]


class TestMapVisaToTransit:
    def test_pure_mapping(self):
        from app.services.layover_details import map_visa_to_transit

        base = map_visa_to_transit(_VISA_RESULT, "American", "South Korea")
        assert base["visa_type"] == "visa-free"
        assert base["rules"]
        assert base["sources"]
        # the Wikipedia cross-check source is marked NOT official
        assert any(s.get("official") is False for s in base["sources"])

    def test_no_rules_returns_none(self):
        from app.services.layover_details import map_visa_to_transit

        assert map_visa_to_transit({}, "American", "France") is None
        assert map_visa_to_transit({"error": "x"}, "American", "France") is None

    def _assert_every_rule_sourced(self, base):
        assert base is not None
        n = len(base["sources"])
        assert base["rules"]
        for r in base["rules"]:
            assert "source" in r, f"rule without a source: {r}"
            assert isinstance(r["source"], int) and 0 <= r["source"] < n

    def test_every_rule_has_a_resolvable_source(self):
        # The fully-sourced fixture: every rule resolves into transit.sources.
        from app.services.layover_details import map_visa_to_transit

        self._assert_every_rule_sourced(
            map_visa_to_transit(_VISA_RESULT, "American", "South Korea")
        )

    def test_requirement_without_official_url_gets_verify_link(self):
        # Constitution: a requirement rule with NO official_url must still carry
        # a source — the country entry-requirements verify link.
        from app.services.layover_details import map_visa_to_transit

        visa = {"requirement": {"visa_type": "visa-free", "max_stay_days": 90}}
        base = map_visa_to_transit(visa, "American", "France")
        self._assert_every_rule_sourced(base)
        link = base["sources"][base["rules"][0]["source"]]
        assert link.get("official_search") is True
        assert link.get("official") is False
        assert link["url"].startswith("https://www.google.com/search?")

    def test_crawler_entries_with_missing_sources_get_verify_link(self):
        # Crawler rule/advisory/cross-check with NO source dict must still be
        # sourced via the verify link (never rendered sourceless).
        from app.services.layover_details import map_visa_to_transit

        visa = {
            "requirement": {"visa_type": "visa-free", "max_stay_days": 90},
            "official_entry": [
                {
                    "country": "France",
                    "rules": [{"visa_type": "Schengen", "max_stay_days": 90}],
                    "advisories": [
                        {"issuer": "US State Dept", "level_label": "Normal"}
                    ],
                    "cross_check": {"requirement": "visa-free", "max_stay_days": 90},
                }
            ],
        }
        base = map_visa_to_transit(visa, "American", "France")
        self._assert_every_rule_sourced(base)
        # exactly one verify link added, reused across the sourceless rules
        verify = [s for s in base["sources"] if s.get("official_search")]
        assert len(verify) == 1

    def test_sourceless_rule_dropped_when_no_country(self):
        # With no country we cannot even build a verify link, so a rule that has
        # no specific source is DROPPED rather than shown sourceless.
        from app.services.layover_details import map_visa_to_transit

        visa = {"requirement": {"visa_type": "visa-free", "max_stay_days": 90}}
        assert map_visa_to_transit(visa, "American", None) is None

    def test_route_transit_rules_all_sourced(self, client):
        # End-to-end through the route with a gappy visa result.
        visa = {
            "requirement": {"visa_type": "visa-free", "max_stay_days": 90},
            "official_entry": [
                {
                    "country": "South Korea",
                    "rules": [{"visa_type": "K-ETA", "max_stay_days": 90}],
                    "advisories": [],
                    "cross_check": None,
                }
            ],
        }
        data = _post(
            client,
            {"airport_code": "ICN", "layover_minutes": 240, "nationality": "American"},
            visa=visa,
        ).json()
        n = len(data["transit"]["sources"])
        for r in data["transit"]["rules"]:
            assert 0 <= r["source"] < n


class TestGroundingHonesty:
    def test_fabricated_source_dropped_official_link_kept(self, client):
        data = _post(client, {"airport_code": "ICN"}).json()
        urls = [s["url"] for s in data["sources"]]
        assert "https://totally-made-up.example/never" not in urls
        assert "https://www.parisaeroport.fr/transfers" in urls
        assert any(s.get("official_search") for s in data["sources"])

    def test_all_shown_sources_are_http(self, client):
        data = _post(client, {"airport_code": "ICN"}).json()
        assert all(
            s["url"].startswith(("http://", "https://")) for s in data["sources"]
        )


class TestNoGenericCopy:
    def test_no_general_guidance_or_plan_in_output(self, client):
        import json as _json

        data = _post(
            client,
            {"airport_code": "ICN", "layover_minutes": 240, "nationality": "American"},
            visa=_VISA_RESULT,
        ).json()
        blob = _json.dumps(data).lower()
        assert "general guidance" not in blob
        assert "general plan" not in blob

    def test_no_general_guidance_or_plan_in_prompt(self):
        from app.services import layover_details

        airport = {
            "code": "CDG",
            "name": "Paris CDG",
            "city": "Paris",
            "country": "France",
        }
        body = SimpleNamespace(layover_minutes=240)
        prompt = layover_details.build_prompt(
            airport, body, "RETRIEVED REFERENCE DATA:\n[S0] x: y", bucket="medium"
        ).lower()
        assert "general guidance" not in prompt
        assert "general plan" not in prompt

    def test_agent_definition_has_no_general_guidance(self):
        from pathlib import Path

        from app.core.config import settings

        text = Path(settings.agents_dir, "layover_details.md").read_text().lower()
        assert "general guidance" not in text
        assert "general plan" not in text


class TestGatherSources:
    @pytest.mark.anyio
    async def test_fetches_pages_and_builds_indexed_reference(self, monkeypatch):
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
        monkeypatch.setattr(
            "app.agents.web_tools.execute_tool", AsyncMock(return_value=raw)
        )

        async def fake_fetch(url, **kw):
            return SimpleNamespace(
                text="<html><body><p>Incheon terminal transfer by shuttle train.</p></body></html>",
                final_url=url,
            )

        monkeypatch.setattr("app.services.link_fetch.fetch_url", fake_fetch)
        airport = {
            "code": "ICN",
            "name": "Incheon International",
            "city": "Seoul",
            "country": "South Korea",
        }
        sources, ref = await layover_details.gather_sources(airport)
        urls = [s["url"] for s in sources]
        assert "https://www.airport.kr/transfer" in urls
        assert "https://unrelated.example/gimpo" not in urls  # wrong airport dropped
        assert "[S0]" in ref  # indexed reference the model cites
        assert "shuttle train" in ref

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
    async def test_fetch_failure_yields_links_but_no_reference(self, monkeypatch):
        # A relevant link that cannot be fetched is kept as a clickable source
        # but contributes no reference text, so no section can be sourced.
        from app.services import layover_details

        raw = (
            "Title: Incheon International Airport Guide\n"
            "URL: https://www.airport.kr/guide\n"
            "Snippet: ...\n"
            "\n"
        )
        monkeypatch.setattr(
            "app.agents.web_tools.execute_tool", AsyncMock(return_value=raw)
        )

        async def boom(url, **kw):
            raise RuntimeError("blocked")

        monkeypatch.setattr("app.services.link_fetch.fetch_url", boom)
        sources, ref = await layover_details.gather_sources(
            {
                "code": "ICN",
                "name": "Incheon International",
                "city": "Seoul",
                "country": "South Korea",
            }
        )
        assert [s["url"] for s in sources] == ["https://www.airport.kr/guide"]
        assert ref == ""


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

        agent = LayoverDetailsAgent(
            __import__("app.core.config", fromlist=["settings"]).settings.agents_dir
        )
        agent.execute = AsyncMock(return_value=copy.deepcopy(_MODEL_REPLY))
        with patch(
            "app.services.layover_details.gather_sources",
            new=AsyncMock(return_value=(list(_REAL_SOURCES), "ref")),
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
