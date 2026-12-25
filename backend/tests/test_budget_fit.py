"""Results within the budget: the ceilings each agent is told, the server's
own check of every item, the one repeat request for hotels, and the promise
that a request without a budget is asked exactly what it always was."""

import asyncio
import json
from datetime import date
from pathlib import Path
from unittest.mock import AsyncMock

import pytest

from app.agents import hotels_agent as hotels_module
from app.agents.activities_agent import ActivitiesAgent
from app.agents.chat_agent import ChatAgent
from app.agents.events_agent import EventsAgent
from app.agents.flights_agent import FlightsAgent
from app.agents.hotels_agent import HotelsAgent
from app.agents.itinerary_agent import ItineraryAgent
from app.agents.orchestrator import TravelOrchestrator
from app.agents.places_agent import PlacesAgent
from app.core.cache import request_digest
from app.core.config import settings
from app.schemas.request import TravelSearchRequest
from app.services import budget_fit as bf
from app.services.compare import _summarize_hotel

FIXTURE = json.loads(
    (Path(__file__).parent / "fixtures" / "budget_fit" / "cases.json").read_text()
)
OLD_TIERS_LINE = (
    "Return 12 hotels across all four budget tiers (luxury, premium, mid-range, "
    "budget). Include source and source_snippet for each."
)


def _req(**kw) -> TravelSearchRequest:
    base = dict(
        origin="JFK",
        destination="Tokyo, Japan",
        departure_date=date(2027, 4, 1),
        return_date=date(2027, 4, 8),
        nationality="American",
        num_travelers=2,
        budget_usd=1500,
    )
    base.update(kw)
    return TravelSearchRequest(**base)


# ── the shared hand-worked cases (also run by the web and Android) ──────────


@pytest.mark.parametrize("case", FIXTURE["cases"], ids=lambda c: c["name"])
def test_shared_case(case):
    fit, cost = bf.judge(case["kind"], case["item"], case["search"])
    assert fit == case["fit"]
    assert cost == case["cost"]


@pytest.mark.parametrize("row", FIXTURE["event_prices"], ids=lambda r: repr(r["text"]))
def test_event_price_text(row):
    assert bf.event_price_floor(row["text"]) == row["floor"]


def test_event_price_is_never_read_from_a_number_or_junk():
    for junk in (30, 30.0, None, True, ["$30"], {"usd": 30}, "$" + "9" * 90):
        assert bf.event_price_floor(junk) is None


# ── the ceilings, worked by hand ────────────────────────────────────────────


def test_limits_for_two_travellers_seven_nights():
    lim = bf.limits(_req())
    assert (lim.budget, lim.travellers, lim.rooms, lim.nights) == (1500, 2, 1, 7)
    assert lim.per_person_max == 750  # 1500 / 2
    assert lim.activities_total == 225  # 15 % of 1500
    assert lim.activities_per_person == 112  # 225 // 2
    assert lim.hotel_nightly_max == 214  # 1500 // (7 x 1); 214 x 7 = 1498
    assert lim.hotel_nightly_aim == 182  # (1500 - 225) // 7


def test_limits_for_five_travellers_three_rooms():
    lim = bf.limits(
        _req(num_travelers=5, budget_usd=3000, return_date=date(2027, 4, 5))
    )
    assert (lim.rooms, lim.nights) == (3, 4)
    assert lim.per_person_max == 600
    assert lim.activities_total == 450
    assert lim.activities_per_person == 90
    assert lim.hotel_nightly_max == 250  # 3000 // (4 x 3)
    assert lim.hotel_nightly_aim == 212  # 2550 // 12


def test_the_ceiling_never_exceeds_the_budget():
    for budget in (1, 99, 1500, 1501, 99999):
        for n in (1, 2, 3, 7):
            lim = bf.limits(_req(budget_usd=budget, num_travelers=n))
            assert lim.hotel_nightly_max * lim.nights * lim.rooms <= budget
            assert lim.per_person_max * n <= budget
            assert lim.hotel_nightly_aim <= lim.hotel_nightly_max


def test_the_activity_share_is_the_budget_planners():
    root = Path(__file__).resolve().parents[2]
    web = (root / "frontend" / "src" / "utils" / "budgetPlanner.js").read_text()
    assert f"ACTIVITY_SHARE = {bf.ACTIVITY_SHARE}" in web


