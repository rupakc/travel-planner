"""Near Me v2: places to see / eat / shop / stay around a coordinate, from
one Gemini call grounded with Google Maps.

The model answers in natural text: a heading per group (``## See`` …) and
one place per line (``Name - why``). Google attaches Maps grounding chunks to
answers in that shape (a rigid ``GROUP|name|why`` format came back with no
chunks in 7 of 8 real calls). Every item must map to a Maps grounding chunk
whose title matches its name (chunks its grounding supports cite are tried
first) and takes the chunk's title, link and place id; a place without one
is dropped, so nothing is invented or mislabelled. Pure helpers (no network); the route makes the call.

Google's Maps grounding terms: results go only to the user who asked, are
never cached or stored (only ``place_id`` could be), and each item keeps its
Maps link and the "Google Maps" attribution (docs/Trip-Planning-Features.md,
"Live web check and Near me").
"""

import re

from ..core.places import fold_place

SECTIONS = (
    ("see", "Places to see", "See", "sights, landmarks, museums, parks"),
    ("eat", "Places to eat", "Eat", "restaurants, cafés"),
    ("shop", "Places to shop", "Shop", "shops, markets"),
    ("stay", "Places to stay", "Stay", "hotels"),
)
_IDS = {sid for sid, *_ in SECTIONS}
# Maps chunk titles read "Cafe Portugal - Google Maps"
_TITLE_SUFFIX = re.compile(r"\s*[-–—|]\s*Google Maps\s*$", re.IGNORECASE)
_REVIEW_PREFIX = re.compile(r"^Review of\s+", re.IGNORECASE)
_BULLET = re.compile(r"^\s*(?:[-*•]+|\d{1,2}[.)])\s*")
_DASHES = (" - ", " – ", " — ")
# A folded name shorter than this must equal a chunk title exactly ("Bar"
# would otherwise match any "… Bar")
_MIN_PARTIAL = 6
_MAX_SUMMARY = 200
_MAX_DESCRIPTION = 500


# The bucket a Near Me item belongs to, which the clients use to label it
# ("Popular", "Trending", "For you", "Hidden gem"). A hint for presentation
# only — never a factual claim about the place, so it invents no data.
BUCKET_POPULAR = "popular"
BUCKET_PERSONAL = "personalized"
BUCKET_GEM = "gem"
BUCKET_MIX = "mix"  # both toggles on: first half personalized, second half gems


def mode_of(personalize: bool, serendipity: bool) -> str:
    """Which recommendation mode the two toggles select."""
    if personalize and serendipity:
        return BUCKET_MIX
    if personalize:
        return BUCKET_PERSONAL
    if serendipity:
        return BUCKET_GEM
    return BUCKET_POPULAR


def _half(limit: int) -> int:
    """How many of ``limit`` items are the personalized half in mix mode
    (the first, larger half when ``limit`` is odd)."""
    return (max(1, limit) + 1) // 2


def build_prompt(
    label: str,
    lat: float,
    lng: float,
    limit: int,
    interests: list[str],
    *,
    today: str,
    personalize: bool = False,
    serendipity: bool = False,
    personal_context: str = "",
) -> tuple[str, str]:
    """(system, prompt) for one Maps-grounded call covering all four groups.
    The location itself goes to Maps as ``lat_lng`` (retrieval config).

    The two toggles shape what is asked for, as set operations on "places
    near me":

    - neither (default): the most popular and currently trending, well-known,
      highly-rated places;
    - personalize: places that match the traveller's tastes and interests;
    - serendipity: hidden gems and off-the-beaten-path surprises;
    - both: a half-and-half split per group — the first half personalized,
      the second half serendipitous gems aligned with those tastes.
    """
    system = f"Today is {today}."
    groups = ", ".join(f"'## {head}' ({hint})" for _, _, head, hint in SECTIONS)
    likes = personal_context.strip() or ", ".join(i for i in interests if i)[:300]
    mode = mode_of(personalize, serendipity)

    if mode == BUCKET_MIX:
        half = _half(limit)
        guidance = (
            f"Under each heading list up to {limit} places, one per line, in "
            f"two halves and in this order: FIRST up to {half} places that "
            "best match my tastes and interests"
            + (f" ({likes})" if likes else "")
            + f"; THEN up to {limit - half} hidden-gem, off-the-beaten-path, "
            "locally loved surprises that still suit those tastes. Keep that "
            "order. For each place write the exact Google Maps name, then "
            "' - ' and one short sentence on why it is worth a visit."
        )
    else:
        if mode == BUCKET_PERSONAL:
            flavour = (
                "Choose places that best match my tastes and interests"
                + (f" ({likes})" if likes else "")
                + ". Favour spots aligned with what I enjoy."
            )
        elif mode == BUCKET_GEM:
            flavour = (
                "Favour hidden gems and off-the-beaten-path spots: "
                "lesser-known, locally loved places that bring delight and "
                "surprise. Avoid the most obvious, crowded tourist traps and "
                "chains."
            )
        else:  # BUCKET_POPULAR
            flavour = (
                "Choose the most popular and currently trending, well-known, "
                "highly-rated places — the spots most visitors and locals "
                "rate highly right now."
            )
        guidance = (
            f"{flavour} Under each heading list up to {limit} places, one per "
            "line: the exact Google Maps name, then ' - ' and one short "
            "sentence on why it is worth a visit."
        )

    prompt = (
        f"Recommend places near me (I'm near {label}) in four groups, each "
        f"under its own heading line: {groups}. {guidance}"
    )
    return system, prompt


