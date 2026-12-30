"""The typed destination city drives content; its mapped airport only feeds
flights/transport.

A traveller who types an airport-less town (Hoi An) must have that town, as
typed, searched by every content section, while the nearest airport (Da Nang /
DAD) is used only for flights and transport. These lock the existing
``destination`` (city, read by content agents) vs ``destination_iata`` (code,
read by flights) split so it cannot silently regress.
"""

from pathlib import Path
from unittest.mock import AsyncMock

import pytest

from app.agents.gastronomy_agent import GastronomyAgent
from app.schemas.request import TravelSearchRequest
from app.services import flight_links

AGENTS_DIR = str(Path(__file__).resolve().parents[2] / ".agents")

BASE = {
    "origin": "New York, USA",
    "departure_date": "2026-08-10",
    "return_date": "2026-08-17",
    "nationality": "American",
}


def _req(**kw):
    return TravelSearchRequest(**{**BASE, **kw})


def test_typed_city_destination_is_preserved_and_airport_derived():
    r = _req(destination="Hoi An, Vietnam")
    # the city the traveller typed is kept verbatim for content...
    assert r.destination == "Hoi An, Vietnam"
    # ...and the nearest airport is derived for flights/transport only
    assert r.destination_iata and "DAD" in r.destination_iata


def test_bare_city_without_country_also_derives_the_airport():
    r = _req(destination="Hoi An")
    assert r.destination == "Hoi An"
    assert r.destination_iata and "DAD" in r.destination_iata


@pytest.mark.asyncio
async def test_content_agent_prompt_searches_the_typed_city_not_the_airport():
    agent = GastronomyAgent.__new__(GastronomyAgent)
    agent.execute = AsyncMock(return_value={"restaurants": []})
    await agent.run(_req(destination="Hoi An, Vietnam"))
    prompt = agent.execute.call_args[0][0]
    assert "Hoi An" in prompt
    assert "Da Nang" not in prompt


def test_flight_path_consumes_the_derived_airport_code():
    r = _req(destination="Hoi An, Vietnam")
    # the code flights/booking-links use comes from destination_iata (DAD),
    # never the typed-city string
    assert flight_links.iata(r.destination_iata) == "DAD"


def test_multi_city_stop_city_is_preserved_and_resolvable_to_a_code():
    from app.db.database import lookup_city_iata

    r = _req(
        destination="Hanoi, Vietnam",
        destinations=["Hoi An, Vietnam", "Hanoi, Vietnam"],
        destination_nights=[3, 4],
    )
    # the stop stays a city string for content...
    assert "Hoi An" in r.destinations[0]
    # ...and still resolves to an airport code for the flight leg
    assert "DAD" in (lookup_city_iata("Hoi An, Vietnam") or "")
