"""Open decision 12 of docs/Verification-Architecture.md: money wording that
claimed more than the app knows (the pricing chart, the "rough cost range",
"fits your budget"). Each test is a case where the old output was false or
could be read as a measured fact."""

import asyncio
import re
from datetime import date
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest

from app.agents import static_results as s
from app.agents.discovery_agent import DiscoveryAgent, _label_costs
from app.agents.pricing_advisor_agent import PricingAdvisorAgent, fares_per_person
from app.agents.travel_ease_agent import TravelEaseAgent
from app.core.config import settings
from app.schemas.request import DiscoveryRequest, TravelSearchRequest
from app.services import party
from app.services.compare import summarize_destination

AGENTS = Path(settings.agents_dir)


def _req(**kw) -> TravelSearchRequest:
    base = dict(
        origin="JFK",
        destination="Tokyo, Japan",
        departure_date=date(2027, 4, 1),
        return_date=date(2027, 4, 8),
        nationality="American",
        num_travelers=2,
        budget_usd=3000,
    )
    base.update(kw)
    return TravelSearchRequest(**base)


def _discover(**kw) -> DiscoveryRequest:
    base = dict(
        origin="New York",
        nationality="American",
        departure_date="2027-08-01",
        return_date="2027-08-08",
        budget_usd=3000,
        adults=2,
        children=1,
        seniors=0,
        infants=1,
    )
    base.update(kw)
    return DiscoveryRequest(**base)


# ── Surprise me: the cost range ──────────────────────────────────────────────


def test_discovery_budget_names_the_real_party():
    """The discovery request had no ``num_travelers``, so the prompt said the
    budget was for "the whole party of 1 traveller(s)" whatever the party."""
    req = _discover()
    assert req.num_travelers == 4
    assert party.budget_line(req) == (
        "$3000 total for the whole party of 4 traveller(s), whole trip"
    )
    assert _discover(adults=1, children=0, infants=0).num_travelers == 1
    # a computed property: not a request field, so cache keys and the wire stay as they were
    assert "num_travelers" not in req.model_dump()


def test_discovery_prompt_and_result_say_what_the_range_covers():
    agent = DiscoveryAgent.__new__(DiscoveryAgent)
    agent.execute = AsyncMock(
        return_value={
            "destinations": [
                {
                    "city": "Lisbon",
                    "country": "Portugal",
                    "estimated_cost_usd_low": 2800,
                    "estimated_cost_usd_high": 4400,
                    # a model must not be able to label its own figure
                    "cost_basis": "observed",
                    "cost_covers": "person",
                    "cost_travelers": 99,
                },
                "junk",
            ]
        }
    )
    out = asyncio.run(agent.run(_discover()))
    prompt = agent.execute.call_args.args[0]
    assert "whole party of 4 traveller(s)" in prompt
    assert "for ALL 4 traveller(s) together, flights included" in prompt
    assert "1 infant(s)" in prompt
    lisbon = out["destinations"][0]
    assert lisbon["cost_basis"] == "agent"
    assert lisbon["cost_covers"] == "party"
    assert lisbon["cost_travelers"] == 4
    # the figures themselves are passed through untouched
    assert (lisbon["estimated_cost_usd_low"], lisbon["estimated_cost_usd_high"]) == (
        2800,
        4400,
    )


@pytest.mark.parametrize("junk", [None, [], {"error": "x"}, {"destinations": "no"}])
def test_label_costs_never_raises_on_junk(junk):
    _label_costs(junk, 2)


# ── Pricing advisor: the chart and its label ─────────────────────────────────


def test_fares_are_averaged_per_person_whatever_their_source():
    """A live fare is the party's total; an AI fare is per person. Averaged as
    they came, four travellers made the "route price" look four times dearer."""
    flights = {
        "results": [
            {"price_usd": 2400, "live_fare": True},  # 600 each for 4
            {"price_usd": 800},  # AI-written, per person
            {"price_usd": None},
            {"price_usd": "tbd"},
            {"price_usd": True},
            {"price_usd": float("nan")},
            {"price_usd": 0},
            "junk",
        ]
    }
    assert fares_per_person(flights, 4) == {"avg": 700.0, "count": 2, "live": 1}
    # the old sum(prices) / len(prices) would have said 1600
    assert fares_per_person(flights, 1) == {"avg": 1600.0, "count": 2, "live": 1}
    assert fares_per_person({"results": []}, 2) is None
    assert fares_per_person(None, 2) is None
    assert fares_per_person({"results": "x"}, 2) is None


def test_pricing_prompt_states_the_unit_and_admits_no_history():
    agent = PricingAdvisorAgent(settings.agents_dir)
    agent.execute = AsyncMock(return_value={})
    flights = {"results": [{"price_usd": 2400, "live_fare": True}, {"price_usd": 800}]}
    with patch("app.services.crawler_client.configured", return_value=False):
        # the orchestrator's own average (1600, mixed units) is not what the model is told
        asyncio.run(agent.run(_req(num_travelers=4), flights=flights, avg_price=1600.0))
        prompt = agent.execute.call_args.args[0]
        assert "$700 USD per person" in prompt
        assert "1 live fare(s), 1 AI-written estimate(s)" in prompt
        assert "1600" not in prompt
        assert "no price history" in prompt
        assert "historical pricing patterns" not in prompt
        # a watch has no flights section: the caller's figure is used as before
        asyncio.run(agent.run(_req(), avg_price=480.0))
        assert "$480 USD" in agent.execute.call_args.args[0]
        asyncio.run(agent.run(_req()))
        assert "not available" in agent.execute.call_args.args[0]


