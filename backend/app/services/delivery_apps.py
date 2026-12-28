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

# Well-known food-ordering / delivery apps → official website URL. Only apps
# whose official site is a stable, checkable fact belong here. Full URLs are
# stored (not bare hosts) so a sub-domain site such as lineman.line.me is never
# mangled into https://www.<subdomain>.
_REGISTRY: dict[str, str] = {
    "uber eats": "https://www.ubereats.com",
    "ubereats": "https://www.ubereats.com",
    "uber": "https://www.ubereats.com",
    "doordash": "https://www.doordash.com",
    "grubhub": "https://www.grubhub.com",
    "seamless": "https://www.seamless.com",
    "postmates": "https://postmates.com",
    "deliveroo": "https://deliveroo.com",
    "deliveroo hop": "https://deliveroo.com",
    "just eat": "https://www.just-eat.com",
    "justeat": "https://www.just-eat.com",
    "just eat takeaway": "https://www.just-eat.com",
    "takeaway": "https://www.takeaway.com",
    "lieferando": "https://www.lieferando.de",
    "thuisbezorgd": "https://www.thuisbezorgd.nl",
    "wolt": "https://www.wolt.com",
    "wolt market": "https://www.wolt.com",
    "glovo": "https://glovoapp.com",
    "foodpanda": "https://www.foodpanda.com",
    "grab": "https://www.grab.com",
    "grabfood": "https://www.grab.com",
    "gojek": "https://www.gojek.com",
    "gofood": "https://www.gojek.com",
    "rappi": "https://www.rappi.com",
    "zomato": "https://www.zomato.com",
    "swiggy": "https://www.swiggy.com",
    "ifood": "https://www.ifood.com.br",
    "meituan": "https://www.meituan.com",
    "ele.me": "https://www.ele.me",
    "eleme": "https://www.ele.me",
    "talabat": "https://www.talabat.com",
    "hungerstation": "https://hungerstation.com",
    "careem": "https://www.careem.com",
    "bolt food": "https://bolt.eu",
    "bolt": "https://bolt.eu",
    "menulog": "https://www.menulog.com.au",
    "delivery.com": "https://www.delivery.com",
    "chownow": "https://www.chownow.com",
    "slice": "https://slicelife.com",
    "pedidosya": "https://www.pedidosya.com",
    "baemin": "https://www.baemin.com",
    "coupang eats": "https://www.coupangeats.com",
    "line man": "https://lineman.line.me",
    "lineman": "https://lineman.line.me",
    "yemeksepeti": "https://www.yemeksepeti.com",
    "efood": "https://e-food.gr",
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
    website = _REGISTRY.get(key)
    if website:
        return {
            "website_url": website,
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
