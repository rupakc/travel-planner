"""Whole-trip price watch: the price of a saved plan — flights, hotel,
activities and the other priced parts — as one total.

The spec is just ``{plan_id}``: the server loads the traveller's own saved
plan (anyone else's, or a missing one, is the same 404 "Plan not found")
and turns its selections into **components**. Every estimate is the money
ledger's (``services/trip_cost.plan_parts``, the arithmetic of My Plan), fed
the plan's own search (its ``num_travelers`` as saved, its dates as plain
days), so the same plan reads the same in the watch and in the plan drawer:
one party (every traveller, infants too; a plan without a usable whole
``num_travelers`` is priced for one traveller, as My Plan prices it and
says), one room rule (one room per two travellers), one meaning per price.
The live looks ask the providers for the same party, capped at 20; only a
plan without a usable count asks for the party its age groups give, since a
fare for one would be wrong for a family:

- the selected flight → **live** via the fare-watch path. This is Google
  Flights' *cheapest fare* for the plan's route, dates and travellers (as a
  fare watch tracks it), not the specific flight picked, and is labelled so;
  multi-city legs, or a route we can't price → estimate: a fare the search
  read live is already the party's total, an AI-written fare is per person
  × travellers;
- the selected hotel → **live** via ``hotel_prices`` (Google Hotels, matched
  by name, rooms by the shared ``hotel_prices.rooms_for`` rule — one room
  per two travellers, rounded up — as a hotel watch). The baseline
  is the property look by ``property_token``, the same look every check
  makes, never the search list's price (they often differ, which would show
  a hotel drop that didn't happen); stored with the hotel watch's subject
  fields → else estimate: the nightly rate × nights × rooms;
- selected activities → **live** via ``activity_prices`` (the GetYourGuide /
  Viator "from" price in Google results, **per person × travellers**;
  stored with the activity watch's subject fields) for the first
  ``MAX_LIVE_ACTIVITIES``; category pages, non-USD listings and the rest →
  estimates (the AI price, also per person × travellers);
- the SIM / eSIM plan → estimate ("other").

A part with neither a live price nor an estimate is **not counted as 0**: it
is left out of the components and named in ``subject.unpriced`` (``{id,
type, group, label, reason}``; the label and the reason are the ledger's own:
``no_price``, ``no_dates``, ``no_city``, ``city_not_in_trip``, ``no_hotel``;
the id is the component's, or ``flight-<n>`` for the n-th leg of
``selections.flights``, from 0, since priced and unpriced legs share the one
``flight`` component, or ``stay-<stop>`` with ``city`` and ``stop`` for a
city of a multi-city plan that has no hotel), so the apps
can say which parts the total does not cover. ``subject.ledger`` (1) marks a watch whose estimates were
priced this way; older watches keep the estimates they were created with
(a check never recomputes an estimate, so they cannot move or alert).

Every component carries a ``detail`` line saying what its price is ("Google
Flights · Berlin ⇄ Lisbon · 10–14 Dec · 2 travellers", "from $22.87 per
person × 2"). Estimates are the AI prices of the original search, **frozen
at creation** and labelled; they are part of the total but never move, so
they never alert on their own. A plan with no live part can't be watched
(422 ``no_live_price``).

A check re-prices the live parts (≤ ``CHECK_CALL_CAP`` SerpAPI calls; at
most ``MAX_LIVE_ACTIVITIES`` activities, least recently checked first — a
defensive rule, as creation makes at most that many live — the others keep
their last observed price marked ``stale``). A part that is unavailable (or
whose look failed) keeps its last observed price, flagged in the breakdown;
the look is ``unavailable`` only when no live part priced. Alerts use the
trip step (max $25, 4 %) on the total and explain the change by component,
measured against the stored breakdown of the reference look (the core's
``reference_looks``); without one only the total is explained.

SerpAPI calls are counted as made: each adapter lookup counts the cache
entries it newly filled (cached answers are free), or uses the count the
adapter returns.

The watch works on its frozen subject: deleting the plan afterwards doesn't
stop it (it still ends on the departure date).
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable
from datetime import UTC, date, datetime

from ...core.cache import get_cache
from ...db import plans_db
from ...db.database import airport_city
from ...schemas.request import TravelSearchRequest
from .. import (
    activity_prices,
    fare_watch,
    hotel_prices,
    price_rules,
    serp_flights,
    trip_cost,
)
from ..activity_prices import ActivityListing
from ..alert_text import CAP, DR, J, S, note_text
from ..fare_watch import date_range
from ..price_watch import (
    CreatedWatch,
    InvalidSpec,
    NoLivePrice,
    PriceObservation,
    format_price,
)

logger = logging.getLogger(__name__)

CREATE_CALL_CAP = 10  # SerpAPI calls a create may spend
CHECK_CALL_CAP = 8  # … and one check
MAX_LIVE_ACTIVITIES = 5  # activities looked up live per create / check
NO_LIVE_MESSAGE = "We can't find a live price for any part of this trip yet"
ESTIMATE = "ai_estimate"
LEDGER_RULES = 1  # subject.ledger: estimates priced by services/trip_cost.py
DEFAULT_NIGHTS = 7  # as the plan drawer, when the plan has no return date
LIVE_FLIGHT_LABEL = "Flights — cheapest fare on your dates"
MAX_NAMED_ESTIMATES = 2  # in alert bodies: "SIM / eSIM, Fado night +3 more"

GROUPS = {"flight": "flights", "hotel": "stay", "activity": "activities"}
# How each group reads in "flights −$70, hotel −$42"
MOVE_LABELS = {
    "flights": "flights",
    "stay": "hotel",
    "activities": "activities",
    "other": "other",
}
_ANCHORS = ("flight", "hotel")
_PRIVATE = ("_try", "_unknown")  # draft-only keys, never stored


class PlanNotFound(InvalidSpec):
    """Another user's plan or a missing one: the same 404, so nothing leaks."""

    status_code = 404

    def __init__(self) -> None:
        super().__init__("Plan not found")