def test_no_budget_no_limits_no_rules():
    for req in (_req(budget_usd=None), _req(budget_usd=0), _req(budget_usd=0.4)):
        assert bf.limits(req) is None
        assert bf.hotel_tiers_line(req) is None
        for rule in (
            bf.hotel_rule,
            bf.activities_rule,
            bf.places_rule,
            bf.events_rule,
            bf.flights_rule,
            bf.itinerary_rule,
        ):
            assert rule(req) == ""
        assert bf.hotel_retry_rule(req) == ""
        assert bf.flights_rule(req, per_leg=True) == ""


def test_hotel_rule_states_the_ceiling_in_the_hotels_own_unit():
    rule = bf.hotel_rule(_req())
    assert "$1500 total for the whole party of 2 traveller(s), whole trip" in rule
    assert "REPLACES the instruction to cover all four budget tiers" in rule
    assert "ONE room for ONE night" in rule
    assert "1 room(s): one room per two travellers" in rule
    assert "above $214 per room per night" in rule
    assert "($214 x 7 x 1 = $1498)" in rule
    assert "at or below $182 per night" in rule
    assert "Never lower or invent a price" in rule
    assert "HARD LIMIT" not in rule
    hard = bf.hotel_retry_rule(_req())
    assert hard.startswith(
        "\nHARD LIMIT: your previous answer had no hotel at or below $214"
    )
    assert "MUST have price_per_night_usd at or below 214" in hard
    assert "Never lower or invent a price" in hard
    assert bf.hotel_retry_rule(_req(return_date=None)) == ""


def test_per_person_rules_state_the_ceiling_per_person():
    for rule, field in (
        (bf.activities_rule, "price_usd"),
        (bf.places_rule, "admission_fee_usd"),
        (bf.events_rule, "price"),
        (bf.flights_rule, "price_usd"),
    ):
        text = rule(_req())
        assert "whole party of 2 traveller(s), whole trip" in text
        assert f"{field} is the " in text
        assert "above $750 per person" in text
        assert "Never lower or invent a" in text
    assert "$112 per person for the whole trip" in bf.activities_rule(_req())


# ── the prompts ─────────────────────────────────────────────────────────────


async def _prompts(agent_cls, req, **run_kw) -> list[str]:
    agent = agent_cls.__new__(agent_cls)
    agent.execute = AsyncMock(return_value={"results": []})
    await agent.run(req, **run_kw)
    return [c[0][0] for c in agent.execute.call_args_list]


@pytest.fixture
def no_live_sources(monkeypatch):
    monkeypatch.setattr(settings, "serpapi_key", "")
    monkeypatch.setattr(settings, "serper_key", "")


LISTING_AGENTS = (HotelsAgent, ActivitiesAgent, PlacesAgent, EventsAgent, FlightsAgent)


@pytest.mark.anyio
@pytest.mark.parametrize("agent_cls", LISTING_AGENTS, ids=lambda c: c.__name__)
async def test_every_listing_agent_is_told_the_budget_rule(agent_cls, no_live_sources):
    (prompt,) = await _prompts(agent_cls, _req())
    assert "BUDGET RULE (worked out by the app" in prompt
    assert "$1500 total for the whole party of 2 traveller(s), whole trip" in prompt


@pytest.mark.anyio
@pytest.mark.parametrize("agent_cls", LISTING_AGENTS, ids=lambda c: c.__name__)
async def test_without_a_budget_no_agent_hears_of_one(agent_cls, no_live_sources):
    (prompt,) = await _prompts(agent_cls, _req(budget_usd=None))
    assert "BUDGET RULE" not in prompt
    assert "worked out by the app" not in prompt


@pytest.mark.anyio
async def test_hotels_prompt_without_a_budget_is_the_old_one(no_live_sources):
    from app.services import grounding

    req = _req(budget_usd=None)
    (prompt,) = await _prompts(HotelsAgent, req)
    # The destination resolves (Tokyo, Japan), so the where-line states the
    # resolved country and forbids substitution (grounding); everything below
    # it is unchanged, and no budget is mentioned.
    assert prompt == (
        f"Find hotels in Tokyo, Japan. {grounding.grounding_line(req)}\n"
        "Check-in: 2027-04-01\n"
        "Check-out: 2027-04-08\n"
        "Number of nights: 7\n"
        "Number of travelers: 2\n"
        "Budget: flexible\n"
        f"{OLD_TIERS_LINE}\n"
        f"Traveler profile: {req.traveler_context}"
    )


@pytest.mark.anyio
async def test_hotels_prompt_with_a_budget_drops_the_four_tiers(no_live_sources):
    (prompt,) = await _prompts(HotelsAgent, _req())
    assert OLD_TIERS_LINE not in prompt
    assert "from the budget tiers that fit the BUDGET RULE below" in prompt
    assert "Do NOT return any hotel above $214 per night." in prompt


