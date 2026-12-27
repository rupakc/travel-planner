"""Rental-car "More Info" deep links: a search for THIS provider at THIS
destination.

Pure (no network, no LLM) and never a provider URL written by the model —
exactly the deterministic search-link pattern already used for flights
(``services/flight_links.py``) and for activities (``agents/activities_agent.py``
``_build_search_url``).

Every rental-car card in Getting Around must carry a working "More Info"
link. Verified URL enrichment replaces this with the provider's real official
site when it finds one, but a card is never left without a link.
"""

from __future__ import annotations

import re
import unicodedata
from urllib.parse import quote_plus

_SEARCH_URL = "https://www.google.com/search?q={q}"


def _sanitize(text: str) -> str:
    """Plain ASCII words separated by single spaces — safe for a search URL.

    Strips accents (á→a, ñ→n), drops any non-alphanumeric punctuation
    (ampersands, commas, dots), collapses whitespace. Mirrors the activities
    agent's ``_sanitize_query`` so both affordances behave identically.
    """
    text = (
        unicodedata.normalize("NFKD", text or "")
        .encode("ascii", "ignore")
        .decode("ascii")
    )
    text = re.sub(r"[^a-zA-Z0-9 ]", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def rental_search_url(provider_name: str | None, destination: str | None) -> str:
    """A Google search for ``<provider> car rental <destination>``.

    Always returns an ``https`` URL (never ``None``/empty): with no provider it
    searches "car rental <destination>"; with nothing at all, "car rental".
    The destination keeps only its city token (country/anything after a comma
    is trimmed) so the query stays tight.
    """
    name = " ".join(_sanitize(provider_name or "").split()[:6])
    dest = _sanitize((destination or "").split(",")[0])
    parts = [p for p in (name, "car rental", dest) if p]
    q = quote_plus(" ".join(parts)) or quote_plus("car rental")
    return _SEARCH_URL.format(q=q)
