from fastapi import APIRouter

from ...agents.itinerary_agent import ItineraryAgent
from ...core.config import settings
from ...schemas.request import TravelSearchRequest
from ...services.party import clear_client_style

# The spending style is set by the server on /search and chat only
router = APIRouter()


@router.post("/itinerary")
async def get_itinerary(request: TravelSearchRequest):
    clear_client_style(request)
    agent = ItineraryAgent(agents_dir=settings.agents_dir)
    return await agent.run(request)
