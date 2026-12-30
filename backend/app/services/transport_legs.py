"""Shared journey-leg helper for the transport feature.

A neutral module (no agent/service deps beyond the request schema) so the
transport agent, the SerpAPI adapter and the static seed all build the same
list of (from, to) hops without circular imports or divergent copies.
"""

from ..schemas.request import TravelSearchRequest


def leg_points(request: TravelSearchRequest) -> list[tuple[str, str]]:
    """Consecutive (from, to) hops over [origin, *stops, destination].

    Single leg origin→destination when there are no intermediate stops.
    """
    if getattr(request, "is_multi_city", False) and request.destinations:
        points = [request.origin, *request.destinations]
    else:
        points = [request.origin, request.destination]
    points = [p for p in points if p]
    return [(points[i], points[i + 1]) for i in range(len(points) - 1)]
