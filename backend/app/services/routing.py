"""Deterministic, offline travel-time/distance estimates behind a small
provider interface.

This is the free, no-key default: a great-circle (Haversine) distance plus a
mode-based average speed. A keyed provider (OSRM, Google Routes) can replace
``get_router()`` later behind the same interface without touching callers —
e.g. the itinerary / stress-test agents, which want a transit matrix between a
day's stops but must not depend on a paid API being configured.

Pure: no network, no LLM, no new dependencies.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Protocol, runtime_checkable

EARTH_RADIUS_KM = 6371.0

# Average door-to-door speeds (km/h) by travel mode. Urban-biased on purpose:
# these feed city itinerary pacing, not long-haul routing.
MODE_SPEED_KMH = {
    "walking": 4.8,
    "cycling": 15.0,
    "driving": 40.0,
    "transit": 25.0,
}
DEFAULT_MODE = "walking"


@dataclass(frozen=True)
class Leg:
    from_lat: float
    from_lng: float
    to_lat: float
    to_lng: float


@dataclass(frozen=True)
class RouteEstimate:
    distance_km: float
    duration_min: float
    mode: str
    source: str  # e.g. "haversine"


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Great-circle distance in km between two WGS84 points."""
    rlat1, rlat2 = math.radians(lat1), math.radians(lat2)
    dlat = math.radians(lat2 - lat1)
    dlng = math.radians(lng2 - lng1)
    a = (
        math.sin(dlat / 2) ** 2
        + math.cos(rlat1) * math.cos(rlat2) * math.sin(dlng / 2) ** 2
    )
    return 2 * EARTH_RADIUS_KM * math.asin(min(1.0, math.sqrt(a)))


@runtime_checkable
class RoutingProvider(Protocol):
    def estimate(self, leg: Leg, mode: str = DEFAULT_MODE) -> RouteEstimate: ...


class HaversineProvider:
    """Offline fallback provider: straight-line distance + average speed."""

    source = "haversine"

    def estimate(self, leg: Leg, mode: str = DEFAULT_MODE) -> RouteEstimate:
        speed = MODE_SPEED_KMH.get(mode, MODE_SPEED_KMH[DEFAULT_MODE])
        dist = haversine_km(leg.from_lat, leg.from_lng, leg.to_lat, leg.to_lng)
        dist = round(dist, 2)
        if dist <= 0:
            duration = 0.0
        else:
            # at least 1 minute for any real distance
            duration = float(max(1, round(dist / speed * 60)))
        return RouteEstimate(
            distance_km=dist, duration_min=duration, mode=mode, source=self.source
        )


def get_router() -> RoutingProvider:
    """Return the active routing provider.

    For now always the offline Haversine provider. A later change can return a
    keyed OSRM/Google Routes provider here (e.g. gated on a settings flag)
    without any caller change.
    """
    return HaversineProvider()


def estimate_matrix(
    points: list[tuple[float, float]], mode: str = DEFAULT_MODE
) -> list[list[RouteEstimate]]:
    """NxN estimate matrix for a list of ``(lat, lng)`` points.

    The diagonal is a zero-distance estimate. Used to reason about a day's
    stop-to-stop travel time.
    """
    router = get_router()
    out: list[list[RouteEstimate]] = []
    for a in points:
        row: list[RouteEstimate] = []
        for b in points:
            row.append(router.estimate(Leg(a[0], a[1], b[0], b[1]), mode))
        out.append(row)
    return out
