"""The saved Preferences ``budget_category`` is a spending style: a hint, never
an amount. It used to become $1,000 / $3,000 / $8,000 and reach the agents as
if the traveller had typed that budget."""

import asyncio
import json
import re
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.agents.chat_agent import ChatAgent
from app.agents.trip_context import has_trip_settings, trip_context_for
from app.core import llm
from app.core.cache import request_digest
from app.schemas.request import TravelSearchRequest
from app.services import party

APP = Path(__file__).resolve().parents[1] / "app"


def _req(**kw) -> TravelSearchRequest:
    base = dict(
        origin="JFK",
        destination="Tokyo, Japan",
        departure_date=date(2027, 4, 1),
        return_date=date(2027, 4, 8),
        nationality="American",
        num_travelers=2,
    )
    base.update(kw)
    return TravelSearchRequest(**base)


# --- the one wording ---------------------------------------------------------


def test_only_a_chosen_style_is_passed_on():
    assert party.spending_style_of({"budget_category": "low"}) == "low"
    assert party.spending_style_of({"budget_category": "high"}) == "high"
    # "medium" is also the stored default of someone who never chose
    assert party.spending_style_of({"budget_category": "medium"}) is None
    assert party.spending_style_of({"budget_category": "weird"}) is None
    assert party.spending_style_of({"budget_category": 3000}) is None
    assert party.spending_style_of({}) is None
    assert party.spending_style_of(None) is None


def test_the_hint_names_no_amount():
    for style in ("low", "high"):
        hint = party.spending_style_hint(style)
        assert "NOT a budget" in hint
        assert "$" not in hint and not re.search(r"\d", hint)
    assert party.spending_style_hint("high").startswith(
        "SPENDING STYLE (a hint from the traveller's saved preferences, NOT a "
        "budget): the traveller usually travels in this style: Luxury (premium "
        "hotels, fine dining, private tours)."
    )
    assert party.spending_style_hint("medium").count("Mid-range") == 1
    assert party.spending_style_hint(None) is None
    assert party.spending_style_hint("weird") is None


def test_a_typed_budget_wins_over_the_style():
    with_budget = _req(budget_usd=3000)
    party.apply_spending_style(with_budget, {"budget_category": "high"})
    assert with_budget.spending_style is None

    without = _req()
    party.apply_spending_style(without, {"budget_category": "high"})
    assert without.spending_style == "high"
    # and the budget itself is untouched: no amount is ever made up
    assert without.budget_usd is None
    assert party.budget_line(without) == "flexible"

    # a later call with no preferences clears a stale value
    party.apply_spending_style(without, None)
    assert without.spending_style is None

    # an object without the field is left alone
    party.apply_spending_style(
        SimpleNamespace(budget_usd=None), {"budget_category": "low"}
    )


# --- the request field -------------------------------------------------------


@pytest.mark.parametrize("value", ["medium", "", "LOW", 3000, None, ["low"]])
def test_unknown_styles_are_dropped(value):
    assert _req(spending_style=value).spending_style is None


def test_default_request_keeps_its_cache_key_and_prompts():
    plain = _req()
    assert plain.spending_style is None
    assert not has_trip_settings(plain)
    assert "spending_style" not in json.loads(
        plain.model_dump_json(exclude={"spending_style"})
    )
    styled = _req(spending_style="low")
    assert request_digest(styled) != request_digest(plain)
    styled.spending_style = None
    assert request_digest(styled) == request_digest(plain)
    # the same pinned key as before this field existed
    from tests.test_locale_prompt import PRE_LOCALE_DIGEST
    from tests.test_locale_prompt import _req as pinned

    assert request_digest(pinned()) == PRE_LOCALE_DIGEST


# --- what each agent is told -------------------------------------------------


@pytest.mark.parametrize(
    "agent",
    ["hotels", "activities", "events", "getting-around", "itinerary", "chat-itinerary"],
)
def test_style_reaches_the_agents_it_concerns_as_a_hint(agent):
    text = trip_context_for(agent, _req(spending_style="high"))
    assert text.startswith("SPENDING STYLE (a hint")
    assert "Luxury" in text and "NOT a budget" in text
    assert "$" not in text and "8000" not in text and "8,000" not in text
    # never dressed up as one of the Search form's requirements
    assert "requirements" not in text


@pytest.mark.parametrize(
    "agent", ["stress_test", "pricing_advisor", "flights", "visa", "packing_list"]
)
def test_style_is_never_audited_or_priced(agent):
    assert trip_context_for(agent, _req(spending_style="low")) is None


def test_no_style_guidance_beside_a_budget():
    req = _req(budget_usd=2500)
    req.spending_style = "low"  # even if something set it
    assert trip_context_for("hotels", req) is None


