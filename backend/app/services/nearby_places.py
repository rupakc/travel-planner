"""Near Me v2 enrichment: Google Places Details (New) by ``place_id``.

The item source for Near Me is always the one Google-Maps-grounded Gemini
call (``services/nearby_grounded.py``). This module *enriches* the places it
already chose with the structured facts the grounded answer cannot give
honestly — rating, review count, price level, location (→ distance),
address, opening hours and website — so each card can show price / distance /
reviews pills and the "View details" modal can be comprehensive. Nothing is
invented: every value comes straight from the Places API for that place, and
a place we cannot enrich simply keeps its grounded fields.

Cost & terms:

- **Gated.** Off unless ``GOOGLE_PLACES_API_KEY`` is set (``configured()`` /
  ``features.nearby_places``). When off, ``enrich`` returns ``{}`` and cards
  render with their grounded fields only.
- **Hard monthly budget.** Billable Place Details calls are capped per
  calendar month in ``api_budget`` (one ``google_places:YYYY-MM`` row).
  A batch reserves its cache-misses up front and settles the number actually
  billed, refunding cache hits, errors and anything over the cap. At the cap
  enrichment stops; the cards still render.
- **Caching.** Place data is cached by ``(place_id, language)`` for
  ``NEARBY_PLACES_CACHE_TTL_S`` (6 h by default). Google Maps Platform terms
  permit caching place content (well under their 30-day limit); only the
  grounding *answer* may never be cached. Distance depends on the caller's
  coordinates, so it is computed per request, never cached.
- **Attribution.** Results carry the "Google Maps" attribution the route
  already sends; review quotes keep their author attribution.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import UTC, datetime

import httpx
from cachetools import TTLCache

from ..core.config import settings
from ..db import api_budget_db
from ..utils.geo import haversine_km

logger = logging.getLogger(__name__)

# Only the fields the pills and the detail modal use, to keep each call at
# the lowest Places SKU tier that still returns them.
FIELD_MASK = ",".join(
    [
        "id",
        "location",
        "rating",
        "userRatingCount",
        "priceLevel",
        "formattedAddress",
        "shortFormattedAddress",
        "regularOpeningHours.openNow",
        "regularOpeningHours.weekdayDescriptions",
        "websiteUri",
        "googleMapsUri",
        "editorialSummary",
        "primaryTypeDisplayName",
        "businessStatus",
    ]
)

# priceLevel enum → (0–4 level, pill label). UNSPECIFIED / missing ⇒ no pill.
_PRICE = {
    "PRICE_LEVEL_FREE": (0, "Free"),
    "PRICE_LEVEL_INEXPENSIVE": (1, "$"),
    "PRICE_LEVEL_MODERATE": (2, "$$"),
    "PRICE_LEVEL_EXPENSIVE": (3, "$$$"),
    "PRICE_LEVEL_VERY_EXPENSIVE": (4, "$$$$"),
}

_PER_CALL_TIMEOUT_S = 5.0
# (place_id, language) → mapped fields (no distance; that is per request)
_cache: TTLCache = TTLCache(
    maxsize=settings.cache_maxsize, ttl=max(1, settings.nearby_places_cache_ttl_s)
)


def configured() -> bool:
    return bool(settings.google_places_api_key)


def cap() -> int:
    return max(0, int(settings.nearby_places_budget_cap))


def _provider(now: datetime | None = None) -> str:
    """One budget row per calendar month, so the cap tracks the Places free
    tier, which resets monthly (unlike Tripadvisor's lifetime free tier)."""
    stamp = (now or datetime.now(UTC)).strftime("%Y-%m")
    return f"google_places:{stamp}"


def budget_status() -> dict:
    return api_budget_db.status(_provider(), cap())


def budget_ok() -> bool:
    if not configured():
        return True
    return budget_status()["used"] < cap()


def _coerce_int(value) -> int | None:
    return value if isinstance(value, int) and value >= 0 else None


def _map_place(raw: dict) -> dict:
    """The fields a card/modal needs, from one Places Details response. Pure:
    every value is optional and present only when the API returned it."""
    out: dict = {}
    loc = raw.get("location") or {}
    lat, lng = loc.get("latitude"), loc.get("longitude")
    if isinstance(lat, int | float) and isinstance(lng, int | float):
        out["lat"], out["lng"] = float(lat), float(lng)

    rating = raw.get("rating")
    if isinstance(rating, int | float) and rating > 0:
        out["rating"] = round(float(rating), 1)
    reviews = _coerce_int(raw.get("userRatingCount"))
    if reviews:
        out["review_count"] = reviews

    level, label = _PRICE.get(raw.get("priceLevel"), (None, None))
    if level is not None:
        out["price_level"] = level
        out["price_label"] = label

    address = raw.get("shortFormattedAddress") or raw.get("formattedAddress")
    if isinstance(address, str) and address.strip():
        out["address"] = address.strip()

    hours = raw.get("regularOpeningHours") or {}
    if isinstance(hours.get("openNow"), bool):
        out["open_now"] = hours["openNow"]
    weekday = hours.get("weekdayDescriptions")
    if isinstance(weekday, list) and weekday:
        out["hours"] = [str(d) for d in weekday if isinstance(d, str)]

    website = raw.get("websiteUri")
    if isinstance(website, str) and website.startswith(("https://", "http://")):
        out["website"] = website

    gmaps = raw.get("googleMapsUri")
    if isinstance(gmaps, str) and gmaps.startswith(("https://", "http://")):
        out["google_maps_uri"] = gmaps

    editorial = (raw.get("editorialSummary") or {}).get("text")
    if isinstance(editorial, str) and editorial.strip():
        out["editorial"] = editorial.strip()

    primary = (raw.get("primaryTypeDisplayName") or {}).get("text")
    if isinstance(primary, str) and primary.strip():
        out["primary_type"] = primary.strip()

    status = raw.get("businessStatus")
    if status in ("CLOSED_TEMPORARILY", "CLOSED_PERMANENTLY"):
        out["business_status"] = status
    return out


async def _fetch_place(
    place_id: str, language: str, client: httpx.AsyncClient
) -> dict | None:
    """Raw Places Details JSON for one place, or None on any non-2xx /
    network error (the card then keeps its grounded fields)."""
    url = f"{settings.google_places_base_url.rstrip('/')}/places/{place_id}"
    headers = {
        "X-Goog-Api-Key": settings.google_places_api_key,
        "X-Goog-FieldMask": FIELD_MASK,
        "Accept-Language": language or "en",
    }
    try:
        resp = await client.get(url, headers=headers, timeout=_PER_CALL_TIMEOUT_S)
    except (httpx.HTTPError, asyncio.TimeoutError) as exc:  # noqa: UP041
        logger.info("nearby_places fetch failed: %s", type(exc).__name__)
        return None
    if resp.status_code != 200:
        logger.info("nearby_places %s for place", resp.status_code)
        return None
    try:
        return resp.json()
    except ValueError:
        return None


def _distance_m(user_lat, user_lng, place: dict) -> int | None:
    lat, lng = place.get("lat"), place.get("lng")
    if not (isinstance(lat, float) and isinstance(lng, float)):
        return None
    if user_lat is None or user_lng is None:
        return None
    return int(round(haversine_km(user_lat, user_lng, lat, lng) * 1000))


async def enrich(
    place_ids: list[str],
    *,
    user_lat: float | None,
    user_lng: float | None,
    language: str = "en",
) -> dict[str, dict]:
    """``{place_id: fields}`` for the given places, from cache or the Places
    API, adding a per-request ``distance_m``. Returns ``{}`` when the feature
    is off. Never raises: a place that can't be enriched is simply absent."""
    if not configured():
        return {}
    wanted = list(dict.fromkeys(p for p in place_ids if isinstance(p, str) and p))[
        : max(0, int(settings.nearby_places_max_enrich))
    ]
    if not wanted:
        return {}
    lang = (language or "en").strip() or "en"

    out: dict[str, dict] = {}
    misses: list[str] = []
    for pid in wanted:
        hit = _cache.get((pid, lang))
        if hit is not None:
            out[pid] = dict(hit)
        else:
            misses.append(pid)

    if misses:
        provider, the_cap = _provider(), cap()
        granted = api_budget_db.reserve(provider, len(misses), the_cap)
        to_call, billed = misses[:granted], 0
        if to_call:
            async with httpx.AsyncClient() as http:
                results = await asyncio.gather(
                    *(_fetch_place(pid, lang, http) for pid in to_call)
                )
            for pid, raw in zip(to_call, results, strict=True):
                if not isinstance(raw, dict):
                    continue  # unbilled refund below
                billed += 1
                mapped = _map_place(raw)
                _cache[(pid, lang)] = mapped
                out[pid] = dict(mapped)
        settled = api_budget_db.settle(provider, granted, billed, the_cap)
        _announce_budget(settled)

    for pid, place in out.items():
        dist = _distance_m(user_lat, user_lng, place)
        if dist is not None:
            place["distance_m"] = dist
    return out


def _announce_budget(settled: dict) -> None:
    """Log when the monthly budget crosses 80 % or the cap (mirrors the
    Tripadvisor notice; no email to keep this low-ceremony)."""
    for event in settled.get("events") or []:
        logger.warning(
            "nearby_places_budget level=%s used=%d cap=%d",
            event,
            settled.get("used"),
            settled.get("cap"),
        )
