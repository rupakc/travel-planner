"""Independent verification of the Emergency card and the Visa section
(CONTRACTS C3, #13).

Entry points (async, never raise, never mutate their input)::

    verify_emergency(data, request, *, search=None, budget_s=15.0) -> dict
    verify_visa(data, request, *, search=None, budget_s=15.0) -> dict

Both return a NEW dict with the section ``verification`` recomputed
(``services/verification.py``, ``pending`` cleared). An error / non-dict
``data`` comes back unchanged.

Emergency card: every number entry (the flat card, or each ``cities[]``
entry) gains ``verified_by`` — keyed by number name, each value the LIST
of independent checks for that number (``emergency_numbers`` values stay
plain strings)::

    {"police" | "ambulance" | "fire" | "general" | "tourist_police"
     | "embassy": [{"label": str, "status": "pass"|"fail"|"info",
                    "detail": str, "url": str|None}]}

The number's status is derived from its list by
``verification.evidence_status``. ``embassy`` is the embassy phone
(``embassy.phone``). Checks also carry ``id``, and ``as_of`` / ``sites`` when
known.

Visa: ``visa_type_verification`` = ``{"status", "passed", "total",
"verifiers": [{"id", "label", "status", "detail", "url"}], "visa_type"}``.

A value is ``verified`` by the authority's own dated record (then also
``authority: official``), or by two different websites. Any ``fail`` without
such a record is a ``conflict``. Our reference table alone is ``partial`` with
``basis: reference``: it can warn, never verify. Sources:

* ``official_source`` — crawler facts already on the data
  (``emergency_numbers_source``, crawler ``embassy.source``,
  ``official_entry`` rules). Official data wins: when it confirms a value, a
  disagreeing reference-table row is reported as ``info`` (the table may lag).
* ``reference`` — our curated tables (``static_results``).
* ``web_search`` — one search-engine query per place (DuckDuckGo, then Serper;
  ``item_verification.default_search``). Only results on official hosts
  (government, embassy, tourism board; for visas also IATA Travel Centre)
  count: a number passes when it appears next to its service word in such a
  result. A different number there is a ``fail`` only when it is also what
  our reference table says (two sources against the value); otherwise it is
  ``info``. Visa type passes when the result states the same visa family
  and names the nationality or the destination.

No LLM step: confirming that a number or a visa family appears on an official
page is a string match; a model would add hallucination risk, not evidence.
Search results are cached in memory for 24 h per query.
"""

from __future__ import annotations

import asyncio
import copy
import logging
import re
from collections.abc import Awaitable, Callable

from cachetools import TTLCache

from ..agents.static_results import get_static_emergency_numbers, get_static_visa
from .item_verification import default_search, host_of, is_official, site_of
from .name_match import words
from .verification import attach_verification, evidence_status

logger = logging.getLogger(__name__)

DEFAULT_BUDGET_S = 15.0
NUMBER_FIELDS = ("police", "ambulance", "fire", "general", "tourist_police")
CORE_FIELDS = ("police", "ambulance", "fire", "general")

_LABELS = {
    "official_source": "Official source",
    "reference": "Reference table",
    "web_search": "Official web page",
}
_FIELD_WORDS = {
    "police": r"police|polizei|polic[ií]a|carabinieri|politi",
    "ambulance": r"ambulance|medical|ambulancia|samu|rettungsdienst|rescue",
    "fire": r"fire|bomberos|pompiers|feuerwehr|vigili del fuoco",
    "general": r"emergenc|notruf|urgence",
    "tourist_police": r"tourist",
}
_VISA_OFFICIAL_EXTRA = ("iatatravelcentre.com", "traveldoc.aero")
_FAMILY_RE = {
    "visa free": r"visa[- ]?free|without (a )?visa|do(es)? not (need|require) a visa|"
    r"don'?t need a visa|no visa (is )?required|visa[- ]exempt|exempt(ed)? from (the )?visa|"
    r"visa waiver",
    "visa on arrival": r"visa[- ]on[- ]arrival|on[- ]arrival visa",
    "e visa": r"e-?visa|electronic visa|electronic travel authori[sz]ation|\beta\b|"
    r"\besta\b|\betias\b|k-eta",
    "visa required": r"visa (is )?required|must (obtain|apply for) a visa|need a visa|"
    r"require[sd]? a visa",
}

