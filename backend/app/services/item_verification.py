"""Independent, multi-verifier verification of listed items (CONTRACTS C3).

Entry point (async, never raises)::

    verify_section(section, data, request, *, deps=None, budget_s=20.0) -> dict

``section`` is one of ``flights``, ``activities``, ``places_to_see``,
``events``; anything else (or an error / non-dict ``data``) comes back
unchanged. Returns a NEW dict (``data`` is never mutated) in which:

* every checked item carries ``verification``::

      {"status": "verified"|"partial"|"unverified"|"conflict",
       "passed": int, "total": int,
       "verifiers": [{"id": "link"|"web_search"|"ai_crosscheck"|"reference",
                      "label": str, "status": "pass"|"fail"|"info",
                      "detail": str, "url": str|None}]}

* items whose evidence CONTRADICTS them (permanently closed, event outside
  the trip, route not operated — backed by a cited search snippet AND the AI
  cross-check) are REMOVED and listed in ``item_verification.removed``;
* the remaining items are stably sorted verified → partial → unverified
  (multi-city flights: within each leg, and the flat list keeps leg order);
* ``item_verification`` = ``{"checked": int, "verified": int,
  "removed": [{"name": str, "reason": str}], "complete": bool}``;
* the section ``verification`` (``services/verification.py``) is recomputed
  with ``pending`` cleared.

Before the checks finish, ``mark_pending(section, data, request)`` returns a
copy whose items carry ``verification = {..., "status": "unverified",
"pending": True}`` (clients show "Checking…") and whose section
``verification`` is ``pending``; ``verify_section`` replaces both.

On any failure or when the budget runs out the data comes back unchanged
except for a recomputed, non-pending section ``verification``.

Verifiers (independent evidence; an item is ``verified`` only with at least
two passes, at least one of them not the AI, and no failing check):

* ``link`` — SSRF-safe fetch (``services/link_fetch.py``) of the item's own
  page: HTTP OK and the item's distinctive name words on the page. Search
  pages (``?q=``, ``/search``) are never evidence. Not used for flights.
* ``web_search`` — an independent search-engine query (DuckDuckGo, then
  Serper when configured): a reputable or official result whose TITLE
  matches the item's name (``services/name_match.py``); for flights a result
  naming the airline and both airports. A matching result that says the place
  has closed is a ``fail``.
* ``ai_crosscheck`` — ``ItemVerifierAgent`` judges each item from the search
  snippets (untrusted reference data). A pass needs a cited snippet that
  refers to the item; it can never alone make an item verified.
* ``reference`` (flights) — the fare is a live Google Flights result
  (``live_fare``), which also proves the itinerary is sold. Live flights are
  never removed.

Verdicts are cached in memory for 24 h per (section, normalised name, city)
(events also by date; flights per airline + airports), only when every
verifier really ran. Network calls go through ``Deps`` so tests stub them.
"""

from __future__ import annotations

import asyncio
import copy
import logging
import re
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from urllib.parse import parse_qs, urlsplit

from cachetools import TTLCache

from ..core.places import fold_place
from .name_match import distinctive_words, match_score, min_matches, words
from .verification import attach_verification

logger = logging.getLogger(__name__)

SECTIONS = (
    "flights",
    "activities",
    "places_to_see",
    "events",
    "shopping",
    "gastronomy",
)

DEFAULT_BUDGET_S = 20.0
# Every listed line item is verified, not a subset (CONTRACTS batch-4 item 2):
# the cap is only a hard ceiling against a pathological result set — real
# sections carry far fewer items, and the time budget still bounds the work.
MAX_UNITS = 48  # items (flights: distinct routes) checked per section
CONCURRENCY = 6  # parallel units per section
_SEARCH_SHARE = 0.6  # of the budget for link + search; the rest is the AI
_MAX_AI_SNIPPETS = 4

_LABELS = {
    "link": "Own page",
    "web_search": "Web search",
    "official_source": "Official source",
    "ai_crosscheck": "AI cross-check",
    "reference": "Live fare data",
}

_cache: TTLCache = TTLCache(maxsize=4000, ttl=24 * 3600)


def clear_cache() -> None:
    _cache.clear()


# ── Network seams (stubbed in tests) ──────────────────────────────────────


class SearchUnavailable(Exception):
    """Every search tier failed (not the same as 'no results')."""


@dataclass
class Deps:
    """``fetch(url) -> {"ok": bool, "code": str|None, "title": str, "text":
    str}``; ``search(query) -> [{"title", "url", "snippet"}]`` (raises
    ``SearchUnavailable`` when no tier answered); ``crosscheck(units) ->
    {"items": [...]}`` (the item verifier agent); ``airport_city(code) ->
    str`` (local DB only)."""

    fetch: Callable[[str], Awaitable[dict]]
    search: Callable[[str], Awaitable[list[dict]]]
    crosscheck: Callable[[list[dict]], Awaitable[dict]]
    airport_city: Callable[[str], str]


