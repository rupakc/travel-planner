"""Free walking tour providers — pure parsers and city helpers.

Turns the HTML of a provider's city page into normalized tour dicts. No I/O.
"""

from __future__ import annotations

import asyncio
import copy
import json
import logging
import math
import re
import unicodedata
import urllib.parse
import warnings
from collections.abc import Callable
from typing import Any

import httpx
from bs4 import BeautifulSoup, MarkupResemblesLocatorWarning
from cachetools import TTLCache
from ddgs import DDGS

from app.core.cache import get_cache
from app.services import link_fetch

logger = logging.getLogger(__name__)

_TIP_NOTE = "Free · tip-based"
_PWYW_NOTE = "Pay what you wish"
_MAX_TOURS = 10

PROVIDERS: dict[str, dict[str, Any]] = {
    "guruwalk": {
        "name": "GuruWalk",
        "domain": "guruwalk.com",
        "city_url": lambda slug: f"https://www.guruwalk.com/{slug}",
        "price_note": _TIP_NOTE,
    },
    "freetour": {
        "name": "FreeTour.com",
        "domain": "freetour.com",
        "city_url": lambda slug: f"https://www.freetour.com/{slug}",
        "price_note": _TIP_NOTE,
    },
    "freewalkingtour": {
        "name": "FreeWalkingTour.com",
        "domain": "freewalkingtour.com",
        "city_url": lambda slug: f"https://freewalkingtour.com/{slug}/",
        "price_note": _PWYW_NOTE,
    },
    "sandemans": {
        "name": "SANDEMANs NewEurope",
        "domain": "neweuropetours.eu",
        "city_url": lambda slug: (
            f"https://www.neweuropetours.eu/sandemans-tours/{slug}/"
        ),
        "price_note": _TIP_NOTE,
    },
}


def city_slug(city: str) -> str:
    ascii_city = unicodedata.normalize("NFKD", city).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", ascii_city.lower()).strip("-")


def split_city_country(destination: str) -> tuple[str, str | None]:
    text = re.sub(r"\s*\([A-Za-z]{3}\)\s*$", "", destination.strip())
    city, sep, country = text.partition(",")
    return city.strip(), (country.strip() or None) if sep else None


def _host_ok(url: str, domain: str) -> bool:
    try:
        parsed = urllib.parse.urlparse(url)
        host = (parsed.hostname or "").lower()
        return parsed.scheme in ("http", "https") and (
            host == domain or host.endswith(f".{domain}")
        )
    except ValueError:
        return False


def _num(value: Any, cast: Callable[[Any], Any]) -> Any:
    """Cast ``value``; None for missing, invalid or non-finite numbers."""
    if value is None:
        return None
    try:
        result = cast(value)
    except (TypeError, ValueError, OverflowError):
        return None
    if isinstance(result, float) and not math.isfinite(result):
        return None
    return result


def _rating_5(agg: dict) -> float | None:
    """Rating on a 5-point scale (FreeTour.com reports out of 10)."""
    value = _num(agg.get("ratingValue"), float)
    if value is None:
        return None
    best = _num(agg.get("bestRating"), float)
    if best and best > 5:
        value = value * 5 / best
    if not 0 <= value <= 5:
        return None
    return round(value, 2)


def _tour(
    provider_key: str,
    slug: str,
    city: str,
    n: int,
    *,
    name: str,
    url: str,
    image_url: str | None = None,
    description: str | None = None,
    rating: float | None = None,
    review_count: int | None = None,
    duration: str | None = None,
) -> dict:
    provider = PROVIDERS[provider_key]
    return {
        "id": f"{provider_key}-{slug}-{n}",
        "name": name,
        "provider": provider["name"],
        "provider_key": provider_key,
        "url": url,
        "image_url": image_url,
        "description": description,
        "rating": rating,
        "review_count": review_count,
        "duration": duration,
        "price_note": provider["price_note"],
        "city": city,
        "reason": None,
        "top_pick": False,
    }


# ---------------------------------------------------------------------------
# Provider text cleaning — complete text, never truncated
# ---------------------------------------------------------------------------

