"""Per-destination comparison summary.

``summarize_destination`` is a pure function: it condenses raw agent outputs
(flights, hotels, weather, visa) plus the static confidence score into the
small, NaN-free dict the Compare view renders.  A piece passed as ``None``
is treated as failed and listed in ``missing``.
"""

import math
import statistics

from ..agents.static_results import get_destination_daily_cost
from ..schemas.request import TravelSearchRequest, wants_flights
from . import budget_fit
from .transport_carbon import cheapest_option
from .trip_cost import default_rooms

DEFAULT_NIGHTS = 7


def _num(value) -> float | None:
    """Coerce to a finite float, or None for junk (bool, NaN, inf, non-numeric)."""
    if isinstance(value, bool):
        return None
    try:
        f = float(value)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def _positive(value) -> float | None:
    f = _num(value)
    return f if f is not None and f > 0 else None


def _round(value: float | None, digits: int = 0):
    if value is None:
        return None
    r = round(value, digits)
    return int(r) if digits == 0 else r


def _obj(value) -> dict:
    return value if isinstance(value, dict) else {}


def _dicts(value) -> list[dict]:
    return [x for x in value if isinstance(x, dict)] if isinstance(value, list) else []


def _leg_sum(fare: dict, key: str) -> float | None:
    """Sum a numeric field over outbound + return legs; None if neither has it."""
    values = [
        v
        for leg in ("outbound", "return")
        if isinstance(fare.get(leg), dict)
        and (v := _num(fare[leg].get(key))) is not None
        and v >= 0
    ]
    return sum(values) if values else None


def _summarize_flight(flights: dict | None) -> dict | None:
    fares = []
    for fare in _dicts(_obj(flights).get("results")):
        price = _positive(fare.get("price_usd"))
        if price is not None:
            fares.append((price, fare))
    if not fares:
        return None
    real = [f for f in fares if f[1].get("source") != "estimate"]
    price, fare = min(real or fares, key=lambda f: f[0])
    outbound = fare.get("outbound") if isinstance(fare.get("outbound"), dict) else {}
    stops = _leg_sum(fare, "stops")
    duration = _leg_sum(fare, "duration_minutes")
    airline = outbound.get("airline")
    return {
        "price_usd": _round(price, 2),
        "stops": _round(stops),
        "duration_minutes": _round(duration),
        "airline": airline if isinstance(airline, str) and airline else None,
        "source": fare.get("source") if isinstance(fare.get("source"), str) else None,
        # What price_usd covers: a live fare is for all travellers together
        "price_covers": "party" if fare.get("live_fare") is True else "person",
    }


def _summarize_transport(transport: dict | None) -> dict | None:
    """The cheapest ground option as the "getting there" cost driver, used
    when flights are deselected. Compare is single-destination (multi-city is
    rejected upstream), so there is exactly one origin->destination leg.

    Honest money: a transport price is a labelled estimate; a non-USD price is
    unknown here (we never guess a conversion) and reported as ``None`` so the
    estimate stays partial — never counted as $0 (the money ledger)."""
    legs = _dicts(_obj(transport).get("legs"))
    if not legs:
        return None
    opt = cheapest_option(legs[0])
    if not isinstance(opt, dict):
        return None
    price = _obj(opt.get("price"))
    amount = _positive(price.get("amount"))
    currency = price.get("currency")
    usd = amount if amount is not None and currency in (None, "USD") else None
    mode = opt.get("mode")
    basis = price.get("basis")
    source = opt.get("source")
    return {
        "mode": mode if isinstance(mode, str) and mode else None,
        "price_usd": _round(usd, 2) if usd is not None else None,
        "currency": currency if isinstance(currency, str) and currency else "USD",
        # What price_usd covers; mirrors the flight summary so _estimate is uniform
        "price_covers": "party" if price.get("per") == "party" else "person",
        "basis": basis if basis in ("estimate", "live") else "estimate",
        "duration_minutes": _round(_positive(opt.get("duration_minutes"))),
        "source": source if isinstance(source, str) and source else None,
    }


