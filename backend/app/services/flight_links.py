"""Flight booking deep links: open a search for THIS route and THESE dates.

Pure builders (no network, no LLM). Every flight result and every
multi-city leg gets a ``booking_url`` (Google Flights, the primary) and
``booking_links`` (Google Flights, Skyscanner, Kayak), built from IATA codes
and dates we already know, never from model output.

Formats — each opened in a real browser on 2026-12-21 for JFK → NRT,
2027-02-10 → 2027-02-17, before this module shipped:

* Google Flights, round trip:
  ``https://www.google.com/travel/flights?q=Flights%20to%20NRT%20from%20JFK%20on%202027-02-10%20through%202027-02-17&hl=en``
  → page "New York to Tokyo | Google Flights", JFK–NRT results labelled
  "round trip", "Track prices from New York to Tokyo departing 2027-02-10
  and returning 2027-02-17".
  One way (``...on%202027-02-10%20oneway``) → same route, results without
  "round trip", "departing 2027-02-10" only.
  Passengers (``...%20for%203%20adults``) → "Prices include required taxes +
  fees for 3 adults".
  The legacy fragment form this app used before
  (``https://www.google.com/flights#flt=JFK.NRT.2027-02-10*NRT.JFK...``)
  now lands on the generic Google Flights home page: that was the bug.
* Skyscanner: ``https://www.skyscanner.com/transport/flights/jfk/nrt/270210/270217/?adultsv2=2``
  → geo-redirected to the local market with the path and query kept
  (skyscanner.co.in/transport/flights/jfk/nrt/270210/270217/...&adultsv2=2),
  showing "New York (JFK) - Tokyo (NRT), 2 travellers, Economy, Wed 10 Feb –
  Wed 17 Feb" with results. One way (``.../jfk/nrt/270210/?adultsv2=1``) →
  "1 adult", "Wed, 10 Feb" only, with results.
* Kayak: ``https://www.kayak.com/flights/JFK-NRT/2027-02-10/2027-02-17/2adults?sort=bestflight_a``
  → page "JFK to NRT, 2/10 – 2/17", 2 travellers, sorted by Best, results.
  One way (``/flights/JFK-NRT/2027-02-10?sort=bestflight_a``): the automated
  browser got Kayak's bot check, whose ``out=`` kept the one-way path; the
  one-way path form is also documented as returning results by
  https://browse.sh/skills/kayak.com/compare-flights-9xc047 (tested
  2026-05-18). ``/1adults`` is never emitted (1 adult is Kayak's default).

Codes must be 3-letter IATA codes; a resolved city's multi-airport list
("LHR,LGW,STN") uses its first (preferred) airport. Anything unusable →
no link (``None`` / ``[]``), never a guessed one.
"""

from __future__ import annotations

import re
from datetime import date, datetime
from typing import Any
from urllib.parse import quote

_IATA = re.compile(r"^[A-Za-z]{3}$")
_ISO = re.compile(r"^(\d{4})-(\d{2})-(\d{2})$")

PROVIDER_LABELS = {
    "google_flights": "Google Flights",
    "skyscanner": "Skyscanner",
    "kayak": "Kayak",
}


def iata(value: Any) -> str | None:
    """First usable IATA code of ``value`` ("LHR,LGW" → "LHR"), upper-case,
    or None."""
    if not isinstance(value, str):
        return None
    first = value.split(",")[0].strip()
    return first.upper() if _IATA.match(first) else None


def iso_date(value: Any) -> str | None:
    """``YYYY-MM-DD`` for a date / datetime / ISO string (a valid calendar
    date), else None."""
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, str):
        text = value.strip()[:10]
        if _ISO.match(text):
            try:
                return date.fromisoformat(text).isoformat()
            except ValueError:
                return None
    return None


def _adults(n: Any) -> int:
    try:
        return max(1, min(int(n), 9))
    except (TypeError, ValueError):
        return 1


def _inputs(origin, destination, departure, ret):
    o, d, dep = iata(origin), iata(destination), iso_date(departure)
    if not (o and d and dep) or o == d:
        return None
    r = iso_date(ret) if ret is not None else None
    if r is not None and r < dep:
        r = None  # a return before departure is not a round trip we can link
    return o, d, dep, r


def google_flights(
    origin: Any, destination: Any, departure: Any, ret: Any = None, adults: Any = 1
) -> str | None:
    """Google Flights search for the route and dates (one way when ``ret`` is
    None)."""
    parts = _inputs(origin, destination, departure, ret)
    if not parts:
        return None
    o, d, dep, r = parts
    q = f"Flights to {d} from {o} on {dep}"
    q += f" through {r}" if r else " oneway"
    n = _adults(adults)
    if n > 1:
        q += f" for {n} adults"
    return f"https://www.google.com/travel/flights?q={quote(q, safe='')}&hl=en"


def skyscanner(
    origin: Any, destination: Any, departure: Any, ret: Any = None, adults: Any = 1
) -> str | None:
    """Skyscanner day view for the route and dates (codes lower-case, dates
    ``YYMMDD``)."""
    parts = _inputs(origin, destination, departure, ret)
    if not parts:
        return None
    o, d, dep, r = parts
    path = f"{o.lower()}/{d.lower()}/{dep[2:].replace('-', '')}/"
    if r:
        path += f"{r[2:].replace('-', '')}/"
    return f"https://www.skyscanner.com/transport/flights/{path}?adultsv2={_adults(adults)}"


def kayak(
    origin: Any, destination: Any, departure: Any, ret: Any = None, adults: Any = 1
) -> str | None:
    """Kayak results for the route and dates, sorted by Best."""
    parts = _inputs(origin, destination, departure, ret)
    if not parts:
        return None
    o, d, dep, r = parts
    path = f"{o}-{d}/{dep}"
    if r:
        path += f"/{r}"
    n = _adults(adults)
    if n > 1:
        path += f"/{n}adults"
    return f"https://www.kayak.com/flights/{path}?sort=bestflight_a"


_BUILDERS = (
    ("google_flights", google_flights),
    ("skyscanner", skyscanner),
    ("kayak", kayak),
)


def booking_links(
    origin: Any, destination: Any, departure: Any, ret: Any = None, adults: Any = 1
) -> list[dict]:
    """``[{provider, label, url}]`` for every provider that can link this
    search (Google Flights first); empty when codes or dates are unusable."""
    out = []
    for provider, build in _BUILDERS:
        url = build(origin, destination, departure, ret, adults)
        if url:
            out.append(
                {"provider": provider, "label": PROVIDER_LABELS[provider], "url": url}
            )
    return out
