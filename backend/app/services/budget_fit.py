"""Results within the budget: what each agent is told, and what the server
checks afterwards.

The budget on a request is for the whole party and the whole trip. Before
this module the hotels agent was told that amount and, in the same breath,
to "return 12 hotels across all four budget tiers (luxury, premium,
mid-range, budget)", so a $600 room came back for a $1,500 trip; the
activities, places and events agents were not told the budget at all.

Two halves, both pure (no model, no network):

- :func:`limits` turns the budget into the ceiling that follows for each
  kind of item **in the item's own unit** (a nightly rate per room, a price
  per person), so no model has to do that arithmetic or guess the units,
  and the ``*_rule`` functions word it for each agent's prompt. A request
  without a budget gets ``None`` / ``""`` from every one of them, so its
  prompts are byte-identical to before.
- :func:`mark_section` judges every item the model returned with the one
  money arithmetic (``services/trip_cost.item_party_cost``) and writes
  ``budget_fit`` on it: ``over`` when the item ALONE costs the party more
  than the whole trip budget (certain whatever else is picked), ``within``
  when it does not, ``unknown`` when it has no usable price (never ``over``,
  never hidden). ``budget_fit_cost`` is the amount it was judged on.

The apps hide ``over`` items by default behind one plain sentence; they run
the same arithmetic themselves when a server did not send the verdict.
The hand-worked cases both halves and both apps share are in
``tests/fixtures/budget_fit/cases.json``.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass

from . import trip_cost
from .party import budget_line, party_size

# The Budget planner's one fixed share (frontend/src/utils/budgetPlanner.js
# and Android BudgetPlanner.kt, ACTIVITY_SHARE): 15 % of the budget is set
# aside for activities. Its flight and stay shares come from the results
# themselves (cheapest fare, median stay), which do not exist yet when the
# agents are asked, so this is the only share an agent can be given.
ACTIVITY_SHARE = 0.15

# The lowest nightly rate the hotels agent's own price table lists
# (.agents/hotels.md, "Budget" column): below it no real hotel exists, so a
# second request with a lower ceiling could only invite an invented price.
MIN_REAL_NIGHTLY_USD = 10

FIT_KEY = "budget_fit"
COST_KEY = "budget_fit_cost"
VERDICTS = ("within", "over", "unknown")

# Section name -> (the ledger's kind, the key that holds the section's items).
# SIM plans, walking tours (free, tip-based) and local transport (prices in
# words) are not judged: none of them can cost more than a trip budget.
SECTIONS: dict[str, tuple[str, str]] = {
    "flights": ("flight", "results"),
    "hotels": ("hotel", "results"),
    "activities": ("activity", "results"),
    "places_to_see": ("place", "results"),
    "events": ("event", "results"),
}

_NEVER_INVENT = (
    "Never lower or invent a price to fit this rule: when fewer real options "
    "fit, return fewer."
)


@dataclass(frozen=True)
class Limits:
    """The budget and the ceilings that follow from it, in whole dollars."""

    budget: int
    travellers: int
    rooms: int
    nights: int | None
    # The highest price per person that does not exceed the budget alone
    per_person_max: int
    # The Budget planner's activity share: for the party, and per person
    activities_total: int
    activities_per_person: int
    # The highest nightly rate per room such that rate x nights x rooms stays
    # within the budget, and the same once the activity share is set aside;
    # None without usable dates
    hotel_nightly_max: int | None
    hotel_nightly_aim: int | None


def limits(request) -> Limits | None:
    """The ceilings for ``request``, or None when it carries no budget."""
    budget = trip_cost.positive(getattr(request, "budget_usd", None))
    if budget is None or int(budget) < 1:
        return None
    # Whole dollars, like ``party.budget_line`` (the figure the model reads)
    whole = int(budget)
    n = party_size(request)
    rooms = trip_cost.default_rooms(n)
    search = trip_cost.search_fields(request)
    nights = trip_cost.trip_nights(search)
    activities_total = int(whole * ACTIVITY_SHARE)
    room_nights = nights * rooms if nights else None
    return Limits(
        budget=whole,
        travellers=n,
        rooms=rooms,
        nights=nights,
        per_person_max=whole // n,
        activities_total=activities_total,
        activities_per_person=activities_total // n,
        hotel_nightly_max=whole // room_nights if room_nights else None,
        hotel_nightly_aim=(whole - activities_total) // room_nights
        if room_nights
        else None,
    )


# ── What each agent is told ──────────────────────────────────────────────


def _covers(lim: Limits, request) -> str:
    return (
        f"The budget is {budget_line(request)}: flights, the stay, activities, "
        "food and local transport all come out of this one amount."
    )


def hotel_tiers_line(request) -> str | None:
    """Replaces "across all four budget tiers" when there is a budget."""
    if limits(request) is None:
        return None
    return (
        "Return up to 12 hotels from the budget tiers that fit the BUDGET RULE "
        "below (not all four tiers). Include source and source_snippet for each."
    )


def hotel_rule(request) -> str:
    """The hotels agent's budget rule ("" without a budget)."""
    lim = limits(request)
    if lim is None:
        return ""
    out = [
        "\nBUDGET RULE (worked out by the app; it REPLACES the instruction to "
        "cover all four budget tiers):",
        f"- {_covers(lim, request)}",
        "- price_per_night_usd is the rate for ONE room for ONE night (not per "
        "person, not for the whole stay). The party needs "
        f"{lim.rooms} room(s): one room per two travellers.",
    ]
    if lim.hotel_nightly_max is not None:
        top = lim.hotel_nightly_max
        out.append(
            f"- Over {lim.nights} night(s) in {lim.rooms} room(s), a hotel above "
            f"${top} per room per night costs more than the WHOLE trip budget by "
            f"itself (${top} x {lim.nights} x {lim.rooms} = "
            f"${top * lim.nights * lim.rooms}). Do NOT return any hotel above "
            f"${top} per night."
        )
        if getattr(request, "is_multi_city", False):
            out.append(
                "- This ceiling is for every city of the trip: the stays in all "
                "cities together must fit it."
            )
        out.append(
            f"- Aim lower than the ceiling: about ${lim.activities_total} of the "
            "budget is kept for activities, and the flights and food come out "
            f"of the rest, so prefer hotels at or below ${lim.hotel_nightly_aim} "
            "per night and put the best value for money first among them."
        )
    else:
        out.append(
            "- The stay must leave room in the budget for flights, activities "
            "and food: do not return a hotel whose whole stay would cost more "
            "than the budget."
        )
    out.append(
        "- Cover only the tiers that fit: when luxury or premium hotels do not "
        "fit, return more mid-range and budget ones (guesthouses and hostels "
        "included) instead."
    )
    out.append(
        f"- {_NEVER_INVENT} If no real hotel fits, return the cheapest real "
        "ones with their true prices."
    )
    return "\n".join(out)


