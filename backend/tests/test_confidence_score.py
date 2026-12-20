"""Travel-Ease (confidence) score: weights, explainability, personalisation,
backward-compatibility and multi-destination + cumulative scoring.

Requests are built with ``model_construct`` so the IATA-resolving validator
(which would hit the airports DB / web) is skipped, exactly as
``test_static_lookups`` does.
"""

from datetime import date

import pytest

from app.agents import static_results as s
from app.schemas.request import TravelSearchRequest

_WEIGHTS = s._CONFIDENCE_WEIGHTS
_SUBS = set(_WEIGHTS)


def _req(**kw) -> TravelSearchRequest:
    base = dict(
        origin="New York",
        destination="Tokyo, Japan",
        departure_date=date(2026, 5, 1),
        return_date=date(2026, 5, 8),  # 7-day trip
        nationality="American",
        budget_usd=3000,
    )
    base.update(kw)
    return TravelSearchRequest.model_construct(**base)


def _recompute_total(sub_scores: dict) -> int:
    return round(
        100
        * sum(
            sub_scores[k]["score"] / sub_scores[k]["max"] * sub_scores[k]["weight"]
            for k in sub_scores
        )
    )


# ── Weights & methodology ─────────────────────────────────────────────────────


def test_weights_sum_to_one():
    assert pytest.approx(sum(_WEIGHTS.values()), abs=1e-9) == 1.0


def test_weights_are_rebalanced_not_all_equal():
    # Safety dominates; English friendliness is the lightest moderator.
    assert len(set(_WEIGHTS.values())) > 1
    assert _WEIGHTS["safety"] == max(_WEIGHTS.values())
    assert _WEIGHTS["english_friendliness"] == min(_WEIGHTS.values())


def test_methodology_present_and_consistent():
    score = s.get_confidence_score(_req())
    meth = score["methodology"]
    assert isinstance(meth["summary"], str) and meth["summary"]
    assert "formula" in meth
    assert pytest.approx(sum(meth["weights"].values()), abs=1e-9) == 1.0
    assert set(meth["grades"]) == {"green", "amber", "red"}


def test_every_sub_has_weight_and_why():
    subs = s.get_confidence_score(_req())["sub_scores"]
    assert set(subs) == _SUBS
    for key, sub in subs.items():
        assert sub["weight"] == _WEIGHTS[key]
        assert isinstance(sub["why"], str) and sub["why"]
        assert "tip" in sub  # present (string or None)
        assert sub["max"] == 20


# ── Total / grade formula ─────────────────────────────────────────────────────


def test_total_in_range_and_reproducible():
    a = s.get_confidence_score(_req())
    b = s.get_confidence_score(_req())
    assert a == b  # pure / deterministic
    assert 0 <= a["total"] <= 100


def test_total_matches_weighted_formula():
    score = s.get_confidence_score(_req())
    assert score["total"] == _recompute_total(score["sub_scores"])


@pytest.mark.parametrize(
    ("destination", "budget", "expected_grade"),
    [
        ("Tokyo, Japan", 3000, "green"),  # very safe, good infra
        ("Myanmar", 150, "red"),  # low scores + a budget too tight for the trip
    ],
)
def test_grade_thresholds(destination, budget, expected_grade):
    score = s.get_confidence_score(_req(destination=destination, budget_usd=budget))
    assert score["grade"] == expected_grade
    t = score["total"]
    if expected_grade == "green":
        assert t >= 71
    elif expected_grade == "amber":
        assert 41 <= t <= 70
    else:
        assert t < 41


# ── Backward compatibility (single destination) ───────────────────────────────


def test_single_destination_backward_compatible_shape():
    score = s.get_confidence_score(_req())
    # Legacy top-level fields keep their meaning.
    assert score["destination"] == "Tokyo, Japan"
    assert score["grade"] in {"green", "amber", "red"}
    assert set(score["sub_scores"]) == _SUBS
    for sub in score["sub_scores"].values():
        assert {"score", "max", "label", "note"} <= set(sub)
    # New additive fields.
    assert len(score["destinations"]) == 1
    assert score["destinations"][0]["destination"] == "Tokyo, Japan"
    assert score["overall"] == {"total": score["total"], "grade": score["grade"]}
    assert score["unknown_destinations"] == []


def test_single_top_level_matches_only_destination():
    score = s.get_confidence_score(_req())
    only = score["destinations"][0]
    assert score["total"] == only["total"]
    assert score["grade"] == only["grade"]
    assert score["sub_scores"] == only["sub_scores"]


# ── Personalisation & actionable notes/tips ───────────────────────────────────


def test_visa_note_personalised_by_nationality():
    score = s.get_confidence_score(_req(destination="China", nationality="American"))
    visa = score["sub_scores"]["visa_ease"]
    assert "American" in visa["note"]
    # China is visa-required for Americans → an actionable, deterministic tip.
    assert visa["tip"] and "visa" in visa["tip"].lower()
    assert visa["score"] == 6


