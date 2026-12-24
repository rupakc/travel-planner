"""The money ledger: what a trip costs for the whole party, line by line.

One calculator for "does this fit the budget?", shaped like the carbon one
(``services/carbon.py``): pure, deterministic, no model and no network. It
reads either My Plan's ``selections`` or a search's ``results`` and returns
lines that each carry their basis, the items whose price is unknown (never
counted as zero), the assumptions made, and a verdict against the budget.

Units, fixed here once for the whole app:

- the **budget** is for the whole party and the whole trip;
- a **live fare** (``live_fare is True``) is already the total for all
  travellers (the live search asks for ``adults = num_travelers``);
- an **AI-written fare** and an **activity price** are per person;
- a **hotel rate** is per room and night; rooms default to one per two
  travellers (:func:`default_rooms`, the one room rule of the app).

The web (``frontend/src/utils/tripCost.js``) and Android (``TripCost.kt``)
mirror the My Plan half and run the same cases
(``tests/fixtures/trip_cost/cases.json``).
Design: docs/Verification-Architecture.md, section 19.5 (package 1b-2).
"""

from __future__ import annotations

import math
import re
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from . import quantity as Q
from .quantity import Quantity

MAX_PRICE = 1_000_000_000
SUM_TOLERANCE_CENTS = 100  # a rounding allowance for recomputed sums
_KNOWN_KEYS = {"flight", "flights", "hotel", "activities", "sim"}
_ASSUMPTION_TEXT = {
    "budget_covers_default": "The budget is read as the total for the whole party.",
    "rooms_default": "{rooms} room(s): one per two travellers.",
    "travellers_default": "No traveller count was given; prices are for one traveller.",
    "live_fare_all_adults": "The live fare prices every traveller as an adult.",
    "children_full_price": "Children are counted at the full price.",
}


def default_rooms(travellers: int) -> int:
    """The one room rule of the app: one room per two travellers, rounded up."""
    n = travellers if _is_int(travellers) and 1 <= travellers <= MAX_COUNT else 1
    return max(1, math.ceil(n / 2))


# ── Reading values defensively ───────────────────────────────────────────


