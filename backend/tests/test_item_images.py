"""item_images: real hero images for hotels/activities/places_to_see/events (C5).

No network: the page fetcher and the Wikipedia transport are stubbed."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

import httpx
import pytest

from app.services import item_images, link_fetch
from app.services.link_fetch import FetchedPage, LinkFetchError


@pytest.fixture(autouse=True)
def _isolated(monkeypatch):
    item_images.clear_cache()

    async def no_pages(url):  # any unexpected page fetch fails loudly
        raise AssertionError(f"unexpected page fetch {url}")

    def no_wiki(request):
        raise AssertionError(f"unexpected Wikipedia call {request.url}")

    monkeypatch.setattr(item_images, "_page_fetcher", no_pages)
    monkeypatch.setattr(item_images, "_transport", httpx.MockTransport(no_wiki))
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
    run(item_images.attach_images("places_to_see", data, REQ))
    run(item_images.attach_images("places_to_see", data, REQ))
    assert len(calls) == 2  # 503 is transient: asked again

    calls.clear()
    monkeypatch.setattr(
        item_images, "_transport", httpx.MockTransport(wiki_handler([], None, calls))
    )
    item_images.clear_cache()
    run(item_images.attach_images("places_to_see", data, REQ))
    run(item_images.attach_images("places_to_see", data, REQ))
    assert len(calls) == 1  # "nothing found" is cached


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
