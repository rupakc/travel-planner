"""Layover Details v3 — pre-fetch during search: duration buckets, dedupe of
distinct (airport, bucket) computes, PER-AIRPORT retrieval and PER-COUNTRY
transit deduping, the personalized mini-itinerary ``plan``, hide-empty, no
trust badge, and the stored-entry guarantee.

Models and network are stubbed: the layover agent's ``execute`` is an
AsyncMock, ``gather_sources`` is patched, and the visa agent's ``run`` is a
spy, so no test touches the web."""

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

# A v3 model reply: sourced items[] per section + the plan. It includes an
# out-of-range source index (dropped), an empty section (hidden), a bad step
# tie and a ghost interest (both scrubbed).
MODEL_REPLY = {
    "sections": [
        {
            "key": "terminal_transfer",
            "title": "Getting between terminals",
            "items": [
                {"name": "Shuttle train", "detail": "Free airside train", "source": 0}
            ],
        },
        {
            "key": "shopping_dining",
            "title": "Shopping & dining",
            "items": [
                {"name": "Local eatery", "location": "airside", "source": 0},
                {"name": "Ghost (unsourced)", "source": 42},
            ],
        },
        {"key": "lounges", "title": "Lounges", "items": []},  # empty → hidden
        {
            "key": "amenities",
            "title": "Amenities",
            "items": [{"name": "Rest zone", "source": 0}],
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

REAL_SOURCES = [
    {
        "title": "Airport — Transit",
        "url": "https://www.airport.example/transit",
        "publisher": "airport.example",
        "as_of": None,
    }
]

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

# One airport (NRT, Japan) in TWO buckets — for per-airport retrieval and
# per-country transit dedupe (one gather_sources + one visa run, two models).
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


def _orchestrator(
    flights, *, reply=MODEL_REPLY, sources=None, ref="ref", visa=VISA_RESULT
):
    """A hand-built orchestrator: every agent is a no-op fake except flights
    (given), a real LayoverDetailsAgent whose model + retrieval are stubbed,
    and a visa spy used for the transit layer."""
    if sources is None:
        sources = list(REAL_SOURCES)
    orch = TravelOrchestrator.__new__(TravelOrchestrator)
    for attr in [
        "hotels",
        "activities",
        "places",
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
    orch._gather = AsyncMock(return_value=(sources, ref))
    return orch


async def _stream(orch, request, monkeypatch):
    # Pre-fetch must not run images/verification on the fake sections.
    monkeypatch.setattr(settings, "item_images_enabled", False)
    monkeypatch.setattr(settings, "item_verification_enabled", False)
    with patch("app.services.layover_details.gather_sources", orch._gather):
        chunks = [c async for c in orch.stream_run(request)]
    events = [json.loads(c[6:]) for c in chunks if c.startswith("data: ")]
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

    async def test_one_compute_per_distinct_pair(self, monkeypatch):
        orch = _orchestrator(FLIGHTS)
        await _stream(orch, _req(), monkeypatch)
        assert orch.layover_details.execute.await_count == 2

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
        assert "Local eatery" in names and "Ghost (unsourced)" not in names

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
        # must NOT hold the stream. The search finishes (``done``) within the
        # short grace, without the layover event, and the stuck task is
        # cancelled — the modal then uses the on-demand fallback.
        orch = _orchestrator(FLIGHTS)
        monkeypatch.setattr(settings, "layover_prefetch_grace_s", 0)

        async def _stuck(*a, **k):
            await asyncio.sleep(10)
            return {"airports": []}

        monkeypatch.setattr(orch, "_build_layover_details", _stuck)
        t0 = time.monotonic()
        _, events = await _stream(orch, _req(), monkeypatch)
        # The stream must finish promptly, NOT wait out the 30s pre-fetch.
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

    async def test_airport_with_nothing_sourced_is_skipped(self, monkeypatch):
        # No retrieval and no transit rule → finalize returns None → no entry.
        orch = _orchestrator(FLIGHTS, sources=[], ref="", visa={"results": []})
        _, events = await _stream(orch, _req(), monkeypatch)
        assert not [e for e in events if e["type"] == "layover_details"]


# ── Dedupe: per-airport retrieval, per-country transit ───────────────────────
class TestRetrievalAndTransitDedupe:
    async def test_transit_computed_once_per_country(self, monkeypatch):
        # NRT appears in two buckets (same country, Japan): the visa agent and
        # the retrieval each run ONCE; the model runs per bucket (twice).
        orch = _orchestrator(FLIGHTS_SAME_COUNTRY)
        await _stream(orch, _req(), monkeypatch)
        # The visa agent also runs for the normal visa section; the transit
        # layer adds exactly ONE call per layover country ("Japan" here),
        # reused across both NRT buckets.
        transit_calls = [
            c
            for c in orch.visa.run.await_args_list
            if getattr(c.args[0] if c.args else None, "destination", None) == "Japan"
        ]
        assert len(transit_calls) == 1
        assert orch._gather.await_count == 1  # retrieval deduped per airport
        assert orch.layover_details.execute.await_count == 2  # model per bucket

    async def test_transit_rendered_with_sources_and_feasibility(self, monkeypatch):
        orch = _orchestrator(FLIGHTS_SAME_COUNTRY)
        _, events = await _stream(orch, _req(), monkeypatch)
        lo = [e for e in events if e["type"] == "layover_details"][0]
        buckets = lo["data"]["airports"][0]["buckets"]
        transit = buckets["medium"]["transit"]
        assert transit["rules"] and transit["sources"]
        assert any(s.get("official") is True for s in transit["sources"])
        assert transit["can_leave_airport"] is True  # visa-free + medium
        assert (
            buckets["long"]["transit"]["can_leave_airport"] is True
        )  # visa-free + long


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


# ── Finalize (constitution: sourced items, hide-empty, transit) ──────────────
class TestFinalize:
    def _finalize(self, *, minutes, sources, ref, transit_base=None, reply=None):
        airport = {
            "code": "ICN",
            "name": "Incheon",
            "city": "Seoul",
            "country": "South Korea",
        }
        body = SimpleNamespace(layover_minutes=minutes)
        return lod.finalize(
            copy.deepcopy(reply or MODEL_REPLY),
            airport,
            body,
            sources,
            ref,
            transit_base=transit_base,
        )

    def test_nothing_sourced_no_transit_returns_none(self):
        out = self._finalize(minutes=240, sources=[], ref="")
        assert out is None

    def test_items_need_a_valid_source_index(self):
        out = self._finalize(minutes=240, sources=list(REAL_SOURCES), ref="ref")
        dining = next(s for s in out["sections"] if s["key"] == "shopping_dining")
        assert all(0 <= it["source"] < len(out["sources"]) for it in dining["items"])

    def test_transit_only_still_emits_entry(self):
        # No sourced sections, but transit present → entry with no sections.
        base = lod.map_visa_to_transit(VISA_RESULT, "American", "Japan")
        out = self._finalize(minutes=240, sources=[], ref="", transit_base=base)
        assert out is not None
        assert out["sections"] == []
        assert out["transit"]["rules"]

    def test_plan_always_has_v1_fields(self):
        out = self._finalize(minutes=240, sources=list(REAL_SOURCES), ref="ref")
        plan = out["plan"]
        assert plan["title"] and plan["summary"] and plan["bullets"]
        assert plan["steps"] and plan["headline"]

    def test_fabricated_source_dropped_official_link_kept(self):
        out = self._finalize(minutes=240, sources=list(REAL_SOURCES), ref="ref")
        urls = [s["url"] for s in out["sources"]]
        assert "https://totally-made-up.example/never" not in urls
        assert "https://www.airport.example/transit" in urls
        assert any(s.get("official_search") for s in out["sources"])


# ── Stored entry stays byte-identical to v2 ──────────────────────────────────
class TestStoredEntry:
    def test_plan_and_sources_support_byte_identical_entry(self):
        airport = {
            "code": "ICN",
            "name": "Incheon",
            "city": "Seoul",
            "country": "South Korea",
        }
        body = SimpleNamespace(layover_minutes=240)
        out = lod.finalize(
            copy.deepcopy(MODEL_REPLY), airport, body, list(REAL_SOURCES), "ref"
        )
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
        assert entry["sources"][0] == {
            "title": "Airport — Transit",
            "url": "https://www.airport.example/transit",
            "publisher": "airport.example",
            "as_of": None,
        }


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