_TAG_RE = re.compile(r"</?[a-zA-Z][^<>]*>")
_BLOCK_TAGS = (
    "p",
    "div",
    "li",
    "ul",
    "ol",
    "h1",
    "h2",
    "h3",
    "h4",
    "h5",
    "h6",
    "section",
    "article",
    "blockquote",
    "tr",
    "table",
)
_INVISIBLE_RE = re.compile("[\u200b\u200c\u200d\u2060\ufeff\u00ad]")
_SPACES_RE = re.compile(r"[^\S\n]+")
_MANY_NEWLINES_RE = re.compile(r"\n{3,}")
# "Read more" / "Show more" link text left at the end of a teaser.
_READ_MORE_RE = re.compile(
    r"\s*[\[(]?\b(?:read|show|see|view)\s+(?:more|less|all|full\s+description)\b"
    r"[\])]?\s*[.…>»]*\s*$",
    re.I,
)
_ELLIPSIS_END_RE = re.compile(r"(?:\.{3,}|…)\s*$")
# "।" ends a sentence in Hindi and Bengali.
_TERMINAL_END_RE = re.compile(r"[.!?。！？।\"'”’»)\]]\s*$")
# A sentence end inside a text: Latin marks need a space (or the end) after
# them, so "4.5" and "guruwalk.com" are not sentence ends; CJK marks do not.
_SENTENCE_END_RE = re.compile(
    r"(?:[.!?।](?=[\"'”’»)\]]*(?:\s|$))|[。！？])[\"'”’»)\]]*"
)
# A full stop after one of these is not a sentence end.
_ABBREVIATIONS = frozenset(
    "st mr mrs ms dr prof sr jr vs etc approx no av ave mt ft e.g i.e a.m p.m".split()
)
# A text with no closing mark counts as cut off only from this length on: a
# short unpunctuated line ("Free tour of the old town") is a whole line, while
# sites cut their meta descriptions mid-sentence at about 150-160 characters.
_CUT_MIN_CHARS = 120
# The shortest text worth showing as a description.
_MIN_ABOUT_CHARS = 40


def _html_to_text(value: str) -> str:
    with warnings.catch_warnings():
        # Plain text that looks like a URL or file name is still just text.
        warnings.simplefilter("ignore", MarkupResemblesLocatorWarning)
        soup = BeautifulSoup(value, "html.parser")
    for br in soup.find_all("br"):
        br.replace_with("\n")
    for tag in soup.find_all(_BLOCK_TAGS):
        tag.insert_after("\n\n")
    return soup.get_text()


def clean_text(value: Any) -> str | None:
    """Provider text as plain text: HTML stripped (also HTML-escaped HTML),
    entities decoded, whitespace normalised, paragraph breaks kept, trailing
    "Read more" link text dropped. NEVER shortened: every word the provider
    wrote is kept. None when nothing is left."""
    if not isinstance(value, str):
        return None
    text = value
    # JSON-LD often carries HTML, sometimes HTML-escaped HTML: two passes.
    for _ in range(2):
        if "<" in text or "&" in text:
            text = _html_to_text(text)
    text = _INVISIBLE_RE.sub("", text.replace("\r\n", "\n").replace("\r", "\n"))
    lines = [_SPACES_RE.sub(" ", line).strip() for line in text.split("\n")]
    text = _MANY_NEWLINES_RE.sub("\n\n", "\n".join(lines)).strip()
    text = _READ_MORE_RE.sub("", text).strip()
    return text or None


def _without_decoration(text: str) -> str:
    """``text`` without trailing spaces, emoji and other symbols, so a
    description that ends "… see you there! 🎉" still ends on its "!"."""
    end = len(text)
    while end and (
        text[end - 1].isspace()
        or unicodedata.category(text[end - 1]) in ("So", "Sk", "Mn", "Me", "Cf", "Cn")
    ):
        end -= 1
    return text[:end]


def looks_truncated(text: str | None) -> bool:
    """True when a listing description is missing or may be a cut-off teaser
    (broad on purpose: it only decides whether the tour's own page is read)."""
    if not text:
        return True
    if _ELLIPSIS_END_RE.search(text):
        return True
    return not _TERMINAL_END_RE.search(_without_decoration(text))


def is_cut_off(text: str | None) -> bool:
    """True when provider text plainly stops before its end. Stricter than
    ``looks_truncated`` (this decides what we tell the traveller): either the
    text ends in an ellipsis, or it ends without a closing mark AND an earlier
    complete sentence exists — so a single whole sentence with no full stop
    ("Free tour of the old town", a long one-line description) is NOT cut off.
    """
    if not text or not text.strip():
        return False
    if _ELLIPSIS_END_RE.search(text):
        return True
    core = _without_decoration(text)
    # A complete sentence followed by unterminated text is a cut-off tail; a
    # single sentence with no closing mark is a whole line, not a truncation.
    ends = [
        m.end()
        for m in _SENTENCE_END_RE.finditer(core)
        if not _is_abbreviation(core[: m.end()])
    ]
    return bool(ends) and core[ends[-1] :].strip() != ""


def _is_abbreviation(head: str) -> bool:
    words = head.split()
    last = words[-1].rstrip("\"'”’»)]") if words else ""
    if not last.endswith("."):
        return False
    stem = last[:-1].lstrip("(\"'“‘«").casefold()
    return stem in _ABBREVIATIONS or (len(stem) == 1 and stem.isalpha())


def complete_sentences(text: str | None) -> str | None:
    """``text`` up to the end of its last complete sentence: the unfinished
    tail and any trailing ellipsis are dropped, nothing is added. None when
    less than ``_MIN_ABOUT_CHARS`` of complete sentences is left."""
    if not text:
        return None
    body = _ELLIPSIS_END_RE.sub("", text).rstrip()
    # "…the sea...." is a full stop followed by an ellipsis: keep the stop.
    if re.search(r"\.{4,}\s*$", text):
        body += "."
    for match in reversed(list(_SENTENCE_END_RE.finditer(body))):
        head = body[: match.end()]
        if _is_abbreviation(head):
            continue
        return head if len(head) >= _MIN_ABOUT_CHARS else None
    return None


