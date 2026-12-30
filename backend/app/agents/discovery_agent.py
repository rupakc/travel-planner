from ..schemas.request import DiscoveryRequest, wants_flights
from ..services.party import budget_line, party_size
from .base_agent import BaseAgent, locale_kw
from .loader import load_agent_definition
from .static_results import find_visa_row


def _label_costs(result, travellers: int) -> None:
    """Say what each cost range covers, so no client has to guess.

    The range is written by the model (``cost_basis: "agent"``: an estimate,
    never an observed price) and the prompt asks for the whole party's trip,
    flights included (``cost_covers: "party"``, ``cost_travelers``). Set here,
    never by the model: anything it wrote under these names is replaced.
    """
    if not isinstance(result, dict) or not isinstance(result.get("destinations"), list):
        return
    for dest in result["destinations"]:
        if not isinstance(dest, dict):
            continue
        dest["cost_basis"] = "agent"
        dest["cost_covers"] = "party"
        dest["cost_travelers"] = travellers


def _ground_modes(request: DiscoveryRequest) -> list[str]:
    """Selected ground modes (flight dropped), in the request's order."""
    return [m for m in (request.transport_modes or []) if m != "flight"]


def _apply_ground(result, modes: list[str]) -> None:
    """Ground-only: a flight duration/label would be dishonest, so drop both and
    keep the model's overland ``transport_label`` (coerced to a clean string or
    None). Deterministic, so the honesty holds whatever the model returns."""
    if not isinstance(result, dict):
        return
    for dest in result.get("destinations", []) or []:
        if not isinstance(dest, dict):
            continue
        dest["flight_duration_hours"] = None
        dest["flight_duration_label"] = None
        label = dest.get("transport_label")
        dest["transport_label"] = (
            label.strip() if isinstance(label, str) and label.strip() else None
        )


class DiscoveryAgent(BaseAgent):
    def __init__(self, agents_dir: str):
        super().__init__(load_agent_definition(agents_dir, "discovery"))

    async def run(
        self, request: DiscoveryRequest, taste_context: str | None = None
    ) -> dict:
        trip_days = (
            (request.return_date - request.departure_date).days
            if request.return_date
            else 7
        )
        travellers = party_size(request)
        interest_str = (
            ", ".join(request.interests) if request.interests else "general tourism"
        )
        prompt = (
            f"Traveler profile:\n"
            f"  Departure city: {request.origin}\n"
            f"  Nationality: {request.nationality}\n"
            f"  Budget: {budget_line(request)}\n"
            f"  Trip duration: {trip_days} nights ({request.departure_date} to {request.return_date or 'open-ended'})\n"
            f"  Travelers: {request.adults} adult(s)"
            + (f", {request.children} child(ren)" if request.children else "")
            + (f", {request.seniors} senior(s)" if request.seniors else "")
            + (f", {request.infants} infant(s)" if request.infants else "")
            + "\n"
            f"  Interests: {interest_str}\n\n"
            + (f"{taste_context}\n" if taste_context else "")
            + "Suggest 5 destinations that best match this profile. Vary by region when possible.\n"
            f"estimated_cost_usd_low/high: the whole trip for ALL {travellers} "
            "traveller(s) together, flights included."
        )
        # Ground-only (flights deselected): price and reach the trip by the
        # chosen overland mode(s), not flights. Appended only in this case, so a
        # default (flights) discover prompt is byte-identical to before.
        modes = _ground_modes(request)
        ground_only = not wants_flights(request)
        if ground_only and modes:
            mode_str = ", ".join(modes)
            prompt += (
                f"\n\nTRANSPORT (this OVERRIDES 'flights included' above): the "
                f"traveller will NOT fly — they travel by {mode_str} only. Suggest "
                f"destinations reachable OVERLAND from {request.origin} by "
                f"{mode_str}, and base estimated_cost_usd_low/high on {mode_str} "
                "travel (NOT flights) plus stay, food, local transport and "
                "activities. Set flight_duration_hours and flight_duration_label to "
                'null; instead give "transport_label": a short overland-journey '
                f'note (e.g. "~3h by train from {request.origin}").'
            )
        result = await self.execute(prompt, **locale_kw(request))
        _label_costs(result, travellers)
        if ground_only and modes:
            _apply_ground(result, modes)

        # Override LLM visa guesses with authoritative _VISA_TABLE data
        for dest in result.get("destinations", []):
            if not isinstance(dest, dict):
                continue  # model junk: never a crash
            place = ", ".join(p for p in (dest.get("city"), dest.get("country")) if p)
            visa_info = find_visa_row(request.nationality, place)
            if visa_info:
                dest["visa_type"] = visa_info.get(
                    "visa_type", dest.get("visa_type", "verify")
                )
                dest["visa_verified"] = True
            else:
                dest["visa_verified"] = False  # UI shows amber "Verify" badge
        return result
