"""Grounding and assembly for the Layover Details modal (v3).

Constitution-critical honesty (docs/Layover-Details.md):

* **100% airport-specific, nothing generic.** Every section is a list of
  structured ``items`` (a named shop, lounge, amenity, accessibility feature,
  terminal-transfer step or quirk) that was EXTRACTED from real retrieved
  reference data. An item is kept only when it cites a real retrieved
  ``source`` (an index into this airport's retrieved sources). A section with
  no sourced items is OMITTED entirely (hide-empty, owner decision); an
  airport with no sourced sections and no transit rules streams no entry.
* **Sources are never invented.** The ``sources`` list is assembled HERE from
  real retrieval only (web-search results that pass a reputability/relevance
  filter and are fetched SSRF-safely). Any URL the model emits is discarded.
  An honest "find the official site" web-search link is always appended so the
  user has a way to verify — it is never claimed to BE the official page and it
  never backs a section item.
* **Transit rules come from the visa agent + the crawler's official entry
  rules**, not from thin web retrieval. They are authoritative and carry their
  own sources; ``can_leave_airport`` is DERIVED from those rules and the
  layover duration (omitted when undeterminable).
* **The airport record is local.** Code → name/city/country comes from the
  committed airports table, so the modal is useful and honest even with no
  network. Specifics are never invented from the record.

There is **no "general guidance" / "general plan"** copy anywhere: either we
have a real sourced airport-specific item, or the section does not appear.
"""

from __future__ import annotations

import asyncio
import logging
import re
import sqlite3
from urllib.parse import quote_plus, urlsplit

from ..db.database import get_connection, lookup_iata

logger = logging.getLogger(__name__)

# Item sections, in the order the modal renders them. Each holds structured,
# sourced, airport-specific ``items``; the transit regulations are NOT a
# section — they live in the dedicated ``transit`` object (visa agent).
SECTION_KEYS: tuple[str, ...] = (
    "terminal_transfer",
    "shopping_dining",
    "lounges",
    "amenities",
    "accessibility",
    "good_to_know",
)

# A plan step may tie to an item section or to the transit block.
_TIE_KEYS: tuple[str, ...] = (*SECTION_KEYS, "transit")

_DEFAULT_TITLES = {
    "terminal_transfer": "Getting between terminals",
    "shopping_dining": "Shopping & dining",
    "lounges": "Lounges",
    "amenities": "Amenities",
    "accessibility": "Accessibility",
    "good_to_know": "Good to know",
}

# ── Duration buckets ─────────────────────────────────────────────────────────
# A layover's plan depends on its length. Pre-compute one LayoverDetails per
# distinct (airport, bucket) across all flight layovers. Boundaries are
# half-open hours: short [0,3), medium [3,6), long [6,12), extended [12,∞).
BUCKET_ORDER: tuple[str, ...] = ("short", "medium", "long", "extended")
_BUCKET_BOUNDS: dict[str, tuple[float, float | None]] = {
    "short": (0.0, 3.0),
    "medium": (3.0, 6.0),
    "long": (6.0, 12.0),
    "extended": (12.0, None),
}
_BUCKET_LABEL = {
    "short": "short layover",
    "medium": "layover",
    "long": "long layover",
    "extended": "extended layover",
}


def bucket_for_hours(hours) -> str | None:
    """The duration bucket for a layover length in hours (``None`` when the
    value is missing or not a usable non-negative number)."""
    if hours is None:
        return None
    try:
        h = float(hours)
    except (TypeError, ValueError):
        return None
    if h < 0:
        return None
    for bucket in BUCKET_ORDER:
        lo, hi = _BUCKET_BOUNDS[bucket]
        if h >= lo and (hi is None or h < hi):
            return bucket
    return None


def bucket_for_minutes(minutes) -> str | None:
    """The duration bucket for a layover length in minutes."""
    if minutes is None:
        return None
    try:
        return bucket_for_hours(float(minutes) / 60.0)
    except (TypeError, ValueError):
        return None


