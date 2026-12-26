"""item_images: real hero images for hotels/activities/places_to_see/events (C5).

No network: the page fetcher and the Wikipedia transport are stubbed."""

from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace

import httpx
import pytest

from app.services import item_images, link_fetch, serp_flights
from app.services.image_review import Verdict
from app.services.link_fetch import FetchedPage, LinkFetchError


def set_review(monkeypatch, rule, captured=None):
    """Stub the quick-pass subject check: ``rule(candidate)`` → Verdict or None."""

    async def review(cands):
        if captured is not None:
            captured.extend(cands)
        return {i: v for i, c in enumerate(cands) if (v := rule(c)) is not None}

    monkeypatch.setattr(item_images, "_reviewer", review)


@pytest.fixture(autouse=True)
def _isolated(monkeypatch):
    item_images.clear_cache()

    async def no_pages(url):  # any unexpected page fetch fails loudly
        raise AssertionError(f"unexpected page fetch {url}")

    def no_wiki(request):
        raise AssertionError(f"unexpected Wikipedia call {request.url}")

    async def no_search(query):  # web image search off unless a test opts in
        return []

    async def no_rest(url):  # Wikipedia REST summary off unless a test opts in
        raise LinkFetchError("not_found", "nf")

    monkeypatch.setattr(item_images, "_page_fetcher", no_pages)
    monkeypatch.setattr(item_images, "_transport", httpx.MockTransport(no_wiki))
    monkeypatch.setattr(item_images, "_image_search", no_search)
    monkeypatch.setattr(item_images, "_ddg_image_search", no_search)
    monkeypatch.setattr(item_images, "_rest_fetcher", no_rest)
    monkeypatch.setattr(item_images.settings, "serpapi_key", "", raising=False)
    # Feature ships off by default; these tests exercise the pipeline logic.
    monkeypatch.setattr(
        item_images.settings, "item_images_enabled", True, raising=False
    )
    yield
    item_images.clear_cache()


REQ = SimpleNamespace(destination="Tokyo", destinations=None)


def run(coro):
    return asyncio.run(coro)


def page_html(title: str, image: str | None, extra: str = "") -> str:
    og = f'<meta property="og:image" content="{image}">' if image else ""
    return (
        f'<html><head><meta property="og:title" content="{title}">{og}{extra}'
        f"</head><body><p>{title}</p></body></html>"
    )


def stub_pages(monkeypatch, pages: dict[str, tuple[str, str]], calls=None):
    """pages: url -> (final_url, html)."""

    async def fetch(url):
        if calls is not None:
            calls.append(url)
        if url not in pages:
            raise LinkFetchError("not_found", "nf")
        final, html = pages[url]
        return FetchedPage(final, "text/html", html)

    monkeypatch.setattr(item_images, "_page_fetcher", fetch)


def wiki_handler(search_pages, file_meta, calls=None):
    def handle(request: httpx.Request):
        if calls is not None:
            calls.append(dict(request.url.params))
        params = request.url.params
        assert "VoyagerTravelPlanner" in request.headers["user-agent"]
        if params.get("generator") == "search":
            return httpx.Response(200, json={"query": {"pages": search_pages}})
        if params.get("prop") == "imageinfo":
            if file_meta is None:
                return httpx.Response(200, json={"query": {"pages": [{}]}})
            return httpx.Response(
                200, json={"query": {"pages": [{"imageinfo": [file_meta]}]}}
            )
        return httpx.Response(400)

    return handle


SENSOJI_PAGE = {
    "index": 1,
    "title": "Sensō-ji",
    "pageimage": "Sensoji_2023.jpg",
    "description": "Buddhist temple in Asakusa, Tokyo, Japan",
    "extract": "Sensō-ji is an ancient Buddhist temple located in Asakusa, Tokyo.",
    "thumbnail": {
        "source": "https://upload.wikimedia.org/wikipedia/commons/thumb/a/ab/"
        "Sensoji_2023.jpg/960px-Sensoji_2023.jpg"
    },
}
SENSOJI_META = {
    "thumburl": "https://upload.wikimedia.org/wikipedia/commons/thumb/a/ab/"
    "Sensoji_2023.jpg/960px-Sensoji_2023.jpg",
    "url": "https://upload.wikimedia.org/wikipedia/commons/a/ab/Sensoji_2023.jpg",
    "descriptionurl": "https://commons.wikimedia.org/wiki/File:Sensoji_2023.jpg",
    "extmetadata": {
        "LicenseShortName": {"value": "CC BY-SA 4.0"},
        "Artist": {
            "value": '<a href="//commons.wikimedia.org/wiki/User:Jo">Jo Doe</a>'
        },
    },
}


# ── og:image ────────────────────────────────────────────────────────────────