async def default_fetch(url: str) -> dict:
    from .link_fetch import LinkFetchError, blocked_source, extract_page, fetch_url

    if blocked_source(url):
        return {"ok": False, "code": "blocked_source", "title": "", "text": ""}
    try:
        page = await fetch_url(url)
    except LinkFetchError as exc:
        return {"ok": False, "code": exc.code, "title": "", "text": ""}
    if page.content_type == "text/plain":
        return {"ok": True, "code": None, "title": "", "text": page.text[:30000]}
    info = await asyncio.to_thread(extract_page, page.text, page.final_url)
    text = f"{info.get('description') or ''}\n{info.get('text') or ''}"
    return {"ok": True, "code": None, "title": info.get("title") or "", "text": text}


def _parse_ddg(text: str) -> list[dict] | None:
    if not isinstance(text, str) or text.startswith(("Search error", "Error:")):
        return None
    hits: list[dict] = []
    cur: dict | None = None
    for line in text.split("\n"):
        if line.startswith("Title: "):
            cur = {"title": line[7:].strip(), "url": "", "snippet": ""}
            hits.append(cur)
        elif cur is not None and line.startswith("URL: "):
            cur["url"] = line[5:].strip()
        elif cur is not None and line.startswith("Snippet: "):
            cur["snippet"] = line[9:].strip()
    return [h for h in hits if h["url"].startswith(("http://", "https://"))]


async def _serper(query: str) -> list[dict] | None:
    from ..core.config import settings

    key = getattr(settings, "serper_key", "")
    if not key:
        return None
    import httpx

    try:
        async with httpx.AsyncClient(timeout=8.0) as client:
            resp = await client.post(
                "https://google.serper.dev/search",
                json={"q": query, "gl": "us", "hl": "en", "num": 10},
                headers={"X-API-KEY": key, "Content-Type": "application/json"},
            )
        if resp.status_code != 200:
            return None
        return [
            {
                "title": str(o.get("title") or ""),
                "url": str(o.get("link") or ""),
                "snippet": str(o.get("snippet") or ""),
            }
            for o in resp.json().get("organic", [])
            if isinstance(o, dict)
        ]
    except Exception as exc:  # network / JSON
        logger.warning("item_verification serper failed: %s", exc)
        return None


async def default_search(query: str) -> list[dict]:
    """DuckDuckGo (``web_tools``); paid Serper only when DDG actually *fails*.

    A successful DDG search that legitimately returns nothing (``[]``) is not a
    reason to spend a Serper call — doing so on every empty result turned one
    search into up to ~70 paid calls when DDG was throttled. Serper is the
    fallback only when DDG errors out (``_parse_ddg`` → ``None``)."""
    from ..agents.web_tools import execute_tool

    ddg = _parse_ddg(await execute_tool("web_search", {"query": query}))
    if ddg is not None:
        return ddg  # a real DDG answer, even if it is empty
    serper = await _serper(query)
    if serper is not None:
        return serper
    raise SearchUnavailable(query)


async def default_crosscheck(units: list[dict]) -> dict:
    from ..agents.item_verifier_agent import ItemVerifierAgent
    from ..core.config import settings

    return await ItemVerifierAgent(settings.agents_dir).run(units)


def default_airport_city(code: str) -> str:
    try:
        from ..db.database import airport_city

        return airport_city(code)
    except Exception:
        return code


def default_deps() -> Deps:
    return Deps(default_fetch, default_search, default_crosscheck, default_airport_city)


# ── Domain classification ─────────────────────────────────────────────────

# Social, user-generated and shopping sites never count as evidence
_UNRELIABLE = frozenset(
    {
        "pinterest",
        "tiktok",
        "youtube",
        "youtu",
        "facebook",
        "instagram",
        "twitter",
        "reddit",
        "quora",
        "medium",
        "amazon",
        "ebay",
        "blogspot",
        "tumblr",
        "linkedin",
        "threads",
    }
)
_REPUTABLE = frozenset(
    {
        "wikipedia",
        "wikivoyage",
        "britannica",
        "unesco",
        "tripadvisor",
        "lonelyplanet",
        "timeout",
        "fodors",
        "frommers",
        "cntraveler",
        "nationalgeographic",
        "atlasobscura",
        "getyourguide",
        "viator",
        "klook",
        "tiqets",
        "musement",
        "eventbrite",
        "ticketmaster",
        "songkick",
        "japan-guide",
        "michelin",
    }
)
_FLIGHT_REPUTABLE = frozenset(
    {
        "flightconnections",
        "flightradar24",
        "flightaware",
        "flightsfrom",
        "directflights",
        "routesonline",
        "aeroroutes",
        "wikipedia",
        "kayak",
        "skyscanner",
        "expedia",
        "momondo",
        "cheapflights",
        "google",
        "tripadvisor",
        "seatguru",
    }
)
_GOV_LABELS = frozenset({"gov", "gob", "gouv", "govt", "gv", "go", "gc", "mil"})
_OFFICIAL_HOSTS = (
    "europa.eu",
    "admin.ch",
    "bund.de",
    "canada.ca",
    "diplomatie.gouv.fr",
    "auswaertiges-amt.de",
    "smartraveller.gov.au",
)
_TOURISM_WORDS = ("tourism", "turismo", "tourisme", "tourismus")


