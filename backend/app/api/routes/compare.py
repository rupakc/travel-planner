import asyncio
import logging

from fastapi import APIRouter, Depends, HTTPException

from ...agents.flights_agent import FlightsAgent
from ...agents.hotels_agent import HotelsAgent
from ...agents.static_results import get_confidence_score, get_static_visa
from ...agents.transport_agent import TransportAgent
from ...agents.visa_agent import VisaAgent
from ...agents.weather_agent import WeatherAgent
from ...core import llm
from ...core.auth import get_current_user
from ...core.cache import get_cache, request_digest
from ...core.config import settings
from ...schemas.request import TravelSearchRequest, wants_flights
from ...services.compare import summarize_destination
from ...services.party import clear_client_style

logger = logging.getLogger(__name__)
# The spending style is set by the server on /search and chat only
router = APIRouter()

_FLIGHTS_TIMEOUT = 45
_HOTELS_TIMEOUT = 45
_WEATHER_TIMEOUT = 30
_VISA_TIMEOUT = 30

# HotelsAgent and VisaAgent keep per-request fields on the instance; sharing
# them is only safe because compare never calls enrich().
_flights_agent: FlightsAgent | None = None
_transport_agent: TransportAgent | None = None
_hotels_agent: HotelsAgent | None = None
_weather_agent: WeatherAgent | None = None
_visa_agent: VisaAgent | None = None


def get_flights_agent() -> FlightsAgent:
    global _flights_agent
    if _flights_agent is None:
        _flights_agent = FlightsAgent(settings.agents_dir)
    return _flights_agent


def get_transport_agent() -> TransportAgent:
    global _transport_agent
    if _transport_agent is None:
        _transport_agent = TransportAgent(settings.agents_dir)
    return _transport_agent


def get_hotels_agent() -> HotelsAgent:
    global _hotels_agent
    if _hotels_agent is None:
        _hotels_agent = HotelsAgent(settings.agents_dir)
    return _hotels_agent


def get_weather_agent() -> WeatherAgent:
    global _weather_agent
    if _weather_agent is None:
        _weather_agent = WeatherAgent(settings.agents_dir)
    return _weather_agent


def get_visa_agent() -> VisaAgent:
    global _visa_agent
    if _visa_agent is None:
        _visa_agent = VisaAgent(settings.agents_dir)
    return _visa_agent


async def _piece(
    name: str, coro, timeout: float, paused: list | None = None
) -> dict | None:
    """Await one agent call; None on timeout, exception or an error result.
    A user-facing AI error (spend cap, billing off) is added to ``paused``."""
    try:
        result = await asyncio.wait_for(coro, timeout=timeout)
    except TimeoutError:
        logger.warning("Compare %s timed out after %ss", name, timeout)
        return None
    except Exception as e:
        logger.warning("Compare %s failed: %s", name, e)
        return None
    if not isinstance(result, dict) or result.get("error"):
        logger.warning("Compare %s returned an error result", name)
        if paused is not None and llm.user_error(result):
            paused.append(result)
        return None
    return result


@router.post("/compare/destination")
async def compare_destination(
    request: TravelSearchRequest, _user: dict = Depends(get_current_user)
):
    clear_client_style(request)
    if request.is_multi_city:
        raise HTTPException(
            status_code=422, detail="Compare works with single destinations"
        )

    cache_key = "compare:" + request_digest(request)
    cache = get_cache()
    if cached := cache.get(cache_key):
        return cached

    # Build every agent first so a failing factory can't strand coroutines.
    # The "getting there" cost driver is flights by default; when the traveller
    # deselects flights (ground-only, Phase 5) the TransportAgent fills that
    # slot instead and the flights agent is skipped entirely (zero regression:
    # a default or flight-inclusive search runs flights exactly as before).
    wants_flights_ = wants_flights(request)
    static_visa = get_static_visa(request)
    flights_agent = get_flights_agent() if wants_flights_ else None
    transport_agent = None if wants_flights_ else get_transport_agent()
    hotels_agent = get_hotels_agent()
    weather_agent = get_weather_agent()
    visa_agent = None if static_visa else get_visa_agent()

    visa_task = (
        visa_agent.run(request) if visa_agent else asyncio.sleep(0, result=static_visa)
    )
    getting_there_task = (
        flights_agent.run(request) if flights_agent else transport_agent.run(request)
    )
    paused: list[dict] = []
    getting_there, hotels, weather, visa = await asyncio.gather(
        _piece(
            "flights" if wants_flights_ else "transport",
            getting_there_task,
            _FLIGHTS_TIMEOUT,
            paused,
        ),
        _piece("hotels", hotels_agent.run(request), _HOTELS_TIMEOUT, paused),
        _piece("weather", weather_agent.run(request), _WEATHER_TIMEOUT, paused),
        _piece("visa", visa_task, _VISA_TIMEOUT, paused),
    )
    flights = getting_there if wants_flights_ else None
    transport = None if wants_flights_ else getting_there

    # AI paused (spend cap, billing off): say so instead of a generic failure,
    # even when live/static data filled a few cells
    if paused:
        raise HTTPException(status_code=503, detail=paused[0]["error"])
    if all(p is None for p in (getting_there, hotels, weather, visa)):
        raise HTTPException(
            status_code=502, detail="Couldn't load this destination — please retry"
        )

    summary = summarize_destination(
        request,
        flights,
        hotels,
        weather,
        visa,
        get_confidence_score(request),
        visa_verified=static_visa is not None,
        transport=transport,
    )
    if not summary["missing"]:  # only complete results are cached
        cache[cache_key] = summary
    return summary