_search_cache: TTLCache = TTLCache(maxsize=1000, ttl=24 * 3600)

Search = Callable[[str], Awaitable[list[dict]]]


def clear_cache() -> None:
    _search_cache.clear()


def _v(
    vid: str,
    status: str,
    detail: str,
    url: str | None = None,
    *,
    as_of: str | None = None,
    sites: list[str] | None = None,
) -> dict:
    out = {
        "id": vid,
        "label": _LABELS[vid],
        "status": status,
        "detail": detail,
        "url": url if isinstance(url, str) and url.startswith("http") else None,
    }
    if as_of is not None:
        out["as_of"] = as_of
    if sites is not None:
        out["sites"] = sites
    return out


def _record(src: dict, detail: str) -> dict:
    """A pass from an authority's own record. Only a dated one is official; an
    undated one is one outside website."""
    as_of, url = src.get("as_of"), src.get("url")
    if isinstance(as_of, str) and as_of:
        return _v("official_source", "pass", detail, url, as_of=as_of)
    host = host_of(url)
    site = site_of(host) if host else str(src.get("source_id") or "official source")
    return _v("web_search", "pass", detail, url, sites=[site])


def _web_pass(hits: list[dict], what: str = "") -> dict:
    """One pass naming every distinct website that agrees (at most three)."""
    by_site: dict[str, dict] = {}
    for h in hits:
        by_site.setdefault(site_of(host_of(h.get("url"))), h)
    sites = list(by_site)[:3]
    hosts = " and ".join(host_of(by_site[s].get("url")) for s in sites)
    detail = f"{hosts} {'state' if len(sites) > 1 else 'states'}: {what}"
    return _v(
        "web_search",
        "pass",
        detail if what else f"Listed on {hosts}",
        by_site[sites[0]].get("url"),
        sites=sites,
    )


def _obj(verifiers: list[dict]) -> dict:
    return {
        **evidence_status(verifiers),
        "passed": sum(1 for v in verifiers if v["status"] == "pass"),
        "total": len(verifiers),
        "verifiers": verifiers,
    }


def _as_checks(obj: dict) -> list[dict]:
    """The client shape of one number's evidence: a list of checks."""
    keys = ("id", "label", "status", "detail", "url", "as_of", "sites")
    return [{k: v[k] for k in keys if k in v} for v in obj["verifiers"]]


def _digits(value) -> str:
    return re.sub(r"\D", "", str(value)) if value is not None else ""


def _alternatives(value) -> set[str]:
    """'112 or 911' → {'112', '911', '112911'}; '1-1-9' → {'119'}."""
    out = {_digits(value)}
    out |= set(re.findall(r"\d+", str(value or "")))
    return {d for d in out if d}


async def _cached_search(search: Search, query: str) -> list[dict] | None:
    if query in _search_cache:
        return _search_cache[query]
    try:
        hits = await search(query)
    except Exception as exc:
        logger.info("emergency_verification search failed for %r: %s", query, exc)
        return None
    hits = [h for h in hits or [] if isinstance(h, dict)]
    _search_cache[query] = hits
    return hits


def _official_hits(hits: list[dict] | None, extra: tuple[str, ...] = ()) -> list[dict]:
    out = []
    for h in hits or []:
        host = host_of(h.get("url"))
        if is_official(host) or any(host == e or host.endswith("." + e) for e in extra):
            out.append(h)
    return out


def _raw(hit: dict) -> str:
    return f"{hit.get('title') or ''} {hit.get('snippet') or ''}"


