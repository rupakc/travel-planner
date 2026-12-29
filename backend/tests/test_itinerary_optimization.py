"""Adversarial itinerary optimisation: itinerary -> stress test -> revise on
HIGH findings -> re-check (services/itinerary_optimization.py + orchestrator).
All agents are stubs; nothing reaches a model."""

import asyncio
import copy
import json
from datetime import date
from unittest.mock import AsyncMock

import pytest

from app.agents.itinerary_agent import ItineraryAgent, revision_block
from app.agents.stress_test_agent import StressTestAgent
from app.core.config import settings
from app.schemas.request import TravelSearchRequest
from app.services import itinerary_fixes as fixes
from app.services import itinerary_optimization as opt


def _req(**kw) -> TravelSearchRequest:
    base = {
        "origin": "NYC",
        "destination": "Tokyo",
        "departure_date": date(2026, 11, 1),
        "return_date": date(2026, 11, 4),
        "interests": ["food"],
        "nationality": "American",
        "residence_permits": [],
        "existing_visas": [],
        "budget_usd": 3000,
        "num_travelers": 1,
        "destinations": [],
        "pace": "balanced",
        "must_include": None,
        "taste_context": None,
    }
    base.update(kw)
    return TravelSearchRequest.model_construct(**base)


def _itin(tag: str, days: int = 4) -> dict:
    return {
        "days": [
            {
                "day_number": i + 1,
                "date": f"2026-11-0{i + 1}",
                "slots": [
                    {"time_of_day": "morning", "activity": f"{tag} {i}"},
                ],
            }
            for i in range(days)
        ],
        "total_estimated_cost_usd": 400,
    }


HIGH_LATE = {
    "id": "timing-late-arrival-day-1",
    "severity": "high",
    "category": "timing",
    "issue": "Flight lands 23:40 but Day 1 has a 09:00 tour.",
    "suggestion": "Move the tour to Day 2.",
}
HIGH_VISA = {
    "severity": "high",
    "category": "visa",
    "title": "Visa processing too slow",
    "detail": "Processing takes 30 days but departure is in 10.",
    "suggestion": "Apply for the expedited e-visa today.",
}
HIGH_PACE = {
    "id": "pacing-overloaded-day-3",
    "severity": "high",
    "category": "pacing",
    "day_number": 3,
    "title": "Day 3 has five major stops",
    "detail": "Day 3 has five major stops and two hours of walking.",
    "suggestion": "Move the evening museum to Day 4.",
}
MED = {
    "severity": "medium",
    "category": "pacing",
    "issue": "Day 3 is overpacked.",
    "suggestion": "Drop the evening museum.",
}
LOW = {"severity": "low", "category": "budget", "issue": "Thin buffer."}


def _verdict(*findings, score=70, overall="amber", **extra):
    return {
        "overall": overall,
        "summary": "s",
        "score": score,
        "findings": [copy.deepcopy(f) for f in findings],
        **extra,
    }


class _Script:
    """Stub agent call returning scripted results in order (a callable
    returning a coroutine, like the orchestrator's closures)."""

    def __init__(self, *results, delay: float = 0):
        self.results = list(results)
        self.delay = delay
        self.calls: list[tuple] = []

    async def __call__(self, *args):
        self.calls.append(args)
        if self.delay:
            await asyncio.sleep(self.delay)
        r = self.results.pop(0) if self.results else self.results_last
        if isinstance(r, BaseException):
            raise r
        self.results_last = r
        return copy.deepcopy(r)


# ── Normalisation ───────────────────────────────────────────────────────


def test_findings_get_stable_ids_titles_and_legacy_issue():
    out = opt.normalize_findings(
        [HIGH_LATE, HIGH_VISA, MED, dict(MED), {"severity": "weird"}, "x", LOW]
    )
    ids = [f["id"] for f in out]
    assert ids[0] == "timing-late-arrival-day-1"  # agent id kept
    assert ids[1] == "visa-visa-processing-too-slow"
    assert ids[2] == "pacing-day-3-is-overpacked"
    assert ids[3] == "pacing-day-3-is-overpacked-2"  # unique
    assert len(ids) == len(set(ids)) == 5  # empty entries dropped
    for f in out:
        assert f["severity"] in opt.SEVERITIES
        assert f["title"] and f["detail"] and f["issue"]
        assert "suggestion" in f
    assert out[1]["issue"] == HIGH_VISA["detail"]  # legacy text for old SPA
    assert out[0]["title"] == "Flight lands 23:40 but Day 1 has a 09:00 tour"


def test_selected_optimizations_reads_objects_and_dicts_defensively():
    class Opt:
        id = "pacing-day-3"
        title = "Lighten day 3"
        detail = "Drop the museum"
        category = "pacing"

    assert opt.selected_optimizations(object()) == []  # field absent
    got = opt.selected_optimizations(
        _req(optimizations=[Opt(), {"title": "Add rest", "id": ""}, {"title": " "}])
    )
    assert [o["id"] for o in got] == ["pacing-day-3", "add-rest"]
    assert got[0]["detail"] == "Drop the museum" and got[1]["detail"] is None


# ── The loop ─────────────────────────────────────────────────────────────


async def test_no_high_fast_path_single_stress_call():
    stress = _Script(_verdict(MED, LOW, score=85, overall="green"))
    revise = _Script()
    v1 = _itin("v1")
    out = await opt.optimize(v1, stress, revise)
    assert len(stress.calls) == 1 and stress.calls[0][1] is None
    assert revise.calls == []
    assert out.revised is False and out.itinerary is v1
    s = out.stress
    assert s["iterations"] == 1 and s["revisions"] == 0 and s["mitigated"] == []
    assert [f["severity"] for f in s["findings"]] == ["medium", "low"]
    # derived from the findings (100 - 8 - 3), never the agent's own 85
    assert s["score"] == 89 and s["overall"] == "green"


async def test_high_is_revised_and_resolved():
    first = _verdict(LOW, HIGH_LATE, MED, score=55, overall="red")
    recheck = _verdict(
        MED,
        LOW,
        score=84,
        overall="green",
        resolved=[{"id": HIGH_LATE["id"], "resolution": "Tour moved to Day 2."}],
    )
    stress = _Script(first, recheck)
    v2 = _itin("v2")
    v2["revision_notes"] = [{"id": HIGH_LATE["id"], "change": "Moved the tour."}]
    revise = _Script(v2)
    out = await opt.optimize(_itin("v1"), stress, revise)

    assert out.revised is True
    assert out.itinerary["days"][0]["slots"][0]["activity"] == "v2 0"
    assert "revision_notes" not in out.itinerary
    assert out.itinerary["optimization"] == {
        "revisions": 1,
        "mitigated": [HIGH_LATE["id"]],
        "changes": ["Moved the tour."],
    }
    # the revision got the high finding as must-fix, the re-check its id
    must_fix = revise.calls[0][1]
    assert [f["id"] for f in must_fix] == [HIGH_LATE["id"]]
    prior = stress.calls[1][1]
    assert [f["id"] for f in prior if f["targeted"]] == [HIGH_LATE["id"]]
    # the other findings of the first audit go along, so their ids stay
    assert len([f for f in prior if not f["targeted"]]) == 2

    s = out.stress
    assert s["mitigated"] == [
        {
            "id": HIGH_LATE["id"],
            "title": "Flight lands 23:40 but Day 1 has a 09:00 tour",
            "severity": "high",
            "resolution": "Tour moved to Day 2.",
        }
    ]
    assert {f["severity"] for f in s["findings"]} <= {"medium", "low"}
    assert all(f.get("id") and f.get("suggestion") is not None for f in s["findings"])
    assert s["iterations"] == 2 and s["revisions"] == 1
    assert s["score"] == 89 and s["overall"] == "green"  # final plan, derived
    # the agent's `resolved` list is gone; `resolved` now says the plan is clean
    assert s["resolved"] is True and s["stop_reason"] == "clean"
    assert s["rounds"] == 1 and s["max_rounds"] == opt.MAX_ROUNDS