def host_of(url: str) -> str:
    try:
        host = (urlsplit(url or "").hostname or "").lower()
    except ValueError:
        return ""
    return host[4:] if host.startswith("www.") else host


# Second-level labels that are part of the public suffix under a ccTLD
# (bbc.co.uk, travel.gc.ca), so the site is the last three labels.
_SECOND_LEVEL = frozenset(
    "ac co com edu go gob gouv gov govt gc gv ne net or org".split()
)


def site_of(host: str) -> str:
    """The registered domain: one website, however many hosts it uses. Two
    pages of one site are one witness, not two."""
    labels = _labels(host[4:] if host.startswith("www.") else host)
    n = (
        3
        if len(labels) >= 3 and len(labels[-1]) == 2 and labels[-2] in _SECOND_LEVEL
        else 2
    )
    site = labels[-n:]
    return "google" if site and site[0] == "google" else ".".join(site)


def _labels(host: str) -> list[str]:
    return [p for p in host.split(".") if p]


def is_unreliable(host: str) -> bool:
    return not host or any(lab in _UNRELIABLE for lab in _labels(host))


def is_official(host: str) -> bool:
    """Government, embassy or official tourism-board host."""
    if not host or is_unreliable(host):
        return False
    labels = _labels(host)
    if labels[-1] in ("gov", "mil") or any(
        lab in ("gov", "gob", "gouv", "govt", "mil") for lab in labels[:-1]
    ):
        return True
    # Second-level government zones only under a ccTLD: npa.go.jp, travel.gc.ca,
    # gv.at — never foo.go.com (go.com is ESPN/Disney) or foo.gc.com.
    if len(labels) >= 2 and labels[-2] in _GOV_LABELS and len(labels[-1]) == 2:
        return True
    if any(host == h or host.endswith("." + h) for h in _OFFICIAL_HOSTS):
        return True
    # Tourism boards (visitbritain.com, turismo…) and museums are official for
    # tourism facts. Embassy/consulate signals are NOT trusted here by name
    # alone — an aggregator like embassypages.com must never "verify" an
    # emergency phone — so embassy sites qualify only via a gov zone above or
    # the explicit _OFFICIAL_HOSTS allow-list.
    first = labels[0]
    return (
        first.startswith("visit")
        or any(w in first for w in _TOURISM_WORDS)
        or labels[-1] == "museum"
    )


def _is_reputable(host: str, table=_REPUTABLE) -> bool:
    if not host or is_unreliable(host):
        return False
    if is_official(host):
        return True
    return any(lab in table for lab in _labels(host))


_SEARCH_PARAMS = {"q", "query", "search", "searchterm", "keyword", "keywords"}


def is_search_url(url: str) -> bool:
    """A search-results page echoes the query, so it proves nothing."""
    try:
        parts = urlsplit(url or "")
    except ValueError:
        return True
    path = (parts.path or "").lower()
    if re.search(r"(^|/)(search|s|find|results?)(/|$)", path) or re.search(
        r"(^|[/_-])search", path
    ):
        return True
    params = {k.lower() for k in parse_qs(parts.query)}
    return bool(params & _SEARCH_PARAMS)


# ── Units ─────────────────────────────────────────────────────────────────


@dataclass
class _Unit:
    key: tuple
    uid: str
    section: str
    name: str
    city: str
    url: str | None
    query: str
    details: str
    airline: str = ""
    endpoints: list[tuple[str, str]] = field(default_factory=list)  # (code, city)
    verifiers: dict[str, dict] = field(default_factory=dict)
    snippets: list[dict] = field(default_factory=list)
    conflict: str | None = None
    complete: bool = True
    cached: bool = False


def _v(
    vid: str,
    status: str,
    detail: str,
    url: str | None = None,
    sites: list[str] | None = None,
) -> dict:
    out = {
        "id": vid,
        "label": _LABELS[vid],
        "status": status,
        "detail": detail,
        "url": url if isinstance(url, str) and url.startswith("http") else None,
    }
    if sites is not None:
        # The distinct websites behind a pass: what "verified" counts
        out["sites"] = sites
    return out


def _str(value) -> str:
    return value.strip() if isinstance(value, str) else ""


def _item_city(item: dict, request) -> str:
    return _str(item.get("city")) or _str(getattr(request, "destination", "")) or ""


def _item_url(section: str, item: dict) -> str | None:
    keys = {
        "activities": ("booking_url", "url"),
        "places_to_see": ("info_url", "url", "website"),
        "events": ("url", "info_url"),
        "shopping": ("info_url", "url", "website"),
        "gastronomy": ("info_url", "url", "website"),
    }.get(section, ())
    for k in keys:
        url = _str(item.get(k))
        if url.startswith(("http://", "https://")):
            return url
    return None


def _year(item: dict, request) -> str:
    for k in ("start_date", "date"):
        m = re.match(r"(\d{4})-\d{2}", _str(item.get(k)))
        if m:
            return m.group(1)
    dep = getattr(request, "departure_date", None)
    return str(dep.year) if dep else ""


