"""Fetch a user-supplied link safely and pull readable trip text out of it.

SSRF guards (the URL comes straight from a user):

- http/https only, default web ports only, no credentials in the URL;
- the host is resolved here and EVERY answer must be a public address
  (no private, loopback, link-local, multicast, reserved, CGNAT ranges, nor
  their IPv6 / IPv4-mapped / NAT64 / 6to4 / Teredo forms);
- the request connects to that vetted IP while sending the original Host
  header and TLS SNI, so a second DNS answer can't rebind the connection;
- redirects are followed by hand (at most 3), each hop re-validated;
- the whole fetch has a 10 s ceiling and the body is read up to 2 MB;
- only HTML / XHTML / plain text (JSON for oEmbed) is accepted.

Content is parsed, never executed, and links inside it are never followed.
"""

from __future__ import annotations

import asyncio
import ipaddress
import json
import re
import socket
import zlib
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from urllib.parse import parse_qs, quote, urljoin, urlsplit, urlunsplit

import httpx
from bs4 import BeautifulSoup

MAX_BYTES = 2 * 1024 * 1024
MAX_REDIRECTS = 3
TIMEOUT_SECONDS = 10.0
MAX_TEXT_CHARS = 30_000

PAGE_TYPES = frozenset({"text/html", "application/xhtml+xml", "text/plain"})
JSON_TYPES = frozenset({"application/json", "text/json", "text/javascript"})
IMAGE_TYPES = frozenset(
    {"image/jpeg", "image/jpg", "image/pjpeg", "image/png", "image/webp", "image/avif"}
)

_USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/129.0 Safari/537.36"
)
_ALLOWED_PORTS = {None, 80, 443}
_REDIRECT_STATUSES = {301, 302, 303, 307, 308}
_CGNAT = ipaddress.ip_network("100.64.0.0/10")
_NAT64 = ipaddress.ip_network("64:ff9b::/96")
_DOC_V6 = ipaddress.ip_network("3fff::/20")  # documentation (RFC 9637)

Resolver = Callable[[str], Awaitable[list[str]]]


class LinkFetchError(Exception):
    """A fetch that failed in a way the traveller can act on.

    ``code`` is stable for the frontend; ``message`` is shown as-is.
    """

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


_MESSAGES = {
    "invalid_url": "That doesn't look like a normal web link we can open. Use "
    "the page's full http:// or https:// address, without a custom port.",
    "blocked_address": "That link points somewhere private, so we can't open it.",
    "unreachable": "We couldn't reach that website. Check the link, "
    "or paste the text instead.",
    "timeout": "That page took too long to load. Try again, or paste the "
    "text of the article instead.",
    "too_many_redirects": "That link kept redirecting us. Try the final page's "
    "address, or paste the text instead.",
    "not_found": "That page doesn't exist any more (404). Check the link, "
    "or paste the text instead.",
    "paywall": "That page needs a login or subscription, so we can't read it. "
    "Paste the article text or drop a screenshot instead.",
    "blocked_by_site": "That site blocks apps from reading its pages. Paste "
    "the article text or drop a screenshot instead.",
    "http_error": "That website returned an error. Try again in a moment, "
    "or paste the text instead.",
    "unsupported_content": "That link isn't a web page we can read "
    "(it looks like a file or image). Drop a screenshot instead.",
    "unsupported_encoding": "That website sent its page in a compressed format "
    "we don't read. Paste the article text or drop a screenshot instead.",
    "video_unsupported": "That link isn't a single video we can watch. Use a "
    "video's own link (not a playlist, channel or search), or paste its text.",
    "video_live": "That's a live stream, which we can't watch. Try it again "
    "once it's published as a normal video, or paste its description.",
    "video_private": "That video is private or unavailable, so we can't watch "
    "it. Try another video, or paste its description instead.",
}