async def test_resolution_falls_back_to_revision_notes_without_agent_list():
    stress = _Script(_verdict(HIGH_LATE, score=60), _verdict(LOW, score=90))
    v2 = _itin("v2")
    v2["revision_notes"] = [{"id": HIGH_LATE["id"], "change": "Moved the tour."}]
    out = await opt.optimize(_itin("v1"), stress, _Script(v2))
    assert out.stress["mitigated"][0]["resolution"] == "Moved the tour."


async def test_reworded_high_with_new_id_is_not_counted_as_fixed():
    reworded = dict(HIGH_LATE, id="timing-arrival-too-late")
    stress = _Script(
        _verdict(HIGH_LATE, score=60),
        _verdict(reworded, score=62),
        _verdict(reworded, score=63),
    )
    out = await opt.optimize(_itin("v1"), stress, _Script(_itin("v2"), _itin("v3")))
    s = out.stress
    assert s["mitigated"] == []
    assert [f["id"] for f in s["findings"]] == ["timing-arrival-too-late"]
    assert s["findings"][0]["unresolved"] is True


async def test_cap_of_two_rounds_with_an_unresolved_high():
    stress = _Script(
        _verdict(HIGH_LATE, HIGH_PACE, score=40, overall="red"),
        _verdict(
            HIGH_PACE,
            MED,
            score=60,
            resolved=[{"id": HIGH_LATE["id"], "resolution": "Fixed."}],
        ),
        _verdict(HIGH_PACE, LOW, score=66),
        _verdict(LOW, score=95),  # never reached
    )
    revise = _Script(_itin("v2"), _itin("v3"), _itin("v4"))
    out = await opt.optimize(_itin("v1"), stress, revise, max_rounds=2)
    assert len(revise.calls) == 2 and len(stress.calls) == 3
    s = out.stress
    assert s["iterations"] == 3 and s["revisions"] == 2
    assert s["rounds"] == 2 and s["max_rounds"] == 2
    assert s["stop_reason"] == "cap" and s["resolved"] is False
    assert [m["id"] for m in s["mitigated"]] == [HIGH_LATE["id"]]
    left = [f for f in s["findings"] if f["severity"] == "high"]
    assert len(left) == 1 and left[0]["unresolved"] is True
    assert "advisory" not in left[0]  # an open issue, not an advisory
    assert s["findings"][0]["severity"] == "high"  # unresolved first
    assert out.itinerary["days"][0]["slots"][0]["activity"] == "v3 0"


async def test_worse_revision_is_rejected_and_audit_matches_shown_plan():
    first = _verdict(HIGH_LATE, score=60)
    worse = _verdict(HIGH_LATE, HIGH_PACE, score=40)
    stress = _Script(first, worse, worse)
    v1 = _itin("v1")
    revise = _Script(_itin("v2"), _itin("v3"))
    out = await opt.optimize(v1, stress, revise)
    assert out.revised is False and out.itinerary is v1
    # one more attempt after the rejection, then two rounds without progress
    assert len(revise.calls) == 2
    assert out.stress["iterations"] == 3 and out.stress["revisions"] == 0
    assert out.stress["stop_reason"] == "no_progress"
    assert [f["id"] for f in out.stress["findings"]] == [HIGH_LATE["id"]]
    assert out.stress["findings"][0]["unresolved"] is True
    # the second attempt was told what the first one broke
    second = revise.calls[1][1]
    assert [f["id"] for f in second if not f.get("avoid")] == [HIGH_LATE["id"]]
    assert [f["id"] for f in second if f.get("avoid")] == [HIGH_PACE["id"]]


@pytest.mark.parametrize(
    "bad",
    [{"error": "boom"}, {"days": []}, _itin("stub", days=1), RuntimeError("x")],
)
async def test_unusable_revision_keeps_the_audited_plan(bad):
    v1 = _itin("v1")
    stress = _Script(_verdict(HIGH_LATE, score=60))
    revise = _Script(bad)
    out = await opt.optimize(v1, stress, revise)
    assert out.itinerary is v1 and out.revised is False
    # an unusable revision is never audited; a second one ends the loop
    assert len(stress.calls) == 1 and len(revise.calls) == 2
    assert out.stress["stop_reason"] == "no_progress"
    assert out.stress["findings"][0]["unresolved"] is True


async def test_timeouts_keep_a_valid_itinerary():
    v1 = _itin("v1")
    # revision hangs past its own ceiling
    out = await opt.optimize(
        v1,
        _Script(_verdict(HIGH_LATE, score=60)),
        _Script(_itin("v2"), delay=5),
        revision_timeout=0.05,
        min_round_seconds=0,
    )
    assert out.itinerary is v1 and out.stress["findings"][0]["unresolved"] is True

    # re-check hangs: the unaudited revision is not shown
    stress = _Script(_verdict(HIGH_LATE, score=60))

    async def slow_recheck(itin, prior):
        if prior:
            await asyncio.sleep(5)
        return await stress(itin, prior)

    out = await opt.optimize(
        v1,
        slow_recheck,
        _Script(_itin("v2")),
        stress_timeout=0.1,
        min_round_seconds=0,
    )
    assert out.itinerary is v1 and out.revised is False

    # the first audit hangs: today's timed-out error, plan untouched
    out = await opt.optimize(
        v1, _Script(_verdict(), delay=5), _Script(), stress_timeout=0.05
    )
    assert out.itinerary is v1 and out.stress == {"error": "timed out"}

    # no time left for a round: no revision is started
    revise = _Script(_itin("v2"))
    out = await opt.optimize(
        v1, _Script(_verdict(HIGH_LATE)), revise, min_round_seconds=10_000
    )
    assert revise.calls == [] and out.stress["findings"][0]["unresolved"] is True


async def test_stress_error_passes_through():
    out = await opt.optimize(_itin("v1"), _Script({"error": "AI down"}), _Script())
    assert out.stress == {"error": "AI down"} and out.revised is False
    out = await opt.optimize(_itin("v1"), _Script(ValueError("bad")), _Script())
    assert out.stress == {"error": "bad"}