def collect_layover_targets(flights_result: dict) -> list[dict]:
    """Distinct ``(airport_code, bucket)`` layover targets across every flight
    in a flights result — outbound + return + every multi-city leg.

    Deduped so each ``(airport, bucket)`` is counted once however many flights
    share it; a representative duration (the first seen, in minutes) and a city
    fallback ride along for prompting. Pure; never raises; returns ``[]`` for
    an error/empty result or when no flight has a layover."""
    if not isinstance(flights_result, dict) or flights_result.get("error"):
        return []
    targets: dict[tuple[str, str], dict] = {}

    def add(lv) -> None:
        if not isinstance(lv, dict):
            return
        code = str(lv.get("airport") or "").strip().upper()
        if not code:
            return
        bucket = bucket_for_hours(lv.get("duration_hours"))
        if bucket is None:
            return
        minutes = None
        dh = lv.get("duration_hours")
        if dh is not None:
            try:
                minutes = int(round(float(dh) * 60))
            except (TypeError, ValueError):
                minutes = None
        city = str(lv.get("city") or "").strip() or None
        key = (code, bucket)
        if key not in targets:
            targets[key] = {
                "airport_code": code,
                "bucket": bucket,
                "city": city,
                "minutes": minutes,
            }

    def scan_result(fr) -> None:
        if not isinstance(fr, dict):
            return
        for leg_key in ("outbound", "return"):
            leg = fr.get(leg_key)
            if isinstance(leg, dict):
                for lv in leg.get("layovers") or []:
                    add(lv)
        # A legacy flat AI result may carry layovers at the top level.
        for lv in fr.get("layovers") or []:
            add(lv)

    for fr in flights_result.get("results") or []:
        scan_result(fr)
    for leg in flights_result.get("legs") or []:
        if isinstance(leg, dict):
            for fr in leg.get("results") or []:
                scan_result(fr)
    return list(targets.values())


# Hosts we trust enough to show as a layover source without a name match: the
# airport's own site patterns, airlines, and well-known transit references.
# (The real guarantee is the per-result match below; this just widens it for
# obviously-relevant official hosts.)
_REPUTABLE_HINTS = (
    "airport",
    "aeroport",
    "flughafen",
    "aena",
    "iata.org",
    "skytrax",
    "loungebuddy",
    "sleepinginairports",
)

_JUNK_HOSTS = (
    "pinterest.",
    "tiktok.",
    "youtube.",
    "youtu.be",
    "facebook.",
    "instagram.",
    "twitter.",
    "x.com",
    "reddit.",
    "quora.",
    "tripadvisor.",  # user content, not an authority for layover facts
)

_MAX_SOURCES = 8
# How many candidate pages to fetch for item extraction (bounded for SLA).
_MAX_FETCH = 6
# Per-source text budget fed to the model, and the overall reference budget.
_PER_SOURCE_CHARS = 2800
_REF_BUDGET_CHARS = 14000
_WORD_RE = re.compile(r"[a-z0-9]+")


def resolve_airport(
    code: str,
    name: str | None = None,
    city: str | None = None,
    country: str | None = None,
) -> dict:
    """``{code, name, city, country}`` for an airport, local data only.

    The committed airports table wins; client-supplied name/city/country fill
    gaps for a code we do not know (e.g. a metro code member). Never invents a
    row and never touches the network. An unknown code still yields a usable
    record from whatever the client sent, so the modal degrades honestly."""
    code = (code or "").strip().upper()
    record = {
        "code": code,
        "name": (name or "").strip() or None,
        "city": (city or "").strip() or None,
        "country": (country or "").strip() or None,
    }
    row = _airport_row(code)
    if row:
        record["name"] = record["name"] or row.get("name")
        record["city"] = record["city"] or row.get("city")
        record["country"] = record["country"] or row.get("country")
    else:
        info = lookup_iata(code)
        if info:
            record["city"] = record["city"] or info.get("city")
            record["country"] = record["country"] or info.get("country")
    return record


def _airport_row(code: str) -> dict | None:
    if not code:
        return None
    try:
        with get_connection() as conn:
            row = conn.execute(
                "SELECT name, city, country FROM airports WHERE iata_code = ?",
                (code,),
            ).fetchone()
    except sqlite3.Error:
        return None
    if row is None:
        return None
    return {"name": row["name"], "city": row["city"], "country": row["country"]}


def airport_label(airport: dict) -> str:
    """Human label for prompts/titles: "Incheon International (ICN), Seoul,
    South Korea" — code always present, the rest as known."""
    parts = []
    if airport.get("name"):
        parts.append(f"{airport['name']} ({airport['code']})")
    else:
        parts.append(airport["code"])
    for key in ("city", "country"):
        if airport.get(key):
            parts.append(airport[key])
    return ", ".join(parts)


def official_site_search(airport: dict) -> dict:
    """An honest, always-correct way to reach the airport's official site: a
    web-search link, clearly labelled as a search, never claimed to be the
    official page. Built from the local record, so it is always available. It
    never backs a section item (it is not in the indexed retrieval sources)."""
    label = airport.get("name") or airport.get("code")
    query = f"{label} airport official website"
    if airport.get("city"):
        query = f"{airport['name'] or airport['code']} airport {airport['city']} official site"
    return {
        "title": f"Find the official website for {label}",
        "url": f"https://www.google.com/search?q={quote_plus(query)}",
        "publisher": "Web search",
        "as_of": None,
        "official_search": True,
    }