_BLOCKED_SOURCES = {
    "instagram.com": "Instagram",
    "facebook.com": "Facebook",
    "fb.watch": "Facebook",
    "fb.com": "Facebook",
    "x.com": "X",
    "twitter.com": "X",
    "threads.net": "Threads",
    "threads.com": "Threads",
}


def _error(code: str) -> LinkFetchError:
    return LinkFetchError(code, _MESSAGES[code])


# ── Address checks ───────────────────────────────────────────────────────


def _embedded_ipv4(ip: ipaddress.IPv6Address) -> list[ipaddress.IPv4Address]:
    """IPv4 addresses an IPv6 address smuggles (mapped, NAT64, 6to4, Teredo)."""
    found = []
    if ip.ipv4_mapped:
        found.append(ip.ipv4_mapped)
    if ip in _NAT64:
        found.append(ipaddress.IPv4Address(int(ip) & 0xFFFFFFFF))
    if ip.sixtofour:
        found.append(ip.sixtofour)
    if ip.teredo:
        found.extend(ip.teredo)
    return found


def is_public_ip(addr: str) -> bool:
    """True only for a globally routable unicast address."""
    try:
        ip = ipaddress.ip_address(addr.split("%", 1)[0])
    except ValueError:
        return False
    if (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
        or not ip.is_global
    ):
        return False
    if isinstance(ip, ipaddress.IPv4Address):
        return ip not in _CGNAT
    if ip.is_site_local or ip in _DOC_V6:
        return False
    return all(is_public_ip(str(v4)) for v4 in _embedded_ipv4(ip))


async def system_resolver(host: str) -> list[str]:
    loop = asyncio.get_running_loop()
    try:
        infos = await loop.getaddrinfo(host, None, type=socket.SOCK_STREAM)
    except (socket.gaierror, UnicodeError) as exc:
        raise _error("unreachable") from exc
    return list(dict.fromkeys(info[4][0] for info in infos))


def _validated(url: str):
    try:
        parts = urlsplit(url.strip())
        port = parts.port
    except ValueError as exc:
        raise _error("invalid_url") from exc
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise _error("invalid_url")
    if parts.username or parts.password or port not in _ALLOWED_PORTS:
        raise _error("invalid_url")
    return parts


async def _vetted_ip(host: str, resolver: Resolver) -> str:
    try:
        ipaddress.ip_address(host)
        literal = True
    except ValueError:
        literal = False
    addrs = [host] if literal else await resolver(host)
    if not addrs:
        raise _error("unreachable")
    if not all(is_public_ip(a) for a in addrs):
        raise _error("blocked_address")
    return addrs[0]


# ── Bounded decompression ────────────────────────────────────────────────
#
# httpx's own decoders inflate a whole chunk before anything can check its
# size, so a 2 KB brotli or nested-gzip "bomb" could expand to gigabytes.
# We ask for gzip/deflate only, read RAW bytes, and inflate them ourselves
# with zlib's ``max_length`` so output never exceeds MAX_BYTES.


class _BoundedDecoder:
    def __init__(self, content_encoding: str) -> None:
        codings = [c.strip().lower() for c in content_encoding.split(",") if c.strip()]
        codings = [c for c in codings if c != "identity"]
        if not codings:
            self._kind = None
        elif len(codings) == 1 and codings[0] in ("gzip", "x-gzip"):
            self._kind = "gzip"
        elif len(codings) == 1 and codings[0] == "deflate":
            self._kind = "deflate"
        else:  # br, zstd, compress, stacked encodings, anything unknown
            raise _error("unsupported_encoding")
        self._z = None
        self._head = b""

    def _start(self, data: bytes):
        if self._kind == "gzip":
            return zlib.decompressobj(16 + zlib.MAX_WBITS)
        # "deflate" is zlib-wrapped per the RFC, but many servers send raw
        is_zlib = (
            len(data) >= 2
            and data[0] & 0x0F == 8
            and (data[0] << 8 | data[1]) % 31 == 0
        )
        return zlib.decompressobj(zlib.MAX_WBITS if is_zlib else -zlib.MAX_WBITS)

    def feed(self, chunk: bytes, room: int) -> bytes:
        """At most ``room`` decoded bytes from ``chunk``."""
        if self._kind is None:
            return chunk[:room]
        if self._z is None:
            self._head += chunk
            if len(self._head) < 2:
                return b""
            chunk, self._head = self._head, b""
            self._z = self._start(chunk)
        out = bytearray()
        data = chunk
        try:
            while data and room - len(out) > 0:
                out += self._z.decompress(data, room - len(out))
                data = self._z.unconsumed_tail
        except zlib.error as exc:
            raise _error("unsupported_encoding") from exc
        return bytes(out)


