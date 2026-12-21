"""Walking tours: complete provider text, never truncated (#5).

Listing descriptions are cleaned but kept whole; a missing or cut-off listing
text is completed from the tour's own detail page (SSRF-safe fetch, stubbed
here with httpx.MockTransport and a fake resolver: no network).
"""

import json
from unittest.mock import AsyncMock, patch

import httpx
import pytest

from app.core.cache import get_cache
from app.schemas.request import TravelSearchRequest
from app.services import walking_tours
from app.services.link_fetch import LinkFetchError
from app.services.walking_tours import (
    clean_text,
    enrich_tour_details,
    extract_tour_about,
    looks_truncated,
    merge_about,
    parse_jsonld_tours,
)

PUBLIC_IP = "93.184.216.34"

# > 1000 characters of provider text with paragraphs, HTML and entities.
PARAS = [
    "Discover the Gothic Quarter on a relaxed three-hour stroll led by a local "
    "historian who has lived in Barcelona all her life. We start at Plaça Nova, "
    "beside the remains of the Roman wall, and wind through medieval lanes that "
    "most visitors never find.",
    "Along the way you will hear how the city grew from the Roman colony of "
    "Barcino into a Mediterranean trading power, why the cathedral took six "
    "centuries to finish, and how the Jewish quarter of El Call thrived and "
    "vanished. Expect stories of plague, siege, revolution & football — and "
    "plenty of tips on where locals really eat.",
    "The tour ends near Santa Maria del Mar, the 'cathedral of the sea', built "
    "by the stevedores of La Ribera who carried every stone on their backs. "
    "There is no fixed price: at the end you pay what you think the tour was "
    "worth. Comfortable shoes are recommended because the old streets are "
    "uneven, and the route is not suitable for wheelchairs.",
    "Groups are kept small so everyone can hear the guide, and questions are "
    "welcome at every stop. The tour runs in English every day of the year, "
    "rain or shine, and finishes close to the metro so you can easily carry "
    "on exploring the rest of the city afterwards.",
]
FULL_TEXT = "\n\n".join(PARAS)
LONG_HTML = "".join(f"<p>{p.replace('&', '&amp;')}</p>" for p in PARAS)


@pytest.fixture(autouse=True)
def _clear_cache():
    get_cache().clear()
    walking_tours.clear_detail_cache()
    yield
    get_cache().clear()
    walking_tours.clear_detail_cache()


def _resolver(table=None):
    table = table or {}

    async def resolve(host: str) -> list[str]:
        if host in table:
            return table[host]
        if host.endswith(("guruwalk.com", "freewalkingtour.com", "neweuropetours.eu")):
            return [PUBLIC_IP]
        raise LinkFetchError("unreachable", "no such host")

    return resolve


def _client(pages: dict[str, tuple[int, str]], calls: list | None = None):
    def handler(request: httpx.Request) -> httpx.Response:
        url = f"https://{request.headers['host']}{request.url.raw_path.decode()}"
        if calls is not None:
            calls.append(url)
        status, body = pages.get(url, (404, ""))
        return httpx.Response(
            status, text=body, headers={"content-type": "text/html; charset=utf-8"}
        )

    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def _tour(i=0, provider_key="guruwalk", description=None, **kw):
    domain = walking_tours.PROVIDERS[provider_key]["domain"]
    host = (
        "freewalkingtour.com" if provider_key == "freewalkingtour" else f"www.{domain}"
    )
    return {
        "id": f"{provider_key}-x-{i}",
        "name": f"Tour {i}",
        "provider": walking_tours.PROVIDERS[provider_key]["name"],
        "provider_key": provider_key,
        "url": f"https://{host}/walks/{i}-tour",
        "image_url": None,
        "description": description,
        "rating": 4.8,
        "review_count": 100,
        "duration": "2h",
        "price_note": "Free · tip-based",
        "city": "Barcelona",
        "reason": None,
        "top_pick": False,
        **kw,
    }


