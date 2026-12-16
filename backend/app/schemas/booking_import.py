"""Import-a-booking: extraction and preview models for parsing booking
confirmations (flights, stays, ground transport) into reviewable plan items.

Shares the source request model with plan-from-a-link (`ImportRequest`): the
input is the same (a link, pasted text, or 1-4 screenshots); only what we pull
out differs — reservations the traveller already holds, not places to visit.

The agent's JSON is never trusted: every field is clamped here, lists are
capped, prices become non-negative floats or null, and currencies are
normalised to a 3-letter code or dropped. No personal data (passenger names,
emails, phones) is modelled, so it cannot survive into a preview even if the
agent returns it.
"""

from __future__ import annotations

import re

from pydantic import BaseModel, Field, field_validator

MAX_ITEMS = 20
GROUND_KINDS = ("car", "rail", "bus", "ferry", "transfer", "other")


def _squash(value, limit: int) -> str | None:
    if value is None:
        return None
    text = re.sub(r"\s+", " ", str(value)).strip()
    return text[:limit] or None


def _price(value) -> float | None:
    try:
        n = float(value)
    except (TypeError, ValueError):
        return None
    if n != n or n < 0 or n > 1_000_000:  # NaN, negative, or absurd
        return None
    return round(n, 2)


def _currency(value) -> str | None:
    code = _squash(value, 16)
    if code and re.fullmatch(r"[A-Za-z]{3}", code):
        return code.upper()
    return None


class BookingFlight(BaseModel):
    airline: str | None = None
    flight_number: str | None = None
    origin: str | None = None
    destination: str | None = None
    depart_at: str | None = None
    arrive_at: str | None = None
    cabin: str | None = None
    confirmation: str | None = None
    price_amount: float | None = None
    price_currency: str | None = None
    confidence: float = 0.7

    @field_validator("airline", "origin", "destination", "cabin", mode="before")
    @classmethod
    def _s80(cls, v):
        return _squash(v, 80)

    @field_validator("flight_number", "confirmation", mode="before")
    @classmethod
    def _s24(cls, v):
        return _squash(v, 24)

    @field_validator("depart_at", "arrive_at", mode="before")
    @classmethod
    def _s40(cls, v):
        return _squash(v, 40)

    @field_validator("price_amount", mode="before")
    @classmethod
    def _amt(cls, v):
        return _price(v)

    @field_validator("price_currency", mode="before")
    @classmethod
    def _cur(cls, v):
        return _currency(v)

    @field_validator("confidence", mode="before")
    @classmethod
    def _conf(cls, v):
        try:
            return min(1.0, max(0.0, float(v)))
        except (TypeError, ValueError):
            return 0.7


class BookingStay(BaseModel):
    name: str | None = None
    city: str | None = None
    address: str | None = None
    check_in: str | None = None
    check_out: str | None = None
    room: str | None = None
    confirmation: str | None = None
    price_amount: float | None = None
    price_currency: str | None = None
    confidence: float = 0.7

    @field_validator("name", "city", "room", mode="before")
    @classmethod
    def _s120(cls, v):
        return _squash(v, 120)

    @field_validator("address", mode="before")
    @classmethod
    def _s200(cls, v):
        return _squash(v, 200)

    @field_validator("check_in", "check_out", mode="before")
    @classmethod
    def _s40(cls, v):
        return _squash(v, 40)

    @field_validator("confirmation", mode="before")
    @classmethod
    def _s24(cls, v):
        return _squash(v, 24)

    @field_validator("price_amount", mode="before")
    @classmethod
    def _amt(cls, v):
        return _price(v)

    @field_validator("price_currency", mode="before")
    @classmethod
    def _cur(cls, v):
        return _currency(v)

    @field_validator("confidence", mode="before")
    @classmethod
    def _conf(cls, v):
        try:
            return min(1.0, max(0.0, float(v)))
        except (TypeError, ValueError):
            return 0.7


class BookingGround(BaseModel):
    kind: str = "other"
    provider: str | None = None
    detail: str | None = None
    start_at: str | None = None
    end_at: str | None = None
    confirmation: str | None = None
    price_amount: float | None = None
    price_currency: str | None = None
    confidence: float = 0.7

    @field_validator("kind", mode="before")
    @classmethod
    def _kind(cls, v):
        k = _squash(v, 16)
        k = k.lower() if k else "other"
        return k if k in GROUND_KINDS else "other"

    @field_validator("provider", "detail", mode="before")
    @classmethod
    def _s120(cls, v):
        return _squash(v, 120)

    @field_validator("start_at", "end_at", mode="before")
    @classmethod
    def _s40(cls, v):
        return _squash(v, 40)

    @field_validator("confirmation", mode="before")
    @classmethod
    def _s24(cls, v):
        return _squash(v, 24)

    @field_validator("price_amount", mode="before")
    @classmethod
    def _amt(cls, v):
        return _price(v)

    @field_validator("price_currency", mode="before")
    @classmethod
    def _cur(cls, v):
        return _currency(v)

    @field_validator("confidence", mode="before")
    @classmethod
    def _conf(cls, v):
        try:
            return min(1.0, max(0.0, float(v)))
        except (TypeError, ValueError):
            return 0.7


class BookingExtraction(BaseModel):
    """The agent's raw output (validated, never trusted)."""

    flights: list[BookingFlight] = Field(default_factory=list, max_length=200)
    stays: list[BookingStay] = Field(default_factory=list, max_length=200)
    ground: list[BookingGround] = Field(default_factory=list, max_length=200)

    @field_validator("flights", "stays", "ground", mode="after")
    @classmethod
    def _cap(cls, v):
        return v[:MAX_ITEMS]


class BookingPreview(BaseModel):
    """What the traveller reviews before adding to My Plan."""

    flights: list[BookingFlight] = Field(default_factory=list)
    stays: list[BookingStay] = Field(default_factory=list)
    ground: list[BookingGround] = Field(default_factory=list)
    source: dict = Field(default_factory=dict)

    @property
    def is_empty(self) -> bool:
        return not (self.flights or self.stays or self.ground)