# ── Small helpers ─────────────────────────────────────────────────────────────


def _plan_id(spec: dict) -> int:
    raw = spec.get("plan_id") if isinstance(spec, dict) else None
    try:
        pid = int(raw)
    except (TypeError, ValueError):
        pid = 0
    if isinstance(raw, bool) or pid <= 0:
        raise InvalidSpec("Choose a saved plan to watch.")
    return pid


def _city(destination) -> str:
    """ "Lisbon" for "Lisbon, Portugal" — and for "LIS", the airport code the
    search form stores (local airport data, no network)."""
    return airport_city(str(destination or "").split(",")[0].strip())


def _travellers(sd: dict) -> int:
    """The party the live looks ask the providers for, 1–20: the plan's
    ``num_travelers`` (every traveller, infants too), else the age groups
    added up. With a usable whole ``num_travelers`` up to 20 it is the
    ledger's party, so the rooms asked for are the ledger's as well. Without
    one the ledger assumes one traveller (and the estimates follow it,
    ``_ledger_search``), but a provider is still asked for the party the age
    groups give: a fare for one would be wrong for a family of four."""
    n = sd.get("num_travelers")
    if not n:
        n = sum(int(sd.get(k) or 0) for k in ("adults", "children", "seniors"))
    try:
        return max(1, min(int(n or 1), 20))
    except (TypeError, ValueError):
        return 1


def _iso(value) -> str | None:
    try:
        return date.fromisoformat(str(value)[:10]).isoformat() if value else None
    except ValueError:
        return None


def _nights(dep: str | None, ret: str | None) -> int:
    if dep and ret:
        return max(1, (date.fromisoformat(ret) - date.fromisoformat(dep)).days)
    return DEFAULT_NIGHTS


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _money(amount: float, currency: str = "USD") -> str:
    """Like "$22.87", "$30", "€24", "$1,234": the UI's formatPrice rule."""
    return format_price(amount, currency)


def usd(amount: float) -> str:
    return format_price(amount, "USD")


def _plural(n: int, word: str) -> str:
    return f"{n} {word}{'s' if n != 1 else ''}"


def _draft(cid: str, ctype: str, label: str, price: float, **extra) -> dict:
    return {
        "id": cid,
        "type": ctype,
        "group": GROUPS.get(ctype, "other"),
        "label": label,
        "live": False,
        "price": round(price, 2),
        "currency": "USD",
        "in_total": True,
        "source": ESTIMATE,
        "status": "estimate",
        **extra,
    }


def _public(comp: dict) -> dict:
    return {k: v for k, v in comp.items() if k not in _PRIVATE}


def _per_person_detail(unit: float, n: int, currency: str = "USD", *, live: bool):
    base = f"{_money(unit, currency)} per person × {n}"
    return f"from {base}" if live else f"{base} (estimate)"


def _hotel_detail(s: dict, nightly: float | None) -> str:
    parts = [
        "Google Hotels",
        _plural(_nights(s["check_in"], s["check_out"]), "night"),
        _plural(s.get("rooms") or 1, "room"),
    ]
    if nightly:
        parts.append(f"{_money(nightly)} per night")
    return " · ".join(parts)


def _flight_detail(fare: dict) -> str:
    arrow = "⇄" if fare.get("return_date") else "→"
    route = (
        f"{_city(fare['origin_label']) or fare['origin_code']} {arrow} "
        f"{_city(fare['destination_label']) or fare['destination_code']}"
    )
    when = date_range(fare["departure_date"], fare.get("return_date"))
    return (
        f"Google Flights · {route} · {when} · "
        f"{_plural(fare['num_travelers'], 'traveller')}"
    )


# ── SerpAPI call accounting (cached answers are free) ─────────────────────────


def _cached(key: str) -> bool:
    return key in get_cache()


async def _counted(keys: list[str], coro: Awaitable):
    """Await an adapter lookup; returns ``(result, calls, exc)``.

    Calls = the cache entries among ``keys`` that were missing before and
    are filled after (the adapters cache every answer they fetch), plus one
    for a failed call (failures are never cached)."""
    missing = [k for k in keys if not _cached(k)]
    try:
        result, exc = await coro, None
    except Exception as e:  # reported to the caller, which decides
        result, exc = None, e
    calls = sum(1 for k in missing if _cached(k))
    if exc is not None and any(not _cached(k) for k in missing):
        calls += 1
    return result, calls, exc


def _flight_cost(fw: dict) -> int:
    return serp_flights.watch_call_estimate(fare_watch.watch_request(fw))


def _hotel_find_key(name: str, city: str, ci: str, co: str, n: int) -> str:
    return hotel_prices.find_key(name, city, ci, co, n, hotel_prices.rooms_for(n))


def _hotel_price_key(s: dict) -> str:
    return hotel_prices.price_cache_key(
        s["property_token"], s["check_in"], s["check_out"], s["adults"], s["rooms"]
    )