def test_og_image_relative_url_resolved_against_final_url(monkeypatch):
    stub_pages(
        monkeypatch,
        {
            "https://hotel.example.com/park-hyatt": (
                "https://www.hotel.example.com/en/park-hyatt-tokyo",
                page_html("Park Hyatt Tokyo | Official", "/media/hero-lobby.jpg"),
            )
        },
    )
    data = {
        "results": [
            {
                "name": "Park Hyatt Tokyo",
                "booking_url": "https://hotel.example.com/park-hyatt",
            }
        ]
    }
    out = run(item_images.attach_images("hotels", data, REQ))
    img = out["results"][0]["image"]
    assert img == {
        "url": "https://www.hotel.example.com/media/hero-lobby.jpg",
        "source": "og",
        "alt": "Park Hyatt Tokyo",
        "attribution": "hotel.example.com",
        "license": None,
        "page_url": "https://www.hotel.example.com/en/park-hyatt-tokyo",
    }
    assert "image" not in data["results"][0]  # input not mutated


def test_extract_og_prefers_secure_url_and_reads_twitter_fallback():
    html = (
        '<head><meta name="twitter:image" content="//cdn.example.com/t.jpg">'
        "<title>X</title></head>"
    )
    meta = item_images.extract_og_image(html, "https://example.com/a/b")
    assert meta["url"] == "https://cdn.example.com/t.jpg"
    assert meta["title"] == "X"
    html2 = (
        '<head><meta property="og:image" content="http://a.example.com/x.jpg">'
        '<meta property="og:image:secure_url" content="https://a.example.com/x.jpg">'
        "</head>"
    )
    assert (
        item_images.extract_og_image(html2, "https://e.com")["url"]
        == "https://a.example.com/x.jpg"
    )


@pytest.mark.parametrize(
    "url",
    [
        "javascript:alert(1)",
        "data:image/png;base64,AAAA",
        "http://cdn.example.com/photo.jpg",
        "ftp://cdn.example.com/photo.jpg",
        "https://192.168.1.10/photo.jpg",
        "https://[::1]/photo.jpg",
        "https://localhost/photo.jpg",
        "https://printer.local/photo.jpg",
        "https://user:pw@cdn.example.com/photo.jpg",
        "https://cdn.example.com:8443/photo.jpg",
        "https://cdn.example.com/brand/site-logo.png",
        "https://cdn.example.com/img/favicon-192.png",
        "https://cdn.example.com/hero.svg",
        "https://cdn.example.com/p.gif",
        "https://cdn.example.com/track/pixel.jpg",
        "https://cdn.example.com/photo.jpg?w=1",
        "",
        None,
    ],
)
def test_unacceptable_image_urls_rejected(url):
    assert item_images.acceptable_image_url(url) is None


def test_declared_small_size_rejected_and_good_url_kept():
    good = "https://cdn.example.com/photos/temple-front.jpg"
    assert item_images.acceptable_image_url(good) == good
    assert item_images.acceptable_image_url(good, "1200", "630") == good
    assert item_images.acceptable_image_url(good, "1", "1") is None


def test_og_invalid_scheme_on_page_gives_no_image(monkeypatch):
    stub_pages(
        monkeypatch,
        {
            "https://e.example.com/fireworks": (
                "https://e.example.com/fireworks",
                page_html("Sumida River Fireworks Festival", "javascript:alert(1)"),
            )
        },
    )
    # Wikipedia finds nothing either
    monkeypatch.setattr(
        item_images, "_transport", httpx.MockTransport(wiki_handler([], None))
    )
    data = {
        "results": [
            {
                "name": "Sumida River Fireworks Festival",
                "url": "https://e.example.com/fireworks",
                "image": {"url": "https://model.example/fake.jpg", "source": "x"},
            }
        ]
    }
    out = run(item_images.attach_images("events", data, REQ))
    assert "image" not in out["results"][0]  # untrusted model image dropped too


def test_og_page_title_must_name_the_item(monkeypatch):
    stub_pages(
        monkeypatch,
        {
            "https://www.example-tours.com/home": (
                "https://www.example-tours.com/home",
                page_html(
                    "Example Tours — Japan experiences", "https://c.example.com/a.jpg"
                ),
            )
        },
    )
    monkeypatch.setattr(
        item_images, "_transport", httpx.MockTransport(wiki_handler([], None))
    )
    data = {
        "results": [
            {
                "name": "Tsukiji Outer Market Food Tour",
                "booking_url": "https://www.example-tours.com/home",
            }
        ]
    }
    out = run(item_images.attach_images("activities", data, REQ))
    assert "image" not in out["results"][0]