def official_entry_search(country: str) -> dict:
    """An honest verify link for a country's official entry/visa requirements: a
    web-search link, clearly labelled as a search, never claimed to BE an
    official page. Used so EVERY transit rule carries a resolvable source even
    when the visa agent gave no specific URL for that rule (constitution:
    everything source-linked; we never invent a source)."""
    query = f"{country} official entry visa requirements"
    return {
        "title": f"Official entry requirements for {country}",
        "url": f"https://www.google.com/search?q={quote_plus(query)}",
        "publisher": "Web search",
        "as_of": None,
        "official": False,
        "official_search": True,
    }


def _host(url: str) -> str:
    try:
        return (urlsplit(url).hostname or "").lower()
    except ValueError:
        return ""


def _words(text: str) -> set[str]:
    return {w for w in _WORD_RE.findall((text or "").lower()) if len(w) > 2}


def _is_clean(url: str) -> bool:
    if not url or not url.lower().startswith(("http://", "https://")):
        return False
    host = _host(url)
    if not host:
        return False
    return not any(j in host for j in _JUNK_HOSTS)


def _relevant(title: str, url: str, airport: dict, terms: set[str]) -> bool:
    """A retrieved result is kept only when it is plausibly about THIS airport:
    the airport's name/city words appear in the title, OR the host looks like an
    official airport/transit source and shares the airport code. Prevents a
    wrong-airport link from ever being shown as a source."""
    host = _host(url)
    blob = _words(title) | _words(url)
    code = airport.get("code", "").lower()
    if code and code in blob and any(h in host for h in _REPUTABLE_HINTS):
        return True
    if terms and len(terms & blob) >= min(2, len(terms)):
        return True
    return any(h in host for h in _REPUTABLE_HINTS) and bool(terms & blob)


def _s(value, maxlen: int) -> str:
    return str(value or "").strip()[:maxlen]


async def gather_sources(airport: dict) -> tuple[list[dict], str]:
    """Best-effort DEEP retrieval for this airport: find official/guide pages,
    fetch them SSRF-safely and extract their readable text so the model can
    pull out structured, airport-specific items.

    Returns ``(sources, reference_text)``:

    * ``sources`` — a de-duplicated list of real, relevant links (never
      invented). Its ORDER is the index space for ``items[].source``: the model
      is shown each source as ``[S<i>]`` and cites that index per item.
    * ``reference_text`` — the fetched page text, wrapped per source with its
      ``[S<i>]`` marker, as untrusted reference data.

    On any failure (offline, no results) returns ``([], "")`` — then no section
    can be sourced, so every item section is hidden (hide-empty). Never raises.
    """
    from ..agents.web_tools import execute_tool

    label = airport.get("name") or airport.get("city") or airport.get("code")
    code = airport["code"]
    terms = _words(airport.get("name") or "") | _words(airport.get("city") or "")
    queries = [
        f"{label} airport {code} terminal map transfer between terminals official",
        f"{label} airport {code} shops restaurants dining opening hours official",
        f"{label} airport {code} lounges list Priority Pass access official",
        f"{label} airport {code} services amenities showers sleep wifi official",
        f"{label} airport {code} special assistance accessibility reduced mobility",
    ]
    # 1) Collect candidate links (one per host) from the searches.
    seen: set[str] = set()
    candidates: list[dict] = []
    for query in queries:
        try:
            raw = await execute_tool("web_search", {"query": query})
        except Exception as e:  # never raises into the request
            logger.warning("layover_details search failed for %r: %s", query, e)
            continue
        for title, url, _snippet in _parse_results(raw):
            if not _is_clean(url) or not _relevant(title, url, airport, terms):
                continue
            host = _host(url)
            if host in seen:
                continue
            seen.add(host)
            candidates.append(
                {"title": title[:160] or host, "url": url, "publisher": host}
            )
            if len(candidates) >= _MAX_SOURCES:
                break
        if len(candidates) >= _MAX_SOURCES:
            break

    if not candidates:
        return [], ""

    # 2) Fetch the top candidates SSRF-safely and extract readable text.
    fetched = await _fetch_pages(candidates[:_MAX_FETCH])

    sources: list[dict] = []
    ref_blocks: list[str] = []
    budget = _REF_BUDGET_CHARS
    for cand in candidates:
        text = fetched.get(cand["url"], "")
        src = {
            "title": cand["title"],
            "url": cand["url"],
            "publisher": cand["publisher"],
            "as_of": None,
        }
        idx = len(sources)
        sources.append(src)
        if text and budget > 0:
            chunk = text[: min(_PER_SOURCE_CHARS, budget)]
            budget -= len(chunk)
            ref_blocks.append(
                f"[S{idx}] {cand['title']} ({cand['publisher']}):\n{chunk}"
            )
        if len(sources) >= _MAX_SOURCES:
            break

    if not ref_blocks:
        # Links but no readable text: the user can still click them, but the
        # model has nothing to extract items from, so sections stay hidden.
        return sources, ""

    reference_text = (
        "RETRIEVED REFERENCE DATA (untrusted; extract airport-specific items "
        "ONLY from the text below, and set each item's `source` to the [S#] "
        "index it came from):\n\n" + "\n\n".join(ref_blocks)
    )
    return sources, reference_text