async def _raw_chunks(resp: httpx.Response):
    """The body's undecoded bytes. A response built in memory (tests, cached
    content) has no stream left to read; real network responses always do."""
    if resp.is_stream_consumed:
        yield resp.content
        return
    async for chunk in resp.aiter_raw():
        yield chunk


# ── Fetching ──────────────────────────────────────────────────────────────


@dataclass
class FetchedPage:
    final_url: str
    content_type: str
    text: str
    truncated: bool = False


@dataclass
class FetchedBytes:
    final_url: str
    content_type: str
    body: bytes
    truncated: bool = False
    charset: str | None = None


def _pinned(parts, ip: str) -> tuple[str, dict, dict]:
    """(URL aimed at the vetted IP, headers, request extensions)."""
    ip_host = f"[{ip}]" if ":" in ip else ip
    netloc = f"{ip_host}:{parts.port}" if parts.port else ip_host
    target = urlunsplit((parts.scheme, netloc, parts.path or "/", parts.query, ""))
    host_header = parts.hostname + (f":{parts.port}" if parts.port else "")
    headers = {
        "Host": host_header,
        "User-Agent": _USER_AGENT,
        "Accept": "text/html,application/xhtml+xml,text/plain;q=0.9,"
        "application/json;q=0.8,*/*;q=0.1",
        "Accept-Language": "en;q=1.0, *;q=0.5",
        "Accept-Encoding": "gzip, deflate",
        # No pooled connection reuse: every hop gets its own TLS handshake and
        # certificate check, even when two hosts share a CDN address
        "Connection": "close",
    }
    extensions = {"sni_hostname": parts.hostname} if parts.scheme == "https" else {}
    return target, headers, extensions


async def _fetch(
    url: str,
    client: httpx.AsyncClient,
    resolver: Resolver,
    accept: frozenset[str],
    max_bytes: int,
    extra_headers: dict[str, str] | None = None,
) -> FetchedBytes:
    current = url
    for _hop in range(MAX_REDIRECTS + 1):
        parts = _validated(current)
        _raise_if_blocked(current)  # also after a shortener's redirect
        ip = await _vetted_ip(parts.hostname, resolver)
        target, headers, extensions = _pinned(parts, ip)
        headers.update(extra_headers or {})
        async with client.stream(
            "GET", target, headers=headers, extensions=extensions
        ) as resp:
            if resp.status_code in _REDIRECT_STATUSES:
                location = resp.headers.get("location")
                if not location:
                    raise _error("http_error")
                current = urljoin(current, location)
                continue
            if resp.status_code in (404, 410):
                raise _error("not_found")
            if resp.status_code in (401, 402):
                raise _error("paywall")
            if resp.status_code == 403:  # mostly bot blocking (Cloudflare, …)
                raise _error("blocked_by_site")
            if resp.status_code >= 400:
                raise _error("http_error")
            ctype = resp.headers.get("content-type", "").split(";")[0].strip().lower()
            if ctype not in accept:
                raise _error("unsupported_content")
            decoder = _BoundedDecoder(resp.headers.get("content-encoding", ""))
            body = bytearray()
            raw_total = 0
            truncated = False
            async for chunk in _raw_chunks(resp):
                raw_total += len(chunk)
                body += decoder.feed(chunk, max_bytes - len(body))
                if len(body) >= max_bytes or raw_total >= max_bytes:
                    truncated = True
                    break
            return FetchedBytes(
                current, ctype, bytes(body), truncated, resp.charset_encoding
            )
    raise _error("too_many_redirects")


