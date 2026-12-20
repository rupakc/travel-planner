"""Curated, verifiable baggage-policy sources for the Packing List.

Constitution: we NEVER let the model invent or guess URLs. The packing agent
may *name* airlines and write general baggage guidance, but every link that
ships to the traveller is attached here, deterministically, from this curated
map of well-known carriers to their official website plus a couple of
authority-level sources. Only real, stable, official URLs live here.

Airline entries use the carrier's official homepage (unquestionably real and
stable) rather than a deep baggage-page path we are not certain of — the label
makes clear it is the carrier's baggage policy. The two authority sources
(IATA, TSA) are stable official pages.

`baggage_sources()` returns a list of ``{"label", "url", "kind"}`` objects where
``kind`` is ``"airline"`` or ``"authority"``. Matching is case-insensitive and
tolerant of common suffixes/aliases; it never produces a URL that is not in
this file.
"""

from __future__ import annotations

import re

# ---------------------------------------------------------------------------
# Curated airline → official website map.
#
# Each entry: canonical display name, official homepage URL (https, stable),
# and a list of aliases used for matching (normalised at build time). URLs are
# official airline homepages — real and stable; labelled as the baggage policy.
# ---------------------------------------------------------------------------

_RAW_AIRLINES: list[tuple[str, str, list[str]]] = [
    # ── US majors / LCCs ────────────────────────────────────────────────
    ("American Airlines", "https://www.aa.com", ["american airlines", "american"]),
    ("Delta Air Lines", "https://www.delta.com", ["delta air lines", "delta"]),
    ("United Airlines", "https://www.united.com", ["united airlines", "united"]),
    (
        "Southwest Airlines",
        "https://www.southwest.com",
        ["southwest airlines", "southwest"],
    ),
    ("JetBlue", "https://www.jetblue.com", ["jetblue airways", "jetblue"]),
    ("Alaska Airlines", "https://www.alaskaair.com", ["alaska airlines", "alaska"]),
    ("Spirit Airlines", "https://www.spirit.com", ["spirit airlines", "spirit"]),
    (
        "Frontier Airlines",
        "https://www.flyfrontier.com",
        ["frontier airlines", "frontier"],
    ),
    (
        "Hawaiian Airlines",
        "https://www.hawaiianairlines.com",
        ["hawaiian airlines", "hawaiian"],
    ),
    # ── Canada ──────────────────────────────────────────────────────────
    ("Air Canada", "https://www.aircanada.com", ["air canada"]),
    ("WestJet", "https://www.westjet.com", ["westjet"]),
    # ── Europe — full service ───────────────────────────────────────────
    (
        "British Airways",
        "https://www.britishairways.com",
        ["british airways"],
    ),
    ("Lufthansa", "https://www.lufthansa.com", ["lufthansa"]),
    ("Air France", "https://www.airfrance.com", ["air france"]),
    ("KLM", "https://www.klm.com", ["klm royal dutch airlines", "klm"]),
    ("Iberia", "https://www.iberia.com", ["iberia"]),
    ("SWISS", "https://www.swiss.com", ["swiss international air lines", "swiss"]),
    (
        "Austrian Airlines",
        "https://www.austrian.com",
        ["austrian airlines", "austrian"],
    ),
    (
        "Turkish Airlines",
        "https://www.turkishairlines.com",
        ["turkish airlines", "turkish"],
    ),
    ("Finnair", "https://www.finnair.com", ["finnair"]),
    (
        "Scandinavian Airlines (SAS)",
        "https://www.flysas.com",
        ["scandinavian airlines", "sas"],
    ),
    (
        "TAP Air Portugal",
        "https://www.flytap.com",
        ["tap air portugal", "tap portugal", "tap"],
    ),
    ("Aer Lingus", "https://www.aerlingus.com", ["aer lingus"]),
    ("ITA Airways", "https://www.ita-airways.com", ["ita airways", "ita"]),
    (
        "Virgin Atlantic",
        "https://www.virginatlantic.com",
        ["virgin atlantic"],
    ),
    # ── Europe — low cost ───────────────────────────────────────────────
    ("Ryanair", "https://www.ryanair.com", ["ryanair"]),
    ("easyJet", "https://www.easyjet.com", ["easyjet"]),
    ("Wizz Air", "https://www.wizzair.com", ["wizz air", "wizz"]),
    ("Vueling", "https://www.vueling.com", ["vueling"]),
    ("Norwegian", "https://www.norwegian.com", ["norwegian air shuttle", "norwegian"]),
    ("Eurowings", "https://www.eurowings.com", ["eurowings"]),
    # ── Middle East ─────────────────────────────────────────────────────
    ("Emirates", "https://www.emirates.com", ["emirates"]),
    ("Qatar Airways", "https://www.qatarairways.com", ["qatar airways", "qatar"]),
    ("Etihad Airways", "https://www.etihad.com", ["etihad airways", "etihad"]),
    # ── Asia-Pacific ────────────────────────────────────────────────────
    (
        "Singapore Airlines",
        "https://www.singaporeair.com",
        ["singapore airlines", "singapore"],
    ),
    ("Cathay Pacific", "https://www.cathaypacific.com", ["cathay pacific", "cathay"]),
    ("Japan Airlines (JAL)", "https://www.jal.com", ["japan airlines", "jal"]),
    (
        "All Nippon Airways (ANA)",
        "https://www.ana.co.jp",
        ["all nippon airways", "all nippon", "ana"],
    ),
    ("Korean Air", "https://www.koreanair.com", ["korean air"]),
    (
        "Thai Airways",
        "https://www.thaiairways.com",
        ["thai airways", "thai airways international"],
    ),
    ("EVA Air", "https://www.evaair.com", ["eva air", "eva"]),
    ("Air China", "https://www.airchina.com", ["air china"]),
    ("AirAsia", "https://www.airasia.com", ["airasia"]),
    ("IndiGo", "https://www.goindigo.in", ["indigo"]),
    ("Air India", "https://www.airindia.com", ["air india"]),
    ("Qantas", "https://www.qantas.com", ["qantas"]),
    ("Air New Zealand", "https://www.airnewzealand.com", ["air new zealand"]),
    # ── Latin America ───────────────────────────────────────────────────
    ("LATAM Airlines", "https://www.latamairlines.com", ["latam airlines", "latam"]),
    ("Avianca", "https://www.avianca.com", ["avianca"]),
    ("Aeroméxico", "https://www.aeromexico.com", ["aeromexico", "aeromxico"]),
    ("Copa Airlines", "https://www.copaair.com", ["copa airlines", "copa"]),
]