def presentable(text: str) -> str:
    """Provider text as it is shown. Complete text is returned unchanged. Cut-off
    text ends at its last complete sentence, with no "…". When not even one
    sentence is complete the text stays exactly as the provider wrote it: we
    never add an ellipsis of our own and never drop the only words we have."""
    if not is_cut_off(text):
        return text
    return complete_sentences(text) or text


def _comparable(text: str) -> str:
    return " ".join(_ELLIPSIS_END_RE.sub("", text).split()).casefold()


def _iter_events(node: Any):
    if isinstance(node, list):
        for item in node:
            yield from _iter_events(item)
    elif isinstance(node, dict):
        types = node.get("@type")
        if types == "Event" or (isinstance(types, list) and "Event" in types):
            yield node
        for value in node.values():
            if isinstance(value, (list, dict)):
                yield from _iter_events(value)


def _first_str(value: Any) -> str | None:
    if isinstance(value, list):
        value = value[0] if value else None
    if isinstance(value, dict):
        value = value.get("url")
    return value.strip() if isinstance(value, str) and value.strip() else None


def parse_jsonld_tours(html: str, provider_key: str, city: str) -> list[dict]:
    try:
        domain = PROVIDERS[provider_key]["domain"]
        slug = city_slug(city)
        soup = BeautifulSoup(html, "html.parser")
        tours: list[dict] = []
        seen: set[str] = set()
        for script in soup.find_all("script", type="application/ld+json"):
            try:
                data = json.loads(script.string or script.get_text())
            except ValueError:
                continue
            for ev in _iter_events(data):
                url = _first_str(ev.get("url"))
                name = _first_str(ev.get("name"))
                if not url or not name or url in seen or not _host_ok(url, domain):
                    continue
                seen.add(url)
                agg = ev.get("aggregateRating")
                agg = agg if isinstance(agg, dict) else {}
                tours.append(
                    _tour(
                        provider_key,
                        slug,
                        city,
                        len(tours),
                        name=name,
                        url=url,
                        image_url=_first_str(ev.get("image")),
                        description=clean_text(_first_str(ev.get("description"))),
                        rating=_rating_5(agg),
                        review_count=_num(agg.get("reviewCount"), int),
                    )
                )
                if len(tours) >= _MAX_TOURS:
                    return tours
        return tours
    except Exception:
        logger.warning("parse_jsonld_tours failed", exc_info=True)
        return []


_RATING_RE = re.compile(r"(\d\.\d)\s+(\d+)\s+reviews?", re.I)
_DURATION_RE = re.compile(r"\b(\d+h(?:\s*\d+m)?|\d+m)\b")


def parse_freewalkingtour(html: str, slug: str, city: str) -> list[dict]:
    try:
        domain = PROVIDERS["freewalkingtour"]["domain"]
        base = PROVIDERS["freewalkingtour"]["city_url"](slug)
        soup = BeautifulSoup(html, "html.parser")
        tours: list[dict] = []
        seen: set[str] = set()
        for card in soup.select("a.relative.block.h-full"):
            text = " ".join(card.get_text(" ").split())
            if _PWYW_NOTE.lower() not in text.lower():
                continue
            href = card.get("href")
            url = urllib.parse.urljoin(base, href) if isinstance(href, str) else ""
            if not url or url in seen or not _host_ok(url, domain):
                continue
            rating_m = _RATING_RE.search(text)
            dur_m = _DURATION_RE.search(text[rating_m.end() :] if rating_m else text)
            name_part = (
                text[: rating_m.start()]
                if rating_m
                else re.split(r"\bBook now\b", text)[0]
            )
            name = re.sub(_PWYW_NOTE, "", name_part, flags=re.I).strip()
            # Cards show a "+N" extra-languages badge before the title.
            name = re.sub(r"^\+\d+\s+", "", name)
            if not name:
                continue
            img = card.find("img")
            src = img.get("src") if img else None
            image_url = (
                urllib.parse.urljoin(base, src)
                if isinstance(src, str) and src
                else None
            )
            seen.add(url)
            tours.append(
                _tour(
                    "freewalkingtour",
                    slug,
                    city,
                    len(tours),
                    name=name,
                    url=url,
                    image_url=image_url,
                    rating=float(rating_m.group(1)) if rating_m else None,
                    review_count=int(rating_m.group(2)) if rating_m else None,
                    duration=dur_m.group(1) if dur_m else None,
                )
            )
            if len(tours) >= _MAX_TOURS:
                break
        return tours
    except Exception:
        logger.warning("parse_freewalkingtour failed", exc_info=True)
        return []


