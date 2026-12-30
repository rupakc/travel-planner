"""Estimated daily carbon footprint of an itinerary (#12, CONTRACTS C6).

Call (the orchestrator does, on the final itinerary)::

    from app.services.carbon_daily import attach_daily_carbon

    itinerary = attach_daily_carbon(itinerary, request, flights=flights_data)

- ``itinerary``: the itinerary section data, ``{"days": [{"date", "city",
  "slots": [{"activity", "location", "notes", "city", "lat", "lng"}]}]}``.
  It is changed in place and returned (anything that is not such a dict is
  returned untouched).
- ``request``: the ``TravelSearchRequest`` (or a dict with the same fields:
  origin, destination, destinations, destination_nights, departure_date,
  return_date, num_travelers / adults…, trip_type, cabin).
- ``flights``: optional flights section data (``{"results": [...]}`` or
  multi-city ``{"legs": [{"leg_index", "results"}]}``) or one picked flight
  result (``{"outbound", "return"}``). From a section the lowest-priced result
  is used (per leg), the same pick as ``POST /api/carbon/trip`` results mode.

Every day gets::

    day["carbon"] = {
        "kg": 41.3,                         # whole party, kg CO2e, 1 decimal
        "breakdown": {"transport": 1.2, "activities": 0.7,
                      "stay": 13.4, "flights": 26.0},
        "method": "estimate",
        "basis": "Flight LHR–CDG · hotel night (FR, 1 room) · 11.1 km local "
                 "trips · 2 travellers · meals not included",
    }

and the itinerary gets ``carbon_total_kg`` (the sum of the days). ``kg`` is
the sum of the rounded breakdown, so the shown numbers always add up.

Method: pure and deterministic, no LLM and no network. Factors come only
from ``app/data/carbon_factors.json`` through services/carbon.py's own
helpers (the same rules as the trip card, docs/Carbon-Footprint.md):

- ``transport``: straight-line km between consecutive slot coordinates of the
  day (hops over 150 km are not local), priced by the mode a slot states
  ("take the metro", "by taxi", "walk to" → zero; an explicit
  ``transport``/``mode`` field wins), else the table's default local mix
  (40 % metro, 40 % bus, 20 % taxi). A day without two located slots gets the
  table's default km per day. On a multi-city trip, the move to the next city
  goes by train (great-circle × the rail route factor) unless a flight leg
  covers it.
- ``activities``: only the table's transport-heavy activity rules (boat trips,
  coach tours, drives); anything else is 0 (no data, never invented). Each
  distinct activity counts once; a located day trip on a day with measured
  hops is already in ``transport``.
- ``stay``: one night per day up to the trip's nights (the last day of a
  round trip has none): rooms (one per two travellers) × the DESNZ hotel
  factor of the day's country, else the table's median (an estimate).
- ``flights``: on travel days, the flight leg's Google TIM figure when it is
  on the result, else great-circle × the DESNZ band/cabin factor with
  radiative forcing (exactly services/carbon.py's flight line).

Meals are not part of the daily figure (the trip card counts them). Nothing
here raises: missing coordinates, cities, dates or flights only make a part
0 or an estimate.
"""

from __future__ import annotations

import logging
import math
import re
from datetime import date, timedelta

from . import carbon
from .transport_carbon import cheapest_option

logger = logging.getLogger(__name__)

MAX_DAYS = 60
MAX_SLOTS = 30

# Explicit travel phrasing in a slot -> ground factor key ("active": zero).
# Conservative on purpose: "walking tour" or "bus tour" say what you do there,
# not how you got there, so only "take/by/ride … <mode>" and "walk to" count.
_MODE_WORDS = (
    ("ferry", "ferry_foot"),
    ("boat", "ferry_foot"),
    ("tram", "light_rail_tram"),
    ("streetcar", "light_rail_tram"),
    ("metro", "metro"),
    ("subway", "metro"),
    ("underground", "metro"),
    ("tube", "metro"),
    ("mrt", "metro"),
    ("train", "rail_national"),
    ("rail", "rail_national"),
    ("bus", "bus_local"),
    ("coach", "coach"),
    ("taxi", "taxi_vehicle"),
    ("cab", "taxi_vehicle"),
    ("uber", "taxi_vehicle"),
    ("rideshare", "taxi_vehicle"),
    ("car", "car_average"),
    ("bike", "active"),
    ("bicycle", "active"),
)
_MODE_OF_WORD = dict(_MODE_WORDS)
_TRAVEL_MODE = re.compile(
    r"\b(?:by|take|takes|taking|took|ride|riding|catch|hop on|via)\s+"
    r"(?:the\s+|a\s+|an\s+)?(?:\w+\s+)?("
    + "|".join(sorted((w for w, _ in _MODE_WORDS), key=len, reverse=True))
    + r")s?\b"
)
_WALK = re.compile(
    r"\b(?:walk|walking|stroll|wander)\s+(?:to|over|back|across|along|down|up)\b|\bon foot\b"
)


