from fastapi import APIRouter

from ...agents.gastronomy_agent import GastronomyAgent
from ...core.config import settings
from ...schemas.request import TravelSearchRequest
from ...services import item_images
from ...services.party import clear_client_style
from ...services.verification import attach_verification

# The spending style is set by the server on /search and chat only
router = APIRouter()


@router.post("/gastronomy")
async def get_gastronomy(request: TravelSearchRequest):
    """Gastronomy-only search (restaurants, street food, markets, must-try
    dishes, delivery apps), including URL + image enrichment."""
    clear_client_style(request)
    agent = GastronomyAgent(agents_dir=settings.agents_dir)
    result = await agent.run(request)
    if not result.get("error"):
        result = await agent.enrich(result)
        # The answer replaces the whole section: its photos must come with it
        result = await item_images.attach_images(
            "gastronomy", result, request, budget_s=item_images.ROUTE_BUDGET_S
        )
    return attach_verification("gastronomy", result, request)
