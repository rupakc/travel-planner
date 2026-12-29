from fastapi import APIRouter

from ...agents.hotels_agent import HotelsAgent
from ...core.config import settings
from ...schemas.request import HotelFilteredSearchRequest, TravelSearchRequest
from ...services import item_images
from ...services.party import clear_client_style
from ...services.verification import attach_verification

# The spending style is set by the server on /search and chat only
router = APIRouter()


@router.post("/hotels")
async def get_hotels(request: TravelSearchRequest):
    clear_client_style(request)
    agent = HotelsAgent(agents_dir=settings.agents_dir)
    return await agent.run(request)


@router.post("/hotels/filtered")
async def get_hotels_filtered(request: HotelFilteredSearchRequest):
    """Run a hotels-only search with optional filters, including URL enrichment."""
    clear_client_style(request)
    agent = HotelsAgent(agents_dir=settings.agents_dir)
    filters = {}
    if request.num_beds is not None:
        filters["num_beds"] = request.num_beds
    if request.max_price_per_night_usd is not None:
        filters["max_price_per_night_usd"] = request.max_price_per_night_usd
    if request.wifi_quality:
        filters["wifi_quality"] = request.wifi_quality
    if request.max_distance_from_center_km is not None:
        filters["max_distance_from_center_km"] = request.max_distance_from_center_km
    if request.private_washroom is not None:
        filters["private_washroom"] = request.private_washroom

    result = await agent.run(request, filters=filters if filters else None)
    if not result.get("error"):
        result = await agent.enrich(result)
        # The answer replaces the whole section: its photos must come with it
        result = await item_images.attach_images(
            "hotels", result, request, budget_s=item_images.ROUTE_BUDGET_S
        )
    # Final (non-pending) label so the chip survives the section replacement
    return attach_verification("hotels", result, request)