def _listing_unit(section: str, item: dict, request) -> _Unit | None:
    name = _str(item.get("name"))
    if not name:
        return None
    city = _item_city(item, request)
    details = f"City: {city}"
    url = _item_url(section, item)
    # The link is part of what was checked: another link is checked again
    key: tuple = (section, fold_place(name), fold_place(city), url)
    query = f"{name} {city}".strip()
    if section == "events":
        start, end = _str(item.get("start_date")), _str(item.get("end_date"))
        dep = getattr(request, "departure_date", None)
        ret = getattr(request, "return_date", None)
        details += f"; listed dates: {start or '?'} to {end or start or '?'}"
        if dep:
            details += f"; trip: {dep} to {ret or dep}"
        if item.get("venue"):
            details += f"; venue: {_str(item.get('venue'))}"
        key += (start, end, str(dep), str(ret))
        query = f"{name} {city} {_year(item, request)}".strip()
    elif item.get("address") or item.get("location"):
        details += f"; location: {_str(item.get('address') or item.get('location'))}"
    return _Unit(
        key=key,
        uid="",
        section=section,
        name=name,
        city=city,
        url=url,
        query=query,
        details=details,
    )


def _flight_routes(item: dict) -> list[tuple[str, str, str]]:
    """(airline, origin, destination) of every leg of one flight result."""
    routes = []
    for leg in (item.get("outbound"), item.get("return")):
        if isinstance(leg, dict):
            routes.append(
                (
                    _str(leg.get("airline")),
                    _str(leg.get("origin")),
                    _str(leg.get("destination")),
                )
            )
    if not routes:
        routes.append(
            (
                _str(item.get("airline")),
                _str(item.get("origin") or item.get("leg_from")),
                _str(item.get("destination") or item.get("leg_to")),
            )
        )
    return routes


def _route_unit(route: tuple[str, str, str], deps: Deps) -> _Unit | None:
    airline, orig, dest = route
    if not airline or not orig or not dest:
        return None
    o_city, d_city = _safe_city(deps, orig), _safe_city(deps, dest)
    return _Unit(
        key=("flights", fold_place(airline), orig.upper(), dest.upper()),
        uid="",
        section="flights",
        name=f"{airline}: {orig} → {dest}",
        city="",
        url=None,
        query=f"{airline} flights {orig} to {dest}",
        details=f"Airline {airline} flying {orig} ({o_city}) to {dest} ({d_city}), "
        "nonstop or with the airline's own connections",
        airline=airline,
        endpoints=[(orig, o_city), (dest, d_city)],
    )


def _safe_city(deps: Deps, code: str) -> str:
    try:
        city = deps.airport_city(code)
    except Exception:
        return code
    return city if isinstance(city, str) and city else code


# ── Verifiers ─────────────────────────────────────────────────────────────

_CLOSED_RE = re.compile(
    r"permanently closed|closed permanently|closed for good|has (now )?closed|"
    r"closed down|shut down|shuttered|demolished|no longer (open|operat)",
    re.I,
)
# Deliberately strict: corroborating a removal means deleting a REAL result,
# so only unambiguous evidence counts. A route is "gone" when a discontinuation
# verb and a flight/route noun both appear (so "free cancellation" never
# qualifies — "cancel" is not a verb here). An event is "off" only with
# explicit cancellation/postponement language, or a named month that disagrees
# with its listed month — never the mere presence of a date.
_ROUTE_VERB_RE = re.compile(
    r"\b(no longer|discontinu\w*|suspend\w*|axed|dropped|withdrew|withdrawn|"
    r"terminat\w*|ended|ceased|halted|pulled|scrapped)\b",
    re.I,
)
_ROUTE_NOUN_RE = re.compile(
    r"\b(flights?|route|service|nonstop|non-stop|direct)\b", re.I
)
_ROUTE_NOFLY_RE = re.compile(
    r"does(n't| not) (fly|operate|serve)|no (direct|nonstop|non-stop) flights?", re.I
)
_EVENT_GONE_RE = re.compile(
    r"\b(cancel(l)?ed|called off|postponed|rescheduled|has been moved|"
    r"will not (take place|be held|return)|no longer (taking place|held|running))\b",
    re.I,
)
_MONTHS = "jan feb mar apr may jun jul aug sep oct nov dec".split()
_MONTH_RE = re.compile(
    r"\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\b", re.I
)


def _route_gone(raw: str) -> bool:
    return bool(_ROUTE_NOFLY_RE.search(raw)) or bool(
        _ROUTE_VERB_RE.search(raw) and _ROUTE_NOUN_RE.search(raw)
    )


def _listed_event_months(unit: _Unit) -> set[str]:
    """The month abbreviations of the event's listed start/end dates."""
    return {
        _MONTHS[int(mm) - 1]
        for _, mm in re.findall(r"(\d{4})-(\d{2})-\d{2}", unit.details)
        if 1 <= int(mm) <= 12
    }


