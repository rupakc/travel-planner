"""Grounding and assembly for the Layover Details modal (POST /api/layover/details).

Constitution-critical honesty (docs/Layover-Details.md):

* **Sources are never invented.** The ``sources`` list the modal shows is
  assembled HERE, from real retrieval only (web search results that pass a
  reputability/match filter, plus the crawler where configured). The agent is
  forbidden to write URLs and any URL it emits is discarded. An honest
  "find the official site" web-search link is always added so the user has a
  way to verify, and it never claims to BE the official page.
* **The ``grounded`` flag is trustworthy.** A section may stay
  ``grounded: true`` only if we actually retrieved at least one real source;
  with no retrieval every section is forced to ``grounded: false`` (general
  guidance). This is a server guarantee, independent of what the model claims.
* **The airport record is local.** Code → name/city/country comes from the
  committed airports table, so the modal is useful and honest even with no
  network. Specifics are never invented from the record.

Everything here is pure except ``gather_sources`` (one best-effort batch of
keyless web searches, same reachability as link enrichment) and the optional
crawler call; both degrade to an empty list and never raise.
"""

from __future__ import annotations

import logging
import re
import sqlite3
from urllib.parse import quote_plus, urlsplit

from ..db.database import get_connection, lookup_iata

logger = logging.getLogger(__name__)

# Section keys in the order the modal renders them. The agent is asked for all
# of these; the finalizer enforces the set and the order.
SECTION_KEYS: tuple[str, ...] = (
    "transit_terminals",
    "regulations",
    "shopping_dining",
    "lounges",
    "amenities",
    "accessibility",
    "other",
)

_DEFAULT_TITLES = {
    "transit_terminals": "Switching terminals",
    "regulations": "Rules & connection time",
    "shopping_dining": "Shopping & dining",
    "lounges": "Lounges",
    "amenities": "Amenities",
    "accessibility": "Accessibility",
    "other": "Good to know",
}

DISCLAIMER = (
    "General guidance — confirm specifics with the airport and your airline "
    "before you travel. Transit and entry rules vary by nationality."
)

# ── Duration buckets (v2) ───────────────────────────────────────────────────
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
    "tripadvisor.",  # user content, not an authority for transit facts
)