def _clean(text: str) -> str:
    return re.sub(r"[*_`]+", "", text or "").strip()


def clean_title(title: str) -> str:
    """A Maps chunk title without Google's " - Google Maps" suffix, or the
    "Review of " prefix of a chunk that links to a review of the place."""
    title = _TITLE_SUFFIX.sub("", (title or "").strip()).strip()
    return _REVIEW_PREFIX.sub("", title).strip()


def _trim_summary(why: str, name: str, title: str) -> str:
    """Drop the part of a title the line split into its summary: "Isla &
    Co. - Midtown - Trendy brunch" → name "Isla & Co.", summary "Midtown -
    Trendy brunch"; the item is titled "Isla & Co. - Midtown", so the
    summary becomes "Trendy brunch"."""
    if not name or not title.lower().startswith(name.lower()):
        return why
    extra = title[len(name) :].strip(" -–—:")
    if extra and why.lower().startswith(extra.lower()):
        return why[len(extra) :].lstrip(" -–—:").strip()
    return why


def _place_id(raw) -> str | None:
    """ "places/ChIJ…" → "ChIJ…" (the id the Places API and Maps URLs use)."""
    if not isinstance(raw, str) or not raw.strip():
        return None
    return raw.strip().removeprefix("places/") or None


# Words that name a section anywhere in a heading line
_KEYWORDS = {
    "see": "see",
    "sight": "see",
    "sights": "see",
    "sightseeing": "see",
    "eat": "eat",
    "eating": "eat",
    "food": "eat",
    "restaurant": "eat",
    "restaurants": "eat",
    "drink": "eat",
    "drinks": "eat",
    "shop": "shop",
    "shops": "shop",
    "shopping": "shop",
    "market": "shop",
    "markets": "shop",
    "stay": "stay",
    "staying": "stay",
    "hotel": "stay",
    "hotels": "stay",
    "sleep": "stay",
}
_FULL_BOLD = re.compile(r"^\s*(\*\*|__)(?P<inner>.+?)\1\s*:?\s*$")
RESET = ""  # a heading naming no section: items under it are dropped


def _heading(line: str) -> str | None:
    """For a heading line — ``#``-prefixed, fully bold, or a bare section
    word ("Shop", "Places to stay") — the section it names, or ``RESET``
    when it names none or more than one; None for any other line.

    The section is found from keywords anywhere in the heading, so "## Eat
    (restaurants, cafés)", "### 🍽️ Eat", "## Where to eat" and "## 1. See"
    all work; a heading that names no section stops the previous one, so
    its items are dropped rather than misfiled."""
    stripped = line.strip()
    bold = _FULL_BOLD.match(stripped)
    words = re.findall(r"[a-z]+", fold_place(_clean(stripped)))
    found = {_KEYWORDS[w] for w in words if w in _KEYWORDS}
    if stripped.startswith("#") or bold:
        return found.pop() if len(found) == 1 else RESET
    # a bare line: only a section word, optionally "places to …"
    text = " ".join(words).removeprefix("places to ").strip()
    return _KEYWORDS.get(text) if text in _KEYWORDS else None


def _split(line: str) -> tuple[str, str]:
    """(name, why) of an item line: split on the first dash separator
    (" - ", " – ", " — "); only when there is none, on the first ": " —
    so "MUDE: Museu do Design - why" keeps its whole name."""
    body = _clean(_BULLET.sub("", line, count=1))
    for seps in (_DASHES, (": ",)):
        cuts = [(body.find(s), s) for s in seps if body.find(s) > 0]
        if cuts:
            at, sep = min(cuts)
            return body[:at].strip(), body[at + len(sep) :].strip()
    return body.strip(), ""


def _maps_chunks(chunks: list[dict]) -> dict[int, dict]:
    """Maps chunks with a link, by their index in ``chunks`` (supports refer
    to that index), once per link, titles cleaned."""
    out: dict[int, dict] = {}
    seen: set[str] = set()
    for i, c in enumerate(chunks):
        uri = c.get("uri")
        if c.get("kind") != "maps" or not isinstance(uri, str):
            continue
        if not uri.startswith(("https://", "http://")) or uri in seen:
            continue
        seen.add(uri)
        raw = _TITLE_SUFFIX.sub("", (c.get("title") or "").strip())
        out[i] = {
            **c,
            "title": clean_title(raw),
            "review": bool(_REVIEW_PREFIX.match(raw)),
        }
    return out