async def fetch_url(
    url: str,
    *,
    client: httpx.AsyncClient | None = None,
    resolver: Resolver | None = None,
    accept: frozenset[str] = PAGE_TYPES,
) -> FetchedPage:
    """GET ``url`` as text under the SSRF guards above. Raises LinkFetchError."""
    got = await fetch_bytes(url, client=client, resolver=resolver, accept=accept)
    try:
        text = got.body.decode(got.charset or "utf-8", errors="replace")
    except LookupError:
        text = got.body.decode("utf-8", errors="replace")
    return FetchedPage(got.final_url, got.content_type, text, got.truncated)


async def fetch_bytes(
    url: str,
    *,
    client: httpx.AsyncClient | None = None,
    resolver: Resolver | None = None,
    accept: frozenset[str] = IMAGE_TYPES,
    max_bytes: int = MAX_BYTES,
    headers: dict[str, str] | None = None,
) -> FetchedBytes:
    """GET ``url`` as bytes under the SSRF guards above, reading at most
    ``max_bytes`` (``truncated`` says there was more). Raises LinkFetchError."""
    resolver = resolver or system_resolver
    _validated(url)
    own_client = client is None
    if own_client:
        client = httpx.AsyncClient(
            timeout=TIMEOUT_SECONDS, follow_redirects=False, trust_env=False
        )
    try:
        return await asyncio.wait_for(
            _fetch(url, client, resolver, accept, max_bytes, headers), TIMEOUT_SECONDS
        )
    except LinkFetchError:
        raise
    except (TimeoutError, httpx.TimeoutException) as exc:
        raise _error("timeout") from exc
    except httpx.HTTPError as exc:
        raise _error("unreachable") from exc
    finally:
        if own_client:
            await client.aclose()


# ── Extraction ────────────────────────────────────────────────────────────

_DROP_TAGS = (
    "script",
    "style",
    "noscript",
    "template",
    "svg",
    "iframe",
    "nav",
    "footer",
    "header",
    "aside",
    "form",
    "button",
    "select",
)
_TEXT_TAGS = ("h1", "h2", "h3", "h4", "p", "li", "blockquote", "figcaption", "dt", "dd")
_LD_PLACE_TYPES = {
    "Place",
    "TouristAttraction",
    "TouristDestination",
    "LandmarksOrHistoricalBuildings",
    "Restaurant",
    "FoodEstablishment",
    "BarOrPub",
    "CafeOrCoffeeShop",
    "Museum",
    "Park",
    "LodgingBusiness",
    "Hotel",
    "City",
}


def _clean(text: str | None) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def _meta(soup: BeautifulSoup, *keys: str) -> str:
    for key in keys:
        tag = soup.find("meta", attrs={"property": key}) or soup.find(
            "meta", attrs={"name": key}
        )
        if tag and _clean(tag.get("content")):
            return _clean(tag.get("content"))
    return ""


def _ld_types(node: dict) -> set[str]:
    t = node.get("@type")
    return set(t) if isinstance(t, list) else {t} if isinstance(t, str) else set()


def _ld_place_line(node: dict) -> str:
    name = _clean(node.get("name") if isinstance(node.get("name"), str) else "")
    if not name:
        return ""
    address = node.get("address")
    locality = ""
    if isinstance(address, dict):
        locality = _clean(address.get("addressLocality") or "")
    elif isinstance(address, str):
        locality = _clean(address)
    desc = node.get("description")
    line = f"- {name}" + (f" ({locality})" if locality else "")
    if isinstance(desc, str) and _clean(desc):
        line += f": {_clean(desc)[:200]}"
    return line


