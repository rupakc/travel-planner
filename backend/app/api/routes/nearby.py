"""Near me: the nearest known place to a coordinate, then either

- v1 (no ``sections``; the installed Android app): the existing activities
  agent for it — same item shape as /api/activities, cached per ~5 km cell;
- v2 (``sections: true``): one Gemini call grounded with Google Maps around
  the coordinate — places to see / eat / shop / stay, each with its Google
  Maps link (services/nearby_grounded.py). Never cached: Google's Maps
  grounding terms allow results only for the user who asked."""

import logging
from datetime import UTC, datetime, timedelta
from typing import Annotated

from cachetools import TTLCache
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, StringConstraints, model_validator

from ...agents.activities_agent import ActivitiesAgent
from ...core import llm
from ...core.auth import get_current_user
from ...core.config import settings
from ...core.places import fold_place
from ...db.places_db import nearest_place
from ...db.preferences_db import get_preferences
from ...db.recent_searches_db import list_recent_searches
from ...db.taste_db import derive_taste_context
from ...schemas.request import TravelSearchRequest
from ...services import nearby_grounded, nearby_places

logger = logging.getLogger(__name__)
router = APIRouter()

V1_DEFAULT_LIMIT = 8
V2_DEFAULT_LIMIT = 6
V2_MAX_LIMIT = 10
# Per model call (a retry may add a second): the user is waiting on a screen
V2_TIMEOUT_S = 45
CELL_DEGREES = 0.05  # ~5 km: one cache entry per cell
# Per (cell, place, interests, taste): an hour, longer than the shared
# 30-minute search cache — what's near a spot changes slowly
_cache: TTLCache = TTLCache(maxsize=settings.cache_maxsize, ttl=3600)


class NearbyRequest(BaseModel):
    lat: float = Field(..., ge=-90, le=90)
    lng: float = Field(..., ge=-180, le=180)
    interests: (
        list[
            Annotated[
                str,
                StringConstraints(strip_whitespace=True, min_length=1, max_length=60),
            ]
        ]
        | None
    ) = Field(None, max_length=20)
    # v1: 1..20, default 8; v2: per section, 1..10, default 6
    limit: int | None = Field(None, ge=1, le=20)
    sections: bool = False
    # v2 toggles (default off = most popular & trending). personalize tunes to
    # the user's tastes; serendipity favours hidden gems; both on = a
    # half-and-half split per section (services/nearby_grounded.py).
    personalize: bool = False
    serendipity: bool = False
    language: (
        Annotated[
            str,
            StringConstraints(
                min_length=2,
                max_length=35,
                pattern=r"^[A-Za-z]{2,3}([-_][A-Za-z0-9]{2,8}){0,3}$",
            ),
        ]
        | None
    ) = None

    @model_validator(mode="after")
    def _v2_limit(self):
        if self.sections and self.limit is not None and self.limit > V2_MAX_LIMIT:
            raise ValueError(f"limit must be at most {V2_MAX_LIMIT} per section")
        return self


def _cell(value: float) -> str:
    return f"{round(value / CELL_DEGREES) * CELL_DEGREES:.2f}"


def _label(place: dict) -> str:
    """ "Portland, Maine, United States": the region tells same-named towns
    apart; left out when it only repeats the name ("Kyoto, Japan")."""
    parts = [place["name"]]
    region = place.get("region")
    if region and fold_place(region) != fold_place(place["name"]):
        parts.append(region)
    return ", ".join([*parts, place["country"]])


def _agent_error() -> HTTPException:
    return HTTPException(
        status_code=502,
        detail={
            "code": "agent_error",
            "message": "We couldn't find things to do nearby. Try again.",
        },
    )


_MAX_CONTEXT_CHARS = 400


def _personal_context(username: str, prefs: dict) -> str:
    """A short natural-language summary of the user's tastes, inferred from
    their preferences, learned taste profile (saved plans) and recent search
    history — used only when Personalize is on. Never stored; built fresh."""
    parts: list[str] = []
    interests = [
        str(i).strip() for i in (prefs.get("interests") or []) if str(i).strip()
    ]
    seen = {i.lower() for i in interests}
    if interests:
        parts.append("interests: " + ", ".join(dict.fromkeys(interests))[:120])

    dests: list[str] = []
    extra_interests: list[str] = []
    for entry in list_recent_searches(username):
        search = entry.get("search") or {}
        dest = str(search.get("destination") or "").strip()
        if dest:
            dests.append(dest.split(",")[0].strip())
        for i in search.get("interests") or []:
            token = str(i).strip()
            if token and token.lower() not in seen:
                seen.add(token.lower())
                extra_interests.append(token)
    if extra_interests:
        parts.append("also enjoys: " + ", ".join(extra_interests[:6]))
    if dests:
        parts.append("recently searched: " + ", ".join(list(dict.fromkeys(dests))[:5]))

    taste = derive_taste_context(username)
    if taste:
        parts.append(taste)
    return "; ".join(parts)[:_MAX_CONTEXT_CHARS]