def test_pricing_prompt_file_shows_no_measured_looking_figure():
    text = (AGENTS / "pricing_advisor.md").read_text()
    # the old example label taught the model to claim a measurement
    assert "above 90-day historical average" not in text
    assert "Based on historical pricing patterns from training data" not in text
    assert "NO price history" in text
    assert "NEVER a percentage" in text
    assert "not this route's price history" in text


# ── Travel Ease: the cost factor ─────────────────────────────────────────────


def test_travel_ease_cost_note_is_an_estimate_before_flights():
    """Old: "~$150/day typical all-in spend per person; your budget covers ~10
    days here". The budget must also pay for the flights, and the daily figure
    is our own reference estimate."""
    cost = s.get_confidence_score(_req())["sub_scores"]["cost_vs_budget"]
    note = cost["note"]
    assert "Our estimate" in note and "(not a quote)" in note
    assert "per person" in note
    assert "Before flights" in note
    assert "for 2 travellers" in note
    assert "covers" not in note and "fits" not in note.lower()
    # 3000 / 2 travellers / the table's daily figure for Tokyo
    daily = int(s.get_destination_daily_cost(_req()))
    assert f"about {int(1500 / daily)} such day" in note
    assert f"${daily}" in note


def test_travel_ease_cost_tip_does_not_state_a_verdict_as_fact():
    tight = s.get_confidence_score(_req(num_travelers=4, budget_usd=1200))
    tip = tight["sub_scores"]["cost_vs_budget"]["tip"]
    assert tip.startswith("By this estimate")
    assert "even before flights" in tip
    none = s.get_confidence_score(_req(budget_usd=None))["sub_scores"]["cost_vs_budget"]
    assert "Our estimate" in none["note"] and "(not a quote)" in none["note"]
    assert "by our estimate" in none["tip"]


def test_travel_ease_prompt_states_the_budget_like_every_agent():
    agent = TravelEaseAgent(settings.agents_dir)
    prompt = agent._build_prompt(_req(), ["Tokyo, Japan"], 7, "visa-free")
    assert party.budget_line(_req()) in prompt
    assert "per person per day" in prompt
    assert "before flights" in prompt
    assert "not provided" in agent._build_prompt(
        _req(budget_usd=None), ["Tokyo, Japan"], 7, "visa-free"
    )


# ── Compare: the budget verdict ──────────────────────────────────────────────


def test_compare_estimate_carries_the_amount_the_budget_was_compared_with():
    flights = {"results": [{"price_usd": 900, "source": "estimate"}]}
    hotels = {"results": [{"price_per_night_usd": 100, "star_rating": 3}]}
    out = summarize_destination(_req(), flights, hotels, None, None, None)
    est = out["estimate"]
    assert est["travelers"] == 2
    # per traveller × 2: the figure "over"/"under" was decided on
    assert est["party_total_usd"] == est["total_usd"] * 2
    assert est["budget_status"] == "over"
    assert est["party_total_usd"] > 3000 > est["total_usd"]
    solo = summarize_destination(
        _req(num_travelers=1), flights, hotels, None, None, None
    )["estimate"]
    assert solo["travelers"] == 1 and solo["party_total_usd"] == solo["total_usd"]
    nothing = summarize_destination(_req(), None, None, None, None, None)["estimate"]
    if nothing["total_usd"] is None:
        assert nothing["party_total_usd"] is None


# ── Every prompt that can write about money leaves the verdict to the app ────

_VERDICT_RULE = re.compile(r'say or imply that .{0,80}"fits"', re.I | re.S)


@pytest.mark.parametrize(
    "name",
    ["discovery", "chat", "chat-itinerary", "flights", "hotels", "travel_ease"],
)
def test_prompt_leaves_the_budget_verdict_to_the_app(name):
    text = (AGENTS / f"{name}.md").read_text()
    assert _VERDICT_RULE.search(text) or 'Never write that the trip "fits"' in text, (
        name
    )
    assert "budget verdict" in text or "verdict" in text, name


def test_prompt_examples_do_not_model_a_budget_claim():
    """An example is the strongest instruction a prompt gives."""
    discovery = (AGENTS / "discovery.md").read_text()
    assert "rough estimate labeled as such" not in discovery
    assert "within reach" not in discovery
    assert "for ALL travellers together" in discovery
    ease = (AGENTS / "travel_ease.md").read_text()
    assert "covers your budget for" not in ease
    chat_plan = (AGENTS / "chat-itinerary.md").read_text()
    assert "PER PERSON" in chat_plan and "PER ROOM" in chat_plan
    assert "no hotel, no flights" in chat_plan