def _event_wrong_date(unit: _Unit, raw: str) -> bool:
    if _EVENT_GONE_RE.search(raw):
        return True
    listed = _listed_event_months(unit)
    if not listed:
        return False
    named = {m.lower()[:3] for m in _MONTH_RE.findall(raw)}
    # A month named in a source that is not the listed month contradicts it;
    # a source echoing the listed month (the correct date) never removes it.
    return bool(named) and not (named & listed)


def _exclude(unit: _Unit) -> tuple[str, ...]:
    return tuple(p for p in (unit.city,) if p) + tuple(
        p.strip() for p in unit.city.split(",") if p.strip()
    )


def _names_item(unit: _Unit, text: str) -> bool:
    """``text`` refers to this listing (distinctive name words)."""
    return bool(text) and _name_hit(unit, text)


def _name_hit(unit: _Unit, text: str) -> bool:
    # Accent-folded on both sides: "Sensō-ji" names "Senso-ji"
    name_words = distinctive_words(
        fold_place(unit.name), tuple(fold_place(e) for e in _exclude(unit))
    )
    if not name_words:
        return False
    return match_score(name_words, fold_place(text)) >= min_matches(name_words)


def _endpoint_hit(code: str, city: str, raw: str) -> bool:
    if re.search(rf"\b{re.escape(code.upper())}\b", raw):
        return True
    city_words = words(city) - {"airport", "international"}
    return (
        bool(city_words) and city.upper() != code.upper() and city_words <= words(raw)
    )


def _names_route(unit: _Unit, raw: str) -> bool:
    airline_words = distinctive_words(unit.airline)
    if not airline_words or match_score(airline_words, raw) < min_matches(
        airline_words
    ):
        return False
    return all(_endpoint_hit(code, city, raw) for code, city in unit.endpoints)


def _refers(unit: _Unit, hit: dict) -> bool:
    raw = f"{hit.get('title') or ''} {hit.get('snippet') or ''}"
    if unit.section == "flights":
        return _names_route(unit, raw)
    return _names_item(unit, raw)


async def _link_check(unit: _Unit, deps: Deps) -> dict | None:
    if unit.section == "flights":
        return None
    if not unit.url:
        return _v("link", "info", "No page of its own to check")
    if is_search_url(unit.url):
        return _v(
            "link", "info", "The link is a search page, not its own page", unit.url
        )
    try:
        page = await deps.fetch(unit.url)
    except Exception as exc:  # stub/network failure: not evidence either way
        logger.info("item_verification fetch failed for %s: %s", unit.url, exc)
        unit.complete = False
        return _v("link", "info", "The page could not be checked this time", unit.url)
    if not isinstance(page, dict) or not page.get("ok"):
        code = page.get("code") if isinstance(page, dict) else None
        if code in ("not_found",):
            return _v(
                "link", "fail", "The page no longer exists (HTTP 404/410)", unit.url
            )
        if code in ("timeout", "unreachable", "http_error"):
            unit.complete = False
        return _v("link", "info", "The site did not let us read the page", unit.url)
    text = f"{page.get('title') or ''}\n{(page.get('text') or '')[:30000]}"
    if _names_item(unit, text):
        return _v(
            "link",
            "pass",
            "Its own page is live and names it",
            unit.url,
            [site_of(host_of(unit.url))],
        )
    return _v("link", "info", "The page is live but does not name it", unit.url)


def _mentions_city(unit: _Unit, hit: dict) -> bool:
    """The result is about this city (a namesake elsewhere never counts)."""
    city = fold_place(unit.city.split(",")[0]) if unit.city else ""
    if not city:
        return True
    raw = fold_place(
        f"{hit.get('title') or ''} {hit.get('snippet') or ''} {hit.get('url') or ''}"
    )
    return bool(words(city) & words(raw))


def _airline_host(unit: _Unit, host: str) -> bool:
    """The airline's own site (``qatarairways.com`` for Qatar Airways)."""
    if unit.section != "flights" or not host or is_unreliable(host):
        return False
    flat = host.replace(".", "").replace("-", "")
    return any(len(w) >= 4 and w in flat for w in distinctive_words(unit.airline))


