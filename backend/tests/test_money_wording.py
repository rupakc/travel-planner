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
        # a watch has no flights section: its observed price is the party's
        # total, and the prompt says so (it used to be "Current average price
        # for this route: $480" with no unit)
        asyncio.run(agent.run(_req(), avg_price=480.0))
        watch = agent.execute.call_args.args[0]
        assert "$480 USD in total for all 2 traveller(s)" in watch
        assert "($240 per person)" in watch
        assert "Current average price for this route" not in watch
        asyncio.run(agent.run(_req()))
        none = agent.execute.call_args.args[0]
        assert "not available" in none and "MUST be null" in none


def test_pricing_prompt_file_shows_no_measured_looking_figure():
    text = (AGENTS / "pricing_advisor.md").read_text()
    # the old example label taught the model to claim a measurement
    assert "above 90-day historical average" not in text
    assert "Based on historical pricing patterns from training data" not in text
    assert "NO price history" in text
    assert "NEVER a percentage" in text
    # with no fare the model is no longer told to answer "average"
    assert 'With no fare given, use "average"' not in text
    assert 'MUST be null, never "average"' in text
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
    [
        "discovery",
        "chat",
        "chat-itinerary",
        "flights",
        "hotels",
        "travel_ease",
        "itinerary",
        "activities",
        "places",
    ],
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


# ── Review round: a verdict nobody made, and figures the model must not own ──


def _advise(result, **run_kw):
    agent = PricingAdvisorAgent(settings.agents_dir)
    agent.execute = AsyncMock(return_value=result)
    with patch("app.services.crawler_client.configured", return_value=False):
        return asyncio.run(agent.run(_req(num_travelers=4), **run_kw))


def test_no_fare_means_no_price_status_whatever_the_model_wrote():
    """Three flights with no price: the model was told to answer "average" and
    the banner read "about the usual level" about a fare nobody had."""
    said = {
        "price_status": "average",
        "price_status_label": "Typical for the season",
        "current_avg_price_usd": 820,
        "recommendation": "wait",
        "trend_data": [{"days_before": 90, "relative_price": 1.0}],
    }
    out = _advise(dict(said), flights={"results": [{"price_usd": None}] * 3})
    assert out["price_status"] is None
    assert out["price_status_label"] is None
    assert out["current_avg_price_usd"] is None
    assert out["current_avg_price_covers"] is None
    # the advice itself is kept
    assert out["recommendation"] == "wait" and out["trend_data"]
    assert _advise(dict(said))["price_status"] is None


def test_the_app_owns_the_average_and_an_unknown_status_is_null():
    flights = {"results": [{"price_usd": 2400, "live_fare": True}, {"price_usd": 800}]}
    out = _advise(
        {"price_status": "above_average", "current_avg_price_usd": 9999},
        flights=flights,
    )
    # the model's echo (9999) is replaced by the computed per-person average
    assert out["current_avg_price_usd"] == 700.0
    assert out["current_avg_price_covers"] == "person"
    assert out["price_status"] == "above_average"
    odd = _advise(
        {"price_status": "cheap!", "price_status_label": "x"}, flights=flights
    )
    assert odd["price_status"] is None and odd["price_status_label"] is None
    # from a watch: the party's observed total, per person
    watch = _advise({"price_status": "below_average"}, avg_price=480.0)
    assert watch["current_avg_price_usd"] == 120.0
    assert watch["price_status"] == "below_average"
    # an error result is passed through untouched
    assert _advise({"error": "x"}, flights=flights) == {"error": "x"}


async def test_search_does_not_run_the_advisor_without_a_priced_fare(monkeypatch):
    from tests.test_itinerary_optimization import (
        MED,
        _events,
        _itin,
        _orchestrator,
        _verdict,
    )
    from tests.test_itinerary_optimization import _req as search_req

    monkeypatch.setattr(settings, "place_facts_enabled", False)

    def run(fares):
        orch = _orchestrator(_itin("v1"), _verdict(MED, score=88, overall="green"))
        orch.flights.result = {"results": fares}
        orch.pricing_advisor.result = {
            "price_status": "average",
            "trend_data": [{"days_before": 9, "relative_price": 1.0}],
        }
        return orch

    unpriced = run([{"airline": "A", "price_usd": None}] * 3)
    events = await _events(unpriced, search_req())
    assert unpriced.pricing_advisor.calls == []
    assert not [e for e in events if e["type"] == "pricing_advisor"]

    priced = run([{"airline": "A", "price_usd": 500}] * 3)
    await _events(priced, search_req())
    assert len(priced.pricing_advisor.calls) == 1
    # the mixed-unit average is no longer computed or passed
    assert "avg_price" not in priced.pricing_advisor.calls[0]
    assert priced.pricing_advisor.calls[0]["flights"]["results"][0]["price_usd"] == 500