# ── Emergency numbers ─────────────────────────────────────────────────────


def _number_near_word(raw: str, number: str, field: str) -> bool:
    pattern = _FIELD_WORDS[field]
    for m in re.finditer(rf"(?<!\d){re.escape(number)}(?!\d)", raw):
        window = raw[max(0, m.start() - 60) : m.end() + 60]
        if re.search(pattern, window, re.I):
            return True
    return False


def _numbers_for_word(raw: str, field: str) -> set[str]:
    """Numbers written right after or right before the service word
    ("police: 110", "dial 110 for police")."""
    word = _FIELD_WORDS[field]
    found = set()
    for pattern in (
        rf"(?:{word})[^0-9]{{0,20}}(?<!\d)(\d{{2,4}})(?!\d)",
        rf"(?<!\d)(\d{{2,4}})(?!\d)[^0-9.;]{{0,15}}(?:{word})",
    ):
        found |= {m.group(1) for m in re.finditer(pattern, raw, re.I)}
    return found


def _web_number_check(value, field: str, official: list[dict], ref_value) -> dict:
    ours = _alternatives(value)
    agree = [
        h for h in official if any(_number_near_word(_raw(h), n, field) for n in ours)
    ]
    if agree:
        return _web_pass(agree)
    ref = _digits(ref_value)
    for hit in official:
        raw = _raw(hit)
        if any(re.search(rf"(?<!\d){re.escape(n)}(?!\d)", raw) for n in ours):
            continue
        others = _numbers_for_word(raw, field) - ours
        if others:
            host = host_of(hit.get("url"))
            if ref and ref in others:
                return _v(
                    "web_search",
                    "fail",
                    f"{host} lists {ref}, as does our reference table",
                    hit.get("url"),
                )
            return _v(
                "web_search",
                "info",
                f"{host} mentions {', '.join(sorted(others))}; not conclusive",
                hit.get("url"),
            )
    if official:
        return _v(
            "web_search", "info", "Official pages found did not state this number"
        )
    return _v("web_search", "info", "No official page found for this number")


def _number_verifiers(
    entry: dict, field: str, value, ref: dict | None, official: list[dict] | None
) -> dict:
    out: list[dict] = []
    src = entry.get("emergency_numbers_source")
    # Crawler numbers overwrite the model's per service (crawler_facts), which
    # lists the ones it supplied: the others are still the model's own
    has_official = isinstance(src, dict) and field in (src.get("fields") or [])
    if has_official:
        name = src.get("name") or src.get("source_id") or "official source"
        out.append(_record(src, f"From {name}"))
    ref_value = (ref or {}).get(field)
    if ref_value is not None and _digits(ref_value):
        if _digits(ref_value) in _alternatives(value):
            out.append(_v("reference", "pass", "Matches our reference table"))
        elif has_official:
            out.append(
                _v(
                    "reference",
                    "info",
                    f"Our reference table says {ref_value}; the official source wins",
                )
            )
        else:
            out.append(_v("reference", "fail", f"Our reference table says {ref_value}"))
    if official is not None:
        web = _web_number_check(value, field, official, ref_value)
        if web["status"] == "fail" and has_official:
            web = {**web, "status": "info"}
        out.append(web)
    else:
        out.append(_v("web_search", "info", "Web search was unavailable this time"))
    return _obj(out)


def _embassy_verifiers(embassy: dict, official: list[dict] | None) -> dict | None:
    phone = embassy.get("phone")
    digits = _digits(phone)
    if embassy.get("phone_unverified") or len(digits) < 6:
        return None
    out: list[dict] = []
    src = embassy.get("source")
    if isinstance(src, dict) and (src.get("name") or src.get("source_id")):
        out.append(_record(src, f"From {src.get('name') or src.get('source_id')}"))
    tail = digits[-8:]
    agree = [h for h in official or [] if tail in _digits(_raw(h))]
    if agree:
        out.append(_web_pass(agree))
    elif official is None:
        out.append(_v("web_search", "info", "Web search was unavailable this time"))
    else:
        out.append(
            _v("web_search", "info", "No official page found listing this phone number")
        )
    return _obj(out)


