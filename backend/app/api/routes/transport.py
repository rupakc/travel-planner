from fastapi import APIRouter

from ...agents.transport_agent import TransportAgent
from ...core.config import settings
from ...schemas.request import TravelSearchRequest
from ...services.party import clear_client_style

# The spending style is set by the server on /search and chat only
router = APIRouter()


@router.post("/transport")
async def get_transport(request: TravelSearchRequest):
    clear_client_style(request)
    agent = TransportAgent(agents_dir=settings.agents_dir)
    return await agent.run(request)
