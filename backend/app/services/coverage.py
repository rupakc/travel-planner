"""Multi-city coverage check — the server-side safety net behind the per-city
prompt mandates.

The prompt mandates (in the gastronomy / shopping / activities / … agents) are
the *belt*: they tell the model to cover every city. This module is the
*suspenders*: a pure, local check that looks at what the model actually
returned and reports any requested stop that ended up with zero items, so the
clients can surface an honest "no results for <city>" note instead of silently
showing only some cities.

Pure and local — no network, no LLM, never raises. Single-city requests and
sections with no city-tagged items yield an empty result (nothing to flag).
"""

from __future__ import annotations

from ..core.places import fold_place

# The list fields a section payload may carry its city-tagged items under —
# the same set `frontend/src/utils/orderSectionByCity.js` orders by city, so
# the check and the ordering agree on where a section's items live.
_CITY_LIST_FIELDS = (
    "results",
    "hotels",
    "places",
    "events",
    "options",
    "street_food_markets",
)


def _first_segment(value: object) -> str:
    """The city token of an item's ``city`` field (a string, or the first of a
    list), without any trailing ", Country" — or "" when absent."""
    if isinstance(value, list):
        value = value[0] if value else None
    if not isinstance(value, str):
        return ""
    return value.split(",")[0].strip()


def missing_cities(request, data: object) -> list[str]:
    """Requested multi-city stops that have NO item in ``data``.

    Returns the display city names (as the traveller entered them, first
    segment only) in trip order. Empty for single-city trips, for an error
    payload, or when every stop has at least one item. Never raises.
    """
    if not isinstance(data, dict) or data.get("error"):
        return []
    if not getattr(request, "is_multi_city", False):
        return []
    destinations = getattr(request, "destinations", None)
    if not destinations:
        return []

    present: set[str] = set()
    for field in _CITY_LIST_FIELDS:
        items = data.get(field)
        if not isinstance(items, list):
            continue
        for item in items:
            if isinstance(item, dict):
                folded = fold_place(_first_segment(item.get("city")))
                if folded:
                    present.add(folded)

    # Nothing is city-tagged at all → the section isn't using per-city tags
    # (e.g. an older model run); don't cry wolf by flagging every city.
    if not present:
        return []

    missing: list[str] = []
    seen: set[str] = set()
    for raw in destinations:
        if not isinstance(raw, str):
            continue
        name = raw.split(",")[0].strip()
        folded = fold_place(name)
        if not folded or folded in seen:
            continue
        seen.add(folded)
        if folded not in present:
            missing.append(name)
    return missing


def attach_missing_cities(request, data: object, *, section: str = "") -> object:
    """Attach an additive ``missing_cities`` list to a multi-city section when
    one or more requested stops came back empty. A no-op otherwise (the key is
    only ever added when non-empty, so older clients and single-city trips are
    unaffected). Returns ``data`` for chaining."""
    missing = missing_cities(request, data)
    if missing and isinstance(data, dict):
        data["missing_cities"] = missing
        import logging

        logging.getLogger(__name__).info(
            "coverage: %s returned no items for %s of %s multi-city stops: %s",
            section or "section",
            len(missing),
            len(getattr(request, "destinations", []) or []),
            ", ".join(missing),
        )
    return data