async def test_cancellation_propagates():
    task = asyncio.create_task(
        opt.optimize(_itin("v1"), _Script(_verdict(), delay=5), _Script())
    )
    await asyncio.sleep(0.01)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task


def test_missing_score_and_overall_are_derived():
    s = opt.finalize({"findings": [MED, LOW]}, {}, 1, 0)
    assert s["score"] == 100 - 8 - 3 and s["overall"] == "green"


# ── Agents ──────────────────────────────────────────────────────────────


async def test_optimizations_and_must_fix_reach_the_itinerary_prompt():
    agent = ItineraryAgent(settings.agents_dir)
    agent.execute = AsyncMock(return_value=_itin("x"))
    req = _req(
        optimizations=[
            {
                "id": "pacing-day-3",
                "title": "Lighten Day 3",
                "detail": "Drop the evening museum",
                "category": "pacing",
            }
        ]
    )
    await agent.run(req, activities={}, hotels={})
    prompt = agent.execute.call_args.args[0]
    assert "SELECTED TRIP OPTIMIZATIONS" in prompt
    assert "[pacing-day-3] Lighten Day 3 — Drop the evening museum" in prompt
    assert "REVISION MODE" not in prompt

    must_fix = opt.normalize_findings([HIGH_LATE])
    await agent.run(
        req, activities={}, hotels={}, must_fix=must_fix, previous_itinerary=_itin("v1")
    )
    prompt = agent.execute.call_args.args[0]
    assert "REVISION MODE" in prompt and HIGH_LATE["id"] in prompt
    assert "Move the tour to Day 2." in prompt and '"v1 0"' in prompt
    assert "SELECTED TRIP OPTIMIZATIONS" in prompt  # always honoured

    # no optimizations, no revision: the prompt has neither block
    await agent.run(_req(), activities={}, hotels={})
    prompt = agent.execute.call_args.args[0]
    assert "SELECTED TRIP OPTIMIZATIONS" not in prompt and "REVISION" not in prompt


async def test_stress_agent_normalises_and_rechecks_with_prior_ids():
    agent = StressTestAgent(settings.agents_dir)
    agent.execute = AsyncMock(return_value=_verdict(MED))
    out = await agent.run(_req(), itinerary=_itin("v1"))
    assert out["findings"][0]["id"] == "pacing-day-3-is-overpacked"
    assert "RE-CHECK" not in agent.execute.call_args.args[0]

    prior = opt.normalize_findings([HIGH_LATE])
    await agent.run(_req(), itinerary=_itin("v2"), prior_findings=prior)
    prompt = agent.execute.call_args.args[0]
    assert "RE-CHECK AFTER REVISION" in prompt and HIGH_LATE["id"] in prompt


# ── Orchestrator stream ─────────────────────────────────────────────────


class _Fake:
    def __init__(self, result):
        self.result = result
        self.calls: list[dict] = []

    async def run(self, request, **kw):
        self.calls.append(kw)
        r = self.result(kw) if callable(self.result) else self.result
        return copy.deepcopy(r)

    async def enrich(self, data):
        return data


def _orchestrator(itinerary_fn, stress_fn):
    from app.agents.orchestrator import TravelOrchestrator

    orch = TravelOrchestrator.__new__(TravelOrchestrator)
    for attr in [
        "flights",
        "weather",
        "hotels",
        "activities",
        "places",
        "shopping",
        "gastronomy",
        "insurance",
        "visa",
        "emergency_card",
        "walking_tours",
        "events",
        "sim",
        "tips",
        "getting_around",
        "forex",
        "pricing_advisor",
        "packing_list",
        "travel_ease",
    ]:
        setattr(orch, attr, _Fake({"results": []}))
    orch.itinerary = _Fake(itinerary_fn)
    orch.stress_test = _Fake(stress_fn)
    return orch


async def _events(orch, req):
    out = []
    async for chunk in orch.stream_run(req):
        if chunk.startswith("data: "):
            out.append(json.loads(chunk[6:]))
    return out


async def test_stream_clean_plan_streams_itinerary_once(monkeypatch):
    monkeypatch.setattr(settings, "place_facts_enabled", False)
    orch = _orchestrator(_itin("v1"), _verdict(MED, score=88, overall="green"))
    events = await _events(orch, _req())
    types = [e["type"] for e in events if e["type"] in ("itinerary", "stress_test")]
    assert types == ["itinerary", "stress_test"]
    assert len(orch.itinerary.calls) == 1 and len(orch.stress_test.calls) == 1
    stress = next(e for e in events if e["type"] == "stress_test")["data"]
    assert stress["iterations"] == 1 and stress["mitigated"] == []
    # Derived section — synthesised from the plan — so no verification chip.
    assert "verification" not in stress


async def test_stream_revised_plan_restreams_itinerary_before_final_audit(
    monkeypatch,
):
    monkeypatch.setattr(settings, "place_facts_enabled", False)

    def itinerary(kw):
        return _itin("v2" if kw.get("must_fix") else "v1")

    def stress(kw):
        if kw.get("prior_findings"):
            return _verdict(
                LOW,
                score=92,
                overall="green",
                resolved=[{"id": HIGH_LATE["id"], "resolution": "Moved."}],
            )
        return _verdict(HIGH_LATE, MED, score=60, overall="red")

    orch = _orchestrator(itinerary, stress)
    events = await _events(orch, _req())
    seq = [e for e in events if e["type"] in ("itinerary", "stress_test")]
    assert [e["type"] for e in seq] == ["itinerary", "itinerary", "stress_test"]
    v1, v2, final = (e["data"] for e in seq)
    assert v1["days"][0]["slots"][0]["activity"] == "v1 0"
    assert v2["days"][0]["slots"][0]["activity"] == "v2 0"
    assert v2["optimization"]["revisions"] == 1
    # Itinerary is a derived section → no verification chip on any revision.
    assert "verification" not in v1 and "verification" not in v2
    assert final["mitigated"][0]["id"] == HIGH_LATE["id"]
    assert all(f["severity"] != "high" for f in final["findings"])
    assert final["score"] == 97 and final["iterations"] == 2  # 100 - 3, derived
    # the revision call carried the must-fix finding and the previous draft
    rev = orch.itinerary.calls[1]
    assert rev["must_fix"][0]["id"] == HIGH_LATE["id"]
    assert rev["previous_itinerary"]["days"][0]["slots"][0]["activity"] == "v1 0"
    assert events[-1]["type"] == "done"