async def _enrich_sections(
    sections: list[dict], lat: float, lng: float, language: str
) -> None:
    """Fill each item's pills / detail fields from Google Places Details
    (rating, review count, price, distance, address, hours, website).
    A no-op when the feature is off; a place that can't be enriched keeps its
    grounded fields. Grounded values are never overwritten (no keys overlap)."""
    place_ids = [
        item["place_id"]
        for section in sections
        for item in section["items"]
        if item.get("place_id")
    ]
    if not place_ids:
        return
    details = await nearby_places.enrich(
        place_ids, user_lat=lat, user_lng=lng, language=language
    )
    if not details:
        return
    for section in sections:
        for item in section["items"]:
            extra = details.get(item.get("place_id"))
            if extra:
                for key, value in extra.items():
                    item.setdefault(key, value)


async def _sections(body: NearbyRequest, place: dict, user: dict) -> dict:
    """v2. One Maps-grounded call for all four sections, not one per
    section: every Maps query the model issues is billed past the free tier,
    and our estimate is ~8 queries for one combined prompt against ~12 for
    four calls (plus 4x the prompt tokens and 4x the latency risk). The
    combined prompt with one heading per group grounded in every real test
    call; items map to chunks through the grounding supports (then by name),
    and a name without a chunk is simply dropped. The grounded answer is
    never cached or stored (Maps grounding terms); the Places enrichment that
    follows is cached only by place_id (services/nearby_places.py).

    The two toggles shape the prompt (default = most popular & trending;
    personalize = tuned to the user's tastes; serendipity = hidden gems; both
    = a half-and-half split), and each item carries a ``bucket`` for the
    clients to label."""
    limit = body.limit or V2_DEFAULT_LIMIT
    username = user["username"]
    prefs = get_preferences(username)
    mode = nearby_grounded.mode_of(body.personalize, body.serendipity)
    interests = body.interests or prefs.get("interests") or []
    personal_context = _personal_context(username, prefs) if body.personalize else ""
    system, prompt = nearby_grounded.build_prompt(
        _label(place),
        body.lat,
        body.lng,
        limit,
        interests,
        today=datetime.now(UTC).date().isoformat(),
        personalize=body.personalize,
        serendipity=body.serendipity,
        personal_context=personal_context,
    )
    try:
        out = None
        # Google sometimes attaches no Maps chunks even though the model
        # queried Maps; without them nothing can be shown, so retry once (not
        # for an empty answer: the model had nothing to say)
        for attempt in (1, 2):
            out = await llm.generate_grounded(
                prompt,
                tool="maps",
                system=system,
                lat=body.lat,
                lng=body.lng,
                language=body.language or "en",
                label="nearby_maps",
                timeout=V2_TIMEOUT_S,
            )
            if (
                nearby_grounded.maps_chunk_count(out.chunks)
                or not out.text.strip()
                or attempt == 2
            ):
                break
            logger.info("nearby_maps: no Maps grounding chunks, retrying once")
    except llm.LLMError as e:
        if e.user_facing:
            raise HTTPException(
                status_code=503, detail={"code": e.user_code, "message": str(e)}
            ) from e
        raise _agent_error() from e
    sections, _sources = nearby_grounded.parse_sections(
        out.text, out.chunks, limit, out.supports, mode=mode
    )
    await _enrich_sections(sections, body.lat, body.lng, body.language or "en")
    return {
        "place": place,
        "sections": sections,
        "attribution": "Google Maps",
    }


@router.post("/nearby")
async def nearby(body: NearbyRequest, user: dict = Depends(get_current_user)):
    place = nearest_place(body.lat, body.lng)
    if place is None:
        raise HTTPException(
            status_code=404,
            detail={
                "code": "no_place",
                "message": "We don't know a town or city near you yet.",
            },
        )
    if body.sections:
        return await _sections(body, place, user)
    prefs = get_preferences(user["username"])
    interests = body.interests or prefs.get("interests") or []
    taste = derive_taste_context(user["username"])
    key = (
        "nearby",
        _cell(body.lat),
        _cell(body.lng),
        place["name"],
        place["country_code"],
        tuple(sorted({i.strip().lower() for i in interests if i.strip()})),
        taste,
    )
    items = _cache.get(key)
    if items is None:
        label = _label(place)
        today = datetime.now(UTC).date()
        request = TravelSearchRequest(
            origin=label,
            destination=label,
            departure_date=today,
            return_date=today + timedelta(days=1),
            interests=interests,
            nationality=prefs.get("nationality") or "",
        )
        request.taste_context = taste
        agent = ActivitiesAgent(agents_dir=settings.agents_dir)
        result = await agent.run(request)
        if paused := llm.user_error(result):
            raise HTTPException(
                status_code=503,
                detail={"code": paused["error_code"], "message": paused["error"]},
            )
        if result.get("error") or not isinstance(result.get("results"), list):
            raise _agent_error()
        items = result["results"]
        _cache[key] = items
    return {
        "place": place,
        "items": items[: body.limit or V1_DEFAULT_LIMIT],
    }