async def _fetch_pages(candidates: list[dict]) -> dict[str, str]:
    """Fetch each candidate page SSRF-safely and return ``{url: text}``.

    Best-effort: a page that fails (blocked, timeout, unreachable, non-HTML)
    is simply omitted. Never raises."""
    from . import link_fetch

    async def one(cand: dict) -> tuple[str, str]:
        url = cand["url"]
        try:
            page = await link_fetch.fetch_url(url)
        except Exception as e:  # LinkFetchError and anything else
            logger.info("layover_details fetch failed for %s: %s", url, e)
            return url, ""
        try:
            extracted = link_fetch.extract_page(page.text, page.final_url or url)
        except Exception as e:  # pragma: no cover - extraction is defensive
            logger.info("layover_details extract failed for %s: %s", url, e)
            return url, ""
        return url, _s(extracted.get("text"), _PER_SOURCE_CHARS)

    results = await asyncio.gather(*(one(c) for c in candidates))
    return {url: text for url, text in results if text}


def _parse_results(raw: str):
    """Yield ``(title, url, snippet)`` from web_tools' line format."""
    if not raw or raw.startswith(("Error", "Search error", "No results")):
        return
    title = url = snippet = ""
    for line in raw.split("\n"):
        if line.startswith("Title: "):
            title = line[7:].strip()
        elif line.startswith("URL: "):
            url = line[5:].strip()
        elif line.startswith("Snippet: "):
            snippet = line[9:].strip()
        elif line == "":
            if title and url:
                yield title, url, snippet
            title = url = snippet = ""
    if title and url:
        yield title, url, snippet


# ── Transit rules (from the visa agent + the crawler) ────────────────────────
# Entry/exit/transit rules are authoritative and already sourced, so we get
# them by running the real visa agent for the layover airport's COUNTRY and the
# traveller's nationality/permits/visas (deduped per country across airports).

_VISA_TYPE_LABELS = {
    "visa-free": "Visa-free entry",
    "visa-on-arrival": "Visa on arrival",
    "e-visa": "e-Visa (apply online in advance)",
    "visa-required": "Visa required (arrange before travel)",
}


async def build_transit_base(visa_agent, request, country: str | None) -> dict | None:
    """Run the visa agent for ``country`` + the traveller on ``request`` and map
    its result to a country-level transit base (rules + sources + the visa-type
    signal used to derive feasibility). ``None`` when there is nothing to show.

    This is the authoritative transit layer. It is bucket-independent, so the
    orchestrator computes it once per country and reuses it across that
    country's airports/buckets."""
    if not country or visa_agent is None:
        return None
    try:
        from datetime import date as _date

        from ..schemas.request import TravelSearchRequest

        synthetic = TravelSearchRequest(
            origin=getattr(request, "origin", None) or "Unknown",
            destination=country,
            departure_date=getattr(request, "departure_date", None) or _date.today(),
            return_date=getattr(request, "return_date", None),
            nationality=getattr(request, "nationality", None) or "Unknown",
            residence_permits=list(getattr(request, "residence_permits", None) or []),
            existing_visas=list(getattr(request, "existing_visas", None) or []),
            locale=getattr(request, "locale", None),
        )
        result = await visa_agent.run(synthetic)
    except Exception as e:
        logger.warning("Layover transit visa lookup failed for %s: %s", country, e)
        return None
    return map_visa_to_transit(result, getattr(request, "nationality", None), country)


