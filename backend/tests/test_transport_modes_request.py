"""TravelSearchRequest.transport_modes: additive multi-mode field (flight /
train / bus / car). None/empty = today's flights-only behaviour; the validator
dedups, preserves first-seen order and drops unknown/malformed values. A
default (unset) value must not change the search cache key."""

import pytest
from pydantic import ValidationError

from app.core import cache
from app.schemas.request import TravelSearchRequest

_TRIP = {
    "origin": "London",
    "destination": "Tokyo",
    "departure_date": "2027-03-01",
    "nationality": "Indian",
}


def test_defaults_to_none_when_unset():
    assert TravelSearchRequest(**_TRIP).transport_modes is None


def test_valid_modes_kept_and_deduped():
    req = TravelSearchRequest(**_TRIP, transport_modes=["train", "flight", "train"])
    assert req.transport_modes == ["train", "flight"]


def test_unknown_and_malformed_values_dropped():
    req = TravelSearchRequest(
        **_TRIP, transport_modes=["train", "plane", 123, None, "bus", "car"]
    )
    assert req.transport_modes == ["train", "bus", "car"]


def test_empty_list_becomes_none():
    assert TravelSearchRequest(**_TRIP, transport_modes=[]).transport_modes is None
    assert (
        TravelSearchRequest(**_TRIP, transport_modes=["nope"]).transport_modes is None
    )


def test_non_list_raises():
    with pytest.raises(ValidationError):
        TravelSearchRequest(**_TRIP, transport_modes="train")


def test_default_transport_modes_excluded_from_cache_key():
    # A default (None) transport_modes must stay out of the digest so existing
    # English requests keep their pre-field cache keys across deploy; a real
    # selection does enter the key.
    assert "transport_modes" in cache._DIGEST_DEFAULTS
    assert None in cache._DIGEST_DEFAULTS["transport_modes"]
    base = TravelSearchRequest(**_TRIP)
    assert cache.request_digest(base) == cache.request_digest(
        TravelSearchRequest(**_TRIP, transport_modes=None)
    )
    assert cache.request_digest(base) != cache.request_digest(
        TravelSearchRequest(**_TRIP, transport_modes=["train"])
    )


def test_wants_flights_default_and_flight_sets():
    from app.schemas.request import wants_flights

    assert wants_flights(TravelSearchRequest(**_TRIP)) is True
    assert (
        wants_flights(TravelSearchRequest(**_TRIP, transport_modes=["flight"])) is True
    )
    assert (
        wants_flights(TravelSearchRequest(**_TRIP, transport_modes=["flight", "train"]))
        is True
    )


def test_wants_flights_ground_only_is_false():
    from app.schemas.request import wants_flights

    assert (
        wants_flights(TravelSearchRequest(**_TRIP, transport_modes=["train"])) is False
    )
    assert (
        wants_flights(
            TravelSearchRequest(**_TRIP, transport_modes=["train", "bus", "car"])
        )
        is False
    )