def test_search_pages_are_never_fetched(monkeypatch):
    calls: list[str] = []
    stub_pages(monkeypatch, {}, calls)
    monkeypatch.setattr(
        item_images, "_transport", httpx.MockTransport(wiki_handler([], None))
    )
    data = {
        "results": [
            {
                "name": "Robot Show",
                "booking_url": "https://www.getyourguide.com/s/?q=Robot+Show+Tokyo&et=2",
            },
            {
                "name": "Sumo Practice",
                "booking_url": "https://www.google.com/search?q=sumo",
            },
            {
                "name": "Tea Ceremony",
                "booking_url": "https://www.viator.com/searchResults/all?text=tea",
            },
        ]
    }
    run(item_images.attach_images("activities", data, REQ))
    assert calls == []


def test_shared_og_image_dropped_as_site_default(monkeypatch):
    same = "https://cdn.example.com/share/default-card.jpg"
    stub_pages(
        monkeypatch,
        {
            "https://t.example.com/a": (
                "https://t.example.com/a",
                page_html("Senso-ji Night Walk", same),
            ),
            "https://t.example.com/b": (
                "https://t.example.com/b",
                page_html("Shibuya Crossing Photo Walk", same),
            ),
        },
    )
    monkeypatch.setattr(
        item_images, "_transport", httpx.MockTransport(wiki_handler([], None))
    )
    data = {
        "results": [
            {"name": "Senso-ji Night Walk", "booking_url": "https://t.example.com/a"},
            {
                "name": "Shibuya Crossing Photo Walk",
                "booking_url": "https://t.example.com/b",
            },
        ]
    }
    out = run(item_images.attach_images("activities", data, REQ))
    assert all("image" not in r for r in out["results"])


# ── Wikimedia ───────────────────────────────────────────────────────────────


def test_wikimedia_image_with_licence_and_attribution(monkeypatch):
    calls: list[dict] = []
    monkeypatch.setattr(
        item_images,
        "_transport",
        httpx.MockTransport(wiki_handler([SENSOJI_PAGE], SENSOJI_META, calls)),
    )
    data = {"results": [{"name": "Senso-ji Temple", "info_url": None}]}
    out = run(item_images.attach_images("places_to_see", data, REQ))
    img = out["results"][0]["image"]
    assert img["source"] == "wikimedia"
    assert img["url"] == SENSOJI_META["thumburl"]
    assert img["license"] == "CC BY-SA 4.0"
    assert img["attribution"] == "Jo Doe / Wikimedia Commons"
    assert img["page_url"] == SENSOJI_META["descriptionurl"]
    assert img["alt"] == "Senso-ji Temple"
    assert calls[0]["gsrsearch"] == "Senso-ji Temple Tokyo"
    assert calls[0]["pilicense"] == "free"


def test_wikimedia_name_mismatch_rejected(monkeypatch):
    wrong = dict(SENSOJI_PAGE, title="Meiji Shrine", pageimage="Meiji.jpg")
    monkeypatch.setattr(
        item_images,
        "_transport",
        httpx.MockTransport(wiki_handler([wrong], SENSOJI_META)),
    )
    data = {"results": [{"name": "Senso-ji Temple"}]}
    out = run(item_images.attach_images("places_to_see", data, REQ))
    assert "image" not in out["results"][0]


def test_wikimedia_other_city_namesake_rejected(monkeypatch):
    nyc = {
        "index": 1,
        "title": "Central Park",
        "pageimage": "CP.jpg",
        "description": "Urban park in Manhattan, New York City",
        "extract": "Central Park is an urban park in New York City.",
    }
    monkeypatch.setattr(
        item_images,
        "_transport",
        httpx.MockTransport(wiki_handler([nyc], SENSOJI_META)),
    )
    req = SimpleNamespace(destination="Hong Kong", destinations=None)
    out = run(
        item_images.attach_images(
            "places_to_see", {"results": [{"name": "Central Park"}]}, req
        )
    )
    assert "image" not in out["results"][0]


def test_wikimedia_disambiguation_nonfree_and_unlicensed_rejected(monkeypatch):
    disamb = dict(SENSOJI_PAGE, pageprops={"disambiguation": ""})
    monkeypatch.setattr(
        item_images,
        "_transport",
        httpx.MockTransport(wiki_handler([disamb], SENSOJI_META)),
    )
    data = {"results": [{"name": "Senso-ji Temple"}]}
    assert (
        "image"
        not in run(item_images.attach_images("places_to_see", data, REQ))["results"][0]
    )

    for meta in (
        {**SENSOJI_META, "extmetadata": {"NonFree": {"value": "true"},
                                         "LicenseShortName": {"value": "Fair use"}}},
        {**SENSOJI_META, "extmetadata": {"Artist": {"value": "Jo"}}},
    ):  # fmt: skip
        item_images.clear_cache()
        monkeypatch.setattr(
            item_images,
            "_transport",
            httpx.MockTransport(wiki_handler([SENSOJI_PAGE], meta)),
        )
        out = run(item_images.attach_images("places_to_see", data, REQ))
        assert "image" not in out["results"][0]