async def test_stream_emits_stress_test_partial_before_the_final(monkeypatch):
    """Trip Optimization fills in incrementally: a `stress_test_partial`
    preview (same shape as the final data) is streamed before the final
    `stress_test`, which stays unchanged. Older SPAs drop the unknown type."""
    monkeypatch.setattr(settings, "place_facts_enabled", False)

    def itinerary(kw):
        return _itin("v2" if kw.get("must_fix") else "v1")

    def stress(kw):
        if kw.get("prior_findings"):
            return _verdict(
                LOW,
                score=92,
                overall="green",
                resolved=[{"id": HIGH_LATE["id"], "resolution": "Moved."}],
            )
        return _verdict(HIGH_LATE, MED, score=60, overall="red")

    orch = _orchestrator(itinerary, stress)
    events = await _events(orch, _req())
    types = [e["type"] for e in events]

    # at least one preview, and it arrives before the final verdict
    assert "stress_test_partial" in types
    assert types.index("stress_test_partial") < types.index("stress_test")

    partials = [e for e in events if e["type"] == "stress_test_partial"]
    final = next(e for e in events if e["type"] == "stress_test")["data"]
    # the preview has the SAME key shape as the final data (one render path)
    for p in partials:
        assert set(p["data"]) == set(final)
    # the preview reflects the first audit: the plan fault still open
    assert any(
        any(f.get("severity") == "high" for f in p["data"]["findings"])
        for p in partials
    )
    assert any(p["data"]["resolved"] is False for p in partials)

    # the final `stress_test` is unchanged: the fault is mitigated and gone
    assert final["mitigated"][0]["id"] == HIGH_LATE["id"]
    assert all(f["severity"] != "high" for f in final["findings"])
    assert final["resolved"] is True and final["stop_reason"] == "clean"
    assert "verification" not in final
    assert events[-1]["type"] == "done"


async def test_sync_run_uses_the_optimisation_loop(monkeypatch):
    monkeypatch.setattr(settings, "place_facts_enabled", False)

    def itinerary(kw):
        return _itin("v2" if kw.get("must_fix") else "v1")

    def stress(kw):
        if kw.get("prior_findings"):
            return _verdict(LOW, score=90)
        return _verdict(HIGH_LATE, score=60)

    orch = _orchestrator(itinerary, stress)
    orch.place_facts = None
    out = await orch.run(_req())
    assert out["itinerary"]["days"][0]["slots"][0]["activity"] == "v2 0"
    assert out["stress_test"]["revisions"] == 1
    assert out["stress_test"]["mitigated"][0]["severity"] == "high"


# ── Derived score, and the rule-based checks joined in ──────────────────


@pytest.mark.parametrize("claimed", [0, 55, 100, None, "great", 250])
def test_score_is_the_same_whatever_the_agent_sent(claimed):
    v = opt.normalize_verdict(
        _verdict(HIGH_LATE, MED, LOW, score=claimed, overall="green")
    )
    assert v["score"] == 100 - 20 - 8 - 3 and v["overall"] == "amber"
    final = opt.finalize(v, {}, 1, 0)
    assert final["score"] == 69 and final["overall"] == "amber"


def test_agent_cannot_pose_as_the_engine():
    forged = dict(
        MED,
        origin="engine",
        certainty="clashes",
        code="over_budget",
        params={"total": 1},
        engine_check="confirmed",
        facts_used=["x"],
    )
    v = opt.normalize_verdict(
        {"findings": [forged], "budget_check": {"verdict": "within"}}
    )
    (f,) = v["findings"]
    assert f["origin"] == "agent"
    assert not {"certainty", "code", "params", "engine_check", "facts_used"} & set(f)
    assert "budget_check" not in v


ENGINE = {
    "findings": [
        {
            "id": "budget-over-budget-ledger",
            "severity": "medium",
            "category": "budget",
            "title": "The trip may cost more than your budget",
            "detail": "d",
            "issue": "d",
            "suggestion": "",
            "code": "over_budget",
            "certainty": "may_clash",
            "params": {"total": 4000.0},
        }
    ],
    "budget_check": {"verdict": "may_be_over", "limit": 3000.0},
}


def test_merge_engine_adds_findings_and_rederives_the_score():
    agent_budget = dict(HIGH_VISA, id="budget-too-dear", category="budget")
    v = opt.merge_engine(
        opt.normalize_verdict(_verdict(agent_budget, LOW, score=99)), ENGINE
    )
    by = {f["id"]: f for f in v["findings"]}
    assert by["budget-over-budget-ledger"]["origin"] == "engine"
    assert by["budget-over-budget-ledger"]["certainty"] == "may_clash"
    # the agent's own budget finding keeps its severity and stays
    assert (
        by["budget-too-dear"]["severity"] == "high"
        and by["budget-too-dear"]["origin"] == "agent"
    )
    assert v["score"] == 100 - 20 - 3 - 8
    assert v["budget_check"] == ENGINE["budget_check"]
    assert opt.merge_engine(v, None) is v
    assert opt.merge_engine({"error": "x"}, ENGINE) == {"error": "x"}


def test_merge_engine_replaces_an_agent_finding_with_the_same_id():
    clash = dict(LOW, id="budget-over-budget-ledger")
    v = opt.merge_engine(opt.normalize_verdict(_verdict(clash)), ENGINE)
    assert [(f["id"], f["origin"]) for f in v["findings"]] == [
        ("budget-over-budget-ledger", "engine")
    ]


async def test_check_runs_for_every_plan_version_and_reaches_the_final_verdict():
    seen = []

    def check(itin):
        tag = itin["days"][0]["slots"][0]["activity"].split()[0]
        seen.append(tag)
        return (
            ENGINE
            if tag == "v1"
            else {"findings": [], "budget_check": {"verdict": "within"}}
        )

    stress = _Script(
        _verdict(HIGH_LATE, score=10),
        _verdict(
            LOW, score=10, resolved=[{"id": HIGH_LATE["id"], "resolution": "Moved."}]
        ),
    )
    out = await opt.optimize(_itin("v1"), stress, _Script(_itin("v2")), check=check)
    assert seen == ["v1", "v2"]
    assert out.revised and out.stress["budget_check"] == {"verdict": "within"}
    assert (
        len(out.stress["findings"]) == 1
        and out.stress["findings"][0]["severity"] == "low"
    )
    assert out.stress["score"] == 97


async def test_a_failing_check_never_costs_the_audit():
    def check(_itin):
        raise RuntimeError("boom")

    out = await opt.optimize(
        _itin("v1"), _Script(_verdict(MED)), _Script(), check=check
    )
    assert [f["severity"] for f in out.stress["findings"]] == ["medium"]
    assert "budget_check" not in out.stress


async def test_engine_budget_finding_is_medium_and_starts_no_revision():
    revise = _Script()
    out = await opt.optimize(
        _itin("v1"), _Script(_verdict(LOW)), revise, check=lambda _i: ENGINE
    )
    assert revise.calls == []
    assert [f["severity"] for f in out.stress["findings"]] == ["medium", "low"]
    assert out.stress["findings"][0].get("unresolved") is None


