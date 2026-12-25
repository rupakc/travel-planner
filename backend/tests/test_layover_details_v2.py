"""Layover Details v2 — pre-fetch during search, duration buckets, dedupe,
the personalized mini-itinerary ``plan``, and the constitution guarantees for
the planning layer (feasibility null when ungrounded, grounded-guarantee, no
invented sources, official link, no badge). The on-demand endpoint still
returns the enriched object with ``plan``.

Models and network are stubbed: the layover agent's ``execute`` is an
AsyncMock and ``gather_sources`` is patched, so no test touches the web."""

import copy
import json
from datetime import date
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from app.agents.orchestrator import TravelOrchestrator
from app.core.config import settings
from app.schemas.request import TravelSearchRequest
from app.services import layover_details as lod

# A model reply with the v2 plan. It marks transit_terminals grounded=true and
# includes a FABRICATED source + an interest the user never gave, to prove the
# server drops both.
MODEL_REPLY = {
    "overview": "Incheon is a large, modern hub well set up for layovers.",
    "sections": [
        {
            "key": "transit_terminals",
            "title": "Switching terminals",
            "body": "A free shuttle train connects the terminals.",
            "grounded": True,
        },
        {
            "key": "regulations",
            "title": "Rules & connection time",
            "body": "Transit rules vary by nationality — confirm officially.",
            "grounded": False,
        },
        {
            "key": "shopping_dining",
            "title": "Shopping & dining",
            "body": "Shops airside.",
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
            "body": "Rest zones at big hubs.",
            "grounded": False,
        },
        {
            "key": "accessibility",
            "title": "Accessibility",
            "body": "Request assistance.",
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
        "title": "Layover at ICN (4h)",
        "summary": "A 4h layover at Incheon.",
        "bullets": ["Check bags are through-checked", "Allow security buffer"],
        "headline": "Your 4-hour layover at Seoul",
        "can_leave_airport": True,
        "leave_airport_note": "Many travellers can transit — confirm officially.",
        "personalized_for": ["food", "architecture", "ghost-interest"],
        "steps": [
            {
                "title": "Freshen up in a lounge",
                "detail": "Rest between flights.",
                "tie": "lounges",
            },
            {
                "title": "Eat local airside",
                "detail": "A sit-down meal.",
                "tie": "shopping_dining",
            },
            {"title": "Made up venue", "detail": "x", "tie": "not_a_section"},
        ],
    },
}

REAL_SOURCES = [
    {
        "title": "Incheon Airport — Transit",
        "url": "https://www.airport.kr/transit",
        "publisher": "airport.kr",
        "as_of": None,
    }
]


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


def _orchestrator(flights, *, reply=MODEL_REPLY, sources=None, ref="ref"):
    """A hand-built orchestrator: every agent is a no-op fake except flights
    (given) and a real LayoverDetailsAgent whose model + retrieval are stubbed."""
    if sources is None:
        sources = list(REAL_SOURCES)
    orch = TravelOrchestrator.__new__(TravelOrchestrator)
    for attr in [
        "hotels",
        "activities",
        "places",
        "visa",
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
        assert lod.bucket_for_minutes(180) == "medium"  # 3h
        assert lod.bucket_for_minutes(179) == "short"


# ── Collection + dedupe ──────────────────────────────────────────────────────
class TestCollect:
    def test_distinct_airport_bucket_pairs_outbound_and_return(self):
        targets = lod.collect_layover_targets(FLIGHTS)
        pairs = sorted((t["airport_code"], t["bucket"]) for t in targets)
        assert pairs == [("NRT", "medium"), ("PEK", "long")]

    def test_dedupe_keeps_first_seen_duration(self):
        # NRT on the outbound (4.0h = 240 min) is seen before the return (4.5h).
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
        assert pairs == [("DXB", "long")]  # deduped across legs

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
        # city/country labels from the airports table or the layover fallback
        assert airports["NRT"]["city"]

    async def test_one_compute_per_distinct_pair(self, monkeypatch):
        # NRT appears on outbound AND return but must be computed once: two
        # distinct (airport, bucket) pairs → exactly two model calls.
        orch = _orchestrator(FLIGHTS)
        await _stream(orch, _req(), monkeypatch)
        assert orch.layover_details.execute.await_count == 2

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
        # The model echoed food/architecture/ghost-interest; only interests the
        # user actually gave survive.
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
        # the "not_a_section" tie is nulled; valid ones kept
        assert "lounges" in ties and "shopping_dining" in ties
        assert all(t in (*lod.SECTION_KEYS, None) for t in ties)


# ── Feasibility + grounding (constitution) ───────────────────────────────────
class TestFeasibilityAndGrounding:
    def _plan(self, *, minutes, sources, ref):
        airport = {"code": "ICN", "name": "Incheon", "city": "Seoul", "country": "KR"}
        body = SimpleNamespace(layover_minutes=minutes)
        out = lod.finalize(copy.deepcopy(MODEL_REPLY), airport, body, sources, ref)
        return out["plan"], out["sections"]

    def test_null_when_transit_ungrounded(self):
        plan, sections = self._plan(minutes=240, sources=[], ref="")
        assert plan["can_leave_airport"] is None
        assert plan["grounded"] is False
        assert all(s["grounded"] is False for s in sections)

    def test_grounded_medium_keeps_model_true(self):
        plan, _ = self._plan(minutes=240, sources=list(REAL_SOURCES), ref="ref")
        assert plan["can_leave_airport"] is True
        assert plan["duration_bucket"] == "medium"
        assert plan["grounded"] is True

    def test_short_is_airside_only_even_when_grounded(self):
        plan, _ = self._plan(minutes=120, sources=list(REAL_SOURCES), ref="ref")
        assert plan["duration_bucket"] == "short"
        assert plan["can_leave_airport"] is False

    def test_plan_always_has_steps_and_v1_fields(self):
        plan, _ = self._plan(minutes=240, sources=list(REAL_SOURCES), ref="ref")
        assert plan["steps"] and plan["headline"]
        # v1 fields kept so selections.layovers stays byte-identical
        assert plan["title"] and plan["summary"] and plan["bullets"]

    def test_fabricated_source_dropped_official_link_kept(self):
        airport = {"code": "ICN", "name": "Incheon", "city": "Seoul", "country": "KR"}
        body = SimpleNamespace(layover_minutes=240)
        out = lod.finalize(
            copy.deepcopy(MODEL_REPLY), airport, body, list(REAL_SOURCES), "ref"
        )
        urls = [s["url"] for s in out["sources"]]
        assert "https://totally-made-up.example/never" not in urls
        assert "https://www.airport.kr/transit" in urls
        assert any(s.get("official_search") for s in out["sources"])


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


# ── Fallback endpoint returns the enriched object with plan ──────────────────
class TestFallbackEndpoint:
    def _post(self, client, body):
        with (
            patch(
                "app.services.layover_details.gather_sources",
                new=AsyncMock(return_value=(list(REAL_SOURCES), "ref")),
            ),
            patch(
                "app.agents.layover_details_agent.LayoverDetailsAgent.execute",
                new=AsyncMock(return_value=copy.deepcopy(MODEL_REPLY)),
            ),
        ):
            return client.post("/api/layover/details", json=body)

    def test_returns_plan_with_v2_fields(self, client):
        resp = self._post(
            client,
            {
                "airport_code": "ICN",
                "layover_minutes": 240,
                "interests": ["food", "history"],
            },
        )
        assert resp.status_code == 200
        plan = resp.json()["plan"]
        for key in (
            "headline",
            "duration_bucket",
            "can_leave_airport",
            "leave_airport_note",
            "steps",
            "personalized_for",
            "grounded",
        ):
            assert key in plan
        assert plan["duration_bucket"] == "medium"
        assert plan["personalized_for"] == ["food"]
        # v1 fields for the stored selection stay present
        assert plan["title"] and plan["summary"] and plan["bullets"]

    def test_no_context_still_returns_plan(self, client):
        resp = self._post(client, {"airport_code": "ICN"})
        assert resp.status_code == 200
        assert resp.json()["plan"]["steps"]
        assert resp.json()["plan"]["personalized_for"] == []
