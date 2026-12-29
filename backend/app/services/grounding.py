"""Destination grounding — keep every Discover result in the destination's
own country, and tell every listing agent the resolved country so the model
never quietly substitutes a better-known place for an unfamiliar one.

Root cause this guards against: the Search form resolves "Pyongyang" to the
correct airport (FNJ) and country (North Korea, KP) in the local place data,
but the resolved **country was never passed to the specialist agents** — each
prompt said only "Find hotels in Pyongyang (identify the country …)". Asked to
guess an unfamiliar, sanctioned city's country itself, the model drifts to the
familiar neighbour and returns South-Korea hotels, activities and flights. That
is a never-invent-data / wrong-attribution violation.

Two defences, belt and suspenders:

1. :func:`grounding_line` / :func:`flights_grounding_line` give the agent the
   resolved destination **city and country, unambiguously**, and forbid
   substituting or inventing a different place.
2. :func:`filter_section` / :func:`filter_flights` are a server-side guard that
   never trusts the model: an item that clearly sits in a *different* country
   than the destination is dropped. Items with an unknown or ambiguous location
   are kept, so legitimate results with sparse location fields are never
   over-dropped.

Pure, local place-data only — no network, no LLM, never raises.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field

from ..core.places import fold_place

logger = logging.getLogger(__name__)

# Every field that may name where a listing result is. Scanned for the two
# ACCURATE signals — the destination city/country (a keep) and an explicit
# foreign COUNTRY name (a drop) — on all fields alike.
_PLACE_FIELDS = ("location", "address", "city", "venue", "neighborhood", "country")
# Fields where a bare city token reliably denotes the item's location, so a
# >=100k foreign-city NAMESAKE may be inferred from it. Deliberately NOT
# `venue` / `neighborhood` (constantly named after other places — "Palermo"
# in Buenos Aires, a "Tokyo" bar in Paris) and NOT a single-segment
# `location`/`address` (a lone district); only the `city` field whole, and the
# LAST segment of a multi-part `location`/`address` ("Gangnam, Seoul").
_CITY_FIELDS = ("city",)
_CITY_TAIL_FIELDS = ("location", "address")
# Only a confidently-resolved, notable city triggers a country-based drop by
# name alone (a small-town namesake must never drop a legitimate result).
_CITY_MIN_POP = 100_000

# Micro-states that sit inside (or are an enclave of) another country and are
# routinely visited as part of a trip to it — an item there is NOT off-country.
# Factual geography, like METRO_CODES; keeps e.g. a Vatican sight on a Rome
# trip, Monaco on a Nice/France trip. Maps enclave ISO → surrounding ISO(s).
_ENCLAVE_OF: dict[str, frozenset[str]] = {
    "VA": frozenset({"IT"}),  # Vatican City — Rome
    "SM": frozenset({"IT"}),  # San Marino
    "MC": frozenset({"FR"}),  # Monaco
    "LS": frozenset({"ZA"}),  # Lesotho — South Africa
}


@dataclass(frozen=True)
class DestinationGeo:
    """The resolved destination(s): their city names and the ISO country
    codes they span. ``resolved`` is False when no country could be worked
    out at all — the guard then drops nothing."""

    city_folded: frozenset[str] = frozenset()
    countries: frozenset[str] = frozenset()
    display: tuple[str, ...] = ()
    cities: tuple[str, ...] = ()
    resolved: bool = field(default=False)

    @property
    def label(self) -> str:
        if self.cities and self.display:
            return f"{', '.join(self.cities)} ({', '.join(self.display)})"
        return ", ".join(self.display) or ", ".join(self.cities)


def _country_from_iata(codes_csv: str | None) -> str | None:
    """ISO country code for a resolved IATA / metro code list ("FNJ" → KP),
    from the local airport data only."""
    if not codes_csv:
        return None
    from ..db.database import _iata_city_country
    from ..db.places_db import stated_countries

    first = codes_csv.split(",")[0].strip()
    info = _iata_city_country(first)
    if not info:
        return None
    codes = stated_countries(fold_place(info["country"]))
    return next(iter(codes)) if codes else None


def country_of_text(text: str) -> str | None:
    """ISO country code a destination string resolves to: an explicit trailing
    country segment first ("Pyongyang, North Korea"), else the city's own
    country ("Pyongyang" → KP). None when nothing resolves."""
    from ..db.places_db import resolve_place, stated_countries

    parts = [p.strip() for p in text.split(",") if p.strip()]
    if len(parts) > 1:
        codes = stated_countries(fold_place(parts[-1]))
        if codes:
            return next(iter(codes))
    place = resolve_place(text)
    return place.country_code if place and place.country_code else None


def destination_geo(request) -> DestinationGeo:
    """Resolve the request's destination(s) to city names + ISO country codes.

    Multi-city unions every stop's country (a wider allowed set is the safe
    choice — it only ever keeps more results). Single-city also folds in the
    country of the resolved flight IATA code, so a correctly-resolved airport
    anchors the country even when the typed name is odd."""
    if getattr(request, "is_multi_city", False) and getattr(
        request, "destinations", None
    ):
        names = [n for n in request.destinations if isinstance(n, str) and n.strip()]
    else:
        dest = getattr(request, "destination", None)
        names = [dest] if isinstance(dest, str) and dest.strip() else []

    city_folded: set[str] = set()
    cities: list[str] = []
    countries: set[str] = set()
    for raw in names:
        city = raw.split(",")[0].strip()
        if city:
            folded = fold_place(city)
            if folded and folded not in city_folded:
                city_folded.add(folded)
                cities.append(city)
        cc = country_of_text(raw)
        if cc:
            countries.add(cc)
    # Single-city: the resolved flight airport's country is authoritative too.
    if not (getattr(request, "is_multi_city", False)):
        cc = _country_from_iata(getattr(request, "destination_iata", None))
        if cc:
            countries.add(cc)

    from ..db.places_db import country_display_name

    display = tuple(country_display_name(c) for c in sorted(countries))
    return DestinationGeo(
        city_folded=frozenset(city_folded),
        countries=frozenset(countries),
        display=display,
        cities=tuple(cities),
        resolved=bool(countries),
    )


def _confident_city_country(folded: str) -> str | None:
    """ISO country of a confidently, unambiguously resolved *notable* city
    (≥ :data:`_CITY_MIN_POP` people), else None. A small or ambiguous
    namesake returns None so it can never drop a legitimate result."""
    if len(folded) < 3:
        return None
    from ..db.places_db import resolve

    res = resolve(folded)
    place = res.place
    if place is None or place.geonameid is None or res.ambiguous or res.contested:
        return None
    if place.alternate or place.population < _CITY_MIN_POP:
        return None
    return place.country_code or None


def _place_segments(item: dict) -> list[str]:
    """Every comma-separated segment of every location field — for the
    accurate signals (destination anchor, explicit foreign country name)."""
    segments: list[str] = []
    for fname in _PLACE_FIELDS:
        value = item.get(fname)
        if isinstance(value, str) and value.strip():
            segments += [s.strip() for s in value.split(",") if s.strip()]
    return segments


def _city_denoting_tokens(item: dict) -> list[str]:
    """Only the tokens where a bare city name reliably denotes the item's
    location, for the namesake inference: the whole ``city`` field, and the
    LAST segment of a multi-part ``location`` / ``address`` (never a venue, a
    neighbourhood, or a lone district token)."""
    tokens: list[str] = []
    for fname in _CITY_FIELDS:
        value = item.get(fname)
        if isinstance(value, str) and value.strip():
            tokens.append(value.strip())
    for fname in _CITY_TAIL_FIELDS:
        value = item.get(fname)
        if isinstance(value, str):
            parts = [s.strip() for s in value.split(",") if s.strip()]
            if len(parts) >= 2:  # "District, City" — the lone-token case is out
                tokens.append(parts[-1])
    return tokens


def _item_foreign_country(item: dict, geo: DestinationGeo) -> str | None:
    """ISO code of a *different* country this item clearly sits in, or None
    (anchored to the destination, or location unknown/ambiguous — keep).

    Two passes: (1) the ACCURATE signals over every location field — a mention
    of the destination city/country keeps the item, an explicit foreign
    country name marks it foreign; (2) a confident >=100k foreign-city
    NAMESAKE, but only from the fields where a bare city reliably denotes
    location (``_city_denoting_tokens``), so a neighbourhood or venue named
    after a far-off city never drops a legitimate result."""
    from ..db.places_db import stated_countries

    foreign: str | None = None
    for seg in _place_segments(item):
        folded = fold_place(seg)
        if not folded:
            continue
        if folded in geo.city_folded:
            return None  # names a destination city → anchored, keep
        codes = stated_countries(folded)
        if codes:
            if codes & geo.countries:
                return None  # names the destination country → keep
            if any(_ENCLAVE_OF.get(c, frozenset()) & geo.countries for c in codes):
                return None  # an enclave of the destination (Vatican in Rome)
            foreign = foreign or next(iter(codes))
    for token in _city_denoting_tokens(item):
        folded = fold_place(token)
        if not folded or folded in geo.city_folded:
            continue
        cc = _confident_city_country(folded)
        if cc:
            if cc in geo.countries:
                return None  # a notable city of the destination country → keep
            foreign = foreign or cc
    return foreign


def filter_section(section: str, data: dict, request) -> dict:
    """Drop listing results that clearly sit in a different country than the
    destination (hotels, activities, places, events, walking tours). Mutates
    and returns ``data``; a no-op when the destination country is unknown, the
    data is an error, or there is nothing to check."""
    if not isinstance(data, dict) or data.get("error"):
        return data
    results = data.get("results")
    if not isinstance(results, list) or not results:
        return data
    geo = destination_geo(request)
    if not geo.resolved:
        return data
    kept = []
    dropped = 0
    for item in results:
        # Deliberate, user-approved exemption: a day-trip item (``day_trip``
        # is exactly True) is KEPT even when its location resolves to a
        # different country. Cross-border day trips (e.g. a Bruges excursion
        # on a Paris trip) are explicitly wanted, so the foreign-country guard
        # must not drop them. The check is strict (``is True``) so only a
        # genuine boolean flag exempts — a stray non-bool value (e.g. the
        # string "false") still falls through to the normal foreign-country
        # drop rather than wrongly keeping a hallucinated foreign item. Every
        # other item is still subject to the normal drop.
        if (
            isinstance(item, dict)
            and item.get("day_trip") is not True
            and _item_foreign_country(item, geo)
        ):
            dropped += 1
            continue
        kept.append(item)
    if not dropped:
        return data
    if not kept:
        # Safety net: dropping EVERY item signals a resolution misfire or an
        # over-broad rule far more often than a genuinely all-foreign section;
        # an all-foreign list is better shown than an empty one caused by a
        # bug (the prompt grounding is the primary defence either way).
        logger.warning(
            "grounding: would drop ALL %d %s for %s — likely a misfire, keeping them",
            len(results),
            section,
            geo.label,
        )
        return data
    logger.info(
        "grounding: dropped %d/%d %s not in %s",
        dropped,
        len(results),
        section,
        geo.label,
    )
    data["results"] = kept
    return data


def _flight_endpoint_country(value) -> str | None:
    """ISO country for a flight endpoint (an IATA code, a city, or
    "City, Country"), or None when nothing resolves."""
    if not isinstance(value, str) or not value.strip():
        return None
    text = value.strip()
    from ..db.database import _iata_city_country
    from ..db.places_db import stated_countries

    if len(text) == 3 and text.isalpha():
        info = _iata_city_country(text.upper())
        if info:
            codes = stated_countries(fold_place(info["country"]))
            return next(iter(codes)) if codes else None
    return country_of_text(text)


def _flight_destination_country(item: dict) -> str | None:
    out = item.get("outbound")
    if isinstance(out, dict):
        for key in ("destination", "arrival_city", "city"):
            cc = _flight_endpoint_country(out.get(key))
            if cc:
                return cc
    for key in ("destination", "arrival", "to", "leg_to", "city"):
        cc = _flight_endpoint_country(item.get(key))
        if cc:
            return cc
    return None


def filter_flights(data: dict, request) -> dict:
    """Drop any flight whose arrival clearly lands in a different country than
    the destination (an AI fallback "correcting" Pyongyang → Seoul). Multi-city
    flights are left untouched (each leg has its own country). Keeps a flight
    whose destination is unknown or matches — never invents, never over-drops.
    When every flight is dropped the section is honestly empty and the client
    shows its "No flights found" state."""
    if (
        not isinstance(data, dict)
        or data.get("error")
        or data.get("legs")
        or getattr(request, "is_multi_city", False)
    ):
        return data
    results = data.get("results")
    if not isinstance(results, list) or not results:
        return data
    geo = destination_geo(request)
    if not geo.resolved:
        return data
    kept = []
    dropped = 0
    for item in results:
        if not isinstance(item, dict):
            kept.append(item)
            continue
        cc = _flight_destination_country(item)
        if cc and cc not in geo.countries:
            dropped += 1
            continue
        kept.append(item)
    if dropped:
        logger.info(
            "grounding: dropped %d/%d flights not arriving in %s",
            dropped,
            len(results),
            geo.label,
        )
        data["results"] = kept
    return data


def grounding_line(request) -> str | None:
    """Prompt text stating the resolved destination city + country and
    forbidding substitution/invention, for the listing agents (hotels,
    activities, places, events, walking tours). None when the country could
    not be resolved — the prompt then keeps its existing "identify the
    country" wording, unchanged."""
    geo = destination_geo(request)
    if not geo.resolved or not geo.cities:
        return None
    if getattr(request, "is_multi_city", False) and len(geo.cities) > 1:
        # Pair each city with ITS OWN resolved country (geo.display is the
        # whole set, sorted by code, so it cannot be zipped with the cities).
        from ..db.places_db import country_display_name

        labels = []
        for raw in request.destinations:
            name = raw.split(",")[0].strip()
            cc = country_of_text(raw)
            labels.append(f"{name} ({country_display_name(cc)})" if cc else name)
        where = f"the cities {', '.join(labels)}"
    else:
        where = f"{geo.cities[0]}, {geo.display[0]}" if geo.display else geo.cities[0]
    return (
        f"DESTINATION (already resolved — do not change it): {where}. "
        "Every result MUST be a real place physically located there. "
        "NEVER substitute a different city or a neighbouring country, even "
        "if the destination is small, remote or unfamiliar (for example, "
        "never return results from a different country with a similar name). "
        "If you are not certain a real option exists there, return fewer "
        "results or an empty list — NEVER invent one and NEVER fill the gap "
        "with somewhere else."
    )


def flights_grounding_line(request) -> str | None:
    """Prompt text for the flights AI fallback: fly to the resolved
    destination country only, and return no flights rather than invent a route
    that does not exist. None when nothing resolved."""
    geo = destination_geo(request)
    if not geo.resolved or not geo.display:
        return None
    where = ", ".join(geo.display)
    return (
        f"\nGROUNDING: the destination is in {where} (already resolved). Every "
        "flight MUST actually arrive in that country — NEVER return a flight to "
        "a different city or country, even a better-known neighbour. If you are "
        "not certain that scheduled commercial service exists on this route, "
        'return an empty results array ({"results": []}) rather than invent a '
        "flight. Do not fabricate routes, airlines or fares."
    )