async def test_search_stream_carries_the_rule_based_budget_check(monkeypatch):
    """End to end through the orchestrator: the reviewing agent gets the
    hotels (so its cost check can price the stay), and the final verdict has
    the budget check and its finding beside the agent's own."""
    monkeypatch.setattr(settings, "place_facts_enabled", False)
    orch = _orchestrator(_itin("v1"), _verdict(LOW, score=5, overall="red"))
    orch.flights = _Fake(
        {"results": [{"price_usd": 2500.0, "outbound": {"airline": "X"}}]}
    )
    orch.hotels = _Fake({"results": [{"name": "H", "price_per_night_usd": 300.0}]})
    events = await _events(orch, _req(budget_usd=3000, num_travelers=1))
    stress = next(e for e in events if e["type"] == "stress_test")["data"]
    assert orch.stress_test.calls[0]["hotels"]["results"][0]["name"] == "H"
    # 2,500 + 300 x 3 nights = 3,400 against 3,000
    assert stress["budget_check"]["verdict"] == "may_be_over"
    assert stress["budget_check"]["lo"] == 3400.0
    by = {f["id"]: f for f in stress["findings"]}
    assert by["budget-over-budget-ledger"]["origin"] == "engine"
    assert stress["score"] == 100 - 8 - 3 and stress["overall"] == "green"
    assert "verification" not in stress


async def test_search_stream_without_a_budget_has_no_budget_check(monkeypatch):
    monkeypatch.setattr(settings, "place_facts_enabled", False)
    orch = _orchestrator(_itin("v1"), _verdict(LOW))
    events = await _events(orch, _req(budget_usd=None))
    stress = next(e for e in events if e["type"] == "stress_test")["data"]
    assert "budget_check" not in stress
    assert all(f["origin"] == "agent" for f in stress["findings"])


# ── Review until no plan fault is left ──────────────────────────────────


def _fault(n: int, **kw) -> dict:
    return {
        "id": f"timing-fault-{n}",
        "severity": "high",
        "category": "timing",
        "title": f"Fault {n}",
        "detail": f"Fault {n} in the plan.",
        "suggestion": f"Fix fault {n}.",
        "actionable_in_itinerary": True,
        **kw,
    }


HIGH_STORM = {
    "id": "weather-typhoon-season",
    "severity": "high",
    "category": "weather",
    "title": "The whole trip falls in typhoon season",
    "detail": "Typhoons close airports here in early September.",
    "suggestion": "Buy insurance that covers weather cancellation before booking.",
    "actionable_in_itinerary": False,
}


def _plan(*days) -> dict:
    """An itinerary from ``("morning Louvre", "afternoon Orsay")`` tuples."""
    return {
        "days": [
            {
                "day_number": n,
                "date": f"2026-11-0{n}",
                "slots": [
                    {
                        "time_of_day": slot.split(" ", 1)[0],
                        "activity": slot.split(" ", 1)[1],
                        "start_time": "09:00",
                        "end_time": "11:00",
                        "transit_from_prev": {"minutes": 12, "mode": "walk"},
                    }
                    for slot in slots
                ],
            }
            for n, slots in enumerate(days, start=1)
        ]
    }


def _slots(itinerary: dict) -> list[list[str]]:
    return [
        [f"{s['time_of_day']} {s['activity']}" for s in d["slots"]]
        for d in itinerary["days"]
    ]


async def test_converges_in_as_many_rounds_as_it_takes():
    """Four faults, one fixed per round: the old cap of two would have left
    two on the screen."""
    faults = [_fault(n) for n in range(1, 5)]
    stress = _Script(
        _verdict(*faults),
        _verdict(*faults[1:], resolved=[{"id": faults[0]["id"], "resolution": "1"}]),
        _verdict(*faults[2:], resolved=[{"id": faults[1]["id"], "resolution": "2"}]),
        _verdict(*faults[3:], resolved=[{"id": faults[2]["id"], "resolution": "3"}]),
        _verdict(LOW, resolved=[{"id": faults[3]["id"], "resolution": "4"}]),
    )
    revise = _Script(*[_itin(f"v{n}") for n in range(2, 6)])
    seen: list[dict] = []
    out = await opt.optimize(_itin("v1"), stress, revise, on_progress=seen.append)
    s = out.stress
    assert len(revise.calls) == 4 and len(stress.calls) == 5
    assert s["rounds"] == 4 and s["revisions"] == 4 and s["iterations"] == 5
    assert s["resolved"] is True and s["stop_reason"] == "clean"
    assert [f for f in s["findings"] if f["severity"] == "high"] == []
    assert [m["id"] for m in s["mitigated"]] == [f["id"] for f in faults]
    assert out.itinerary["days"][0]["slots"][0]["activity"] == "v5 0"
    # every model call of a round was announced, with what it works on
    assert [(e["phase"], e["round"], e["high"]) for e in seen] == [
        ("revising", 1, 4),
        ("checking", 1, 4),
        ("revising", 2, 3),
        ("checking", 2, 3),
        ("revising", 3, 2),
        ("checking", 3, 2),
        ("revising", 4, 1),
        ("checking", 4, 1),
    ]
    assert {e["max_rounds"] for e in seen} == {opt.MAX_ROUNDS}
    # each revision was given every fault still open, with the auditor's fix
    assert [len(c[1]) for c in revise.calls] == [4, 3, 2, 1]
    assert revise.calls[0][1][0]["suggestion"] == "Fix fault 1."


async def test_a_clean_plan_costs_exactly_one_audit():
    stress, revise = _Script(_verdict(MED, LOW)), _Script()
    seen: list[dict] = []
    out = await opt.optimize(_itin("v1"), stress, revise, on_progress=seen.append)
    assert len(stress.calls) == 1 and revise.calls == [] and seen == []
    s = out.stress
    assert s["rounds"] == 0 and s["resolved"] is True and s["stop_reason"] == "clean"
    assert s["fallback"] is False and out.revised is False


async def test_stops_when_two_rounds_running_leave_the_same_faults():
    """The revisions are kept (no worse) but fix nothing: two such rounds
    end the loop, however many rounds are allowed."""
    same = _verdict(_fault(1), LOW)
    stress = _Script(same, same, same, same)
    revise = _Script(_itin("v2"), _itin("v3"), _itin("v4"))
    out = await opt.optimize(_itin("v1"), stress, revise, max_rounds=9)
    assert len(revise.calls) == 2 and len(stress.calls) == 3
    s = out.stress
    assert s["stop_reason"] == "no_progress" and s["resolved"] is False
    assert s["rounds"] == 2 and s["max_rounds"] == 9
    assert [f["id"] for f in s["findings"] if f.get("unresolved")] == ["timing-fault-1"]


async def test_progress_resets_the_no_progress_count():
    """stalled, fixed one, stalled, fixed the other: never two in a row."""
    a, b = _fault(1), _fault(2)
    both = _verdict(a, b)
    stress = _Script(
        both,
        both,
        _verdict(b, resolved=[{"id": a["id"], "resolution": "a"}]),
        _verdict(b),
        _verdict(LOW, resolved=[{"id": b["id"], "resolution": "b"}]),
    )
    revise = _Script(*[_itin(f"v{n}") for n in range(2, 6)])
    out = await opt.optimize(_itin("v1"), stress, revise)
    assert out.stress["resolved"] is True and out.stress["rounds"] == 4


async def test_stops_at_the_time_budget():
    stress = _Script(_verdict(_fault(1)), _verdict(_fault(1)), delay=0.05)
    revise = _Script(_itin("v2"), _itin("v3"), delay=0.05)
    out = await opt.optimize(
        _itin("v1"),
        stress,
        revise,
        total_budget=0.2,
        min_round_seconds=0.1,
        fallback=False,
    )
    s = out.stress
    assert s["stop_reason"] == "time" and s["resolved"] is False
    assert s["rounds"] == 1 and len(revise.calls) == 1
    assert s["findings"][0]["unresolved"] is True