def test_wikimedia_only_from_upload_host(monkeypatch):
    meta = {
        **SENSOJI_META,
        "thumburl": "https://evil.example.com/x.jpg",
        "url": "https://evil.example.com/y.jpg",
    }
    page = dict(SENSOJI_PAGE, thumbnail={"source": "https://evil.example.com/z.jpg"})
    monkeypatch.setattr(
        item_images, "_transport", httpx.MockTransport(wiki_handler([page], meta))
    )
    out = run(
        item_images.attach_images(
            "places_to_see", {"results": [{"name": "Senso-ji Temple"}]}, REQ
        )
    )
    assert "image" not in out["results"][0]


# ── Existing images, order, cache, failures ─────────────────────────────────


def test_existing_serp_thumbnail_preserved_without_any_fetch():
    thumb = "https://serpapi.com/searches/abc/images/hotel1.jpeg"
    data = {
        "results": [
            {
                "name": "Park Hyatt Tokyo",
                "booking_url": "https://hotel.example.com/park-hyatt",
                "serpapi_thumbnail": thumb,
            },
            {
                "name": "Hotel Okura",
                "image": {
                    "url": "https://cdn.example.com/okura-front.jpg",
                    "source": "provider",
                    "alt": "Hotel Okura",
                },
            },
        ]
    }
    out = run(item_images.attach_images("hotels", data, REQ))
    assert out["results"][0]["image"]["source"] == "serp"
    assert out["results"][0]["image"]["url"] == thumb
    assert (
        out["results"][1]["image"]["url"] == "https://cdn.example.com/okura-front.jpg"
    )
    assert out["results"][1]["image"]["source"] == "provider"


def test_non_serp_host_thumbnail_is_not_trusted(monkeypatch):
    monkeypatch.setattr(
        item_images, "_transport", httpx.MockTransport(wiki_handler([], None))
    )
    data = {
        "results": [
            {"name": "Robot Show", "thumbnail": "https://made-up.example/robot.jpg"}
        ]
    }
    out = run(item_images.attach_images("activities", data, REQ))
    assert "image" not in out["results"][0]


def test_results_are_cached(monkeypatch):
    calls: list[dict] = []
    monkeypatch.setattr(
        item_images,
        "_transport",
        httpx.MockTransport(wiki_handler([SENSOJI_PAGE], SENSOJI_META, calls)),
    )
    data = {"results": [{"name": "Senso-ji Temple"}]}
    first = run(item_images.attach_images("places_to_see", data, REQ))
    n = len(calls)
    second = run(item_images.attach_images("places_to_see", data, REQ))
    assert len(calls) == n == 2
    assert first["results"][0]["image"] == second["results"][0]["image"]


def test_negative_result_cached_but_transient_failure_not(monkeypatch):
    calls: list[dict] = []

    def flaky(request):
        calls.append(1)
        return httpx.Response(503)

    monkeypatch.setattr(item_images, "_transport", httpx.MockTransport(flaky))
    data = {"results": [{"name": "Senso-ji Temple"}]}
    run(item_images.quick_images("places_to_see", data, REQ))
    run(item_images.quick_images("places_to_see", data, REQ))
    assert len(calls) == 4  # Wikipedia and Commons; 503 is transient: asked again

    calls.clear()
    monkeypatch.setattr(
        item_images, "_transport", httpx.MockTransport(wiki_handler([], None, calls))
    )
    item_images.clear_cache()
    run(item_images.quick_images("places_to_see", data, REQ))
    run(item_images.quick_images("places_to_see", data, REQ))
    assert len(calls) == 2  # "nothing found" is cached


def test_section_budget_bounds_slow_lookups(monkeypatch):
    async def slow(url):
        await asyncio.sleep(30)

    monkeypatch.setattr(item_images, "_page_fetcher", slow)
    monkeypatch.setattr(item_images, "SECTION_BUDGET_S", 0.2)
    data = {
        "results": [
            {"name": "Sumida Fireworks", "url": "https://e.example.com/fireworks"}
        ]
    }
    out = run(asyncio.wait_for(item_images.attach_images("events", data, REQ), 3))
    assert "image" not in out["results"][0]


def test_page_timeout_and_fetch_errors_never_raise(monkeypatch):
    async def boom(url):
        raise LinkFetchError("timeout", "t")

    monkeypatch.setattr(item_images, "_page_fetcher", boom)
    monkeypatch.setattr(
        item_images, "_transport", httpx.MockTransport(wiki_handler([], None))
    )
    data = {
        "results": [{"name": "Robot Show", "booking_url": "https://r.example.com/x"}]
    }
    out = run(item_images.attach_images("activities", data, REQ))
    assert "image" not in out["results"][0]


