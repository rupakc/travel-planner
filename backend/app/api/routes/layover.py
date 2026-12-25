from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, StringConstraints

from ...agents.layover_agent import LayoverAgent
from ...agents.layover_details_agent import LayoverDetailsAgent
from ...core.auth import get_optional_user
from ...core.config import settings
from ...schemas.request import Tags

router = APIRouter()

_Locale = Annotated[
    str, StringConstraints(strip_whitespace=True, pattern=r"^[a-z]{2}$")
]


class LayoverRequest(BaseModel):
    city: str = Field(
        ...,
        min_length=2,
        max_length=200,
        description="Layover city, e.g. 'Doha, Qatar'",
    )
    duration_hours: float = Field(..., gt=0, le=48, description="Layover length")
    nationality: str = Field(
        ..., min_length=2, max_length=200, description="Traveler nationality"
    )
    airport: str | None = Field(
        None, max_length=200, description="Airport IATA code, e.g. DOH"
    )
    arrival_time: str | None = Field(
        None, pattern=r"^\d{2}:\d{2}$", description="Arrival time HH:MM (local)"
    )
    interests: Tags = Field(default_factory=list)


@router.post("/layover")
async def optimize_layover(request: LayoverRequest):
    """Turn a long layover into a mini-plan (exit feasibility, transit visa, itinerary)."""
    agent = LayoverAgent(agents_dir=settings.agents_dir)
    return await agent.run(
        city=request.city,
        duration_hours=request.duration_hours,
        nationality=request.nationality,
        airport=request.airport,
        arrival_time=request.arrival_time,
        interests=request.interests,
    )


class LayoverDetailsRequest(BaseModel):
    """What the client derives from a flight's existing layover object — send
    whatever it has. Only the airport code is required."""

    airport_code: str = Field(..., min_length=3, max_length=4)
    airport_name: str | None = Field(None, max_length=200)
    city: str | None = Field(None, max_length=200)
    country: str | None = Field(None, max_length=200)
    arrival_terminal: str | None = Field(None, max_length=40)
    departure_terminal: str | None = Field(None, max_length=40)
    layover_minutes: int | None = Field(None, ge=0, le=6000)
    airline: str | None = Field(None, max_length=200)
    locale: _Locale | None = None


@router.post("/layover/details")
async def layover_details(
    request: LayoverDetailsRequest,
    user: dict | None = Depends(get_optional_user),
):
    """Honest, source-grounded info for one airport layover (terminal
    transfers, rules, shopping & dining, lounges, amenities, accessibility)
    for the Layover Details modal. Specifics are stated only when a real
    retrieved source backs them; sources are never invented; the official-site
    search link is always offered. See docs/Layover-Details.md."""
    if not settings.layover_details_enabled:
        raise HTTPException(status_code=404, detail="layover_details_disabled")
    agent = LayoverDetailsAgent(agents_dir=settings.agents_dir)
    return await agent.run(request)