def parse_sandemans(html: str, slug: str, city: str) -> list[dict]:
    try:
        domain = PROVIDERS["sandemans"]["domain"]
        base = PROVIDERS["sandemans"]["city_url"](slug)
        soup = BeautifulSoup(html, "html.parser")
        tours: list[dict] = []
        seen: set[str] = set()
        for a in soup.find_all("a", href=True):
            href = a["href"]
            if f"/sandemans-tours/{slug}/" not in href:
                continue
            url = urllib.parse.urljoin(base, href)
            name = " ".join(a.get_text(" ").split())
            if (
                url == base
                or url in seen
                or not name
                or not re.search(r"\bfree\b", name, re.I)
                or not _host_ok(url, domain)
            ):
                continue
            seen.add(url)
            tours.append(_tour("sandemans", slug, city, len(tours), name=name, url=url))
            if len(tours) >= _MAX_TOURS:
                break
        return tours
    except Exception:
        logger.warning("parse_sandemans failed", exc_info=True)
        return []


# ---------------------------------------------------------------------------
# Crawler — one request per provider per city, in parallel, cached
# ---------------------------------------------------------------------------

_USER_AGENT = (
    "VoyagerTravelPlanner/1.0 (trip-planning assistant; "
    "fetches city tour listings on behalf of a user)"
)
_FETCH_TIMEOUT = 12.0
_HEADERS = {"User-Agent": _USER_AGENT}
_DISCOVERY_PROVIDERS = ("guruwalk", "freetour")
# Total budget for one city's crawl (all providers, including discovery).
_CITY_CRAWL_CAP = 15.0
# One-segment paths on the discovery sites that are never city pages.
_DENIED_SLUGS = frozenset(
    {
        "search",
        "blog",
        "about",
        "help",
        "login",
        "signup",
        "free-tours",
        "ft",
        "en",
        "es",
        "de",
        "fr",
        "it",
        "pt",
        "nl",
        "pl",
    }
)


def _ddgs_search(query: str, max_results: int) -> list:
    """Blocking DuckDuckGo search — each call gets its own DDGS instance."""
    return list(DDGS().text(query, max_results=max_results))


def _discovered_slug(url: str, provider_key: str) -> str | None:
    """The slug of a discovered city-page URL, or None if it isn't one."""
    domain = PROVIDERS[provider_key]["domain"]
    m = re.match(rf"^https://www\.{re.escape(domain)}/([a-z0-9-]+)/?$", url)
    if not m:
        return None
    slug = m.group(1)
    if len(slug) == 2 or slug in _DENIED_SLUGS:
        return None
    return slug


def _slug_matches_city(slug: str, city: str) -> bool:
    """True if the slug shares a "-" token with the city's slug.

    Cities without a Latin slug can't be checked here (see ``_page_locality_ok``).
    """
    wanted = city_slug(city)
    if not wanted:
        return True
    return bool(set(slug.split("-")) & set(wanted.split("-")))


def _page_locality_ok(html: str, city: str) -> bool:
    """True if any JSON-LD event's addressLocality equals ``city``."""
    want = city.strip().casefold()
    try:
        soup = BeautifulSoup(html, "html.parser")
        for script in soup.find_all("script", type="application/ld+json"):
            try:
                data = json.loads(script.string or script.get_text())
            except ValueError:
                continue
            for ev in _iter_events(data):
                loc = ev.get("location")
                for place in loc if isinstance(loc, list) else [loc]:
                    addr = place.get("address") if isinstance(place, dict) else None
                    locality = (
                        addr.get("addressLocality") if isinstance(addr, dict) else None
                    )
                    if (
                        isinstance(locality, str)
                        and locality.strip().casefold() == want
                    ):
                        return True
    except Exception:
        logger.warning("walking-tour locality check failed", exc_info=True)
    return False


async def _discover_city_url(provider_key: str, city: str) -> str | None:
    """Find a provider's city page via web search when the guessed slug 404s."""
    domain = PROVIDERS[provider_key]["domain"]
    query = f"site:{domain} {city} free walking tour"
    try:
        results = await asyncio.get_running_loop().run_in_executor(
            None, _ddgs_search, query, 5
        )
    except Exception:
        logger.warning("walking-tour discovery failed for %s", query, exc_info=True)
        return None
    for result in results:
        href = result.get("href") if isinstance(result, dict) else None
        if not isinstance(href, str):
            continue
        slug = _discovered_slug(href, provider_key)
        if slug and _slug_matches_city(slug, city):
            return href
    return None


def _parse_provider(provider_key: str, html: str, slug: str, city: str) -> list[dict]:
    if provider_key == "freewalkingtour":
        return parse_freewalkingtour(html, slug, city)
    if provider_key == "sandemans":
        return parse_sandemans(html, slug, city)
    return parse_jsonld_tours(html, provider_key, city)


def _source(provider_key: str, city: str, url: str, count: int, status: str) -> dict:
    return {
        "provider": PROVIDERS[provider_key]["name"],
        "provider_key": provider_key,
        "city": city,
        "url": url,
        "count": count,
        "status": status,
    }


async def _get(
    client: httpx.AsyncClient, provider_key: str, url: str
) -> httpx.Response:
    resp = await client.get(url, headers=_HEADERS, timeout=_FETCH_TIMEOUT)
    if resp.status_code == 404:
        logger.debug("walking-tour %s: 404 for %s", provider_key, url)
    elif resp.status_code != 200:
        # 403/429/5xx usually mean we're being blocked or rate limited.
        logger.warning(
            "walking-tour %s: HTTP %s for %s", provider_key, resp.status_code, url
        )
    return resp