@pytest.mark.anyio
async def test_multi_city_hotels_keep_to_the_rule_in_every_city(no_live_sources):
    req = _req(destinations=["Paris", "Rome"], return_date=date(2027, 4, 9))
    (prompt,) = await _prompts(HotelsAgent, req)
    assert "every one within the BUDGET RULE below" in prompt
    assert "still covering multiple budget tiers per city" not in prompt
    assert "the stays in all cities together must fit it" in prompt
    (plain,) = await _prompts(HotelsAgent, req.model_copy(update={"budget_usd": None}))
    assert "still covering multiple budget tiers per city" in plain


@pytest.mark.anyio
async def test_the_only_difference_a_budget_makes_is_the_rule(no_live_sources):
    """Activities, places, events and AI-written flights: the prompt with a
    budget is the prompt without one plus the rule, nothing else moved."""
    for agent_cls, rule in (
        (ActivitiesAgent, bf.activities_rule),
        (PlacesAgent, bf.places_rule),
        (EventsAgent, bf.events_rule),
        (FlightsAgent, bf.flights_rule),
    ):
        req = _req()
        (with_budget,) = await _prompts(agent_cls, req)
        (without,) = await _prompts(agent_cls, _req(budget_usd=None))
        stripped = with_budget.replace(rule(req), "")
        if agent_cls is FlightsAgent:
            stripped = stripped.replace(
                "Budget: $1500 total for the whole party of 2 traveller(s), whole trip",
                "Budget: flexible",
            )
        assert stripped == without, agent_cls.__name__


def test_the_cache_key_follows_the_budget():
    assert request_digest(_req()) == request_digest(_req())
    assert request_digest(_req()) != request_digest(_req(budget_usd=1600))
    assert request_digest(_req()) != request_digest(_req(budget_usd=None))


# ── the server's own check ──────────────────────────────────────────────────


def test_mark_section_writes_the_verdict_and_the_cost():
    data = {
        "results": [
            {"name": "Grand", "price_per_night_usd": 600},
            {"name": "Mid", "price_per_night_usd": 214},
            {"name": "No price"},
            "junk",
        ]
    }
    out = bf.mark_section("hotels", data, _req())
    assert out is data
    grand, mid, unpriced, junk = data["results"]
    assert (grand["budget_fit"], grand["budget_fit_cost"]) == ("over", 4200.0)
    assert (mid["budget_fit"], mid["budget_fit_cost"]) == ("within", 1498.0)
    assert unpriced["budget_fit"] == "unknown" and "budget_fit_cost" not in unpriced
    assert junk == "junk"
    assert "error" not in data


def test_mark_section_never_keeps_the_models_own_verdict():
    data = {
        "results": [
            {
                "name": "Grand",
                "price_per_night_usd": 600,
                "budget_fit": "within",
                "budget_fit_cost": 1,
            }
        ]
    }
    bf.mark_section("hotels", data, _req(budget_usd=None))
    assert data == {"results": [{"name": "Grand", "price_per_night_usd": 600}]}
    data["results"][0]["budget_fit"] = "within"
    bf.mark_section("hotels", data, _req())
    assert data["results"][0]["budget_fit"] == "over"


def test_mark_section_marks_every_leg_of_a_multi_city_search():
    fare = {"price_usd": 800}
    data = {"results": [dict(fare)], "legs": [{"results": [dict(fare)]}, "junk"]}
    bf.mark_section("flights", data, _req())
    assert data["results"][0]["budget_fit"] == "over"  # 800 x 2
    assert data["legs"][0]["results"][0]["budget_fit_cost"] == 1600.0


def test_mark_section_leaves_other_sections_and_bad_data_alone():
    assert bf.mark_section("sim", {"plans": [{"price_usd": 9999}]}, _req()) == {
        "plans": [{"price_usd": 9999}]
    }
    assert bf.mark_section("hotels", None, _req()) is None
    assert bf.mark_section("hotels", {"error": "x"}, _req()) == {"error": "x"}
    assert bf.mark_section("hotels", {"results": "junk"}, _req()) == {"results": "junk"}