def test_untouched_inputs():
    err = {"error": "boom"}
    assert run(item_images.attach_images("hotels", err, REQ)) is err
    other = {"results": [{"name": "x"}]}
    assert run(item_images.attach_images("flights", other, REQ)) is other
    assert run(item_images.attach_images("hotels", {"results": []}, None)) == {
        "results": []
    }


def test_strip_model_images():
    data = {
        "results": [
            {
                "name": "A",
                "image": {"url": "https://x.example/a.jpg"},
                "image_url": "u",
            },
            "not-a-dict",
        ]
    }
    item_images.strip_model_images(data)
    assert data["results"][0] == {"name": "A"}


def test_name_matches_handles_accents_and_destination_words():
    assert item_images.name_matches("Senso-ji Temple", "Sensō-ji", ["Tokyo"])
    assert not item_images.name_matches("Tokyo Tower", "Tokyo", ["Tokyo"])
    assert not item_images.name_matches("Tokyo Tower", "Meiji Shrine", ["Tokyo"])


def test_default_fetcher_uses_ssrf_safe_fetch(monkeypatch):
    seen = []

    async def fake_fetch_url(url, **kw):
        seen.append(url)
        return FetchedPage(url, "text/html", "<head></head>")

    monkeypatch.setattr(link_fetch, "fetch_url", fake_fetch_url)
    page = run(item_images._default_fetch("https://x.example.com/p"))
    assert seen == ["https://x.example.com/p"] and page.final_url.endswith("/p")


# ── Web image search fallback (SerpAPI + Wikipedia REST) ─────────────────────


def _search_results(monkeypatch, results, calls=None):
    async def fake_search(query):
        if calls is not None:
            calls.append(query)
        return results

    monkeypatch.setattr(item_images, "_image_search", fake_search)


def test_search_fallback_used_only_when_other_sources_empty(monkeypatch):
    # og page title does not name the item (no og image kept); Wikipedia empty.
    stub_pages(
        monkeypatch,
        {
            "https://www.example-tours.com/home": (
                "https://www.example-tours.com/home",
                page_html("Example Tours — Japan experiences", None),
            )
        },
    )
    monkeypatch.setattr(
        item_images, "_transport", httpx.MockTransport(wiki_handler([], None))
    )
    calls: list[str] = []
    _search_results(
        monkeypatch,
        [
            {
                "original": "https://cdn.getyourguide.com/img/robot-show-tokyo.jpg",
                "original_width": 1200,
                "original_height": 800,
                "link": "https://www.getyourguide.com/tokyo-l193/robot-show",
                "source": "GetYourGuide",
            }
        ],
        calls,
    )
    data = {
        "results": [
            {
                "name": "Robot Show",
                "booking_url": "https://www.example-tours.com/home",
            }
        ]
    }
    out = run(item_images.attach_images("activities", data, REQ))
    img = out["results"][0]["image"]
    assert img["source"] == "search"
    assert img["url"] == "https://cdn.getyourguide.com/img/robot-show-tokyo.jpg"
    assert img["attribution"] == "GetYourGuide"
    assert img["page_url"] == "https://www.getyourguide.com/tokyo-l193/robot-show"
    assert img["license"] is None
    assert "Robot Show Tokyo" in calls  # name + destination, search did run


def _ddg_results(monkeypatch, results, calls=None):
    async def fake_ddg(query):
        if calls is not None:
            calls.append(query)
        return results

    monkeypatch.setattr(item_images, "_ddg_image_search", fake_ddg)


def test_ddg_image_search_used_without_a_serpapi_key(monkeypatch):
    # No og page, no Wikipedia, no SerpAPI key: DuckDuckGo still finds a photo.
    monkeypatch.setattr(
        item_images, "_transport", httpx.MockTransport(wiki_handler([], None))
    )
    monkeypatch.setattr(item_images.settings, "serpapi_key", "", raising=False)
    calls: list[str] = []
    _ddg_results(
        monkeypatch,
        [
            {
                "original": "https://photos.hotel-chain.com/lumen-lisbon-1200.jpg",
                "original_width": 1200,
                "original_height": 800,
                "link": "https://www.booking.com/hotel/pt/lumen-lisbon.html",
                "source": "Booking.com",
                "title": "Lumen Hotel, Lisbon",
            }
        ],
        calls,
    )
    data = {"results": [{"name": "Lumen Hotel", "city": "Lisbon"}]}
    out = run(item_images.attach_images("hotels", data, REQ))
    img = out["results"][0]["image"]
    assert img["source"] == "search"
    assert img["url"] == "https://photos.hotel-chain.com/lumen-lisbon-1200.jpg"
    assert img["attribution"] == "Booking.com"  # reputable host (booking.com)
    assert "Lumen Hotel Lisbon" in calls


