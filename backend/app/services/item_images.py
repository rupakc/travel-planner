"""Real hero / preview images for Hotels, Activities, Places to see and What's On.

Contract C5 (batch 3). Public API for the integrator::

    async def attach_images(section: str, data: dict, request=None) -> dict

``section`` is one of ``IMAGE_SECTIONS`` (``hotels``, ``activities``,
``places_to_see``, ``events``); any other section, a section without a
``results`` list, or an error section is returned unchanged. ``request`` is the
``TravelSearchRequest`` (only ``destination`` / ``destinations`` are read, to
disambiguate names; ``None`` is fine). It returns a NEW dict (``results`` is a
new list of shallow item copies; the input is never mutated) in which an item
that has a real image gets::

    item["image"] = {
        "url": "https://…",                 # always https, never data:/http
        "source": "og" | "wikimedia" | "provider" | "serp" | "search",
        "alt": "<item name>",
        "attribution": str | None,          # e.g. "Jane Doe / Wikimedia Commons"
        "license": str | None,              # e.g. "CC BY-SA 4.0" (wikimedia)
        "page_url": str | None,             # page the image came from / licence page
        # only when they apply:
        "fallback_url": str,                # same photo elsewhere, if "url" fails
        "depicts": str,                     # not the item itself: what it shows
    }

The work comes in two passes, so nothing waits for the slow part:

* ``quick_images`` — the sources that name the item themselves: the data, the
  item's own page, Wikipedia and Wikimedia Commons (and earlier finds);
* ``complete_images`` — for every item still without an image: web image search,
  every candidate looked at by the model, the search widened by the model when
  the obvious query finds nothing, and in the end a photo of the area.

``attach_images`` runs both. They never raise, and stop at their time budget.
An item goes without an image only when no source could be reached.

The quick pass is held to a tight, settings-tunable SLA
(``item_images_quick_budget_s`` / ``item_images_quick_review_s``) so a hero shows
in a few seconds; everything slower moves to ``complete_images``, which runs
behind the shown section and re-streams it — so the budget never loses an image,
it only defers the slow ones.

One photo per trip: pass an :class:`ImageLedger` (one per search run, created by
the orchestrator and shared by every section) and the same picture is never
shown twice — not within a section and not across Hotels / Places to see /
Activities / What's on. The ledger dedups on two signals: the canonical URL
(fast, collapses Wikimedia thumb sizes) and, for any picture whose bytes were
loaded for the model review, a perceptual hash (``image_review.dhash``) — so the
SAME photograph served from a DIFFERENT URL or host (one stock shot on a blog, a
booking site and Commons at once) is caught too, which the URL alone cannot see.
Illustrative area photos (the most-repeated kind) prefer
a distinct scene and, when a place's distinct scenes run out, an item is left
without one rather than repeated. A remote place with no city scene falls back to
a Commons scene of its country, labelled as such. The ledger only *prevents*
repeats — it never invents or substitutes an image.

A photo that does not show the item itself says so: ``image["depicts"]`` names
what it does show ("Alfama, Lisbon"), the attribution starts with it (so clients
that don't know the field still label it), and clients mark it "Illustrative
photo". Hotels never get another hotel's photo, only one of the area.

No watermarks: stock libraries are refused by site or caption (``image_rules``),
Commons files by category, and every page or search photo is looked at before it
is used (``image_review``). When the model can't be asked, only a photo from the
listing's own site or a known travel platform whose caption names the item is
used; everything else falls through to the licensed photos.

Sources, in order:

1. ``provider`` / ``serp`` — an image already in the data: a C5 ``image`` dict
   set by our own code, or a SerpAPI thumbnail on a Google/SerpAPI image host.
   Agent (LLM) output must not carry image keys: call ``strip_model_images``
   right after an agent's ``execute``, so a model can never invent a photo.
2. ``og`` — the item's own page (hotel/activity ``booking_url``, place
   ``info_url``, event ``url``) fetched through the SSRF-safe
   ``link_fetch.fetch_url``; ``og:image`` / ``twitter:image`` / ``image_src``.
   Only when the page title names the item (or the link was already verified by
   title), never for search/landing pages, and only if the image loads.
3. ``wikimedia`` — the English Wikipedia page image of the article whose title
   names the item and whose text mentions the destination, or a Commons file
   whose title does; with licence and author (non-free or unlicensed files are
   rejected). For ``places_to_see`` this comes before ``og``.
4. ``search`` — web image search: DuckDuckGo (``ddgs``, keyless, with Bing behind
   it), then SerpAPI Google Images when a key is set. ``fallback_url`` is the
   search engine's own copy, for a site that refuses to show its picture
   elsewhere. For ``places_to_see`` also the Wikipedia REST ``page/summary``.
5. The area — licensed Commons photos of the destination, a different one per
   item while they last.

Rejected: non-https URLs, IP-literal / local hosts, credentials or odd ports,
svg/ico/gif/bmp, logo/icon/sprite/pixel/placeholder-like file names, declared
sizes under ``MIN_DIMENSION`` px, stock libraries, and any og image shared by two
different items of a section (a site-wide default, not a photo of the item).

Privacy: requests carry no user data (no cookies, no account, no query beyond
the item's public name and destination). Caching: finds are kept in memory and in
``image_cache`` (survives restarts); "nothing on the quick sources" for 24 h in
memory; transient failures are not cached.
"""

from __future__ import annotations

import asyncio
import ipaddress
import json
import logging
import random
import re
import unicodedata
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any
from urllib.parse import parse_qsl, quote, unquote, urljoin, urlsplit

import httpx
from bs4 import BeautifulSoup
from cachetools import TTLCache

from ..core import paid_usage
from ..core.config import settings
from . import image_cache, image_review, link_fetch, serp_flights
from .image_review import Candidate, Expansion, Photo, Unreachable, Unusable, Verdict
from .image_rules import is_stock_text, is_stock_url
from .name_match import distinctive_words, match_score, min_matches, words

logger = logging.getLogger(__name__)

IMAGE_SECTIONS = (
    "hotels",
    "activities",
    "places_to_see",
    "events",
    "shopping",
    "gastronomy",
)
SOURCES = ("og", "wikimedia", "provider", "serp", "search")

# Quick pass (the image the user sees first): kept within a tight SLA so a hero
# appears in a few seconds. Everything heavier (web search, the vision check for
# more items, the area last-resort, wider crawling) runs in the background
# ``complete_images`` pass, which re-streams the section when it finds more — so
# a lower quick budget never loses an image, it only defers the slow ones.
# Lookups then the subject check run back to back, so the two together are the
# quick-pass SLA: 3.5 + 1.5 ≈ 5 s worst case before the section streams. Both
# are settings-tunable without a deploy.
SECTION_BUDGET_S = float(
    getattr(settings, "item_images_quick_budget_s", 3.5)
)  # quick_images
OG_REVIEW_S = float(
    getattr(settings, "item_images_quick_review_s", 1.5)
)  # … and then looking at the pages' own images
COMPLETE_BUDGET_S = 50.0  # complete_images: runs behind the shown section
ROUTE_BUDGET_S = 25.0  # … when someone waits for the answer
AREA_RESERVE_S = 8.0  # of it, kept for the last resort
PAGE_TIMEOUT_S = 4.0
WIKI_TIMEOUT_S = 4.0
# ddgs asks a second engine when the first fails, 5 s each: a shorter limit
# would cut the second one off
SEARCH_TIMEOUT_S = 11.0
SEARCH_RETRIES = 1
DDG_MAX_FAILURES = 4  # in a row, then no more calls for DDG_PAUSE_S
DDG_PAUSE_S = 60.0
MAX_ITEMS = 40
PAGE_CONCURRENCY = 4
WIKI_CONCURRENCY = 3  # Wikimedia etiquette: keep parallel requests low
SEARCH_CONCURRENCY = 4  # process-wide: search engines throttle bursts
PHOTO_CONCURRENCY = 6  # process-wide: each holds a download in memory
CANDIDATES = 3  # pictures looked at per item and round
DDG_IMAGE_RESULTS = 25  # images asked for per query
MIN_DIMENSION = 200
MAX_URL_LEN = 2048
CACHE_TTL_S = 24 * 3600
STORE_EXACT_S = 30 * 24 * 3600  # a photo of the item itself
STORE_SIMILAR_S = 3 * 24 * 3600  # an illustrative one: look again soon
STORE_AREA_S = 14 * 24 * 3600
_HEAD_CHARS = 300_000  # og/twitter tags live in <head>: never parse 2 MB bodies

WIKI_API = "https://en.wikipedia.org/w/api.php"
COMMONS_API = "https://commons.wikimedia.org/w/api.php"
_WIKI_IMAGE_HOSTS = ("upload.wikimedia.org",)
_SERP_IMAGE_HOSTS = (
    "serpapi.com",
    "gstatic.com",
    "googleusercontent.com",
    "ggpht.com",
)

# A ``search`` image is only kept from the listing's own domain or one of these
# reputable hosts (encyclopedic sources + the booking/attraction platforms we
# already treat as item sources); anything else from a generic image search is
# dropped, so we never grab a random, unattributable picture.
_REPUTABLE_IMAGE_HOSTS = (
    "wikipedia.org",
    "wikimedia.org",
    "wikivoyage.org",
    "tripadvisor.com",
    "getyourguide.com",
    "viator.com",
    "booking.com",
    "expedia.com",
    "hotels.com",
    "agoda.com",
    "timeout.com",
    "lonelyplanet.com",
)
# Wikipedia REST ``page/summary`` fetches are restricted to these hosts.
_REST_ALLOWED_HOSTS = ("wikipedia.org", "wikimedia.org")

