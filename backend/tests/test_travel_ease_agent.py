"""Agentic Travel Ease agent: per-destination personalisation, visa grounding,
a self-critique pass, graceful fallback, and reuse of the unchanged scoring
algorithm (weights / formula / grades / cumulative) from ``static_results``.

The model is stubbed via ``agent.execute`` (AsyncMock); requests use
``model_construct`` to skip the IATA-resolving validator, as the other
agent/score tests do.
"""

from datetime import date
from unittest.mock import AsyncMock

import pytest

from app.agents import static_results as s
from app.agents.travel_ease_agent import _VISA_BANDS, TravelEaseAgent
from app.schemas.request import TravelSearchRequest

_SUBS = set(s._CONFIDENCE_WEIGHTS)


def _agent() -> TravelEaseAgent:
    # Non-existent dir → loader falls back to the project .agents/travel_ease.md
    return TravelEaseAgent("__nonexistent_agents_dir__")


def _req(**kw) -> TravelSearchRequest:
    base = dict(
        origin="New York",
        destination="Tokyo, Japan",
        departure_date=date(2026, 5, 1),
        return_date=date(2026, 5, 8),
        nationality="American",
        budget_usd=3000,
    )
    base.update(kw)
    return TravelSearchRequest.model_construct(**base)


def _subs(visa=15, safety=18, eng=8, cost=16, infra=19, note="specific reason"):
    vals = {
        "visa_ease": visa,
        "safety": safety,
        "english_friendliness": eng,
        "cost_vs_budget": cost,
        "tourist_infrastructure": infra,
    }
    return {
        k: {"score": v, "note": f"{k} {note}", "tip": None} for k, v in vals.items()
    }


def _draft(dest, **kw):
    return {"destinations": [{"destination": dest, "sub_scores": _subs(**kw)}]}


@pytest.mark.asyncio
async def test_single_destination_assembles_full_contract():
    agent = _agent()
    draft = _draft("Tokyo, Japan", safety=10)
    critique = _draft("Tokyo, Japan", safety=18)  # critique improves safety
    agent.execute = AsyncMock(side_effect=[draft, critique])

    out = await agent.run(_req(), visa={"requirement": {"visa_type": "visa-free"}})

    assert agent.execute.call_count == 2  # draft + self-critique
    assert out["destination"] == "Tokyo, Japan"
    assert set(out["sub_scores"]) == _SUBS
    for key, sub in out["sub_scores"].items():
        assert sub["max"] == 20
        assert sub["weight"] == s._CONFIDENCE_WEIGHTS[key]
        assert sub["why"] == s._CONFIDENCE_WHY[key]
        assert sub["label"] == s._CONFIDENCE_LABELS[key]
        assert 0 <= sub["score"] <= 20
    # Critique result is the one used (safety 18, not the draft's 10)
    assert out["sub_scores"]["safety"]["score"] == 18
    assert 0 <= out["total"] <= 100
    assert out["grade"] in {"green", "amber", "red"}
    assert len(out["destinations"]) == 1
    assert out["overall"]["total"] == out["total"]
    assert out["methodology"] == s._CONFIDENCE_METHODOLOGY
    assert out["unknown_destinations"] == []
    # Total matches the unchanged weighted formula over the assembled sub-scores
    raw = {k: out["sub_scores"][k]["score"] for k in _SUBS}
    assert out["total"] == s._weighted_total(raw)


@pytest.mark.asyncio
async def test_visa_ease_clamped_to_authoritative_band():
    agent = _agent()
    # Agent wrongly scores visa low; authoritative facts say visa-free
    draft = _draft("Tokyo, Japan", visa=3)
    agent.execute = AsyncMock(side_effect=[draft, draft])
    out = await agent.run(
        _req(), visa={"requirement": {"visa_type": "visa-free", "max_stay_days": 90}}
    )
    lo, hi = _VISA_BANDS["visa-free"]
    assert lo <= out["sub_scores"]["visa_ease"]["score"] <= hi