# ---------------------------------------------------------------------------
# Authority-level sources — always included so the section always has at least
# one verifiable link, even when no airline matches. Stable official pages.
# ---------------------------------------------------------------------------

_AUTHORITY_SOURCES: list[dict[str, str]] = [
    {
        "label": "IATA — passenger baggage information",
        "url": "https://www.iata.org/en/youandiata/travelers/baggage/",
        "kind": "authority",
    },
    {
        "label": "TSA — What can I bring? (US security screening)",
        "url": "https://www.tsa.gov/travel/security-screening/whatcanibring",
        "kind": "authority",
    },
]


def _norm(text: str) -> str:
    """Lower-case, replace non-alphanumerics with spaces, collapse whitespace."""
    return " ".join(re.sub(r"[^a-z0-9]+", " ", (text or "").lower()).split())


# Pre-compute a list of (entry, normalised-alias-tokens) for matching.
_MATCH_INDEX: list[tuple[dict[str, str], list[list[str]]]] = []
for _display, _url, _aliases in _RAW_AIRLINES:
    _entry = {"label": _display, "url": _url}
    _alias_tokens = [_norm(a).split() for a in _aliases if _norm(a)]
    _MATCH_INDEX.append((_entry, _alias_tokens))


def _contiguous_sublist(needle: list[str], haystack: list[str]) -> bool:
    """True if ``needle`` tokens appear as a contiguous run inside ``haystack``."""
    if not needle or len(needle) > len(haystack):
        return False
    for i in range(len(haystack) - len(needle) + 1):
        if haystack[i : i + len(needle)] == needle:
            return True
    return False