def _summarize_hotel(hotels: dict | None) -> dict | None:
    priced = []
    # A hotel that alone costs more than the whole budget is not a typical
    # choice for this trip (no-op without a budget, or when every one is over)
    for h in budget_fit.affordable(_dicts(_obj(hotels).get("results"))):
        price = _positive(h.get("price_per_night_usd"))
        if price is not None:
            priced.append((price, h))
    if not priced:
        return None
    mid = [
        p
        for p, h in priced
        if (stars := _num(h.get("star_rating"))) is not None and 3 <= stars <= 4
    ]
    good = [
        p
        for p, h in priced
        if (score := _num(h.get("review_score"))) is not None and score >= 7
    ]
    typical = statistics.median(mid or [p for p, _ in priced])
    return {
        "typical_nightly_usd": _round(typical, 2),
        "cheapest_good_nightly_usd": _round(min(good), 2) if good else None,
        "count": len(priced),
    }


def _avg(values: list[float]) -> float | None:
    return _round(sum(values) / len(values), 1) if values else None


def _summarize_weather(weather: dict | None) -> dict | None:
    days = _dicts(_obj(weather).get("days"))
    if not days:
        return None
    highs = [v for d in days if (v := _num(d.get("temp_high_c"))) is not None]
    lows = [v for d in days if (v := _num(d.get("temp_low_c"))) is not None]
    source = _obj(weather).get("source")
    return {
        "avg_high_c": _avg(highs),
        "avg_low_c": _avg(lows),
        "poor_days": sum(1 for d in days if d.get("is_poor") is True),
        "total_days": len(days),
        "source": source if isinstance(source, str) else None,
    }


def _summarize_visa(visa: dict | None, verified: bool) -> dict | None:
    if not isinstance(visa, dict):
        return None
    req = visa.get("requirement")
    if not isinstance(req, dict):
        return None
    visa_type = req.get("visa_type")
    if not isinstance(visa_type, str) or not visa_type:
        return None
    fee = _num(req.get("fee_usd"))
    stay = _num(req.get("max_stay_days"))
    processing = req.get("processing_time")
    return {
        "visa_type": visa_type,
        "max_stay_days": _round(stay) if stay is not None and stay > 0 else None,
        "fee_usd": _round(fee, 2) if fee is not None and fee >= 0 else None,
        "processing_time": processing if isinstance(processing, str) else None,
        "verified": bool(verified),
    }


def _summarize_ease(confidence: dict | None) -> dict | None:
    if not isinstance(confidence, dict):
        return None
    subs = confidence.get("sub_scores")
    subs = subs if isinstance(subs, dict) else {}

    def sub(key: str):
        entry = subs.get(key)
        return _round(_num(entry.get("score"))) if isinstance(entry, dict) else None

    grade = confidence.get("grade")
    return {
        "total": _round(_num(confidence.get("total"))),
        "grade": grade if isinstance(grade, str) else None,
        "safety": sub("safety"),
        "english": sub("english_friendliness"),
        "infrastructure": sub("tourist_infrastructure"),
        "visa_ease": sub("visa_ease"),
    }


def _label(request: TravelSearchRequest, flights: dict | None, hotels: dict | None):
    candidates = [_obj(hotels).get("destination")]
    for fare in _dicts(_obj(flights).get("results")):
        if isinstance(fare.get("outbound"), dict):
            candidates.append(fare["outbound"].get("destination"))
    for c in candidates:
        if isinstance(c, str) and "," in c:
            first = c.split(",")[0].strip()
            if first:
                return first
    return request.destination


def _rooms(request: TravelSearchRequest) -> int:
    """Rooms needed: the one room rule of the app, one per two travellers
    (``trip_cost.default_rooms``)."""
    return default_rooms(max(request.num_travelers, 1))


