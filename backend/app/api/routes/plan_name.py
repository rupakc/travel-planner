"""Catchy auto plan name (``POST /api/plan-name``).

Returns one short, human, code-free trip name to prefill a saved plan's title.
Light AI: the ``plan_namer`` agent writes the name; on any failure or AI-limit
the agent itself falls back to a deterministic city+month name, so this route
always answers ``{"name": "..."}`` and never a bare airport code.
"""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel, Field

from ...agents.plan_namer_agent import PlanNamerAgent
from ...core.config import settings

router = APIRouter()


class PlanNameRequest(BaseModel):
    destination: str = Field(..., min_length=1, max_length=120)
    destinations: list[str] | None = Field(None, max_length=12)
    interests: list[str] | None = Field(None, max_length=20)
    departure_date: str | None = Field(None, max_length=32)
    return_date: str | None = Field(None, max_length=32)
    trip_type: Literal["round_trip", "one_way"] | None = None
    locale: str | None = Field(None, max_length=8)


@router.post("/plan-name")
async def plan_name(request: PlanNameRequest) -> dict:
    """Produce a catchy, ≤60-char trip name with no airport/IATA codes."""
    agent = PlanNamerAgent(agents_dir=settings.agents_dir)
    return await agent.run(
        destination=request.destination,
        destinations=request.destinations,
        interests=request.interests,
        departure_date=request.departure_date,
        return_date=request.return_date,
        trip_type=request.trip_type,
        locale=request.locale,
    )
