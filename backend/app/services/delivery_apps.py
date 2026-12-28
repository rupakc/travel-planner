"""Food-delivery app links, built server-side (never fabricated).

The gastronomy agent only NAMES the delivery/ordering apps that operate in a
destination; it writes no URLs. This module attaches the links:

- A curated registry maps well-known apps to their official website — a stable,
  checkable fact (``ubereats.com``, ``wolt.com``, …).
- Store links are honest *search* URLs, never a fabricated package id or App
  Store id: a Play Store app search and an App Store web search for the name.
- An app not in the registry gets only a Google search as ``info_url`` — no
  invented website.

Pure: no network, no model calls. Mirrors the never-invent-data rule the
shopping/places agents follow for their links.
"""

from __future__ import annotations

import urllib.parse

# Well-known food-ordering / delivery apps → official website host. Only apps
# whose official domain is a stable, checkable fact belong here.
_REGISTRY: dict[str, str] = {
    "uber eats": "ubereats.com",
    "ubereats": "ubereats.com",
    "doordash": "doordash.com",
    "grubhub": "grubhub.com",
    "seamless": "seamless.com",
    "postmates": "postmates.com",
    "deliveroo": "deliveroo.com",
    "just eat": "just-eat.com",
    "justeat": "just-eat.com",
    "just eat takeaway": "just-eat.com",
    "takeaway": "takeaway.com",
    "lieferando": "lieferando.de",
    "thuisbezorgd": "thuisbezorgd.nl",
    "wolt": "wolt.com",
    "glovo": "glovoapp.com",
    "foodpanda": "foodpanda.com",
    "grab": "grab.com",
    "grabfood": "grab.com",
    "gojek": "gojek.com",
    "gofood": "gojek.com",
    "rappi": "rappi.com",
    "zomato": "zomato.com",
    "swiggy": "swiggy.com",
    "ifood": "ifood.com.br",
    "meituan": "meituan.com",
    "ele.me": "ele.me",
    "eleme": "ele.me",
    "talabat": "talabat.com",
    "hungerstation": "hungerstation.com",
    "careem": "careem.com",
    "bolt food": "bolt.eu",
    "bolt": "bolt.eu",
    "menulog": "menulog.com.au",
    "uber": "ubereats.com",
    "delivery.com": "delivery.com",
    "chownow": "chownow.com",
    "slice": "slicelife.com",
    "pedidosya": "pedidosya.com",
    "baemin": "baemin.com",
    "coupang eats": "coupangeats.com",
    "line man": "lineman.line.me",
    "lineman": "lineman.line.me",
    "yemeksepeti": "yemeksepeti.com",
    "efood": "e-food.gr",
    "wolt market": "wolt.com",
    "deliveroo hop": "deliveroo.com",
}


def _normalize(name: str) -> str:
    return " ".join((name or "").strip().lower().split())


def _quote(text: str) -> str:
    return urllib.parse.quote_plus(text)


def _play_search(name: str) -> str:
    return f"https://play.google.com/store/search?q={_quote(name)}&c=apps"


def _appstore_search(name: str) -> str:
    # Apple exposes no stable public App Store web-search deep link, so an
    # honest web search for the iOS app is the fallback (never a fake app id).
    return f"https://www.google.com/search?q={_quote(name + ' app store ios')}"


def _web_search(name: str, where: str) -> str:
    q = f"{name} food delivery app {where}".strip()
    return f"https://www.google.com/search?q={_quote(q)}"


def app_links(name: str, where: str = "") -> dict:
    """Links for one delivery app: official website (known apps only) + honest
    store searches, or a web-search ``info_url`` for an unknown app."""
    key = _normalize(name)
    host = _REGISTRY.get(key)
    if host:
        return {
            "website_url": f"https://www.{host}",
            "android_url": _play_search(name),
            "ios_url": _appstore_search(name),
            "info_url": None,
        }
    return {
        "website_url": None,
        "android_url": None,
        "ios_url": None,
        "info_url": _web_search(name, where),
    }


def attach_delivery_links(apps, where: str = "") -> list:
    """Attach link fields to each delivery-app dict in place; drop non-dicts.
    An app that already carries a non-null website keeps nothing fabricated —
    we always overwrite with server-built links. Never raises."""
    out: list = []
    for app in apps if isinstance(apps, list) else []:
        if not isinstance(app, dict):
            continue
        name = app.get("name") or ""
        app.update(app_links(name, where))
        out.append(app)
    return out