def hotel_retry_rule(request) -> str:
    """What is added to the hotels prompt for the one repeat request, made
    when no hotel of the first answer was within the budget ("" when there
    is no ceiling to state)."""
    lim = limits(request)
    if lim is None or lim.hotel_nightly_max is None:
        return ""
    top = lim.hotel_nightly_max
    return (
        f"\nHARD LIMIT: your previous answer had no hotel at or below ${top} "
        "per room per night, so not one of them fits the trip budget. Every "
        "hotel you return now MUST have price_per_night_usd at or below "
        f"{top}: look at guesthouses, hostels, budget chains and districts "
        "away from the centre. Never lower or invent a price to pass this "
        "limit: if no real hotel exists at that price, return an empty "
        "results list."
    )


def _per_person_rule(request, what: str, field: str, extra: str = "") -> str:
    lim = limits(request)
    if lim is None:
        return ""
    return (
        f"\nBUDGET RULE (worked out by the app): {_covers(lim, request)} "
        f"{field} is the price for ONE person and the party is "
        f"{lim.travellers} traveller(s), so {what} above ${lim.per_person_max} "
        "per person costs more than the WHOLE trip budget by itself: do NOT "
        f"return any. {extra}{_NEVER_INVENT}"
    )


def activities_rule(request) -> str:
    lim = limits(request)
    if lim is None:
        return ""
    return _per_person_rule(
        request,
        "an activity",
        "price_usd",
        f"About ${lim.activities_total} of the budget "
        f"(${lim.activities_per_person} per person for the whole trip) is kept "
        "for all activities together, so most of the list should be free or "
        "low-cost, and the paid ones should fit together inside that amount. ",
    )