# Which item field holds the item's own page, per section (first non-empty wins)
_URL_FIELDS = {
    "hotels": ("booking_url", "url", "website"),
    "activities": ("booking_url", "url", "website"),
    "places_to_see": ("info_url", "url", "website"),
    "events": ("url", "booking_url", "website"),
    "shopping": ("info_url", "url", "website"),
    "gastronomy": ("info_url", "url", "website"),
}
_MODEL_IMAGE_KEYS = (
    "image",
    "image_url",
    "images",
    "thumbnail",
    "thumbnail_url",
    "serpapi_thumbnail",
    "photo",
    "photo_url",
)

# Test seams (conftest-style): an httpx transport for Wikipedia calls, the page
# fetcher used for og:image (``async (url) -> FetchedPage``), two raw web image
# searchers (``async (query) -> list[dict]`` of ``images_results``-shaped dicts;
# ``_ddg_image_search`` → DuckDuckGo, ``_image_search`` → SerpAPI) and the
# Wikipedia REST fetcher (``async (url) -> FetchedPage`` of JSON). Each defaults
# to ``None`` → the real implementation below. Tests stub them to stay offline.
_transport: httpx.AsyncBaseTransport | None = None
PageFetcher = Callable[[str], Awaitable[link_fetch.FetchedPage]]
_page_fetcher: PageFetcher | None = None
ImageSearcher = Callable[[str], Awaitable[list[dict]]]
_image_search: ImageSearcher | None = None
_ddg_image_search: ImageSearcher | None = None
_rest_fetcher: PageFetcher | None = None
# … and the pictures themselves and the model's part (image_review)
_photo_loader: Callable[[str], Awaitable[Photo]] | None = None
_load_check: Callable[[str], Awaitable[bool]] | None = None
_reviewer: Callable[[list[Candidate]], Awaitable[dict[int, Verdict]]] | None = None
_expander: Callable[[str, list[dict], str], Awaitable[dict[int, Expansion]]] | None = (
    None
)

_cache: TTLCache = TTLCache(maxsize=4096, ttl=CACHE_TTL_S)
_NONE = object()  # cached "looked, found nothing"


def _dedup_key(url: str) -> str:
    """A key that catches the SAME picture served under slightly different URLs:
    a Wikimedia file is keyed by its file name regardless of the thumb width, so
    a 960px and a 640px copy of the same photo collide; everything else by its
    URL without the query string. Used by :class:`ImageLedger` so one photo is
    shown once across the whole trip."""
    if not url:
        return ""
    u = _https(str(url))
    host = (urlsplit(u).hostname or "").lower()
    if host.endswith("wikimedia.org") or host.endswith("wikipedia.org"):
        # .../commons/thumb/a/ab/File.jpg/960px-File.jpg  and the original
        # .../commons/a/ab/File.jpg  are the same file: key by the file name.
        m = re.search(r"/([^/]+\.(?:jpe?g|png|gif|webp|svg))", unquote(u), re.I)
        last = unquote(u).rsplit("/", 1)[-1]
        name = re.sub(r"^\d+px-", "", last)
        if m and name:
            return f"wm:{name.casefold()}"
    split = urlsplit(u)
    return f"{split.hostname or ''}{split.path}".casefold()


# A perceptual (difference) hash this many bits apart, or fewer, is treated as
# the SAME photograph. dHash is robust to re-encoding and resizing (a few bits at
# most), so a small threshold catches "same picture, different URL/host/size"
# without merging genuinely different photos (which differ by far more). Kept
# deliberately low so a distinct photo is never dropped as a false duplicate.
HASH_DISTANCE = 5


def _hamming(a: int, b: int) -> int:
    return (a ^ b).bit_count()


class ImageLedger:
    """Remembers every photo already shown anywhere in one search run, so the
    SAME illustrative or area photo is never reused within a section or across
    sections (Hotels / Places to see / Activities / What's on). A run creates one
    ledger and passes it to every image pass; ``claim`` is atomic so the parallel
    sections never both take the same picture. Honest by construction: it only
    *prevents* repeats — it never invents or substitutes an image.

    Two layers catch a repeat: the URL ``_dedup_key`` (fast, exact, and collapses
    Wikimedia thumb sizes), and — when the picture's bytes were loaded for the
    model review — a perceptual ``phash``, which catches the SAME photograph
    served from a DIFFERENT URL or host (a blog, a booking site and Commons all
    carrying one stock shot) that the URL key alone cannot see."""

    def __init__(self) -> None:
        self._claimed: set[str] = set()
        self._hashes: list[int] = []
        self._lock = asyncio.Lock()

    def _near(self, phash: int) -> bool:
        return bool(phash) and any(
            _hamming(phash, h) <= HASH_DISTANCE for h in self._hashes
        )

    async def claim(self, url: str, phash: int = 0) -> bool:
        """Reserve ``url`` (and its ``phash``, when known) for one item. Returns
        ``True`` when it is newly reserved (the caller may show it), ``False``
        when another item already took this picture — by URL or by content — so
        the caller must skip it."""
        key = _dedup_key(url)
        if not key and not phash:
            return False
        async with self._lock:
            if (key and key in self._claimed) or self._near(phash):
                return False
            if key:
                self._claimed.add(key)
            if phash:
                self._hashes.append(phash)
            return True

    async def release(self, url: str, phash: int = 0) -> None:
        """Give a reserved picture back (an image that was claimed but then not
        used), so another item may take it."""
        key = _dedup_key(url)
        async with self._lock:
            if key:
                self._claimed.discard(key)
            if phash and phash in self._hashes:
                self._hashes.remove(phash)

    async def taken(self, url: str, phash: int = 0) -> bool:
        key = _dedup_key(url)
        if not key and not phash:
            return False
        async with self._lock:
            return (key in self._claimed) or self._near(phash)

    def snapshot(self) -> set[str]:
        return set(self._claimed)


class _Transient(Exception):
    """A lookup that failed for a reason that may pass (timeout, 5xx, network):
    the item's result is not cached."""


# ── Small helpers ────────────────────────────────────────────────────────────


def _fold(text: str) -> str:
    """Accents folded to ASCII ("Sensō-ji" → "Senso-ji"), so name_match's
    ASCII word split keeps every word."""
    norm = unicodedata.normalize("NFKD", text or "")
    return norm.encode("ascii", "ignore").decode("ascii")