def _detail_page(body_html: str = LONG_HTML, ld: dict | None = None) -> str:
    script = (
        f'<script type="application/ld+json">{json.dumps(ld)}</script>' if ld else ""
    )
    return (
        "<html><head>"
        '<meta property="og:description" content="Discover the Gothic Quarter...">'
        f"{script}</head><body>"
        '<nav class="nav about-menu"><p>About us — careers, press and more links '
        "that are not part of any tour description at all.</p></nav>"
        f'<section class="tour-description">{body_html}</section>'
        '<div class="reviews-summary"><p>Great tour, our guide was amazing and '
        "funny, highly recommended to everyone visiting!</p></div>"
        '<footer class="footer-about"><p>GuruWalk S.L. — about our company and '
        "our mission to connect travellers with local guides.</p></footer>"
        "</body></html>"
    )


# --- cleaning keeps every word ---------------------------------------------


def test_clean_text_keeps_long_text_whole_and_paragraphs():
    text = clean_text(LONG_HTML)
    assert len(text) > 1000
    assert text == FULL_TEXT
    assert "\n\n" in text and not text.endswith(("…", "..."))


def test_clean_text_strips_escaped_html_entities_and_whitespace():
    raw = "&lt;p&gt;Old&nbsp;Town   &amp; harbour&lt;/p&gt;&lt;p&gt;Second\u200b part.&lt;/p&gt;"
    assert clean_text(raw) == "Old Town & harbour\n\nSecond part."
    assert clean_text("A<br>B<br/>C") == "A\nB\nC"
    assert clean_text("Great walk. Read more") == "Great walk."
    assert clean_text("Kids <12 go free.") == "Kids <12 go free."
    assert clean_text("   ") is None
    assert clean_text(None) is None


def test_looks_truncated():
    assert looks_truncated(None) and looks_truncated("")
    assert looks_truncated("A walk through the old town...")
    assert looks_truncated("A walk through the old town…")
    assert looks_truncated("A walk through the old town and its hid")
    assert not looks_truncated("A walk through the old town.")


def test_jsonld_listing_description_survives_intact():
    ev = {
        "@type": "Event",
        "name": "Gothic Quarter",
        "url": "https://www.guruwalk.com/walks/1-gothic",
        "description": LONG_HTML,
    }
    html = f'<script type="application/ld+json">{json.dumps([ev])}</script>'
    [tour] = parse_jsonld_tours(html, "guruwalk", "Barcelona")
    assert tour["description"] == FULL_TEXT
    assert len(tour["description"]) > 1000


def test_walking_tour_schema_accepts_about():
    from app.schemas.travel import WalkingTour

    tour = WalkingTour(**_tour(description="Short.", about=FULL_TEXT))
    assert tour.about == FULL_TEXT


# --- detail-page extraction ---------------------------------------------------


def test_extract_prefers_full_description_over_meta_and_skips_chrome():
    about = extract_tour_about(_detail_page())
    assert about == FULL_TEXT
    assert "careers" not in about and "GuruWalk S.L." not in about
    assert "highly recommended" not in about


def test_extract_reads_jsonld_description():
    ld = {"@type": "TouristTrip", "name": "Gothic", "description": LONG_HTML}
    about = extract_tour_about(_detail_page(body_html="<p>Short teaser.</p>", ld=ld))
    assert about == FULL_TEXT


def test_extract_ignores_organization_jsonld_and_empty_pages():
    ld = {"@type": "Organization", "description": "x" * 2000}
    assert (
        extract_tour_about(
            f'<script type="application/ld+json">{json.dumps(ld)}</script>'
        )
        is None
    )
    assert extract_tour_about("<html><body></body></html>") is None
    assert extract_tour_about("not html at all <<<") is None