def _country(place: str) -> str:
    """The country a place names (local tables only), or ''."""
    try:
        from ..agents.static_results import _place_country

        return (_place_country(place) or "").title() if place else ""
    except Exception:
        return ""


def _entries(data: dict, request) -> list[tuple[str, dict]]:
    if isinstance(data.get("cities"), list):
        return [(c.get("city") or "", c) for c in data["cities"] if isinstance(c, dict)]
    return [(getattr(request, "destination", "") or "", data)]


async def _verify_entry(place: str, entry: dict, request, search: Search) -> None:
    numbers = entry.get("emergency_numbers")
    numbers = numbers if isinstance(numbers, dict) else {}
    fields = [f for f in NUMBER_FIELDS if _digits(numbers.get(f))]
    embassy = entry.get("embassy") if isinstance(entry.get("embassy"), dict) else None
    want_embassy = (
        embassy is not None
        and _digits(embassy.get("phone"))
        and not embassy.get("phone_unverified")
    )
    if not fields and not want_embassy:
        return
    nationality = getattr(request, "nationality", "") or ""
    where = _country(place) or place
    queries = []
    if fields:
        queries.append(
            f"{where} emergency phone numbers police ambulance fire official"
        )
    if want_embassy:
        queries.append(f"{nationality} embassy {where} phone number")
    results = await asyncio.gather(*(_cached_search(search, q) for q in queries))
    numbers_hits = results[0] if fields else None
    embassy_hits = results[-1] if want_embassy else None
    ref = get_static_emergency_numbers(place) if place else None
    verified_by: dict[str, list[dict]] = {}
    official = None if numbers_hits is None else _official_hits(numbers_hits)
    for f in fields:
        verified_by[f] = _as_checks(
            _number_verifiers(entry, f, numbers[f], ref, official)
        )
    if want_embassy:
        emb_official = None if embassy_hits is None else _official_hits(embassy_hits)
        ev = _embassy_verifiers(embassy, emb_official)
        if ev is not None:
            verified_by["embassy"] = _as_checks(ev)
    entry["verified_by"] = verified_by


def _finish(section: str, data: dict, request) -> dict:
    try:
        return attach_verification(section, data, request)
    except Exception:
        logger.exception("emergency_verification: section verification failed")
        return data


async def verify_emergency(
    data, request, *, search: Search | None = None, budget_s: float = DEFAULT_BUDGET_S
):
    """See the module docstring. Never raises; never mutates ``data``."""
    if not isinstance(data, dict) or data.get("error"):
        return data
    search = search or default_search
    try:
        out = copy.deepcopy(data)
        await asyncio.wait_for(
            asyncio.gather(
                *(
                    _verify_entry(place, entry, request, search)
                    for place, entry in _entries(out, request)
                )
            ),
            budget_s,
        )
    except Exception:
        logger.warning("verify_emergency failed", exc_info=True)
        out = data
    return _finish("emergency_card", out, request)


# ── Visa ──────────────────────────────────────────────────────────────────


def _family(value) -> str | None:
    from .crawler_facts import visa_family

    fam = visa_family(value)
    if fam:
        return fam
    norm = " ".join(re.split(r"[\s_\-]+", str(value or "").strip().lower())).strip()
    return {
        "visa free": "visa free",
        "visa required": "visa required",
        "e visa": "e visa",
    }.get(norm)


def _official_rule(data: dict) -> dict | None:
    entries = data.get("official_entry")
    if (
        not isinstance(entries, list)
        or len(entries) != 1
        or not isinstance(entries[0], dict)
    ):
        return None
    for rule in entries[0].get("rules") or []:
        if not isinstance(rule, dict):
            continue
        src = rule.get("source") if isinstance(rule.get("source"), dict) else {}
        if src.get("conflict") or not _family(rule.get("visa_type")):
            continue
        return rule
    return None