def _walk_ld(node, lines: list[str], author: list[str], depth: int = 0) -> None:
    if depth > 8:
        return
    if isinstance(node, list):
        for item in node:
            _walk_ld(item, lines, author, depth + 1)
        return
    if not isinstance(node, dict):
        return
    types = _ld_types(node)
    if "@graph" in node:
        _walk_ld(node["@graph"], lines, author, depth + 1)
    body = node.get("articleBody")
    if isinstance(body, str) and _clean(body):
        lines.append(_clean(body))
    if isinstance(node.get("author"), dict) and node["author"].get("name"):
        author.append(_clean(str(node["author"]["name"])))
    elif isinstance(node.get("author"), list):
        for a in node["author"]:
            if isinstance(a, dict) and a.get("name"):
                author.append(_clean(str(a["name"])))
    if "ItemList" in types:
        for el in node.get("itemListElement") or []:
            if not isinstance(el, dict):
                continue
            inner = el.get("item") if isinstance(el.get("item"), dict) else el
            line = _ld_place_line(inner) or _ld_place_line(el)
            if line:
                lines.append(line)
    elif types & _LD_PLACE_TYPES:
        line = _ld_place_line(node)
        if line:
            lines.append(line)
    for key in ("mainEntity", "about", "hasPart", "itinerary", "containsPlace"):
        if key in node:
            _walk_ld(node[key], lines, author, depth + 1)


_CONTENT_CLASS = re.compile(
    r"entry-content|post-content|post-body|article-body|article-content|"
    r"story-body|blog-post|single-post|main-content",
    re.IGNORECASE,
)


def _text_len(el) -> int:
    return len(_clean(el.get_text(" ")))


def _content_root(soup: BeautifulSoup):
    """The element holding the article: the biggest of <article>, <main> and
    the usual blog content containers — a teaser <article> in a sidebar must
    not win — or the whole body when none holds most of the page's text."""
    body = soup.body or soup
    candidates = [
        *soup.find_all("article"),
        *soup.find_all("main"),
        *soup.find_all(attrs={"role": "main"}),
        *soup.find_all(attrs={"itemprop": "articleBody"}),
        *soup.find_all(class_=_CONTENT_CLASS),
    ]
    if not candidates:
        return body
    best = max(candidates, key=_text_len)
    best_len, body_len = _text_len(best), _text_len(body)
    if best_len < 1500 and body_len > 3 * best_len:
        return body
    return best


def _main_text(soup: BeautifulSoup) -> str:
    root = _content_root(soup)
    lines: list[str] = []
    for el in root.find_all(_TEXT_TAGS):
        # Only the innermost text block counts (a <li> holding a <p> once)
        if el.find(_TEXT_TAGS):
            continue
        text = _clean(el.get_text(" "))
        if not text:
            continue
        if el.name in ("h1", "h2", "h3", "h4"):
            line = f"## {text}"
        elif el.name == "li":
            line = f"- {text}"
        else:
            line = text
        if not lines or lines[-1] != line:
            lines.append(line)
    if not lines:
        text = _clean(root.get_text(" "))
        if text:
            lines.append(text)
    return "\n".join(lines)