def _str(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""


def _strip_html(value: Any, limit: int = 200) -> str:
    text = _str(value)
    if not text:
        return ""
    if "<" in text:
        text = BeautifulSoup(text, "html.parser").get_text(" ")
    return re.sub(r"\s+", " ", text).strip()[:limit]


def _user_agent() -> str:
    base = getattr(settings, "public_base_url", "") or ""
    contact = f"; +{base}" if base.startswith("https://") else ""
    return (
        "VoyagerTravelPlanner/1.0 (trip-planning assistant; low-volume "
        f"preview-image lookup{contact}) httpx"
    )


def _destinations(request: Any) -> list[str]:
    if request is None:
        return []
    out: list[str] = []
    dests = getattr(request, "destinations", None)
    if isinstance(dests, list):
        out += [d for d in dests if isinstance(d, str) and d.strip()]
    dest = getattr(request, "destination", None)
    if isinstance(dest, str) and dest.strip():
        out.append(dest)
    return list(dict.fromkeys(out))


def _city_names(item: dict, dests: list[str]) -> list[str]:
    """City-level names for this item: its own ``city`` first, else every
    destination; "Kyoto, Japan" → "Kyoto"."""
    raw = [item.get("city")] if _str(item.get("city")) else dests
    return [n for n in dict.fromkeys(_city_name(_str(r)) for r in raw) if n]


def _city_name(place: str) -> str:
    """ "BCN — Barcelona, Spain" → "Barcelona"."""
    name = place.split(",")[0]
    return re.sub(r"^\s*[A-Z]{3}\s*[—–:-]\s*", "", name).strip()


def _country(item: dict, dests: list[str]) -> str:
    """The country (or region) for this item, used to pin an image search to
    the right place and to give the subject check the destination's country
    ("Kyoto, Japan" → "Japan"), so a Pyongyang sight never keeps a Seoul photo.

    The item's own ``country`` wins. Otherwise, on a multi-country trip, the
    country of the destination this item's own city belongs to — so a Seoul item
    on a Kyoto+Seoul trip gets "South Korea", not Japan, and a correct Seoul
    photo is not rejected as wrong-country. Falls back to the first destination
    that names a country only when the item's city matches none of them."""
    own = _str(item.get("country"))
    if own:
        return own
    item_city = _compact(_city_name(_str(item.get("city"))))
    fallback = ""
    for dest in dests:
        parts = [p.strip() for p in _str(dest).split(",") if p.strip()]
        if len(parts) < 2:
            continue
        if item_city and _compact(_city_name(parts[0])) == item_city:
            return parts[-1]
        if not fallback:
            fallback = parts[-1]
    return fallback


def _item_place(item: dict, dests: list[str]) -> str:
    """ "City, Country" for the subject check — the item's own city and the
    country it belongs to (multi-country aware)."""
    cities = _city_names(item, dests)
    country = _country(item, dests)
    return ", ".join(dict.fromkeys(c for c in [*cities[:1], country] if c))


def _compact(text: str) -> str:
    """Letters and digits of any script, without case, accents or spaces."""
    norm = unicodedata.normalize("NFKD", text or "").casefold()
    return "".join(c for c in norm if c.isalnum())


def _same_phrase(name: str, title: str, exclude: list[str]) -> bool:
    """The whole name stands in the title. Covers what the word rules can't:
    names in other scripts ("浅草寺"), and names made of common words ("Food
    Market Walking Tour"), which also need the destination in the title."""
    phrase = _compact(name)
    if not phrase or phrase not in _compact(title):
        return False
    if not phrase.isascii():
        return len(phrase) >= 2 and phrase not in {_compact(e) for e in exclude}
    return len(phrase) >= 10 and any(
        _compact(e) and _compact(e) in _compact(title) for e in exclude
    )


def name_matches(name: str, title: str, exclude: list[str]) -> bool:
    """``title`` names the item ``name``: the item's distinctive words are in
    the title (``name_match`` rules), or the title's own distinctive words are
    all in the name (Wikipedia's "Sensō-ji" for "Senso-ji Temple"). Destination
    words never count on their own."""
    if _same_phrase(name, title, exclude):
        return True
    name_f, title_f = _fold(name), _fold(title)
    excl = [_fold(e) for e in exclude]
    name_words = distinctive_words(name_f, excl)
    if not name_words or not title_f:
        return False
    if match_score(name_words, title_f) >= min_matches(name_words):
        return True
    title_words = distinctive_words(title_f, excl)
    return bool(title_words) and title_words <= words(name_f)


def _mentions_place(text: str, cities: list[str], country: str = "") -> bool:
    """The text names one of ``cities`` and, when a ``country`` is given, that
    country too — so a Wikipedia article about a same-named place in another
    country (Tripoli LB vs LY, two Victorias) does not pass as this item."""
    if not cities:
        return True  # nothing to disambiguate against
    folded = _fold(text)
    if not any(
        (cw := words(_fold(city))) and match_score(cw, folded) >= min_matches(cw)
        for city in cities
    ):
        return False
    if country:
        cw = words(_fold(country))
        if cw and match_score(cw, folded) < min_matches(cw):
            return False
    return True


# A destination's name on Commons matches many files that are NOT a scene of the
# place: its banknotes and coins, maps and flags, crests, stamps, charts and
# people's portraits. These make jarring, off-topic "illustrative" cards (the
# Pyongyang hotel shown a banknote), so an area/last-resort photo whose title
# reads as one of these is skipped. Applies ONLY to the area fallback — a real
# photo of the item itself is judged by the model, not by this list.
_AREA_OFFTOPIC = re.compile(
    r"(?<![a-z])("
    r"banknote|bank note|currency|coin|won|dollar|euro|yuan|rupee|peso|franc|"
    r"stamp|postage|"
    r"\bmap\b|topographic|cartogram|locator|satellite|"
    r"flag|coat of arms|emblem|insignia|logo|"
    r"diagram|chart|graph|schematic|timeline|infographic|"
    r"portrait|headshot|mugshot|"
    r"document|certificate|passport|ticket|poster|leaflet|"
    r"screenshot|scan"
    r")s?(?![a-z])",
    re.I,
)


def _offtopic_area(title: str) -> bool:
    """True when a Commons title reads as a non-scene (money, map, flag, crest,
    portrait, document …): never a good illustrative photo of a destination."""
    return bool(_AREA_OFFTOPIC.search(_str(title).replace("_", " ")))


# ── Image URL checks ─────────────────────────────────────────────────────────

_BAD_EXT = (".svg", ".svgz", ".ico", ".gif", ".bmp", ".cur")
# File names that say "not a photo". Short ones only as whole words, or a
# perfectly good "iconic-view.jpg" or "blankenberge.jpg" would go with them.
_BAD_NAME = re.compile(
    r"(?<!cata)logo|favicon|sprite|placeholder|spacer|no[-_]?image|"
    r"default[-_]image|apple-touch|"
    r"(?<![a-z])(pixel|blank|avatar|icon|badge|tracking|1x1|transparent)s?(?![a-z])"
)


def _int(value: Any) -> int | None:
    try:
        return int(float(str(value).strip()))
    except (TypeError, ValueError):
        return None


def _host_in(host: str, domains: tuple[str, ...]) -> bool:
    return any(host == d or host.endswith("." + d) for d in domains)


def _base_domain(host: str) -> str:
    """A coarse registrable domain ("www.booking.com" → "booking.com"), used
    only to tell whether a search hit sits on the listing's own site."""
    labels = (host or "").lower().strip(".").split(".")
    return ".".join(labels[-2:]) if len(labels) >= 2 else (host or "").lower()


def acceptable_image_url(url: Any, width: Any = None, height: Any = None) -> str | None:
    """The URL when it is safe and plausible as a photo of an item, else None.

    https only (the SPA's CSP and Android's cleartext policy load nothing
    else), a real public host name (no IP literals, localhost, .local,
    .internal), no credentials, default port, no vector/icon formats, no
    logo/pixel-like names, and no declared size under MIN_DIMENSION."""
    if not isinstance(url, str):
        return None
    url = url.strip()
    if not url or len(url) > MAX_URL_LEN or any(c.isspace() for c in url):
        return None
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError:
        return None
    host = (parts.hostname or "").lower().rstrip(".")
    if parts.scheme != "https" or not host or "." not in host:
        return None
    if parts.username or parts.password or port not in (None, 443):
        return None
    try:
        ipaddress.ip_address(host.strip("[]"))
        return None  # images by bare IP are never a provider CDN
    except ValueError:
        pass
    if host == "localhost" or host.endswith((".local", ".internal", ".localhost")):
        return None
    if is_stock_url(url):
        return None  # watermarked previews
    path = parts.path.lower()
    if path.endswith(_BAD_EXT):
        return None
    filename = path.rsplit("/", 1)[-1]
    if _BAD_NAME.search(filename) or any(
        f"/{tok}" in path for tok in ("logo", "logos/", "icons/", "favicon")
    ):
        return None
    for key, value in parse_qsl(parts.query):
        if key.lower() in ("w", "width", "h", "height"):
            size = _int(value)
            if size is not None and 0 < size < MIN_DIMENSION:
                return None
    for dim in (width, height):
        size = _int(dim)
        if size is not None and size < MIN_DIMENSION:
            return None
    return url


def _image(
    url: str,
    source: str,
    alt: str,
    *,
    attribution: str | None = None,
    license: str | None = None,  # noqa: A002 — the C5 field name
    page_url: str | None = None,
    fallback_url: str | None = None,
    depicts: str | None = None,
) -> dict:
    if depicts:
        alt = depicts
        attribution = " · ".join(filter(None, (depicts, attribution)))
    img = {
        "url": url,
        "source": source,
        "alt": alt[:200],
        "attribution": attribution or None,
        "license": license or None,
        "page_url": page_url
        if isinstance(page_url, str) and page_url.startswith(("https://", "http://"))
        else None,
    }
    if fallback_url and fallback_url != url:
        img["fallback_url"] = fallback_url
    if depicts:
        img["depicts"] = depicts
    return img


# ── 1. Images already in the data ────────────────────────────────────────────


def _existing_image(item: dict, alt: str) -> dict | None:
    img = item.get("image")
    if isinstance(img, dict) and img.get("source") in SOURCES:
        url = acceptable_image_url(img.get("url"))
        if url and not is_stock_url(img.get("page_url")):
            if _str(img.get("depicts")):
                return None  # an illustrative one: look for the item's own
            return _image(
                url,
                img["source"],
                _str(img.get("alt")) or alt,
                attribution=_str(img.get("attribution")) or None,
                license=_str(img.get("license")) or None,
                page_url=img.get("page_url"),
                fallback_url=acceptable_image_url(img.get("fallback_url")),
            )
    candidates: list[Any] = [item.get("serpapi_thumbnail"), item.get("thumbnail")]
    images = item.get("images")
    if isinstance(images, list):
        for entry in images[:3]:
            if isinstance(entry, dict):
                candidates += [entry.get("original_image"), entry.get("thumbnail")]
            else:
                candidates.append(entry)
    for raw in candidates:
        url = acceptable_image_url(raw)
        if url and _host_in((urlsplit(url).hostname or "").lower(), _SERP_IMAGE_HOSTS):
            return _image(url, "serp", alt)
    return None


def strip_model_images(data: dict) -> dict:
    """Drop image keys from an agent's (LLM) output, in place, so only images
    this module finds (or a live provider adds later) ever reach a client."""
    results = data.get("results") if isinstance(data, dict) else None
    if isinstance(results, list):
        for item in results:
            if isinstance(item, dict):
                for key in _MODEL_IMAGE_KEYS:
                    item.pop(key, None)
    return data


# ── 2. The item's own page: og:image / twitter:image ────────────────────────

_SEARCH_HOSTS = (
    "google.com",
    "bing.com",
    "duckduckgo.com",
    "yahoo.com",
    "search.yahoo.com",
)
_SEARCH_PATHS = re.compile(
    r"(^|/)(search|searchresults|s|find|results|explore|discover)(/|$)", re.I
)
_SEARCH_KEYS = {"q", "query", "text", "keyword", "keywords", "search", "k", "ss"}


def is_item_page(url: Any) -> bool:
    """A URL that is plausibly ONE item's page: http(s), not a search engine,
    not a platform search/results page (the Tier-1 search links)."""
    if not isinstance(url, str) or not url.startswith(("https://", "http://")):
        return False
    try:
        parts = urlsplit(url)
    except ValueError:
        return False
    host = (parts.hostname or "").lower()
    if not host or _host_in(host, _SEARCH_HOSTS) or host.startswith("google."):
        return False
    if _SEARCH_PATHS.search(parts.path or ""):
        return False
    keys = {k.lower() for k, _ in parse_qsl(parts.query)}
    return not keys & _SEARCH_KEYS


def _meta_content(soup: BeautifulSoup, *keys: str) -> str:
    for key in keys:
        for attr in ("property", "name", "itemprop"):
            tag = soup.find("meta", attrs={attr: key})
            if tag and _str(tag.get("content")):
                return _str(tag.get("content"))
    return ""


def extract_og_image(html: str, base_url: str) -> dict | None:
    """``{url, width, height, title, site_name}`` from a page's head, or None.
    Relative URLs resolve against ``base_url`` (the final, post-redirect URL)."""
    head = html[:_HEAD_CHARS]
    cut = head.lower().find("</head>")
    if cut != -1:
        head = head[: cut + 7]
    soup = BeautifulSoup(head, "html.parser")
    raw = _meta_content(
        soup,
        "og:image:secure_url",
        "og:image",
        "og:image:url",
        "twitter:image",
        "twitter:image:src",
        "image",
    )
    if not raw:
        link = soup.find("link", rel=lambda r: r and "image_src" in r)
        raw = _str(link.get("href")) if link else ""
    if not raw:
        return None
    title = _meta_content(soup, "og:title", "twitter:title") or (
        _str(soup.title.get_text()) if soup.title else ""
    )
    return {
        "url": urljoin(base_url, raw),
        "width": _meta_content(soup, "og:image:width", "twitter:image:width") or None,
        "height": _meta_content(soup, "og:image:height", "twitter:image:height")
        or None,
        "title": title[:300],
        "site_name": _meta_content(soup, "og:site_name")[:120],
    }


def _https(url: Any) -> Any:
    """Clients only show https; nearly every site serves its pictures there."""
    if isinstance(url, str) and url.startswith("http://"):
        return "https://" + url[len("http://") :]
    return url


async def _loads(url: str) -> bool:
    return await (_load_check or image_review.loads)(url)


async def _default_fetch(url: str) -> link_fetch.FetchedPage:
    return await link_fetch.fetch_url(url)


async def _og_image(
    item: dict, url: str, alt: str, exclude: list[str], sem: asyncio.Semaphore
) -> dict | None:
    fetcher = _page_fetcher or _default_fetch
    async with sem:
        try:
            page = await asyncio.wait_for(fetcher(url), PAGE_TIMEOUT_S)
        except link_fetch.LinkFetchError as exc:
            if exc.code in ("timeout", "unreachable", "http_error"):
                raise _Transient(exc.code) from exc
            return None  # 404, blocked, not HTML, private address: final
        except (TimeoutError, httpx.HTTPError) as exc:
            raise _Transient(type(exc).__name__) from exc
    if page is None or not isinstance(page.text, str):
        return None
    meta = await asyncio.to_thread(extract_og_image, page.text, page.final_url)
    if not meta:
        return None
    final_path = urlsplit(page.final_url).path or "/"
    titled = name_matches(alt, meta["title"], exclude)
    verified_link = item.get("link_verified") is True and final_path not in ("", "/")
    if not (titled or verified_link):
        return None
    img = acceptable_image_url(_https(meta["url"]), meta["width"], meta["height"])
    if not img or is_stock_text(meta["site_name"]) or not await _loads(img):
        return None
    site = meta["site_name"] or (urlsplit(page.final_url).hostname or "").removeprefix(
        "www."
    )
    return _image(img, "og", alt, attribution=site or None, page_url=page.final_url)


# ── 3. Wikipedia / Wikimedia Commons ─────────────────────────────────────────

_wiki_sem: tuple[asyncio.AbstractEventLoop, asyncio.Semaphore] | None = None


def _wiki_semaphore() -> asyncio.Semaphore:
    """One process-wide Wikimedia semaphore per event loop."""
    global _wiki_sem
    loop = asyncio.get_running_loop()
    if _wiki_sem is None or _wiki_sem[0] is not loop:
        _wiki_sem = (loop, asyncio.Semaphore(WIKI_CONCURRENCY))
    return _wiki_sem[1]


async def _wiki_get(params: dict, api: str = WIKI_API) -> dict:
    query = {"format": "json", "formatversion": "2", **params}
    async with _wiki_semaphore():
        try:
            async with httpx.AsyncClient(
                timeout=WIKI_TIMEOUT_S,
                transport=_transport,
                headers={"User-Agent": _user_agent()},
                follow_redirects=False,
                trust_env=True,
            ) as client:
                resp = await client.get(api, params=query)
        except httpx.HTTPError as exc:
            raise _Transient(type(exc).__name__) from exc
    if resp.status_code != 200:
        # 403 (UA/rate policy, a blocking proxy), 429, 5xx: never cache as
        # "no image" for a day; the next search simply asks again
        raise _Transient(f"wiki {resp.status_code}")
    try:
        body = resp.json()
    except ValueError:
        return {}
    return body if isinstance(body, dict) else {}


def _commons_meta(info: dict) -> dict:
    meta = info.get("extmetadata")
    if not isinstance(meta, dict):
        return {}
    return {
        k: (v.get("value") if isinstance(v, dict) else None) for k, v in meta.items()
    }


def _commons_licence(info: dict) -> tuple[str, str] | None:
    """(licence, attribution) of a file we may show: free, with a stated
    licence, and not filed under the watermarked images."""
    meta = _commons_meta(info)
    if _str(str(meta.get("NonFree") or "")).lower() in ("true", "1", "yes"):
        return None
    if "watermark" in _str(meta.get("Categories")).lower():
        return None
    licence = _strip_html(meta.get("LicenseShortName"), 80)
    if not licence:
        return None  # never show a file whose licence we can't state
    artist = _strip_html(meta.get("Artist")) or _strip_html(meta.get("Credit"))
    return licence, f"{artist} / Wikimedia Commons" if artist else "Wikimedia Commons"


_NOT_A_VIEW = re.compile(
    r"\b(maps?|plans?|coat of arms|logos?|flags?|diagrams?|charts?|posters?|"
    r"drawings?|paintings?|engravings?|documents?|stamps?|signatures?|"
    r"book|portraits?|locator)\b",
    re.I,
)


async def _commons_photos(query: str, limit: int = 12) -> list[dict]:
    """Licensed Commons photos for ``query``:
    ``{title, url, attribution, license, page_url}``, best match first."""
    body = await _wiki_get(
        {
            "action": "query",
            "generator": "search",
            "gsrsearch": f"{query[:200]} filetype:bitmap",
            "gsrnamespace": "6",
            "gsrlimit": str(limit),
            "prop": "imageinfo",
            "iiprop": "url|size|mime|extmetadata",
            "iiurlwidth": "960",
            "iiextmetadatafilter": "LicenseShortName|Artist|Credit|NonFree|Categories",
        },
        COMMONS_API,
    )
    pages = (body.get("query") or {}).get("pages")
    pages = [p for p in pages if isinstance(p, dict)] if isinstance(pages, list) else []
    pages.sort(key=lambda p: p["index"] if isinstance(p.get("index"), int) else 99)
    out = []
    for page in pages:
        infos = page.get("imageinfo")
        info = infos[0] if isinstance(infos, list) and infos else None
        if not isinstance(info, dict) or info.get("mime") != "image/jpeg":
            continue
        width, height = _int(info.get("width")) or 0, _int(info.get("height")) or 0
        if min(width, height) < 400 or not 0.7 <= width / height <= 2.6:
            continue
        title = re.sub(r"^File:|\.\w+$", "", _str(page.get("title")))
        cats = _str(_commons_meta(info).get("Categories")).replace("|", ". ")
        if _NOT_A_VIEW.search(title) or _NOT_A_VIEW.search(cats):
            continue
        licensed = _commons_licence(info)
        url = acceptable_image_url(info.get("thumburl") or info.get("url"))
        if not licensed or not url:
            continue
        if not _host_in((urlsplit(url).hostname or "").lower(), _WIKI_IMAGE_HOSTS):
            continue
        out.append(
            {
                "title": title,
                "url": url,
                "license": licensed[0],
                "attribution": licensed[1],
                "page_url": _str(info.get("descriptionurl")) or None,
            }
        )
    return out


def _from_commons(photo: dict, alt: str, depicts: str | None = None) -> dict:
    return _image(
        photo["url"],
        "wikimedia",
        alt,
        attribution=photo["attribution"],
        license=photo["license"],
        page_url=photo["page_url"],
        depicts=depicts,
    )


async def _commons_image_by_name(
    alt: str, cities: list[str], country: str = ""
) -> dict | None:
    """A Commons photo whose title names the item (and the place, when we know
    one: there are many Grand Hotels)."""
    for photo in await _commons_photos(f"{alt} {cities[0]}" if cities else alt):
        title = photo["title"].replace("_", " ")
        if name_matches(alt, title, cities) and (
            _mentions_place(title, cities, country)
            or len(distinctive_words(_fold(alt))) > 1
        ):
            return _from_commons(photo, alt)
    return None


async def _wiki_image(
    item: dict, alt: str, cities: list[str], country: str = ""
) -> dict | None:
    query = f"{_fold(alt)} {cities[0]}" if cities else _fold(alt)
    found = await _wiki_get(
        {
            "action": "query",
            "generator": "search",
            "gsrsearch": query[:250],
            "gsrlimit": "4",
            "gsrnamespace": "0",
            "prop": "pageimages|description|extracts|pageprops",
            "piprop": "name|thumbnail",
            "pithumbsize": "960",
            "pilicense": "free",
            "exintro": "1",
            "explaintext": "1",
            "exsentences": "3",
            "exlimit": "4",
            "ppprop": "disambiguation",
            "redirects": "1",
        }
    )
    pages = (found.get("query") or {}).get("pages")
    if not isinstance(pages, list):
        return None
    pages = sorted(
        (p for p in pages if isinstance(p, dict)),
        key=lambda p: p.get("index") if isinstance(p.get("index"), int) else 99,
    )
    for page in pages:
        title = _str(page.get("title"))
        file_name = _str(page.get("pageimage"))
        if not title or not file_name:
            continue
        if "disambiguation" in (page.get("pageprops") or {}):
            continue
        if not name_matches(alt, title, cities):
            continue
        context = " ".join(
            [title, _str(page.get("description")), _str(page.get("extract"))]
        )
        if not _mentions_place(context, cities, country):
            continue
        return await _commons_image(file_name, page, alt)
    return None


async def _commons_image(file_name: str, page: dict, alt: str) -> dict | None:
    info_body = await _wiki_get(
        {
            "action": "query",
            "titles": f"File:{file_name}",
            "prop": "imageinfo",
            "iiprop": "url|extmetadata",
            "iiurlwidth": "960",
            "iiextmetadatafilter": "LicenseShortName|Artist|Credit|NonFree"
            "|AttributionRequired|UsageTerms|Categories",
        }
    )
    files = (info_body.get("query") or {}).get("pages")
    info = None
    if isinstance(files, list) and files and isinstance(files[0], dict):
        infos = files[0].get("imageinfo")
        if isinstance(infos, list) and infos and isinstance(infos[0], dict):
            info = infos[0]
    if not info:
        return None
    licensed = _commons_licence(info)
    if not licensed:
        return None
    licence, attribution = licensed
    thumb = page.get("thumbnail") if isinstance(page.get("thumbnail"), dict) else {}
    for raw in (info.get("thumburl"), thumb.get("source"), info.get("url")):
        url = acceptable_image_url(raw, None, None)
        if url and _host_in((urlsplit(url).hostname or "").lower(), _WIKI_IMAGE_HOSTS):
            return _image(
                url,
                "wikimedia",
                alt,
                attribution=attribution,
                license=licence,
                page_url=_str(info.get("descriptionurl")) or None,
            )
    return None


# ── 4. Web image search (SerpAPI Google Images + Wikipedia REST) ─────────────


_ddg_failures = 0
_ddg_paused_until = 0.0


async def _ddg_images(query: str) -> list[dict]:
    """Real image results from DuckDuckGo for ``query`` (no API key).

    Runs the blocking ``ddgs`` call in a thread and normalises each hit to the
    ``images_results`` shape the picker reads (``original`` url, ``link`` source
    page, ``source`` site, ``original_width/height``, ``title``). An empty list
    is a real "nothing found" (cacheable); a network/rate-limit failure raises
    ``_Transient`` so the item is retried, never cached as "no image"."""

    def _run() -> list[dict]:
        from ddgs import DDGS
        from ddgs.exceptions import DDGSException

        try:
            return DDGS(timeout=5).images(
                query, safesearch="on", max_results=DDG_IMAGE_RESULTS
            )
        except DDGSException as exc:
            if "No results found" in str(exc):
                return []
            raise

    global _ddg_failures, _ddg_paused_until
    now = asyncio.get_running_loop().time
    for attempt in range(SEARCH_RETRIES + 1):
        if now() < _ddg_paused_until:
            raise _Transient("paused")
        try:
            raw = await asyncio.wait_for(asyncio.to_thread(_run), SEARCH_TIMEOUT_S)
            _ddg_failures = 0
            break
        except Exception as exc:  # noqa: BLE001 — throttled, timed out, changed page
            _ddg_failures += 1
            if _ddg_failures >= DDG_MAX_FAILURES:
                # Asking on would only prolong the throttling, and the waits
                # would use up the time the other sources need
                _ddg_failures, _ddg_paused_until = 0, now() + DDG_PAUSE_S
            if attempt == SEARCH_RETRIES:
                raise _Transient(type(exc).__name__) from exc
            await asyncio.sleep(1 + random.random())  # noqa: S311
    out: list[dict] = []
    for r in raw or []:
        if not isinstance(r, dict):
            continue
        out.append(
            {
                "original": r.get("image"),
                "thumbnail": r.get("thumbnail"),
                "link": r.get("url"),
                "source": r.get("source"),
                "title": r.get("title"),
                "original_width": r.get("width"),
                "original_height": r.get("height"),
            }
        )
    return out


async def _serp_google_images(query: str) -> list[dict]:
    """Raw SerpAPI ``images_results`` for ``query`` (``[]`` without a key).

    Reuses ``settings.serpapi_key`` and the shared SerpAPI HTTP client (the
    ``engine=google_flights`` adapter's pool). A 429/5xx/network failure is
    transient (not cached as "no image"); any other error yields ``[]``."""
    key = _str(getattr(settings, "serpapi_key", ""))
    if not key:
        return []
    if not await paid_usage.take_searches(extra=True):
        raise _Transient("daily paid-search budget used")
    params = {
        "engine": "google_images",
        "q": query,
        "api_key": key,
        "hl": "en",
        "ijn": "0",
        "safe": "active",
    }
    try:
        resp = await serp_flights.get_serp_client().get(
            serp_flights.SERP_URL, params=params
        )
    except (httpx.TimeoutException, httpx.RequestError) as exc:
        raise _Transient(type(exc).__name__) from exc
    if resp.status_code == 429 or resp.status_code >= 500:
        raise _Transient(f"serp {resp.status_code}")
    if resp.status_code >= 400:
        return []
    try:
        data = resp.json()
    except ValueError:
        return []
    results = data.get("images_results") if isinstance(data, dict) else None
    return results if isinstance(results, list) else []


@dataclass
class _Found:
    """A search hit that may be shown, before anyone looked at it."""

    url: str
    thumb: str | None
    page_url: str | None
    site: str
    caption: str
    titled: bool  # the caption or an address names the item
    known: bool  # the listing's own site or a known travel platform
    commons: dict | None = None
    stands_for: str = ""  # found as the place that stands for the item
    photo: Photo | None = None

    @property
    def rank(self) -> tuple:
        return (not self.titled, not self.known, self.commons is None)


def _path_words(url: str) -> str:
    """ "/hotel/pt/lumen-lisbon.html" → "hotel pt lumen lisbon html"."""
    return re.sub(r"[\W_]+", " ", unquote(urlsplit(url).path)) if url else ""


def _found(entry: Any, alt: str, cities: list[str], item_domain: str) -> _Found | None:
    if not isinstance(entry, dict):
        return None
    url = None
    for key in ("original", "image", "original_image"):
        url = url or acceptable_image_url(
            _https(entry.get(key)),
            entry.get("original_width"),
            entry.get("original_height"),
        )
    page = _str(entry.get("link")) or _str(entry.get("source_url"))
    caption, site = _str(entry.get("title")), _str(entry.get("source"))
    if not url or is_stock_url(page) or is_stock_text(caption, site):
        return None
    page_host = (urlsplit(page).hostname or "").lower() if page else ""
    img_host = (urlsplit(url).hostname or "").lower()
    hosts = [h for h in (page_host, img_host) if h]
    return _Found(
        url=url,
        thumb=acceptable_image_url(_https(entry.get("thumbnail"))),
        page_url=page if page.startswith(("https://", "http://")) else None,
        site=(site or page_host or img_host).removeprefix("www."),
        caption=caption,
        titled=any(
            name_matches(alt, text, cities)
            for text in (caption, _path_words(page), _path_words(url))
            if text
        ),
        known=any(_host_in(h, _REPUTABLE_IMAGE_HOSTS) for h in hosts)
        or (bool(item_domain) and any(_base_domain(h) == item_domain for h in hosts)),
    )


async def _web_search(
    query: str, alt: str, cities: list[str], item_domain: str
) -> list[_Found]:
    """What the image search engines have for ``query``, best first: DuckDuckGo
    (keyless), then SerpAPI Google Images (only with a key) when it had nothing.
    Raises _Transient when no engine could be asked."""
    providers: list[ImageSearcher] = [
        _ddg_image_search or _ddg_images,
        _image_search or _serp_google_images,
    ]
    transient: _Transient | None = None
    async with _shared_semaphore("search", SEARCH_CONCURRENCY):
        for provider in providers:
            try:
                results = await provider(query[:200])
            except _Transient as exc:  # one engine flaked; still try the next
                transient = exc
                continue
            found = [
                f
                for f in (
                    _found(e, alt, cities, item_domain)
                    for e in (results if isinstance(results, list) else [])[:40]
                )
                if f
            ]
            if found:
                return sorted(found, key=lambda f: f.rank)
    if transient is not None:
        raise transient
    return []


_shared: dict[str, tuple[asyncio.AbstractEventLoop, asyncio.Semaphore]] = {}


def _shared_semaphore(name: str, limit: int) -> asyncio.Semaphore:
    """One process-wide semaphore per name (and event loop): all sections of
    all searches together stay within ``limit``."""
    loop = asyncio.get_running_loop()
    if name not in _shared or _shared[name][0] is not loop:
        _shared[name] = (loop, asyncio.Semaphore(limit))
    return _shared[name][1]


async def _default_rest_fetch(url: str) -> link_fetch.FetchedPage:
    host = (urlsplit(url).hostname or "").lower()
    if not _host_in(host, _REST_ALLOWED_HOSTS):
        raise link_fetch.LinkFetchError("blocked_address", "host not allowed")
    return await link_fetch.fetch_url(url, accept=link_fetch.JSON_TYPES)


async def _wiki_rest_image(
    item: dict, alt: str, cities: list[str], country: str = ""
) -> dict | None:
    """Wikipedia REST ``page/summary`` lead image for a place, when the article
    names the item and mentions the destination (places_to_see fallback)."""
    title = _fold(alt).strip()
    if not title:
        return None
    url = "https://en.wikipedia.org/api/rest_v1/page/summary/" + quote(
        title.replace(" ", "_"), safe=""
    )
    fetcher = _rest_fetcher or _default_rest_fetch
    try:
        page = await asyncio.wait_for(fetcher(url), WIKI_TIMEOUT_S)
    except link_fetch.LinkFetchError as exc:
        if exc.code in ("timeout", "unreachable", "http_error"):
            raise _Transient(exc.code) from exc
        return None
    except (TimeoutError, httpx.HTTPError) as exc:
        raise _Transient(type(exc).__name__) from exc
    if page is None or not isinstance(page.text, str):
        return None
    try:
        body = json.loads(page.text)
    except ValueError:
        return None
    if not isinstance(body, dict) or body.get("type") == "disambiguation":
        return None
    rtitle = _str(body.get("title")) or _str(body.get("displaytitle"))
    if rtitle and not name_matches(alt, rtitle, cities):
        return None
    context = " ".join(
        [rtitle, _str(body.get("description")), _str(body.get("extract"))]
    )
    if not _mentions_place(context, cities, country):
        return None
    for node in (body.get("originalimage"), body.get("thumbnail")):
        if not isinstance(node, dict):
            continue
        raw = acceptable_image_url(
            node.get("source"), node.get("width"), node.get("height")
        )
        if raw and _host_in((urlsplit(raw).hostname or "").lower(), _WIKI_IMAGE_HOSTS):
            page_url = ((body.get("content_urls") or {}).get("desktop") or {}).get(
                "page"
            ) or url
            return _image(
                raw, "search", alt, attribution="Wikipedia", page_url=page_url
            )
    return None


# ── First pass: sources that name the item themselves ────────────────────────


def _item_url(section: str, item: dict) -> str | None:
    for key in _URL_FIELDS.get(section, ()):
        value = _str(item.get(key))
        if value:
            return value
    return None


def _cache_key(section: str, item: dict, cities: list[str]) -> str:
    name = unicodedata.normalize("NFKC", _str(item.get("name"))).casefold()
    place = [c.casefold() for c in cities]
    return json.dumps([section, name, place], ensure_ascii=False)


def _known(key: str) -> str | None:
    """The address already kept in memory for an item."""
    hit = _cache.get(key)
    return hit.get("url") if isinstance(hit, dict) else None


async def _cached(key: str) -> dict | None:
    hit = _cache.get(key)
    if hit is None:
        hit = await asyncio.to_thread(image_cache.get, key)
        if isinstance(hit, dict):
            _cache[key] = hit
    if not isinstance(hit, dict) or not acceptable_image_url(hit.get("url")):
        return None
    return dict(hit)


async def _remember(key: str, img: dict) -> None:
    _cache[key] = dict(img)
    ttl = STORE_SIMILAR_S if img.get("depicts") else STORE_EXACT_S
    await asyncio.to_thread(image_cache.put, key, img, ttl)


async def _lookup(
    section: str,
    item: dict,
    dests: list[str],
    page_sem: asyncio.Semaphore,
    avoid: frozenset[str],
) -> dict | None:
    alt = _str(item.get("name"))
    existing = _existing_image(item, alt)
    if existing and existing["url"] not in avoid:
        return existing
    cities = _city_names(item, dests)
    url = _item_url(section, item)
    key = _cache_key(section, item, cities)
    cached = await _cached(key)
    if cached and not cached.get("depicts") and cached["url"] not in avoid:
        return {**cached, "alt": alt[:200]}
    looked = ("looked", key, url or "")
    if looked in _cache:
        return None

    exclude = list(dict.fromkeys([*cities, *dests]))
    country = _country(item, dests)
    og = (
        (lambda: _og_image(item, url, alt, exclude, page_sem))
        if url and is_item_page(url)
        else None
    )
    wiki = lambda: _wiki_image(item, alt, cities, country)  # noqa: E731
    rest = lambda: _wiki_rest_image(item, alt, cities, country)  # noqa: E731
    commons = lambda: _commons_image_by_name(alt, cities, country)  # noqa: E731
    steps: list[Callable[[], Awaitable[dict | None]] | None] = (
        [wiki, og, rest, commons] if section == "places_to_see" else [og, wiki, commons]
    )

    transient = False
    for step in steps:
        if step is None:
            continue
        try:
            result = await step()
        except _Transient as exc:
            transient = True
            logger.info("item_images: %s lookup deferred (%s)", section, exc)
            continue
        if result and result["url"] not in avoid:
            return result
    if not transient:
        _cache[looked] = True
    return None


def _drop_shared_og(images: dict[int, dict], names: dict[int, str]) -> None:
    """An og image used by two differently named items is the site's default
    share image, not a photo of either: drop it from all of them."""
    by_url: dict[str, set[str]] = {}
    for idx, img in images.items():
        if img.get("source") == "og":
            by_url.setdefault(img["url"], set()).add(_fold(names[idx]).lower())
    shared = {u for u, n in by_url.items() if len(n) > 1}
    for idx in [i for i, img in images.items() if img["url"] in shared]:
        del images[idx]


# Quick-pass images we derived by TEXT match (a page's og:image, a Wikipedia /
# Wikimedia article image, a Wikipedia-REST lead image): each is shown AS THE
# ITEM, so each must pass the model subject check. ``provider`` / ``serp`` images
# come straight from live search data already attributed to the item, so — like
# any live data — they are trusted, not re-judged.
_REVIEWABLE_QUICK_SOURCES = ("og", "wikimedia", "search")


async def _gate_quick_images(
    section: str,
    images: dict[int, dict],
    named: dict[int, dict],
    dests: list[str],
    hashes: dict[int, int] | None = None,
) -> set[int]:
    """Subject-check every quick-pass image shown AS THE ITEM (og page images,
    Wikipedia/Wikimedia and Wikipedia-REST). Each is put to the model with the
    item's name and its city+country: an image is kept only when the model
    agrees it shows this item (``same``). A watermark/logo, or a photo of a
    different subject or a same-named place in the wrong country, is dropped —
    the search pass then finds a gated photo or a clearly-labelled area one.

    When the model could not look (outage), a strong-provenance image stays: its
    page title, or its Wikipedia article name AND country, were matched before it
    got here, so it is the item's own photo far more often than not — the floor
    is still a labelled area photo, never a wrong item photo. Returns the indices
    the model positively confirmed (those, and only those, may be cached)."""
    idxs = [
        i for i, img in images.items() if img.get("source") in _REVIEWABLE_QUICK_SOURCES
    ]
    photos = await _load_photos([images[i]["url"] for i in idxs])
    looked = [
        (
            i,
            Candidate(
                section=section,
                name=_str(named[i].get("name")),
                place=_item_place(named[i], dests),
                caption=_str(named[i].get("name")),
                site=_str(images[i].get("attribution")),
                photo=p,
                titled=True,
                about=_str(named[i].get("description")),
            ),
        )
        for i, p in zip(idxs, photos, strict=True)
        if isinstance(p, Photo)
    ]
    if hashes is not None:
        # The picture's content hash, so the ledger can tell this quick-pass
        # photo apart from the same shot reached by another item under a
        # different URL (e.g. the same Commons landmark as a different file).
        for i, c in looked:
            if c.photo.phash:
                hashes[i] = c.photo.phash
    verdicts = await _review([c for _, c in looked])
    confirmed: set[int] = set()
    for n, (i, _) in enumerate(looked):
        verdict = verdicts.get(n)
        if verdict is not None and (not verdict.clean or not verdict.same):
            del images[i]
            if hashes is not None:
                hashes.pop(i, None)
        elif verdict is not None:
            confirmed.add(i)
    return confirmed


# ── Second pass: search, look, widen, and the area ───────────────────────────


async def _load_photos(urls: list[str | None]) -> list[Photo | None]:
    """The pictures, None for one that can't be used or fetched."""
    sem = _shared_semaphore("photos", PHOTO_CONCURRENCY)
    loader = _photo_loader or image_review.load_photo

    async def one(url: str | None) -> Photo | None:
        if not url:
            return None
        async with sem:
            try:
                return await loader(url)
            except (Unusable, Unreachable):
                return None

    return list(await asyncio.gather(*(one(u) for u in urls)))


async def _review(candidates: list[Candidate]) -> dict[int, Verdict]:
    if not candidates:
        return {}
    return await (_reviewer or image_review.review)(candidates)


@dataclass
class _Search:
    """One item on its way to a photo."""

    idx: int
    item: dict
    name: str
    cities: list[str]
    queries: list[str]
    region: str = ""  # the destination country, for a stricter subject check
    scene: str = ""
    similar: dict | None = None  # clean, but not certainly this very item
    phash: int = 0  # perceptual hash of the exact-item photo, for the ledger
    similar_phash: int = 0  # … and of the illustrative one

    @property
    def place(self) -> str:
        """City (and country, when known) shown to the subject check."""
        return ", ".join(dict.fromkeys(c for c in [*self.cities, self.region] if c))


def _first_queries(
    name: str, cities: list[str], item: dict, country: str = ""
) -> list[str]:
    city = cities[0] if cities else ""
    first = name if city and _compact(city) in _compact(name) else f"{name} {city}"
    first = first.strip()
    # The country pins the search to the right place when two cities share a
    # name, so the search is specific rather than a bare term (never generic).
    if country and _compact(country) not in _compact(first):
        first = f"{first} {country}".strip()
    queries = [first]
    venue = _str(item.get("venue"))
    if venue and _compact(venue) not in _compact(name):
        queries.append(f"{name} {venue} {city}".strip())
    return [q for q in dict.fromkeys(queries) if q]


async def _candidates(s: _Search, section: str, commons: bool) -> list[_Found]:
    """The few best hits over the item's queries, with their pictures loaded."""
    url = _item_url(section, s.item)
    domain = _base_domain(urlsplit(url).hostname or "") if url else ""
    if domain in {_base_domain(h) for h in _SEARCH_HOSTS}:
        domain = ""
    found: list[_Found] = []
    for query in s.queries:
        try:
            found += await _web_search(query, s.name, s.cities, domain)
        except _Transient as exc:
            logger.info("item_images: image search unavailable (%s)", exc)
        if sum(f.titled for f in found) >= CANDIDATES:
            break
    if commons:
        for query in [q for q in (s.scene, *s.queries[:1]) if q]:
            try:
                hits = await _commons_photos(query, 6)
            except _Transient:
                continue
            found += [
                _Found(
                    url=h["url"],
                    thumb=None,
                    page_url=h["page_url"],
                    site="Wikimedia Commons",
                    caption=h["title"],
                    titled=name_matches(s.name, h["title"], s.cities),
                    known=True,
                    commons=h,
                    stands_for=s.scene
                    if query == s.scene
                    and _mentions_place(h["title"], [_city_name(s.scene)])
                    else "",
                )
                for h in hits[:2]
            ]
    unique = list({f.url: f for f in reversed(found)}.values())
    unique.sort(key=lambda f: f.rank)
    picked: list[_Found] = []
    # Pictures that don't load make room for the next ones, twice
    for start in range(0, 3 * CANDIDATES, CANDIDATES):
        batch = unique[start : start + CANDIDATES]
        for f, photo in zip(
            batch, await _load_photos([f.thumb or f.url for f in batch]), strict=True
        ):
            if photo is not None:
                f.photo = photo
                picked.append(f)
        if len(picked) >= CANDIDATES or not batch:
            break
    return picked[:CANDIDATES]


async def _as_image(f: _Found, alt: str, depicts: str | None = None) -> dict | None:
    """The find as a C5 image, at an address that really serves it."""
    if f.commons:
        return _from_commons(f.commons, alt, depicts)
    url, spare = f.url, f.thumb
    if not await _loads(url):
        if not spare:
            return None
        url, spare = spare, None  # the search engine's copy
    return _image(
        url,
        "search",
        alt,
        attribution=f.site or None,
        page_url=f.page_url,
        fallback_url=spare,
        depicts=depicts,
    )


async def _round(
    section: str, searches: list[_Search], place: str, used: set[str], commons: bool
) -> dict[int, dict]:
    """Search for every item, look at what came back, keep the good ones."""
    lists = await asyncio.gather(*(_candidates(s, section, commons) for s in searches))
    flat = [(s, f) for s, found in zip(searches, lists, strict=True) for f in found]
    verdicts = await _review(
        [
            Candidate(
                section=section,
                name=s.name,
                place=s.place or place,
                caption=f.caption,
                site=f.site,
                photo=f.photo,
                titled=f.titled,
                about=_str(s.item.get("description")),
            )
            for s, f in flat
        ]
    )
    exact: dict[int, dict] = {}
    for n, (s, f) in enumerate(flat):
        if s.idx in exact or f.url in used:
            continue
        verdict = verdicts.get(n)
        # The subject check is authoritative: a photo is shown as THIS item's
        # own only when the model looked and agreed it depicts this very item
        # (verdict.same). A caption that loosely names the item, even on a
        # reputable host, is never enough on its own — captions match loosely and
        # a site's picture may be a different subject. When the model could not
        # look (verdict is None), we show no image rather than risk a wrong one.
        if verdict is None or not verdict.clean:
            continue
        if not verdict.same:
            # Labelled with what it is: the place, or the source's own caption.
            # Never another hotel or sight in place of this one.
            label = f.stands_for or (
                f.caption[:80]
                if verdict.kind and section in ("activities", "events")
                else ""
            )
            if label and s.similar is None:
                s.similar = await _as_image(f, s.name, depicts=label)
                if s.similar:
                    s.similar_phash = f.photo.phash if f.photo else 0
                    used |= {f.url, s.similar["url"]}
            continue
        img = await _as_image(f, s.name)
        if img:
            exact[s.idx] = img
            s.phash = f.photo.phash if f.photo else 0
            used |= {f.url, img["url"]}
    return exact


async def _area_photos(city: str, web_fallback: bool = True) -> list[dict]:
    """Licensed photos of a destination, looked at once and kept. With
    ``web_fallback`` off, only Wikimedia Commons is used (no image-search
    fallback) — used for the country-level last resort so it never blocks or
    competes with the per-item image searches."""
    key = json.dumps(["area", city.casefold()], ensure_ascii=False)
    kept = _cache.get(key)
    if kept is None:
        kept = await asyncio.to_thread(image_cache.get, key)
    if isinstance(kept, list) and kept:
        _cache[key] = kept
        return kept
    photos: dict[str, dict] = {}
    for query in (
        f'"{city}" skyline',
        f'"{city}" landmark',
        f'"{city}" old town',
        f'"{city}" street',
        f'"{city}" panorama',
        city,
    ):
        try:
            for p in await _commons_photos(query, 20):
                if _offtopic_area(p["title"]):
                    continue  # a banknote/map/flag/portrait, not a scene
                if _mentions_place(p["title"], [city]) or _compact(city) in _compact(
                    p["title"]
                ):
                    photos.setdefault(p["url"], p)
        except _Transient as exc:
            logger.info("item_images: area photos deferred (%s)", exc)
        if len(photos) >= MAX_ITEMS:
            break
    # Keep a wide pool: one search run now spends distinct area photos across
    # every section (no repeats), so a handful is not enough for a busy city.
    listed = list(photos.values())[:MAX_ITEMS]
    loaded = await _load_photos([p["url"] for p in listed])
    looked = [(p, img) for p, img in zip(listed, loaded, strict=True) if img]
    for p, img in looked:
        p["phash"] = img.phash  # internal only; lets the ledger dedup by content
    verdicts = await _review(
        [
            Candidate("area", city, city, p["title"], "Wikimedia Commons", img, True)
            for p, img in looked
        ]
    )
    # Licensed files need no second opinion, but take it when there is one
    good = [
        p for n, (p, _) in enumerate(looked) if n not in verdicts or verdicts[n].clean
    ]
    if not good and web_fallback:
        good = await _area_from_web(city)
    if good:
        _cache[key] = good
        await asyncio.to_thread(image_cache.put, key, good, STORE_AREA_S)
    return good


async def _area_from_web(city: str) -> list[dict]:
    """The same from the image search, for a place Commons has nothing on."""
    s = _Search(0, {"name": city}, city, [city], [f"{city} skyline", f"{city} travel"])
    found = await _candidates(s, "area", commons=False)
    verdicts = await _review(
        [Candidate("area", city, city, f.caption, f.site, f.photo) for f in found]
    )
    out = []
    for n, f in enumerate(found):
        if n in verdicts and verdicts[n].clean and verdicts[n].same:
            img = await _as_image(f, city)
            if img:
                out.append(
                    {
                        **img,
                        "title": f.caption,
                        "source": "search",
                        "phash": f.photo.phash if f.photo else 0,
                    }
                )
    return out


async def _area_images(
    places: list[str], web_fallback: bool = True
) -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = {}
    for place in places:
        out[place] = await _area_photos(place, web_fallback=web_fallback)
    return out


def _area_image(photo: dict, alt: str, place: str) -> dict:
    if photo.get("source") != "search":
        return _from_commons(photo, alt, depicts=place)
    return _image(
        photo["url"],
        "search",
        alt,
        attribution=photo.get("attribution"),
        page_url=photo.get("page_url"),
        fallback_url=photo.get("fallback_url"),
        depicts=place,
    )


async def _until(deadline: float, coro: Awaitable) -> Any:
    """The result, or None when it isn't there by ``deadline`` or failed."""
    left = deadline - asyncio.get_running_loop().time()
    task = asyncio.ensure_future(coro)
    try:
        return await asyncio.wait_for(task, max(left, 0.01))
    except TimeoutError:
        logger.info("item_images: time budget reached")
    except Exception:  # noqa: BLE001 — one failed step must not end the pass
        logger.warning("item_images: step failed", exc_info=True)
    return None


async def _search_missing(
    section: str,
    missing: dict[int, dict],
    images: dict[int, dict],
    dests: list[str],
    budget_s: float,
    avoid: frozenset[str],
    ledger: ImageLedger | None = None,
) -> None:
    """Fill ``images`` for every item of ``missing``. When a ``ledger`` is given
    the same picture is never reused within this section or across sections: a
    collision leaves the item for a different photo rather than repeating one."""
    deadline = asyncio.get_running_loop().time() + budget_s
    search_deadline = deadline - AREA_RESERVE_S
    place = _city_name(dests[0]) if dests else ""
    used = {img["url"] for img in images.values()} | set(avoid)

    searches: list[_Search] = []
    for idx, item in missing.items():
        name, cities = _str(item.get("name")), _city_names(item, dests)
        country = _country(item, dests)
        s = _Search(
            idx,
            item,
            name,
            cities,
            _first_queries(name, cities, item, country),
            region=country,
        )
        kept = await _cached(_cache_key(section, item, cities))
        if kept and kept["url"] not in avoid and kept.get("depicts"):
            s.similar = kept
        searches.append(s)
    # The last resort is prepared alongside, so it is there when time runs out.
    places = list(dict.fromkeys(s.cities[0] if s.cities else place for s in searches))
    area_task = asyncio.create_task(_area_images([p for p in places if p]))
    # The country is prepared in a separate, Commons-only task, so a remote town
    # the photo sites have nothing on can still fall back to a scene of its
    # country (labelled as such). Commons-only (no image-search, no paid budget)
    # keeps it off the per-item search engines; it still shares the small
    # Wikimedia request semaphore, which is intended.
    countries = list(dict.fromkeys(s.region for s in searches if s.region))
    country_task = asyncio.create_task(
        _area_images([c for c in countries if c], web_fallback=False)
    )

    by_idx = {s.idx: s for s in searches}
    try:
        todo = [s for s in searches if s.similar is None]
        for widened in (False, True):
            if not todo:
                break
            if widened:
                asked = await _until(
                    search_deadline,
                    (_expander or image_review.expand)(
                        section, [s.item for s in todo], place
                    ),
                )
                for i, more in (asked or {}).items():
                    todo[i].queries = more.queries
                    todo[i].scene = more.scene
                todo = [s for s in todo if s.queries and (asked or {})]
            # In groups, so a time limit keeps what is already found
            rounds = [
                _until(
                    search_deadline,
                    _round(section, todo[i : i + 6], place, used, widened),
                )
                for i in range(0, len(todo), 6)
            ]
            for got in await asyncio.gather(*rounds):
                for idx, img in (got or {}).items():
                    # Claim the photo for one item only; a cross-section (or
                    # within-section) collision — by URL or by content (phash) —
                    # keeps the item in ``todo`` so the next round or the area
                    # last-resort finds it a distinct one.
                    if ledger is None or await ledger.claim(
                        img["url"], by_idx[idx].phash
                    ):
                        images[idx] = img
            todo = [s for s in todo if s.idx not in images and s.similar is None]
        areas = await _until(deadline, asyncio.shield(area_task)) or {}
        country_areas = await _until(deadline, asyncio.shield(country_task)) or {}
    finally:
        area_task.cancel()
        country_task.cancel()

    for s in searches:
        fresh = s.idx in images
        if not fresh and s.similar:
            if ledger is None or await ledger.claim(s.similar["url"], s.similar_phash):
                images[s.idx], fresh = s.similar, True
                used.add(s.similar["url"])
        if fresh:
            key = _cache_key(section, s.item, s.cities)
            await _remember(key, images[s.idx])
    for n, s in enumerate(x for x in searches if x.idx not in images):
        city_spot = s.cities[0] if s.cities else place
        # The item's own city first (from the city area pool); then its country
        # (from the Commons-only country pool), so a remote place with no city
        # scene still gets a relevant, country-labelled photo.
        options: list[tuple[str, dict]] = []
        for spot, pool in ((city_spot, areas), (s.region, country_areas)):
            if spot and (spot, pool) not in options:
                options.append((spot, pool))
        for spot, pool in options:
            photos = [p for p in pool.get(spot, []) if p["url"] not in avoid]
            if ledger is not None:
                # Illustrative photos are the most-repeated kind, so never show
                # one already used anywhere in this trip: prefer distinct photos
                # and, if even the country's distinct photos are exhausted, leave
                # the item without one rather than repeat (a repeat is exactly
                # the trust problem the owner called out).
                free = [
                    p
                    for p in photos
                    if p["url"] not in used
                    and not await ledger.taken(p["url"], p.get("phash", 0))
                ]
                # Honour the claim result: ``taken`` and ``claim`` are both
                # yield points, so two sections filling the same pool at once
                # could pick the same photo — only the item whose atomic claim
                # wins keeps it; the rest fall through to another photo/spot or
                # go imageless, never repeating.
                pick = None
                for candidate in free:
                    if await ledger.claim(candidate["url"], candidate.get("phash", 0)):
                        pick = candidate
                        break
                if pick is None:
                    continue
            elif photos:
                unused = [p for p in photos if p["url"] not in used]
                pick = unused[0] if unused else photos[n % len(photos)]
            else:
                continue
            used.add(pick["url"])
            images[s.idx] = _area_image(pick, s.name, spot)
            break


# ── Per section ──────────────────────────────────────────────────────────────


def _named(results: list) -> dict[int, dict]:
    named = {
        i: item
        for i, item in enumerate(results)
        if isinstance(item, dict) and _str(item.get("name"))
    }
    return dict(list(named.items())[:MAX_ITEMS])


def _usable(section: str, data: Any) -> bool:
    return (
        bool(getattr(settings, "item_images_enabled", True))
        and section in IMAGE_SECTIONS
        and isinstance(data, dict)
        and not data.get("error")
        and isinstance(data.get("results"), list)
        and bool(_named(data["results"]))
    )


def _with_images(data: dict, images: dict[int, dict]) -> dict:
    """A copy of ``data`` whose named items carry exactly these images."""
    results = list(data["results"])
    for idx in _named(results):
        copy = {k: v for k, v in results[idx].items() if k != "image"}
        if idx in images:
            copy["image"] = images[idx]
        results[idx] = copy
    return {**data, "results": results}


def missing_images(section: str, data: Any) -> bool:
    """Whether ``complete_images`` has anything to do for this section."""
    return _usable(section, data) and any(
        not isinstance(item.get("image"), dict)
        for item in _named(data["results"]).values()
    )


async def quick_images(
    section: str,
    data: dict,
    request: Any = None,
    *,
    avoid: frozenset[str] = frozenset(),
    ledger: ImageLedger | None = None,
) -> dict:
    """The first pass (see the module docstring). Never raises; returns ``data``
    itself when there is nothing to do. ``ledger`` (one per search run) keeps the
    same picture from being shown twice within or across sections."""
    try:
        if not _usable(section, data):
            return data
        dests = _destinations(request)
        named = _named(data["results"])
        page_sem = asyncio.Semaphore(PAGE_CONCURRENCY)
        tasks = {
            asyncio.create_task(_lookup(section, item, dests, page_sem, avoid)): idx
            for idx, item in named.items()
        }
        try:
            done, pending = await asyncio.wait(tasks, timeout=SECTION_BUDGET_S)
        except asyncio.CancelledError:
            for task in tasks:
                task.cancel()
            raise
        for task in pending:
            task.cancel()
        if pending:
            await asyncio.gather(*pending, return_exceptions=True)
        images: dict[int, dict] = {}
        for task in done:
            if task.cancelled():
                continue
            if task.exception() is not None:
                logger.warning(
                    "item_images: %s lookup failed: %r", section, task.exception()
                )
                continue
            if task.result():
                images[tasks[task]] = task.result()
        names = {i: _str(item.get("name")) for i, item in named.items()}
        _drop_shared_og(images, names)
        fresh = {
            i: img
            for i, img in images.items()
            if (_known(_cache_key(section, named[i], _city_names(named[i], dests))))
            != img["url"]
        }
        kept = dict(fresh)
        quick_hashes: dict[int, int] = {}
        confirmed = (
            await _until(
                asyncio.get_running_loop().time() + OG_REVIEW_S,
                _gate_quick_images(section, kept, named, dests, quick_hashes),
            )
            or set()
        )
        for i, img in fresh.items():
            if i not in kept:
                del images[i]  # the model judged it a watermark or the wrong item
            elif i in confirmed:
                # cache only subject-confirmed photos; a strong-provenance image
                # kept during a model outage is shown but looked up again next time
                key = _cache_key(section, named[i], _city_names(named[i], dests))
                await _remember(key, img)
        if ledger is not None:
            # One picture per trip: claim each surviving image; if another item
            # (here or in another section) already took it, drop it so the
            # background pass finds this item a different, distinct photo. Sorted
            # for a stable winner when two items in this section collide.
            for i in sorted(images):
                if not await ledger.claim(images[i]["url"], quick_hashes.get(i, 0)):
                    del images[i]
        logger.info(
            "item_images: %s %d/%d item(s) with image, first pass",
            section,
            len(images),
            len(named),
        )
        return _with_images(data, images)
    except Exception:  # noqa: BLE001 — enrichment must never break a section
        logger.exception("item_images: %s failed; section unchanged", section)
        return data


async def complete_images(
    section: str,
    data: dict,
    request: Any = None,
    *,
    avoid: frozenset[str] = frozenset(),
    budget_s: float = COMPLETE_BUDGET_S,
    ledger: ImageLedger | None = None,
) -> dict:
    """The second pass: an image for every item that has none yet. Never raises;
    returns ``data`` itself when nothing was found or needed. ``ledger`` (one per
    search run) keeps the same picture from being reused within or across
    sections."""
    try:
        if not missing_images(section, data):
            return data
        named = _named(data["results"])
        images = {
            i: item["image"]
            for i, item in named.items()
            if isinstance(item.get("image"), dict)
        }
        missing = {i: item for i, item in named.items() if i not in images}
        had = len(images)
        await _search_missing(
            section, missing, images, _destinations(request), budget_s, avoid, ledger
        )
        logger.log(
            logging.INFO if len(images) == len(named) else logging.WARNING,
            "item_images: %s %d/%d item(s) with image, %d illustrative",
            section,
            len(images),
            len(named),
            sum("depicts" in img for img in images.values()),
        )
        return _with_images(data, images) if len(images) > had else data
    except Exception:  # noqa: BLE001 — enrichment must never break a section
        logger.exception("item_images: %s failed; section unchanged", section)
        return data


async def attach_images(
    section: str,
    data: dict,
    request: Any = None,
    *,
    avoid: frozenset[str] = frozenset(),
    budget_s: float = COMPLETE_BUDGET_S,
    ledger: ImageLedger | None = None,
) -> dict:
    """Both passes, for callers that answer once."""
    data = await quick_images(section, data, request, avoid=avoid, ledger=ledger)
    return await complete_images(
        section, data, request, avoid=avoid, budget_s=budget_s, ledger=ledger
    )


def clear_cache() -> None:
    """Forget cached lookups (tests, admin)."""
    _cache.clear()
    image_cache.clear()