def _activity_keys(name: str, city: str) -> list[str]:
    return [
        activity_prices.search_cache_key(activity_prices.build_query(name, city, p))
        for p in ("getyourguide", "viator")
    ]


def _uncached(keys: list[str]) -> int:
    return sum(0 if _cached(k) else 1 for k in keys)


# ── Building the components from a saved plan ─────────────────────────────────


def _load_plan(spec: dict, user: dict) -> dict:
    plan = plans_db.get_plan(_plan_id(spec))
    if not plan or plan.get("username") != user.get("username"):
        raise PlanNotFound()
    return plan


def _trip_context(plan: dict) -> dict:
    sd = plan.get("search_data") or {}
    dep = _iso(sd.get("departure_date"))
    if not dep:
        raise InvalidSpec(
            "This plan has no departure date, so its price can't be watched."
        )
    if date.fromisoformat(dep) <= fare_watch.utcnow().date():
        raise InvalidSpec(
            "This trip has already started, so its price can't be watched."
        )
    ret = _iso(sd.get("return_date"))
    if ret and ret <= dep:
        ret = None
    destinations = sd.get("destinations") or []
    return {
        "sd": sd,
        "dep": dep,
        "ret": ret,
        "n": _travellers(sd),
        "city": _city(sd.get("destination")),
        "multi_city": isinstance(destinations, list) and len(destinations) > 1,
    }


def _fare_subject(ctx: dict) -> dict | None:
    """The flight's fare-watch fields (resolved airports), or None."""
    sd = ctx["sd"]
    if ctx["multi_city"] or not sd.get("origin") or not sd.get("destination"):
        return None
    # A one-way trip has no return flight: its trip end (ctx["ret"]) still
    # prices the stay, but the fare is the outbound flight only
    ret = None if sd.get("trip_type") == "one_way" else ctx["ret"]
    try:
        req = TravelSearchRequest(
            origin=sd["origin"],
            destination=sd["destination"],
            departure_date=ctx["dep"],
            return_date=ret,
            num_travelers=ctx["n"],
            nationality="",
        )
    except Exception:  # unparseable plan fields: the flight stays an estimate
        return None
    if not req.origin_iata or not req.destination_iata:
        return None
    return {
        "origin_label": req.origin,
        "destination_label": req.destination,
        "origin_code": req.origin_iata,
        "destination_code": req.destination_iata,
        "departure_date": ctx["dep"],
        "return_date": ret,
        "num_travelers": ctx["n"],
    }


def _ledger_search(ctx: dict) -> dict:
    """The plan's own search for the ledger: its ``num_travelers`` exactly as
    saved (so the estimates are My Plan's even when the count is missing or
    unusable and the ledger assumes one traveller), with the trip dates as
    plain days: a saved "2027-01-07T00:00:00" would otherwise give the
    ledger no nights and the hotel no price."""
    sd = ctx["sd"]
    search = dict(sd)
    for key in ("departure_date", "return_date"):
        day = _iso(sd.get(key))
        if day:
            search[key] = day
    return search


def _ledger_parts(sel: dict, ctx: dict) -> tuple[dict[str, list[dict]], int]:
    """Each selected item as the money ledger prices it (``trip_cost``, the
    arithmetic of My Plan), by kind, and the party the ledger priced them
    for."""
    search = _ledger_search(ctx)
    stops = search.get("destinations")
    ledger = trip_cost.plan_parts(
        {
            "search": search,
            "selections": sel,
            # stops saved as airport codes, named from the local airport
            # data, so the plan's hotel can be placed by its city
            "stop_names": [_city(s) for s in stops]
            if isinstance(stops, list)
            else None,
        }
    )
    by_kind: dict[str, list[dict]] = {}
    for part in ledger["parts"]:
        by_kind.setdefault(part["kind"], []).append(part)
    return by_kind, ledger["party"]["travellers"]


def _unknown(parts: list[dict], ids: dict[int, str] | None = None) -> list[dict]:
    """The items the ledger could not price: said so, never counted as 0.
    ``ids`` gives an item its own id (by identity) where one component
    holds several items (flight legs)."""
    out = []
    for p in parts:
        if p["line"] is not None:
            continue
        entry = {"label": p["unknown"]["label"], "reason": p["unknown"]["reason"]}
        if ids and id(p["item"]) in ids:
            entry["id"] = ids[id(p["item"])]
        if p["kind"] == "stay":
            # a city of a multi-city plan with no hotel: its own id, and the
            # city by name so every client can say "stay in Rome"
            u = p["unknown"]
            entry.update(id=f"stay-{u['stop']}", city=_city(u["city"]), stop=u["stop"])
            if "visit" in u:
                entry["visit"] = u["visit"]
        out.append(entry)
    return out


def _lines_total(parts: list[dict]) -> float:
    return round(sum(p["line"]["lo"] for p in parts if p["line"]), 2)


def _fare_detail(parts: list[dict], n: int, legs: int) -> str:
    """How the flight estimate is counted: a live fare read by the search is
    already for everyone, an AI-written fare is per person."""
    if legs:
        return f"{_plural(legs, 'flight leg')} you picked (estimate)"
    params = parts[0]["line"]["params"] if parts and parts[0]["line"] else {}
    if "per_person" in params:
        return _per_person_detail(params["per_person"], n, live=False)
    if "party_total" in params:
        return (
            f"The fare you picked, for all {_plural(n, 'traveller')} (estimate)"
            if n > 1
            else "The fare you picked (estimate)"
        )
    return "The flight you picked (estimate)"


