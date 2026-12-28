from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, StringConstraints

from ...agents.layover_agent import LayoverAgent
from ...agents.layover_details_agent import LayoverDetailsAgent
from ...core.auth import get_optional_user
from ...core.config import settings
from ...db.taste_db import derive_taste_context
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
    # Answer in the caller's UI language, like every other AI route. Optional
    # and additive: an older client omits it and the plan comes back in English.
    locale: _Locale | None = None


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
        locale=request.locale,
    )


class LayoverDetailsRequest(BaseModel):
    """What the client derives from a flight's existing layover object — send
    whatever it has. Only the airport code is required.

    The optional personalization/context fields (v2) let the fallback path
    return the same taste-tuned ``plan`` the search pre-fetch produces. They
    only tailor the planning layer; ``taste_context`` is always overwritten
    server-side from the signed-in user's Taste Graph (never trusted from the
    client)."""

    airport_code: str = Field(..., min_length=3, max_length=4)
    airport_name: str | None = Field(None, max_length=200)
    city: str | None = Field(None, max_length=200)
    country: str | None = Field(None, max_length=200)
    arrival_terminal: str | None = Field(None, max_length=40)
    departure_terminal: str | None = Field(None, max_length=40)
    layover_minutes: int | None = Field(None, ge=0, le=6000)
    airline: str | None = Field(None, max_length=200)
    locale: _Locale | None = None

    # Transit rules (v3): when a nationality is sent, the fallback path runs the
    # visa agent for the airport's country so the modal still shows the
    # authoritative transit/entry rules on a cache miss. All optional/additive.
    nationality: str | None = Field(None, max_length=200)
    residence_permits: Tags = Field(default_factory=list)
    existing_visas: Tags = Field(default_factory=list)

    # Personalization / search context (all optional, additive)
    interests: Tags = Field(default_factory=list)
    pace: str | None = Field(None, max_length=40)
    budget_usd: float | None = Field(None, ge=0, le=10_000_000)
    num_travelers: int | None = Field(None, ge=1, le=20)
    accessibility_needs: Tags = Field(default_factory=list)
    trip_type: Literal["round_trip", "one_way"] | None = None
    origin_city: str | None = Field(None, max_length=200)
    destination_city: str | None = Field(None, max_length=200)
    departure_date: date | None = None
    return_date: date | None = None
    # Server-side only: overwritten from the user's Taste Graph, never trusted.
    taste_context: str | None = None


@router.post("/layover/details")
async def layover_details(
    request: LayoverDetailsRequest,
    user: dict | None = Depends(get_optional_user),
):
    """Info for one airport layover (terminal transfers, shopping & dining,
    lounges, amenities, accessibility, good-to-know) plus a personalized
    mini-itinerary ``plan``, for the Layover Details modal. The section content
    is written from the layover agent's own knowledge and validated by an
    independent reviewer agent (no web scrape); it carries no source links and is
    covered by the modal's AI-generated disclaimer. Only the ``transit`` block is
    genuinely sourced (visa agent + crawler). See docs/Layover-Details.md."""
    if not settings.layover_details_enabled:
        raise HTTPException(status_code=404, detail="layover_details_disabled")
    # Never trust a client-supplied taste context: derive it from the user.
    request.taste_context = derive_taste_context(user["username"]) if user else None
    agent = LayoverDetailsAgent(agents_dir=settings.agents_dir)
    return await agent.run(request)