async def _fetch_provider(
    client: httpx.AsyncClient, provider_key: str, city: str, slug: str
) -> tuple[list[dict], dict]:
    # An empty slug (non-ASCII city) must never build a provider root URL.
    url = PROVIDERS[provider_key]["city_url"](slug) if slug else ""
    cache = get_cache()
    if slug:
        cached = cache.get(f"walking_tours:{provider_key}:{slug}")
        if cached is not None:
            cached_url, cached_tours = cached
            tours = copy.deepcopy(cached_tours)
            for tour in tours:
                tour["city"] = city
            return tours, _source(provider_key, city, cached_url, len(tours), "ok")
    try:
        resp = None
        needs_locality = False
        if url:
            resp = await _get(client, provider_key, url)
        if (resp is None or resp.status_code != 200) and (
            provider_key in _DISCOVERY_PROVIDERS
        ):
            found = await _discover_city_url(provider_key, city)
            found_slug = _discovered_slug(found, provider_key) if found else None
            if (
                found
                and found != url
                and found_slug
                and _slug_matches_city(found_slug, city)
            ):
                url = found
                needs_locality = not slug
                slug = slug or found_slug
                resp = await _get(client, provider_key, url)
        if resp is None or resp.status_code != 200:
            return [], _source(provider_key, city, url, 0, "none")
        if needs_locality and not _page_locality_ok(resp.text, city):
            logger.info(
                "walking-tour discovery for %s: %s is not %s", provider_key, url, city
            )
            return [], _source(provider_key, city, url, 0, "none")
        tours = _parse_provider(provider_key, resp.text, slug, city)
    except Exception:
        logger.warning("walking-tour fetch failed for %s", provider_key, exc_info=True)
        return [], _source(provider_key, city, url, 0, "error")
    if not tours:
        return [], _source(provider_key, city, url, 0, "none")
    cache[f"walking_tours:{provider_key}:{slug}"] = (url, copy.deepcopy(tours))
    return tours, _source(provider_key, city, url, len(tours), "ok")


async def fetch_city_tours(
    city: str, *, client: httpx.AsyncClient | None = None
) -> tuple[list[dict], list[dict]]:
    """Fetch free walking tours for a city from all providers in parallel.

    Returns ``(tours, sources)``; ``sources`` has one entry per provider.
    """
    slug = city_slug(city)
    own_client = client is None
    if client is None:
        client = httpx.AsyncClient(follow_redirects=True)
    tasks = {
        key: asyncio.create_task(_fetch_provider(client, key, city, slug))
        for key in PROVIDERS
    }
    try:
        # Cap the whole city crawl (discovery included). Providers still
        # running are cancelled before they can cache anything.
        _, pending = await asyncio.wait(tasks.values(), timeout=_CITY_CRAWL_CAP)
        for task in pending:
            task.cancel()
        if pending:
            await asyncio.gather(*pending, return_exceptions=True)
            logger.warning(
                "walking-tour crawl for %s hit the %ss cap", city, _CITY_CRAWL_CAP
            )
    finally:
        for task in tasks.values():
            task.cancel()
        if own_client:
            await client.aclose()
    results = []
    for key, task in tasks.items():
        if task.cancelled() or task.exception() is not None:
            url = PROVIDERS[key]["city_url"](slug) if slug else ""
            results.append(([], _source(key, city, url, 0, "error")))
        else:
            results.append(task.result())
    return [t for ts, _ in results for t in ts], [src for _, src in results]


# ---------------------------------------------------------------------------
# Tour detail pages — the complete "About" text when the listing has a teaser
# ---------------------------------------------------------------------------

# Only the tours actually shown are enriched (at most 8 per city), a few at a
# time, inside one overall budget, each page once per cache TTL: polite.
_DETAIL_CONCURRENCY = 3
_DETAIL_BUDGET = 12.0
_DETAIL_MAX_TOURS = 24
_DETAIL_MIN_CHARS = _MIN_ABOUT_CHARS
# A larger block is a page wrapper, not a description.
_DETAIL_MAX_CHARS = 12_000
_DETAIL_LD_TYPES = frozenset(
    {"Event", "Product", "TouristTrip", "Trip", "Tour", "TouristAttraction", "Service"}
)
_DETAIL_CLASS_RE = re.compile(
    r"(?:^|[-_\s])(?:description|about|overview|summary)(?:$|[-_\s])", re.I
)
_DETAIL_SKIP_RE = re.compile(
    r"footer|header|nav|cookie|newsletter|review|rating|comment|author|guide|"
    r"host|meeting|related|similar|breadcrumb|modal|faq|policy|company",
    re.I,
)
_DETAIL_SKIP_PARENTS = ("footer", "nav", "header", "aside", "form")
# Other tours' teasers live in cards, carousels and lists of related tours.
_DETAIL_SKIP_ANCESTOR_RE = re.compile(
    r"related|similar|recommend|other-tours|more-tours|card|carousel|slider|swiper|"
    r"review|footer|cookie|modal",
    re.I,
)
# Detail pages get their own cache so up to 24 pages per search never evict
# search results from the shared cache; a tour's text changes rarely.
_DETAIL_CACHE: TTLCache = TTLCache(maxsize=1024, ttl=6 * 3600)


