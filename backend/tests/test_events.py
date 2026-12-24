"""Tests for the Local Events agent, orchestrator wiring, and route."""

from unittest.mock import AsyncMock, patch

import pytest

from app.schemas.request import TravelSearchRequest

BASE = {
    "origin": "New York, USA",
    "destination": "Tokyo, Japan",
    "departure_date": "2026-07-20",
    "return_date": "2026-07-27",
    "interests": ["culture", "food"],
    "nationality": "American",
}


class TestEventsPrompt:
    @pytest.mark.anyio
    async def test_prompt_includes_dates_month_and_interests(self):
        from app.agents.events_agent import EventsAgent

        agent = EventsAgent.__new__(EventsAgent)
        agent.execute = AsyncMock(return_value={"results": []})
        await agent.run(TravelSearchRequest(**BASE))
        prompt = agent.execute.call_args[0][0]
        assert "Tokyo, Japan" in prompt
        assert "2026-07-20 (Monday)" in prompt
        assert "month: July" in prompt
        assert "culture, food" in prompt
        assert "disruptions" in prompt

    @pytest.mark.anyio
    async def test_one_way_trip_defaults_to_seven_days(self):
        from app.agents.events_agent import EventsAgent

        agent = EventsAgent.__new__(EventsAgent)
        agent.execute = AsyncMock(return_value={"results": []})
        await agent.run(TravelSearchRequest(**{**BASE, "return_date": None}))
        assert "2026-07-27" in agent.execute.call_args[0][0]

    @pytest.mark.anyio
    async def test_multi_city_prompt_covers_all_cities(self):
        from app.agents.events_agent import EventsAgent

        agent = EventsAgent.__new__(EventsAgent)
        agent.execute = AsyncMock(return_value={"results": []})
        await agent.run(
            TravelSearchRequest(**BASE, destinations=["Tokyo, Japan", "Kyoto, Japan"])
        )
        prompt = agent.execute.call_args[0][0]
        assert "Tokyo, Japan → Kyoto, Japan" in prompt
        assert "MULTI-CITY" in prompt


class TestAgentDefinition:
    def test_events_definition_loads(self):
        from app.agents.loader import load_agent_definition
        from app.core.config import settings

        definition = load_agent_definition(settings.agents_dir, "events")
        assert definition.name == "events"
        assert "hidden" not in definition.name
        assert "festival" in definition.system_prompt.lower()
        assert "impact" in definition.system_prompt


class TestOrchestratorWiring:
    def test_events_registered_in_both_paths(self):
        import inspect

        from app.agents import orchestrator as orch_mod

        source = inspect.getsource(orch_mod)
        assert "self.events = EventsAgent(agents_dir)" in source
        assert "self.events.run(request)" in source  # run() gather
        assert '"events": self.events' in source  # stream_run phase1_agents


class TestEventsRoute:
    def test_events_route(self, client):
        verdict = {
            "results": [
                {
                    "name": "Gion Matsuri",
                    "category": "festival",
                    "impact": "highlight",
                }
            ]
        }
        with patch(
            "app.api.routes.events.EventsAgent.run",
            new=AsyncMock(return_value=verdict),
        ):
            resp = client.post("/api/events", json=BASE)
        assert resp.status_code == 200
        assert resp.json()["results"][0]["name"] == "Gion Matsuri"

    def test_events_route_validates_request(self, client):
        resp = client.post("/api/events", json={"origin": "NYC"})
        assert resp.status_code == 422


# --- #6: the longer "About" text for the View details modal -----------------

DESC = (
    "One of Tokyo's oldest fireworks displays over the Sumida River. "
    "Arrive early for a good spot."
)
ABOUT = (
    "The festival traces its roots to the 18th century and is one of the "
    "defining nights of a Tokyo summer. Rival pyrotechnicians traditionally "
    "show off new designs. Expect dense, cheerful crowds and food stalls along "
    "the river. Bring a picnic sheet and water. It suits couples and families "
    "with older children."
)


class TestEventsAbout:
    def test_about_kept_and_whitespace_normalised(self):
        from app.agents.events_agent import clean_about

        assert clean_about("  " + ABOUT.replace(". ", ".   ") + "  ", DESC) == ABOUT

    def test_about_urls_and_markdown_links_stripped(self):
        from app.agents.events_agent import clean_about

        raw = (
            ABOUT
            + " Tickets at https://tickets.example.com/x?a=1 (see www.example.org) "
            "or [the official site](https://hanabi.example.jp/page) and hanabi.jp."
        )
        out = clean_about(raw, DESC)
        assert "http" not in out and "www." not in out and ".jp" not in out
        assert ".com" not in out and "()" not in out
        assert "the official site" in out

    def test_about_identical_or_not_longer_than_description_dropped(self):
        from app.agents.events_agent import clean_about

        assert clean_about(DESC, DESC) is None
        assert clean_about("  " + DESC.upper() + " ", DESC) is None
        assert clean_about(DESC + " Fun.", DESC) is None  # says no more
        assert clean_about(None, DESC) is None
        assert clean_about(42, DESC) is None
        assert clean_about("   ", DESC) is None

    def test_about_capped_at_sentence_boundary(self):
        from app.agents.events_agent import ABOUT_MAX_CHARS, clean_about

        long = " ".join(f"Sentence number {i} tells you more." for i in range(200))
        out = clean_about(long, DESC)
        assert len(out) <= ABOUT_MAX_CHARS
        assert out.endswith(".")
        # No complete sentence fits: no About (the card's full description is
        # shown), never a mid-sentence cut with an ellipsis of our own.
        assert clean_about("word " * 600, DESC) is None
        early = "One short opening sentence that is complete. " + "word " * 600
        out = clean_about(early, "x")
        assert out == "One short opening sentence that is complete."

    @pytest.mark.anyio
    async def test_agent_cleans_about_in_results(self):
        from app.agents.events_agent import EventsAgent

        agent = EventsAgent.__new__(EventsAgent)
        agent.execute = AsyncMock(
            return_value={
                "results": [
                    {
                        "name": "A",
                        "description": DESC,
                        "about": ABOUT + " https://x.example.com",
                    },
                    {"name": "B", "description": DESC, "about": DESC},
                    {"name": "C", "description": DESC},
                    "not-an-event",
                ]
            }
        )
        result = await agent.run(TravelSearchRequest(**BASE))
        a, b, c, junk = result["results"]
        assert a["about"] == ABOUT
        assert a["about"] != a["description"]
        assert "about" not in b and "about" not in c
        assert junk == "not-an-event"

    @pytest.mark.anyio
    async def test_agent_passes_errors_through(self):
        from app.agents.events_agent import EventsAgent

        agent = EventsAgent.__new__(EventsAgent)
        agent.execute = AsyncMock(return_value={"error": "boom"})
        assert await agent.run(TravelSearchRequest(**BASE)) == {"error": "boom"}

    def test_definition_asks_for_about(self):
        from app.agents.loader import load_agent_definition
        from app.core.config import settings

        prompt = load_agent_definition(settings.agents_dir, "events").system_prompt
        assert '"about"' in prompt
        assert "3–6" in prompt and "no URLs" in prompt