def _title_match(folded: str, candidates: list[dict]) -> dict | None:
    """An exact (folded) title first, else the closest title containing the
    name or contained in it as whole words, the shorter at least 6
    characters and half the longer ("Time Out Market" ↔ "Time Out Market
    Lisboa"; never "Lisbon" ↔ "Lisbon Cathedral Cloister Ruins"). A place's
    own chunk wins over a "Review of …" chunk of it."""
    candidates = sorted(candidates, key=lambda c: bool(c.get("review")))
    for c in candidates:
        if fold_place(c["title"]) == folded:
            return c
    if len(folded) < _MIN_PARTIAL:
        return None
    best, best_gap = None, None
    for c in candidates:
        title = fold_place(c["title"])
        short, long_ = sorted((title, folded), key=len)
        if (
            len(short) < _MIN_PARTIAL
            or len(short) * 2 < len(long_)
            or f" {short} " not in f" {long_} "
        ):
            continue
        gap = (abs(len(title) - len(folded)), bool(c.get("review")))
        if best_gap is None or gap < best_gap:
            best, best_gap = c, gap
    return best


def _match(
    name: str,
    line: str,
    maps: dict[int, dict],
    supports: list[dict],
    used: set[str],
) -> dict | None:
    """The chunk an item line refers to, or None (the line is dropped).

    A chunk is only ever taken when its cleaned title matches the line's
    name (``_title_match``: folded exact, or containment either way for
    names of 6+ characters). Supports only set the order: chunks a support
    covering this line cites are tried first, then every other chunk. A
    support's chunk is never taken on the support alone — real answers
    cite neighbouring places' chunks ("Carmo Convent" backed by the Time Out
    Market chunk), and a wrong name and link on a card is worse than none."""
    folded = fold_place(name)
    if not folded:
        return None
    flat = fold_place(_clean(line))
    for s in supports:
        seg = fold_place(_clean(s.get("text") or ""))
        if not seg or not (seg == folded or seg in flat or folded in seg):
            continue
        backing = [
            maps[i]
            for i in s.get("chunks") or []
            if i in maps and maps[i]["uri"] not in used
        ]
        hit = _title_match(folded, backing)
        if hit is not None:
            return hit
    free = [c for c in maps.values() if c["uri"] not in used]
    return _title_match(folded, free)


def maps_chunk_count(chunks: list[dict]) -> int:
    return len(_maps_chunks(chunks))


def parse_sections(
    text: str,
    chunks: list[dict],
    limit: int,
    supports: list[dict] | None = None,
    *,
    mode: str = BUCKET_POPULAR,
) -> tuple[list[dict], list[dict]]:
    """(sections, sources) from the grounded answer: four sections in a
    fixed order (each possibly empty, at most ``limit`` items), and every
    Maps chunk with a link as ``{"title", "uri"}``.

    Each item also carries a ``bucket`` (``mode``; in ``mix`` mode the first
    ``_half(limit)`` of a section are ``personalized`` and the rest ``gem``)
    and, when Google supplied them, a ``description`` and real ``reviews``."""
    maps = _maps_chunks(chunks)
    supports = supports or []
    items: dict[str, list[dict]] = {sid: [] for sid in _IDS}
    used: set[str] = set()
    places: set[str] = set()
    section = None
    for line in (text or "").splitlines():
        if not line.strip():
            continue
        heading = _heading(line)
        if heading is not None:
            section = heading or None  # RESET: drop items until the next one
            continue
        if section is None or len(items[section]) >= limit:
            continue
        name, why = _split(line)
        if not name:
            continue
        chunk = _match(name, line, maps, supports, used)
        if chunk is None:
            continue
        used.add(chunk["uri"])
        # one card per place: a review chunk (or a second chunk) of a place
        # already listed is skipped
        place = _place_id(chunk.get("place_id")) or fold_place(chunk["title"])
        if place in places:
            continue
        places.add(place)
        title = chunk["title"] or name
        index = len(items[section])
        if mode == BUCKET_MIX:
            bucket = BUCKET_PERSONAL if index < _half(limit) else BUCKET_GEM
        else:
            bucket = mode
        item = {
            "name": title,
            "summary": _trim_summary(why, name, title)[:_MAX_SUMMARY],
            "maps_uri": chunk["uri"],
            "place_id": _place_id(chunk.get("place_id")),
            "category": section,
            "bucket": bucket,
        }
        description = chunk.get("text")
        if isinstance(description, str) and description.strip():
            item["description"] = description.strip()[:_MAX_DESCRIPTION]
        reviews = chunk.get("reviews")
        if isinstance(reviews, list) and reviews:
            item["review_quotes"] = reviews
        items[section].append(item)
    sections = [
        {"id": sid, "title": title, "items": items[sid]} for sid, title, *_ in SECTIONS
    ]
    sources = [{"title": c["title"], "uri": c["uri"]} for c in maps.values()]
    return sections, sources