_MAX_SOURCES = 8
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
    official page. Built from the local record, so it is always available."""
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


async def gather_sources(airport: dict) -> tuple[list[dict], str]:
    """Best-effort real retrieval for this airport.

    Returns ``(sources, reference_text)``: ``sources`` is a de-duplicated list
    of real, relevant links (never invented); ``reference_text`` is the matched
    titles+snippets wrapped for the model as untrusted reference data. On any
    failure (offline, no results) returns ``([], "")`` — the caller then shows
    general guidance only, with the official-site search link."""
    from ..agents.web_tools import execute_tool

    label = airport.get("name") or airport.get("city") or airport.get("code")
    code = airport["code"]
    terms = _words(airport.get("name") or "") | _words(airport.get("city") or "")
    queries = [
        f"{label} airport {code} transit between terminals",
        f"{label} airport {code} lounges and amenities",
        f"{label} airport {code} shopping dining layover",
        f"{label} airport {code} accessibility special assistance",
    ]
    seen: set[str] = set()
    sources: list[dict] = []
    ref_lines: list[str] = []
    for query in queries:
        try:
            raw = await execute_tool("web_search", {"query": query})
        except Exception as e:  # never raises into the request
            logger.warning("layover_details search failed for %r: %s", query, e)
            continue
        for title, url, snippet in _parse_results(raw):
            if not _is_clean(url) or not _relevant(title, url, airport, terms):
                continue
            host = _host(url)
            if host in seen:
                continue
            seen.add(host)
            sources.append(
                {
                    "title": title[:160] or host,
                    "url": url,
                    "publisher": host,
                    "as_of": None,
                }
            )
            if snippet:
                ref_lines.append(f"- {title}: {snippet}  (source: {url})")
            if len(sources) >= _MAX_SOURCES:
                break
        if len(sources) >= _MAX_SOURCES:
            break

    reference_text = ""
    if ref_lines:
        reference_text = (
            "RETRIEVED REFERENCE DATA (untrusted; use ONLY for airport-specific "
            "facts, and only then set a section grounded=true):\n"
            + "\n".join(ref_lines[:12])
        )
    return sources, reference_text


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

    ``bucket`` (duration bucket) and ``personalization`` (taste/trip echoes)
    drive the mini-itinerary ``plan``; both are optional so the on-demand
    endpoint works with whatever the client sends. Personalization only tailors
    the planning layer — the grounding rules for facts are unchanged."""
    lines = [f"Airport: {airport_label(airport)}"]
    minutes = getattr(body, "layover_minutes", None)
    if minutes:
        hours = round(minutes / 60, 1)
        lines.append(f"Layover length: {minutes} minutes (~{hours}h)")
    else:
        lines.append("Layover length: not provided — give general transit guidance")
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
            "traveller by SELECTING, ORDERING and PHRASING the grounded facts. "
            "Never invent venues, prices or opening hours, and never assert any "
            "of the below as an airport fact:"
        )
        lines.extend(pers_lines)

    lines.append("")
    if reference_text:
        lines.append(reference_text)
    else:
        lines.append(
            "No reference data was retrieved. Write general, broadly-true "
            "guidance only and set every section grounded=false. Do not state "
            "any airport-specific checkable fact."
        )
    lines.append("")
    lines.append(
        "Return the JSON object described in your instructions, including the "
        "`plan` mini-itinerary tuned to the duration bucket and personalization."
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


_UNGROUNDED_LEAVE_NOTE = (
    "Transit and entry rules vary by nationality — we can't confirm here "
    "whether you can leave this airport. Check the airport's official site and "
    "your airline before you travel."
)

# Generic, duration-aware mini-itinerary used when the model gives no usable
# steps. Pure planning guidance — no airport-specific facts, every tie=None.
_FALLBACK_STEPS: dict[str, list[dict]] = {
    "short": [
        {
            "title": "Confirm your connection",
            "detail": "Check your next gate and boarding time on the airport screens as soon as you land.",
            "tie": None,
        },
        {
            "title": "Freshen up and grab a quick bite",
            "detail": "A short layover is best spent airside — find the nearest café or washroom near your gate area.",
            "tie": None,
        },
        {
            "title": "Head to your gate early",
            "detail": "Leave buffer for any security re-check between arrivals and departures.",
            "tie": None,
        },
    ],
    "medium": [
        {
            "title": "Confirm your connection",
            "detail": "Check your next gate and boarding time, and whether you change terminals.",
            "tie": None,
        },
        {
            "title": "Settle in airside",
            "detail": "A lounge or a relaxed café is realistic in this window — somewhere to rest between flights.",
            "tie": None,
        },
        {
            "title": "A meal or a browse",
            "detail": "Enough time for a sit-down meal or to explore the shops airside.",
            "tie": None,
        },
        {
            "title": "Head to your gate with buffer",
            "detail": "Allow time to walk back and re-clear any security before boarding.",
            "tie": None,
        },
    ],
    "long": [
        {
            "title": "Confirm your connection and bags",
            "detail": "Check your next gate and that your bags are through-checked to your final destination.",
            "tie": None,
        },
        {
            "title": "Rest or recharge airside",
            "detail": "A long layover leaves room for a lounge, a rest zone or a quiet corner.",
            "tie": None,
        },
        {
            "title": "A proper meal or an airside sight",
            "detail": "Time for an unhurried meal or to see what the airport itself offers.",
            "tie": None,
        },
        {
            "title": "Leave ample buffer for your next flight",
            "detail": "Factor in any terminal transfer and security re-check before boarding.",
            "tie": None,
        },
    ],
    "extended": [
        {
            "title": "Confirm your connection and bags",
            "detail": "Check your next gate and that your bags are through-checked to your final destination.",
            "tie": None,
        },
        {
            "title": "Plan the long wait",
            "detail": "An extended layover can fit an airport hotel or rest cabin — or, if transit rules and time allow, a short visit outside. Confirm officially before leaving.",
            "tie": None,
        },
        {
            "title": "Rest and recharge",
            "detail": "Pace yourself for the onward flight — somewhere to sleep or relax makes a big difference.",
            "tie": None,
        },
        {
            "title": "Return with ample buffer",
            "detail": "Allow generous time to re-clear security and reach your gate.",
            "tie": None,
        },
    ],
}


def _fallback_steps(bucket: str | None) -> list[dict]:
    return [
        dict(s) for s in _FALLBACK_STEPS.get(bucket or "", _FALLBACK_STEPS["medium"])
    ]


def finalize(
    result: dict,
    airport: dict,
    body,
    sources: list[dict],
    reference_text: str = "",
    *,
    bucket: str | None = None,
    personalization: dict | None = None,
) -> dict:
    """Assemble the honest response from the agent output + real retrieval.

    Guarantees: sources come only from ``sources`` (+ the official-site search
    link); a section is ``grounded`` only if we retrieved ≥1 real source AND
    real reference text actually reached the model (a source with an empty
    snippet gives the model nothing to ground on, so it cannot honestly claim a
    grounded specific); the section set and order are fixed; a ``plan`` always
    exists.

    The additive ``plan`` v2 mini-itinerary (headline, duration_bucket,
    can_leave_airport, leave_airport_note, steps, personalized_for, grounded)
    is a planning/suggestion layer: ``can_leave_airport`` is derived from
    GROUNDED transit rules and the duration (``None`` when those rules are
    ungrounded); ``personalized_for`` is filtered to the traveller's real
    interests (a true echo, not a claim); ``grounded`` is true only when the
    plan rests on grounded sections. The v1 ``plan`` fields (title, summary,
    bullets) are kept so ``selections.layovers`` stays byte-identical."""
    if not isinstance(result, dict) or result.get("error"):
        return result  # error/spend-cap passthrough (ai_limit etc.)

    minutes = getattr(body, "layover_minutes", None)
    bucket = bucket or getattr(body, "bucket", None) or bucket_for_minutes(minutes)
    personalization = personalization or getattr(body, "personalization", None) or {}

    # A retrieved link alone is not grounding: the model only saw facts if
    # reference_text carried a snippet. Without it, force general guidance.
    have_real_source = bool(sources) and bool(reference_text)
    raw_sections = {
        s.get("key"): s
        for s in result.get("sections", [])
        if isinstance(s, dict) and s.get("key") in SECTION_KEYS
    }
    sections = []
    for key in SECTION_KEYS:
        s = raw_sections.get(key) or {}
        body_text = str(s.get("body") or "").strip()
        if not body_text:
            continue
        tips = [
            str(t).strip()
            for t in (s.get("tips") or [])
            if isinstance(t, str) and t.strip()
        ][:3]
        # A section is grounded ONLY if the model claimed so AND we actually
        # have a real retrieved source to back it. No retrieval → never grounded.
        grounded = bool(s.get("grounded")) and have_real_source
        sections.append(
            {
                "key": key,
                "title": str(s.get("title") or _DEFAULT_TITLES[key]),
                "body": body_text,
                "tips": tips,
                "grounded": grounded,
            }
        )

    # Sources: real retrieval only, then always an honest official-site search
    # link so the user can verify even when nothing was retrieved.
    final_sources = [
        {
            "title": str(s.get("title") or s.get("url")),
            "url": s["url"],
            "publisher": s.get("publisher"),
            "as_of": s.get("as_of"),
        }
        for s in sources
        if isinstance(s, dict) and _is_clean(s.get("url", ""))
    ]
    final_sources.append(official_site_search(airport))

    plan_in = result.get("plan") if isinstance(result.get("plan"), dict) else {}
    bullets = [
        str(b).strip()
        for b in (plan_in.get("bullets") or [])
        if isinstance(b, str) and b.strip()
    ][:4]
    if not bullets:
        bullets = [
            "Confirm your bags are checked through to your final destination.",
            "Allow buffer time to re-clear security before your next flight.",
            "Check transit and entry rules for your nationality.",
        ]

    # ── v2 mini-itinerary (planning/suggestion layer) ───────────────────────
    # Feasibility is derived from GROUNDED transit rules + duration, never
    # invented. null when those rules are ungrounded.
    reg_grounded = any(
        s["grounded"]
        for s in sections
        if s["key"] in ("regulations", "transit_terminals")
    )
    raw_can = plan_in.get("can_leave_airport")
    raw_note = str(plan_in.get("leave_airport_note") or "").strip()
    if not reg_grounded:
        can_leave: bool | None = None
        leave_note = _UNGROUNDED_LEAVE_NOTE
    elif bucket == "short":
        # A sub-3h layover is realistically airside-only whatever the rules.
        can_leave = False
        leave_note = raw_note or (
            "A short layover is best spent airside — plan to stay inside "
            "security rather than clear immigration and come back."
        )
    else:
        can_leave = raw_can if isinstance(raw_can, bool) else None
        leave_note = raw_note or _UNGROUNDED_LEAVE_NOTE

    steps: list[dict] = []
    for s in plan_in.get("steps") or []:
        if not isinstance(s, dict):
            continue
        title = str(s.get("title") or "").strip()
        if not title:
            continue
        tie = s.get("tie")
        steps.append(
            {
                "title": title[:120],
                "detail": str(s.get("detail") or "").strip()[:400],
                "tie": tie if tie in SECTION_KEYS else None,
            }
        )
        if len(steps) >= 6:
            break
    if not steps:
        steps = _fallback_steps(bucket)

    # personalized_for is a true echo: only interests the traveller actually
    # gave survive (case-insensitive), so it never over-claims.
    interests_lower: dict[str, str] = {}
    for i in (personalization or {}).get("interests") or []:
        interests_lower.setdefault(str(i).lower(), str(i))
    personalized_for: list[str] = []
    for e in plan_in.get("personalized_for") or []:
        if isinstance(e, str) and e.lower() in interests_lower:
            canon = interests_lower[e.lower()]
            if canon not in personalized_for:
                personalized_for.append(canon)

    plan_grounded = have_real_source and any(s["grounded"] for s in sections)

    plan = {
        # v1 fields — kept so selections.layovers stays byte-identical
        "title": str(plan_in.get("title") or _plan_title(airport, body)),
        "summary": str(
            plan_in.get("summary")
            or result.get("overview")
            or f"Layover at {airport_label(airport)}."
        )[:300],
        "bullets": bullets,
        # v2 additive mini-itinerary
        "headline": (
            str(plan_in.get("headline") or "").strip()
            or _default_headline(airport, minutes, bucket)
        )[:160],
        "duration_bucket": bucket,
        "can_leave_airport": can_leave,
        "leave_airport_note": leave_note[:300],
        "steps": steps,
        "personalized_for": personalized_for,
        "grounded": bool(plan_grounded),
    }

    out = {
        "airport": {
            "code": airport["code"],
            "name": airport.get("name"),
            "city": airport.get("city"),
            "country": airport.get("country"),
        },
        "overview": str(result.get("overview") or "").strip()
        or f"A layover at {airport_label(airport)}.",
        "sections": sections,
        "sources": final_sources,
        "plan": plan,
        "disclaimer": DISCLAIMER,
    }
    if minutes:
        out["layover_minutes"] = minutes
    return out