async def test_a_new_high_introduced_by_a_revision_is_fixed_in_a_later_round():
    a, b = _fault(1), _fault(2)
    stress = _Script(
        _verdict(a),
        # the revision fixed A and broke B: no worse (one fault, same score)
        _verdict(b, resolved=[{"id": a["id"], "resolution": "A fixed."}]),
        _verdict(LOW, resolved=[{"id": b["id"], "resolution": "B fixed."}]),
    )
    revise = _Script(_itin("v2"), _itin("v3"))
    out = await opt.optimize(_itin("v1"), stress, revise)
    s = out.stress
    assert s["resolved"] is True and s["rounds"] == 2 and s["revisions"] == 2
    assert [m["id"] for m in s["mitigated"]] == [a["id"], b["id"]]
    assert [f["id"] for f in revise.calls[1][1]] == [b["id"]]
    assert out.itinerary["days"][0]["slots"][0]["activity"] == "v3 0"


async def test_a_fault_that_comes_back_is_not_listed_as_fixed():
    a = _fault(1)
    stress = _Script(
        _verdict(a, _fault(2)),
        _verdict(_fault(2), resolved=[{"id": a["id"], "resolution": "A fixed."}]),
        _verdict(a, resolved=[{"id": "timing-fault-2", "resolution": "B fixed."}]),
    )
    out = await opt.optimize(
        _itin("v1"), stress, _Script(_itin("v2"), _itin("v3")), max_rounds=2
    )
    s = out.stress
    assert [m["id"] for m in s["mitigated"]] == ["timing-fault-2"]
    assert [f["id"] for f in s["findings"] if f.get("unresolved")] == [a["id"]]


# ── Advisories: what only the traveller can act on ──────────────────────


@pytest.mark.parametrize(
    "finding,expected",
    [
        # documents are never a plan fault, whatever the agent says
        (dict(HIGH_VISA, actionable_in_itinerary=True), False),
        (HIGH_VISA, False),
        # pacing is nothing but the plan
        (dict(HIGH_PACE, actionable_in_itinerary=False), True),
        # elsewhere the agent's answer counts, and no answer means "fix it"
        (HIGH_STORM, False),
        (dict(HIGH_STORM, actionable_in_itinerary=True), True),
        (HIGH_LATE, True),
        (dict(HIGH_LATE, actionable_in_itinerary="no"), True),
    ],
)
def test_the_class_of_a_finding_is_decided_by_the_server(finding, expected):
    out = opt.normalize_verdict(_verdict(finding))["findings"][0]
    assert out["actionable_in_itinerary"] is expected


def test_an_engine_finding_goes_by_its_code_never_by_a_flag():
    engine = {
        "findings": [
            {
                "id": "budget-over-budget-ledger",
                "severity": "high",
                "category": "budget",
                "code": "over_budget",
                "certainty": "clashes",
                "title": "The trip costs more than your budget",
                "detail": "d",
                "actionable_in_itinerary": True,
            }
        ]
    }
    merged = opt.merge_engine(opt.normalize_verdict(_verdict(LOW)), engine)
    over = next(f for f in merged["findings"] if f["origin"] == "engine")
    assert over["actionable_in_itinerary"] is False
    assert opt.plan_faults(merged) == [] and opt.advisories(merged) == [over]


async def test_an_advisory_costs_no_round_and_is_never_dropped():
    stress, revise = _Script(_verdict(HIGH_VISA, HIGH_STORM, LOW)), _Script()
    out = await opt.optimize(_itin("v1"), stress, revise)
    assert len(stress.calls) == 1 and revise.calls == []
    s = out.stress
    assert s["resolved"] is True and s["stop_reason"] == "clean" and s["rounds"] == 0
    highs = [f for f in s["findings"] if f["severity"] == "high"]
    assert {f["id"] for f in highs} == {
        "visa-visa-processing-too-slow",
        HIGH_STORM["id"],
    }
    # `advisory` for clients that know it, `unresolved` for those that do not
    assert all(f["advisory"] is True and f["unresolved"] is True for f in highs)
    assert all(f["suggestion"] for f in highs)
    # a real risk to the trip still costs what a high finding costs
    assert s["score"] == 100 - 20 - 20 - 3 and s["overall"] == "red"


async def test_plan_faults_are_fixed_and_the_advisory_stays():
    stress = _Script(
        _verdict(HIGH_VISA, HIGH_LATE),
        _verdict(HIGH_VISA, resolved=[{"id": HIGH_LATE["id"], "resolution": "Moved."}]),
    )
    revise = _Script(_itin("v2"))
    out = await opt.optimize(_itin("v1"), stress, revise)
    s = out.stress
    # the revision was asked to fix the plan fault only
    assert [f["id"] for f in revise.calls[0][1]] == [HIGH_LATE["id"]]
    assert s["resolved"] is True and s["revisions"] == 1
    assert [m["id"] for m in s["mitigated"]] == [HIGH_LATE["id"]]
    left = [f for f in s["findings"] if f["severity"] == "high"]
    assert len(left) == 1 and left[0]["advisory"] is True
    assert left[0]["category"] == "visa"


async def test_a_fixed_fault_is_credited_without_a_resolved_list_despite_advisories():
    stress = _Script(_verdict(HIGH_VISA, HIGH_LATE), _verdict(HIGH_VISA))
    out = await opt.optimize(_itin("v1"), stress, _Script(_itin("v2")))
    assert [m["id"] for m in out.stress["mitigated"]] == [HIGH_LATE["id"]]


async def test_a_plan_fault_cannot_be_renamed_an_advisory_to_end_the_loop():
    relabelled = dict(HIGH_LATE, actionable_in_itinerary=False)
    stress = _Script(_verdict(HIGH_LATE), _verdict(relabelled), _verdict(relabelled))
    out = await opt.optimize(_itin("v1"), stress, _Script(_itin("v2"), _itin("v3")))
    s = out.stress
    assert s["resolved"] is False and s["stop_reason"] == "no_progress"
    left = s["findings"][0]
    assert left["actionable_in_itinerary"] is True and "advisory" not in left


async def test_kept_only_if_no_worse_still_holds_over_many_rounds():
    """Every attempt removes the fault but lowers the score: none is kept."""
    worse = _verdict(MED, MED, MED, MED)  # 68, against 80 with the fault
    stress = _Script(_verdict(_fault(1)), _verdict(_fault(1), MED, MED, MED))
    v1 = _itin("v1")
    out = await opt.optimize(v1, stress, _Script(_itin("v2"), _itin("v3")))
    assert out.itinerary is v1 and out.stress["revisions"] == 0
    assert out.stress["score"] == 80
    # fewer plan faults wins even at a lower score, as before
    out = await opt.optimize(
        v1, _Script(_verdict(_fault(1)), worse), _Script(_itin("v2"))
    )
    assert out.revised is True and out.stress["score"] == 68


