from fastapi import APIRouter

from ...agents.events_agent import EventsAgent
from ...core.config import settings
from ...schemas.request import TravelSearchRequest
from ...services.party import clear_client_style

# The spending style is set by the server on /search and chat only
router = APIRouter()


@router.post("/events")
async def get_events(request: TravelSearchRequest):
    """Find festivals, concerts, exhibitions and seasonal happenings during the trip."""
    clear_client_style(request)
    agent = EventsAgent(agents_dir=settings.agents_dir)
    return await agent.run(request)
