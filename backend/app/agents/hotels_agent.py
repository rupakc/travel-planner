import logging
from urllib.parse import urlparse

from ..schemas.request import TravelSearchRequest
from ..services.item_images import strip_model_images
from ..services.party import budget_line
from ..services.trip_cost import stamp_hotel_stops
from .base_agent import ToolAgent, _URLSearchMixin, locale_kw, strip_link_verified
from .loader import load_agent_definition

logger = logging.getLogger(__name__)

_SOURCE_DOMAINS = {
    "booking": "booking.com",
    "booking.com": "booking.com",
    "expedia": "expedia.com",
    "expedia.com": "expedia.com",
    "agoda": "agoda.com",
    "agoda.com": "agoda.com",
    "hotels.com": "hotels.com",
    "hostelworld": "hostelworld.com",
    "hostelworld.com": "hostelworld.com",
    "trip.com": "trip.com",
}

_DOMAIN_TO_SOURCE = {
    "booking.com": "booking.com",
    "expedia.com": "expedia.com",
    "agoda.com": "agoda.com",
    "hotels.com": "hotels.com",
    "hostelworld.com": "hostelworld.com",
    "trip.com": "trip.com",
}


def _url_to_source(url: str) -> str:
    try:
        host = urlparse(url).netloc.lower().replace("www.", "")
    except Exception:
        return "web"
    for domain, source_name in _DOMAIN_TO_SOURCE.items():
        if host == domain or host.endswith("." + domain):
            return source_name
    return host or "web"


def _normalize_source_key(source: str) -> str:
    return source.lower().replace(" ", "").replace("_", "").strip()


class HotelsAgent(ToolAgent, _URLSearchMixin):
    def __init__(self, agents_dir: str):
        super().__init__(load_agent_definition(agents_dir, "hotels"))

    async def run(
        self, request: TravelSearchRequest, filters: dict | None = None
    ) -> dict:
        nights = (
            (request.return_date - request.departure_date).days
            if request.return_date
            else 7
        )
        # On a multi-city trip the dates are the whole trip's, and each hotel
        # is for one city's part of them (given below when it is known).
        if request.is_multi_city:
            stay_lines = (
                f"Trip starts: {request.departure_date}\n"
                f"Trip ends: {request.return_date or 'N/A'}\n"
                + (
                    f"Nights on the whole trip, across all cities: {nights}\n"
                    if request.return_date
                    else ""
                )
            )
        else:
            stay_lines = (
                f"Check-in: {request.departure_date}\n"
                f"Check-out: {request.return_date or 'N/A'}\n"
                f"Number of nights: {nights}\n"
            )
        prompt = (
            f"Find hotels in {request.destination} (identify the country and use the full location, e.g. 'Tokyo, Japan').\n"
            f"{stay_lines}"
            f"Number of travelers: {request.num_travelers}\n"
            f"Budget: {budget_line(request)}\n"
            f"Return 12 hotels across all four budget tiers (luxury, premium, mid-range, budget). Include source and source_snippet for each.\n"
            f"Traveler profile: {request.traveler_context}"
        )
        if request.multi_city_context:
            prompt += (
                f"\n{request.multi_city_context}\n"
                f"MANDATORY COVERAGE: at least 3 hotels for EACH city "
                f"({', '.join(request.destinations)}) — never skip a city — "
                "still covering multiple budget tiers per city. Order the "
                "results city by city in trip order. Write each hotel's "
                "'city' exactly as the city is named in this list."
            )
            if request.return_date:
                # Each city's own stay: a hotel there is booked for these
                # nights only, never for the whole trip.
                stays = "; ".join(
                    f"{s['city']}: {s['nights']} night(s), "
                    f"{s['start_date']} to {s['end_date']}"
                    for s in request.city_stays or []
                )
                prompt += (
                    f"\nSTAY PER CITY: {stays}. Price each hotel for the "
                    "nights in ITS OWN city only: total_price_usd = "
                    "price_per_night_usd x that city's nights."
                )
            else:
                # Without a return date nobody knows how long each stay is:
                # no nights are stated and no total is asked for.
                prompt += (
                    "\nThe nights in each city are not known: give "
                    "price_per_night_usd only and leave total_price_usd out."
                )
        if request.taste_context:
            prompt += (
                f"\n{request.taste_context}\n"
                "Weight the result mix toward this profile's preferred tier while "
                "still covering all four tiers."
            )

        if filters:
            lines = ["\n\n--- MANDATORY HOTEL FILTERS (strictly enforce these) ---"]
            if filters.get("num_beds") is not None:
                lines.append(
                    f"BEDS: Only rooms with at least {filters['num_beds']} bed(s). Mention bed count in amenities or description."
                )
            if filters.get("max_price_per_night_usd") is not None:
                lines.append(
                    f"PRICE: Maximum ${int(filters['max_price_per_night_usd'])} per night. Exclude any hotel above this nightly rate."
                )
            if filters.get("wifi_quality"):
                quality = filters["wifi_quality"]
                desc = {
                    "basic": "basic/free WiFi",
                    "good": "good/reliable WiFi suitable for video calls",
                    "excellent": "excellent high-speed WiFi",
                }
                lines.append(
                    f"WIFI: Only hotels with {desc.get(quality, quality)}. Include wifi_quality field in each result (basic/good/excellent)."
                )
            if filters.get("max_distance_from_center_km") is not None:
                lines.append(
                    f"LOCATION: Only hotels within {filters['max_distance_from_center_km']} km of the city center. Include distance_from_center_km in each result."
                )
            if filters.get("private_washroom"):
                lines.append(
                    "BATHROOM: Only hotels/rooms with a private en-suite bathroom/washroom. Exclude shared-bathroom options."
                )
            lines.append("--- END FILTERS ---")
            prompt += "\n".join(lines)

        self._destination = request.destination
        self._destinations = tuple(request.destinations or ())
        data = strip_link_verified(
            strip_model_images(await self.execute(prompt, **locale_kw(request)))
        )
        # Multi-city: which stop each hotel is in (for the money ledger), and
        # its total for that stop's nights. Without a return date the split
        # of the trip is only a guess, so no total is worked out.
        stays = request.city_stays if request.return_date else None
        stamp_hotel_stops(
            data, request.destinations, [s["nights"] for s in stays] if stays else None
        )
        return data

    _MAX_ENRICH = 12

    async def _enrich_urls(self, data: dict) -> dict:
        hotels = data.get("results", [])
        if not hotels:
            return data

        # Destination words never count as distinctive: "Hotel Berlin" must
        # not match a "Hotels in Berlin" listing page.
        exclude = (self._destination or "", *getattr(self, "_destinations", ()))

        for hotel in hotels[: self._MAX_ENRICH]:
            name = hotel.get("name", "")
            if not name:
                continue
            source = hotel.get("source", "")
            source_key = _normalize_source_key(source)
            domain = _SOURCE_DOMAINS.get(source_key)

            # Use platform name as a search hint, not a site: restriction
            # (DuckDuckGo site: is unreliable for large booking platforms)
            hint = domain or "hotel"
            url = await self._search_url(
                f"{name} {self._destination} {hint} book",
                match_name=name,
                exclude_words=exclude,
            )

            # Fallback: try the hotel's official website
            if not url:
                url = await self._search_url(
                    f"{name} {self._destination} official website",
                    match_name=name,
                    exclude_words=exclude,
                )

            hotel["link_verified"] = bool(url)
            if url:
                hotel["booking_url"] = url
                hotel["source"] = _url_to_source(url)
                logger.info(f"Hotel URL: {name} -> {url} (source: {hotel['source']})")

        return data
