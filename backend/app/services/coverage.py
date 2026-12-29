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

import logging
import re

from ..core.places import fold_place

logger = logging.getLogger(__name__)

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


def _city_tokens(value: object) -> set[str]:
    """Every folded segment token of an item's ``city`` field, so a stop can be
    matched by the city name OR by a ", Country"/", Region" suffix.

    ``"Nadi, Fiji"`` → ``{"nadi", "fiji"}`` (so a country-granularity stop like
    "Fiji" is covered by a sub-city tag). A list ``city`` uses its first entry.
    Segments split only on separators (``, / |``), never on spaces, so a
    multi-word city ("Kuala Lumpur", "New York") stays one token and can't be
    matched by a stray word. Empty when absent/blank.
    """
    if isinstance(value, list):
        value = value[0] if value else None
    if not isinstance(value, str):
        return set()
    tokens: set[str] = set()
    for segment in re.split(r"[,/|]", value):
        folded = fold_place(segment)
        if folded:
            tokens.add(folded)
    return tokens


def missing_cities(request, data: object) -> list[str]:
    """Requested multi-city stops that have NO item in ``data``.

    Returns the display city names (as the traveller entered them, first
    segment only) in trip order. Empty for single-city trips, for an error
    payload, when every stop has at least one item, or when the section's items
    are not fully city-tagged (we can't attribute them, so we never raise a
    false "no results" note against items that are actually on screen). Never
    raises.

    A stop is "covered" when its folded name appears as a token of some item's
    ``city`` — matching the entered city OR a country/region suffix (so "Fiji"
    is covered by an item tagged "Nadi, Fiji"). The bias is deliberate: a false
    positive (flagging a city whose items the user can see) is worse than a
    false negative, because the note is strictly additive.
    """
    if not isinstance(data, dict) or data.get("error"):
        return []
    if not getattr(request, "is_multi_city", False):
        return []
    destinations = getattr(request, "destinations", None)
    if not destinations:
        return []

    present: set[str] = set()
    item_count = 0
    for field in _CITY_LIST_FIELDS:
        items = data.get(field)
        if not isinstance(items, list):
            continue
        for item in items:
            if not isinstance(item, dict):
                continue
            item_count += 1
            tokens = _city_tokens(item.get("city"))
            if not tokens:
                # Some item is not city-tagged: it could belong to the stop we
                # might flag, so we can't be sure. Don't cry wolf.
                return []
            present |= tokens

    # Nothing to go on (no items, or no per-city tags) → flag nothing.
    if item_count == 0 or not present:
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
        logger.info(
            "coverage: %s returned no items for %s of %s multi-city stops: %s",
            section or "section",
            len(missing),
            len(getattr(request, "destinations", []) or []),
            ", ".join(missing),
        )
    return data