async def _search_check(unit: _Unit, deps: Deps) -> dict:
    try:
        hits = await deps.search(unit.query)
    except Exception as exc:
        logger.info("item_verification search failed for %r: %s", unit.query, exc)
        unit.complete = False
        return _v("web_search", "info", "Web search was unavailable this time")
    hits = [
        h
        for h in hits or []
        if isinstance(h, dict) and not is_unreliable(host_of(h.get("url")))
    ]
    related = [h for h in hits if _refers(unit, h)]
    # Snippets for the AI cross-check: those about the item first
    unit.snippets = (related + [h for h in hits if h not in related])[:_MAX_AI_SNIPPETS]
    table = _FLIGHT_REPUTABLE if unit.section == "flights" else _REPUTABLE
    # The link pass already covers the item's own page; a search hit on that
    # same host is not a second, independent confirmation, so it can't count
    # toward "verified".
    own_site = site_of(host_of(unit.url)) if unit.url else ""
    sites: list[str] = []
    first_url = None
    for hit in related:
        host = host_of(hit.get("url"))
        if not (_is_reputable(host, table) or _airline_host(unit, host)):
            continue
        # Flights: title + snippet already name the airline and both airports
        if unit.section != "flights":
            if not (
                _names_item(unit, hit.get("title") or "") and _mentions_city(unit, hit)
            ):
                continue
            if _CLOSED_RE.search(
                f"{hit.get('title') or ''} {hit.get('snippet') or ''}"
            ):
                return _v(
                    "web_search",
                    "fail",
                    f"A result on {host} says it has closed",
                    hit.get("url"),
                )
        site = site_of(host)
        if site == own_site or site in sites:
            continue
        sites.append(site)
        first_url = first_url or hit.get("url")
    if sites:
        sites = sites[:3]
        what = (
            "names the airline and both airports"
            if unit.section == "flights"
            else "names it"
        )
        detail = (
            f"A result on {sites[0]} {what}"
            if len(sites) == 1
            else f"Results on {', '.join(sites[:-1])} and {sites[-1]} "
            f"{what.replace('names', 'name', 1)}"
        )
        return _v("web_search", "pass", detail, first_url, sites)
    if related:
        return _v("web_search", "info", "Only unconfirmed sources mention it")
    return _v("web_search", "info", "No search result clearly names it")


async def _check_unit(unit: _Unit, deps: Deps, sem: asyncio.Semaphore) -> None:
    async with sem:
        link, search = await asyncio.gather(
            _link_check(unit, deps), _search_check(unit, deps)
        )
    if link is not None:
        unit.verifiers["link"] = link
    unit.verifiers["web_search"] = search


_CODES = {"permanently_closed", "wrong_date", "route_not_operated", "does_not_exist"}


def _clean_reason(text) -> str:
    text = re.sub(r"https?://\S+", "", _str(text))
    text = re.sub(r"\+?\d[\d\s().-]{6,}\d", "", text)
    text = " ".join(text.split())
    return text[:200]


def _corroborates(unit: _Unit, code: str, hit: dict) -> bool:
    raw = f"{hit.get('title') or ''} {hit.get('snippet') or ''}"
    if not _refers(unit, hit):
        return False
    if code == "permanently_closed":
        return unit.section != "flights" and bool(_CLOSED_RE.search(raw))
    if code == "route_not_operated":
        return unit.section == "flights" and _route_gone(raw)
    if code == "wrong_date":
        return unit.section == "events" and _event_wrong_date(unit, raw)
    return False  # absence of evidence is never a contradiction


def _apply_ai(units: list[_Unit], result) -> None:
    by_id = {u.uid: u for u in units}
    verdicts = {}
    if isinstance(result, dict) and isinstance(result.get("items"), list):
        for v in result["items"]:
            if isinstance(v, dict) and v.get("id") in by_id:
                verdicts.setdefault(v["id"], v)
    for uid, unit in by_id.items():
        v = verdicts.get(uid)
        if v is None:
            unit.complete = False
            unit.verifiers["ai_crosscheck"] = _v(
                "ai_crosscheck", "info", "No cross-check verdict this time"
            )
            continue
        refs = []
        for ref in v.get("evidence") or []:
            m = re.fullmatch(r"S(\d+)", _str(ref))
            if m and 1 <= int(m.group(1)) <= len(unit.snippets):
                refs.append(unit.snippets[int(m.group(1)) - 1])
        reason = _clean_reason(v.get("reason"))
        verdict = v.get("verdict")
        if verdict == "consistent" and any(_refers(unit, h) for h in refs):
            unit.verifiers["ai_crosscheck"] = _v(
                "ai_crosscheck",
                "pass",
                reason or "Search evidence is consistent with it",
            )
        elif verdict == "contradicted":
            code = v.get("reason_code") if v.get("reason_code") in _CODES else None
            backed = bool(code) and any(_corroborates(unit, code, h) for h in refs)
            unit.verifiers["ai_crosscheck"] = _v(
                "ai_crosscheck", "fail", reason or "Search evidence contradicts it"
            )
            if backed:
                unit.conflict = reason or code.replace("_", " ")
        else:
            unit.verifiers["ai_crosscheck"] = _v(
                "ai_crosscheck", "info", reason or "Not enough evidence to judge"
            )


# ── Combining ─────────────────────────────────────────────────────────────

_ORDER = ("link", "web_search", "official_source", "ai_crosscheck", "reference")
_RANK = {"verified": 0, "partial": 1, "unverified": 2, "conflict": 3}


def _status(verifiers: list[dict], conflict: bool) -> str:
    """Verified = two different outside websites. An AI check reads the same
    search results, so its agreement never counts; its objection, like a dead
    link, only caps the status."""
    if conflict or any(
        v["id"] == "web_search" and v["status"] == "fail" for v in verifiers
    ):
        return "conflict"
    sites = {
        s
        for v in verifiers
        if v["status"] == "pass" and v["id"] != "ai_crosscheck"
        for s in v.get("sites") or []
    }
    if len(sites) >= 2 and not any(v["status"] == "fail" for v in verifiers):
        return "verified"
    return "partial" if sites else "unverified"