@pytest.mark.asyncio
async def test_visa_not_clamped_when_unknown():
    agent = _agent()
    draft = _draft("Tokyo, Japan", visa=7)
    agent.execute = AsyncMock(side_effect=[draft, draft])
    out = await agent.run(_req(), visa={"requirement": None})
    assert out["sub_scores"]["visa_ease"]["score"] == 7  # left as the agent scored


@pytest.mark.asyncio
async def test_multi_destination_distinct_and_cumulative():
    agent = _agent()
    multi = _req(
        destination="Mumbai, India",
        destinations=["Tokyo, Japan", "Mumbai, India"],
        destination_nights=[6, 1],
    )
    subs_tokyo = _subs(safety=19, cost=20, eng=8, infra=20, note="tokyo")
    subs_mumbai = _subs(safety=12, cost=20, eng=16, infra=13, note="mumbai")
    payload = {
        "destinations": [
            {"destination": "Tokyo, Japan", "sub_scores": subs_tokyo},
            {"destination": "Mumbai, India", "sub_scores": subs_mumbai},
        ]
    }
    agent.execute = AsyncMock(side_effect=[payload, payload])
    out = await agent.run(multi, visa={"requirement": {"visa_type": "e-visa"}})

    names = [d["destination"] for d in out["destinations"]]
    assert names == ["Tokyo, Japan", "Mumbai, India"]
    # Genuinely differentiated per destination (not copy-pasted)
    tok = out["destinations"][0]["sub_scores"]
    mum = out["destinations"][1]["sub_scores"]
    assert tok["safety"]["score"] != mum["safety"]["score"]
    assert tok["safety"]["note"] != mum["safety"]["note"]
    assert out["destination"] == "2 destinations"
    # Nights-weighted overall (6 vs 1) sits between the per-destination totals
    lo = min(d["total"] for d in out["destinations"])
    hi = max(d["total"] for d in out["destinations"])
    assert lo <= out["overall"]["total"] <= hi
    assert out["total"] == out["overall"]["total"]


@pytest.mark.asyncio
async def test_draft_error_returns_error_so_static_is_kept():
    agent = _agent()
    agent.execute = AsyncMock(return_value={"error": "boom"})
    out = await agent.run(_req(), visa={"requirement": {"visa_type": "visa-free"}})
    assert out.get("error")


@pytest.mark.asyncio
async def test_empty_destinations_returns_error():
    agent = _agent()
    agent.execute = AsyncMock(return_value={"destinations": []})
    out = await agent.run(_req())
    assert out.get("error")


@pytest.mark.asyncio
async def test_critique_failure_keeps_draft():
    agent = _agent()
    draft = _draft("Tokyo, Japan", safety=15)
    agent.execute = AsyncMock(side_effect=[draft, {"error": "critique failed"}])
    out = await agent.run(_req(), visa={"requirement": {"visa_type": "visa-free"}})
    assert out["sub_scores"]["safety"]["score"] == 15  # draft retained


@pytest.mark.asyncio
async def test_scores_clamped_and_junk_text_cleaned():
    agent = _agent()
    bad = {
        "destinations": [
            {
                "destination": "Tokyo, Japan",
                "sub_scores": {
                    "visa_ease": {"score": 99, "note": "ok", "tip": "null"},
                    "safety": {"score": -5, "note": "  ", "tip": "do this"},
                    "english_friendliness": {"score": "12", "note": "n/a", "tip": None},
                    "cost_vs_budget": {"score": 10, "note": "fine", "tip": None},
                    "tourist_infrastructure": {
                        "score": 15,
                        "note": "good",
                        "tip": None,
                    },
                },
            }
        ]
    }
    agent.execute = AsyncMock(side_effect=[bad, bad])
    out = await agent.run(_req(), visa={"requirement": None})
    subs = out["sub_scores"]
    assert subs["visa_ease"]["score"] == 20  # clamped from 99
    assert subs["safety"]["score"] == 0  # clamped from -5
    assert subs["english_friendliness"]["score"] == 12  # "12" coerced
    assert subs["visa_ease"]["tip"] is None  # "null" cleaned
    assert subs["safety"]["note"] is None  # blank cleaned
    assert subs["english_friendliness"]["note"] is None  # "n/a" cleaned


