"""Layover Details v3.1 — pre-fetch during search: duration buckets, dedupe of
distinct (airport, bucket) computes, PER-COUNTRY transit deduping, the
generation + independent-review pair (NO network fetch), the personalized
mini-itinerary ``plan``, hide-empty, no trust badge, and the stored-entry
guarantee.

Models are stubbed: the layover agent's ``execute`` (generation) and the
reviewer's ``execute`` are AsyncMocks, and the visa agent's ``run`` is a spy.
No test touches the web — the section path makes NO network fetch."""

import asyncio
import copy
import json
import time
from datetime import date
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from app.agents.orchestrator import TravelOrchestrator
from app.core.config import settings
from app.schemas.request import TravelSearchRequest
from app.services import layover_details as lod

# A v3.1 GENERATION reply: airport-specific items[] written from the agent's own
# knowledge (no source indices). It includes an empty section (hidden), a bad
# step tie and a ghost interest (both scrubbed).
MODEL_REPLY = {
    "sections": [
        {
            "key": "terminal_transfer",
            "title": "Getting between terminals",
            "items": [{"name": "Shuttle train", "detail": "Free airside train"}],
        },
        {
            "key": "shopping_dining",
            "title": "Shopping & dining",
            "items": [
                {"name": "Local eatery", "location": "airside"},
                {"name": "Duty-free hall", "detail": "Perfume & spirits"},
            ],
        },
        {"key": "lounges", "title": "Lounges", "items": []},  # empty → hidden
        {
            "key": "amenities",
            "title": "Amenities",
            "items": [{"name": "Rest zone"}],
        },
    ],
    "plan": {
        "title": "Layover at ICN (4h)",
        "summary": "A 4h layover at Incheon.",
        "bullets": ["Check bags are through-checked", "Allow security buffer"],
        "headline": "Your 4-hour layover at Seoul",
        "personalized_for": ["food", "architecture", "ghost-interest"],
        "steps": [
            {"title": "Freshen up in a lounge", "detail": "Rest.", "tie": "lounges"},
            {
                "title": "Eat local airside",
                "detail": "A meal.",
                "tie": "shopping_dining",
            },
            {"title": "Made up", "detail": "x", "tie": "not_a_section"},
        ],
    },
    "sources": [{"title": "FAKE", "url": "https://totally-made-up.example/never"}],
}

VISA_RESULT = {
    "requirement": {
        "visa_type": "visa-free",
        "max_stay_days": 90,
        "fee_usd": 0,
        "official_url": "https://immigration.example/entry",
    },
    "official_entry": [
        {
            "country": "Japan",
            "rules": [
                {
                    "visa_type": "visa-free transit",
                    "max_stay_days": 90,
                    "source": {
                        "title": "Official entry rules",
                        "url": "https://official.example/jp",
                        "publisher": "Immigration",
                        "as_of": "2026-01-01",
                    },
                }
            ],
            "advisories": [],
            "cross_check": None,
        }
    ],
}


# A flights result: NRT appears on both the outbound and the return legs (same
# 4h → medium bucket: must dedupe to ONE compute), PEK is a 9h → long layover.
FLIGHTS = {
    "results": [
        {
            "outbound": {
                "origin": "JFK",
                "destination": "ICN",
                "layovers": [
                    {"city": "Tokyo", "airport": "NRT", "duration_hours": 4.0}
                ],
            },
            "return": {
                "origin": "ICN",
                "destination": "JFK",
                "layovers": [
                    {"city": "Tokyo", "airport": "NRT", "duration_hours": 4.5},
                    {"city": "Beijing", "airport": "PEK", "duration_hours": 9.0},
                ],
            },
        }
    ]
}

# One airport (NRT, Japan) in TWO buckets — for per-country transit dedupe (one
# visa run, two generation+review pairs).
FLIGHTS_SAME_COUNTRY = {
    "results": [
        {
            "outbound": {
                "origin": "JFK",
                "destination": "SIN",
                "layovers": [
                    {"city": "Tokyo", "airport": "NRT", "duration_hours": 4.0},
                    {"city": "Tokyo", "airport": "NRT", "duration_hours": 8.0},
                ],
            }
        }
    ]
}


class _Fake:
    def __init__(self, result):
        self._result = result

    async def run(self, request, **kw):
        return copy.deepcopy(self._result)


def _req(**kw):
    base = {
        "origin": "New York, USA",
        "destination": "Tokyo, Japan",
        "departure_date": date(2027, 5, 1),
        "return_date": date(2027, 5, 10),
        "nationality": "American",
    }
    base.update(kw)
    return TravelSearchRequest(**base)


