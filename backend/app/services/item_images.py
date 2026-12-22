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
    }

No image found → the ``image`` key is ABSENT (clients then draw their labelled
illustration). It never raises, never fetches more than ``MAX_ITEMS`` items, and
finishes within ``SECTION_BUDGET_S`` (items still being looked up then simply get
no image). Call it from background enrichment, never before first paint.

Sources, in order (first that yields a valid image wins):

1. ``provider`` / ``serp`` — an image already in the data: a C5 ``image`` dict
   set by our own code, or a SerpAPI thumbnail (``serpapi_thumbnail``,
   ``thumbnail``, ``images[]``) on a Google/SerpAPI image host. Agent (LLM)
   output must not carry image keys: call ``strip_model_images`` right after an
   agent's ``execute`` (as with ``strip_link_verified``), so a model can never
   invent a photo.
2. ``og`` — the item's own page (hotel/activity ``booking_url``, place
   ``info_url``, event ``url``) fetched through the SSRF-safe
   ``link_fetch.fetch_url``; ``og:image`` / ``twitter:image`` / ``image_src``,
   resolved against the final URL. Only when the page title names the item (or
   the link was already verified by title), never for search/landing pages.
3. ``wikimedia`` — the English Wikipedia page image of the article whose title
   names the item and whose text mentions the destination, with licence and
   author from the Commons file's ``extmetadata`` (non-free or unlicensed files
   are rejected). For ``places_to_see`` Wikimedia is tried before ``og``:
   landmark sites' share images are often logos, Commons photos are not.
4. ``search`` — a real web image search, used only when 1–3 found nothing. This
   is the source that actually covers ordinary hotels, activities and events
   (which rarely have a crawlable own page or a Wikipedia article). Two image
   providers are tried in order, and the first acceptable hit wins:
     (a) **DuckDuckGo Images** (``ddgs``) — no API key, same reachability as the
         link-enrichment text search, so it works in production out of the box;
     (b) **SerpAPI Google Images** (``engine=google_images``, the same
         ``SERPAPI_KEY`` the flight/price code uses) — only when a key is set.
   A result is kept when its image URL is a safe https photo (``acceptable_image_url``)
   AND one of: the host is a *reputable* source or the listing's own domain, or
   the result's title names the item (``name_matches``) — so a generic search
   never attaches an unrelated picture. The page link becomes ``page_url`` and
   the source site the ``attribution``. For ``places_to_see`` the Wikipedia REST
   ``page/summary`` endpoint is also tried (via the SSRF-safe fetcher,
   host-restricted to ``*.wikipedia.org`` / ``*.wikimedia.org``), whose
   ``originalimage`` / ``thumbnail`` is kept when it is a Wikimedia upload and
   the article names the item and mentions the destination. A ``search`` image
   is a real, attributed photo whose licence we cannot always state (``license``
   is then ``None``); it never replaces a licensed Wikimedia or the listing's
   own ``og`` image.

Rejected: non-https URLs, IP-literal / local hosts, credentials or odd ports,
svg/ico/gif/bmp, logo/icon/sprite/pixel/placeholder-like file names, declared
sizes under ``MIN_DIMENSION`` px, and any og image shared by two different
items of a section (a site-wide default, not a photo of the item).

