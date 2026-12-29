"""Shared fixtures for the test suite.

Env vars must be set at module level (before any app imports) so pydantic-settings
reads them during Settings() instantiation at collection time.
"""

import atexit
import os
import shutil
import tempfile

# ─── Set test env vars BEFORE any app imports ─────────────────────────────────
_TEST_DATA_DIR = tempfile.mkdtemp(prefix="tp_test_")
# The session DB holds the whole place dataset (~23 MB): never leave it behind.
atexit.register(shutil.rmtree, _TEST_DATA_DIR, ignore_errors=True)
os.environ.setdefault("DATA_DIR", _TEST_DATA_DIR)
os.environ["ADMIN_PASSWORD"] = "test-admin-pw!"
os.environ["JWT_SECRET_KEY"] = "test-secret-key-at-least-32-bytes-long!"
os.environ["LOG_FORMAT"] = "text"
os.environ["BACKUP_BUCKET"] = ""
os.environ["RATE_LIMIT_ENABLED"] = "false"  # tests opt in via test_rate_limit
os.environ["AI_DAILY_QUOTA_ENABLED"] = "false"  # tests opt in via test_ai_quota
os.environ["FARE_WATCH_ENABLED"] = "false"  # never start the real scheduler loop
os.environ["SMTP_HOST"] = ""  # never send real email
# default False is tested in test_signup_needs_operator_opt_in
os.environ["SIGNUP_ENABLED"] = "true"

import asyncio  # noqa: E402

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.core import llm as _llm  # noqa: E402
from app.services import alert_delivery as _alert_delivery  # noqa: E402

# LLM_PROVIDER=auto never asks the machine's real ADC for a project (that can
# reach the GCE metadata server); tests that need one patch it back.
_llm._adc_project = lambda: None

# The shared `client` runs the app for the whole session. Its delivery loop would
# send what earlier tests queued in the middle of another test, whenever a minute
# is up. Tests flush by themselves; `delivery_loop` is the real one.
_delivery_loop = _alert_delivery._loop


async def _idle_loop(_interval):
    await asyncio.Event().wait()


_alert_delivery._loop = _idle_loop


@pytest.fixture
def delivery_loop():
    return _delivery_loop


@pytest.fixture(autouse=True)
def _no_leftover_serp_client():
    """A test that makes the shared SerpAPI client (``serp_flights._client``)
    must not hand it to later tests: it is bound to that test's event loop,
    and closing it from another loop (the app's shutdown) fails. Dropped
    after each test, so results never depend on test order."""
    from app.services import serp_flights

    before = serp_flights._client
    yield
    serp_flights._client = before


class _NoModelNetwork:
    """Stands in for every real model client: tests never reach Vertex AI
    or Anthropic (no credentials, no spend). Tests that need replies patch
    ``app.core.llm.generate`` / ``stream`` or the client getters."""

    def __getattr__(self, name):
        raise RuntimeError("model network calls are disabled in tests")


@pytest.fixture(autouse=True)
def _no_model_network(monkeypatch):
    from app.core import llm

    monkeypatch.setattr(llm, "_gemini_client", lambda: _NoModelNetwork())
    monkeypatch.setattr(llm, "_anthropic_client", lambda: _NoModelNetwork())
    monkeypatch.setattr(llm, "_anthropic_sync", _NoModelNetwork())
    llm.reset_spend_cap()
    llm._resolved = None
    yield
    llm.reset_spend_cap()
    llm._resolved = None


@pytest.fixture(autouse=True)
def _no_tripadvisor_network(monkeypatch):
    """Terra is never called from tests: a test that needs it installs an
    httpx.MockTransport on ``tripadvisor._transport`` (test_tripadvisor.py)."""
    import httpx

    from app.services import tripadvisor

    def refuse(request):
        raise AssertionError(f"Tripadvisor network call in a test: {request.url.path}")

    monkeypatch.setattr(tripadvisor, "_transport", httpx.MockTransport(refuse))


@pytest.fixture(autouse=True)
def _clear_shared_cache():
    """The in-memory result cache (core.cache) is process-global; clear it
    around every test so one test's cached search results or memoised agent
    calls can never leak into the next."""
    from app.core.cache import get_cache

    get_cache().clear()
    yield
    get_cache().clear()


@pytest.fixture(autouse=True)
def _no_tim_network(monkeypatch):
    """Google TIM is never called from tests: a test that needs it installs an
    httpx.MockTransport on ``travel_impact._transport`` (test_travel_impact.py)."""
    import httpx

    from app.services import travel_impact

    def refuse(request):
        raise AssertionError(f"TIM network call in a test: {request.url.path}")

    monkeypatch.setattr(travel_impact, "_transport", httpx.MockTransport(refuse))
    travel_impact._cache.clear()