def _stay_detail(line: dict | None, nights: int) -> str:
    """How the hotel estimate is counted: the rate per room, × nights × rooms."""
    params = line["params"] if line else {}
    if "nightly" in params:
        # on a multi-city trip: the nights of the hotel's own city, by name
        where = _city(params.get("city")) if "city" in params else ""
        where = f" in {where}" if where else ""
        if where and "visit" in params:
            where += f" (stop {params['stop'] + 1})"
        return (
            f"{_plural(params['nights'], 'night')}{where}"
            f" · {_plural(params['rooms'], 'room')}"
            f" · {_money(params['nightly'])} per room per night (estimate)"
        )
    if "stay" in params:
        return (
            f"{_plural(params['rooms'], 'room')} · {_money(params['stay'])}"
            " per room for the stay (estimate)"
        )
    return f"{_plural(nights, 'night')} (estimate)"


def _drafts(plan: dict, ctx: dict) -> list[dict]:
    """Every priced part of the plan, as estimates; ``_try`` marks the parts
    to look up live.

    The estimates are the money ledger's (``trip_cost.plan_parts``), so a
    part reads the same here as in My Plan: an AI-written fare and an
    activity price × travellers, a live fare as read, a hotel rate × nights ×
    rooms (one room per two travellers). An item without a price is listed in
    ``_unknown`` and adds nothing; it is never counted as 0."""
    sel = plan.get("selections") or {}
    sel = sel if isinstance(sel, dict) else {}
    city, dep, ret = ctx["city"], ctx["dep"], ctx["ret"]
    # ``n``: the party the ledger priced the estimates for. It is the plan's
    # ``num_travelers``; a plan saved without a usable one is priced for one
    # traveller, as My Plan prices it (and says so), while the live looks
    # still ask for the party the age groups give (``ctx["n"]``).
    ledger, n = _ledger_parts(sel, ctx)
    out: list[dict] = []

    flight = sel.get("flight") if isinstance(sel.get("flight"), dict) else None
    legs = [f for f in sel.get("flights") or [] if isinstance(f, dict)]
    if flight or legs:
        fares = ledger.get("flight", [])
        # an unpriced leg keeps its own id; the one picked flight is "flight"
        leg_ids = {id(f): f"flight-{i}" for i, f in enumerate(legs)}
        d = _draft(
            "flight",
            "flight",
            "Flights",
            _lines_total(fares),
            detail=_fare_detail(fares, n, len(legs)),
            _unknown=_unknown(fares, leg_ids),
        )
        fare = _fare_subject(ctx) if flight and not legs else None
        if fare:
            d["_try"] = fare
        out.append(d)

    hotel = sel.get("hotel") if isinstance(sel.get("hotel"), dict) else None
    if hotel:
        stays = ledger.get("hotel", [])
        name = str(hotel.get("name") or "").strip()
        d = _draft(
            "hotel",
            "hotel",
            name or "Hotel",
            _lines_total(stays),
            detail=_stay_detail(stays[0]["line"] if stays else None, _nights(dep, ret)),
            # the hotel's own missing price, then the cities with no hotel
            _unknown=_unknown(stays) + _unknown(ledger.get("stay", [])),
        )
        if name and city and ret and not ctx["multi_city"]:
            d["_try"] = {"name": name, "city": city}
        out.append(d)

    tried = 0
    priced = {id(p["item"]): p for p in ledger.get("activity", [])}
    for i, act in enumerate(sel.get("activities") or []):
        if not isinstance(act, dict):
            continue
        name = str(act.get("name") or "").strip()
        part = priced[id(act)]
        unit = part["line"]["params"]["each"] if part["line"] else 0.0
        d = _draft(
            f"activity-{i}",
            "activity",
            name or "Activity",
            _lines_total([part]),
            detail=_per_person_detail(unit, n, live=False) if unit else None,
            _unknown=_unknown([part]),
        )
        # each activity's own leg city; on a multi-city trip one without a
        # city is never guessed
        where = _city(act.get("city")) or ("" if ctx["multi_city"] else city)
        if name and where and tried < MAX_LIVE_ACTIVITIES:
            tried += 1
            d["_try"] = {"name": name, "city": where}
        out.append(d)

    sim = sel.get("sim") if isinstance(sel.get("sim"), dict) else None
    if sim:
        sims = ledger.get("sim", [])
        out.append(
            _draft(
                "sim",
                "other",
                "SIM / eSIM",
                _lines_total(sims),
                detail="From your search (estimate)",
                _unknown=_unknown(sims),
            )
        )
    return out


def _unpriced(drafts: list[dict]) -> list[dict]:
    """The parts of the plan that are in no total, because they have neither
    a live price nor an estimate: stored with the watch so every client can
    say so (``subject.unpriced``)."""
    return [
        {
            "id": u.get("id", d["id"]),
            "type": d["type"],
            "group": d["group"],
            # the ledger's own label, as My Plan names the item ("Flight
            # BER–LIS", the hotel's or the SIM plan's name, else the plain
            # "Flight" / "Hotel" / "Activity" / "SIM" clients localise)
            "label": u["label"],
            "reason": u["reason"],
            # a city of a multi-city plan with no hotel: which stay it is
            **{k: u[k] for k in ("city", "stop", "visit") if k in u},
        }
        for d in drafts
        if not d["live"]
        for u in d.get("_unknown") or []
    ]


# ── Live lookups at creation: each returns (calls, quota error or None) ───────