def places_rule(request) -> str:
    return _per_person_rule(
        request,
        "a place whose admission is",
        "admission_fee_usd",
        "Favour places that are free or cheap to enter. ",
    )


def events_rule(request) -> str:
    return _per_person_rule(
        request,
        "an event whose cheapest ticket is",
        "price",
        "Favour free events and events with low-priced tickets. ",
    )


def gastronomy_rule(request) -> str:
    """Steering line for the gastronomy agent ("" without a budget). Eateries
    carry a price TIER, not a per-person number, so there is no numeric ceiling
    to state — just keep the mix realistic for the budget."""
    lim = limits(request)
    if lim is None:
        return ""
    return (
        f"\nBUDGET RULE (worked out by the app): {_covers(lim, request)} "
        "Food comes out of this one amount, so keep the mix realistic: lead "
        "with good-value local eateries, street food and markets, and offer "
        f"fine dining only as clearly-marked splurges. {_NEVER_INVENT}"
    )


def flights_rule(request, *, per_leg: bool = False) -> str:
    """For AI-written fares only (a live fare is read, never asked for)."""
    lim = limits(request)
    if lim is None:
        return ""
    what = "one leg's fare" if per_leg else "a fare"
    return (
        f"\nBUDGET RULE (worked out by the app): {_covers(lim, request)} "
        f"price_usd is the fare for ONE person and the party is "
        f"{lim.travellers} traveller(s), so {what} above ${lim.per_person_max} "
        "per person costs more than the WHOLE trip budget by itself. Put the "
        "cheapest real options first and leave such a fare out unless nothing "
        "cheaper exists. Never lower or invent a fare to fit this rule."
    )


def itinerary_rule(request) -> str:
    lim = limits(request)
    if lim is None:
        return ""
    return (
        f"\nBudget: {budget_line(request)}. Flights, the stay, activities and "
        "food all come out of this one amount: keep the paid activities and "
        "meals you schedule modest enough to leave room for the flights and "
        "the hotel, and never schedule something that alone costs more than "
        "the budget."
    )


# ── What the server checks afterwards ────────────────────────────────────

_FREE = re.compile(r"free\b", re.I)
# "$30", "$30-80", "from $30", "~$1,200.50": US dollars only, and only at the
# start, so the first figure is the cheapest ticket
_USD_FROM = re.compile(
    r"(?:from\s+|~\s*)?(?:US)?\$\s?([0-9]{1,3}(?:,[0-9]{3})+|[0-9]+)(\.[0-9]{1,2})?(?![0-9.,kKmM])",
    re.I,
)


def event_price_floor(text) -> float | None:
    """The cheapest ticket an event's ``price`` text states, in USD per
    person: 0 for "Free…", the first figure of "$30-80" or "from $30"; None
    for anything else ("Varies", "€30", "30", a number): unknown, never 0."""
    if not isinstance(text, str):
        return None
    s = text.strip()
    if not s or len(s) > 80:
        return None
    if _FREE.match(s):
        return 0.0
    m = _USD_FROM.match(s)
    if not m:
        return None
    value = float(m.group(1).replace(",", "") + (m.group(2) or ""))
    return value if value <= trip_cost.MAX_PRICE else None


def item_cost(kind: str, item, search: dict) -> float | None:
    """One item's cost for the whole party, or None when it is unknown."""
    if not isinstance(item, dict):
        return None
    price = event_price_floor(item.get("price")) if kind == "event" else None
    if kind == "event" and price is None:
        return None
    return trip_cost.item_party_cost(kind, item, search, price=price)


def budget_of(search: dict) -> float | None:
    """The budget a search carries (a positive amount), else None."""
    return trip_cost.positive(search.get("budget_usd"))