def test_ddg_tried_before_serpapi(monkeypatch):
    monkeypatch.setattr(
        item_images, "_transport", httpx.MockTransport(wiki_handler([], None))
    )
    monkeypatch.setattr(
        item_images.settings, "serpapi_key", "secret-key", raising=False
    )

    async def serp_must_not_run(_query):
        raise AssertionError("SerpAPI must not be called once DuckDuckGo found a photo")

    monkeypatch.setattr(item_images, "_image_search", serp_must_not_run)
    _ddg_results(
        monkeypatch,
        [
            {
                "original": "https://cdn.viator.com/sunset-kayak.jpg",
                "original_width": 1024,
                "original_height": 768,
                "link": "https://www.viator.com/tours/Lisbon/sunset-kayak",
                "source": "Viator",
                "title": "Sunset Kayak Tour",
            }
        ],
    )
    data = {"results": [{"name": "Sunset Kayak Tour", "city": "Lisbon"}]}
    out = run(item_images.attach_images("activities", data, REQ))
    assert out["results"][0]["image"]["source"] == "search"


def test_search_title_match_accepts_other_host(monkeypatch):
    # A photo on a host that is neither reputable nor the listing's own domain is
    # kept when the result title names the item (quality gate, not a host gate).
    monkeypatch.setattr(
        item_images, "_transport", httpx.MockTransport(wiki_handler([], None))
    )
    _ddg_results(
        monkeypatch,
        [
            {
                "original": "https://images.some-blog.net/photos/lumen.jpg",
                "original_width": 1200,
                "original_height": 800,
                "link": "https://some-blog.net/best-lisbon-hotels",
                "source": "some-blog.net",
                "title": "The Lumen Hotel review — a stay in Lisbon",
            }
        ],
    )
    data = {"results": [{"name": "Lumen Hotel", "city": "Lisbon"}]}
    out = run(item_images.attach_images("hotels", data, REQ))
    assert out["results"][0]["image"]["source"] == "search"


def test_search_rejects_unrelated_host_and_title(monkeypatch):
    monkeypatch.setattr(
        item_images, "_transport", httpx.MockTransport(wiki_handler([], None))
    )
    _ddg_results(
        monkeypatch,
        [
            {
                "original": "https://images.some-blog.net/photos/generic-beach.jpg",
                "original_width": 1200,
                "original_height": 800,
                "link": "https://some-blog.net/top-10-beaches",
                "source": "some-blog.net",
                "title": "Top 10 beaches in Europe",
            }
        ],
    )
    data = {"results": [{"name": "Lumen Hotel", "city": "Lisbon"}]}
    out = run(item_images.attach_images("hotels", data, REQ))
    assert "image" not in out["results"][0]


def test_og_image_wins_over_search(monkeypatch):
    stub_pages(
        monkeypatch,
        {
            "https://hotel.example.com/park-hyatt": (
                "https://hotel.example.com/park-hyatt",
                page_html("Park Hyatt Tokyo", "https://cdn.example.com/hero.jpg"),
            )
        },
    )

    async def boom(query):
        raise AssertionError("search must not run when og already found an image")

    monkeypatch.setattr(item_images, "_image_search", boom)
    data = {
        "results": [
            {
                "name": "Park Hyatt Tokyo",
                "booking_url": "https://hotel.example.com/park-hyatt",
            }
        ]
    }
    out = run(item_images.attach_images("hotels", data, REQ))
    assert out["results"][0]["image"]["source"] == "og"


def test_search_image_on_listing_own_domain_accepted(monkeypatch):
    # og title mismatch, but the search hit lives on the booking_url's own host.
    stub_pages(
        monkeypatch,
        {
            "https://www.stayhere.example/property/42": (
                "https://www.stayhere.example/property/42",
                page_html("StayHere — book now", None),
            )
        },
    )
    monkeypatch.setattr(
        item_images, "_transport", httpx.MockTransport(wiki_handler([], None))
    )
    _search_results(
        monkeypatch,
        [
            {
                "original": "https://img.stayhere.example/rooms/suite.jpg",
                "link": "https://www.stayhere.example/property/42",
                "source": "stayhere.example",
                "title": "Grand Riverside Suites, the garden suite",
            }
        ],
    )
    data = {
        "results": [
            {
                "name": "Grand Riverside Suites",
                "booking_url": "https://www.stayhere.example/property/42",
            }
        ]
    }
    out = run(item_images.attach_images("hotels", data, REQ))
    img = out["results"][0]["image"]
    assert img["source"] == "search"
    assert img["url"] == "https://img.stayhere.example/rooms/suite.jpg"