def _failed(label: str, exc: Exception) -> Exception | None:
    """A quota error stops the create; any other leaves the part an estimate."""
    if getattr(exc, "quota_exceeded", False):
        return exc
    logger.info("Trip watch: %s lookup failed: %s", label, type(exc).__name__)
    return None


async def _create_flight(d: dict, api_key: str):
    fare = d["_try"]
    worst = _flight_cost(fare)
    try:
        check = await fare_watch.fetch_fares({**fare, "flexible_days": 0}, api_key)
    except Exception as exc:
        return worst, _failed("flight", exc)
    if check.price is not None:
        d.update(
            live=True,
            label=LIVE_FLIGHT_LABEL,
            detail=_flight_detail(fare),
            price=round(float(check.price), 2),
            source="google_flights",
            status="ok",
            subject=fare,
            link=serp_flights.google_flights_url(
                fare["origin_code"],
                fare["destination_code"],
                fare["departure_date"],
                fare["return_date"],
            ),
        )
    return check.calls, None


async def _create_hotel(d: dict, ctx: dict, api_key: str):
    """Match the hotel by name, then take its baseline from the property
    look by token — what every check prices — never the list's price."""
    name, city, n = d["_try"]["name"], d["_try"]["city"], ctx["n"]
    rooms = hotel_prices.rooms_for(n)
    offers, calls, exc = await _counted(
        [_hotel_find_key(name, city, ctx["dep"], ctx["ret"], n)],
        hotel_prices.find_properties(
            name, city, ctx["dep"], ctx["ret"], n, api_key, rooms=rooms
        ),
    )
    if exc is not None:
        return calls, _failed("hotel", exc)
    match = hotel_prices.match_property(name, offers or [], city)
    if match is None:
        return calls, None
    subject = {
        "name": match.name,
        "requested_name": name,
        "city": city,
        "property_token": match.property_token,
        "check_in": ctx["dep"],
        "check_out": ctx["ret"],
        "adults": n,
        "rooms": rooms,
    }
    hp, spent, exc = await _counted(
        [_hotel_price_key(subject)],
        hotel_prices.price_property(
            match.property_token, ctx["dep"], ctx["ret"], n, api_key, rooms=rooms
        ),
    )
    calls += spent
    if exc is not None:
        return calls, _failed("hotel", exc)
    if not hp.available or not hp.total:
        return calls, None  # no rates on the property look: an estimate
    d.update(
        live=True,
        label=match.name,
        detail=_hotel_detail(subject, hp.nightly),
        price=round(float(hp.total), 2),
        unit_price=hp.nightly,
        unit="per night",
        source=hotel_prices.SOURCE,
        status="ok",
        link=hp.link or match.link,
        subject=subject,
    )
    return calls, None


async def _create_activity(d: dict, ctx: dict, api_key: str):
    name, city, n = d["_try"]["name"], d["_try"]["city"], ctx["n"]
    listings, calls, exc = await _counted(
        _activity_keys(name, city),
        activity_prices.find_listings(name, city, api_key),
    )
    if exc is not None:
        return calls, _failed(d["id"], exc)
    match = activity_prices.match_listing(name, listings or [], city)
    if match is None or match.is_category or not match.price_from:
        return calls, None
    if not match.is_usd:
        # Non-USD prices can't join a USD total: keep the AI estimate, or —
        # without one — show the listing's price, frozen, outside the total.
        if not d["price"]:
            d.update(
                _unknown=[],  # it shows the listing's price, marked "not in total"
                price=round(match.price_from * n, 2),
                currency=match.currency,
                in_total=False,
                unit_price=match.price_from,
                unit="per person",
                source=match.source,
                link=match.url,
                detail=f"{_per_person_detail(match.price_from, n, match.currency, live=True)}"
                " (estimate, not in the US-dollar total)",
            )
        return calls, None
    d.update(
        live=True,
        price=round(match.price_from * n, 2),
        unit_price=match.price_from,
        unit="per person",
        detail=_per_person_detail(match.price_from, n, live=True),
        source=match.source,
        status="ok",
        link=match.url,
        subject={
            "name": name,
            "city": city,
            "listing_url": match.url,
            "listing_title": match.title,
            "provider": match.provider,
            "query": match.query,
            "travellers": n,
            "currency": match.currency,
            "page_kind": match.page_kind,
            "price_from": match.price_from,
            "rating": match.rating,
            "reviews": match.reviews,
        },
    )
    return calls, None


async def _resolve_live(drafts: list[dict], ctx: dict, api_key: str) -> int:
    """Look up the live parts within CREATE_CALL_CAP; returns the calls made.

    Each lookup reserves its worst case from the cap and gives back what it
    didn't use, so later activities can still run. A quota error stops the
    create, carrying the calls made so far (``exc.calls``)."""
    budget = CREATE_CALL_CAP
    pending: list[tuple[Awaitable, int]] = []
    for d in drafts:
        if "_try" not in d or d["type"] == "activity":
            continue
        t = d["_try"]
        if d["type"] == "flight":
            worst = _flight_cost(t)
            job = _create_flight(d, api_key)
        else:  # the search, then the property look (its token isn't known yet)
            find = _hotel_find_key(
                t["name"], t["city"], ctx["dep"], ctx["ret"], ctx["n"]
            )
            worst = _uncached([find]) + 1
            job = _create_hotel(d, ctx, api_key)
        if worst > budget:
            job.close()
            continue
        budget -= worst
        pending.append((job, worst))

    queue = [d for d in drafts if "_try" in d and d["type"] == "activity"]
    spent = 0
    quota: Exception | None = None
    while pending or queue:
        while queue:
            t = queue[0]["_try"]
            worst = _uncached(_activity_keys(t["name"], t["city"]))
            if worst > budget:
                break
            budget -= worst
            pending.append((_create_activity(queue.pop(0), ctx, api_key), worst))
        if not pending:
            break
        results = await asyncio.gather(*(job for job, _ in pending))
        for (_, worst), (calls, exc) in zip(pending, results, strict=True):
            spent += calls
            budget += worst - calls  # give back what wasn't used
            quota = quota or exc
        pending = []
        if quota is not None:
            break
    if quota is not None:
        quota.calls = spent
        raise quota
    return spent