def judge(kind: str, item, search: dict) -> tuple[str | None, float | None]:
    """``(verdict, cost for the party)`` of one item against the search's
    budget. The verdict is None without a budget; ``over`` only when the
    item alone costs more than the whole budget; ``unknown`` (cost None)
    when the item has no usable price."""
    search = search if isinstance(search, dict) else {}
    budget = budget_of(search)
    if budget is None:
        return None, None
    cost = item_cost(kind, item, search)
    if cost is None:
        return "unknown", None
    over = trip_cost.cents(cost) > trip_cost.cents(budget)
    return ("over" if over else "within"), cost


def _mark_items(items, kind: str, search: dict) -> None:
    if not isinstance(items, list):
        return
    for item in items:
        if not isinstance(item, dict):
            continue
        # Never the model's own word for it
        item.pop(FIT_KEY, None)
        item.pop(COST_KEY, None)
        fit, cost = judge(kind, item, search)
        if fit is None:
            continue
        item[FIT_KEY] = fit
        if cost is not None:
            item[COST_KEY] = cost


def mark_section(name: str, data, request):
    """Writes ``budget_fit`` (and ``budget_fit_cost``) on every item of a
    results section, in place, and returns the section. Without a budget
    nothing is written (a key a model made up is removed). Never raises and
    never adds an ``error``."""
    if name not in SECTIONS or not isinstance(data, dict):
        return data
    kind, key = SECTIONS[name]
    try:
        search = trip_cost.search_fields(request)
        _mark_items(data.get(key), kind, search)
        if name == "flights":
            # A multi-city search keeps each leg's fares under ``legs`` too
            legs = data.get("legs")
            for leg in legs if isinstance(legs, list) else []:
                if isinstance(leg, dict):
                    _mark_items(leg.get("results"), kind, search)
    except Exception:  # a verdict is never worth failing a section for
        return data
    return data


def counts(items) -> dict[str, int]:
    """How many items carry each verdict."""
    out = dict.fromkeys(VERDICTS, 0)
    for item in items if isinstance(items, list) else []:
        fit = item.get(FIT_KEY) if isinstance(item, dict) else None
        if fit in out:
            out[fit] += 1
    return out


def needs_hotel_retry(data, request) -> bool:
    """True when hotels came back priced and not one is within the budget,
    and a real hotel could exist under the ceiling: the one case in which
    the hotels agent is asked once more."""
    lim = limits(request)
    if lim is None or lim.hotel_nightly_max is None:
        return False
    if lim.hotel_nightly_max < MIN_REAL_NIGHTLY_USD:
        return False
    if not isinstance(data, dict) or data.get("error"):
        return False
    seen = counts(data.get("results"))
    return seen["over"] > 0 and seen["within"] == 0


def merge_retry(first: dict, second) -> dict:
    """The hotels to go on with after the repeat request: the second answer
    when it has a hotel within the budget (followed by the first answer's
    hotels it does not repeat, which stay marked as they are), else the
    first answer unchanged."""
    if not isinstance(second, dict) or second.get("error"):
        return first
    again = [h for h in second.get("results") or [] if isinstance(h, dict)]
    if counts(again)["within"] == 0:
        return first

    def name_of(h):
        return str(h.get("name") or "").strip().casefold()

    names = {name_of(h) for h in again}
    rest = [
        h
        for h in first.get("results") or []
        if isinstance(h, dict) and name_of(h) not in names
    ]
    return {**first, **second, "results": again + rest}


def affordable(items) -> list:
    """The items an agent that builds on a list should use: those not marked
    ``over``; when every one is over (or nothing is marked), the list as it
    is, so the caller is never left with nothing."""
    if not isinstance(items, list):
        return []
    kept = [i for i in items if not (isinstance(i, dict) and i.get(FIT_KEY) == "over")]
    return kept or items


def cheapest_first_if_all_over(items) -> list:
    """``affordable`` for a caller that takes the first item (the itinerary's
    hotel): when every item is over the budget, the cheapest one leads."""
    if not isinstance(items, list) or not items:
        return []
    if any(not (isinstance(i, dict) and i.get(FIT_KEY) == "over") for i in items):
        return affordable(items)
    return sorted(
        items, key=lambda i: i.get(COST_KEY) if isinstance(i, dict) else math.inf
    )