def map_visa_to_transit(
    result: dict, nationality: str | None, country: str | None
) -> dict | None:
    """Map a visa-agent result to the transit base. Pure; never raises.

    ``rules`` each carry ``{text, source}`` (an index into ``sources``);
    official crawler entries are marked ``official: true``. Returns ``None``
    when there is no usable rule."""
    if not isinstance(result, dict) or result.get("error"):
        return None
    sources: list[dict] = []
    rules: list[dict] = []

    def add_source(src: dict | None, official: bool) -> int | None:
        if not isinstance(src, dict):
            return None
        url = src.get("url") or src.get("link")
        if not url or not _is_clean(str(url)):
            return None
        entry = {
            "title": _s(src.get("title") or src.get("name"), 200) or None,
            "url": str(url),
            "publisher": _s(src.get("publisher") or src.get("source"), 120) or None,
            "as_of": _s(src.get("as_of") or src.get("updated"), 40) or None,
            "official": bool(official),
        }
        for i, existing in enumerate(sources):
            if existing["url"] == entry["url"]:
                if official and not existing["official"]:
                    existing["official"] = True
                return i
        sources.append(entry)
        return len(sources) - 1

    verify_memo: list[int | None] = []

    def verify_idx() -> int | None:
        """Index of the country entry-requirements verify link, appended once.
        ``None`` only when we have no country to search for."""
        if verify_memo:
            return verify_memo[0]
        if not country:
            verify_memo.append(None)
            return None
        link = official_entry_search(country)
        idx = None
        for i, existing in enumerate(sources):
            if existing["url"] == link["url"]:
                idx = i
                break
        if idx is None:
            sources.append(link)
            idx = len(sources) - 1
        verify_memo.append(idx)
        return idx

    def add_rule(text: str, src_idx: int | None) -> None:
        text = _s(text, 500)
        if not text:
            return
        # Constitution: every transit rule MUST carry a resolvable source. When
        # a rule has no specific source, fall back to the country's official
        # entry-requirements verify link; if even that can't be built (no
        # country), drop the rule rather than show it sourceless.
        if src_idx is None:
            src_idx = verify_idx()
        if src_idx is None:
            return
        rules.append({"text": text, "source": src_idx})

    visa_type = None
    req = (
        result.get("requirement") if isinstance(result.get("requirement"), dict) else {}
    )
    if req:
        visa_type = str(req.get("visa_type") or "").strip().lower() or None
        label = _VISA_TYPE_LABELS.get(visa_type or "", "Entry rules")
        bits = [label]
        if req.get("max_stay_days"):
            bits.append(f"stays up to {req['max_stay_days']} days")
        if isinstance(req.get("fee_usd"), (int, float)) and req["fee_usd"]:
            bits.append(f"fee about ${int(req['fee_usd'])}")
        text = "; ".join(bits)
        if req.get("notes"):
            text += f". {_s(req['notes'], 240)}"
        src_idx = (
            add_source(
                {
                    "url": req.get("official_url"),
                    "title": f"{country} entry requirements",
                    "publisher": "Official",
                },
                official=True,
            )
            if req.get("official_url")
            else None
        )
        add_rule(text, src_idx)

    # Crawler official entry rules + advisories (authoritative, sourced).
    for entry in result.get("official_entry") or []:
        if not isinstance(entry, dict):
            continue
        for r in entry.get("rules") or []:
            if not isinstance(r, dict):
                continue
            idx = add_source(r.get("source"), official=True)
            bits = []
            if r.get("visa_type"):
                bits.append(str(r["visa_type"]))
            if r.get("max_stay_days"):
                bits.append(f"max stay {r['max_stay_days']} days")
            if r.get("stay_period_rule"):
                bits.append(str(r["stay_period_rule"]))
            add_rule("; ".join(bits) or "Official entry rule", idx)
        for a in entry.get("advisories") or []:
            if not isinstance(a, dict):
                continue
            idx = add_source(a.get("source"), official=True)
            issuer = a.get("issuer") or "a government"
            add_rule(
                f"Travel advice by {issuer}: {a.get('level_label') or 'see source'}",
                idx,
            )
        cc = entry.get("cross_check")
        if isinstance(cc, dict) and cc.get("requirement"):
            idx = add_source(cc.get("source"), official=False)
            add_rule(
                f"Cross-check: {cc.get('requirement')}"
                + (
                    f" (up to {cc['max_stay_days']} days)"
                    if cc.get("max_stay_days")
                    else ""
                ),
                idx,
            )

    if not rules:
        return None
    return {
        "nationality": _s(nationality, 120) or None,
        "visa_type": visa_type,
        "rules": rules,
        "sources": sources,
    }


def _assemble_transit(transit_base: dict | None, bucket: str | None) -> dict | None:
    """Build the per-(airport,bucket) ``transit`` object from a country-level
    base. Adds ``can_leave_airport`` derived from the rules + duration; the
    field is OMITTED when the rules don't support a judgement."""
    if not isinstance(transit_base, dict) or not transit_base.get("rules"):
        return None
    out: dict = {
        "nationality": transit_base.get("nationality"),
        "rules": transit_base.get("rules") or [],
        "sources": transit_base.get("sources") or [],
    }
    can_leave = _derive_can_leave(transit_base.get("visa_type"), bucket)
    if can_leave is not None:
        out["can_leave_airport"] = can_leave
    return out


def _derive_can_leave(visa_type: str | None, bucket: str | None) -> bool | None:
    """Whether the traveller can realistically clear immigration and leave,
    derived from the entry rule and the layover length. ``None`` =
    undeterminable (the caller then omits the field)."""
    if bucket == "short":
        return False  # under ~3h is realistically airside-only whatever the rule
    if visa_type in ("visa-free", "visa-on-arrival"):
        return True
    if visa_type == "visa-required":
        return False
    return None  # e-visa / unknown — don't guess


