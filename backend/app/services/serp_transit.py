"""SerpAPI Google Maps Directions integration for intercity transit/driving.

Real ground-transport options as a best-effort overlay on the TransportAgent's
labelled AI estimates. Falls back gracefully — callers catch SerpAPIError and
keep the estimates. Inert without a key (the caller gates on settings.serpapi_key).

NOTE (staging spike): Google Maps directions is known to be sparse for some
intercity transit and rarely carries fares; the exact `travel_mode` numerics
below must be validated against the SerpAPI docs with a real key before relying
on live transit. Until then estimates carry the load (design §6).
"""

import logging
import time

import httpx

from ..core import paid_usage
from ..schemas.request import TravelSearchRequest
from . import serp_flights
from .serp_flights import SerpAPIError, get_serp_client
from .transport_legs import leg_points

logger = logging.getLogger(__name__)

# SerpAPI google_maps_directions travel_mode numerics.
# NOTE: google_maps_directions cannot faithfully tell train from bus — both are
# the generic transit mode (3) — so labelling a returned transit route as one
# specific mode would invent data. Until the transit numerics are validated
# against a real key in staging, the live overlay is restricted to the
# unambiguous driving mode (car = 0); train/bus keep labelled AI estimates.
_TRAVEL_MODE = {"car": 0}


async def _reserve(n: int) -> None:
    if not await paid_usage.take_searches(n):
        raise SerpAPIError("Daily paid-search budget used", quota_exceeded=True)


async def _call(params: dict) -> dict:
    """One SerpAPI request. Raises SerpAPIError on HTTP error or timeout."""
    t0 = time.monotonic()
    try:
        # Reference SERP_URL on the module (not a captured binding) so the
        # fake-SerpAPI launcher's patch of serp_flights.SERP_URL redirects us too.
        resp = await get_serp_client().get(serp_flights.SERP_URL, params=params)
    except httpx.TimeoutException as exc:
        raise SerpAPIError(f"SerpAPI timeout: {exc}") from exc
    except httpx.RequestError as exc:
        raise SerpAPIError(f"SerpAPI request error: {exc}") from exc
    if resp.status_code == 429:
        raise SerpAPIError("SerpAPI quota exceeded", quota_exceeded=True)
    if resp.status_code >= 400:
        raise SerpAPIError(f"SerpAPI HTTP {resp.status_code}: {resp.text[:200]}")
    elapsed_ms = (time.monotonic() - t0) * 1000
    data = resp.json()
    logger.info(
        "SerpAPI transit: %d routes in %.0fms",
        len(data.get("directions", [])),
        elapsed_ms,
    )
    return data


def _map_directions(data: dict, mode: str, leg: tuple[str, str]) -> list[dict]:
    """Map a google_maps_directions payload to live option dicts (basis 'live')."""
    if not isinstance(data, dict):
        return []
    routes = data.get("directions")
    if not isinstance(routes, list) or not routes:
        return []
    out: list[dict] = []
    for route in routes[:4]:
        if not isinstance(route, dict):
            continue
        trips = route.get("trips") or []
        operators = [
            t.get("title") for t in trips if isinstance(t, dict) and t.get("title")
        ]
        out.append(
            {
                "mode": mode,
                "summary": operators[0] if operators else mode.title(),
                "duration": route.get("formatted_duration"),
                "duration_minutes": (
                    int(route["duration"] // 60)
                    if isinstance(route.get("duration"), (int, float))
                    else None
                ),
                "transfers": max(0, len([t for t in trips if isinstance(t, dict)]) - 1),
                "operators": operators,
                # Google Maps directions rarely carries a fare; amount stays null
                # unless the payload provides one. Still 'live' basis (observed).
                "price": {
                    "amount": None,
                    "currency": "USD",
                    "per": "person",
                    "basis": "live",
                },
                "booking_url": None,
                "source": "live",
            }
        )
    return out


async def search(
    api_key: str, request: TravelSearchRequest, modes: list[str]
) -> list[dict]:
    """Fetch live ground options per leg × mode. Returns a flat list of
    {"from","to","option"} entries, or [] when nothing usable is found.

    Raises SerpAPIError on API/budget failure — the caller keeps estimates."""
    legs = leg_points(request)
    ground = [m for m in modes if m in _TRAVEL_MODE]
    if not legs or not ground:
        return []
    await _reserve(len(legs) * len(ground))
    results: list[dict] = []
    for leg in legs:
        for mode in ground:
            params = {
                "engine": "google_maps_directions",
                "api_key": api_key,
                "start_addr": leg[0],
                "end_addr": leg[1],
                "travel_mode": _TRAVEL_MODE[mode],
                "hl": "en",
            }
            data = await _call(params)
            for opt in _map_directions(data, mode, leg):
                results.append({"from": leg[0], "to": leg[1], "option": opt})
    return results
