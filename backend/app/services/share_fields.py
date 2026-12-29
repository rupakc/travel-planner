"""What a public share link may show of a plan: every field is listed here.

Anything not listed (the owner's notes and edits, packing lists, quotes from an
imported link, reasons built from the traveller's preferences, fields added
later) stays private. A value of another type than the listed one is dropped.
Add a field only when a public page shows it.
"""

import math
import re

MAX_TEXT = 2000
MAX_ITEMS = 100
_SCALAR = object()
_LAYOUT = object()
_NIGHTS = object()  # nights asked per city, aligned with `destinations`

_LEG = dict.fromkeys(
    (
        "airline",
        "flight_number",
        "origin",
        "destination",
        "departure_date",
        "departure_time",
        "arrival_date",
        "arrival_time",
        "duration_minutes",
        "stops",
    ),
    _SCALAR,
)
_FLIGHT = {
    **_LEG,
    **dict.fromkeys(
        (
            "price_usd",
            # whether price_usd is for the whole party or per person
            "live_fare",
            "trip_type",
            "leg_index",
            "leg_from",
            "leg_to",
            "leg_date",
        ),
        _SCALAR,
    ),
    "outbound": _LEG,
    "return": _LEG,
}
_PLACE = ("name", "title", "category", "description", "city", "location")
_SLOT = dict.fromkeys(
    (
        "key",
        "day_number",
        "date",
        "time_of_day",
        "activity",
        "location",
        "city",
        "lat",
        "lng",
        "duration_hours",
        "estimated_cost_usd",
        "start_time",
        "end_time",
        "from_link",
    ),
    _SCALAR,
)
SELECTIONS = {
    "flight": _FLIGHT,
    "flights": [_FLIGHT],
    "hotel": {
        **dict.fromkeys(
            (
                *_PLACE,
                "neighborhood",
                "star_rating",
                "review_score",
                "price_per_night_usd",
                "total_price_usd",
                "check_in",
                "check_out",
                # which city of a multi-city trip the hotel is in, so a
                # shared plan prices it for that city's nights like My Plan
                "stop_index",
            ),
            _SCALAR,
        ),
        "amenities": [_SCALAR],
    },
    "activities": [
        dict.fromkeys(
            (*_PLACE, "duration", "duration_hours", "price_usd", "rating"), _SCALAR
        )
    ],
    "places_to_see": [
        dict.fromkeys((*_PLACE, "neighbourhood", "address", "rating"), _SCALAR)
    ],
    "walking_tours": [
        dict.fromkeys((*_PLACE, "provider", "url", "duration", "rating"), _SCALAR)
    ],
    "events": [
        dict.fromkeys(
            (*_PLACE, "venue", "start_date", "end_date", "date_certainty", "price"),
            _SCALAR,
        )
    ],
    "sim": {
        **dict.fromkeys(
            ("provider", "plan_name", "price_usd", "data_gb", "validity_days"), _SCALAR
        ),
        "network_quality": {"speed": _SCALAR},
    },
    "getting_around": [dict.fromkeys(("name", "type", "city", "price_info"), _SCALAR)],
    "tips": [dict.fromkeys(("title", "body", "category"), _SCALAR)],
    # Layover Details added to the plan: generic guidance + public source URLs
    # only (no dates, origin or personal data), so whitelist-safe.
    "layovers": [
        {
            **dict.fromkeys(("airport_code", "leg_key", "title", "summary"), _SCALAR),
            "bullets": [_SCALAR],
            "sources": [dict.fromkeys(("title", "url", "publisher", "as_of"), _SCALAR)],
        }
    ],
    "itinerary": {
        "total_estimated_cost_usd": _SCALAR,
        # "template" / "placeholder": the slot costs are fixed fillers, so
        # the public page must not show them as the trip's cost
        "source": _SCALAR,
        "price_basis": _SCALAR,
        "days": [
            {
                **dict.fromkeys(
                    (
                        "day_number",
                        "date",
                        "theme",
                        "city",
                        "daily_estimated_cost_usd",
                    ),
                    _SCALAR,
                ),
                "slots": [_SLOT],
                "link_extras": [{"name": _SCALAR}],
            }
        ],
    },
    "itinerary_slots": [_SLOT],
    "itinerary_layout": _LAYOUT,
}

# Personal fields (nationality, visas, permits, accessibility, budget) are not
# listed.
SEARCH = {
    **dict.fromkeys(
        (
            "origin",
            "destination",
            "departure_date",
            "return_date",
            "num_travelers",
            "adults",
            "children",
            "seniors",
            "infants",
            "pace",
        ),
        _SCALAR,
    ),
    "destinations": [_SCALAR],
    # nights asked per city (with the dates they size each city's stay);
    # removed again unless the share shows exact dates
    "destination_nights": _NIGHTS,
    "interests": [_SCALAR],
}

_SLOT_KEY_RE = re.compile(r"\d{1,3}-[a-z][a-z _-]{0,30}(?:#\d{1,2})?\Z")
_FINGERPRINT_RE = re.compile(r"[0-9a-z]{1,16}\Z")
_DROP = object()


def _scalar(value):
    if isinstance(value, str):
        return value[:MAX_TEXT]
    if isinstance(value, float) and not math.isfinite(value):
        return _DROP
    return value if value is None or isinstance(value, (bool, int, float)) else _DROP


def _layout(value):
    """Which activity was moved where, or removed: slot keys only, no text."""
    if not isinstance(value, dict) or not isinstance(value.get("positions"), dict):
        return _DROP
    mark = value.get("fingerprint")
    if not isinstance(mark, str) or not _FINGERPRINT_RE.match(mark):
        return _DROP
    moves = {
        k: v
        for k, v in list(value["positions"].items())[:MAX_ITEMS]
        if _SLOT_KEY_RE.match(str(k))
        and (v is None or (isinstance(v, str) and _SLOT_KEY_RE.match(v)))
    }
    return {"fingerprint": mark, "positions": moves}


def _nights(value):
    """Whole nights or null, one entry per city: an entry of any other kind
    becomes null in place (dropping it would move every later city's nights
    onto the wrong city). 2.0 is 2, as in the money ledger."""
    if not isinstance(value, list):
        return _DROP

    def whole(v):
        if isinstance(v, float) and math.isfinite(v) and v.is_integer():
            v = int(v)
        ok = isinstance(v, int) and not isinstance(v, bool) and v > 0
        return v if ok else None

    return [whole(v) for v in value[:MAX_ITEMS]]


def _pick(value, spec):
    if spec is _SCALAR:
        return _scalar(value)
    if spec is _LAYOUT:
        return _layout(value)
    if spec is _NIGHTS:
        return _nights(value)
    if isinstance(spec, list):
        if not isinstance(value, list):
            return _DROP
        picked = (_pick(v, spec[0]) for v in value[:MAX_ITEMS])
        return [v for v in picked if v is not _DROP]
    if not isinstance(value, dict):
        return _DROP
    out = {}
    for key, inner in spec.items():
        if key in value and (v := _pick(value[key], inner)) is not _DROP:
            out[key] = v
    return out


def public_selections(selections) -> dict:
    return _pick(selections if isinstance(selections, dict) else {}, SELECTIONS)


def public_search(search) -> dict:
    return _pick(search if isinstance(search, dict) else {}, SEARCH)