def _get(request, key, default=None):
    if isinstance(request, dict):
        return request.get(key, default)
    return getattr(request, key, default)


def _search_of(request) -> dict:
    """The trip fields services/carbon.py reads, from a request model or dict."""
    if isinstance(request, dict) and isinstance(request.get("search"), dict):
        request = request["search"]
    out = {}
    for k in (
        "origin",
        "destination",
        "destinations",
        "destination_nights",
        "num_travelers",
        "adults",
        "children",
        "seniors",
    ):
        v = _get(request, k)
        if v is not None:
            out[k] = list(v) if isinstance(v, (list, tuple)) else v
    for k in ("departure_date", "return_date"):
        v = _get(request, k)
        if v is not None:
            out[k] = v.isoformat() if isinstance(v, date) else str(v)
    return out


def _cabin(request) -> str:
    for k in ("cabin", "cabin_class"):
        v = str(_get(request, k) or "").strip().lower().replace(" ", "_")
        if v in carbon.CABINS:
            return v
    return "economy"


def _slot_text(slot: dict) -> str:
    return " ".join(
        str(slot.get(k) or "") for k in ("activity", "location", "notes")
    ).lower()


def _slot_mode(slot: dict) -> str | None:
    """The ground factor key (or "active") a slot says it was reached by."""
    for k in ("transport", "travel_mode", "mode"):
        t = str(slot.get(k) or "").strip().lower()
        if t in carbon._MODE_OF_TYPE:
            return carbon._MODE_OF_TYPE[t] or "active"
    text = _slot_text(slot)
    m = _TRAVEL_MODE.search(text)
    if m:
        return _MODE_OF_WORD.get(m.group(1))
    if _WALK.search(text):
        return "active"
    return None


def _day_city(day: dict) -> str | None:
    c = day.get("city")
    if isinstance(c, str) and c.strip():
        return c.strip()
    for s in day.get("slots") or []:
        if isinstance(s, dict) and isinstance(s.get("city"), str) and s["city"].strip():
            return s["city"].strip()
    return None


def _picks(flights) -> list[tuple[int | None, dict]]:
    """(leg_index or None, flight result) to count: a picked result as is,
    else the lowest-priced result of the section (per leg)."""
    if not isinstance(flights, dict):
        return []
    if isinstance(flights.get("outbound"), dict) or flights.get("origin"):
        return [(carbon._int(flights.get("leg_index"), 0, 50), flights)]
    legs = flights.get("legs")
    if isinstance(legs, list) and legs:
        out = []
        for i, lg in enumerate(legs):
            if not isinstance(lg, dict):
                continue
            pick = carbon._cheapest(lg.get("results"))
            if pick:
                idx = carbon._int(lg.get("leg_index"), 0, 50)
                out.append((i if idx is None else idx, pick))
        return out
    pick = carbon._cheapest(flights.get("results"))
    return [(None, pick)] if pick else []


def _leg_kg(
    run: carbon._Run, leg: dict, cabin: str, n: int
) -> tuple[float, str] | None:
    """(kg, short label) of one flight leg, exactly as the trip card's
    flight line: TIM when the leg has it, else DESNZ great-circle."""
    scratch = carbon._Run(run.req)
    tim = scratch.tim_kg(leg.get("emissions"), cabin)
    before = len(scratch.lines)
    scratch.flight_leg(leg, tim, cabin, n)
    if len(scratch.lines) == before:
        return None  # airport not found
    ln = scratch.lines[-1]
    tag = " (Google TIM)" if ln["method"] == "measured_tim" else ""
    return ln["kg"], f"Flight {ln['params']['route']}{tag}"


def _flight_legs(
    run: carbon._Run, result: dict, cabin: str, n: int
) -> list[tuple[float, str]]:
    """(kg, label) per leg of one result: outbound, then return if any."""
    legs = [lg for lg in run.flight_legs(result) if isinstance(lg, dict) and lg]
    got = [_leg_kg(run, lg, cabin, n) for lg in legs]
    whole = run.tim_kg(result.get("emissions"), cabin)
    per_leg_tim = [run.tim_kg(lg.get("emissions"), cabin) for lg in legs]
    if whole is not None and not all(k is not None for k in per_leg_tim):
        # An older backend: one TIM figure for the whole result. Split it over
        # the legs in proportion to their great-circle estimates (equal when
        # unknown); the total stays the measured figure.
        est = [g[0] if g else 0.0 for g in got]
        tot = sum(est)
        share = [e / tot if tot > 0 else 1 / len(legs) for e in est] if legs else []
        return [
            (
                whole * n * s,
                (g[1] if g else "Flight") + " (Google TIM, split by distance)",
            )
            for s, g in zip(share, got)
        ]
    return [g if g else (0.0, "") for g in got]