def _estimate(request, flight, hotel, daily_cost, transport=None) -> dict:
    """Per-traveller trip cost estimate.

    ``avg_daily_cost_usd`` in static_results._DESTINATION_SCORES is an
    *all-in* daily budget, lodging included: get_confidence_score divides the
    whole trip budget by ``days * avg_daily_cost_usd`` ("your budget covers
    ~N days"), and the figures (Cambodia 35, Vietnam 45, Switzerland 250) are
    per-person all-in budgets — they could not cover food/transport/sights on
    top of a mid-range room.  So when the daily figure is known the total is
    flight + daily × days and the stay is reported for reference only
    (``included_in_daily``).  When it is unknown the stay is the best lodging
    figure we have, so it is added (and the estimate is partial).
    """
    nights = (
        (request.return_date - request.departure_date).days
        if request.return_date
        else DEFAULT_NIGHTS
    )
    nights = max(nights, 0)
    days = max(nights, 1)
    n = max(request.num_travelers, 1)
    # A live fare is the total for all travellers; an AI-written one is per
    # person. The estimate is per traveller.
    flight_usd = None
    if flight:
        flight_usd = flight["price_usd"]
        if flight.get("price_covers") == "party":
            flight_usd = _round(flight_usd / n, 2)
        # For comparing columns: the same unit whatever the fare's source
        flight["per_person_usd"] = flight_usd
    # Ground transport is the "getting there" cost when flights are deselected.
    # A transport option price is one-way, per person; a round trip pays both
    # ways (one-way trips travel once). Estimates are labelled; a non-USD /
    # missing price stays None and never becomes $0 (money ledger).
    transport_usd = None
    if transport and transport.get("price_usd") is not None:
        one_way = transport["price_usd"]
        if transport.get("price_covers") == "party":
            one_way = one_way / n
        trips = 1 if request.is_one_way else 2
        transport_usd = _round(one_way * trips, 2)
        transport["per_person_usd"] = transport_usd
    # Flights lead whenever present; ground transport only fills the slot when
    # flights were deselected (flight is None).
    getting_there_usd = flight_usd if flight else transport_usd
    nightly = hotel["typical_nightly_usd"] if hotel else None
    # A nightly price is per room; split the party's rooms across travellers.
    stay_usd = (
        _round(nightly * nights * _rooms(request) / n, 2)
        if nightly is not None
        else None
    )
    daily_usd = _round(daily_cost * days, 2) if daily_cost is not None else None
    included_in_daily = daily_usd is not None
    lodging_or_daily = daily_usd if included_in_daily else stay_usd
    parts = [p for p in (getting_there_usd, lodging_or_daily) if p is not None]
    partial = getting_there_usd is None or daily_usd is None
    total = _round(sum(parts), 2) if parts else None

    budget = _positive(request.budget_usd)
    status = None
    # Budget is for the whole party; the estimate is per traveller.
    party_total = total * n if total is not None else None
    if party_total is not None and budget is not None:
        if party_total > budget:
            status = "over"
        elif not partial:
            status = "under"  # a partial total can't prove we're under budget
    return {
        "total_usd": total,
        "flight_usd": flight_usd,
        # The ground "getting there" cost when flights are deselected (else None,
        # additive for older clients). flight_usd stays the flight slot.
        "transport_usd": transport_usd,
        "stay_usd": stay_usd,
        "daily_usd": daily_usd,
        "included_in_daily": included_in_daily,
        "nights": nights,
        "partial": partial,
        # "under"/"over" compare party_total_usd with the budget. Both rest on
        # this estimate (a reference daily spend, and often an AI-written
        # fare), so clients word them "by this estimate", never as a fact.
        "budget_status": status,
        "travelers": n,
        "party_total_usd": _round(party_total, 2),
    }


def summarize_destination(
    request: TravelSearchRequest,
    flights: dict | None,
    hotels: dict | None,
    weather: dict | None,
    visa: dict | None,
    confidence: dict | None,
    visa_verified: bool = False,
    transport: dict | None = None,
) -> dict:
    """Condense raw agent output into the comparison summary.

    A ``None`` flights/hotels/weather/visa means that piece failed and is
    reported in ``missing``; empty or junk data simply yields a ``null`` entry.

    ``transport`` is the Phase-5 ground "How to get there" section, passed only
    when the traveller deselected flights (ground-only). It fills the "getting
    there" cost slot in place of flights, and ``transport`` (not ``flights``)
    is the piece tracked in ``missing``. Absent/``None`` (the default, and
    every flights search) → an additive ``transport: null`` and today's
    behaviour, byte-for-byte.
    """
    flight = _summarize_flight(flights)
    hotel = _summarize_hotel(hotels)
    transport_summary = _summarize_transport(transport)
    daily_cost = get_destination_daily_cost(request)
    # The "getting there" piece tracked in `missing` is flights by default, or
    # ground transport when flights were deselected (so a deselected flights
    # agent never reads as "couldn't load flights").
    pieces = {"hotels": hotels, "weather": weather, "visa": visa}
    if wants_flights(request):
        pieces = {"flights": flights, **pieces}
    else:
        pieces = {"transport": transport, **pieces}
    return {
        "destination": request.destination,
        "label": _label(request, flights, hotels),
        "flight": flight,
        "transport": transport_summary,
        "hotel": hotel,
        "weather": _summarize_weather(weather),
        "visa": _summarize_visa(visa, visa_verified),
        "ease": _summarize_ease(confidence),
        "daily_cost_usd": daily_cost,
        "estimate": _estimate(request, flight, hotel, daily_cost, transport_summary),
        "missing": [name for name, data in pieces.items() if data is None],
    }