def _object(verifiers: list[dict], conflict: bool) -> dict:
    # Never `authority: official` from a web address: a search hit or a page on
    # a government host is one website. Official needs the authority's record.
    verifiers = sorted(verifiers, key=lambda v: _ORDER.index(v["id"]))
    return {
        "status": _status(verifiers, conflict),
        "passed": sum(1 for v in verifiers if v["status"] == "pass"),
        "total": len(verifiers),
        "verifiers": verifiers,
    }


_NOT_CHECKED = {"status": "unverified", "passed": 0, "total": 0, "verifiers": []}


def _flight_verification(item: dict, units: list[_Unit | None]) -> dict:
    live = item.get("live_fare") is True
    out: list[dict] = []
    checked = [u for u in units if u is not None and u.verifiers]
    if units and len(checked) == len(units):
        for vid in ("web_search", "ai_crosscheck"):
            parts = [u.verifiers.get(vid) for u in checked]
            if any(p is None for p in parts):
                continue
            if all(p["status"] == "pass" for p in parts):
                status = "pass"
            elif any(p["status"] == "fail" for p in parts):
                status = "fail"
            else:
                status = "info"
            detail = "; ".join(
                f"{u.name.split(': ', 1)[-1]}: {p['detail']}"
                for u, p in zip(checked, parts)
            )
            url = next((p["url"] for p in parts if p.get("url")), None)
            # Every leg needs its own two websites: the weakest leg decides
            sites = (
                min((p.get("sites") or [] for p in parts), key=len)
                if status == "pass" and vid == "web_search"
                else None
            )
            out.append(_v(vid, status, detail, url, sites))
    if live:
        out.append(
            _v(
                "reference",
                "pass",
                "This itinerary is a live Google Flights result",
                _str(item.get("booking_url")) or None,
            )
        )
    if not out:
        return dict(_NOT_CHECKED)
    conflict = (not live) and any(u is not None and u.conflict for u in checked)
    obj = _object(out, conflict)
    if live:
        # The label speaks for the fare: read from one named source (Google
        # Flights), which is good evidence but not two independent ones.
        obj["status"] = "partial"
        obj["basis"] = "source"
    return obj


# ── Main ──────────────────────────────────────────────────────────────────


def _items_lists(data: dict) -> list[list]:
    lists = []
    if isinstance(data.get("results"), list):
        lists.append(data["results"])
    for leg in data.get("legs") or []:
        if isinstance(leg, dict) and isinstance(leg.get("results"), list):
            lists.append(leg["results"])
    return lists


def _display_name(section: str, item: dict) -> str:
    if section == "flights":
        routes = _flight_routes(item)
        return ", ".join(f"{a} {o}→{d}" for a, o, d in routes if a) or "Flight"
    return _str(item.get("name")) or "Item"