async def test_the_spend_cap_ends_the_review_at_once():
    capped = {"error": "AI limit reached", "error_code": "ai_limit"}
    revise = _Script(capped)
    out = await opt.optimize(_itin("v1"), _Script(_verdict(_fault(1))), revise)
    assert len(revise.calls) == 1 and out.stress["stop_reason"] == "ai_limit"
    assert out.stress["resolved"] is False

    stress = _Script(_verdict(_fault(1)), capped)
    revise = _Script(_itin("v2"))
    out = await opt.optimize(_itin("v1"), stress, revise)
    assert len(stress.calls) == 2 and len(revise.calls) == 1
    assert out.stress["stop_reason"] == "ai_limit" and out.revised is False


async def test_settings_bound_the_rounds_and_the_budget(monkeypatch):
    monkeypatch.setattr(settings, "itinerary_max_revisions", 1)
    monkeypatch.setattr(settings, "itinerary_review_budget_s", 120)
    assert opt.configured_max_rounds() == 1 and opt.configured_budget() == 120
    assert opt.outer_deadline() == 120 + opt.FALLBACK_AUDIT_SECONDS + 10
    stress = _Script(_verdict(_fault(1), _fault(2)), _verdict(_fault(2)))
    revise = _Script(_itin("v2"), _itin("v3"))
    out = await opt.optimize(_itin("v1"), stress, revise)
    assert len(revise.calls) == 1
    assert out.stress["max_rounds"] == 1 and out.stress["stop_reason"] == "cap"

    # 0 = audit only: one call, the fault reported as an open issue
    monkeypatch.setattr(settings, "itinerary_max_revisions", 0)
    stress, revise = _Script(_verdict(_fault(1))), _Script()
    out = await opt.optimize(_itin("v1"), stress, revise)
    assert len(stress.calls) == 1 and revise.calls == []
    assert out.stress["stop_reason"] == "audit_only"
    assert out.stress["resolved"] is False

    # nonsense is clamped, never obeyed
    monkeypatch.setattr(settings, "itinerary_max_revisions", 500)
    monkeypatch.setattr(settings, "itinerary_review_budget_s", 1)
    assert opt.configured_max_rounds() == 12 and opt.configured_budget() == 30


# ── The rule-based fixes (last resort) ──────────────────────────────────


def test_fix_moves_a_slot_to_a_free_part_of_the_named_day():
    plan = _plan(("morning Louvre", "afternoon Orsay"), ("afternoon Montmartre",))
    fault = _fault(
        1, day_number=1, fix={"action": "move", "activity": " louvre ", "to_day": 2}
    )
    fixed, applied = fixes.apply(plan, [fault])
    assert _slots(fixed) == [
        ["afternoon Orsay"],
        ["morning Louvre", "afternoon Montmartre"],
    ]
    assert applied == {
        fault["id"]: {"code": "moved", "activity": "Louvre", "from_day": 1, "to_day": 2}
    }
    moved = fixed["days"][1]["slots"][0]
    # times and travel worked out for the old place in the day are gone
    assert "start_time" not in moved and "transit_from_prev" not in moved
    assert all("transit_from_prev" not in s for d in fixed["days"] for s in d["slots"])
    assert fixed["revision_notes"] == [
        {"id": fault["id"], "change": "Moved “Louvre” from Day 1 to Day 2."}
    ]
    # the plan that was given is untouched
    assert _slots(plan)[0] == ["morning Louvre", "afternoon Orsay"]


def test_fix_swaps_when_the_target_day_is_full():
    plan = _plan(
        ("morning Louvre", "afternoon Orsay", "evening Cruise"),
        ("morning Versailles", "afternoon Montmartre", "evening Jazz"),
    )
    fault = _fault(1, fix={"action": "move", "activity": "Louvre", "to_day": 2})
    fixed, applied = fixes.apply(plan, [fault])
    assert _slots(fixed) == [
        ["morning Versailles", "afternoon Orsay", "evening Cruise"],
        ["morning Louvre", "afternoon Montmartre", "evening Jazz"],
    ]
    assert applied[fault["id"]]["code"] == "swapped"
    assert applied[fault["id"]]["with_activity"] == "Versailles"


def test_fix_removes_only_when_the_auditor_says_remove():
    plan = _plan(("morning Louvre", "afternoon Orsay"), ("morning Versailles",))
    fault = _fault(1, fix={"action": "remove", "activity": "Orsay"})
    fixed, applied = fixes.apply(plan, [fault])
    assert _slots(fixed) == [["morning Louvre"], ["morning Versailles"]]
    assert applied[fault["id"]] == {
        "code": "removed",
        "activity": "Orsay",
        "from_day": 1,
    }


@pytest.mark.parametrize(
    "fix",
    [
        None,
        "move the Louvre",
        {"action": "rebuild", "activity": "Louvre"},
        {"action": "move", "activity": "Louvre"},  # no day
        {"action": "move", "activity": "Louvre", "to_day": 9},  # no such day
        {"action": "move", "activity": "Louvre", "to_day": 1},  # same day
        {"action": "move", "activity": "Pantheon", "to_day": 2},  # no such slot
        {"action": "remove", "activity": "Cafe"},  # two slots match: a guess
        {"action": "remove", "activity": "Arrive and check in at the hotel"},
        {"action": "remove", "activity": "Sainte-Chapelle"},  # the traveller's
    ],
)
def test_fix_never_guesses_and_never_touches_what_it_must_not(fix):
    plan = _plan(
        (
            "morning Arrive and check in at the hotel",
            "afternoon Louvre",
            "evening Cafe",
        ),
        ("morning Sainte-Chapelle", "evening Cafe"),
    )
    plan["days"][1]["slots"][0]["from_link"] = True
    assert fixes.apply(plan, [_fault(1, fix=fix)]) == (None, {})


def test_fix_keeps_a_move_inside_one_city():
    plan = _plan(("morning Louvre",), ("morning Duomo",))
    plan["days"][0]["city"], plan["days"][1]["city"] = "Paris", "Milan"
    fault = _fault(1, fix={"action": "move", "activity": "Louvre", "to_day": 2})
    assert fixes.apply(plan, [fault]) == (None, {})


async def test_a_fault_the_model_left_is_fixed_by_rule_and_audited_again():
    plan = _plan(("morning Louvre", "afternoon Orsay"), ("afternoon Montmartre",))
    fault = _fault(
        1, day_number=1, fix={"action": "move", "activity": "Louvre", "to_day": 2}
    )
    stress = _Script(
        _verdict(fault),
        _verdict(fault),  # round 1: kept, fixes nothing
        _verdict(fault),  # round 2: the same → no progress
        _verdict(LOW),  # the audit of the rule-based fix
    )
    revise = _Script(plan, plan)
    seen: list[dict] = []
    out = await opt.optimize(plan, stress, revise, on_progress=seen.append)
    s = out.stress
    assert len(stress.calls) == 4 and seen[-1]["phase"] == "fallback"
    assert s["fallback"] is True and s["resolved"] is True
    assert s["stop_reason"] == "clean"
    assert _slots(out.itinerary)[1] == ["morning Louvre", "afternoon Montmartre"]
    assert s["mitigated"] == [
        {
            "id": fault["id"],
            "title": "Fault 1",
            "severity": "high",
            "resolution": "Moved “Louvre” from Day 1 to Day 2.",
            "fix": {"code": "moved", "activity": "Louvre", "from_day": 1, "to_day": 2},
        }
    ]
    assert (
        "Moved “Louvre” from Day 1 to Day 2."
        in out.itinerary["optimization"]["changes"]
    )