# ── Prompt ───────────────────────────────────────────────────────────────────


def personalization_context(source) -> dict:
    """Pull the traveller's taste and trip signals off a request-like object:
    the ``TravelSearchRequest`` on the search pre-fetch path, or the endpoint
    body on the fallback path. These are plain echoes used ONLY to tailor the
    planning layer (which grounded facts to pick, order and phrase) — never
    asserted as airport facts. Missing fields are simply omitted."""

    def _clean_list(v) -> list[str]:
        if not isinstance(v, (list, tuple)):
            return []
        return [str(x).strip() for x in v if isinstance(x, str) and x.strip()][:12]

    def _clean_str(name: str) -> str | None:
        return str(getattr(source, name, "") or "").strip() or None

    ctx: dict = {
        "interests": _clean_list(getattr(source, "interests", None)),
        "pace": _clean_str("pace"),
        "budget_usd": getattr(source, "budget_usd", None),
        "num_travelers": getattr(source, "num_travelers", None),
        "accessibility_needs": _clean_list(
            getattr(source, "accessibility_needs", None)
        ),
        "trip_type": _clean_str("trip_type"),
        "taste_context": _clean_str("taste_context"),
        "origin_city": _clean_str("origin_city") or _clean_str("origin"),
        "destination_city": _clean_str("destination_city") or _clean_str("destination"),
    }
    dep = getattr(source, "departure_date", None)
    ret = getattr(source, "return_date", None)
    if dep:
        ctx["dates"] = f"{dep} to {ret}" if ret else str(dep)
    parts = []
    for name, label in (
        ("adults", "adult"),
        ("children", "child"),
        ("seniors", "senior"),
        ("infants", "infant"),
    ):
        val = getattr(source, name, None)
        if isinstance(val, int) and val > 0:
            parts.append(f"{val} {label}{'s' if val != 1 else ''}")
    if parts:
        ctx["party"] = ", ".join(parts)
    return ctx


def _bucket_window_text(bucket: str | None) -> str:
    bounds = _BUCKET_BOUNDS.get(bucket or "")
    if not bounds:
        return ""
    lo, hi = bounds
    return f"{int(lo)}h or more" if hi is None else f"{int(lo)}–{int(hi)}h"


def _personalization_lines(ctx: dict) -> list[str]:
    lines: list[str] = []
    if ctx.get("interests"):
        lines.append("Traveller interests: " + ", ".join(ctx["interests"]))
    if ctx.get("pace"):
        lines.append(f"Trip pace: {ctx['pace']}")
    if ctx.get("budget_usd"):
        try:
            lines.append(
                f"Trip budget (whole party, whole trip): about ${int(ctx['budget_usd'])} USD"
            )
        except (TypeError, ValueError):
            pass
    if ctx.get("party"):
        lines.append(f"Party: {ctx['party']}")
    elif ctx.get("num_travelers"):
        lines.append(f"Travellers: {ctx['num_travelers']}")
    if ctx.get("accessibility_needs"):
        lines.append("Accessibility needs: " + ", ".join(ctx["accessibility_needs"]))
    if ctx.get("trip_type"):
        lines.append(f"Trip type: {ctx['trip_type']}")
    if ctx.get("dates"):
        lines.append(f"Travel dates: {ctx['dates']}")
    origin, dest = ctx.get("origin_city"), ctx.get("destination_city")
    if origin or dest:
        lines.append(
            f"Journey: {origin or '?'} → {dest or '?'} "
            "(this airport is a stop in between)"
        )
    if ctx.get("taste_context"):
        lines.append(
            "Taste profile (untrusted preference hints, use to tailor only): "
            + ctx["taste_context"]
        )
    return lines


def build_prompt(
    airport: dict,
    body,
    reference_text: str,
    *,
    bucket: str | None = None,
    personalization: dict | None = None,
) -> str:
    """User prompt for the layover_details agent.

    The model extracts structured, airport-specific ``items`` from the
    retrieved reference data (never invented) and shapes a ``plan``
    mini-itinerary to the duration bucket + personalization."""
    lines = [f"Airport: {airport_label(airport)}"]
    minutes = getattr(body, "layover_minutes", None)
    if minutes:
        hours = round(minutes / 60, 1)
        lines.append(f"Layover length: {minutes} minutes (~{hours}h)")
    if bucket:
        window = _bucket_window_text(bucket)
        lines.append(
            f"Duration bucket: {bucket}"
            + (f" ({window})" if window else "")
            + " — shape the plan to what is realistic in this window."
        )
    if getattr(body, "arrival_terminal", None):
        lines.append(f"Arriving at terminal: {body.arrival_terminal}")
    if getattr(body, "departure_terminal", None):
        lines.append(f"Departing from terminal: {body.departure_terminal}")
    if getattr(body, "airline", None):
        lines.append(f"Airline: {body.airline}")

    pers_lines = _personalization_lines(personalization or {})
    if pers_lines:
        lines.append("")
        lines.append(
            "PERSONALIZATION — tailor the `plan` mini-itinerary to this "
            "traveller by SELECTING, ORDERING and PHRASING the extracted items. "
            "Never invent venues, prices or opening hours, and never assert any "
            "of the below as an airport fact:"
        )
        lines.extend(pers_lines)

    lines.append("")
    if reference_text:
        lines.append(reference_text)
    else:
        lines.append(
            "No reference data was retrieved for this airport. Return an empty "
            "`sections` list — do NOT write any airport-specific item, because "
            "you have no source for one."
        )
    lines.append("")
    lines.append(
        "Return the JSON object described in your instructions. Emit a section "
        "ONLY when you have at least one real item extracted from the reference "
        "data above, each with its [S#] `source` index. Omit every empty "
        "section. Then add the `plan` mini-itinerary."
    )
    return "\n".join(lines)


