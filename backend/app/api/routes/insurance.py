from fastapi import APIRouter

from ...agents.insurance_agent import InsuranceAgent
from ...core.config import settings
from ...schemas.request import TravelSearchRequest
from ...services.party import clear_client_style
from ...services.verification import attach_verification

# The spending style is set by the server on /search and chat only
router = APIRouter()


@router.post("/insurance")
async def get_insurance(request: TravelSearchRequest):
    """Insurance-only search: ranked, personalized travel-insurance plans with
    coverage, deductibles, inclusions and provider reputation, including
    background URL enrichment for booking links."""
    clear_client_style(request)
    agent = InsuranceAgent(agents_dir=settings.agents_dir)
    result = await agent.run(request)
    if not result.get("error"):
        result = await agent.enrich(result)
    return attach_verification("insurance", result, request)