async def test_a_rule_based_fix_that_does_not_help_is_not_kept():
    plan = _plan(("morning Louvre", "afternoon Orsay"), ("afternoon Montmartre",))
    fault = _fault(1, fix={"action": "move", "activity": "Louvre", "to_day": 2})
    worse = _verdict(fault, _fault(2))
    stress = _Script(_verdict(fault), worse)
    out = await opt.optimize(plan, stress, _Script(), max_rounds=0)
    s = out.stress
    assert len(stress.calls) == 2 and out.itinerary is plan
    assert s["fallback"] is False and s["resolved"] is False
    # the plan is never shown as clean when it is not
    assert [f["id"] for f in s["findings"] if f.get("unresolved")] == [fault["id"]]
    assert "advisory" not in s["findings"][0]


async def test_the_rule_based_fixes_can_be_switched_off(monkeypatch):
    monkeypatch.setattr(settings, "itinerary_fallback_fixes_enabled", False)
    plan = _plan(("morning Louvre",), ("afternoon Montmartre",))
    fault = _fault(1, fix={"action": "move", "activity": "Louvre", "to_day": 2})
    stress = _Script(_verdict(fault))
    out = await opt.optimize(plan, stress, _Script(), max_rounds=0)
    assert len(stress.calls) == 1 and out.stress["resolved"] is False


# ── The stream and the Re-check route ───────────────────────────────────


async def test_stream_announces_each_round_in_order(monkeypatch):
    monkeypatch.setattr(settings, "place_facts_enabled", False)
    a, b = _fault(1), _fault(2)
    audits = iter(
        [
            _verdict(a, b),
            _verdict(b, resolved=[{"id": a["id"], "resolution": "A."}]),
            _verdict(LOW, resolved=[{"id": b["id"], "resolution": "B."}]),
        ]
    )
    drafts = iter([_itin("v1"), _itin("v2"), _itin("v3")])
    orch = _orchestrator(lambda kw: next(drafts), lambda kw: next(audits))
    events = await _events(orch, _req())
    seq = [
        e
        for e in events
        if e["type"] in ("itinerary", "stress_test")
        or (e["type"] == "agent_status" and e.get("agent") == "stress_test")
    ]
    shape = [
        (e["type"], e.get("phase"), e.get("round"), e.get("high"))
        for e in seq
        if e.get("status") != "done"
    ]
    assert shape == [
        ("itinerary", None, None, None),  # v1, shown at once
        ("agent_status", None, None, None),  # the review starts
        ("agent_status", "revising", 1, 2),
        ("agent_status", "checking", 1, 2),
        ("agent_status", "revising", 2, 1),
        ("agent_status", "checking", 2, 1),
        ("itinerary", None, None, None),  # the plan that passed
        ("stress_test", None, None, None),
    ]
    assert all(
        e["max_rounds"] == opt.MAX_ROUNDS and e["status"] == "searching"
        for e in seq
        if e.get("phase")
    )
    final = seq[-1]["data"]
    assert final["resolved"] is True and final["rounds"] == 2
    assert seq[-2]["data"]["days"][0]["slots"][0]["activity"] == "v3 0"


def test_recheck_route_audits_once_and_never_rewrites_the_plan(client, monkeypatch):
    calls = []

    async def audit(self, request, **kw):
        calls.append(kw)
        return opt.normalize_verdict(_verdict(HIGH_VISA, HIGH_LATE, MED))

    async def never(self, *a, **k):
        raise AssertionError("a re-check must not revise the traveller's edit")

    monkeypatch.setattr(StressTestAgent, "run", audit)
    monkeypatch.setattr(ItineraryAgent, "run", never)
    body = {
        "origin": "New York",
        "destination": "Tokyo, Japan",
        "departure_date": "2027-04-01",
        "return_date": "2027-04-08",
        "nationality": "American",
        "itinerary": _itin("mine"),
    }
    r = client.post("/api/stress-test", json=body)
    assert r.status_code == 200 and len(calls) == 1
    assert calls[0]["fares_fresh"] is False
    s = r.json()
    # the same shape, classes and score as a search's final verdict
    assert s["mitigated"] == [] and s["iterations"] == 1 and s["rounds"] == 0
    assert s["resolved"] is False and s["stop_reason"] == "audit_only"
    by_id = {f["id"]: f for f in s["findings"]}
    assert by_id[HIGH_LATE["id"]]["unresolved"] is True
    assert "advisory" not in by_id[HIGH_LATE["id"]]
    assert by_id["visa-visa-processing-too-slow"]["advisory"] is True
    assert s["score"] == 100 - 20 - 20 - 8


# ── The prompts that make a round converge ──────────────────────────────


def test_recheck_prompt_names_targets_and_keeps_other_ids():
    block = StressTestAgent.recheck_block(
        [
            dict(_fault(1), targeted=True),
            dict(HIGH_STORM, targeted=False),
            {
                "id": "pacing-x",
                "severity": "medium",
                "title": "Busy",
                "targeted": False,
            },
        ]
    )
    head, rest = block.split("The previous audit also reported these")
    assert "timing-fault-1" in head and HIGH_STORM["id"] not in head
    assert HIGH_STORM["id"] in rest and "pacing-x" in rest
    assert "under a new id" in block
    assert "report a NEW `high` finding only for a real fault" in block
    # callers that pass only the high findings (no marks) work as before
    plain = StressTestAgent.recheck_block([_fault(1)])
    assert "timing-fault-1" in plain and "also reported" not in plain
    assert StressTestAgent.recheck_block([dict(HIGH_STORM, targeted=False)]) == ""


def test_revision_prompt_lists_every_fault_and_what_the_last_attempt_broke():
    block = revision_block(
        [_fault(1, day_number=2), _fault(2), dict(_fault(3), avoid=True)], _itin("v1")
    )
    must, rest = block.split("An earlier attempt at this revision was rejected")
    assert "timing-fault-1" in must and "Fix fault 1." in must
    assert "timing-fault-2" in must and "Fault 3 in the plan." not in must
    assert "Fault 3 in the plan." in rest
    assert revision_block([dict(_fault(3), avoid=True)], _itin("v1")) == ""


def test_the_auditor_is_told_the_rules_of_the_loop():
    from app.agents.loader import load_agent_definition

    prompt = load_agent_definition(settings.agents_dir, "stress_test").system_prompt
    assert "actionable_in_itinerary" in prompt and '"fix"' in prompt
    assert "Never report a fixed problem again under a new `id`" in prompt