def test_search_image_on_untrusted_host_rejected(monkeypatch):
    monkeypatch.setattr(
        item_images, "_transport", httpx.MockTransport(wiki_handler([], None))
    )
    _search_results(
        monkeypatch,
        [
            {
                "original": "https://random-blog.example/photo.jpg",
                "link": "https://random-blog.example/post",
                "source": "random-blog.example",
            }
        ],
    )
    data = {"results": [{"name": "Robot Show", "city": "Tokyo"}]}
    out = run(item_images.attach_images("activities", data, REQ))
    assert "image" not in out["results"][0]


def test_no_serpapi_key_means_no_search(monkeypatch):
    monkeypatch.setattr(item_images, "_image_search", None)  # use real searcher
    monkeypatch.setattr(item_images.settings, "serpapi_key", "", raising=False)

    def no_client():
        raise AssertionError("SerpAPI client must not be built without a key")

    monkeypatch.setattr(serp_flights, "get_serp_client", no_client)
    monkeypatch.setattr(
        item_images, "_transport", httpx.MockTransport(wiki_handler([], None))
    )
    data = {"results": [{"name": "Robot Show", "city": "Tokyo"}]}
    out = run(item_images.attach_images("activities", data, REQ))
    assert "image" not in out["results"][0]


def test_serp_google_images_called_with_key(monkeypatch):
    monkeypatch.setattr(item_images, "_image_search", None)  # exercise real searcher
    monkeypatch.setattr(
        item_images.settings, "serpapi_key", "secret-key", raising=False
    )
    seen: list[dict] = []

    class FakeResp:
        status_code = 200

        @staticmethod
        def json():
            return {
                "images_results": [
                    {
                        "original": "https://upload.wikimedia.org/x/Tokyo_Tower.jpg",
                        "link": "https://en.wikipedia.org/wiki/Tokyo_Tower",
                        "source": "Wikipedia",
                    }
                ]
            }

    class FakeClient:
        async def get(self, url, params=None):
            seen.append({"url": url, "params": params})
            return FakeResp()

    monkeypatch.setattr(serp_flights, "get_serp_client", lambda: FakeClient())
    monkeypatch.setattr(
        item_images, "_transport", httpx.MockTransport(wiki_handler([], None))
    )
    data = {"results": [{"name": "Tokyo Tower", "city": "Tokyo"}]}
    out = run(item_images.attach_images("activities", data, REQ))
    img = out["results"][0]["image"]
    assert img["source"] == "search"
    assert img["url"] == "https://upload.wikimedia.org/x/Tokyo_Tower.jpg"
    assert seen and seen[0]["params"]["engine"] == "google_images"
    assert seen[0]["params"]["api_key"] == "secret-key"
    queries = {s["params"]["q"] for s in seen}
    assert "Tokyo Tower" in queries  # the city once, not twice


def test_wiki_rest_summary_image_for_places(monkeypatch):
    # MediaWiki search + SerpAPI both empty; REST summary carries the lead image.
    monkeypatch.setattr(
        item_images, "_transport", httpx.MockTransport(wiki_handler([], None))
    )
    summary = {
        "type": "standard",
        "title": "Sensō-ji",
        "description": "Buddhist temple in Asakusa, Tokyo",
        "extract": "Sensō-ji is an ancient Buddhist temple in Asakusa, Tokyo.",
        "originalimage": {
            "source": "https://upload.wikimedia.org/commons/a/ab/Sensoji.jpg",
            "width": 1600,
            "height": 1066,
        },
        "content_urls": {
            "desktop": {"page": "https://en.wikipedia.org/wiki/Sens%C5%8D-ji"}
        },
    }
    seen: list[str] = []

    async def rest(url):
        seen.append(url)
        return FetchedPage(url, "application/json", json.dumps(summary))

    monkeypatch.setattr(item_images, "_rest_fetcher", rest)
    data = {"results": [{"name": "Senso-ji Temple"}]}
    out = run(item_images.attach_images("places_to_see", data, REQ))
    img = out["results"][0]["image"]
    assert img["source"] == "search"
    assert img["url"] == "https://upload.wikimedia.org/commons/a/ab/Sensoji.jpg"
    assert img["attribution"] == "Wikipedia"
    assert img["page_url"] == "https://en.wikipedia.org/wiki/Sens%C5%8D-ji"
    assert seen and seen[0].endswith("/page/summary/Senso-ji_Temple")