def test_style_stands_apart_from_the_trip_settings():
    text = trip_context_for("hotels", _req(spending_style="low", trip_type="one_way"))
    settings_part, style_part = text.split("\n\n")
    assert settings_part.startswith("TRIP SETTINGS")
    assert "SPENDING STYLE" not in settings_part
    assert style_part.startswith("SPENDING STYLE (a hint")
    assert "Budget (hostels, street food, public transport)" in style_part


# --- /api/search sets it server-side ----------------------------------------


def _search_sync(client, headers, body):
    seen = {}

    async def run(request):
        seen["request"] = request
        return {}

    orchestrator = MagicMock()
    orchestrator.run = run
    with patch("app.api.routes.search.get_orchestrator", return_value=orchestrator):
        r = client.post("/api/search/sync", json=body, headers=headers)
    assert r.status_code == 200, r.text
    return seen["request"]


_BODY = {
    "origin": "JFK",
    "destination": "Tokyo, Japan",
    "departure_date": "2027-04-01",
    "return_date": "2027-04-08",
    "nationality": "American",
    "num_travelers": 2,
}


def test_search_reads_the_style_from_saved_preferences(client, admin_headers):
    saved = client.get("/api/preferences", headers=admin_headers).json()
    try:
        r = client.put(
            "/api/preferences",
            json={**saved, "budget_category": "high"},
            headers=admin_headers,
        )
        assert r.status_code == 200
        request = _search_sync(client, admin_headers, _BODY)
        assert request.spending_style == "high"
        assert request.budget_usd is None

        # a typed budget is the wish: no style beside it
        request = _search_sync(client, admin_headers, {**_BODY, "budget_usd": 4000})
        assert request.spending_style is None
        assert request.budget_usd == 4000

        # the stored default says nothing
        client.put(
            "/api/preferences",
            json={**saved, "budget_category": "medium"},
            headers=admin_headers,
        )
        request = _search_sync(client, admin_headers, _BODY)
        assert request.spending_style is None
        # ...and a client cannot set it for itself
        request = _search_sync(
            client, admin_headers, {**_BODY, "spending_style": "low"}
        )
        assert request.spending_style is None
    finally:
        client.put("/api/preferences", json=saved, headers=admin_headers)


def test_anonymous_search_has_no_style(client, monkeypatch):
    from app.core.config import settings

    monkeypatch.setattr(settings, "allow_anonymous_ai", True)
    request = _search_sync(client, {}, {**_BODY, "spending_style": "high"})
    assert request.spending_style is None


def test_config_reports_the_flag(client):
    assert client.get("/api/config").json()["features"]["spending_style"] is True


# --- chat --------------------------------------------------------------------


def _chat_agent() -> ChatAgent:
    agent = ChatAgent.__new__(ChatAgent)
    agent.agents_dir = "../.agents"
    agent._session_context = {}
    agent._taste_context = None
    agent._locale = None
    return agent


def _extract(preferences, answer):
    """Run the chat's parameter extraction with a stubbed model; returns
    (the prompt the model saw, the request built from its answer)."""
    seen = {}

    async def generate(messages, **kw):
        seen["prompt"] = messages[0]["content"]
        return SimpleNamespace(text=json.dumps(answer))

    agent = _chat_agent()
    with patch.object(llm, "generate", AsyncMock(side_effect=generate)):
        request = asyncio.run(
            agent._extract_travel_params(
                [{"role": "user", "content": "Plan a week in Tokyo in April 2027"}],
                preferences,
            )
        )
    return seen["prompt"], request


_ANSWER = {
    "origin": "New York",
    "destination": "Tokyo",
    "departure_date": "2027-04-01",
    "return_date": "2027-04-08",
    "nationality": "American",
    "budget_usd": None,
    "num_travelers": 2,
}


@pytest.mark.parametrize("category", ["low", "medium", "high"])
def test_chat_extraction_is_never_handed_a_budget_from_the_style(category):
    prompt, request = _extract(
        {"budget_category": category, "nationality": "American", "num_travelers": 2},
        _ANSWER,
    )
    saved = prompt.split("User's saved preferences:")[1].split("\n\n")[0]
    assert "budget" not in saved.lower()
    for amount in ("1000", "3000", "8000"):
        assert f"budget_usd: {amount}" not in prompt
    assert "WHOLE party and the WHOLE trip" in prompt
    assert "per-person amount, multiply it by num_travelers" in prompt
    assert request.budget_usd is None
    assert request.spending_style == (None if category == "medium" else category)


def test_chat_extraction_keeps_a_budget_the_user_stated():
    _, request = _extract({"budget_category": "high"}, {**_ANSWER, "budget_usd": 2400})
    assert request.budget_usd == 2400
    assert request.spending_style is None


