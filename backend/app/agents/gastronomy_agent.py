"""Gastronomy agent — restaurants, local food, street food, markets, must-try
dishes, Michelin tables and food-delivery apps, LLM-synthesised.

Mirrors the shopping/places pattern: the model proposes eateries and dishes
from its own knowledge; the server NEVER trusts AI-written ratings, reviews or
links. Ratings/review counts stay null (no grounded source here), map and
learn-more links are built server-side as real Google searches, delivery-app
links come from the curated server registry, and real pages are resolved in
:meth:`enrich` when a Serper key is configured.
"""

from __future__ import annotations

import logging
import urllib.parse

from ..core.config import settings
from ..schemas.request import TravelSearchRequest
from ..services import budget_fit, delivery_apps, grounding
from ..services.item_images import strip_model_images
from ..services.places_url_resolver import SerperPlacesResolver, resolve_top_places
from .base_agent import ToolAgent, locale_kw, strip_link_verified
from .loader import load_agent_definition

logger = logging.getLogger(__name__)


def _as_str_list(value: object) -> list[str]:
    """Coerce an untrusted model value into a list of non-empty strings.

    The model sometimes emits a list-typed field (dietary, must_try,
    highlights, specialties) as a bare string, a number or null. Clients
    assume a list (web rendered it with ``.join`` / ``.map``), so normalise
    here — never invent data, only reshape it.
    """
    if isinstance(value, list):
        items = value
    elif value is None:
        return []
    else:
        items = [value]
    out: list[str] = []
    for v in items:
        if isinstance(v, str):
            s = v.strip()
        elif isinstance(v, (int, float)) and not isinstance(v, bool):
            s = str(v)
        else:
            s = ""
        if s:
            out.append(s)
    return out


def _maps_search_url(name: str, where: str) -> str:
    """A real Google Maps search (never a fabricated place listing)."""
    q = urllib.parse.quote_plus(f"{name}, {where}" if where else name)
    return f"https://www.google.com/maps/search/?api=1&query={q}"


def _learn_more_url(name: str, destination: str) -> str:
    """A real web search as a learn-more fallback until enrichment resolves a page."""
    q = urllib.parse.quote_plus(f"{name} {destination}")
    return f"https://www.google.com/search?q={q}"


def _reservation_url(name: str, where: str) -> str:
    """An honest web search for reservations (never a fabricated booking link)."""
    q = urllib.parse.quote_plus(f"{name} {where} reservation")
    return f"https://www.google.com/search?q={q}"