def extract_page(html: str, base_url: str) -> dict:
    """Title, site name, description, author, favicon and readable text of a
    page. ``text`` keeps headings ("## …") and list items ("- …"), because
    itineraries are usually lists; it is capped at MAX_TEXT_CHARS."""
    soup = BeautifulSoup(html, "html.parser")

    ld_lines: list[str] = []
    ld_author: list[str] = []
    for tag in soup.find_all("script", attrs={"type": "application/ld+json"}):
        try:
            _walk_ld(
                json.loads(tag.string or tag.get_text() or ""), ld_lines, ld_author
            )
        except (ValueError, TypeError):
            continue

    title = _meta(soup, "og:title", "twitter:title") or _clean(
        soup.title.get_text() if soup.title else ""
    )
    description = _meta(soup, "og:description", "twitter:description", "description")
    site_name = _meta(soup, "og:site_name", "application-name")
    author = _meta(soup, "author", "article:author") or (
        ld_author[0] if ld_author else ""
    )

    host = urlsplit(base_url).hostname or ""
    icon = soup.find(
        "link",
        rel=lambda r: r and "icon" in (r if isinstance(r, list) else r.split()),
    )
    favicon = (
        urljoin(base_url, icon["href"])
        if icon and icon.get("href")
        else urljoin(base_url, "/favicon.ico")
    )
    if not favicon.startswith(("http://", "https://")):
        favicon = ""

    for tag in soup(_DROP_TAGS):
        tag.decompose()
    main = _main_text(soup)

    sections = []
    if ld_lines:
        sections.append("\n".join(dict.fromkeys(ld_lines)))
    if main:
        sections.append(main)
    text = "\n\n".join(sections)[:MAX_TEXT_CHARS]

    return {
        "title": title[:300],
        "site_name": site_name[:120] or re.sub(r"^www\.", "", host),
        "description": description[:1000],
        "author": author[:120],
        "favicon_url": favicon,
        "text": text,
    }


# ── Reading a link (pages, YouTube, TikTok, blocked platforms) ───────────


@dataclass
class LinkContent:
    url: str
    final_url: str
    title: str
    site_name: str
    description: str
    author: str
    favicon_url: str
    text: str
    truncated: bool = False

    def as_source_text(self) -> str:
        """Everything the extraction agent should read, labelled."""
        parts = []
        if self.site_name:
            parts.append(f"SITE: {self.site_name}")
        if self.title:
            parts.append(f"TITLE: {self.title}")
        if self.author:
            parts.append(f"BY: {self.author}")
        if self.description:
            parts.append(f"DESCRIPTION: {self.description}")
        if self.text:
            parts.append(self.text)
        return "\n\n".join(parts)[:MAX_TEXT_CHARS]


def _host_matches(host: str, domain: str) -> bool:
    return host == domain or host.endswith("." + domain)


def _platform(host: str) -> str | None:
    for domain in ("youtube.com", "youtu.be", "youtube-nocookie.com"):
        if _host_matches(host, domain):
            return "youtube"
    if _host_matches(host, "tiktok.com"):
        return "tiktok"
    return None


def _raise_if_blocked(url: str) -> None:
    platform_name = blocked_source(url)
    if platform_name:
        raise LinkFetchError(
            "blocked_source",
            f"{platform_name} doesn't let apps read posts. Paste the caption "
            "or drop a screenshot instead.",
        )


def blocked_source(url: str) -> str | None:
    """The platform name when ``url`` is on a site that blocks apps."""
    try:
        host = (urlsplit(url.strip()).hostname or "").lower()
    except ValueError:
        return None
    for domain, name in _BLOCKED_SOURCES.items():
        if _host_matches(host, domain):
            return name
    return None


def _youtube_watch_url(url: str) -> str:
    """youtu.be/<id> and /shorts/<id> → the canonical watch page."""
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    video_id = ""
    if host == "youtu.be":
        video_id = parts.path.strip("/").split("/")[0]
    elif parts.path.startswith(("/shorts/", "/live/", "/embed/")):
        video_id = parts.path.split("/")[2] if len(parts.path.split("/")) > 2 else ""
    if re.fullmatch(r"[A-Za-z0-9_-]{6,20}", video_id or ""):
        return f"https://www.youtube.com/watch?v={video_id}"
    return url


async def _oembed(
    endpoint: str, url: str, client: httpx.AsyncClient | None, resolver: Resolver
) -> dict:
    page = await fetch_url(
        f"{endpoint}?format=json&url={quote(url, safe='')}",
        client=client,
        resolver=resolver,
        accept=JSON_TYPES,
    )
    try:
        data = json.loads(page.text)
    except ValueError as exc:
        raise _error("http_error") from exc
    return data if isinstance(data, dict) else {}