# ── Review round: the party of a Surprise me request ─────────────────────────


def test_discovery_accepts_a_party_without_adults_and_counts_it_truly():
    """Two seniors and no adult is a valid party everywhere else in the app;
    here it was refused, so the Android app sent 1 adult + 2 seniors and the
    card read "for all 3 travellers"."""
    req = _discover(adults=0, children=0, seniors=2, infants=0)
    assert req.num_travelers == 2
    assert "party of 2 traveller(s)" in party.budget_line(req)
    with pytest.raises(ValueError, match="At least one traveller"):
        _discover(adults=0, children=0, seniors=0, infants=0)


def test_discover_route_answers_for_the_party_sent(client):
    from app.agents.discovery_agent import DiscoveryAgent

    payload = {
        "origin": "New York",
        "nationality": "American",
        "departure_date": "2027-08-01",
        "return_date": "2027-08-08",
        "budget_usd": 7654,
        "adults": 0,
        "seniors": 2,
    }
    model = {"destinations": [{"city": "Lisbon", "country": "Portugal"}]}
    with patch.object(DiscoveryAgent, "execute", AsyncMock(return_value=model)):
        r = client.post("/api/discover", json=payload)
    assert r.status_code == 200
    assert r.json()["destinations"][0]["cost_travelers"] == 2
    none = client.post("/api/discover", json={**payload, "seniors": 0})
    assert none.status_code == 422


# ── Review round: chat plan stamp, note cutting, share whitelist ─────────────


def test_chat_plan_is_stamped_by_the_server_with_what_its_costs_cover():
    from app.agents.chat_itinerary_agent import COST_COVERS, stamp_costs

    plan = {"trip_summary": {"total_cost_usd": 900, "cost_covers": "party"}, "days": []}
    assert stamp_costs(plan)["trip_summary"]["cost_covers"] == COST_COVERS
    assert COST_COVERS == "person_activities_meals"
    # nothing to stamp: an error, or no summary
    assert stamp_costs({"error": "x"}) == {"error": "x"}
    assert stamp_costs({"days": []}) == {"days": []}
    assert stamp_costs(None) is None


def test_chat_itinerary_agent_stamps_its_answer():
    from app.agents.chat_itinerary_agent import ChatItineraryAgent

    agent = ChatItineraryAgent(settings.agents_dir)
    agent.execute = AsyncMock(return_value={"trip_summary": {}, "days": []})
    out = asyncio.run(agent.run(_req()))
    assert out["trip_summary"]["cost_covers"] == "person_activities_meals"


def test_a_long_note_is_cut_at_a_sentence_end_never_mid_sentence():
    from app.agents.travel_ease_agent import NOTE_LIMIT, _clean_text

    first = "An all-in day here runs roughly $55 per person by my estimate."
    second = " Before flights, your budget pays for about 12 such days, which"
    long = first + second + " x" * 200
    # cut at 220 characters this ended "...your budget pays for about 12 such"
    assert _clean_text(long, 100) == first
    assert _clean_text(first, NOTE_LIMIT) == first
    assert NOTE_LIMIT >= 300
    # no sentence end to cut at: cut at a word and say that it was cut
    words = _clean_text("word " * 100, 42)
    assert words.endswith("…") and len(words) <= 42 and "  " not in words
    assert _clean_text("  ", 10) is None and _clean_text(None, 10) is None
    assert "Notes ≤ 300 characters" in (AGENTS / "travel_ease.md").read_text()


def test_a_shared_itinerary_keeps_the_marker_of_placeholder_costs():
    """Without it the public page showed a template's filler sum as
    "Est. itinerary cost: $X / person"."""
    from app.services import share_fields

    itinerary = {
        "total_estimated_cost_usd": 310,
        "source": "template",
        "price_basis": "placeholder",
        "days": [{"day_number": 1, "slots": [{"activity": "Arrive"}]}],
        "private_note": "x",
    }
    shown = share_fields.public_selections({"itinerary": itinerary})["itinerary"]
    assert shown["source"] == "template" and shown["price_basis"] == "placeholder"
    assert "private_note" not in shown
    # a value of another type is dropped, as for every listed field
    odd = share_fields.public_selections(
        {"itinerary": {"source": {"a": 1}, "days": []}}
    )
    assert "source" not in odd.get("itinerary", {})


# ── Second review round ──────────────────────────────────────────────────────


def test_an_unknown_recommendation_is_no_recommendation():
    """Any value but "book_now" used to be drawn as "consider waiting"."""
    flights = {"results": [{"price_usd": 800}]}
    odd = _advise(
        {"price_status": "average", "recommendation": "hold"}, flights=flights
    )
    assert odd["recommendation"] is None
    assert (
        _advise({"price_status": "average"}, flights=flights)["recommendation"] is None
    )
    for known in ("book_now", "wait"):
        kept = _advise(
            {"price_status": "average", "recommendation": known}, flights=flights
        )
        assert kept["recommendation"] == known