def _is_int(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


_PLAIN_DECIMAL = re.compile(r"[0-9]+(\.[0-9]+)?")
_ISO_DAY = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
MAX_COUNT = 1000  # travellers or rooms beyond this are not a real party


def _number(v) -> float | None:
    """A finite number from 0 to MAX_PRICE, else None. A plain decimal
    written as text ("45") counts, because agents and saved plans sometimes
    hold prices that way; any other text ("varies", "$45") does not."""
    if isinstance(v, str) and _PLAIN_DECIMAL.fullmatch(v.strip()):
        v = float(v.strip())
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return None
    if isinstance(v, float) and not math.isfinite(v):
        return None
    return float(v) if 0 <= v <= MAX_PRICE else None


def _positive(v) -> float | None:
    n = _number(v)
    return n if n is not None and n > 0 else None


def _cents(v: float) -> int:
    return int((Decimal(str(v)) * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def _usd(cents: int) -> float:
    return cents / 100


def _text(v) -> str:
    return v.strip() if isinstance(v, str) else ""


def _dicts(v) -> list[dict]:
    return [x for x in v if isinstance(x, dict)] if isinstance(v, list) else []


def _day(v) -> date | None:
    if not isinstance(v, str) or not _ISO_DAY.fullmatch(v):
        return None
    try:
        return date.fromisoformat(v)
    except ValueError:
        return None


def _nights(search: dict) -> int | None:
    dep, ret = _day(search.get("departure_date")), _day(search.get("return_date"))
    if dep is None or ret is None or ret < dep:
        return None
    return max(1, (ret - dep).days)


# ── The ledger ───────────────────────────────────────────────────────────


class _Ledger:
    def __init__(self, req: dict):
        search = req.get("search") if isinstance(req.get("search"), dict) else {}
        self.search = search
        self.lines: list[dict] = []
        self.quantities: list[Quantity | None] = []
        self.unknown: list[dict] = []
        self.notes: list[dict] = []
        self.assumptions: dict[str, dict] = {}
        self.not_included: list[str] = []

        n = search.get("num_travelers")
        if _is_int(n) and 1 <= n <= MAX_COUNT:
            self.n = n
        else:
            self.n = 1
            self.assume("travellers_default")
        self.young = any(
            _is_int(search.get(k)) and search[k] >= 1 for k in ("children", "infants")
        )
        self.nights = _nights(search)
        dests = search.get("destinations")
        self.multi_city = isinstance(dests, list) and len(dests) >= 2
        rooms = req.get("rooms")
        self.rooms_given = _is_int(rooms) and 1 <= rooms <= MAX_COUNT
        self.rooms = rooms if self.rooms_given else default_rooms(self.n)
        self.fares_fresh = req.get("fares_fresh") is True

    def assume(self, code: str, **params) -> None:
        if code not in self.assumptions:
            self.assumptions[code] = {
                "code": code,
                "text": _ASSUMPTION_TEXT[code].format(**params),
                "params": params,
            }

    def line(self, kind: str, label: str, q: Quantity, **params) -> None:
        self.quantities.append(q)
        self.lines.append(
            {
                "kind": kind,
                "label": label,
                "lo": _usd(q.lo),
                "hi": _usd(q.hi),
                "basis": q.basis,
                "params": params,
            }
        )

    def miss(self, kind: str, label: str, reason: str) -> None:
        self.quantities.append(None)
        self.unknown.append({"kind": kind, "label": label, "reason": reason})

    # flights ----------------------------------------------------------------

    def fare(self, f: dict) -> Quantity | None:
        """A fare as an amount for the party, or None when it has no price."""
        price = _positive(f.get("price_usd"))
        if price is None:
            return None
        if f.get("live_fare") is True:
            if self.fares_fresh and not self.young:
                basis = "observed"
            else:
                basis = "published"
                if self.young:
                    self.assume("live_fare_all_adults")
            return Q.exact(_cents(price), "USD/trip", basis)
        if self.young:
            self.assume("children_full_price")
        per_person = Q.exact(_cents(price), "USD/person", "agent")
        return Q.per_trip(per_person, travellers=self.n)

    @staticmethod
    def flight_label(f: dict) -> str:
        out = f.get("outbound") if isinstance(f.get("outbound"), dict) else {}
        a, b = _text(out.get("origin")), _text(out.get("destination"))
        return f"Flight {a}–{b}" if a and b else "Flight"

    def fare_params(self, f: dict, q: Quantity) -> dict:
        if f.get("live_fare") is True:
            return {"party_total": _usd(q.lo), "travellers": self.n}
        return {"per_person": _usd(q.lo // self.n), "travellers": self.n}

    def selected_flight(self, f: dict) -> None:
        q = self.fare(f)
        if q is None:
            self.miss("flight", self.flight_label(f), "no_price")
        else:
            self.line("flight", self.flight_label(f), q, **self.fare_params(f, q))

    def flight_leg(self, fares: list[dict], label: str) -> None:
        if not fares:
            return
        priced = [q for q in (self.fare(f) for f in fares) if q is not None]
        if not priced:
            self.miss("flight", label, "no_price")
            return
        basis = priced[0].basis
        for q in priced[1:]:
            basis = Q.weaker(basis, q.basis)
        if len(priced) < len(fares):
            basis = "agent"
        lo, hi = min(q.lo for q in priced), max(q.hi for q in priced)
        self.line(
            "flight",
            label,
            Quantity(lo, hi, "USD/trip", basis),
            options=len(fares),
            travellers=self.n,
        )
        if len(priced) < len(fares):
            self.miss("flight", label, "unpriced_option")

    # hotels -----------------------------------------------------------------

    def stay(self, h: dict) -> tuple[Quantity | None, dict | str]:
        """A hotel's cost for the party's rooms: (amount, params) or
        (None, reason)."""
        nightly = _positive(h.get("price_per_night_usd"))
        stated = _positive(h.get("total_price_usd"))
        assumed = not self.rooms_given
        if nightly is not None and self.nights is not None:
            q = Q.per_trip(
                Q.exact(_cents(nightly), "USD/room-night", "agent"),
                nights=self.nights,
                rooms=self.rooms,
                assumed=assumed,
            )
            recomputed = _cents(nightly) * self.nights
            if stated is not None and (
                abs(_cents(stated) - recomputed) > SUM_TOLERANCE_CENTS
            ):
                self.notes.append(
                    {
                        "code": "sum_mismatch",
                        "params": {
                            "what": "hotel_total",
                            "stated": _usd(_cents(stated)),
                            "recomputed": _usd(recomputed),
                        },
                    }
                )
            params = {"nightly": nightly, "nights": self.nights, "rooms": self.rooms}
            return q, params
        if stated is not None:
            q = Q.per_trip(
                Q.exact(_cents(stated), "USD/room-stay", "agent"),
                rooms=self.rooms,
                assumed=assumed,
            )
            return q, {"stay": stated, "rooms": self.rooms}
        return None, "no_dates" if nightly is not None else "no_price"

    def rooms_used(self) -> None:
        if not self.rooms_given:
            self.assume("rooms_default", rooms=self.rooms)

    def selected_hotel(self, h: dict) -> None:
        label = _text(h.get("name")) or "Hotel"
        if self.multi_city:
            self.miss("hotel", label, "multi_city")
            return
        q, info = self.stay(h)
        if q is None:
            self.miss("hotel", label, info)
            return
        self.rooms_used()
        self.line("hotel", label, q, **info)

    def hotel_list(self, hotels: list[dict]) -> None:
        if not hotels:
            return
        if self.multi_city:
            self.miss("hotel", "Hotel", "multi_city")
            return
        priced = [q for q, _ in (self.stay(h) for h in hotels) if q is not None]
        # notes from the list are about options, not about a choice
        self.notes = [n for n in self.notes if n["params"].get("what") != "hotel_total"]
        if not priced:
            self.miss("hotel", "Hotel", "no_price")
            return
        self.rooms_used()
        lo, hi = min(q.lo for q in priced), max(q.hi for q in priced)
        self.line(
            "hotel",
            "Hotel",
            Quantity(lo, hi, "USD/trip", "agent"),
            options=len(hotels),
            nights=self.nights,
            rooms=self.rooms,
        )

    # per-person items -------------------------------------------------------

    def per_person(self, price: float) -> Quantity:
        if self.young:
            self.assume("children_full_price")
        return Q.per_trip(
            Q.exact(_cents(price), "USD/person", "agent"), travellers=self.n
        )

    def activity(self, a: dict) -> None:
        label = _text(a.get("name")) or "Activity"
        price = _number(a.get("price_usd"))
        if price is None:
            self.miss("activity", label, "no_price")
        else:
            self.line(
                "activity", label, self.per_person(price), each=price, travellers=self.n
            )

    def sim(self, s: dict) -> None:
        label = _text(s.get("plan_name")) or _text(s.get("name")) or "SIM"
        price = _positive(s.get("price_usd"))
        if price is None:
            self.miss("sim", label, "no_price")
        else:
            self.line("sim", label, Q.exact(_cents(price), "USD/trip", "agent"))

    def itinerary(self, itinerary: dict) -> bool:
        """Adds the itinerary's own estimates; False when it has none. The
        template fallback's fixed slot costs are placeholders, not estimates
        of this trip, so they are not counted."""
        total, priced, unpriced = 0, 0, 0
        days = (
            []
            if itinerary.get("source") == "template"
            or itinerary.get("price_basis") == "placeholder"
            else _dicts(itinerary.get("days"))
        )
        for day in days:
            day_sum, day_priced = 0, 0
            for slot in _dicts(day.get("slots")):
                cost = _number(slot.get("estimated_cost_usd"))
                if cost is None:
                    unpriced += 1
                    continue
                day_sum += _cents(cost)
                day_priced += 1
            total += day_sum
            priced += day_priced
            stated = _number(day.get("daily_estimated_cost_usd"))
            if (
                stated is not None
                and day_priced
                and (abs(_cents(stated) - day_sum) > SUM_TOLERANCE_CENTS)
            ):
                self.notes.append(
                    {
                        "code": "sum_mismatch",
                        "params": {
                            "what": "itinerary_day",
                            "day_number": day.get("day_number")
                            if _is_int(day.get("day_number"))
                            else None,
                            "stated": _usd(_cents(stated)),
                            "recomputed": _usd(day_sum),
                        },
                    }
                )
        if not priced:
            return False
        stated = _number(itinerary.get("total_estimated_cost_usd"))
        if stated is not None and abs(_cents(stated) - total) > SUM_TOLERANCE_CENTS:
            self.notes.append(
                {
                    "code": "sum_mismatch",
                    "params": {
                        "what": "itinerary_total",
                        "stated": _usd(_cents(stated)),
                        "recomputed": _usd(total),
                    },
                }
            )
        if self.young:
            self.assume("children_full_price")
        q = Q.per_trip(Q.exact(total, "USD/person", "agent"), travellers=self.n)
        self.line(
            "itinerary",
            "Activities and meals in the itinerary",
            q,
            per_person=_usd(total),
            travellers=self.n,
            unpriced_slots=unpriced,
        )
        return True


def _section_list(section) -> list[dict] | None:
    """A results section's items; None when the section is absent."""
    if section is None:
        return None
    if not isinstance(section, dict) or section.get("error"):
        return []
    return _dicts(section.get("results"))


def _selection_items(sel: dict):
    """My Plan's priced items in the ledger's order, as (kind, item)."""
    if isinstance(sel.get("flight"), dict):
        yield "flight", sel["flight"]
    for f in _dicts(sel.get("flights")):
        yield "flight", f
    if isinstance(sel.get("hotel"), dict):
        yield "hotel", sel["hotel"]
    for a in _dicts(sel.get("activities")):
        yield "activity", a
    if isinstance(sel.get("sim"), dict):
        yield "sim", sel["sim"]


def _add_item(led: _Ledger, kind: str, item: dict) -> None:
    if kind == "flight":
        led.selected_flight(item)
    elif kind == "hotel":
        led.selected_hotel(item)
    elif kind == "activity":
        led.activity(item)
    else:
        led.sim(item)


def _from_selections(led: _Ledger, sel: dict) -> None:
    for kind, item in _selection_items(sel):
        _add_item(led, kind, item)
    led.not_included = ["meals", "local_transport"]
    for key, value in sel.items():
        if key in _KNOWN_KEYS or key == "itinerary_slots":
            continue
        if any(
            _number(item.get("price_usd")) is not None
            or _number(item.get("estimated_cost_usd")) is not None
            for item in _dicts(value)
        ):
            led.not_included.append(key)


def _from_results(led: _Ledger, results: dict) -> None:
    flights = results.get("flights")
    if flights is not None:
        legs = _dicts(flights.get("legs")) if isinstance(flights, dict) else []
        if legs and not flights.get("error"):
            for i, leg in enumerate(legs, 1):
                fares = _dicts(leg.get("results"))
                if fares:
                    led.flight_leg(fares, f"Flight, leg {i}")
                else:
                    led.miss("flight", f"Flight, leg {i}", "no_results")
        else:
            fares = _section_list(flights)
            if fares:
                led.flight_leg(fares, "Flight")
            else:
                led.miss("flight", "Flight", "no_results")
    hotels = _section_list(results.get("hotels"))
    if hotels is not None:
        if hotels:
            led.hotel_list(hotels)
        else:
            led.miss("hotel", "Hotel", "no_results")
    led.not_included = ["local_transport"]
    if "itinerary" in results:
        itinerary = results["itinerary"]
        usable = isinstance(itinerary, dict) and not itinerary.get("error")
        if usable and led.itinerary(itinerary):
            led.notes.append({"code": "activities_in_itinerary", "params": {}})
        else:
            # Activities and meals are part of every trip: with no estimate
            # for them the trip cannot be called "within" the budget.
            led.miss("itinerary", "Activities and meals", "no_price")


def _budget(
    led: _Ledger, req: dict, total: Quantity | None, unknown: int
) -> dict | None:
    limit = _positive(led.search.get("budget_usd"))
    if limit is None:
        return None
    covers = "person" if req.get("budget_covers") == "person" else "party"
    if req.get("budget_covers") is None:
        led.assume("budget_covers_default")
    limit_cents = _cents(limit) * (led.n if covers == "person" else 1)
    if limit_cents <= 0:
        return None
    verdict = Q.compare(total, unknown, limit_cents, Q.sure_low(led.quantities))
    weak = total is None or Q.BASES.index(total.basis) < Q.BASES.index("published")
    return {
        "limit": _usd(limit_cents),
        "covers": covers,
        "verdict": verdict,
        "by_estimates": weak and verdict != "over",
    }


def compute(req: dict) -> dict:
    """The cost of a plan (``selections``) or of a search (``results``).
    Never raises on bad data: what cannot be read is unknown."""
    req = req if isinstance(req, dict) else {}
    led = _Ledger(req)
    sel, res = req.get("selections"), req.get("results")
    if isinstance(sel, dict) != isinstance(res, dict):
        if isinstance(sel, dict):
            _from_selections(led, sel)
        else:
            _from_results(led, res)
    total, unknown = Q.total(led.quantities)
    budget = _budget(led, req, total, unknown)
    return {
        "total": None
        if total is None
        else {
            "lo": _usd(total.lo),
            "hi": _usd(total.hi),
            "unit": total.unit,
            "basis": total.basis,
        },
        "sure_lo": _usd(Q.sure_low(led.quantities)),
        "lines": led.lines,
        "unknown": led.unknown,
        "notes": led.notes,
        "assumptions": list(led.assumptions.values()),
        "not_included": led.not_included,
        "party": {"travellers": led.n, "nights": led.nights, "rooms": led.rooms},
        "budget": budget,
    }


def plan_parts(req: dict) -> dict:
    """My Plan's items one by one, each with what the ledger says of it.

    For callers that show a plan part by part and must agree with My Plan to
    the cent (the trip price watch): the same request as :func:`compute`
    with ``selections``, the same arithmetic, but every item keeps its own
    answer. Returns ``{"parts": [{"kind", "item", "line", "unknown"}],
    "party"}``: ``line`` is the item's ledger line when it has a price, else
    None with ``unknown`` saying why (``no_price``, ``no_dates``,
    ``multi_city``). Never raises on bad data."""
    req = req if isinstance(req, dict) else {}
    led = _Ledger(req)
    sel = req.get("selections") if isinstance(req.get("selections"), dict) else {}
    parts = []
    for kind, item in _selection_items(sel):
        before = len(led.lines)
        _add_item(led, kind, item)
        priced = len(led.lines) > before
        parts.append(
            {
                "kind": kind,
                "item": item,
                "line": led.lines[-1] if priced else None,
                "unknown": None if priced else led.unknown[-1],
            }
        )
    return {
        "parts": parts,
        "party": {"travellers": led.n, "nights": led.nights, "rooms": led.rooms},
    }


# ── For the Trip Health Check ────────────────────────────────────────────


def _search_fields(request) -> dict:
    def get(key):
        v = getattr(request, key, None)
        return v.isoformat() if isinstance(v, date) else v

    keys = (
        "departure_date",
        "return_date",
        "num_travelers",
        "budget_usd",
        "destinations",
        "children",
        "infants",
    )
    return {k: get(k) for k in keys}


def search_ledger(
    request, results: dict, itinerary: dict | None, *, fares_fresh: bool = True
) -> dict:
    """The ledger of a search: cheapest to dearest fare and hotel, plus the
    itinerary's own estimates, against the request's budget. ``fares_fresh``
    is true only when the live fares were read in this very search; a
    re-check of a plan sends fares of unknown age, which can never prove
    "over"."""
    # A search always has a flight and a stay: a part that is missing or
    # failed is an unknown part, never a free one.
    res = {k: results.get(k) or {"results": []} for k in ("flights", "hotels")}
    res["itinerary"] = itinerary
    return compute(
        {
            "search": _search_fields(request),
            "results": res,
            "fares_fresh": fares_fresh,
            "budget_covers": "party",
        }
    )


def budget_check(ledger: dict) -> dict | None:
    """The short form of a ledger sent with the Trip Health Check, so both
    apps can say in one sentence how the plan stands against the budget."""
    budget, total = ledger.get("budget"), ledger.get("total")
    if not budget:
        return None
    return {
        "verdict": budget["verdict"],
        "limit": budget["limit"],
        "covers": budget["covers"],
        "by_estimates": budget["by_estimates"],
        "lo": total["lo"] if total else None,
        "hi": total["hi"] if total else None,
        "basis": total["basis"] if total else None,
        "unknown": len(ledger.get("unknown") or []),
        # What the observed (fresh live) prices alone come to: the part of
        # the total that is not an estimate.
        "sure_lo": ledger.get("sure_lo", 0.0),
        "travellers": ledger["party"]["travellers"],
        "rooms": ledger["party"]["rooms"],
    }


def ledger_findings(ledger: dict) -> list[dict]:
    """At most one finding: the plan is, or may be, over the budget. Built
    from the ledger's arithmetic, never from an agent's."""
    check = budget_check(ledger)
    if not check or check["verdict"] not in ("over", "may_be_over"):
        return []
    sure = check["verdict"] == "over"
    lo, limit = check["lo"], check["limit"]
    title = (
        "The trip costs more than your budget"
        if sure
        else "The trip may cost more than your budget"
    )
    detail = (
        f"Even the cheapest options come to about ${lo:,.0f} for "
        f"{check['travellers']} traveller(s); your budget is ${limit:,.0f}."
    )
    return [
        {
            "id": "budget-over-budget-ledger",
            "severity": "medium",
            "category": "budget",
            "origin": "engine",
            "certainty": "clashes" if sure else "may_clash",
            "code": "over_budget",
            "title": title,
            "detail": detail,
            "issue": detail,
            "suggestion": "",
            "params": {
                "total": lo,
                "limit": limit,
                "over": round(lo - limit, 2),
                "basis": check["basis"],
                "sure_lo": check["sure_lo"],
                "unknown": check["unknown"],
                "travellers": check["travellers"],
            },
        }
    ]


def prompt_block(ledger: dict, *, app_reports: bool = True) -> str:
    """The ledger as text for the reviewing agent, so it never has to do the
    arithmetic (or guess the units) itself. ``app_reports`` says whether the
    app itself will report an overrun; when it will not (the checks are off,
    or a part has no price), the agent may still flag a likely one."""
    party = ledger["party"]
    n = party["travellers"]
    out = [
        f"\nCost check (computed by the app; USD for the whole party of {n}, "
        "whole trip; do not redo this arithmetic):"
    ]
    for ln in ledger["lines"]:
        amount = (
            f"${ln['lo']:,.0f}"
            if ln["lo"] == ln["hi"]
            else f"${ln['lo']:,.0f} to ${ln['hi']:,.0f} (cheapest to dearest option)"
        )
        how = (
            "a live fare" if ln["basis"] in ("observed", "published") else "AI estimate"
        )
        unpriced = ln["params"].get("unpriced_slots")
        extra = (
            f"; {unpriced} stop(s) have no cost and are not counted" if unpriced else ""
        )
        out.append(f"- {ln['label']}: {amount} ({how}{extra})")
    for u in ledger["unknown"]:
        out.append(f"- {u['label']}: no price known ({u['reason']})")
    total, budget = ledger["total"], ledger["budget"]
    if total:
        out.append(
            f"Total of the known parts: ${total['lo']:,.0f}"
            + ("" if total["lo"] == total["hi"] else f" to ${total['hi']:,.0f}")
        )
    out.append(
        "Not counted: " + ", ".join(ledger["not_included"]).replace("_", " ") + "."
    )
    if not budget:
        return "\n".join(out)
    words = {
        "over": "over the budget",
        "may_be_over": "over the budget even with the cheapest options, by estimates",
        "cannot_tell": "cannot be told, because a part has no price",
        "within": "within the budget, by estimates",
        "depends": "within the budget with the cheaper options only",
    }
    out.append(
        f"Stated budget: ${budget['limit']:,.0f} for the whole party. "
        f"Result: {words[budget['verdict']]}."
    )
    if app_reports and budget["verdict"] != "cannot_tell":
        out.append(
            "The app reports this result itself: do NOT add a finding that the "
            "trip is over budget."
        )
    else:
        out.append(
            "The app does not report this itself: if the figures above make an "
            "overrun likely, you may report it as a budget finding, quoting "
            "these figures and saying what is unknown."
        )
    return "\n".join(out)


# ── One item against the whole budget (services/budget_fit.py) ───────────


def search_fields(request) -> dict:
    """The fields of a search request the ledger reads, as a plain dict."""
    return _search_fields(request)


def trip_nights(search: dict) -> int | None:
    """Whole nights from departure to return (at least 1), or None."""
    return _nights(search if isinstance(search, dict) else {})


def positive(v) -> float | None:
    """A finite amount above 0 (a plain decimal written as text counts)."""
    return _positive(v)


def cents(v: float) -> int:
    """Dollars as whole cents, rounding half up on the number as written."""
    return _cents(v)


def hotel_nights(hotel: dict, search: dict) -> int | None:
    """The nights the party would spend in this hotel, or None when that
    cannot be told. A multi-city trip splits its nights between the cities,
    and one hotel is never the whole trip's stay there."""
    led = _Ledger({"search": search if isinstance(search, dict) else {}})
    return None if led.multi_city else led.nights


def item_party_cost(
    kind: str, item: dict, search: dict, *, price: float | None = None
) -> float | None:
    """What ONE item costs the whole party in USD, by the ledger's own
    arithmetic, or None when it has no usable price (unknown, never $0).

    ``kind``: ``flight`` (a live fare is the party's total, an AI-written
    one is per person), ``hotel`` (nightly rate x its nights x the party's
    rooms), ``activity`` / ``place`` / ``event`` (per person x travellers;
    a place's price is its ``admission_fee_usd``, an event's is the
    ``price`` the caller read from its text).
    """
    if not isinstance(item, dict):
        return None
    search = search if isinstance(search, dict) else {}
    led = _Ledger({"search": search})
    q: Quantity | None = None
    if kind == "flight":
        q = led.fare(item)
    elif kind == "hotel":
        if hotel_nights(item, search) is not None:
            q = led.stay(item)[0]
    elif kind in ("activity", "place", "event"):
        if kind == "activity":
            price = _number(item.get("price_usd"))
        elif kind == "place":
            price = _number(item.get("admission_fee_usd"))
        else:
            price = _number(price)
        if price is not None:
            q = led.per_person(price)
    return None if q is None else _usd(q.lo)