def test_extract_ignores_other_tours_on_the_page():
    tour = {"name": "Gothic Quarter", "url": "https://www.guruwalk.com/walks/1-gothic"}
    other = {
        "@type": "Event",
        "name": "Other",
        "url": "https://www.guruwalk.com/walks/9",
        "description": "Another tour entirely. " * 80,
    }
    mine = {
        "@type": "Event",
        "name": "Gothic Quarter",
        "url": "https://www.guruwalk.com/walks/1-gothic/",
        "description": LONG_HTML,
    }
    ld = f'<script type="application/ld+json">{json.dumps([other, mine])}</script>'
    assert extract_tour_about(ld, tour) == FULL_TEXT
    # Unmatched multiple nodes: none is trusted.
    assert (
        extract_tour_about(ld, {"name": "X", "url": "https://www.guruwalk.com/x"})
        is None
    )
    # Related-tour cards with description blocks are skipped.
    html = (
        '<div class="tour-description"><p>The real tour text of this walk, complete and whole.</p></div>'
        '<div class="related-tours"><div class="card"><div class="description"><p>'
        + "Some other tour teaser text. " * 40
        + "</p></div></div></div>"
    )
    assert (
        extract_tour_about(html)
        == "The real tour text of this walk, complete and whole."
    )


def test_merge_about_rules():
    teaser = PARAS[0][:150] + "..."
    merged = merge_about(_tour(description=teaser), FULL_TEXT)
    assert merged["about"] == FULL_TEXT
    assert merged["description"] == FULL_TEXT  # cut-off teaser completed
    # Missing description: filled for older clients too.
    merged = merge_about(_tour(description=None), FULL_TEXT)
    assert merged["description"] == merged["about"] == FULL_TEXT
    # A complete listing text is never replaced; about only if it says more.
    complete = "A different, complete listing sentence."
    merged = merge_about(_tour(description=complete), FULL_TEXT)
    assert merged["description"] == complete and merged["about"] == FULL_TEXT
    same = merge_about(_tour(description=FULL_TEXT), "Shorter text here, really short.")
    assert "about" not in same and same["description"] == FULL_TEXT
    # A teaser that the detail text does not continue stays as it was.
    other = merge_about(_tour(description="Unrelated teaser text..."), FULL_TEXT)
    assert (
        other["description"] == "Unrelated teaser text..."
        and other["about"] == FULL_TEXT
    )
    assert "about" not in merge_about(_tour(description="x..."), None)


# --- enrichment (stubbed network) ---------------------------------------------


async def test_enrich_fills_about_for_teasers_and_missing_text():
    teaser = _tour(0, description=PARAS[0][:120] + "…")
    missing = _tour(1, provider_key="freewalkingtour", description=None)
    complete = _tour(2, description="A complete description of the tour.")
    pages = {
        teaser["url"]: (200, _detail_page()),
        missing["url"]: (200, _detail_page()),
    }
    calls: list[str] = []
    async with _client(pages, calls) as client:
        out = await enrich_tour_details(
            [teaser, missing, complete], client=client, resolver=_resolver()
        )
    assert [t["id"] for t in out] == [teaser["id"], missing["id"], complete["id"]]
    assert out[0]["about"] == FULL_TEXT and out[0]["description"] == FULL_TEXT
    assert out[1]["about"] == FULL_TEXT and out[1]["description"] == FULL_TEXT
    assert len(out[0]["about"]) > 1000
    assert "about" not in out[2]
    assert sorted(calls) == sorted(
        [teaser["url"], missing["url"]]
    )  # complete one not fetched
    assert "about" not in teaser  # inputs untouched


async def test_enrich_is_cached_including_missing_pages():
    tours = [_tour(0), _tour(1)]
    pages = {tours[0]["url"]: (200, _detail_page())}
    calls: list[str] = []
    async with _client(pages, calls) as client:
        await enrich_tour_details(tours, client=client, resolver=_resolver())
        out = await enrich_tour_details(tours, client=client, resolver=_resolver())
    assert len(calls) == 2  # each page once, 404 included
    assert out[0]["about"] == FULL_TEXT and "about" not in out[1]


