"""Adversarial itinerary optimisation: itinerary -> stress test -> revise on
HIGH findings -> re-check (services/itinerary_optimization.py + orchestrator).
All agents are stubs; nothing reaches a model."""

import asyncio
import copy
import json
from datetime import date
from unittest.mock import AsyncMock

import pytest

from app.agents.itinerary_agent import ItineraryAgent
from app.agents.stress_test_agent import StressTestAgent
from app.core.config import settings
from app.schemas.request import TravelSearchRequest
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
    assert [f["id"] for f in stress.calls[1][1]] == [HIGH_LATE["id"]]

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
    assert "resolved" not in s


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
        _verdict(HIGH_LATE, HIGH_VISA, score=40, overall="red"),
        _verdict(
            HIGH_VISA,
            MED,
            score=60,
            resolved=[{"id": HIGH_LATE["id"], "resolution": "Fixed."}],
        ),
        _verdict(HIGH_VISA, LOW, score=66),
        _verdict(LOW, score=95),  # never reached
    )
    revise = _Script(_itin("v2"), _itin("v3"), _itin("v4"))
    out = await opt.optimize(_itin("v1"), stress, revise)
    assert len(revise.calls) == 2 and len(stress.calls) == 3
    s = out.stress
    assert s["iterations"] == 3 and s["revisions"] == 2
    assert [m["id"] for m in s["mitigated"]] == [HIGH_LATE["id"]]
    visa = [f for f in s["findings"] if f["severity"] == "high"]
    assert len(visa) == 1 and visa[0]["unresolved"] is True
    assert s["findings"][0]["severity"] == "high"  # unresolved first
    assert out.itinerary["days"][0]["slots"][0]["activity"] == "v3 0"


async def test_worse_revision_is_rejected_and_audit_matches_shown_plan():
    first = _verdict(HIGH_LATE, score=60)
    stress = _Script(first, _verdict(HIGH_LATE, HIGH_VISA, score=40))
    v1 = _itin("v1")
    out = await opt.optimize(v1, stress, _Script(_itin("v2")))
    assert out.revised is False and out.itinerary is v1
    assert out.stress["iterations"] == 2 and out.stress["revisions"] == 0
    assert [f["id"] for f in out.stress["findings"]] == [HIGH_LATE["id"]]
    assert out.stress["findings"][0]["unresolved"] is True


@pytest.mark.parametrize(
    "bad",
    [{"error": "boom"}, {"days": []}, _itin("stub", days=1), RuntimeError("x")],
)
async def test_unusable_revision_keeps_the_audited_plan(bad):
    v1 = _itin("v1")
    stress = _Script(_verdict(HIGH_LATE, score=60))
    out = await opt.optimize(v1, stress, _Script(bad))
    assert out.itinerary is v1 and out.revised is False
    assert len(stress.calls) == 1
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


async def test_sync_run_uses_the_optimisation_loop(monkeypatch):
    monkeypatch.setattr(settings, "place_facts_enabled", False)

    def itinerary(kw):
        return _itin("v2" if kw.get("must_fix") else "v1")

    def stress(kw):
        if kw.get("prior_findings"):
            return _verdict(LOW, score=90)
        return _verdict(HIGH_VISA, score=60)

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