@pytest.mark.asyncio
async def test_single_city_name_mismatch_uses_positional_match():
    """Model reformats the name ("Tokyo" for "Tokyo, Japan") — the agentic
    scores must still be used (positional), not silently reverted to static."""
    agent = _agent()
    payload = {
        "destinations": [{"destination": "Tokyo", "sub_scores": _subs(safety=17)}]
    }
    agent.execute = AsyncMock(side_effect=[payload, payload])
    out = await agent.run(_req(), visa={"requirement": {"visa_type": "visa-free"}})
    assert out["destination"] == "Tokyo, Japan"  # requested name kept
    assert out["sub_scores"]["safety"]["score"] == 17  # agent score, not static


@pytest.mark.asyncio
@pytest.mark.parametrize("vt", ["Visa Free", "visa_free", "VISA-FREE", "visafree"])
async def test_visa_type_synonyms_and_spacing_still_clamp(vt):
    agent = _agent()
    draft = _draft("Tokyo, Japan", visa=3)
    agent.execute = AsyncMock(side_effect=[draft, draft])
    out = await agent.run(_req(), visa={"requirement": {"visa_type": vt}})
    lo, hi = _VISA_BANDS["visa-free"]
    assert lo <= out["sub_scores"]["visa_ease"]["score"] <= hi


@pytest.mark.asyncio
async def test_visa_error_dict_no_clamp_no_crash():
    agent = _agent()
    draft = _draft("Tokyo, Japan", visa=7)
    agent.execute = AsyncMock(side_effect=[draft, draft])
    out = await agent.run(_req(), visa={"error": "visa agent failed"})
    assert out["sub_scores"]["visa_ease"]["score"] == 7  # ungrounded, not clamped


@pytest.mark.asyncio
async def test_no_budget_cost_defaults_to_12_when_omitted():
    agent = _agent()
    # Agent omits cost_vs_budget entirely
    subs = _subs()
    del subs["cost_vs_budget"]
    payload = {"destinations": [{"destination": "Tokyo, Japan", "sub_scores": subs}]}
    agent.execute = AsyncMock(side_effect=[payload, payload])
    out = await agent.run(_req(budget_usd=None), visa={"requirement": None})
    assert out["sub_scores"]["cost_vs_budget"]["score"] == 12


@pytest.mark.asyncio
async def test_unmatched_unknown_city_without_baseline_errors():
    """Single-city unknown destination, agent output can't be matched by name
    or position (count mismatch) and there's no static baseline → error, so the
    orchestrator keeps the static (here: none) and never sends a broken score."""
    agent = _agent()
    # 2 agent entries for 1 requested dest → positional disabled; names differ;
    # "Zzxqvv" is not in the static table → no baseline.
    payload = {
        "destinations": [
            {"destination": "Aaa", "sub_scores": _subs()},
            {"destination": "Bbb", "sub_scores": _subs()},
        ]
    }
    agent.execute = AsyncMock(side_effect=[payload, payload])
    out = await agent.run(_req(destination="Zzxqvv"), visa={"requirement": None})
    assert out.get("error")


@pytest.mark.asyncio
async def test_missing_destination_falls_back_to_static_when_known():
    agent = _agent()
    multi = _req(
        destination="Bangkok, Thailand",
        destinations=["Tokyo, Japan", "Bangkok, Thailand"],
    )
    # Agent only scored Tokyo; Bangkok is in the static table → static fallback
    payload = {"destinations": [{"destination": "Tokyo, Japan", "sub_scores": _subs()}]}
    agent.execute = AsyncMock(side_effect=[payload, payload])
    out = await agent.run(multi, visa={"requirement": {"visa_type": "visa-free"}})
    names = [d["destination"] for d in out["destinations"]]
    assert "Tokyo, Japan" in names and "Bangkok, Thailand" in names
    assert out["unknown_destinations"] == []