def clear_detail_cache() -> None:
    _DETAIL_CACHE.clear()


def _ld_nodes(node: Any, depth: int = 0):
    if depth > 8:
        return
    if isinstance(node, list):
        for item in node:
            yield from _ld_nodes(item, depth + 1)
    elif isinstance(node, dict):
        yield node
        for value in node.values():
            if isinstance(value, (list, dict)):
                yield from _ld_nodes(value, depth + 1)


def _ld_types(node: dict) -> set[str]:
    types = node.get("@type")
    if isinstance(types, str):
        return {types}
    return (
        {t for t in types if isinstance(t, str)} if isinstance(types, list) else set()
    )


def _attr_text(el: Any) -> str:
    classes = el.get("class") or []
    if isinstance(classes, str):
        classes = [classes]
    return " ".join([str(el.get("id") or ""), *map(str, classes)])


def _url_path(url: Any) -> str:
    try:
        return urllib.parse.urlparse(str(url)).path.rstrip("/").casefold()
    except ValueError:
        return ""


def _ld_matches(node: dict, tour: dict | None) -> bool:
    if not tour:
        return False
    url, name = _first_str(node.get("url")), _first_str(node.get("name"))
    if url and _url_path(url) and _url_path(url) == _url_path(tour.get("url")):
        return True
    want = " ".join(str(tour.get("name") or "").split()).casefold()
    return bool(name and want and " ".join(name.split()).casefold() == want)


def _ld_descriptions(soup: BeautifulSoup, tour: dict | None) -> list[str]:
    """JSON-LD descriptions of THIS tour. With several tour-like nodes (a page
    that also lists other tours), only one naming this tour's URL or name."""
    nodes: list[dict] = []
    for script in soup.find_all("script", type="application/ld+json"):
        try:
            data = json.loads(script.string or script.get_text())
        except ValueError:
            continue
        nodes += [
            n
            for n in _ld_nodes(data)
            if _ld_types(n) & _DETAIL_LD_TYPES and _first_str(n.get("description"))
        ]
    if len(nodes) > 1:
        nodes = [n for n in nodes if _ld_matches(n, tour)]
    return [t for n in nodes if (t := clean_text(_first_str(n.get("description"))))]


def _in_skipped_block(el: Any) -> bool:
    if el.find_parent(_DETAIL_SKIP_PARENTS):
        return True
    return any(
        _DETAIL_SKIP_ANCESTOR_RE.search(_attr_text(p))
        for p in el.parents
        if getattr(p, "attrs", None) is not None
        and p.name not in ("[document]", "html", "body")
    )


# Keys that hold a tour's long text in a page's embedded JSON state.
_STATE_KEY_RE = re.compile(
    r"^(?:(?:long|full|short|tour|meta)[-_]?)?"
    r"(?:description|about|overview|summary|body|content|details?)"
    r"(?:[-_]?(?:html|text|long|full))?$",
    re.I,
)
_STATE_NAME_KEYS = ("name", "title", "tour_name", "tourName", "headline")
_STATE_MAX_NODES = 20_000
# How much of the listing teaser must open a text for it to be the same text.
_STEM_CHARS = 80
_STEM_MIN_CHARS = 30
_INLINE_TAGS = frozenset(
    {"span", "strong", "em", "b", "i", "u", "small", "a", "mark", "font"}
)
# A wrapper made only of these holds one running text (a description split
# into paragraphs), not a page section with other things in it.
_TEXT_ONLY_TAGS = _INLINE_TAGS | {"p", "br", "ul", "ol", "li"}


def _teaser_stem(tour: dict | None) -> str:
    """The start of the tour's listing teaser, to recognise the same text
    elsewhere on its page ("" when there is no usable teaser)."""
    desc = tour.get("description") if tour else None
    if not isinstance(desc, str):
        return ""
    stem = _comparable(desc)[:_STEM_CHARS]
    # A cut-off teaser may end mid-word: the last word is not compared.
    if len(_comparable(desc)) <= _STEM_CHARS and is_cut_off(desc) and " " in stem:
        stem = stem.rsplit(" ", 1)[0]
    return stem if len(stem) >= _STEM_MIN_CHARS else ""


def _same_name(value: Any, tour: dict | None) -> bool:
    want = " ".join(str((tour or {}).get("name") or "").split()).casefold()
    return bool(
        want and isinstance(value, str) and " ".join(value.split()).casefold() == want
    )