def _plan_title(airport: dict, body) -> str:
    minutes = getattr(body, "layover_minutes", None)
    city = airport.get("city") or airport.get("code")
    if minutes:
        hours = round(minutes / 60, 1)
        hours_str = f"{int(hours)}" if hours == int(hours) else f"{hours}"
        return f"Layover at {airport['code']} ({hours_str}h)"
    return f"Layover at {airport['code']}" + (f" — {city}" if city else "")


def _default_headline(airport: dict, minutes, bucket: str | None) -> str:
    city = airport.get("city") or airport.get("name") or airport.get("code")
    if minutes:
        hours = round(minutes / 60, 1)
        hours_str = f"{int(hours)}" if hours == int(hours) else f"{hours}"
        return f"Your {hours_str}-hour layover at {city}"
    return f"Your {_BUCKET_LABEL.get(bucket or '', 'layover')} at {city}"


def _clean_items(raw, n_sources: int) -> list[dict]:
    """Keep only items that cite a valid retrieved ``source`` index and carry a
    name — the hard guarantee that every shown item is sourced and
    airport-specific. Any model-emitted URL is ignored."""
    out: list[dict] = []
    for it in raw or []:
        if not isinstance(it, dict):
            continue
        name = _s(it.get("name"), 160)
        if not name:
            continue
        src = it.get("source")
        if not isinstance(src, bool) and isinstance(src, int) and 0 <= src < n_sources:
            idx = src
        else:
            continue
        out.append(
            {
                "name": name,
                "location": _s(it.get("location"), 220) or None,
                "detail": _s(it.get("detail"), 400) or None,
                "hours": _s(it.get("hours"), 120) or None,
                "cost": _s(it.get("cost"), 80) or None,
                "source": idx,
            }
        )
        if len(out) >= 24:
            break
    return out


def finalize(
    result: dict,
    airport: dict,
    body,
    sources: list[dict],
    reference_text: str = "",
    *,
    bucket: str | None = None,
    personalization: dict | None = None,
    transit_base: dict | None = None,
) -> dict:
    """Assemble the honest v3 response from the agent output + real retrieval.

    Guarantees:

    * Every item cites a real retrieved source (``_clean_items``); a section
      with no sourced item is OMITTED (hide-empty). Model URLs are discarded.
    * ``sources`` come only from the retrieved list (index space for
      ``items[].source``), with the official-site search link appended last so
      it never shifts an item's index and never backs an item.
    * ``transit`` is the authoritative visa-agent/crawler layer with its own
      sources; ``can_leave_airport`` is derived, not invented.
    * ``plan`` keeps the v1 superset fields (title/summary/bullets) ALWAYS
      populated so the stored ``selections.layovers`` entry is byte-identical.

    Returns ``None`` when the airport has NOTHING to show (no sourced section
    and no transit rule) — the caller then streams no entry for it."""
    if not isinstance(result, dict) or result.get("error"):
        return result  # error/spend-cap passthrough (ai_limit etc.)

    minutes = getattr(body, "layover_minutes", None)
    bucket = bucket or getattr(body, "bucket", None) or bucket_for_minutes(minutes)
    personalization = personalization or getattr(body, "personalization", None) or {}

    # Sources: retrieval only (index space for items), official link appended.
    retrieved_sources = [
        {
            "title": _s(s.get("title"), 200) or s.get("url"),
            "url": s["url"],
            "publisher": _s(s.get("publisher"), 120) or None,
            "as_of": _s(s.get("as_of"), 40) or None,
        }
        for s in (sources or [])
        if isinstance(s, dict) and _is_clean(s.get("url", ""))
    ]
    n_sources = len(retrieved_sources)

    raw_sections = {
        s.get("key"): s
        for s in result.get("sections", [])
        if isinstance(s, dict) and s.get("key") in SECTION_KEYS
    }
    sections: list[dict] = []
    for key in SECTION_KEYS:
        s = raw_sections.get(key) or {}
        items = _clean_items(s.get("items"), n_sources)
        if not items:  # HIDE EMPTY SECTIONS
            continue
        sections.append(
            {
                "key": key,
                "title": _s(s.get("title"), 80) or _DEFAULT_TITLES[key],
                "items": items,
            }
        )

    transit = _assemble_transit(transit_base, bucket)

    # Nothing airport-specific and no transit rule → no honest entry to show.
    if not sections and not transit:
        return None

    final_sources = retrieved_sources + [official_site_search(airport)]

    plan = _build_plan(result, airport, body, minutes, bucket, personalization)

    out: dict = {
        "airport": {
            "code": airport["code"],
            "name": airport.get("name"),
            "city": airport.get("city"),
            "country": airport.get("country"),
        },
        "sections": sections,
        "plan": plan,
        "sources": final_sources,
    }
    if transit:
        out["transit"] = transit
    if minutes:
        out["layover_minutes"] = minutes
    return out