def test_chat_system_prompt_calls_the_style_a_hint():
    from app.agents.loader import load_agent_definition

    agent = _chat_agent()
    agent.definition = load_agent_definition("../.agents", "chat")
    high = agent._build_system_prompt({"budget_category": "high"}, None)
    assert "**Spending style** (a saved hint, NOT a budget): Luxury" in high
    assert "Budget preference" not in high
    for amount in ("~$1,000", "~$3,000", "~$8,000"):
        assert amount not in high
    # the style does not stop the assistant asking for a budget
    assert "you already know the user's" not in high

    medium = agent._build_system_prompt(
        {"budget_category": "medium", "nationality": "Indian"}, None
    )
    assert "Spending style" not in medium and "Mid-range" not in medium
    assert "Since you already know the user's nationality," in medium


def test_no_code_turns_the_style_into_dollars():
    """The only amounts beside the style names were the old $1,000 / $3,000 /
    $8,000 table; nothing may bring it back."""
    for path in APP.rglob("*.py"):
        text = path.read_text()
        assert "_BUDGET_MAP" not in text, path
        if "budget_category" in text and path.name != "party.py":
            assert path.name in {
                "preferences.py",
                "preferences_db.py",
                "client_config.py",  # a comment beside the flag
                # the co-pilot's update_preferences tool allows the style as a
                # passthrough preference key (no $ map; same preferences_db path)
                "account.py",
            }, path


# --- saving ------------------------------------------------------------------


def test_a_save_without_the_style_keeps_the_stored_one(client, admin_headers):
    """The Search form syncs its fields back to Preferences; it no longer
    derives a style from the budget typed, and leaving it out must not reset
    one the traveller chose."""
    saved = client.get("/api/preferences", headers=admin_headers).json()
    try:
        client.put(
            "/api/preferences",
            json={**saved, "budget_category": "high"},
            headers=admin_headers,
        )
        sync = {k: v for k, v in saved.items() if k != "budget_category"}
        r = client.put(
            "/api/preferences",
            json={**sync, "nationality": "German"},
            headers=admin_headers,
        )
        assert r.status_code == 200
        assert r.json()["budget_category"] == "high"
        assert r.json()["nationality"] == "German"
        assert (
            client.get("/api/preferences", headers=admin_headers).json()[
                "budget_category"
            ]
            == "high"
        )
        # an explicit null means the same; a wrong value is still refused
        r = client.put(
            "/api/preferences",
            json={**sync, "budget_category": None},
            headers=admin_headers,
        )
        assert r.json()["budget_category"] == "high"
        r = client.put(
            "/api/preferences",
            json={**sync, "budget_category": "3000"},
            headers=admin_headers,
        )
        assert r.status_code == 422
    finally:
        client.put("/api/preferences", json=saved, headers=admin_headers)


def test_a_first_save_without_the_style_is_medium():
    import uuid

    from app.db.preferences_db import get_preferences, save_preferences

    name = f"style-{uuid.uuid4().hex[:8]}"
    assert save_preferences(name, {"nationality": "Indian"})["budget_category"] == (
        "medium"
    )
    assert get_preferences(name)["budget_category"] == "medium"


def test_the_refinement_prompt_never_makes_up_a_budget():
    import inspect

    from app.agents import chat_agent

    src = inspect.getsource(chat_agent.ChatAgent._apply_modification_hint)
    assert "1500" not in src and "8000" not in src
    assert "never make up a budget" in src


def test_single_agent_routes_drop_a_client_sent_style():
    """From the review: only /search and chat set the style (from the saved
    Preferences); every other route that hands the request to an agent that
    hears the hint must drop what a client sent."""
    import inspect

    from app.api.routes import (
        activities,
        compare,
        events,
        getting_around,
        hotels,
        itinerary,
    )
    from app.services.party import clear_client_style

    for module in (hotels, activities, events, getting_around, itinerary, compare):
        src = inspect.getsource(module)
        handlers = src.count("request: ") - src.count("request: Request")
        assert src.count("clear_client_style(request)") >= 1, module.__name__
        assert handlers >= 1
    req = _req(spending_style="high")
    clear_client_style(req)
    assert req.spending_style is None


def test_cheaper_without_a_budget_asks_instead_of_replanning():
    from app.agents import chat_agent

    assert chat_agent._SPEND_WISH.search("make it cheaper")
    assert chat_agent._SPEND_WISH.search("something more luxury please")
    assert not chat_agent._SPEND_WISH.search("extend the trip by 2 days")
    text = chat_agent._NO_BUDGET_TO_CHANGE
    assert "$2,500" in text and "whole trip and everyone travelling" in text
    src = inspect_source(chat_agent)
    assert "_refusal_events(_NO_BUDGET_TO_CHANGE)" in src


def inspect_source(module) -> str:
    import inspect

    return inspect.getsource(module)