def _state_descriptions(soup: BeautifulSoup, tour: dict | None) -> list[str]:
    """Long texts in the page's embedded JSON state (``__NEXT_DATA__`` and
    other ``application/json`` scripts), where script-rendered sites keep the
    whole description. A text counts only when it is plainly THIS tour's: it
    opens with the listing teaser, or sits beside this tour's exact name."""
    stem = _teaser_stem(tour)
    found: list[str] = []
    budget = _STATE_MAX_NODES
    for script in soup.find_all("script", type="application/json"):
        try:
            data = json.loads(script.string or script.get_text())
        except ValueError:
            continue
        for node in _ld_nodes(data):
            budget -= 1
            if budget < 0:
                return found
            named = any(_same_name(node.get(k), tour) for k in _STATE_NAME_KEYS)
            for key, value in node.items():
                if not isinstance(value, str) or not _STATE_KEY_RE.match(str(key)):
                    continue
                if len(value) < _DETAIL_MIN_CHARS or len(value) > 4 * _DETAIL_MAX_CHARS:
                    continue
                text = clean_text(value)
                if not text or len(text) > _DETAIL_MAX_CHARS:
                    continue
                if named or (stem and _comparable(text).startswith(stem)):
                    found.append(text)
    return found


def _block_text(el: Any) -> str | None:
    blocks = el.find_all(["p", "li"])
    if blocks and el.name not in ("p", "li"):
        raw = "\n\n".join(b.get_text(" ") for b in blocks)
    else:
        raw = el.get_text(" ")
    return clean_text(raw)


def _teaser_continuations(soup: BeautifulSoup, tour: dict | None) -> list[str]:
    """The on-page text that the listing teaser is the beginning of, whatever
    the page calls its element: the element that opens with the teaser, widened
    to a wrapper that holds nothing but that running text."""
    stem = _teaser_stem(tour)
    if not stem:
        return []
    probe = stem[:_STEM_MIN_CHARS]
    found: list[str] = []
    for node in soup.find_all(string=True):
        if probe not in " ".join(str(node).split()).casefold():
            continue
        el = node.parent
        while el is not None and el.name in _INLINE_TAGS:
            el = el.parent
        if el is None or el.name in ("script", "style", "title", "[document]"):
            continue
        if _in_skipped_block(el) or _DETAIL_SKIP_RE.search(_attr_text(el)):
            continue
        text = _block_text(el)
        if not text or not _comparable(text).startswith(stem):
            continue
        while True:
            parent = el.parent
            if parent is None or parent.name not in ("div", "section", "article"):
                break
            if _DETAIL_SKIP_RE.search(_attr_text(parent)):
                break
            if any(c.name not in _TEXT_ONLY_TAGS for c in parent.find_all(True)):
                break
            wider = _block_text(parent)
            if (
                not wider
                or len(wider) > _DETAIL_MAX_CHARS
                or not _comparable(wider).startswith(stem)
            ):
                break
            el, text = parent, wider
        if len(text) <= _DETAIL_MAX_CHARS:
            found.append(text)
    return found


def _detail_candidates(soup: BeautifulSoup, tour: dict | None = None) -> list[str]:
    """Every plausible full description on a tour page, provider text only."""
    found: list[str] = _ld_descriptions(soup, tour)
    found += _state_descriptions(soup, tour)
    found += _teaser_continuations(soup, tour)
    for el in soup.find_all(True):
        attrs = _attr_text(el)
        if not _DETAIL_CLASS_RE.search(attrs) or _DETAIL_SKIP_RE.search(attrs):
            continue
        if el.name in ("script", "style", "meta", "link", "img", "button", "a"):
            continue
        if _in_skipped_block(el):
            continue
        blocks = el.find_all(["p", "li"])
        if blocks:
            raw = "\n\n".join(b.get_text(" ") for b in blocks)
        else:
            raw = el.get_text(" ")
        text = clean_text(raw)
        if text and len(text) <= _DETAIL_MAX_CHARS:
            found.append(text)
    for key in ("og:description", "description", "twitter:description"):
        meta = soup.find("meta", attrs={"property": key}) or soup.find(
            "meta", attrs={"name": key}
        )
        content = meta.get("content") if meta else None
        text = clean_text(content) if isinstance(content, str) else None
        if text:
            found.append(text)
    return [t for t in found if len(t) >= _DETAIL_MIN_CHARS]


def _about_rank(text: str) -> tuple[int, bool]:
    """How much complete text a candidate gives, then whether it is whole: a
    long text cut in its last sentence still beats a one-line meta tag, and
    of two equally long texts the complete one wins."""
    return len(presentable(text)), not is_cut_off(text)


def extract_tour_about(html: str, tour: dict | None = None) -> str | None:
    """The fullest provider description on a tour's detail page.

    Crawled text only, exactly as the provider wrote it: nothing is generated,
    summarised or shortened here (``finalize_about`` decides how a text that
    the provider itself cut off is shown).
    """
    try:
        soup = BeautifulSoup(html, "html.parser")
        for tag in soup.find_all(["style", "noscript", "template", "svg"]):
            tag.decompose()
        candidates = _detail_candidates(soup, tour)
    except Exception:
        logger.warning("walking-tour detail parse failed", exc_info=True)
        return None
    candidates.sort(key=_about_rank, reverse=True)
    return candidates[0] if candidates else None