# ── Checking ──────────────────────────────────────────────────────────────────


def _previous(watch: dict) -> dict[str, dict]:
    """Each component's last look (its baseline before the first check)."""
    rows = ((watch.get("last_observation") or {}).get("breakdown")) or []
    prev = {c["id"]: dict(c) for c in watch["subject"].get("components") or []}
    for row in rows:
        if isinstance(row, dict) and row.get("id") in prev:
            prev[row["id"]] = row
    return prev


def _picks(watch: dict) -> list[dict]:
    """The live parts this check looks at: the flight and hotel, and up to
    MAX_LIVE_ACTIVITIES activities, least recently checked first."""
    comps = [c for c in watch["subject"].get("components") or [] if c.get("live")]
    prev = _previous(watch)
    core = [c for c in comps if c["type"] in _ANCHORS]
    acts = [c for c in comps if c["type"] == "activity"]
    order = sorted(
        range(len(acts)),
        key=lambda i: (prev[acts[i]["id"]].get("checked_at") or "", i),
    )
    return core + [acts[i] for i in order[:MAX_LIVE_ACTIVITIES]]


def _check_cost(comp: dict) -> int:
    s = comp["subject"]
    if comp["type"] == "flight":
        return _flight_cost(s)
    if comp["type"] == "hotel":
        return _uncached([_hotel_price_key(s)])
    return _uncached([activity_prices.search_cache_key(s["query"])])


async def _look(comp: dict, api_key: str):
    """One live part → ``(price or None if unavailable, extras, calls, exc)``."""
    s = comp["subject"]
    if comp["type"] == "flight":
        worst = _flight_cost(s)
        try:
            check = await fare_watch.fetch_fares({**s, "flexible_days": 0}, api_key)
        except Exception as exc:
            return None, {}, worst, exc
        price = None if check.price is None else float(check.price)
        return price, {}, check.calls, None
    if comp["type"] == "hotel":
        hp, calls, exc = await _counted(
            [_hotel_price_key(s)],
            hotel_prices.price_property(
                s["property_token"],
                s["check_in"],
                s["check_out"],
                s["adults"],
                api_key,
                rooms=s.get("rooms") or 1,
            ),
        )
        if exc is not None:
            return None, {}, calls, exc
        if not hp.available or not hp.total:
            return None, {}, calls, None
        extras = {
            "unit_price": hp.nightly,
            "detail": _hotel_detail(s, hp.nightly),
            "link": hp.link or comp.get("link"),
        }
        return float(hp.total), extras, calls, None
    listing = ActivityListing(
        provider=s["provider"],
        url=s["listing_url"],
        title=s["listing_title"],
        price_from=s.get("price_from") or 0.0,
        currency=s.get("currency") or "USD",
        is_usd=True,
        rating=s.get("rating"),
        reviews=s.get("reviews"),
        snippet="",
        page_kind=s.get("page_kind") or "activity",
        query=s["query"],
    )
    ap, calls, exc = await _counted(
        [activity_prices.search_cache_key(s["query"])],
        activity_prices.price_listing(listing, s["query"], api_key),
    )
    if exc is not None:
        return None, {}, calls, exc
    if not ap.available or not ap.is_usd or not ap.price_from:
        return None, {}, calls, None  # gone, unpriced, or now in another currency
    n = s.get("travellers") or 1
    extras = {
        "unit_price": ap.price_from,
        "detail": _per_person_detail(ap.price_from, n, live=True),
        "link": ap.url,
    }
    return round(ap.price_from * n, 2), extras, calls, None


def _row(comp: dict, prev: dict, **fields) -> dict:
    row = {k: v for k, v in comp.items() if k != "subject"}
    for key in ("checked_at", "unit_price", "detail"):
        if key in prev and comp.get("live"):
            row[key] = prev[key]
    row.update(fields)
    before = prev.get("price", comp["price"])
    row["previous_price"] = before
    row["delta"] = round(row["price"] - before, 2)
    return row


def _total(rows: list[dict]) -> float:
    return round(sum(r["price"] for r in rows if r.get("in_total", True)), 2)


def _observed(rows: list[dict]) -> dict:
    def ids(status: str) -> list[str]:
        return [r["id"] for r in rows if r.get("status") == status]

    return {
        "live": sum(1 for r in rows if r.get("live")),
        "estimates": sum(1 for r in rows if not r.get("live")),
        "unavailable": ids("unavailable"),
        "stale": ids("stale"),
        "errors": ids("error"),
    }


# ── Notification wording ──────────────────────────────────────────────────────


