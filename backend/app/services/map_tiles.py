"""Map tile provider for every client map (``map`` block of ``GET /api/config``).

Pure: reads settings only, no network. The Itinerary Studio map (web Leaflet,
Android osmdroid) must show English labels and look like Google Maps; Google's
own tiles are not allowed outside its SDKs, so the default English provider is
Esri's ArcGIS Static Basemap Tiles service, style ``arcgis/navigation``
(``language=en``). It needs an ArcGIS Location Platform API key; with no key
the block names OpenStreetMap (local-language labels, ``labels: "local"``),
which is what clients drew before this block existed. See docs/Map-Tiles.md.

Every value here ends up in browsers and phones: the API key is a publishable,
restricted key (scope it to static basemap tiles only), never a secret.
"""

from __future__ import annotations

import logging
import re
from urllib.parse import quote

from ..core.config import settings

log = logging.getLogger(__name__)

OSM_URL = "https://tile.openstreetmap.org/{z}/{x}/{y}.png"
OSM_ATTRIBUTION = '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'

ESRI_BASE = "https://static-map-tiles-api.arcgis.com/arcgis/rest/services/static-basemap-tiles-service/v1"
ESRI_DEFAULT_STYLE = "arcgis/navigation"
# Esri attribution ("Powered by Esri") + the style's data attribution, the
# copyrightText of the ArcGIS styles' metadata (…/static?f=json).
ESRI_ATTRIBUTION = (
    'Powered by <a href="https://www.esri.com">Esri</a> | Sources: Esri, TomTom, Garmin, FAO, NOAA, USGS, '
    '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors, '
    "and the GIS User Community"
)

# Placeholders a client fills itself (Leaflet names; osmdroid ports them).
CLIENT_PLACEHOLDERS = frozenset({"s", "z", "x", "y", "-y", "r"})
# Filled here, server-side, from MAP_TILE_API_KEY.
KEY_PLACEHOLDER = "{api_key}"

_STYLE_RE = re.compile(r"^[a-z0-9-]+/[a-z0-9/-]+$")
_PLACEHOLDER_RE = re.compile(r"\{([^{}]*)\}")
_SUBDOMAIN_RE = re.compile(r"^[a-z0-9-]{1,16}$", re.I)


def _osm(reason: str = "") -> dict:
    if reason:
        log.warning("map_tiles_fallback_osm reason=%s", reason)
    return {
        "provider": "osm",
        "tile_url": OSM_URL,
        "attribution": OSM_ATTRIBUTION,
        "subdomains": [],
        "max_zoom": _max_zoom(19),
        "tile_size": 256,
        "zoom_offset": 0,
        "labels": "local",
    }


def _max_zoom(default: int) -> int:
    try:
        n = int(settings.map_tile_max_zoom or 0)
    except (TypeError, ValueError):
        return default
    return n if 1 <= n <= 22 else default


def _subdomains(url: str) -> list[str]:
    if "{s}" not in url:
        return []
    raw = (settings.map_tile_subdomains or "").strip()
    items = [s.strip() for s in raw.split(",")] if "," in raw else list(raw)
    clean = [s for s in items if _SUBDOMAIN_RE.match(s)]
    return clean or ["a", "b", "c"]


def _template_ok(url: str) -> bool:
    """An absolute https template with {z} {x} {y} (or {-y}) and only client placeholders."""
    if (
        not url.startswith("https://")
        or len(url) > 2048
        or re.search(r"[\s\"'<>\\`]", url)
    ):
        return False
    names = _PLACEHOLDER_RE.findall(url)
    if url.count("{") != len(names) or url.count("}") != len(names):
        return False
    if any(n not in CLIENT_PLACEHOLDERS for n in names):
        return False
    return "z" in names and "x" in names and ("y" in names or "-y" in names)


def _esri() -> dict:
    key = settings.map_tile_api_key.strip()
    style = (settings.map_tile_style or ESRI_DEFAULT_STYLE).strip().strip("/")
    if not _STYLE_RE.match(style):
        return _osm("esri_bad_style")
    # ArcGIS tiles are addressed level/row/column = {z}/{y}/{x}; the template
    # stays literal so clients substitute by name, never by position.
    url = f"{ESRI_BASE}/{style}/static/tile/{{z}}/{{y}}/{{x}}?token={quote(key, safe='')}&language=en"
    return {
        "provider": "esri",
        "tile_url": url,
        "attribution": settings.map_tile_attribution.strip() or ESRI_ATTRIBUTION,
        "subdomains": [],
        # 512 px tiles: levels are one less than 256 px services, so a client
        # draws them at tile_size 512 with zoom_offset -1 (Leaflet tileSize /
        # zoomOffset). max_zoom is the map zoom (tile level 22 = map zoom 23).
        "max_zoom": _max_zoom(20),
        "tile_size": 512,
        "zoom_offset": -1,
        "labels": "en",
    }


def _custom() -> dict:
    url = settings.map_tile_url.strip()
    if KEY_PLACEHOLDER in url:
        key = settings.map_tile_api_key.strip()
        if not key:
            return _osm("custom_needs_key")
        url = url.replace(KEY_PLACEHOLDER, quote(key, safe=""))
    if not _template_ok(url):
        return _osm("custom_bad_template")
    attribution = settings.map_tile_attribution.strip()
    if not attribution:
        # Every tile licence needs attribution: never serve tiles unattributed.
        return _osm("custom_needs_attribution")
    size = int(settings.map_tile_size or 256)
    if size not in (256, 512):
        size = 256
    name = (settings.map_tile_provider or "custom").strip().lower()
    return {
        "provider": name
        if re.match(r"^[a-z0-9_.-]{1,40}$", name) and name != "auto"
        else "custom",
        "tile_url": url,
        "attribution": attribution,
        "subdomains": _subdomains(url),
        "max_zoom": _max_zoom(19),
        "tile_size": size,
        "zoom_offset": -1 if size == 512 else 0,
        "labels": (settings.map_tile_labels or "en").strip() or "en",
    }


def map_block() -> dict:
    """The ``map`` block of ``/api/config``. Never raises; any misconfiguration → OSM.

    ``url`` is an alias of ``tile_url`` (same value) for clients that read it.
    """
    block = _block()
    return {**block, "url": block["tile_url"]}


def _block() -> dict:
    try:
        provider = (settings.map_tile_provider or "auto").strip().lower()
        if provider == "osm":
            return _osm()
        if settings.map_tile_url.strip() and provider != "esri":
            return _custom()
        if provider in ("auto", "esri"):
            if settings.map_tile_api_key.strip():
                return _esri()
            return _osm("esri_needs_key" if provider == "esri" else "")
        return _osm("unknown_provider")
    except Exception:  # noqa: BLE001 — config must always answer
        log.exception("map_tiles_block_failed")
        return _osm()
