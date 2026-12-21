"""Plan Namer agent: a short, catchy, human trip name — never an airport code.

The agent (``PlanNamerAgent``) asks the model for one evocative name. The pure
``fallback_name`` builds a deterministic, code-free name ("Tokyo in April",
"Kyoto & Osaka escape") for when the model is unavailable or returns something
unusable — so the route always answers with a real city, never a bare code.
"""

from __future__ import annotations

import re
from datetime import date

from .base_agent import BaseAgent
from .loader import load_agent_definition

_MAX_NAME_LEN = 60
# A bare three-letter token that looks like an IATA / metro code.
_CODE_TOKEN = re.compile(r"\b[A-Z]{3}\b")
_MONTHS = (
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
)


def _month_name(departure_date: str | None) -> str | None:
    """ "April" for an ISO ``YYYY-MM-DD`` departure date, else None."""
    if not departure_date or not isinstance(departure_date, str):
        return None
    try:
        return _MONTHS[date.fromisoformat(departure_date.strip()[:10]).month - 1]
    except (ValueError, IndexError):
        return None


def _places(destination: str, destinations: list[str] | None) -> list[str]:
    """The trip's place names, in order, de-duplicated and stripped of any
    code-looking tokens (so a fallback never surfaces a raw code)."""
    raw = list(destinations) if destinations else []
    if destination:
        raw.append(destination)
    seen: list[str] = []
    for place in raw:
        if not isinstance(place, str):
            continue
        # Drop a leading "CDG — " style code prefix and bare code tokens.
        name = re.sub(r"^[A-Z]{3}\s*[-—:]\s*", "", place.strip())
        name = name.split(",")[0].strip()
        if name and not _CODE_TOKEN.fullmatch(name) and name not in seen:
            seen.append(name)
    return seen


def fallback_name(
    destination: str,
    destinations: list[str] | None = None,
    departure_date: str | None = None,
) -> str:
    """A deterministic, code-free plan name used when the model is unavailable.

    One city → "Tokyo in April" (or just "Tokyo" without a date); two or more →
    "Kyoto & Osaka escape" / "Kyoto, Osaka & Tokyo escape". Always clamped to
    ``_MAX_NAME_LEN`` and never contains an airport code."""
    places = _places(destination, destinations)
    if not places:
        return "My Trip"
    if len(places) == 1:
        month = _month_name(departure_date)
        name = f"{places[0]} in {month}" if month else places[0]
    elif len(places) == 2:
        name = f"{places[0]} & {places[1]} escape"
    else:
        name = f"{', '.join(places[:-1])} & {places[-1]} escape"
    return clean_name(name, destination, destinations, departure_date)


def clean_name(
    name: str,
    destination: str,
    destinations: list[str] | None = None,
    departure_date: str | None = None,
) -> str:
    """Sanitise a candidate name: strip quotes/whitespace, clamp to 60 chars,
    and reject it (→ deterministic fallback) if it is empty or still carries a
    bare airport/IATA code token."""
    cleaned = (name or "").strip().strip("\"'“”‘’").strip()
    cleaned = re.sub(r"\s+", " ", cleaned)
    if len(cleaned) > _MAX_NAME_LEN:
        cleaned = cleaned[:_MAX_NAME_LEN].rstrip(" ,-—&")
    if not cleaned or _CODE_TOKEN.search(cleaned):
        return fallback_name(destination, destinations, departure_date)
    return cleaned


class PlanNamerAgent(BaseAgent):
    """Produces one short, catchy, code-free trip name for a saved plan."""

    def __init__(self, agents_dir: str):
        super().__init__(load_agent_definition(agents_dir, "plan_namer"))

    async def run(
        self,
        destination: str,
        destinations: list[str] | None = None,
        interests: list[str] | None = None,
        departure_date: str | None = None,
        return_date: str | None = None,
        trip_type: str | None = None,
        locale: str | None = None,
    ) -> dict:
        """Return ``{"name": "..."}``. On model failure or an unusable reply,
        return the deterministic ``fallback_name`` — never a bare code and
        never an ``error``."""
        places = _places(destination, destinations)
        where = " then ".join(places) if places else (destination or "the destination")
        lines = [f"Destination(s): {where}"]
        if interests:
            picked = [i for i in interests if isinstance(i, str) and i.strip()][:6]
            if picked:
                lines.append(f"Traveler interests: {', '.join(picked)}")
        month = _month_name(departure_date)
        if month:
            lines.append(f"Travel month: {month}")
        if departure_date and return_date:
            lines.append(f"Dates: {departure_date} to {return_date}")
        if trip_type == "one_way":
            lines.append("Trip type: one-way")
        lines.append(
            "Invent ONE catchy trip name and return the JSON. Remember: no "
            "airport or IATA codes, use the real place names."
        )
        result = await self.execute("\n".join(lines), locale=locale)
        name = result.get("name") if isinstance(result, dict) else None
        return {
            "name": clean_name(
                name if isinstance(name, str) else "",
                destination,
                destinations,
                departure_date,
            )
        }