def test_visa_free_has_no_tip_and_mentions_stay():
    visa = s.get_confidence_score(_req())["sub_scores"]["visa_ease"]
    assert visa["score"] == 20
    assert "visa-free" in visa["note"].lower()
    assert "90 days" in visa["note"]
    assert visa["tip"] is None


def test_cost_note_uses_budget_and_days():
    score = s.get_confidence_score(_req(budget_usd=700))
    cost = score["sub_scores"]["cost_vs_budget"]
    assert "$" in cost["note"] and "day" in cost["note"]
    # $700 over a 7-day trip at ~$120/day Japan is tight → a tip appears.
    assert cost["tip"]


def test_cost_without_budget_is_neutral():
    score = s.get_confidence_score(_req(budget_usd=None))
    cost = score["sub_scores"]["cost_vs_budget"]
    assert cost["score"] == 12
    assert "budget" in cost["note"].lower()


# ── Multi-destination + cumulative ────────────────────────────────────────────


def _multi(destinations, nights=None, **kw):
    return _req(
        destination=destinations[-1],
        destinations=destinations,
        destination_nights=nights,
        **kw,
    )


def test_multi_destination_per_dest_and_overall():
    score = s.get_confidence_score(_multi(["Tokyo, Japan", "Bangkok, Thailand"]))
    names = [d["destination"] for d in score["destinations"]]
    assert names == ["Tokyo, Japan", "Bangkok, Thailand"]
    for d in score["destinations"]:
        assert 0 <= d["total"] <= 100
        assert set(d["sub_scores"]) == _SUBS
    # Top-level reflects the cumulative overall for old clients.
    assert score["total"] == score["overall"]["total"]
    assert score["grade"] == score["overall"]["grade"]
    assert score["destination"] == "2 destinations"
    # Simple mean (no nights) sits between the two per-destination totals.
    lo = min(d["total"] for d in score["destinations"])
    hi = max(d["total"] for d in score["destinations"])
    assert lo <= score["overall"]["total"] <= hi


def test_multi_overall_total_is_weighted_mean_of_totals():
    score = s.get_confidence_score(_multi(["Tokyo, Japan", "Mumbai, India"]))
    totals = [d["total"] for d in score["destinations"]]
    # Cumulative total is the (nights-)weighted mean of the per-destination
    # totals; with no nights given that is a simple mean.
    assert score["overall"]["total"] == round(sum(totals) / len(totals))
    # The rounded, displayed cumulative sub-scores reproduce it within rounding.
    assert abs(score["overall"]["total"] - _recompute_total(score["sub_scores"])) <= 1


def test_nights_weighting_shifts_overall():
    japan_heavy = s.get_confidence_score(
        _multi(["Tokyo, Japan", "Mumbai, India"], nights=[6, 1])
    )
    india_heavy = s.get_confidence_score(
        _multi(["Tokyo, Japan", "Mumbai, India"], nights=[1, 6])
    )
    # Japan scores far higher than India; weighting nights toward Japan must
    # produce a higher cumulative score.
    assert japan_heavy["overall"]["total"] > india_heavy["overall"]["total"]
    assert "nights-weighted" in japan_heavy["sub_scores"]["safety"]["note"]


def test_simple_mean_when_no_nights_given():
    score = s.get_confidence_score(_multi(["Tokyo, Japan", "Mumbai, India"]))
    totals = [d["total"] for d in score["destinations"]]
    assert score["overall"]["total"] == round(sum(totals) / len(totals))
    assert "nights-weighted" not in score["sub_scores"]["safety"]["note"]


# ── Unknown destinations ──────────────────────────────────────────────────────


def test_unknown_single_destination_returns_none():
    assert s.get_confidence_score(_req(destination="Zzxqvv")) is None


def test_multi_with_one_unknown_scores_the_rest():
    score = s.get_confidence_score(
        _multi(["Tokyo, Japan", "Zzxqvv", "Bangkok, Thailand"])
    )
    scored_names = [d["destination"] for d in score["destinations"]]
    assert scored_names == ["Tokyo, Japan", "Bangkok, Thailand"]
    assert score["unknown_destinations"] == ["Zzxqvv"]
    assert score["destination"] == "2 destinations"


def test_multi_all_unknown_returns_none():
    assert s.get_confidence_score(_multi(["Zzxqvv", "Qqwwzz"])) is None


def test_multi_with_single_resolved_names_that_destination():
    score = s.get_confidence_score(_multi(["Tokyo, Japan", "Zzxqvv"]))
    assert len(score["destinations"]) == 1
    assert score["destination"] == "Tokyo, Japan"
    assert score["unknown_destinations"] == ["Zzxqvv"]