def test_wiki_rest_summary_wrong_name_rejected(monkeypatch):
    monkeypatch.setattr(
        item_images, "_transport", httpx.MockTransport(wiki_handler([], None))
    )
    summary = {
        "type": "standard",
        "title": "Meiji Shrine",
        "extract": "A Shinto shrine in Tokyo.",
        "originalimage": {"source": "https://upload.wikimedia.org/x/Meiji.jpg"},
    }

    async def rest(url):
        return FetchedPage(url, "application/json", json.dumps(summary))

    monkeypatch.setattr(item_images, "_rest_fetcher", rest)
    data = {"results": [{"name": "Senso-ji Temple"}]}
    out = run(item_images.attach_images("places_to_see", data, REQ))
    assert "image" not in out["results"][0]


def test_rest_fetcher_restricted_to_wikimedia_hosts(monkeypatch):
    async def fake_fetch_url(url, **kw):
        raise AssertionError("non-wikimedia host reached the fetcher")

    monkeypatch.setattr(link_fetch, "fetch_url", fake_fetch_url)
    with pytest.raises(LinkFetchError):
        run(item_images._default_rest_fetch("https://evil.example.com/x"))


# ── The quick pass subject-checks the images it shows as the item (round 3) ───

TOKYO_JP = SimpleNamespace(destination="Tokyo, Japan", destinations=None)


def test_wiki_image_is_shown_only_when_the_model_confirms_the_subject(monkeypatch):
    # The Wikipedia/Wikimedia quick-pass image (the PRIMARY source for
    # places_to_see) now goes through the SAME model subject check as search.
    monkeypatch.setattr(
        item_images,
        "_transport",
        httpx.MockTransport(wiki_handler([SENSOJI_PAGE], SENSOJI_META)),
    )
    set_review(monkeypatch, lambda c: Verdict(True, False, False))  # wrong subject
    data = {"results": [{"name": "Senso-ji Temple"}]}
    out = run(item_images.attach_images("places_to_see", data, TOKYO_JP))
    assert "image" not in out["results"][0]


def test_a_correct_wiki_image_passes_the_subject_check(monkeypatch):
    seen: list = []
    monkeypatch.setattr(
        item_images,
        "_transport",
        httpx.MockTransport(wiki_handler([SENSOJI_PAGE], SENSOJI_META)),
    )
    set_review(monkeypatch, lambda c: Verdict(True, True, True), captured=seen)
    data = {"results": [{"name": "Senso-ji Temple"}]}
    out = run(item_images.attach_images("places_to_see", data, TOKYO_JP))
    img = out["results"][0]["image"]
    assert img["source"] == "wikimedia" and img["url"] == SENSOJI_META["thumburl"]
    # the subject check really ran on the wiki image, told the item's country
    assert any(c.place == "Tokyo, Japan" for c in seen)


def test_mentions_place_disambiguates_same_named_cities_by_country():
    lb = "A park in Tripoli, Lebanon"
    ly = "A park in Tripoli, Libya"
    assert item_images._mentions_place(lb, ["Tripoli"], "Lebanon") is True
    assert item_images._mentions_place(ly, ["Tripoli"], "Lebanon") is False
    # without a country given, behaviour is unchanged (both match the city)
    assert item_images._mentions_place(ly, ["Tripoli"]) is True


def test_country_follows_the_items_own_city_on_a_multi_country_trip():
    dests = ["Kyoto, Japan", "Seoul, South Korea"]
    assert item_images._country({"city": "Seoul"}, dests) == "South Korea"
    assert item_images._country({"city": "Kyoto"}, dests) == "Japan"
    # no matching/own city → the first destination that names a country
    assert item_images._country({}, dests) == "Japan"
    # the item's own country always wins
    assert item_images._country({"country": "North Korea"}, dests) == "North Korea"


def test_a_correct_seoul_photo_is_not_rejected_on_a_kyoto_seoul_trip(monkeypatch):
    # MINOR fix: a Seoul item on a multi-country trip is checked against Korea,
    # not Japan, so its correct photo is not wrongly called wrong-country.
    seen: list = []
    gyeongbok = {
        "index": 1,
        "title": "Gyeongbokgung",
        "pageimage": "Gyeongbokgung.jpg",
        "description": "Royal palace in Seoul, South Korea",
        "extract": "Gyeongbokgung is a royal palace in Seoul, South Korea.",
    }
    monkeypatch.setattr(
        item_images,
        "_transport",
        httpx.MockTransport(wiki_handler([gyeongbok], SENSOJI_META)),
    )
    set_review(monkeypatch, lambda c: Verdict(True, True, True), captured=seen)
    req = SimpleNamespace(
        destination="Kyoto, Japan", destinations=["Kyoto, Japan", "Seoul, South Korea"]
    )
    data = {"results": [{"name": "Gyeongbokgung Palace", "city": "Seoul"}]}
    run(item_images.attach_images("places_to_see", data, req))
    assert any(c.place == "Seoul, South Korea" for c in seen)
    assert not any("Japan" in c.place for c in seen)