Privacy: requests carry no user data (no cookies, no account, no query beyond
the item's public name and destination). Caching: lookups that completed are
cached in memory for 24 h (negative results too); transient failures are not.
"""

from __future__ import annotations

import asyncio
import ipaddress
import json
import logging
import re
import unicodedata
from collections.abc import Awaitable, Callable
from typing import Any
from urllib.parse import parse_qsl, quote, urljoin, urlsplit

import httpx
from bs4 import BeautifulSoup
from cachetools import TTLCache

from ..core.config import settings
from . import link_fetch, serp_flights
from .name_match import distinctive_words, match_score, min_matches, words

logger = logging.getLogger(__name__)

IMAGE_SECTIONS = ("hotels", "activities", "places_to_see", "events")
SOURCES = ("og", "wikimedia", "provider", "serp", "search")

SECTION_BUDGET_S = 12.0
PAGE_TIMEOUT_S = 7.0
WIKI_TIMEOUT_S = 5.0
SEARCH_TIMEOUT_S = 6.0
MAX_ITEMS = 24
PAGE_CONCURRENCY = 4
WIKI_CONCURRENCY = 2  # Wikimedia etiquette: keep parallel requests low
SEARCH_CONCURRENCY = 3  # image search: keep parallel calls (and quota) low
DDG_IMAGE_RESULTS = 12  # DuckDuckGo images asked for per item
MIN_DIMENSION = 200
MAX_URL_LEN = 2048
CACHE_TTL_S = 24 * 3600
_HEAD_CHARS = 300_000  # og/twitter tags live in <head>: never parse 2 MB bodies

WIKI_API = "https://en.wikipedia.org/w/api.php"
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

_cache: TTLCache = TTLCache(maxsize=4096, ttl=CACHE_TTL_S)
_NONE = object()  # cached "looked, found nothing"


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
    return [
        n
        for n in dict.fromkeys(_str(r).split(",")[0].strip() for r in raw)
        if n and _str(n)
    ]


def name_matches(name: str, title: str, exclude: list[str]) -> bool:
    """``title`` names the item ``name``: the item's distinctive words are in
    the title (``name_match`` rules), or the title's own distinctive words are
    all in the name (Wikipedia's "Sensō-ji" for "Senso-ji Temple"). Destination
    words never count on their own."""
    name_f, title_f = _fold(name), _fold(title)
    excl = [_fold(e) for e in exclude]
    name_words = distinctive_words(name_f, excl)
    if not name_words or not title_f:
        return False
    if match_score(name_words, title_f) >= min_matches(name_words):
        return True
    title_words = distinctive_words(title_f, excl)
    return bool(title_words) and title_words <= words(name_f)


def _mentions_place(text: str, cities: list[str]) -> bool:
    if not cities:
        return True  # nothing to disambiguate against
    folded = _fold(text)
    for city in cities:
        cw = words(_fold(city))
        if cw and match_score(cw, folded) >= min_matches(cw):
            return True
    return False


# ── Image URL checks ─────────────────────────────────────────────────────────

_BAD_EXT = (".svg", ".svgz", ".ico", ".gif", ".bmp", ".cur")
_BAD_TOKENS = (
    "logo",
    "favicon",
    "sprite",
    "placeholder",
    "pixel",
    "spacer",
    "blank",
    "noimage",
    "no-image",
    "no_image",
    "default-image",
    "default_image",
    "avatar",
    "icon",
    "badge",
    "tracking",
    "1x1",
    "transparent",
    "apple-touch",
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
    path = parts.path.lower()
    if path.endswith(_BAD_EXT):
        return None
    filename = path.rsplit("/", 1)[-1]
    if any(tok in filename for tok in _BAD_TOKENS) or any(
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
) -> dict:
    return {
        "url": url,
        "source": source,
        "alt": alt[:200],
        "attribution": attribution or None,
        "license": license or None,
        "page_url": page_url
        if isinstance(page_url, str) and page_url.startswith(("https://", "http://"))
        else None,
    }


# ── 1. Images already in the data ────────────────────────────────────────────


def _existing_image(item: dict, alt: str) -> dict | None:
    img = item.get("image")
    if isinstance(img, dict) and img.get("source") in SOURCES:
        url = acceptable_image_url(img.get("url"))
        if url:
            return _image(
                url,
                img["source"],
                _str(img.get("alt")) or alt,
                attribution=_str(img.get("attribution")) or None,
                license=_str(img.get("license")) or None,
                page_url=img.get("page_url"),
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
    img = acceptable_image_url(meta["url"], meta["width"], meta["height"])
    if not img:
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


async def _wiki_get(params: dict) -> dict:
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
                resp = await client.get(WIKI_API, params=query)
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


async def _wiki_image(item: dict, alt: str, cities: list[str]) -> dict | None:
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
        if not _mentions_place(context, cities):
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
            "|AttributionRequired|UsageTerms",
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
    meta = _commons_meta(info)
    if _str(str(meta.get("NonFree") or "")).lower() in ("true", "1", "yes"):
        return None
    licence = _strip_html(meta.get("LicenseShortName"), 80)
    if not licence:
        return None  # never show a file whose licence we can't state
    artist = _strip_html(meta.get("Artist")) or _strip_html(meta.get("Credit"))
    attribution = f"{artist} / Wikimedia Commons" if artist else "Wikimedia Commons"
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


async def _ddg_images(query: str) -> list[dict]:
    """Real image results from DuckDuckGo for ``query`` (no API key).

    Runs the blocking ``ddgs`` call in a thread and normalises each hit to the
    ``images_results`` shape the picker reads (``original`` url, ``link`` source
    page, ``source`` site, ``original_width/height``, ``title``). An empty list
    is a real "nothing found" (cacheable); a network/rate-limit failure raises
    ``_Transient`` so the item is retried, never cached as "no image"."""

    def _run() -> list[dict]:
        from ddgs import DDGS

        return list(
            DDGS().images(query, safesearch="on", max_results=DDG_IMAGE_RESULTS)
        )

    try:
        raw = await asyncio.wait_for(asyncio.to_thread(_run), SEARCH_TIMEOUT_S)
    except (TimeoutError, Exception) as exc:  # noqa: BLE001 — treat all as transient
        raise _Transient(type(exc).__name__) from exc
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


def _search_image_url(entry: dict) -> str | None:
    for key in ("original", "image", "original_image", "source"):
        url = acceptable_image_url(
            entry.get(key), entry.get("original_width"), entry.get("original_height")
        )
        if url:
            return url
    return None


def _pick_search_image(
    results: Any, alt: str, cities: list[str], item_domain: str
) -> dict | None:
    """First acceptable image from a provider's ``images_results``: a safe photo
    whose host is reputable or the listing's own, or whose title names the item
    (so a generic search never attaches an unrelated picture)."""
    if not isinstance(results, list):
        return None
    for entry in results[:20]:
        if not isinstance(entry, dict):
            continue
        img_url = _search_image_url(entry)
        if not img_url:
            continue
        page_link = _str(entry.get("link")) or _str(entry.get("source_url"))
        page_host = (urlsplit(page_link).hostname or "").lower() if page_link else ""
        img_host = (urlsplit(img_url).hostname or "").lower()
        hosts = [h for h in (page_host, img_host) if h]
        reputable = any(_host_in(h, _REPUTABLE_IMAGE_HOSTS) for h in hosts)
        own = bool(item_domain) and any(_base_domain(h) == item_domain for h in hosts)
        title = _str(entry.get("title"))
        titled = bool(title) and name_matches(alt, title, cities)
        if not (reputable or own or titled):
            continue
        site = _str(entry.get("source")) or (page_host or img_host).removeprefix("www.")
        page_url = page_link if page_link.startswith(("https://", "http://")) else None
        return _image(
            img_url, "search", alt, attribution=site or None, page_url=page_url
        )
    return None


async def _search_image(
    item: dict,
    alt: str,
    cities: list[str],
    item_url: str | None,
    sem: asyncio.Semaphore,
) -> dict | None:
    """Real web image search for ordinary listings: DuckDuckGo first (keyless),
    then SerpAPI Google Images (only with a key); the first acceptable hit wins,
    kept as a ``search`` image with its page link + attribution."""
    query = f"{alt} {cities[0]}".strip() if cities else alt
    if not query:
        return None
    item_domain = _base_domain(urlsplit(item_url).hostname or "") if item_url else ""
    providers: list[ImageSearcher] = [
        _ddg_image_search or _ddg_images,
        _image_search or _serp_google_images,
    ]
    transient: _Transient | None = None
    async with sem:
        for provider in providers:
            try:
                results = await provider(query[:200])
            except _Transient as exc:  # one provider flaked; still try the next
                transient = exc
                continue
            pick = _pick_search_image(results, alt, cities, item_domain)
            if pick:
                return pick
    if transient is not None:
        raise transient  # all providers that ran flaked → retry, don't cache
    return None


async def _default_rest_fetch(url: str) -> link_fetch.FetchedPage:
    host = (urlsplit(url).hostname or "").lower()
    if not _host_in(host, _REST_ALLOWED_HOSTS):
        raise link_fetch.LinkFetchError("blocked_address", "host not allowed")
    return await link_fetch.fetch_url(url, accept=link_fetch.JSON_TYPES)


async def _wiki_rest_image(item: dict, alt: str, cities: list[str]) -> dict | None:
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
    if not _mentions_place(context, cities):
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


# ── Per item, per section ────────────────────────────────────────────────────


def _item_url(section: str, item: dict) -> str | None:
    for key in _URL_FIELDS.get(section, ()):
        value = _str(item.get(key))
        if value:
            return value
    return None


async def _lookup(
    section: str,
    item: dict,
    dests: list[str],
    page_sem: asyncio.Semaphore,
    search_sem: asyncio.Semaphore,
) -> dict | None:
    alt = _str(item.get("name"))
    existing = _existing_image(item, alt)
    if existing:
        return existing
    cities = _city_names(item, dests)
    url = _item_url(section, item)
    key = (section, _fold(alt).lower(), tuple(c.lower() for c in cities), url or "")
    cached = _cache.get(key)
    if cached is not None:
        return None if cached is _NONE else dict(cached)

    exclude = list(dict.fromkeys([*cities, *dests]))
    steps: list[Callable[[], Awaitable[dict | None]]] = []
    og = (
        (lambda: _og_image(item, url, alt, exclude, page_sem))
        if url and is_item_page(url)
        else None
    )
    wiki = lambda: _wiki_image(item, alt, cities)  # noqa: E731
    # Real web image search is a LAST resort, after the licensed / own-page
    # sources above have each had their turn and found nothing.
    search = lambda: _search_image(item, alt, cities, url, search_sem)  # noqa: E731
    if section == "places_to_see":
        rest = lambda: _wiki_rest_image(item, alt, cities)  # noqa: E731
        steps = [wiki, og, search, rest]
    else:
        steps = [og, wiki, search]

    transient = False
    result: dict | None = None
    for step in steps:
        if step is None:
            continue
        try:
            result = await step()
        except _Transient as exc:
            transient = True
            logger.info("item_images: %s lookup deferred (%s)", section, exc)
            continue
        if result:
            break
    if result or not transient:
        _cache[key] = dict(result) if result else _NONE
    return result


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


async def attach_images(section: str, data: dict, request: Any = None) -> dict:
    """See the module docstring. Never raises; returns ``data`` itself when
    there is nothing to do."""
    try:
        if not getattr(settings, "item_images_enabled", True):
            return data
        if section not in IMAGE_SECTIONS or not isinstance(data, dict):
            return data
        if data.get("error"):
            return data
        results = data.get("results")
        if not isinstance(results, list) or not results:
            return data
        dests = _destinations(request)
        page_sem = asyncio.Semaphore(PAGE_CONCURRENCY)
        search_sem = asyncio.Semaphore(SEARCH_CONCURRENCY)
        tasks: dict[asyncio.Task, int] = {}
        names: dict[int, str] = {}
        for idx, item in enumerate(results):
            if len(tasks) >= MAX_ITEMS:
                break
            if not isinstance(item, dict) or not _str(item.get("name")):
                continue
            names[idx] = _str(item.get("name"))
            task = asyncio.create_task(
                _lookup(section, item, dests, page_sem, search_sem)
            )
            tasks[task] = idx
        if not tasks:
            return data
        done, pending = await asyncio.wait(tasks, timeout=SECTION_BUDGET_S)
        for task in pending:
            task.cancel()
        if pending:
            await asyncio.gather(*pending, return_exceptions=True)
            logger.info(
                "item_images: %s budget hit, %d item(s) without image",
                section,
                len(pending),
            )
        images: dict[int, dict] = {}
        for task in done:
            if task.cancelled() or task.exception() is not None:
                if not task.cancelled():
                    logger.warning(
                        "item_images: %s lookup failed: %r", section, task.exception()
                    )
                continue
            img = task.result()
            if img:
                images[tasks[task]] = img
        _drop_shared_og(images, names)
        new_results = []
        for idx, item in enumerate(results):
            if isinstance(item, dict) and idx in names:
                copy = dict(item)
                if idx in images:
                    copy["image"] = images[idx]
                else:
                    copy.pop("image", None)
                new_results.append(copy)
            else:
                new_results.append(item)
        out = dict(data)
        out["results"] = new_results
        logger.info(
            "item_images: %s %d/%d item(s) with image",
            section,
            len(images),
            len(names),
        )
        return out
    except Exception:  # noqa: BLE001 — enrichment must never break a section
        logger.exception("item_images: %s failed; section unchanged", section)
        return data


def clear_cache() -> None:
    """Forget cached lookups (tests, admin)."""
    _cache.clear()