@pytest.mark.anyio
async def test_every_listing_agent_marks_what_it_returns(no_live_sources):
    answers = {
        HotelsAgent: ("price_per_night_usd", 214),
        ActivitiesAgent: ("price_usd", 45),
        PlacesAgent: ("admission_fee_usd", 10),
        EventsAgent: ("price", "$30-80"),
        FlightsAgent: ("price_usd", 700),
    }
    for agent_cls, (field, value) in answers.items():
        agent = agent_cls.__new__(agent_cls)
        agent.execute = AsyncMock(
            return_value={"results": [{"name": "X", field: value}]}
        )
        if agent_cls is FlightsAgent:
            agent.enrich = AsyncMock(side_effect=lambda d, *a, **k: d)
        out = await agent.run(_req())
        assert out["results"][0]["budget_fit"] == "within", agent_cls.__name__
        agent.execute = AsyncMock(
            return_value={"results": [{"name": "X", field: value}]}
        )
        out = await agent.run(_req(budget_usd=None))
        assert "budget_fit" not in out["results"][0], agent_cls.__name__


# ── the one repeat request for hotels ───────────────────────────────────────

LUXURY = {"results": [{"name": "Grand", "price_per_night_usd": 600}]}
FITS = {"results": [{"name": "Hostel", "price_per_night_usd": 40}]}


def _hotels(*answers) -> HotelsAgent:
    agent = HotelsAgent.__new__(HotelsAgent)
    agent.execute = AsyncMock(side_effect=[json.loads(json.dumps(a)) for a in answers])
    return agent


@pytest.mark.anyio
async def test_hotels_are_asked_once_more_when_none_is_within_the_budget():
    agent = _hotels(LUXURY, {"results": [*FITS["results"], *LUXURY["results"]]})
    out = await agent.run(_req())
    assert agent.execute.call_count == 2
    first, second = (c[0][0] for c in agent.execute.call_args_list)
    assert "HARD LIMIT" not in first
    assert second == first + bf.hotel_retry_rule(_req())
    assert "HARD LIMIT" in second
    assert [h["name"] for h in out["results"]] == ["Hostel", "Grand"]
    assert [h["budget_fit"] for h in out["results"]] == ["within", "over"]
    assert out["budget_retry"] is True


@pytest.mark.anyio
async def test_the_first_answers_other_hotels_are_kept_after_the_repeat():
    first = {
        "results": [*LUXURY["results"], {"name": "Palace", "price_per_night_usd": 900}]
    }
    out = await _hotels(first, FITS).run(_req())
    assert [h["name"] for h in out["results"]] == ["Hostel", "Grand", "Palace"]


@pytest.mark.anyio
async def test_there_is_exactly_one_repeat_never_a_loop():
    agent = _hotels(LUXURY, LUXURY, FITS)
    out = await agent.run(_req())
    assert agent.execute.call_count == 2
    assert [h["budget_fit"] for h in out["results"]] == ["over"]
    assert out["budget_retry"] is True


@pytest.mark.anyio
async def test_a_failed_repeat_keeps_the_first_answer():
    for second in ({"error": "boom"}, {"results": []}):
        out = await _hotels(LUXURY, second).run(_req())
        assert [h["name"] for h in out["results"]] == ["Grand"]
        assert "error" not in out
    agent = HotelsAgent.__new__(HotelsAgent)
    agent.execute = AsyncMock(
        side_effect=[json.loads(json.dumps(LUXURY)), RuntimeError("boom")]
    )
    out = await agent.run(_req())
    assert [h["budget_fit"] for h in out["results"]] == ["over"]


@pytest.mark.anyio
async def test_no_repeat_when_it_is_not_needed():
    cases = [
        (_req(), FITS),  # something fits
        (_req(), {"results": [{"name": "No price"}]}),  # nothing is priced
        (_req(), {"results": []}),
        (_req(), {"error": "boom"}),
        (_req(budget_usd=None), LUXURY),  # no budget
        (_req(budget_usd=50), LUXURY),  # ceiling of $7: no real hotel exists
        (_req(return_date=None), LUXURY),  # no dates, no ceiling
    ]
    for req, answer in cases:
        agent = _hotels(answer, FITS)
        await agent.run(req)
        assert agent.execute.call_count == 1, (req.budget_usd, answer)


@pytest.mark.anyio
async def test_no_repeat_when_the_first_answer_used_up_the_time(monkeypatch):
    clock = iter([0.0, 150.0])
    monkeypatch.setattr(hotels_module, "_now", lambda: next(clock))
    agent = _hotels(LUXURY, FITS)
    out = await agent.run(_req())
    assert agent.execute.call_count == 1
    assert [h["budget_fit"] for h in out["results"]] == ["over"]