def _orchestrator(flights, *, reply=MODEL_REPLY, visa=VISA_RESULT):
    """A hand-built orchestrator: every agent is a no-op fake except flights
    (given), a real LayoverDetailsAgent whose generation model is stubbed, and
    a visa spy used for the transit layer. The reviewer model is stubbed in
    ``_stream`` (a no-op pass-through by default)."""
    orch = TravelOrchestrator.__new__(TravelOrchestrator)
    for attr in [
        "hotels",
        "activities",
        "places",
        "shopping",
        "gastronomy",
        "insurance",
        "emergency_card",
        "weather",
        "walking_tours",
        "events",
        "sim",
        "tips",
        "getting_around",
        "forex",
        "pricing_advisor",
    ]:
        setattr(orch, attr, _Fake({"results": []}))
    orch.flights = _Fake(flights)
    orch.itinerary = _Fake({"days": [{"day": 1}]})
    orch.packing_list = _Fake({"categories": []})
    orch.stress_test = _Fake({"overall": "ok", "findings": []})
    orch.travel_ease = _Fake({"results": []})
    orch.visa = SimpleNamespace(
        run=AsyncMock(return_value=copy.deepcopy(visa) if visa else None)
    )
    from app.agents.layover_details_agent import LayoverDetailsAgent

    orch.layover_details = LayoverDetailsAgent(settings.agents_dir)
    orch.layover_details.execute = AsyncMock(return_value=copy.deepcopy(reply))
    return orch


async def _stream(orch, request, monkeypatch, *, review=None):
    # Pre-fetch must not run images/verification on the fake sections.
    monkeypatch.setattr(settings, "item_images_enabled", False)
    monkeypatch.setattr(settings, "item_verification_enabled", False)
    # The independent reviewer: a no-op pass-through unless a test supplies one.
    reviewer = AsyncMock(
        return_value=copy.deepcopy(review) if review is not None else {}
    )
    with patch(
        "app.agents.layover_details_agent.LayoverReviewerAgent.execute", new=reviewer
    ):
        chunks = [c async for c in orch.stream_run(request)]
    events = [json.loads(c[6:]) for c in chunks if c.startswith("data: ")]
    orch._reviewer_calls = reviewer.await_count
    return chunks, events


# ── Duration buckets ─────────────────────────────────────────────────────────
class TestBuckets:
    def test_boundaries_are_half_open(self):
        assert lod.bucket_for_hours(0) == "short"
        assert lod.bucket_for_hours(2.99) == "short"
        assert lod.bucket_for_hours(3.0) == "medium"
        assert lod.bucket_for_hours(5.99) == "medium"
        assert lod.bucket_for_hours(6.0) == "long"
        assert lod.bucket_for_hours(11.99) == "long"
        assert lod.bucket_for_hours(12.0) == "extended"
        assert lod.bucket_for_hours(48) == "extended"

    def test_bad_values_are_none(self):
        assert lod.bucket_for_hours(None) is None
        assert lod.bucket_for_hours(-1) is None
        assert lod.bucket_for_hours("x") is None
        assert lod.bucket_for_minutes(None) is None
        assert lod.bucket_for_minutes(180) == "medium"
        assert lod.bucket_for_minutes(179) == "short"


# ── Collection + dedupe ──────────────────────────────────────────────────────
class TestCollect:
    def test_distinct_airport_bucket_pairs_outbound_and_return(self):
        targets = lod.collect_layover_targets(FLIGHTS)
        pairs = sorted((t["airport_code"], t["bucket"]) for t in targets)
        assert pairs == [("NRT", "medium"), ("PEK", "long")]

    def test_dedupe_keeps_first_seen_duration(self):
        nrt = next(
            t
            for t in lod.collect_layover_targets(FLIGHTS)
            if t["airport_code"] == "NRT"
        )
        assert nrt["minutes"] == 240 and nrt["city"] == "Tokyo"

    def test_multi_city_legs_are_scanned(self):
        multi = {
            "legs": [
                {
                    "results": [
                        {
                            "outbound": {
                                "layovers": [{"airport": "DXB", "duration_hours": 7.0}]
                            }
                        }
                    ]
                },
                {
                    "results": [
                        {
                            "outbound": {
                                "layovers": [{"airport": "DXB", "duration_hours": 7.5}]
                            }
                        }
                    ]
                },
            ]
        }
        pairs = [
            (t["airport_code"], t["bucket"]) for t in lod.collect_layover_targets(multi)
        ]
        assert pairs == [("DXB", "long")]

    def test_no_flights_or_no_layovers_is_empty(self):
        assert lod.collect_layover_targets({"results": []}) == []
        assert lod.collect_layover_targets({"error": "x"}) == []
        assert (
            lod.collect_layover_targets({"results": [{"outbound": {"layovers": []}}]})
            == []
        )