async def test_enrich_failures_keep_listing_text_and_are_not_cached():
    tour = _tour(0, description="Teaser...")

    def boom(request):
        raise httpx.ConnectError("down", request=request)

    async with httpx.AsyncClient(transport=httpx.MockTransport(boom)) as client:
        [out] = await enrich_tour_details([tour], client=client, resolver=_resolver())
    assert out["description"] == "Teaser..." and "about" not in out
    assert (
        walking_tours._detail_cache_key(tour["url"]) not in walking_tours._DETAIL_CACHE
    )


async def test_enrich_never_fetches_off_provider_or_private_hosts():
    off_site = _tour(0)
    off_site["url"] = "https://evil.example/walks/0"
    private = _tour(1)
    calls: list[str] = []
    resolver = _resolver({"www.guruwalk.com": ["10.0.0.5"]})
    async with _client({}, calls) as client:
        out = await enrich_tour_details(
            [off_site, private], client=client, resolver=resolver
        )
    assert calls == []
    assert all("about" not in t for t in out)


async def test_enrich_rejects_redirect_off_provider_site():
    tour = _tour(0)

    def handler(request):
        return httpx.Response(302, headers={"location": "https://example.org/x"})

    resolver = _resolver({"example.org": [PUBLIC_IP]})
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        [out] = await enrich_tour_details([tour], client=client, resolver=resolver)
    assert "about" not in out


async def test_enrich_respects_budget(monkeypatch):
    import asyncio

    monkeypatch.setattr(walking_tours, "_DETAIL_BUDGET", 0.05)

    async def slow(tour, client, resolver):
        await asyncio.sleep(5)
        return FULL_TEXT

    monkeypatch.setattr(walking_tours, "_fetch_about", slow)
    [out] = await enrich_tour_details(
        [_tour(0)], client=_client({}), resolver=_resolver()
    )
    assert "about" not in out


async def test_enrich_caps_number_of_pages(monkeypatch):
    monkeypatch.setattr(walking_tours, "_DETAIL_MAX_TOURS", 2)
    seen = []

    async def fake(tour, client, resolver):
        seen.append(tour["id"])
        return FULL_TEXT

    monkeypatch.setattr(walking_tours, "_fetch_about", fake)
    out = await enrich_tour_details([_tour(i) for i in range(5)], client=_client({}))
    assert len(seen) == 2
    assert sum("about" in t for t in out) == 2


async def test_default_client_sends_honest_user_agent():
    request = httpx.Request("GET", "https://www.guruwalk.com/")
    request.headers["User-Agent"] = "Mozilla/5.0 Chrome"
    await walking_tours._with_honest_agent(request)
    assert request.headers["User-Agent"].startswith("VoyagerTravelPlanner/1.0")


# --- agent wiring ------------------------------------------------------------


async def test_agent_returns_enriched_results():
    from app.agents.walking_tours_agent import WalkingToursAgent

    agent = WalkingToursAgent.__new__(WalkingToursAgent)
    agent.execute = AsyncMock(return_value={"recommendations": []})
    tour = _tour(0, description="Teaser...")
    source = {
        "provider": "GuruWalk",
        "provider_key": "guruwalk",
        "city": "Barcelona",
        "url": "https://www.guruwalk.com/barcelona",
        "count": 1,
        "status": "ok",
    }

    async def fake_enrich(tours):
        return [merge_about(t, FULL_TEXT) for t in tours]

    req = TravelSearchRequest(
        origin="New York, USA",
        destination="Barcelona, Spain",
        departure_date="2026-07-20",
        return_date="2026-07-27",
        nationality="American",
    )
    with (
        patch(
            "app.agents.walking_tours_agent.fetch_city_tours",
            AsyncMock(return_value=([tour], [source])),
        ),
        patch("app.agents.walking_tours_agent.enrich_tour_details", fake_enrich),
    ):
        result = await agent.run(req)
    [out] = result["results"]
    assert out["about"] == FULL_TEXT
    assert len(out["about"]) > 1000
