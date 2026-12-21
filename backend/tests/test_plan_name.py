"""POST /api/plan-name and the plan_namer agent helpers: a catchy, code-free
trip name with a deterministic fallback."""

import re
from unittest.mock import AsyncMock, patch

from app.agents.plan_namer_agent import clean_name, fallback_name

_CODE = re.compile(r"\b[A-Z]{3}\b")


def test_agent_definition_loads():
    from app.agents.loader import load_agent_definition
    from app.core.config import settings

    definition = load_agent_definition(settings.agents_dir, "plan_namer")
    assert definition.name == "plan_namer"
    assert "name" in definition.system_prompt


def test_fallback_single_city_with_month():
    assert fallback_name("Tokyo", departure_date="2026-04-10") == "Tokyo in April"


def test_fallback_single_city_without_date():
    assert fallback_name("Lisbon") == "Lisbon"


def test_fallback_multi_city():
    assert fallback_name("Osaka", destinations=["Kyoto", "Osaka"]) == (
        "Kyoto & Osaka escape"
    )
    name = fallback_name("Tokyo", destinations=["Kyoto", "Osaka", "Tokyo"])
    assert name == "Kyoto, Osaka & Tokyo escape"


def test_fallback_never_contains_a_code():
    # A code-like destination label must not leak a bare code into the name.
    name = fallback_name("CDG — Paris, France", departure_date="2026-07-01")
    assert not _CODE.search(name)
    assert "Paris" in name


def test_clean_name_strips_quotes_and_clamps():
    assert clean_name('  "Sunny Lisbon"  ', "Lisbon") == "Sunny Lisbon"
    long = clean_name("A " * 60, "Lisbon")
    assert len(long) <= 60


def test_clean_name_rejects_codes_and_falls_back():
    # A model reply that still carries a bare IATA code is rejected.
    out = clean_name("Trip to NYC", "New York", departure_date="2026-04-01")
    assert not _CODE.search(out)
    assert out == "New York in April"


async def test_agent_run_cleans_model_output():
    from app.agents.plan_namer_agent import PlanNamerAgent

    agent = PlanNamerAgent.__new__(PlanNamerAgent)
    agent.execute = AsyncMock(return_value={"name": '"Cherry Blossoms in Tokyo"'})
    out = await agent.run(
        destination="Tokyo", interests=["food"], departure_date="2026-04-01"
    )
    assert out == {"name": "Cherry Blossoms in Tokyo"}
    # Interests and month reach the prompt.
    prompt = agent.execute.call_args[0][0]
    assert "food" in prompt and "April" in prompt
    assert "no" in prompt.lower() and "code" in prompt.lower()


async def test_agent_run_falls_back_on_error():
    from app.agents.plan_namer_agent import PlanNamerAgent

    agent = PlanNamerAgent.__new__(PlanNamerAgent)
    agent.execute = AsyncMock(return_value={"error": "AI limit reached"})
    out = await agent.run(destination="Rome", departure_date="2026-05-02")
    assert out == {"name": "Rome in May"}


def test_route_returns_clean_name(client):
    with patch(
        "app.api.routes.plan_name.PlanNamerAgent.execute",
        new=AsyncMock(return_value={"name": "Sun-Soaked Nights in Lisbon"}),
    ):
        r = client.post(
            "/api/plan-name",
            json={
                "destination": "Lisbon",
                "interests": ["history", "nightlife"],
                "departure_date": "2026-07-01",
            },
        )
    assert r.status_code == 200
    assert r.json() == {"name": "Sun-Soaked Nights in Lisbon"}


def test_route_fallback_when_model_unavailable(client):
    with patch(
        "app.api.routes.plan_name.PlanNamerAgent.execute",
        new=AsyncMock(return_value={"error": "AI limit reached for this month"}),
    ):
        r = client.post(
            "/api/plan-name",
            json={"destination": "Tokyo", "departure_date": "2026-04-10"},
        )
    assert r.status_code == 200
    name = r.json()["name"]
    assert name == "Tokyo in April"
    assert not _CODE.search(name)


def test_route_name_never_has_a_code_even_if_model_emits_one(client):
    with patch(
        "app.api.routes.plan_name.PlanNamerAgent.execute",
        new=AsyncMock(return_value={"name": "Weekend in NYC"}),
    ):
        r = client.post(
            "/api/plan-name",
            json={"destination": "New York", "departure_date": "2026-04-01"},
        )
    assert r.status_code == 200
    assert not _CODE.search(r.json()["name"])


def test_route_requires_destination(client):
    assert client.post("/api/plan-name", json={}).status_code == 422