def match_airline(name: str) -> dict[str, str] | None:
    """Return the curated ``{"label", "url"}`` entry for an airline name, or None.

    Token-based (not raw substring), so short aliases like ``ana`` never match
    inside an unrelated word. Matches when the normalised name and an alias
    share a contiguous token run in either direction (so both "United" and
    "United Airlines Inc." match the "United Airlines" entry).
    """
    tokens = _norm(name).split()
    if not tokens:
        return None
    for entry, alias_token_lists in _MATCH_INDEX:
        for alias_tokens in alias_token_lists:
            if _contiguous_sublist(alias_tokens, tokens) or _contiguous_sublist(
                tokens, alias_tokens
            ):
                return entry
    return None


def baggage_sources(airline_names: list[str] | None) -> list[dict[str, str]]:
    """Build the verified ``baggage.sources`` list for the given airline names.

    Matched airlines come first (``kind: "airline"``), de-duplicated by URL in
    first-seen order, followed by the always-included authority sources
    (``kind: "authority"``). Every URL is curated in this module — never
    model-generated. The list is never empty: authority sources always close it.
    """
    sources: list[dict[str, str]] = []
    seen: set[str] = set()
    for name in airline_names or []:
        entry = match_airline(name)
        if entry and entry["url"] not in seen:
            sources.append(
                {
                    "label": f"{entry['label']} — baggage policy",
                    "url": entry["url"],
                    "kind": "airline",
                }
            )
            seen.add(entry["url"])
    for auth in _AUTHORITY_SOURCES:
        if auth["url"] not in seen:
            sources.append(dict(auth))
            seen.add(auth["url"])
    return sources


_URL_RE = re.compile(r"https?://\S+", re.IGNORECASE)
# Keys a model might emit inside `baggage` that could carry an unverified link.
_MODEL_LINK_KEYS = ("sources", "source", "url", "urls", "link", "links")


def _scrub_urls_from_text(text: str) -> str:
    """Remove any URL a model may have embedded in a free-text string."""
    cleaned = _URL_RE.sub("", text)
    cleaned = re.sub(r"\(\s*\)", "", cleaned)  # empty parens left behind
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned.strip(" -–—:;,·|")


def strip_model_urls(baggage: dict) -> None:
    """Drop every model-provided URL/source from a ``baggage`` dict, in place.

    Mirrors how other agents drop model URLs: the model may name airlines and
    write guidance text, but any link it emits is unverified and must not ship.
    Removes link-bearing keys and scrubs URLs out of the free-text fields so the
    only links left are the curated ones `baggage_sources()` attaches afterward.
    """
    if not isinstance(baggage, dict):
        return
    for key in _MODEL_LINK_KEYS:
        baggage.pop(key, None)
    for key in ("carry_on", "checked"):
        if isinstance(baggage.get(key), str):
            baggage[key] = _scrub_urls_from_text(baggage[key])
    notes = baggage.get("notes")
    if isinstance(notes, list):
        baggage["notes"] = [
            _scrub_urls_from_text(n) if isinstance(n, str) else n for n in notes
        ]


def attach_sources(baggage: dict, airline_names: list[str] | None) -> None:
    """Strip model links from ``baggage`` then attach the curated ``sources`` list.

    No-op when ``baggage`` is not a dict. Always leaves a non-empty ``sources``
    list (authority sources at minimum) so the section always has a verifiable
    link. Additive: older clients that ignore ``sources`` are unaffected.
    """
    if not isinstance(baggage, dict):
        return
    strip_model_urls(baggage)
    baggage["sources"] = baggage_sources(airline_names)