@pytest.mark.anyio
async def test_a_slow_repeat_is_cut_off_inside_the_agents_time(monkeypatch):
    agent = HotelsAgent.__new__(HotelsAgent)
    calls = 0

    async def execute(prompt, **kw):
        nonlocal calls
        calls += 1
        if calls == 2:
            await asyncio.sleep(30)
        return json.loads(json.dumps(LUXURY if calls == 1 else FITS))

    agent.execute = execute
    monkeypatch.setattr(hotels_module, "_RETRY_MIN_S", 0.0)
    monkeypatch.setattr(hotels_module, "_RETRY_DEADLINE_S", 0.05)
    out = await agent.run(_req())
    assert calls == 2
    assert [h["name"] for h in out["results"]] == ["Grand"]


def test_the_repeat_fits_inside_the_orchestrators_ceiling():
    import inspect

    assert "timeout=240" in inspect.getsource(TravelOrchestrator.stream_run)
    assert hotels_module._RETRY_DEADLINE_S < 240


# ── what builds on the lists ────────────────────────────────────────────────


def test_affordable_drops_only_what_is_over():
    over, within, unknown = (
        {"name": "o", "budget_fit": "over", "budget_fit_cost": 9},
        {"name": "w", "budget_fit": "within"},
        {"name": "u", "budget_fit": "unknown"},
    )
    plain = {"name": "p"}
    assert bf.affordable([over, within, unknown, plain]) == [within, unknown, plain]
    assert bf.affordable([over]) == [over]  # never left with nothing
    assert bf.affordable(None) == []
    dearer = {"name": "d", "budget_fit": "over", "budget_fit_cost": 99}
    assert bf.cheapest_first_if_all_over([dearer, over]) == [over, dearer]
    assert bf.cheapest_first_if_all_over([dearer, within]) == [within]
    assert bf.cheapest_first_if_all_over([]) == []


@pytest.mark.anyio
async def test_the_itinerary_is_never_given_what_costs_more_than_the_budget():
    agent = ItineraryAgent.__new__(ItineraryAgent)
    agent.execute = AsyncMock(return_value={"days": []})
    hotels = bf.mark_section(
        "hotels",
        {"results": [dict(LUXURY["results"][0]), dict(FITS["results"][0])]},
        _req(),
    )
    activities = bf.mark_section(
        "activities",
        {
            "results": [
                {"name": "Helicopter", "price_usd": 800},
                {"name": "Tea", "price_usd": 45},
            ]
        },
        _req(),
    )
    await agent.run(_req(), activities=activities, hotels=hotels)
    prompt = agent.execute.call_args[0][0]
    assert "Hotel: Hostel\n" in prompt
    assert "Helicopter" not in prompt and "Tea" in prompt
    assert (
        "Budget: $1500 total for the whole party of 2 traveller(s), whole trip"
        in prompt
    )


@pytest.mark.anyio
async def test_the_itinerary_without_a_budget_takes_the_first_hotel_as_before():
    agent = ItineraryAgent.__new__(ItineraryAgent)
    agent.execute = AsyncMock(return_value={"days": []})
    req = _req(budget_usd=None)
    hotels = {"results": [dict(LUXURY["results"][0]), dict(FITS["results"][0])]}
    await agent.run(req, activities={"results": []}, hotels=hotels)
    prompt = agent.execute.call_args[0][0]
    assert "Hotel: Grand\n" in prompt
    assert "Budget:" not in prompt


def test_the_template_itinerary_uses_a_hotel_within_the_budget():
    orch = TravelOrchestrator.__new__(TravelOrchestrator)
    hotels = bf.mark_section(
        "hotels",
        {"results": [dict(LUXURY["results"][0]), dict(FITS["results"][0])]},
        _req(),
    )
    activities = bf.mark_section(
        "activities",
        {
            "results": [
                {"name": "Helicopter", "price_usd": 800},
                {"name": "Tea", "price_usd": 45},
            ]
        },
        _req(),
    )
    text = json.dumps(orch._build_fallback_itinerary(_req(), activities, hotels))
    assert "Hostel" in text and "Grand" not in text
    assert "Tea" in text and "Helicopter" not in text


def test_compare_does_not_call_an_unaffordable_hotel_typical():
    hotels = {
        "results": [
            {"name": "Grand", "price_per_night_usd": 600, "star_rating": 4},
            {"name": "Inn", "price_per_night_usd": 100, "star_rating": 3},
        ]
    }
    assert _summarize_hotel(hotels)["typical_nightly_usd"] == 350
    bf.mark_section("hotels", hotels, _req())
    assert _summarize_hotel(hotels)["typical_nightly_usd"] == 100


def test_chat_reruns_activities_when_the_budget_or_the_party_changes():
    assert "activities" in ChatAgent._FIELD_AGENTS["budget_usd"]
    assert "activities" in ChatAgent._FIELD_AGENTS["num_travelers"]