# ── Pre-fetch streaming ──────────────────────────────────────────────────────
class TestPrefetchStream:
    async def test_streams_event_with_right_buckets(self, monkeypatch):
        orch = _orchestrator(FLIGHTS)
        _, events = await _stream(orch, _req(), monkeypatch)
        lo = [e for e in events if e["type"] == "layover_details"]
        assert len(lo) == 1
        airports = {a["airport_code"]: a for a in lo[0]["data"]["airports"]}
        assert set(airports) == {"NRT", "PEK"}
        assert set(airports["NRT"]["buckets"]) == {"medium"}
        assert set(airports["PEK"]["buckets"]) == {"long"}
        assert airports["NRT"]["city"]

    async def test_one_generation_and_one_review_per_distinct_pair(self, monkeypatch):
        orch = _orchestrator(FLIGHTS)
        await _stream(orch, _req(), monkeypatch)
        assert orch.layover_details.execute.await_count == 2  # generation per pair
        assert orch._reviewer_calls == 2  # one independent review per pair

    async def test_no_network_fetch_on_prefetch(self, monkeypatch):
        orch = _orchestrator(FLIGHTS)
        with (
            patch(
                "app.services.link_fetch.fetch_url",
                new=AsyncMock(side_effect=AssertionError("no fetch in pre-fetch")),
            ),
            patch(
                "app.agents.web_tools.execute_tool",
                new=AsyncMock(side_effect=AssertionError("no web search in pre-fetch")),
            ),
        ):
            _, events = await _stream(orch, _req(), monkeypatch)
        assert [e for e in events if e["type"] == "layover_details"]

    async def test_sections_hold_items_and_empty_hidden(self, monkeypatch):
        orch = _orchestrator(FLIGHTS)
        _, events = await _stream(orch, _req(), monkeypatch)
        lo = [e for e in events if e["type"] == "layover_details"][0]
        details = lo["data"]["airports"][0]["buckets"][
            next(iter(lo["data"]["airports"][0]["buckets"]))
        ]
        keys = [s["key"] for s in details["sections"]]
        assert "lounges" not in keys  # empty items → hidden
        assert "terminal_transfer" in keys
        dining = next(s for s in details["sections"] if s["key"] == "shopping_dining")
        names = [it["name"] for it in dining["items"]]
        assert "Local eatery" in names
        # AI items carry no source/URL
        for s in details["sections"]:
            for it in s["items"]:
                assert "source" not in it and "url" not in it

    async def test_reviewer_prunes_in_prefetch(self, monkeypatch):
        orch = _orchestrator(FLIGHTS)
        review = {
            "sections": [
                {"key": "terminal_transfer", "items": [{"name": "Shuttle train"}]},
                {"key": "shopping_dining", "items": [{"name": "Local eatery"}]},
                {"key": "amenities", "items": [{"name": "Rest zone"}]},
            ]
        }
        _, events = await _stream(orch, _req(), monkeypatch, review=review)
        lo = [e for e in events if e["type"] == "layover_details"][0]
        details = lo["data"]["airports"][0]["buckets"]["medium"]
        dining = next(s for s in details["sections"] if s["key"] == "shopping_dining")
        names = [it["name"] for it in dining["items"]]
        assert "Local eatery" in names and "Duty-free hall" not in names

    async def test_cached_with_the_run(self, monkeypatch):
        from app.api.routes.search import _is_cacheable_run

        orch = _orchestrator(FLIGHTS)
        chunks, events = await _stream(orch, _req(), monkeypatch)
        assert _is_cacheable_run(chunks)
        assert any(e["type"] == "layover_details" for e in events)
        assert events[-1]["type"] == "done"

    async def test_no_layovers_streams_nothing(self, monkeypatch):
        orch = _orchestrator({"results": [{"outbound": {"layovers": []}}]})
        _, events = await _stream(orch, _req(), monkeypatch)
        assert not [e for e in events if e["type"] == "layover_details"]

    async def test_slow_prefetch_never_delays_done(self, monkeypatch):
        # Regression for the search-502 incident: a slow/stuck layover pre-fetch
        # must NOT hold the stream.
        orch = _orchestrator(FLIGHTS)
        monkeypatch.setattr(settings, "layover_prefetch_grace_s", 0)

        async def _stuck(*a, **k):
            await asyncio.sleep(10)
            return {"airports": []}

        monkeypatch.setattr(orch, "_build_layover_details", _stuck)
        t0 = time.monotonic()
        _, events = await _stream(orch, _req(), monkeypatch)
        assert time.monotonic() - t0 < 20
        assert events[-1]["type"] == "done"
        assert not [e for e in events if e["type"] == "layover_details"]

    async def test_disabled_streams_nothing(self, monkeypatch):
        monkeypatch.setattr(settings, "layover_details_enabled", False)
        orch = _orchestrator(FLIGHTS)
        _, events = await _stream(orch, _req(), monkeypatch)
        assert not [e for e in events if e["type"] == "layover_details"]

    async def test_max_targets_cap(self, monkeypatch):
        monkeypatch.setattr(settings, "layover_prefetch_max_targets", 1)
        orch = _orchestrator(FLIGHTS)
        _, events = await _stream(orch, _req(), monkeypatch)
        lo = [e for e in events if e["type"] == "layover_details"][0]
        total = sum(len(a["buckets"]) for a in lo["data"]["airports"])
        assert total == 1

    async def test_airport_with_nothing_to_show_is_skipped(self, monkeypatch):
        # No AI sections and no transit rule → finalize returns None → no entry.
        empty = copy.deepcopy(MODEL_REPLY)
        for s in empty["sections"]:
            s["items"] = []
        orch = _orchestrator(FLIGHTS, reply=empty, visa={"results": []})
        _, events = await _stream(orch, _req(), monkeypatch)
        assert not [e for e in events if e["type"] == "layover_details"]