async def _read_video(
    url: str, platform: str, client: httpx.AsyncClient | None, resolver: Resolver
) -> LinkContent:
    if platform == "youtube":
        endpoint, site, favicon = (
            "https://www.youtube.com/oembed",
            "YouTube",
            "https://www.youtube.com/favicon.ico",
        )
    else:
        endpoint, site, favicon = (
            "https://www.tiktok.com/oembed",
            "TikTok",
            "https://www.tiktok.com/favicon.ico",
        )
    data = await _oembed(endpoint, url, client, resolver)
    title = _clean(str(data.get("title") or ""))
    author = _clean(str(data.get("author_name") or ""))
    description = ""
    if platform == "youtube":
        # oEmbed has no description; the watch page's metadata usually does
        try:
            page = await fetch_url(
                _youtube_watch_url(url), client=client, resolver=resolver
            )
            info = await asyncio.to_thread(extract_page, page.text, page.final_url)
            description = info["description"]
        except LinkFetchError:
            description = ""
    text = "\n".join(p for p in (title, description) if p)
    return LinkContent(
        url=url,
        final_url=url,
        title=title,
        site_name=site,
        description=description,
        author=author,
        favicon_url=favicon,
        text=text,
    )


# ── YouTube video reference (for video understanding: M4/M5) ─────────────

_YT_ID = re.compile(r"[A-Za-z0-9_-]{11}")
_YT_LENGTH = re.compile(r'"lengthSeconds"\s*:\s*"?(\d{1,6})"?')
_YT_LIVE = re.compile(r'"(?:isLive|isLiveNow|isLiveContent)"\s*:\s*true')
_YT_UNPLAYABLE = re.compile(
    r'"status"\s*:\s*"(?:UNPLAYABLE|LOGIN_REQUIRED|ERROR|'
    r"CONTENT_CHECK_REQUIRED|AGE_CHECK_REQUIRED)\""
)


@dataclass
class YouTubeVideoRef:
    video_id: str
    watch_url: str
    kind: str  # "video" | "shorts"
    duration_s: int | None
    available: bool
    live: bool


def _youtube_id_kind(url: str) -> tuple[str, str] | None:
    """(video_id, kind) for a single-video YouTube URL, else None.

    ``kind`` is "video", "shorts" or "live". Playlists, channels, ``/@handle``
    and ``/results`` searches have no single resolvable video id → None."""
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    segs = [s for s in parts.path.split("/") if s]

    def ok(v: str) -> bool:
        return bool(v) and _YT_ID.fullmatch(v) is not None

    if host == "youtu.be":
        vid = segs[0] if segs else ""
        return (vid, "video") if ok(vid) else None
    if parts.path.rstrip("/") == "/watch":
        vid = (parse_qs(parts.query).get("v") or [""])[0]
        return (vid, "video") if ok(vid) else None
    if len(segs) >= 2 and segs[0] in ("shorts", "live", "embed", "v"):
        kind = {"shorts": "shorts", "live": "live"}.get(segs[0], "video")
        return (segs[1], kind) if ok(segs[1]) else None
    return None


def youtube_video_id(url: str) -> str | None:
    """The canonical video id for a single-video YouTube URL (pure, no
    network), else None (playlist/channel/search/live, or any non-resolvable
    URL). Lets the video cache be checked by id BEFORE the ~2MB watch-page
    duration fetch, so a cached replay pays no fetch and no model bill."""
    parsed = _youtube_id_kind(url.strip())
    if parsed is None or parsed[1] == "live":
        return None
    return parsed[0]


def video_platform(url: str) -> tuple[str, str] | None:
    """(platform, kind) for a video URL, for the additive ``source.video``
    block. platform ∈ youtube|tiktok|instagram; kind ∈ video|shorts|reel.
    None for a non-video URL."""
    try:
        parts = urlsplit(url.strip())
    except ValueError:
        return None
    host = (parts.hostname or "").lower()
    segs = [s for s in parts.path.split("/") if s]
    for domain in ("youtube.com", "youtu.be", "youtube-nocookie.com"):
        if _host_matches(host, domain):
            if segs and segs[0] == "shorts":
                return ("youtube", "shorts")
            return ("youtube", "video")
    if _host_matches(host, "tiktok.com"):
        return ("tiktok", "video")
    if _host_matches(host, "instagram.com"):
        kind = "reel" if (segs and segs[0] in ("reel", "reels")) else "video"
        return ("instagram", kind)
    return None


