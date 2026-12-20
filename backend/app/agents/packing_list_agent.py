from ..schemas.request import TravelSearchRequest
from ..services.baggage_sources import attach_sources
from .base_agent import BaseAgent, locale_kw
from .loader import load_agent_definition


class PackingListAgent(BaseAgent):
    def __init__(self, agents_dir: str):
        super().__init__(load_agent_definition(agents_dir, "packing_list"))

    @staticmethod
    def _carriers(flights: dict | None) -> list[str]:
        """Airline names from a flights result (single-trip or multi-city legs),
        de-duplicated in first-seen order. Empty when none are available."""
        if not flights or flights.get("error"):
            return []
        fares: list[dict] = []
        legs = flights.get("legs")
        if isinstance(legs, list):
            for leg in legs:
                if isinstance(leg, dict) and isinstance(leg.get("results"), list):
                    fares.extend(f for f in leg["results"] if isinstance(f, dict))
        if isinstance(flights.get("results"), list):
            fares.extend(f for f in flights["results"] if isinstance(f, dict))

        names: list[str] = []
        for fare in fares:
            for candidate in (
                fare.get("airline"),
                (fare.get("outbound") or {}).get("airline")
                if isinstance(fare.get("outbound"), dict)
                else None,
                (fare.get("return") or {}).get("airline")
                if isinstance(fare.get("return"), dict)
                else None,
            ):
                name = (candidate or "").strip()
                if name and name not in names:
                    names.append(name)
        return names

    async def run(
        self,
        request: TravelSearchRequest,
        weather: dict | None = None,
        activities: dict | None = None,
        flights: dict | None = None,
    ) -> dict:
        trip_days = (
            (request.return_date - request.departure_date).days
            if request.return_date
            else 7
        )

        # Summarise weather (don't pass raw JSON)
        weather_summary = "No weather data available"
        if weather and not weather.get("error") and weather.get("days"):
            days = weather["days"]
            poor_days = sum(1 for d in days if d.get("is_poor"))
            temps = [d["temp_high_c"] for d in days if d.get("temp_high_c") is not None]
            avg_high = round(sum(temps) / len(temps)) if temps else None
            if avg_high is not None:
                weather_summary = f"{len(days)} days, avg high {avg_high}°C, {poor_days} rainy/poor day(s)"
            else:
                weather_summary = f"{len(days)} days, {poor_days} rainy/poor day(s)"

        # Summarise activities (don't pass raw JSON)
        activity_summary = "No specific activities booked"
        if activities and not activities.get("error") and activities.get("results"):
            act_names = [
                a.get("name", "") for a in activities["results"][:8] if a.get("name")
            ]
            activity_summary = (
                ", ".join(act_names) if act_names else "General sightseeing"
            )

        # Airlines for the baggage guidance — reference them when available,
        # otherwise the agent gives route/destination-based general guidance.
        carriers = self._carriers(flights)
        airline_summary = ", ".join(carriers) if carriers else "not specified"

        prompt = (
            f"Trip details:\n"
            f"  Destination: {request.destination_label}\n"
            f"  Duration: {trip_days} nights ({request.departure_date} to {request.return_date or 'open-ended'})\n"
            f"  Travelers: {request.traveler_context}\n"
            f"  Interests: {', '.join(request.interests) if request.interests else 'general'}\n"
            f"  Weather: {weather_summary}\n"
            f"  Planned activities: {activity_summary}\n"
            f"  Airline(s) for this trip: {airline_summary}\n\n"
            "Generate a comprehensive packing list for this trip, including the "
            "baggage guidance object (general carry-on/checked guidance for the "
            "route/airline(s) — label it as guidance to confirm with the airline, "
            "never fabricate exact fees or limits as fact)."
        )
        result = await self.execute(prompt, **locale_kw(request))

        # Deterministic, constitution-safe enrichment: drop any URL the model
        # emitted inside `baggage` and attach only curated, verified official
        # baggage-policy sources. Match against the airlines the model named
        # AND the carriers from the flight results. Additive: `baggage.sources`
        # is new; older clients ignore it. Always leaves ≥1 authority link.
        if isinstance(result, dict) and not result.get("error"):
            baggage = result.get("baggage")
            if isinstance(baggage, dict):
                model_airlines = baggage.get("airlines")
                names = list(carriers)
                if isinstance(model_airlines, list):
                    names += [a for a in model_airlines if isinstance(a, str)]
                attach_sources(baggage, names)
        return result