class GastronomyAgent(ToolAgent):
    def __init__(self, agents_dir: str) -> None:
        super().__init__(load_agent_definition(agents_dir, "gastronomy"))

    async def run(self, request: TravelSearchRequest) -> dict:
        destination = request.destination
        cities = request.destinations if request.is_multi_city else [destination]
        interests_str = (
            ", ".join(request.interests)
            if request.interests
            else "general and local food"
        )
        nights = (
            (request.return_date - request.departure_date).days
            if request.return_date and request.departure_date
            else 7
        )
        ground = grounding.grounding_line(request)
        prompt = (
            f"Recommend the best food and dining in {destination} — restaurants, "
            "local food chains, well-known international chains, standout street "
            "food, food markets, must-try local dishes, any Michelin/world-renowned "
            "tables, and the food-delivery apps that operate there.\n"
            + (f"{ground}\n" if ground else "")
            + f"Traveler interests: {interests_str}. Trip duration: {nights} nights.\n"
            f"Traveler profile: {request.traveler_context}\n\n"
            "Align closely to the traveller's taste and dietary needs. Return the "
            "JSON shape exactly (results, street_food_markets, must_try_dishes, "
            "delivery_apps), most compelling first. JSON only."
        )
        if request.multi_city_context:
            # Scale the per-city minimum down for long itineraries so a 4-5 city
            # trip can't push the JSON past the model's output-token cap (which
            # would truncate and drop a whole city); short trips get the fuller
            # mandate.
            min_each = 4 if len(cities) <= 3 else 2
            prompt += (
                f"\n{request.multi_city_context}\n"
                f"MANDATORY COVERAGE: give at least {min_each} eateries (the "
                f"`results` list) for EACH of the {len(cities)} cities "
                f"({', '.join(cities)}) — never skip a city, and DO cover the "
                "intermediate stopover(s), not only the final destination. "
                "Also give street food / markets and must-try dishes for EACH "
                "city, and delivery apps for each city's country. Tag every item "
                "with its own 'city' and list them city by city in trip order."
            )
        if request.serendipity_context:
            prompt += f"\n{request.serendipity_context}"
        if request.taste_context:
            prompt += (
                f"\n{request.taste_context}\n"
                "Bias the dining choices toward this profile, but still include "
                "variety and the local classics."
            )
        band = getattr(request, "carbon_band", None)
        if band and getattr(request, "carbon_appetite", None) is not None:
            prompt += (
                f"\nCARBON PREFERENCE: the traveller's carbon appetite is '{band}'. "
                "Weight the mix toward lower-footprint dining (plant-forward, local, "
                "seasonal) and set each item's carbon_level honestly; still include "
                "the destination's essential dishes."
            )
        prompt += budget_fit.gastronomy_rule(request)

        # The model synthesises recommendations → structured JSON. Strip any
        # model-written images / link-verified flags before trusting the output.
        result = strip_link_verified(
            strip_model_images(await self.execute(prompt, **locale_kw(request)))
        )
        if result.get("error"):
            return result

        # Grounding guard: drop any eatery clearly in a different country.
        result = grounding.filter_section("gastronomy", result, request)

        for item in result.get("results", []):
            if not isinstance(item, dict):
                continue
            name = item.get("name", "") or ""
            # NEVER invent data: ratings/reviews only from a grounded source
            # (we have none here); links are built/verified server-side.
            item["rating"] = None
            item["review_count"] = None
            item["source"] = None
            # Coerce untrusted list fields so no client crashes rendering them.
            item["dietary"] = _as_str_list(item.get("dietary"))
            item["must_try"] = _as_str_list(item.get("must_try"))
            item["highlights"] = _as_str_list(item.get("highlights"))
            if name:
                where = item.get("city") or item.get("neighbourhood") or destination
                item["maps_url"] = _maps_search_url(name, where)
                item["info_url"] = _learn_more_url(name, where)
                item["reservation_url"] = _reservation_url(name, where)
            else:
                item["maps_url"] = None
                item["info_url"] = None
                item["reservation_url"] = None

        for market in result.get("street_food_markets", []):
            if not isinstance(market, dict):
                continue
            name = market.get("name", "") or ""
            market["source"] = None
            market["specialties"] = _as_str_list(market.get("specialties"))
            market["highlights"] = _as_str_list(market.get("highlights"))
            if name:
                where = market.get("city") or market.get("location") or destination
                market["maps_url"] = _maps_search_url(name, where)
                market["info_url"] = _learn_more_url(name, where)
            else:
                market["maps_url"] = None
                market["info_url"] = None

        for dish in result.get("must_try_dishes", []):
            if isinstance(dish, dict):
                dish["dietary"] = _as_str_list(dish.get("dietary"))

        # Delivery-app links are attached from the curated server registry.
        if isinstance(result.get("delivery_apps"), list):
            result["delivery_apps"] = delivery_apps.attach_delivery_links(
                result["delivery_apps"], destination
            )

        result["_destination"] = destination
        return result

    async def enrich(self, data: dict) -> dict:
        destination = data.pop("_destination", "")
        if not destination or not settings.serper_key:
            return data
        resolver = SerperPlacesResolver(settings.serper_key)
        return await resolve_top_places(resolver, data, destination)