# ── Dedupe: per-country transit ──────────────────────────────────────────────
class TestTransitDedupe:
    async def test_transit_computed_once_per_country(self, monkeypatch):
        # NRT appears in two buckets (same country, Japan): the visa agent runs
        # ONCE for the transit layer; the model runs per bucket (generation +
        # review, twice each).
        orch = _orchestrator(FLIGHTS_SAME_COUNTRY)
        await _stream(orch, _req(), monkeypatch)
        transit_calls = [
            c
            for c in orch.visa.run.await_args_list
            if getattr(c.args[0] if c.args else None, "destination", None) == "Japan"
        ]
        assert len(transit_calls) == 1
        assert orch.layover_details.execute.await_count == 2  # generation per bucket
        assert orch._reviewer_calls == 2  # review per bucket

    async def test_transit_rendered_with_sources_and_feasibility(self, monkeypatch):
        orch = _orchestrator(FLIGHTS_SAME_COUNTRY)
        _, events = await _stream(orch, _req(), monkeypatch)
        lo = [e for e in events if e["type"] == "layover_details"][0]
        buckets = lo["data"]["airports"][0]["buckets"]
        transit = buckets["medium"]["transit"]
        assert transit["rules"] and transit["sources"]
        assert any(s.get("official") is True for s in transit["sources"])
        assert transit["can_leave_airport"] is True  # visa-free + medium
        assert buckets["long"]["transit"]["can_leave_airport"] is True


# ── Personalization ──────────────────────────────────────────────────────────
class TestPersonalization:
    async def test_interests_and_taste_flow_into_prompt(self, monkeypatch):
        orch = _orchestrator(FLIGHTS)
        req = _req(interests=["food", "history"])
        req.taste_context = "loves ramen and brutalist buildings"
        await _stream(orch, req, monkeypatch)
        prompts = [c.args[0] for c in orch.layover_details.execute.await_args_list]
        joined = "\n".join(prompts)
        assert "food" in joined and "history" in joined
        assert "loves ramen" in joined
        assert "Duration bucket:" in joined

    async def test_personalized_for_is_a_true_echo(self, monkeypatch):
        orch = _orchestrator(FLIGHTS)
        _, events = await _stream(
            orch, _req(interests=["food", "history"]), monkeypatch
        )
        lo = [e for e in events if e["type"] == "layover_details"][0]
        plan = lo["data"]["airports"][0]["buckets"][
            next(iter(lo["data"]["airports"][0]["buckets"]))
        ]["plan"]
        assert plan["personalized_for"] == ["food"]

    async def test_steps_drop_bad_ties(self, monkeypatch):
        orch = _orchestrator(FLIGHTS)
        _, events = await _stream(orch, _req(), monkeypatch)
        lo = [e for e in events if e["type"] == "layover_details"][0]
        details = lo["data"]["airports"][0]["buckets"]["medium"]
        ties = [s["tie"] for s in details["plan"]["steps"]]
        assert "lounges" in ties and "shopping_dining" in ties
        assert all(t in (*lod._TIE_KEYS, None) for t in ties)