def test_a_search_sends_the_advisor_only_with_both_verdicts():
    from app.agents.pricing_advisor_agent import is_showable

    good = {"price_status": "average", "recommendation": "wait"}
    assert is_showable(good)
    # the web app from before this change would draw an empty status pill, or
    # "Consider waiting" for a recommendation nobody gave
    assert not is_showable({**good, "price_status": None})
    assert not is_showable({**good, "recommendation": None})
    assert not is_showable({**good, "error": "x"})
    assert not is_showable(None)


async def test_search_stream_omits_an_advisor_answer_without_a_verdict(monkeypatch):
    from tests.test_itinerary_optimization import (
        MED,
        _events,
        _itin,
        _orchestrator,
        _verdict,
    )
    from tests.test_itinerary_optimization import _req as search_req

    monkeypatch.setattr(settings, "place_facts_enabled", False)

    async def sections(answer):
        orch = _orchestrator(_itin("v1"), _verdict(MED, score=88, overall="green"))
        orch.flights.result = {"results": [{"airline": "A", "price_usd": 500}] * 3}
        orch.pricing_advisor.result = answer
        events = await _events(orch, search_req())
        assert len(orch.pricing_advisor.calls) == 1
        return [e for e in events if e["type"] == "pricing_advisor"]

    trend = [{"days_before": 9, "relative_price": 1.0}]
    full = {"price_status": "average", "recommendation": "wait", "trend_data": trend}
    assert len(await sections(full)) == 1
    assert await sections({**full, "price_status": None}) == []
    assert await sections({**full, "recommendation": None}) == []


def test_a_watch_figure_is_called_what_it_is():
    """The middle of Google's typical range was called "the price the watch
    observed"."""
    agent = PricingAdvisorAgent(settings.agents_dir)
    agent.execute = AsyncMock(return_value={})
    with patch("app.services.crawler_client.configured", return_value=False):
        said = {}
        for kind in ("typical_mid", "latest", "lowest"):
            asyncio.run(agent.run(_req(), avg_price=480.0, price_kind=kind))
            said[kind] = agent.execute.call_args.args[0]
    assert "Middle of the typical price range Google reports" in said["typical_mid"]
    assert "observed" not in said["typical_mid"].split("USD")[0]
    assert "Latest price the app's fare watch observed" in said["latest"]
    assert "Lowest price the app's fare watch has observed" in said["lowest"]
    for text in said.values():
        assert "$480 USD in total for all 2 traveller(s) ($240 per person)" in text


def test_alert_advice_passes_the_kind_of_its_figure():
    import inspect

    from app.services import alert_story

    source = inspect.getsource(alert_story.advice)
    assert '"typical_mid"' in source and '"latest"' in source and '"lowest"' in source
    assert "price_kind=price_kind" in source


@pytest.mark.parametrize(
    "text, limit, expected",
    [
        # an abbreviation is not a sentence end
        (
            "Popular with U.S. visitors. Prices run high in summer, so book early",
            40,
            "Popular with U.S. visitors.",
        ),
        (
            "Cheap eats, e.g. street stalls, are everywhere. Dinner costs more here",
            60,
            "Cheap eats, e.g. street stalls, are everywhere.",
        ),
        (
            "Ask for Mr. J. Tan at the desk. He speaks English and Malay well",
            40,
            "Ask for Mr. J. Tan at the desk.",
        ),
        # Hindi and Bengali: the danda ends the sentence
        (
            "यहाँ एक दिन का खर्च लगभग $55 है। उड़ानें इसमें शामिल नहीं हैं और बजट",
            45,
            "यहाँ एक दिन का खर्च लगभग $55 है।",
        ),
        (
            "এখানে দিনে প্রায় $55 খরচ হয়। ফ্লাইট এতে ধরা হয়নি এবং বাজেট",
            42,
            "এখানে দিনে প্রায় $55 খরচ হয়।",
        ),
        # Chinese: no space follows the full stop
        (
            "这里每人每天约55美元。不含机票，预算还要支付机票费用和其他开销",
            20,
            "这里每人每天约55美元。",
        ),
        # a decimal point is not a sentence end
        (
            "A day costs about 3.5 times the budget and more words follow here",
            20,
            "A day costs about…",
        ),
    ],
)
def test_note_cutter_knows_abbreviations_and_other_scripts(text, limit, expected):
    from app.agents.travel_ease_agent import _clean_text

    out = _clean_text(text, limit)
    assert out == expected
    assert len(out) <= limit