async def _run(section: str, data: dict, request, deps: Deps, budget_s: float) -> dict:
    started = time.monotonic()
    out = copy.deepcopy(data)
    lists = _items_lists(out)
    if not lists:
        return out

    # Units (deduplicated), in display order; at most MAX_UNITS checked
    units: dict[tuple, _Unit] = {}
    item_units: list[tuple[dict, list[_Unit | None]]] = []
    seen_items: set[int] = set()
    for lst in lists:
        for item in lst:
            if not isinstance(item, dict) or id(item) in seen_items:
                continue
            seen_items.add(id(item))
            if section == "flights":
                raw = [_route_unit(r, deps) for r in _flight_routes(item)]
            else:
                raw = [_listing_unit(section, item, request)]
            mine: list[_Unit | None] = []
            for u in raw:
                if u is None:
                    mine.append(None)
                    continue
                if u.key not in units and len(units) < MAX_UNITS:
                    u.uid = f"i{len(units)}"
                    units[u.key] = u
                mine.append(units.get(u.key))
            item_units.append((item, mine))

    todo = []
    for u in units.values():
        hit = _cache.get(u.key)
        if hit is not None:
            u.verifiers, u.conflict = copy.deepcopy(hit[0]), hit[1]
            u.cached = True
        else:
            todo.append(u)

    if todo:
        sem = asyncio.Semaphore(CONCURRENCY)
        tasks = [asyncio.create_task(_check_unit(u, deps, sem)) for u in todo]
        _done, pending = await asyncio.wait(tasks, timeout=budget_s * _SEARCH_SHARE)
        for t in pending:
            t.cancel()
        for u, t in zip(todo, tasks):
            if t in pending or t.cancelled() or t.exception() is not None:
                u.complete = False
                u.verifiers.setdefault(
                    "web_search",
                    _v("web_search", "info", "Web search did not finish in time"),
                )
        remaining = budget_s - (time.monotonic() - started)
        # Only units with search evidence go to the model (no evidence = no
        # judgement, and no spend)
        with_evidence = [u for u in todo if u.snippets]
        for u in todo:
            if not u.snippets:
                u.verifiers["ai_crosscheck"] = _v(
                    "ai_crosscheck", "info", "No search evidence to cross-check"
                )
        ai_units = [
            {
                "id": u.uid,
                "section": section,
                "name": u.name,
                "details": u.details,
                "snippets": u.snippets,
            }
            for u in with_evidence
        ]
        result = None
        if ai_units and remaining > 1.0:
            try:
                result = await asyncio.wait_for(deps.crosscheck(ai_units), remaining)
            except Exception as exc:  # timeout, model error
                logger.info(
                    "item_verification crosscheck failed (%s): %s", section, exc
                )
        if isinstance(result, dict) and result.get("error"):
            result = None
        if with_evidence:
            _apply_ai(with_evidence, result)
        for u in todo:
            if u.complete:
                _cache[u.key] = (copy.deepcopy(u.verifiers), u.conflict)

    # Per-item verification, removals, ordering
    removed: list[dict] = []
    drop: set[int] = set()
    for item, mine in item_units:
        if section == "flights":
            ver = _flight_verification(item, mine)
            conflict_reason = next(
                (u.conflict for u in mine if u is not None and u.conflict), None
            )
        else:
            u = mine[0] if mine else None
            if u is None or not u.verifiers:
                ver = dict(_NOT_CHECKED)
            else:
                ver = _object(list(u.verifiers.values()), bool(u.conflict))
            conflict_reason = u.conflict if u is not None else None
        item["verification"] = ver
        # Events the model gave no link for: attach a real page the web search
        # already found, so every event carries a linked source. Drawn only
        # from a passing web_search (http(s), non-search); `source_url` is
        # deliberately a key `_item_url` does not read, so it never feeds back
        # into a later verification (no extra fetch, no level change).
        if section == "events" and u is not None and not _item_url("events", item):
            web = u.verifiers.get("web_search") or {}
            cand = web.get("url") if web.get("status") == "pass" else None
            if (
                isinstance(cand, str)
                and cand.startswith(("http://", "https://"))
                and not is_search_url(cand)
            ):
                item["source_url"] = cand
        if ver["status"] == "conflict":
            # A contradicted item must not still say "found online"
            item.pop("link_verified", None)
        # Removed only on corroborated evidence (`unit.conflict`); a single
        # unconfirmed report keeps the item, sorted last
        if ver["status"] == "conflict" and conflict_reason:
            drop.add(id(item))
            removed.append(
                {
                    "name": _display_name(section, item),
                    "reason": conflict_reason or "Evidence contradicts it",
                }
            )

    for lst in lists:
        kept = [i for i in lst if not (isinstance(i, dict) and id(i) in drop)]
        kept.sort(
            key=lambda i: (
                _RANK.get((i.get("verification") or {}).get("status"), 2)
                if isinstance(i, dict)
                else 2
            )
        )
        lst[:] = kept
    if section == "flights" and isinstance(out.get("legs"), list) and len(lists) > 1:
        # Flat list keeps the journey order, leg by leg
        out["results"].sort(
            key=lambda i: (
                i.get("leg_index", 0) if isinstance(i.get("leg_index"), int) else 0
            )
        )

    shown = [i for i in lists[0] if isinstance(i, dict)]

    def _count(status: str) -> int:
        return sum(1 for i in shown if i["verification"]["status"] == status)

    out["item_verification"] = {
        "checked": sum(1 for i in shown if i["verification"]["total"]),
        "verified": _count("verified"),
        # Per-item pass/partial/fail tallies so the section verification
        # (services/verification.py) can turn them into a confidence number.
        "partial": _count("partial"),
        "unverified": _count("unverified"),
        "removed": removed,
        "complete": all(u.complete for u in units.values()),
    }
    return out


_PENDING_ITEM = {
    "status": "unverified",
    "passed": 0,
    "total": 0,
    "verifiers": [],
    "pending": True,
}


def mark_pending(section: str, data, request):
    """Copy of ``data`` with every item (and the section) flagged pending, to
    stream while ``verify_section`` runs. Never raises; error / unknown
    sections come back unchanged."""
    if section not in SECTIONS or not isinstance(data, dict) or data.get("error"):
        return data
    try:
        out = copy.deepcopy(data)
        for lst in _items_lists(out):
            for item in lst:
                if isinstance(item, dict):
                    item["verification"] = dict(_PENDING_ITEM)
        return attach_verification(section, out, request, pending=True)
    except Exception:
        logger.exception("item_verification: mark_pending failed")
        return data


def _finish(section: str, data: dict, request) -> dict:
    try:
        return attach_verification(section, data, request)
    except Exception:
        logger.exception("item_verification: section verification failed")
        return data


async def verify_section(
    section: str,
    data,
    request,
    *,
    deps: Deps | None = None,
    budget_s: float = DEFAULT_BUDGET_S,
):
    """See the module docstring. Never raises; never mutates ``data``."""
    if section not in SECTIONS or not isinstance(data, dict) or data.get("error"):
        return data
    try:
        out = await asyncio.wait_for(
            _run(section, data, request, deps or default_deps(), budget_s),
            budget_s + 5.0,
        )
    except Exception:
        logger.warning("item_verification failed for %s", section, exc_info=True)
        out = data
    return _finish(section, out, request)