def _youtube_page_facts(html: str) -> tuple[int | None, bool, bool]:
    """(duration_s, available, live) read from a watch page's player JSON."""
    live = _YT_LIVE.search(html) is not None
    available = _YT_UNPLAYABLE.search(html) is None
    m = _YT_LENGTH.search(html)
    duration = int(m.group(1)) if m else None
    return duration, available, live


async def youtube_video_ref(
    url: str,
    *,
    client: httpx.AsyncClient | None = None,
    resolver: Resolver | None = None,
) -> YouTubeVideoRef:
    """Resolve a YouTube URL to a canonical, id-validated watch reference for
    video understanding.

    Rejects playlist/channel/search URLs (``video_unsupported``) and live
    streams (``video_live``); a private or unavailable video raises
    ``video_private``. The returned ``watch_url`` is the host-locked value
    handed to Gemini as ``file_uri`` — built from the strict id regex ONLY,
    never the raw user string. Duration/availability/live are best-effort from
    the watch page: a failed page read still yields the canonical watch_url."""
    resolver = resolver or system_resolver
    parsed = _youtube_id_kind(url.strip())
    if parsed is None:
        raise _error("video_unsupported")
    vid, kind = parsed
    if kind == "live":
        raise _error("video_live")
    watch_url = f"https://www.youtube.com/watch?v={vid}"
    duration_s: int | None = None
    available = True
    live = False
    try:
        page = await fetch_url(watch_url, client=client, resolver=resolver)
        duration_s, available, live = _youtube_page_facts(page.text)
    except LinkFetchError:
        pass  # best effort — Gemini still gets the canonical watch_url
    if live:
        raise _error("video_live")
    if not available:
        raise _error("video_private")
    return YouTubeVideoRef(vid, watch_url, kind, duration_s, available, live)


def clip_bounds(duration_s: int | None, clip_seconds: int) -> tuple[int, bool]:
    """(end_offset_seconds, clipped) for a video.

    A video longer than the cap is clipped to ``clip_seconds`` (clipped=True);
    a shorter one ends at its own duration; an unknown duration caps at
    ``clip_seconds`` (clipped=False — we never claim it was long)."""
    if duration_s is not None and duration_s > clip_seconds:
        return clip_seconds, True
    if duration_s is not None and duration_s > 0:
        return duration_s, False
    return clip_seconds, False


async def read_link(
    url: str,
    *,
    client: httpx.AsyncClient | None = None,
    resolver: Resolver | None = None,
) -> LinkContent:
    """Fetch ``url`` safely and return its readable content.

    Raises LinkFetchError — ``blocked_source`` for Instagram, Facebook, X and
    Threads, which don't let apps read posts."""
    resolver = resolver or system_resolver
    url = url.strip()
    _raise_if_blocked(url)
    parts = _validated(url)
    platform = _platform(parts.hostname.lower())
    if platform:
        return await _read_video(url, platform, client, resolver)

    page = await fetch_url(url, client=client, resolver=resolver)
    if page.content_type == "text/plain":
        info = {
            "title": "",
            "site_name": re.sub(r"^www\.", "", urlsplit(page.final_url).hostname or ""),
            "description": "",
            "author": "",
            "favicon_url": "",
            "text": page.text[:MAX_TEXT_CHARS],
        }
    else:
        # bs4 on a 2 MB page takes a while: keep it off the event loop
        info = await asyncio.to_thread(extract_page, page.text, page.final_url)
    return LinkContent(
        url=url, final_url=page.final_url, truncated=page.truncated, **info
    )