@pytest.fixture(autouse=True)
def _no_crawler_network(monkeypatch):
    """The crawler read API is never called from tests: a test that needs it
    turns the flag on and installs an httpx.MockTransport on
    ``crawler_client._transport`` (test_crawler_data.py)."""
    import httpx

    from app.services import crawler_client

    def refuse(request):
        raise AssertionError(f"crawler network call in a test: {request.url.path}")

    monkeypatch.setattr(crawler_client, "_transport", httpx.MockTransport(refuse))
    crawler_client.reset()
    yield
    crawler_client.reset()


@pytest.fixture(autouse=True)
def _no_enrichment_network(monkeypatch):
    """The background images + independent-verification passes the
    orchestrator runs after each section never reach the network in tests:
    their DEFAULT fetch/search/model hooks fail fast and offline (the services
    degrade to "no image" / "unverified"). Tests that exercise those services
    pass their own fakes explicitly (deps=, search=, _transport)."""
    import httpx

    from app.services import (
        emergency_verification,
        image_review,
        item_images,
        link_fetch,
    )
    from app.services import item_verification as iv

    def offline(request):
        raise httpx.ConnectError("offline in tests", request=request)

    async def no_page(*_a, **_k):
        raise httpx.ConnectError("offline in tests")

    async def no_fetch(_url):
        return {"ok": False, "code": "offline", "title": "", "text": ""}

    async def no_search(*_a, **_k):
        raise iv.SearchUnavailable("offline in tests")

    async def no_crosscheck(_units):
        return {}

    async def no_image_search(*_a, **_k):
        # The web image-search fallbacks (DuckDuckGo, SerpAPI) find nothing in tests.
        return []

    # Every picture loads and is clean, and a caption that names the item is
    # believed; tests of the real review pass their own hooks.
    async def any_photo(_url):
        return image_review.Photo(b"jpeg", 1200, 800)

    async def loads(_url):
        return True

    async def believe_captions(candidates):
        return {
            i: image_review.Verdict(clean=True, same=c.titled, kind=False)
            for i, c in enumerate(candidates)
        }

    async def no_ideas(*_a):
        return {}

    async def no_rest_fetch(*_a, **_k):
        # The Wikipedia REST fallback resolves to "not found" offline.
        raise link_fetch.LinkFetchError("not_found", "nf")

    monkeypatch.setattr(item_images, "_transport", httpx.MockTransport(offline))
    monkeypatch.setattr(item_images, "_page_fetcher", no_page)
    monkeypatch.setattr(item_images, "_image_search", no_image_search)
    monkeypatch.setattr(item_images, "_ddg_image_search", no_image_search)
    monkeypatch.setattr(item_images, "_rest_fetcher", no_rest_fetch)
    monkeypatch.setattr(item_images, "_photo_loader", any_photo)
    monkeypatch.setattr(item_images, "_load_check", loads)
    monkeypatch.setattr(item_images, "_reviewer", believe_captions)
    monkeypatch.setattr(item_images, "_expander", no_ideas)
    # No SerpAPI key in tests → the search fallback is a no-op by configuration too.
    monkeypatch.setattr(item_images.settings, "serpapi_key", "", raising=False)
    monkeypatch.setattr(
        iv,
        "default_deps",
        lambda: iv.Deps(no_fetch, no_search, no_crosscheck, lambda c: c),
    )
    monkeypatch.setattr(emergency_verification, "default_search", no_search)
    yield


@pytest.fixture(scope="session", autouse=True)
def place_data():
    """Seed the place data once, before any test: lookups (airports, static
    tables' country fallback) read it, whatever the test order."""
    from app.db.seed_airports import seed

    seed()


@pytest.fixture(scope="session")
def client():
    from app.main import app

    with TestClient(app) as c:
        yield c


@pytest.fixture(scope="session")
def admin_token(client):
    r = client.post(
        "/api/auth/login", json={"username": "admin", "password": "test-admin-pw!"}
    )
    assert r.status_code == 200, f"Admin login failed: {r.text}"
    return r.json()["access_token"]


@pytest.fixture(scope="session")
def admin_headers(admin_token):
    return {"Authorization": f"Bearer {admin_token}"}


@pytest.fixture(scope="session", autouse=True)
def trip_tables(place_data):
    """Create the Phase 2 trip tables once, whatever the test order (the app
    lifespan creates them in production)."""
    from app.db import plans_db
    from app.db.trips_schema import create_trip_tables

    plans_db.create_plans_table()
    create_trip_tables()
    from app.db.shares_db import create_shares_table

    create_shares_table()
