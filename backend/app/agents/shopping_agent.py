"""Shopping agent — where to shop and what to buy, LLM-synthesised.

Mirrors the places-to-see pattern: the model proposes spots and items from its
own knowledge; the server never trusts AI-written ratings, reviews or links.
Ratings/review counts stay null (no grounded source here), map links are built
server-side as real Google Maps *searches*, and learn-more URLs are resolved to
real pages in :meth:`enrich` when a Serper key is configured.
"""

from __future__ import annotations

import logging
import urllib.parse

from ..core.config import settings
from ..schemas.request import TravelSearchRequest
from ..services import grounding
from ..services.item_images import strip_model_images
from ..services.places_url_resolver import SerperPlacesResolver, resolve_top_places
from .base_agent import ToolAgent, locale_kw, strip_link_verified
from .loader import load_agent_definition

logger = logging.getLogger(__name__)


def _maps_search_url(name: str, where: str) -> str:
    """A real Google Maps search (never a fabricated place listing)."""
    q = urllib.parse.quote_plus(f"{name}, {where}" if where else name)
    return f"https://www.google.com/maps/search/?api=1&query={q}"


def _learn_more_url(name: str, destination: str) -> str:
    """A real web search as a learn-more fallback until enrichment resolves a page."""
    q = urllib.parse.quote_plus(f"{name} {destination}")
    return f"https://www.google.com/search?q={q}"


class ShoppingAgent(ToolAgent):
    def __init__(self, agents_dir: str) -> None:
        super().__init__(load_agent_definition(agents_dir, "shopping"))

    async def run(self, request: TravelSearchRequest) -> dict:
        destination = request.destination
        cities = request.destinations if request.is_multi_city else [destination]
        interests_str = (
            ", ".join(request.interests)
            if request.interests
            else "general and local specialities"
        )
        nights = (
            (request.return_date - request.departure_date).days
            if request.return_date and request.departure_date
            else 7
        )
        ground = grounding.grounding_line(request)
        prompt = (
            f"Find the best shopping in {destination} — both places to shop "
            "(markets, districts, stores, artisan workshops) and distinctive things "
            "to buy (souvenirs, local crafts, specialities).\n"
            + (f"{ground}\n" if ground else "")
            + f"Traveler interests: {interests_str}. Trip duration: {nights} nights.\n"
            f"Traveler profile: {request.traveler_context}\n\n"
            "Return 10–16 recommendations (a healthy mix of spots and items), aligned "
            "to the traveller's taste, most compelling first. Favour makers and places "
            "with a positive local-community impact. JSON only."
        )
        if request.multi_city_context:
            # Scale the per-city minimum down for long itineraries so the JSON
            # stays within the model's output-token cap (truncation would drop a
            # whole city).
            min_each = 3 if len(cities) <= 3 else 2
            prompt += (
                f"\n{request.multi_city_context}\n"
                f"MANDATORY COVERAGE: give at least {min_each} recommendations for "
                f"EACH of the {len(cities)} cities ({', '.join(cities)}) — never "
                "skip a city, and DO cover the intermediate stopover(s), not only "
                "the final destination. Tag every item with its own 'city' and "
                "list them city by city in trip order."
            )
        if request.serendipity_context:
            prompt += f"\n{request.serendipity_context}"

        # The model synthesises recommendations → structured JSON. Strip any
        # model-written images / link-verified flags before trusting the output.
        result = strip_link_verified(
            strip_model_images(await self.execute(prompt, **locale_kw(request)))
        )
        if result.get("error"):
            return result

        # Grounding guard: drop any spot clearly in a different country.
        result = grounding.filter_section("shopping", result, request)

        for item in result.get("results", []):
            if not isinstance(item, dict):
                continue
            name = item.get("name", "") or ""
            # NEVER invent data: ratings/reviews only from a grounded source
            # (we have none here); links are built/verified server-side.
            item["rating"] = None
            item["review_count"] = None
            item["source"] = None
            if item.get("kind") == "spot" and name:
                where = item.get("city") or item.get("neighbourhood") or destination
                item["maps_url"] = _maps_search_url(name, where)
                item["info_url"] = _learn_more_url(name, where)
            else:
                item["maps_url"] = None
                item["info_url"] = None

        result["_destination"] = destination
        return result

    async def enrich(self, data: dict) -> dict:
        destination = data.pop("_destination", "")
        if not destination or not settings.serper_key:
            return data
        resolver = SerperPlacesResolver(settings.serper_key)
        return await resolve_top_places(resolver, data, destination)
