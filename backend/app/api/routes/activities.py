from fastapi import APIRouter

from ...agents.activities_agent import ActivitiesAgent
from ...core.config import settings
from ...schemas.request import ActivityFilteredSearchRequest, TravelSearchRequest
from ...services import item_images
from ...services.party import clear_client_style
from ...services.verification import attach_verification

# The spending style is set by the server on /search and chat only
router = APIRouter()


@router.post("/activities")
async def get_activities(request: TravelSearchRequest):
    clear_client_style(request)
    agent = ActivitiesAgent(agents_dir=settings.agents_dir)
    return await agent.run(request)


@router.post("/activities/filtered")
async def get_activities_filtered(request: ActivityFilteredSearchRequest):
    """Run an activities-only search with optional filters, including URL enrichment."""
    clear_client_style(request)
    agent = ActivitiesAgent(agents_dir=settings.agents_dir)
    filters = {}
    if request.filter_interests:
        filters["filter_interests"] = request.filter_interests
    if request.max_price_usd is not None:
        filters["max_price_usd"] = request.max_price_usd
    if request.available_from:
        filters["available_from"] = request.available_from
    if request.available_to:
        filters["available_to"] = request.available_to
    if request.min_rating is not None:
        filters["min_rating"] = request.min_rating

    result = await agent.run(request, filters=filters if filters else None)
    if not result.get("error"):
        result = await agent.enrich(result)
        # The answer replaces the whole section: its photos must come with it
        result = await item_images.attach_images(
            "activities", result, request, budget_s=item_images.ROUTE_BUDGET_S
        )
    # Final (non-pending) label so the chip survives the section replacement
    return attach_verification("activities", result, request)