def _reference_prices(watch: dict, ref: float) -> dict[str, float] | None:
    """Component prices of the look the alert is measured from — stored by
    the core in ``reference_looks`` (baseline, last alert, re-arm peak).
    None when it isn't stored or doesn't add up to ``ref``: then only the
    total is explained, never invented component moves."""
    looks = watch.get("reference_looks") or {}
    last, peak = watch.get("last_notified_price"), watch.get("own_peak_price")
    if last is None:
        key = "baseline"
    elif price_rules.rearmed(last, peak, price_rules.TRIP_STEP):
        key = "peak"
    else:
        key = "last_alert"
    rows = looks.get(key)
    if not isinstance(rows, list) or not rows:
        return None
    if abs(_total(rows) - ref) > 0.01:
        return None
    return {r["id"]: r["price"] for r in rows if "id" in r}


def _moves(watch: dict, obs: PriceObservation, ref: float) -> list[dict]:
    """Live groups whose price moved since the reference, biggest drop first."""
    before = _reference_prices(watch, ref)
    if before is None:
        return []
    groups: dict[str, float] = {}
    for row in obs.breakdown or []:
        if not row.get("live") or not row.get("in_total", True):
            continue
        d = row["price"] - before.get(row["id"], row["price"])
        groups[row["group"]] = groups.get(row["group"], 0.0) + d
    moves = [
        {"group": g, "label": MOVE_LABELS.get(g, g), "delta": round(d, 2)}
        for g, d in groups.items()
        if round(d) != 0
    ]
    return sorted(moves, key=lambda m: m["delta"])


def _signed(delta: float) -> str:
    return f"{'−' if delta < 0 else '+'}{usd(abs(delta))}"


def _phrase(moves: list[dict]) -> str:
    return ", ".join(f"{m['label']} {_signed(m['delta'])}" for m in moves)


def _x_label(label: str):
    """A component label as a spec: the known English group words localise."""
    keys = {
        "flights": "m_flights",
        "Flights": "m_flights",
        "hotel": "m_stay",
        "activities": "m_activities",
        "other": "m_other",
    }
    return S(keys[label]) if label in keys else label


def _x_phrase(moves: list[dict]):
    key = {
        "flights": "m_flights",
        "hotel": "m_stay",
        "activities": "m_activities",
        "other": "m_other",
    }
    return J(
        *[
            S(
                "t_move",
                label=S(key[m["label"]]) if m["label"] in key else m["label"],
                delta=_signed(m["delta"]),
            )
            for m in moves
        ],
        sep=", ",
    )


def _estimates_sentence(rows: list[dict]) -> str | None:
    names = [r["label"] for r in rows if not r.get("live")]
    if not names:
        return None
    shown = ", ".join(names[:MAX_NAMED_ESTIMATES])
    if len(names) > MAX_NAMED_ESTIMATES:
        shown += f" +{len(names) - MAX_NAMED_ESTIMATES} more"
    return f"Estimates ({shown}) are held fixed and never trigger alerts."


def _x_estimates(rows: list[dict]):
    names = [_x_label(r["label"]) for r in rows if not r.get("live")]
    if not names:
        return None
    shown = J(*names[:MAX_NAMED_ESTIMATES], sep=", ")
    if len(names) > MAX_NAMED_ESTIMATES:
        shown = S("t_more", shown=shown, k=len(names) - MAX_NAMED_ESTIMATES)
    return S("t_estimates", shown=shown)


def _x_unpriced(rows: list[dict]) -> list:
    out = []
    for r in rows:
        if (
            r.get("live")
            and r["type"] in _ANCHORS
            and r["status"] in ("unavailable", "error")
        ):
            name = _x_label("Flights" if r["type"] == "flight" else r["label"])
            out.append(S("t_unpriced", name=name, p=usd(r["price"])))
    return out


def _unpriced_sentences(rows: list[dict]) -> list[str]:
    out = []
    for r in rows:
        if (
            r.get("live")
            and r["type"] in _ANCHORS
            and r["status"]
            in (
                "unavailable",
                "error",
            )
        ):
            name = "Flights" if r["type"] == "flight" else r["label"]
            out.append(
                f"{name}: no live price on this check (last seen {usd(r['price'])})."
            )
    return out


def _x_your_trip(city: str | None):
    return S("t_trip_city", city=city) if city else S("t_trip")


def _your_trip(city: str | None) -> str:
    return f"Your {city} trip" if city else "Your trip"


# ── The source ────────────────────────────────────────────────────────────────


