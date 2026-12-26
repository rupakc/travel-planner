"""Layover Details v3.1 — airport-specific items from the agent's OWN KNOWLEDGE
(no web scrape), an independent reviewer that validates/prunes them, the
visa-agent transit layer (still sourced), hide-empty sections, the My Plan
round-trip, and the honesty guarantees in services/layover_details.py.

Models and network are stubbed (conftest). The generation agent's ``execute``
and the independent reviewer's ``execute`` are patched; ``VisaAgent.run`` is a
spy. No test touches the web — the section path makes NO network fetch.
"""

import copy
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

# A representative v3.1 GENERATION reply: airport-specific items written from
# the agent's own knowledge. It deliberately includes a model-emitted `source`
# and `url` on one item (the server MUST strip both — AI items are unsourced)
# and an empty section (must be hidden). The model-level `sources` is discarded.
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
                    # The model is forbidden these; the server strips them:
                    "source": 2,
                    "url": "https://totally-made-up.example/laduree",
                },
                {"name": "Relais H", "detail": "Newsstand & convenience"},
            ],
        },
        {"key": "lounges", "title": "Lounges", "items": []},  # empty → hidden
        {
            "key": "amenities",
            "title": "Amenities",
            "items": [{"name": "Shower rooms", "location": "Terminal 2E"}],
        },
        {
            "key": "accessibility",
            "title": "Accessibility",
            "items": [{"name": "Assistance desks", "location": "all halls"}],
        },
        {
            "key": "good_to_know",
            "title": "Good to know",
            "items": [{"name": "Terminal 1 is a circular building"}],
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


def _post(client, body, *, reply=None, review=None, visa=None):
    """POST /api/layover/details with the generation reply, the independent
    reviewer reply and the visa result stubbed. The default reviewer reply is
    ``{}`` (no `sections` key) → a no-op pass-through that keeps every generated
    item, so most tests exercise generation + the finalizer unchanged."""
    if reply is None:
        reply = _MODEL_REPLY
    patches = [
        patch(
            "app.agents.layover_details_agent.LayoverDetailsAgent.execute",
            new=AsyncMock(return_value=copy.deepcopy(reply)),
        ),
        patch(
            "app.agents.layover_details_agent.LayoverReviewerAgent.execute",
            new=AsyncMock(
                return_value=copy.deepcopy(review) if review is not None else {}
            ),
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


class TestRouteShapeV31:
    def test_sections_hold_ai_items_empty_hidden(self, client):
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
        for s in data["sections"]:
            assert s["items"]
            for it in s["items"]:
                assert it["name"]

    def test_ai_items_carry_no_source_and_no_url(self, client):
        # The central honesty guarantee for v3.1: AI-knowledge items are
        # unsourced (disclaimer-covered). No item carries a `source` or a URL,
        # even when the model wrongly emitted them.
        data = _post(client, {"airport_code": "ICN", "layover_minutes": 240}).json()
        for s in data["sections"]:
            for it in s["items"]:
                assert "source" not in it
                assert "url" not in it
                assert set(it).issubset({"name", "location", "detail", "hours", "cost"})
                for v in it.values():
                    assert "http" not in str(v)

    def test_response_sources_hold_only_the_official_search_link(self, client):
        data = _post(client, {"airport_code": "ICN"}).json()
        # No fabricated/retrieved source — only the honest verify link.
        assert len(data["sources"]) == 1
        assert data["sources"][0].get("official_search") is True
        assert "https://totally-made-up.example" not in str(data["sources"])

    def test_hours_and_cost_pass_through_when_present(self, client):
        data = _post(client, {"airport_code": "ICN"}).json()
        dining = next(s for s in data["sections"] if s["key"] == "shopping_dining")
        laduree = next(it for it in dining["items"] if it["name"] == "Ladurée")
        assert laduree["hours"] == "06:00–21:30"
        assert laduree["cost"] == "€€"
        # Relais H had no hours/cost → those fields are null (omitted cleanly).
        relais = next(it for it in dining["items"] if it["name"] == "Relais H")
        assert relais["hours"] is None and relais["cost"] is None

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


class TestIndependentReviewer:
    """The reviewer runs by default on the background pre-fetch; on the
    on-demand modal path it is opt-in (``layover_details_review_on_demand``).
    These tests exercise reviewer behaviour on the on-demand path, so they turn
    it on explicitly."""

    @pytest.fixture(autouse=True)
    def _review_on(self, monkeypatch):
        from app.core.config import settings

        monkeypatch.setattr(settings, "layover_details_review_on_demand", True)

    def test_reviewer_prunes_an_implausible_item(self, client):
        # The reviewer drops "Relais H" (keeps only the validated items it
        # returns). apply_review matches by name, so only Ladurée survives in
        # shopping_dining; the reviewer echoes the other sections unchanged.
        review = {
            "sections": [
                {"key": "terminal_transfer", "items": [{"name": "CDGVAL shuttle"}]},
                {"key": "shopping_dining", "items": [{"name": "Ladurée"}]},
                {"key": "amenities", "items": [{"name": "Shower rooms"}]},
                {"key": "accessibility", "items": [{"name": "Assistance desks"}]},
                {
                    "key": "good_to_know",
                    "items": [{"name": "Terminal 1 is a circular building"}],
                },
            ]
        }
        data = _post(client, {"airport_code": "ICN"}, review=review).json()
        dining = next(s for s in data["sections"] if s["key"] == "shopping_dining")
        names = [it["name"] for it in dining["items"]]
        assert "Ladurée" in names
        assert "Relais H" not in names  # pruned by the independent reviewer

    def test_reviewer_cannot_add_a_new_specific(self, client):
        # The reviewer tries to ADD a venue that generation never wrote — it
        # must be ignored (reviewer validates/prunes only, never invents).
        review = {
            "sections": [
                {
                    "key": "shopping_dining",
                    "items": [
                        {"name": "Ladurée"},
                        {"name": "Fabricated Bistro", "detail": "invented"},
                    ],
                }
            ]
        }
        data = _post(client, {"airport_code": "ICN"}, review=review).json()
        all_names = [it["name"] for s in data["sections"] for it in s["items"]]
        assert "Fabricated Bistro" not in all_names

    def test_reviewer_unreliable_drops_all_ai_sections(self, client):
        data = _post(
            client,
            {"airport_code": "ICN", "layover_minutes": 240, "nationality": "American"},
            review={"unreliable": True},
            visa=_VISA_RESULT,
        ).json()
        assert data["sections"] == []  # nothing trustworthy shown
        assert data["transit"]["rules"]  # the sourced transit layer still shows

    def test_reviewer_failure_falls_back_to_unreviewed(self, client):
        # A reviewer EXECUTION failure must not blank good content: the generated
        # sections pass through unreviewed.
        gen = AsyncMock(return_value=copy.deepcopy(_MODEL_REPLY))
        rev = AsyncMock(side_effect=RuntimeError("reviewer offline"))
        with (
            patch(
                "app.agents.layover_details_agent.LayoverDetailsAgent.execute", new=gen
            ),
            patch(
                "app.agents.layover_details_agent.LayoverReviewerAgent.execute", new=rev
            ),
            patch(
                "app.agents.visa_agent.VisaAgent.run", new=AsyncMock(return_value=None)
            ),
        ):
            data = client.post(
                "/api/layover/details", json={"airport_code": "ICN"}
            ).json()
        keys = [s["key"] for s in data["sections"]]
        assert "shopping_dining" in keys  # unreviewed content survived

    def test_generate_then_review_is_two_model_calls_no_fetch(self, client):
        gen = AsyncMock(return_value=copy.deepcopy(_MODEL_REPLY))
        rev = AsyncMock(return_value={})
        with (
            patch(
                "app.agents.layover_details_agent.LayoverDetailsAgent.execute", new=gen
            ),
            patch(
                "app.agents.layover_details_agent.LayoverReviewerAgent.execute", new=rev
            ),
            patch(
                "app.agents.visa_agent.VisaAgent.run", new=AsyncMock(return_value=None)
            ),
            patch(
                "app.services.link_fetch.fetch_url",
                new=AsyncMock(
                    side_effect=AssertionError("no fetch on the section path")
                ),
            ),
            patch(
                "app.agents.web_tools.execute_tool",
                new=AsyncMock(
                    side_effect=AssertionError("no web search on the section path")
                ),
            ),
        ):
            resp = client.post("/api/layover/details", json={"airport_code": "ICN"})
        assert resp.status_code == 200
        assert gen.await_count == 1  # one generation call
        assert rev.await_count == 1  # one independent review call

    def test_no_network_on_the_section_path(self, client):
        # The whole details request (no nationality → no visa) touches neither
        # the web-search tool nor link_fetch.
        with (
            patch(
                "app.services.link_fetch.fetch_url",
                new=AsyncMock(
                    side_effect=AssertionError("fetch_url must not be called")
                ),
            ),
            patch(
                "app.agents.web_tools.execute_tool",
                new=AsyncMock(
                    side_effect=AssertionError("web_search must not be called")
                ),
            ),
        ):
            resp = _post(client, {"airport_code": "ICN"})
        assert resp.status_code == 200


class TestHideEmpty:
    def test_no_sections_and_no_transit_returns_minimal(self, client):
        # The generation returns no usable items and there is no nationality →
        # no transit. The modal still gets an honest minimal object: no
        # sections, the plan + the official-site search link.
        empty = copy.deepcopy(_MODEL_REPLY)
        for s in empty["sections"]:
            s["items"] = []
        data = _post(client, {"airport_code": "ICN"}, reply=empty).json()
        assert data["sections"] == []
        assert "transit" not in data
        assert any(s.get("official_search") for s in data["sources"])
        assert data["plan"]["title"]  # plan always populated for Add to Plan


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

    def test_transit_sources_still_carry_real_urls(self, client):
        # The transit layer is genuinely sourced — unlike the AI sections.
        data = _post(client, self._body(), visa=_VISA_RESULT).json()
        assert all(
            s["url"].startswith(("http://", "https://"))
            for s in data["transit"]["sources"]
        )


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
        from app.services.layover_details import map_visa_to_transit

        self._assert_every_rule_sourced(
            map_visa_to_transit(_VISA_RESULT, "American", "South Korea")
        )

    def test_requirement_without_official_url_gets_verify_link(self):
        from app.services.layover_details import map_visa_to_transit

        visa = {"requirement": {"visa_type": "visa-free", "max_stay_days": 90}}
        base = map_visa_to_transit(visa, "American", "France")
        self._assert_every_rule_sourced(base)
        link = base["sources"][base["rules"][0]["source"]]
        assert link.get("official_search") is True
        assert link.get("official") is False
        assert link["url"].startswith("https://www.google.com/search?")

    def test_crawler_entries_with_missing_sources_get_verify_link(self):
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
        verify = [s for s in base["sources"] if s.get("official_search")]
        assert len(verify) == 1

    def test_sourceless_rule_dropped_when_no_country(self):
        from app.services.layover_details import map_visa_to_transit

        visa = {"requirement": {"visa_type": "visa-free", "max_stay_days": 90}}
        assert map_visa_to_transit(visa, "American", None) is None

    def test_route_transit_rules_all_sourced(self, client):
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
        prompt = layover_details.build_prompt(airport, body, bucket="medium").lower()
        assert "general guidance" not in prompt
        assert "general plan" not in prompt
        # v3.1 generation is knowledge-based: no retrieved reference data.
        assert "retrieved reference data" not in prompt

    def test_review_prompt_lists_items_and_forbids_adding(self):
        from app.services import layover_details

        airport = {
            "code": "CDG",
            "name": "Paris CDG",
            "city": "Paris",
            "country": "France",
        }
        sections = [
            {
                "key": "shopping_dining",
                "title": "Shopping & dining",
                "items": [{"name": "Ladurée"}],
            }
        ]
        prompt = layover_details.build_review_prompt(airport, sections, bucket="medium")
        assert "Ladurée" in prompt
        assert "Do NOT add" in prompt

    def test_agent_definitions_have_no_general_guidance(self):
        from pathlib import Path

        from app.core.config import settings

        for name in ("layover_details", "layover_reviewer"):
            text = Path(settings.agents_dir, f"{name}.md").read_text().lower()
            assert "general guidance" not in text
            assert "general plan" not in text


class TestOnDemandLatency:
    """The modal's on-demand fallback (POST /api/layover/details) is the path the
    user waits on. It must be ONE model call: the independent review is skipped
    (default) and the visa/transit lookup runs concurrently with generation."""

    def test_on_demand_skips_review_by_default(self, client):
        gen = AsyncMock(return_value=copy.deepcopy(_MODEL_REPLY))
        rev = AsyncMock(return_value={})
        with (
            patch(
                "app.agents.layover_details_agent.LayoverDetailsAgent.execute", new=gen
            ),
            patch(
                "app.agents.layover_details_agent.LayoverReviewerAgent.execute", new=rev
            ),
            patch(
                "app.agents.visa_agent.VisaAgent.run", new=AsyncMock(return_value=None)
            ),
        ):
            resp = client.post("/api/layover/details", json={"airport_code": "ICN"})
        assert resp.status_code == 200
        assert gen.await_count == 1  # exactly one generation call
        assert rev.await_count == 0  # review skipped on the latency path
        assert resp.json().get("sections")  # still returns (unreviewed) content

    def test_on_demand_review_runs_when_reenabled(self, client, monkeypatch):
        from app.core.config import settings

        monkeypatch.setattr(settings, "layover_details_review_on_demand", True)
        gen = AsyncMock(return_value=copy.deepcopy(_MODEL_REPLY))
        rev = AsyncMock(return_value={})
        with (
            patch(
                "app.agents.layover_details_agent.LayoverDetailsAgent.execute", new=gen
            ),
            patch(
                "app.agents.layover_details_agent.LayoverReviewerAgent.execute", new=rev
            ),
            patch(
                "app.agents.visa_agent.VisaAgent.run", new=AsyncMock(return_value=None)
            ),
        ):
            client.post("/api/layover/details", json={"airport_code": "ICN"})
        assert rev.await_count == 1  # opt back in to the review on this path

    @pytest.mark.anyio
    async def test_visa_and_generation_run_concurrently(self):
        import asyncio
        import time

        from app.agents.layover_details_agent import LayoverDetailsAgent
        from app.api.routes.layover import LayoverDetailsRequest
        from app.core.config import settings

        agent = LayoverDetailsAgent(settings.agents_dir)

        async def slow_gen(*a, **k):
            await asyncio.sleep(0.3)
            return copy.deepcopy(_MODEL_REPLY)

        async def slow_visa(*a, **k):
            await asyncio.sleep(0.3)
            return copy.deepcopy(_VISA_RESULT)

        with (
            patch(
                "app.agents.layover_details_agent.LayoverDetailsAgent.execute",
                new=AsyncMock(side_effect=slow_gen),
            ),
            patch(
                "app.agents.visa_agent.VisaAgent.run",
                new=AsyncMock(side_effect=slow_visa),
            ),
        ):
            t0 = time.perf_counter()
            out = await agent.run(
                LayoverDetailsRequest(airport_code="ICN", nationality="American")
            )
            elapsed = time.perf_counter() - t0

        # Serial would be ~0.6s; concurrent is ~0.3s. The transit layer still shows.
        assert elapsed < 0.5
        assert out and out.get("transit")


class TestErrorsAndLocale:
    def test_spend_cap_passthrough(self, client):
        err = {"error": "AI limit reached for this month.", "error_code": "ai_limit"}
        resp = _post(client, {"airport_code": "ICN"}, reply=err)
        assert resp.status_code == 200
        assert resp.json()["error_code"] == "ai_limit"

    def test_generation_error_skips_the_reviewer_call(self, client):
        err = {"error": "AI limit reached.", "error_code": "ai_limit"}
        gen = AsyncMock(return_value=copy.deepcopy(err))
        rev = AsyncMock(return_value={})
        with (
            patch(
                "app.agents.layover_details_agent.LayoverDetailsAgent.execute", new=gen
            ),
            patch(
                "app.agents.layover_details_agent.LayoverReviewerAgent.execute", new=rev
            ),
            patch(
                "app.agents.visa_agent.VisaAgent.run", new=AsyncMock(return_value=None)
            ),
        ):
            client.post("/api/layover/details", json={"airport_code": "ICN"})
        assert rev.await_count == 0  # no review when generation errored

    @pytest.mark.anyio
    async def test_locale_is_passed_to_execute(self):
        from app.agents.layover_details_agent import LayoverDetailsAgent
        from app.api.routes.layover import LayoverDetailsRequest

        agent = LayoverDetailsAgent(
            __import__("app.core.config", fromlist=["settings"]).settings.agents_dir
        )
        agent.execute = AsyncMock(return_value=copy.deepcopy(_MODEL_REPLY))
        with patch(
            "app.agents.layover_details_agent.LayoverReviewerAgent.execute",
            new=AsyncMock(return_value={}),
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
                    "title": "Find the official website for Incheon",
                    "url": "https://www.google.com/search?q=icn",
                    "publisher": "Web search",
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