def _nationality_words(nationality: str) -> set[str]:
    """'American' → {'american', 'united', 'states'} (local nationalities
    table; generic words never count on their own)."""
    out = words(nationality)
    try:
        from ..db.database import search_nationalities

        for row in search_nationalities(nationality, 3):
            if str(row.get("nationality") or "").lower() == nationality.strip().lower():
                out |= words(str(row.get("country") or ""))
    except Exception:
        pass
    return out - {"the", "and", "republic", "islands", "kingdom", "people"}


def _web_visa_check(family: str, hits: list[dict] | None, request) -> dict:
    if hits is None:
        return _v("web_search", "info", "Web search was unavailable this time")
    official = _official_hits(hits, _VISA_OFFICIAL_EXTRA)
    names = _nationality_words(getattr(request, "nationality", "") or "")
    pattern = _FAMILY_RE.get(family)
    # The visa family and the traveller's nationality in ONE sentence: a page
    # listing several nationalities never confirms the wrong one
    agree = [
        h
        for h in official
        if pattern
        and any(
            re.search(pattern, sentence, re.I) and names & words(sentence)
            for sentence in re.split(r"(?<=[.!?;])\s+", _raw(h))
        )
    ]
    if agree:
        return _web_pass(agree, family)
    if official:
        return _v(
            "web_search",
            "info",
            "Official pages found did not clearly state this visa type",
        )
    return _v("web_search", "info", "No official page found")


async def verify_visa(
    data, request, *, search: Search | None = None, budget_s: float = DEFAULT_BUDGET_S
):
    """See the module docstring. Never raises; never mutates ``data``."""
    if not isinstance(data, dict) or data.get("error"):
        return data
    search = search or default_search
    try:
        out = copy.deepcopy(data)
        req = out.get("requirement") if isinstance(out.get("requirement"), dict) else {}
        ai_type = req.get("visa_type")
        family = _family(ai_type)
        if family:
            verifiers: list[dict] = []
            rule = _official_rule(out)
            official_ok = False
            if rule is not None:
                src = rule.get("source") or {}
                name = src.get("name") or src.get("source_id") or "official source"
                if _family(rule.get("visa_type")) == family:
                    official_ok = True
                    verifiers.append(_record(src, f"{name}: {rule.get('visa_type')}"))
                else:
                    verifiers.append(
                        _v(
                            "official_source",
                            "fail",
                            f"{name} says {rule.get('visa_type')}",
                            src.get("url"),
                        )
                    )
            table = get_static_visa(request)
            ref = (table or {}).get("requirement") or {}
            if ref.get("visa_type"):
                if _family(ref["visa_type"]) == family:
                    verifiers.append(
                        _v(
                            "reference",
                            "pass",
                            f"Reference table: {ref['visa_type']}",
                            ref.get("official_url"),
                        )
                    )
                elif official_ok:
                    verifiers.append(
                        _v(
                            "reference",
                            "info",
                            f"Reference table says {ref['visa_type']}; the official source wins",
                            ref.get("official_url"),
                        )
                    )
                else:
                    verifiers.append(
                        _v(
                            "reference",
                            "fail",
                            f"Reference table says {ref['visa_type']}",
                            ref.get("official_url"),
                        )
                    )
            dest = getattr(request, "destination", "") or ""
            query = (
                f"{getattr(request, 'nationality', '')} citizens visa requirements "
                f"{_country(dest) or dest} official"
            )
            hits = await asyncio.wait_for(_cached_search(search, query), budget_s)
            verifiers.append(_web_visa_check(family, hits, request))
            out["visa_type_verification"] = {**_obj(verifiers), "visa_type": ai_type}
    except Exception:
        logger.warning("verify_visa failed", exc_info=True)
        out = data
    return _finish("visa", out, request)
