from fastapi import APIRouter

from ...agents.getting_around_agent import GettingAroundAgent
from ...core.config import settings
from ...schemas.request import TravelSearchRequest
from ...services.party import clear_client_style

# The spending style is set by the server on /search and chat only
router = APIRouter()


@router.post("/getting-around")
async def get_getting_around(request: TravelSearchRequest):
    clear_client_style(request)
    agent = GettingAroundAgent(agents_dir=settings.agents_dir)
    return await agent.run(request)