# ── Finalize (constitution: AI items unsourced, hide-empty, transit sourced) ──
class TestFinalize:
    def _finalize(self, *, minutes, transit_base=None, reply=None, review=None):
        airport = {
            "code": "ICN",
            "name": "Incheon",
            "city": "Seoul",
            "country": "South Korea",
        }
        body = SimpleNamespace(layover_minutes=minutes)
        result = copy.deepcopy(reply or MODEL_REPLY)
        sections = lod.clean_sections(result)
        if review is not None:
            sections = lod.apply_review(sections, review)
        return lod.finalize(
            result, airport, body, sections=sections, transit_base=transit_base
        )

    def test_nothing_sourced_no_transit_returns_none(self):
        empty = copy.deepcopy(MODEL_REPLY)
        for s in empty["sections"]:
            s["items"] = []
        out = self._finalize(minutes=240, reply=empty)
        assert out is None

    def test_items_carry_no_source(self):
        out = self._finalize(minutes=240)
        for s in out["sections"]:
            for it in s["items"]:
                assert "source" not in it and "url" not in it

    def test_transit_only_still_emits_entry(self):
        empty = copy.deepcopy(MODEL_REPLY)
        for s in empty["sections"]:
            s["items"] = []
        base = lod.map_visa_to_transit(VISA_RESULT, "American", "Japan")
        out = self._finalize(minutes=240, reply=empty, transit_base=base)
        assert out is not None
        assert out["sections"] == []
        assert out["transit"]["rules"]

    def test_plan_always_has_v1_fields(self):
        out = self._finalize(minutes=240)
        plan = out["plan"]
        assert plan["title"] and plan["summary"] and plan["bullets"]
        assert plan["steps"] and plan["headline"]

    def test_sources_hold_only_official_search_link(self):
        out = self._finalize(minutes=240)
        urls = [s["url"] for s in out["sources"]]
        assert "https://totally-made-up.example/never" not in urls
        assert len(out["sources"]) == 1
        assert out["sources"][0].get("official_search") is True


# ── Stored entry stays byte-identical cross-platform ─────────────────────────
class TestStoredEntry:
    def test_plan_and_sources_support_byte_identical_entry(self):
        airport = {
            "code": "ICN",
            "name": "Incheon",
            "city": "Seoul",
            "country": "South Korea",
        }
        body = SimpleNamespace(layover_minutes=240)
        result = copy.deepcopy(MODEL_REPLY)
        out = lod.finalize(result, airport, body, sections=lod.clean_sections(result))
        # The stored entry is built from plan.title/summary/bullets + response
        # sources → {title,url,publisher,as_of}. Confirm exactly those fields.
        plan = out["plan"]
        assert plan["title"] == "Layover at ICN (4h)"
        assert plan["summary"] == "A 4h layover at Incheon."
        assert plan["bullets"] == [
            "Check bags are through-checked",
            "Allow security buffer",
        ]
        entry = {
            "airport_code": airport["code"],
            "leg_key": "out|JFK-ICN",
            "title": plan["title"],
            "summary": plan["summary"],
            "bullets": plan["bullets"],
            "sources": [
                {
                    "title": s.get("title"),
                    "url": s["url"],
                    "publisher": s.get("publisher"),
                    "as_of": s.get("as_of"),
                }
                for s in out["sources"]
                if s.get("url")
            ],
        }
        # The sole source is the honest official-site search link.
        assert entry["sources"][0]["url"].startswith("https://www.google.com/search?")
        assert entry["sources"][0]["publisher"] == "Web search"


# ── No badge ─────────────────────────────────────────────────────────────────
class TestNoBadge:
    async def test_event_and_details_carry_no_verification(self, monkeypatch):
        orch = _orchestrator(FLIGHTS)
        _, events = await _stream(orch, _req(), monkeypatch)
        lo = [e for e in events if e["type"] == "layover_details"][0]
        assert "verification" not in lo
        assert "verification" not in lo["data"]
        for ap in lo["data"]["airports"]:
            for details in ap["buckets"].values():
                assert "verification" not in details
                assert "verification" not in details["plan"]