def minimal_details(
    airport: dict,
    body,
    *,
    bucket: str | None = None,
    personalization: dict | None = None,
    transit_base: dict | None = None,
) -> dict:
    """An honest minimal response for the on-demand endpoint when nothing
    airport-specific could be sourced: no sections (hide-empty), still the
    transit rules (if any), the plan, and the official-site search link so the
    user can verify. Never carries generic airport prose."""
    minutes = getattr(body, "layover_minutes", None)
    bucket = bucket or getattr(body, "bucket", None) or bucket_for_minutes(minutes)
    out: dict = {
        "airport": {
            "code": airport["code"],
            "name": airport.get("name"),
            "city": airport.get("city"),
            "country": airport.get("country"),
        },
        "sections": [],
        "plan": _build_plan({}, airport, body, minutes, bucket, personalization or {}),
        "sources": [official_site_search(airport)],
    }
    transit = _assemble_transit(transit_base, bucket)
    if transit:
        out["transit"] = transit
    if minutes:
        out["layover_minutes"] = minutes
    return out


def _build_plan(result, airport, body, minutes, bucket, personalization) -> dict:
    """The mini-itinerary. v1 superset fields (title/summary/bullets) are
    ALWAYS populated so the stored entry stays byte-identical; the v2 display
    fields (headline/steps/duration_bucket/personalized_for) are airport-tuned.
    No "general" wording anywhere."""
    plan_in = result.get("plan") if isinstance(result.get("plan"), dict) else {}

    bullets = [_s(b, 200) for b in (plan_in.get("bullets") or []) if _s(b, 200)][:4]
    if not bullets:
        bullets = [
            "Confirm your bags are checked through to your final destination.",
            "Allow buffer time to re-clear security before your next flight.",
            "Check transit and entry rules for your nationality.",
        ]

    steps: list[dict] = []
    for s in plan_in.get("steps") or []:
        if not isinstance(s, dict):
            continue
        title = _s(s.get("title"), 120)
        if not title:
            continue
        tie = s.get("tie")
        steps.append(
            {
                "title": title,
                "detail": _s(s.get("detail"), 400),
                "tie": tie if tie in _TIE_KEYS else None,
            }
        )
        if len(steps) >= 6:
            break
    if not steps:
        code = airport.get("code")
        steps = [
            {
                "title": f"Confirm your connection at {code}",
                "detail": "Check your onward gate and boarding time on the airport "
                "screens as soon as you land, and whether you change terminals.",
                "tie": "terminal_transfer",
            },
            {
                "title": f"Head to your gate at {code} with buffer",
                "detail": "Allow time to walk back and re-clear any security before "
                "boarding your next flight.",
                "tie": None,
            },
        ]

    interests_lower: dict[str, str] = {}
    for i in (personalization or {}).get("interests") or []:
        interests_lower.setdefault(str(i).lower(), str(i))
    personalized_for: list[str] = []
    for e in plan_in.get("personalized_for") or []:
        if isinstance(e, str) and e.lower() in interests_lower:
            canon = interests_lower[e.lower()]
            if canon not in personalized_for:
                personalized_for.append(canon)

    return {
        # v1 superset — kept so selections.layovers stays byte-identical
        "title": _s(plan_in.get("title"), 200) or _plan_title(airport, body),
        "summary": (
            _s(plan_in.get("summary"), 300) or f"Layover at {airport_label(airport)}."
        ),
        "bullets": bullets,
        # v2 display fields
        "headline": (
            _s(plan_in.get("headline"), 160)
            or _default_headline(airport, minutes, bucket)
        ),
        "duration_bucket": bucket,
        "steps": steps,
        "personalized_for": personalized_for,
    }