def _dates(itinerary_days: list[dict], dep: date | None) -> list[date | None]:
    out = []
    for i, d in enumerate(itinerary_days):
        got = carbon._date(d.get("date")) if d.get("date") else None
        out.append(got or (dep + timedelta(days=i) if dep else None))
    return out


def _day_index(days_dates: list, offset: int, when: date | None, count: int) -> int:
    if when is not None:
        for i, d in enumerate(days_dates):
            if d == when:
                return i
    return max(0, min(count - 1, offset))


def _compute(itinerary: dict, request, flights, transport=None) -> None:
    days = [d for d in (itinerary.get("days") or []) if isinstance(d, dict)][:MAX_DAYS]
    if not days:
        return
    search = _search_of(request)
    run = carbon._Run({"search": search})
    f, a = run.f, run.a
    n = run.travellers()
    cabin = _cabin(request)
    one_way = str(_get(request, "trip_type") or "").lower() == "one_way"

    dep = carbon._date(search.get("departure_date"))
    ret = carbon._date(search.get("return_date"))
    nights = (ret - dep).days if dep and ret and 0 < (ret - dep).days <= 365 else None
    if nights is None:
        nights = max(0, len(days) - 1)
    dates = _dates(days, dep)

    # Cities in order and the day each one starts (multi-city)
    cities = run.cities()
    plan = run.city_nights(max(nights, 1)) if len(cities) > 1 else []
    starts: list[int] = []
    cursor = 0
    for _, cn in plan:
        starts.append(cursor)
        cursor += cn

    def planned_city(i: int) -> str | None:
        if not plan:
            return cities[0] if cities else None
        idx = max(k for k, s in enumerate(starts) if s <= i) if i >= 0 else 0
        return plan[idx][0]

    bd = [
        {"transport": 0.0, "activities": 0.0, "stay": 0.0, "flights": 0.0} for _ in days
    ]
    notes: list[list[str]] = [[] for _ in days]

    # ── flights on travel days
    covered_moves: set[int] = set()
    for leg_index, result in _picks(flights)[:20]:
        try:
            legs = _flight_legs(run, result, cabin, n)
        except Exception:  # one odd result never sinks the rest
            logger.warning("carbon_daily_flight_failed", exc_info=True)
            continue
        if leg_index is None:
            # Single-city: outbound on the first day, return on the trip end
            slots_for = [(0, dep)]
            if len(legs) > 1 and not one_way:
                slots_for.append((nights, ret))
        else:
            if 0 < leg_index < len(cities):
                covered_moves.add(leg_index)
            if leg_index == 0:
                slots_for = [(0, dep)]
            elif leg_index < len(starts):
                off = starts[leg_index]
                slots_for = [(off, dep + timedelta(days=off) if dep else None)]
            else:  # back home
                slots_for = [(nights, ret)]
        for (kg, label), (off, when) in zip(legs, slots_for):
            i = _day_index(dates, off, when, len(days))
            bd[i]["flights"] += kg
            if label:
                notes[i].append(label)

    # ── ground transport on travel days (only when no flight was counted)
    # The chosen ground mode's own CO2e (a party total from transport_carbon)
    # replaces the empty flights contribution; it lands in the transport
    # bucket, the same place the auto-rail inter-city move does.
    if transport and not _picks(flights):
        t_legs = [t for t in (transport.get("legs") or []) if isinstance(t, dict)]
        for idx, t_leg in enumerate(t_legs[:20]):
            opt = cheapest_option(t_leg)
            if not opt:
                continue
            kg = opt.get("carbon_kg")
            if not isinstance(kg, (int, float)) or isinstance(kg, bool) or kg <= 0:
                continue
            off = starts[idx] if idx < len(starts) else 0
            if 0 < idx < len(cities):
                covered_moves.add(idx)  # don't also add an auto-rail estimate
            when = dep + timedelta(days=off) if dep else None
            i = _day_index(dates, off, when, len(days))
            bd[i]["transport"] += float(kg)
            mode = opt.get("mode") or "ground"
            notes[i].append(
                f"{t_leg.get('from') or '?'}–{t_leg.get('to') or '?'} by {mode}"
            )

    # ── stays, local transport, activities, moves between cities
    rooms = max(1, math.ceil(n * a["rooms_per_traveller"]))
    by_country = f["hotel"]["by_country"]
    default_hotel = f["hotel"]["default"]["value"]
    default_mix = dict(a["ground_default_mix"])
    per_day_km = float(a["ground_default_km_per_day"])
    rules = a["activities"]
    unmodelled = carbon._words(tuple(a["activities_unmodelled"]), prefix=True)
    seen_acts: set[str] = set()
    prev_city = None
    for i, day in enumerate(days):
        city = _day_city(day) or planned_city(i)
        # stay: a night on every day before the trip end
        if i < nights:
            p = carbon.place(city) if city else None
            cc = p[2] if p else None
            fac = by_country.get(cc or "")
            per = fac["value"] if fac else default_hotel
            bd[i]["stay"] += rooms * per
            where = cc or "est."
            notes[i].append(
                f"hotel night ({where}{'' if fac else ', median factor'}, {rooms} room{'s' if rooms != 1 else ''})"
            )

        slots = [s for s in (day.get("slots") or []) if isinstance(s, dict)][:MAX_SLOTS]
        pts = [(s, carbon._point(s.get("lat"), s.get("lng"))) for s in slots]
        located = [(s, p) for s, p in pts if p]
        km_day = 0.0
        if len(located) >= 2:
            for (_, pa), (sb, pb) in zip(located, located[1:]):
                km = carbon._km(pa, pb)
                if km > carbon.MAX_LOCAL_HOP_KM:
                    continue
                km_day += km
                mode = _slot_mode(sb)
                mix = {mode: 1.0} if mode else default_mix
                bd[i]["transport"] += run.mix_kg(mix, km, n)
            notes[i].append(f"{round(km_day, 1)} km local trips")
        else:
            bd[i]["transport"] += run.mix_kg(default_mix, per_day_km, n)
            notes[i].append(f"~{round(per_day_km)} km local trips (no stops located)")
        day_measured = len(located) >= 2

        # moving to the next city on a multi-city trip, unless flown
        if plan and city and prev_city and city != prev_city and city in cities:
            move = cities.index(city)
            if move > 0 and move not in covered_moves:
                pa, pb = carbon.place(prev_city), carbon.place(city)
                if carbon._has_point(pa) and carbon._has_point(pb):
                    km = carbon._km(pa, pb) * a["rail_route_factor"]
                    bd[i]["transport"] += run.mode_kg("rail_national", km, n)
                    notes[i].append(f"{prev_city}–{city} by train ({round(km)} km)")
        prev_city = city or prev_city

        # activities: the transport-heavy rules only, each name once
        for s, p in pts:
            name = s.get("activity")
            if not isinstance(name, str):
                continue
            key = " ".join(name.lower().split())
            if not key or key in seen_acts:
                continue
            seen_acts.add(key)
            if unmodelled.search(key):
                continue
            rule = next((r for r in rules if carbon._rule_matches(r, key)), None)
            if not rule or (rule.get("skip_if_measured") and day_measured and p):
                continue
            bd[i]["activities"] += run.mode_kg(rule["mode"], rule["km"], n)
            notes[i].append(f"{rule['key'].replace('_', ' ')} ~{rule['km']} km")

    total = 0.0
    who = f"{n} traveller{'s' if n != 1 else ''}"
    for day, parts, why in zip(days, bd, notes):
        rounded = {k: round(max(0.0, v), 1) for k, v in parts.items()}
        kg = round(sum(rounded.values()), 1)
        total += kg
        day["carbon"] = {
            "kg": kg,
            "breakdown": rounded,
            "method": "estimate",
            "basis": " · ".join([*why, who, "meals not included"]),
        }
    itinerary["carbon_total_kg"] = round(total, 1)


def attach_daily_carbon(
    itinerary: dict, request, flights: dict | None = None, transport: dict | None = None
) -> dict:
    """Add ``carbon`` to every day and ``carbon_total_kg`` to ``itinerary``
    (in place; also returned). Never raises: on any unexpected error the
    itinerary comes back without the carbon fields.

    ``transport`` is the optional transport section (``{"legs": [...]}``); its
    cheapest option per leg contributes ground CO2e **only when no flight is
    counted** (flights deselected), so a flight-bearing trip is unchanged."""
    if not isinstance(itinerary, dict) or not isinstance(itinerary.get("days"), list):
        return itinerary
    try:
        _compute(itinerary, request, flights, transport)
    except Exception:
        logger.warning("carbon_daily_failed", exc_info=True)
        for d in itinerary.get("days") or []:
            if isinstance(d, dict):
                d.pop("carbon", None)
        itinerary.pop("carbon_total_kg", None)
    return itinerary