class TripSource:
    kind = "trip"
    step = price_rules.TRIP_STEP
    max_create_calls = CREATE_CALL_CAP

    def match_key(self, spec: dict) -> str:
        return f"plan:{_plan_id(spec)}"

    async def create(
        self, spec: dict, user: dict, api_key: str
    ) -> CreatedWatch | NoLivePrice:
        plan = _load_plan(spec, user)
        ctx = _trip_context(plan)
        drafts = _drafts(plan, ctx)
        calls = await _resolve_live(drafts, ctx, api_key)
        stamp = _now()
        comps = [_public(d) for d in drafts if d["live"] or d["price"] > 0]
        rows = [
            _row(c, {}, **({"checked_at": stamp} if c["live"] else {})) for c in comps
        ]
        total = _total(rows)
        if not any(c["live"] for c in comps):
            return NoLivePrice(
                message=NO_LIVE_MESSAGE,
                estimate={"price": total, "source": ESTIMATE} if comps else None,
                calls=calls,
            )
        n, city = ctx["n"], ctx["city"]
        where = city or "Your trip"
        return CreatedWatch(
            subject={
                "plan_id": plan["id"],
                "plan_name": plan.get("name"),
                "city": city or None,
                "departure_date": ctx["dep"],
                "return_date": ctx["ret"],
                "travellers": n,
                "components": comps,
                # parts with neither a live price nor an estimate: in no
                # total, and named so the apps can say so
                "unpriced": _unpriced(drafts),
                # the estimates are the money ledger's (as My Plan); watches
                # made before carry none and keep their older estimates
                "ledger": LEDGER_RULES,
            },
            baseline=PriceObservation(
                price=total,
                source="trip",
                breakdown=rows,
                observed=_observed(rows),
                calls=calls,
            ),
            title=plan.get("name") or (f"{city} trip" if city else "Your trip"),
            subtitle=f"{where} · {date_range(ctx['dep'], ctx['ret'])} · "
            f"{_plural(n, 'traveller')}",
            expires_on=ctx["dep"],
            plan_id=plan["id"],
        )

    def estimate_calls(self, watch: dict) -> int:
        return min(sum(_check_cost(c) for c in _picks(watch)), CHECK_CALL_CAP)

    async def check(self, watch: dict, api_key: str) -> PriceObservation:
        picks = _picks(watch)
        prev = _previous(watch)
        results = await asyncio.gather(*(_look(c, api_key) for c in picks))
        calls = sum(r[2] for r in results)
        errors = [r[3] for r in results if r[3] is not None]
        for exc in errors:
            if getattr(exc, "quota_exceeded", False):
                exc.calls = calls
                raise exc
        if picks and len(errors) == len(picks):
            errors[0].calls = calls
            raise errors[0]

        stamp = _now()
        looked = dict(zip((c["id"] for c in picks), results, strict=True))
        rows = []
        for comp in watch["subject"].get("components") or []:
            p = prev.get(comp["id"], comp)
            last = p.get("price", comp["price"])
            if not comp.get("live"):
                rows.append(_row(comp, {}, status="estimate"))
                continue
            if comp["id"] not in looked:
                rows.append(_row(comp, p, price=last, status="stale"))
                continue
            price, extras, _, exc = looked[comp["id"]]
            if exc is not None:
                logger.info(
                    "Trip watch %s: %s look failed: %s",
                    watch.get("id"),
                    comp["id"],
                    type(exc).__name__,
                )
                rows.append(_row(comp, p, price=last, status="error"))
            elif price is None:
                rows.append(
                    _row(comp, p, price=last, status="unavailable", checked_at=stamp)
                )
            else:
                rows.append(
                    _row(comp, p, price=price, status="ok", checked_at=stamp, **extras)
                )

        # Unavailable only when no live part priced on this check; otherwise
        # the others are carried at their last observed price (flagged).
        priced = any(r["status"] == "ok" for r in rows if r.get("live"))
        return PriceObservation(
            price=_total(rows) if priced else None,
            status="ok" if priced else "unavailable",
            source="trip",
            breakdown=rows,
            observed=_observed(rows),
            calls=calls,
        )

    def compose(
        self, kind: str, watch: dict, obs: PriceObservation, ref: float
    ) -> dict:
        s = watch["subject"]
        city, p = s.get("city"), obs.price
        rows = obs.breakdown or []
        moves = _moves(watch, obs, ref)
        phrase = _phrase(moves)
        x_trip = _x_your_trip(city)
        if kind.endswith("_target"):
            x_title = S(
                "t_target_title", trip=x_trip, p=usd(p), t=usd(watch["target_price"])
            )
            title = (
                f"🧳 {_your_trip(city)} is now {usd(p)} — below your "
                f"{usd(watch['target_price'])} target"
            )
        else:
            title = f"🧳 {_your_trip(city)} is {usd(ref - p)} cheaper"
            x_title = S("t_cheaper_title", trip=x_trip, d=usd(ref - p))
            if phrase:
                title += f": {phrase}"
                x_title = S(
                    "t_cheaper_phrase",
                    trip=x_trip,
                    d=usd(ref - p),
                    phrase=_x_phrase(moves),
                )
        body = [f"Now {usd(p)}, was {usd(ref)}."]
        x_body: list = [S("t_now", p=usd(p), r=usd(ref))]
        if phrase:
            body.append(f"{phrase[0].upper()}{phrase[1:]}.")
            x_body.append(S("t_sentence", text=CAP(_x_phrase(moves))))
        body += _unpriced_sentences(rows)
        x_body += _x_unpriced(rows)
        if any(r.get("live") and r["type"] == "flight" for r in rows):
            x_body.append(S("t_flights_note"))
            body.append(
                "Flights are the cheapest Google Flights fare on your dates, "
                "not one specific flight."
            )
        estimates = _estimates_sentence(rows)
        if estimates:
            body.append(estimates)
            x_body.append(_x_estimates(rows))
        if s.get("departure_date"):
            x_body.append(
                S(
                    "t_for",
                    dates=DR(s["departure_date"], s.get("return_date")),
                    people=S("u_traveller", n=s.get("travellers") or 1),
                )
            )
            body.append(
                f"For {date_range(s['departure_date'], s.get('return_date'))}"
                f" · {_plural(s.get('travellers') or 1, 'traveller')}."
            )
        return {
            "kind": kind,
            "title": title,
            "body": " ".join(body),
            "data": {
                "components": moves,
                "plan_id": s.get("plan_id"),
                "city": city,
                "i18n": note_text(x_title, J(*x_body)),
            },
        }


SOURCE = TripSource()

__all__: list[str] = ["SOURCE", "PlanNotFound", "TripSource"]
