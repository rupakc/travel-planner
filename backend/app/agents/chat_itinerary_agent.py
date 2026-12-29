import asyncio
import logging

from ..core import llm
from ..schemas.request import TravelSearchRequest
from ..services.party import budget_line
from .base_agent import (
    _MAX_RETRIES,
    BaseAgent,
    locale_kw,
    with_language,
    with_trip_guidance,
)
from .loader import load_agent_definition

# Runs on the fast agent model (core.llm role "agent"). With the concise
# prompt schema (no notes), an 11-day multi-city itinerary uses ~2500-3500
# tokens — well within this cap, which keeps generation at ~20-25 s.
_MAX_TOKENS = 8192

logger = logging.getLogger(__name__)


# What the plan's cost figures cover, as chat-itinerary.md defines them: per
# person, activities and meals only. Stamped by the server, never the model,
# so a client labels the total that way only for a plan written under this
# definition (a plan saved or restored from before it carries no stamp).
COST_COVERS = "person_activities_meals"


def stamp_costs(result):
    if (
        isinstance(result, dict)
        and not result.get("error")
        and isinstance(result.get("trip_summary"), dict)
    ):
        result["trip_summary"]["cost_covers"] = COST_COVERS
    return result


class ChatItineraryAgent(BaseAgent):
    def __init__(self, agents_dir: str):
        super().__init__(load_agent_definition(agents_dir, "chat-itinerary"))

    async def execute(
        self, prompt: str, locale: str | None = None, trip_context=None
    ) -> dict:
        """Override: stricter conciseness rules and an 8k output budget.
        ``trip_context`` is the trip-settings guidance from ``locale_kw``."""
        guidance = self.trip_guidance(trip_context)
        for attempt in range(1, _MAX_RETRIES + 1):
            try:
                system = (
                    self.definition.system_prompt
                    + "\n\nReturn ONLY valid JSON. No prose, no markdown fences, no tool calls."
                    "\nCONCISENESS IS CRITICAL — the JSON must fit within the output token limit:"
                    "\n- Every string value ≤ 10 words (activity, place, why, highlight, tip, cuisine)"
                    "\n- Omit the 'tip' field on morning/afternoon/evening slots entirely"
                    "\n- places_to_see: exactly 2 entries per day, 'why' ≤ 6 words"
                    "\n- dining: exactly 2 entries per day"
                    "\n- intercity_travel options: exactly 2 per leg"
                    "\n- hotel 'highlight': ≤ 8 words"
                )
                system = with_trip_guidance(system, guidance)
                system = with_language(system, locale)
                response = await llm.generate(
                    [{"role": "user", "content": prompt}],
                    role="agent",
                    system=system,
                    max_tokens=_MAX_TOKENS,
                    json_output=True,
                    label="chat-itinerary",
                )
                result_text = response.text
                logger.info(
                    f"ChatItineraryAgent raw response: {len(result_text)} chars, "
                    f"truncated={response.truncated}"
                )
                if response.truncated:
                    logger.warning(
                        "ChatItineraryAgent hit max_tokens — JSON will be truncated. "
                        f"Response was {len(result_text)} chars. Attempting parse anyway."
                    )
            except Exception as e:
                if isinstance(e, llm.LLMError) and e.user_facing:
                    return e.as_result()
                logger.error(
                    f"ChatItineraryAgent API call failed (attempt {attempt}): {e}"
                )
                if attempt < _MAX_RETRIES:
                    await asyncio.sleep(0.5)
                    continue
                return {"error": str(e)}

            parsed = self._parse_json(result_text)
            if parsed:
                days = parsed.get("days", [])
                logger.info(
                    f"ChatItineraryAgent parsed OK: {len(days)} days, "
                    f"total_cost=${parsed.get('total_estimated_cost_usd', '?')}"
                )
                return parsed
            logger.warning(
                f"ChatItineraryAgent JSON parse failed (attempt {attempt}), "
                f"first 200 chars: {result_text[:200]!r}"
            )
            if attempt < _MAX_RETRIES:
                await asyncio.sleep(0.5)

        return {"error": f"No parseable result after {_MAX_RETRIES} attempts"}

    async def run(
        self,
        request: TravelSearchRequest,
        destinations: list[str] | None = None,
        hotel_hint: str | None = None,
    ) -> dict:
        is_multi = bool(destinations and len(destinations) > 1)
        logger.info(
            f"ChatItineraryAgent.run(): destination={request.destination!r}, "
            f"destinations={destinations}, multi={is_multi}, "
            f"dates={request.departure_date}→{request.return_date}"
        )
        nights = (
            (request.return_date - request.departure_date).days
            if request.return_date
            else 7
        )
        interests_str = (
            ", ".join(request.interests) if request.interests else "general travel"
        )

        if is_multi:
            # Preserve exactly the order the user gave — flights, weather and
            # hotel stays are all planned against this sequence.
            optimized = list(destinations)
            n = len(optimized)
            base = max(2, nights // n)
            extra = nights - base * n
            city_nights = [base] * n
            for i in range(extra):
                city_nights[(n // 2 + i) % n] += 1

            city_lines = []
            current_day = 1
            for city, cn in zip(optimized, city_nights):
                end_day = current_day + cn - 1
                city_lines.append(
                    f"  {city}: Days {current_day}–{end_day} ({cn} nights)"
                )
                current_day += cn + 1

            total_days = nights + (n - 1)
            prompt = (
                f"Build a COMPREHENSIVE {total_days}-day multi-city travel plan.\n"
                f"Origin: {request.origin}\n"
                f"Dates: {request.departure_date} → {request.return_date}\n"
                f"Travelers: {request.num_travelers}\n"
                f"Interests: {interests_str}\n"
                + (f"Budget: {budget_line(request)}\n" if request.budget_usd else "")
                + "\nCITY PLAN (TSP-optimized order — follow exactly):\n"
                + "\n".join(city_lines)
                + "\n\nMANDATORY RULES:\n"
                "1. Follow city order and day ranges EXACTLY.\n"
                "2. Set city + country on EVERY day.\n"
                "3. Insert one TRAVEL DAY between each city pair (is_travel_day: true).\n"
                "4. Include hotel on the FIRST day of each city's stay only.\n"
                "5. Include 2–3 places_to_see and 2 dining entries per non-travel day.\n"
                "6. Give duration_hours on every slot (realistic hours spent there). "
                "Add lat/lng coordinates (decimal degrees) on every slot; for slots "
                "without a specific place, use approximate coordinates of the "
                "neighbourhood or the hotel. Add lat/lng on every place too.\n"
                "7. Include intercity_travel with 2–3 transport options per leg.\n"
                "8. Use YOUR OWN KNOWLEDGE for all recommendations.\n"
                "9. Keep activity descriptions under 20 words.\n"
            )
        else:
            prompt = (
                f"Build a COMPREHENSIVE {nights + 1}-day travel plan for {request.destination}.\n"
                f"Origin: {request.origin}\n"
                f"Dates: {request.departure_date} → {request.return_date} ({nights} nights)\n"
                f"Travelers: {request.num_travelers}\n"
                f"Interests: {interests_str}\n"
                + (f"Budget: {budget_line(request)}\n" if request.budget_usd else "")
                + "\nMANDATORY RULES:\n"
                "1. Day 1: arrival, check-in, gentle intro. Last day: departure.\n"
                "2. Include hotel on Day 1 only.\n"
                "3. Include 2–3 places_to_see and 2 dining entries per non-travel day.\n"
                "4. Give duration_hours on every slot (realistic hours spent there). "
                "Add lat/lng coordinates (decimal degrees) on every slot; for slots "
                "without a specific place, use approximate coordinates of the "
                "neighbourhood or the hotel. Add lat/lng on every place too.\n"
                "5. intercity_travel should have one entry: origin → destination (flight or train).\n"
                "6. Keep activity descriptions under 20 words.\n"
            )

        result = await self.execute(prompt, **locale_kw(request))
        return stamp_costs(result)
