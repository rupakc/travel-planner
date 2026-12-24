import math
from datetime import date

from ..schemas.request import TravelSearchRequest
from ..services import crawler_client, crawler_facts
from ..services.party import party_size
from ..services.serp_flights import flight_return_date
from .base_agent import BaseAgent, locale_kw
from .loader import load_agent_definition


def fares_per_person(flights: dict | None, travellers: int) -> dict | None:
    """The fares of a flights section in one unit: per person.

    A live fare (``live_fare is True``) is the total for all travellers; an
    AI-written fare is per person. Averaging the two as they come would hand
    the advisor a "route price" that grows with the party. Returns
    ``{"avg": float, "count": int, "live": int}`` or None without a price.
    """
    n = travellers if isinstance(travellers, int) and travellers >= 1 else 1
    results = flights.get("results") if isinstance(flights, dict) else None
    prices: list[float] = []
    live = 0
    for fare in results if isinstance(results, list) else []:
        if not isinstance(fare, dict):
            continue
        price = fare.get("price_usd")
        if isinstance(price, bool) or not isinstance(price, (int, float)):
            continue
        if not math.isfinite(price) or price <= 0:
            continue
        if fare.get("live_fare") is True:
            live += 1
            price = price / n
        prices.append(float(price))
    if not prices:
        return None
    return {"avg": sum(prices) / len(prices), "count": len(prices), "live": live}


PRICE_STATUSES = ("above_average", "below_average", "average")
RECOMMENDATIONS = ("book_now", "wait")
# What the figure passed by a fare watch is (alert_story.advice)
WATCH_PRICE_KINDS = {
    "typical_mid": "Middle of the typical price range Google reports for this route",
    "latest": "Latest price the app's fare watch observed for this route",
    "lowest": "Lowest price the app's fare watch has observed for this route",
}


def _usable(price) -> bool:
    return (
        isinstance(price, (int, float))
        and not isinstance(price, bool)
        and math.isfinite(price)
        and price > 0
    )


def _own_the_facts(result: dict, per_person: float | None) -> None:
    """The parts of the answer the model must not decide.

    ``current_avg_price_usd`` is the figure the app computed (per person), not
    the model's echo of it. Without a fare there was nothing to judge, so the
    status and its label are null, whatever the model wrote; a status outside
    the three known values is null too. Clients show a status only when it is
    one of the three.
    """
    result["current_avg_price_usd"] = (
        round(per_person, 2) if per_person is not None else None
    )
    result["current_avg_price_covers"] = "person" if per_person is not None else None
    if per_person is None or result.get("price_status") not in PRICE_STATUSES:
        result["price_status"] = None
        result["price_status_label"] = None
    # "book now" or "wait": anything else is no recommendation, never a
    # default one (a client used to read every other value as "wait")
    if result.get("recommendation") not in RECOMMENDATIONS:
        result["recommendation"] = None


def is_showable(result) -> bool:
    """True when a search may stream the advisor's answer as a section.

    The web app before this change draws the status label and one of the two
    tips whatever it is sent (an empty pill for a null label, "Consider
    waiting" for anything but "book_now"). The backend and the app deploy
    independently, so a section without both verdicts is not sent at all:
    no client, old or new, can then show a verdict nobody made.
    """
    return (
        isinstance(result, dict)
        and not result.get("error")
        and result.get("price_status") in PRICE_STATUSES
        and result.get("recommendation") in RECOMMENDATIONS
    )


class PricingAdvisorAgent(BaseAgent):
    def __init__(self, agents_dir: str):
        super().__init__(load_agent_definition(agents_dir, "pricing_advisor"))

    async def run(
        self,
        request: TravelSearchRequest,
        flights: dict | None = None,
        avg_price: float | None = None,
        price_kind: str = "latest",
    ) -> dict:
        """Booking-timing advice.

        From a search, pass ``flights``: the fares found are averaged per
        person whatever their source. From a fare watch, pass ``avg_price``,
        a figure that is the total for all the watch's travellers, and
        ``price_kind`` saying which one it is (``WATCH_PRICE_KINDS``).
        With neither there is no fare to judge, so the result carries no
        price status at all (``price_status`` null): never a guessed "average".
        """
        days_until = (request.departure_date - date.today()).days
        n = party_size(request)

        found = fares_per_person(flights, n)
        per_person: float | None = None
        if found:
            per_person = found["avg"]
            ai = found["count"] - found["live"]
            price_context = (
                f"Average of the {found['count']} fare(s) the app found for these "
                f"dates: ${found['avg']:.0f} USD per person ({found['live']} live "
                f"fare(s), {ai} AI-written estimate(s))\n"
            )
        elif _usable(avg_price):
            per_person = avg_price / n
            price_context = (
                f"{WATCH_PRICE_KINDS.get(price_kind, WATCH_PRICE_KINDS['latest'])}: "
                f"${avg_price:.0f} USD in total for all {n} traveller(s) "
                f"(${per_person:.0f} per person)\n"
            )
        else:
            price_context = (
                "Fare for these dates: not available. You have nothing to judge, "
                "so price_status, price_status_label and current_avg_price_usd "
                "MUST be null.\n"
            )

        # One way (trip_type, or no return date): the fares are outbound-only
        one_way = flight_return_date(request) is None
        trip_line = (
            "Trip type: one-way (no return flight; prices are one-way fares)\n"
            if one_way
            else f"Trip type: round trip (return flight on {request.return_date})\n"
        )
        prompt = (
            f"Route: {request.origin} → {request.destination}\n"
            f"{trip_line}"
            f"Departure date: {request.departure_date}\n"
            f"Days until departure: {days_until}\n"
            f"{price_context}"
            "Give flight booking timing advice from your general knowledge of how "
            "fares on routes like this tend to move. You have no price history "
            "for this route: state tendencies, never measured figures."
        )
        fares = None
        if crawler_client.configured():
            # Typical cached fares for the route and month (a fare cache's view,
            # never a live price), as context and a labelled line in the banner
            fares = await crawler_facts.typical_fares(
                request.origin_iata,
                request.destination_iata,
                request.departure_date.strftime("%Y-%m"),
            )
            if fares:
                prompt += crawler_facts.fares_prompt(fares)
        result = await self.execute(prompt, **locale_kw(request))
        if not isinstance(result, dict) or result.get("error"):
            return result
        _own_the_facts(result, per_person)
        if fares:
            result["typical_fares"] = fares
            result["crawler_sources"] = [fares["source"]]
        return result