def merge_about(tour: dict, about: str | None) -> dict:
    """Apply detail-page text to a tour (a new dict; ``tour`` is untouched).

    ``about`` is set only when it says more than the listing. A missing or
    cut-off listing ``description`` that the detail text continues becomes the
    complete text too, so every client shows the full description.
    """
    out = dict(tour)
    if not about:
        return out
    desc = out.get("description")
    if desc and len(_comparable(about)) <= len(_comparable(desc)):
        return out
    out["about"] = about
    if not desc:
        out["description"] = about
    elif looks_truncated(desc):
        stem = _comparable(desc)[:120]
        if stem and _comparable(about).startswith(stem):
            out["description"] = about
    return out


def provider_about(tour: dict) -> str | None:
    """The provider text a client shows as a tour's About: the detail-page
    ``about`` when there is one, else the listing ``description``."""
    for key in ("about", "description"):
        value = tour.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return None


def finalize_about(tours: list[dict]) -> list[dict]:
    """How each tour's provider text is shown once every source was tried
    (new dicts, same order).

    The provider's own text is left EXACTLY as written — never trimmed, never
    given an ellipsis of ours (MINOR-1: trimming a long teaser to its first
    complete sentence loses too much). When that text reached us cut off (ends
    in "…", or a complete sentence followed by an unfinished tail), the tour is
    flagged ``about_truncated: True`` so clients add a plain sentence pointing
    to the provider's own page (and, when written, the fuller ``about_ai``).
    """
    out = []
    for tour in tours:
        if not isinstance(tour, dict):
            out.append(tour)
            continue
        tour = dict(tour)
        shown = provider_about(tour)
        if shown and is_cut_off(shown):
            tour["about_truncated"] = True
        out.append(tour)
    return out


def _detail_cache_key(url: str) -> str:
    return f"walking_tours:detail:{url}"


async def _with_honest_agent(request: httpx.Request) -> None:
    request.headers["User-Agent"] = _USER_AGENT


async def _fetch_about(
    tour: dict, client: httpx.AsyncClient, resolver: Any
) -> str | None:
    """Detail-page text for one tour, SSRF-safe, cached (also when empty)."""
    url = tour.get("url")
    provider = PROVIDERS.get(tour.get("provider_key") or "")
    if (
        not isinstance(url, str)
        or not provider
        or not _host_ok(url, provider["domain"])
    ):
        return None
    cache = _DETAIL_CACHE
    key = _detail_cache_key(url)
    if key in cache:
        return cache[key] or None
    try:
        page = await link_fetch.fetch_url(url, client=client, resolver=resolver)
    except link_fetch.LinkFetchError as exc:
        # A missing page is a definite answer; transient failures are retried later.
        if exc.code == "not_found":
            cache[key] = ""
        logger.info("walking-tour detail %s: %s", url, exc.code)
        return None
    # A redirect off the provider's site is not that provider's tour text.
    if (
        not _host_ok(page.final_url, provider["domain"])
        or "html" not in page.content_type
    ):
        cache[key] = ""
        return None
    about = extract_tour_about(page.text, tour)
    cache[key] = about or ""
    return about


async def enrich_tour_details(
    tours: list[dict],
    *,
    client: httpx.AsyncClient | None = None,
    resolver: Any = None,
) -> list[dict]:
    """Fill ``about`` (and a missing/cut-off ``description``) from each tour's
    own detail page on the provider's site. Returns new dicts in the same order.

    Only tours whose listing text is missing or a teaser are fetched, at most
    ``_DETAIL_MAX_TOURS``, ``_DETAIL_CONCURRENCY`` at a time, within
    ``_DETAIL_BUDGET`` seconds; anything not done in time keeps its listing
    text. Never raises.
    """
    wanted = [
        i
        for i, t in enumerate(tours)
        if isinstance(t, dict) and looks_truncated(t.get("description"))
    ][:_DETAIL_MAX_TOURS]
    if not wanted:
        return [dict(t) for t in tours]
    own_client = client is None
    if client is None:
        client = httpx.AsyncClient(
            timeout=link_fetch.TIMEOUT_SECONDS,
            follow_redirects=False,
            trust_env=False,
            event_hooks={"request": [_with_honest_agent]},
        )
    sem = asyncio.Semaphore(_DETAIL_CONCURRENCY)

    async def one(tour: dict) -> str | None:
        async with sem:
            return await _fetch_about(tour, client, resolver)

    tasks = {i: asyncio.create_task(one(tours[i])) for i in wanted}
    try:
        _, pending = await asyncio.wait(tasks.values(), timeout=_DETAIL_BUDGET)
        for task in pending:
            task.cancel()
        if pending:
            await asyncio.gather(*pending, return_exceptions=True)
            logger.info("walking-tour details: %d page(s) hit the budget", len(pending))
    finally:
        for task in tasks.values():
            task.cancel()
        if own_client:
            await client.aclose()
    out = []
    for i, tour in enumerate(tours):
        task = tasks.get(i)
        about = None
        if task is not None and task.done() and not task.cancelled():
            if task.exception() is None:
                about = task.result()
            else:
                logger.warning("walking-tour detail failed", exc_info=task.exception())
        out.append(merge_about(tour, about) if isinstance(tour, dict) else tour)
    return out
