def test_health(client):
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"


def test_health_has_request_id(client):
    r = client.get("/health")
    assert "x-request-id" in r.headers
    assert len(r.headers["x-request-id"]) == 36  # UUID


def test_health_propagates_request_id(client):
    r = client.get("/health", headers={"X-Request-ID": "my-custom-id"})
    assert r.headers.get("x-request-id") == "my-custom-id"


def test_health_reports_serpapi_configured(client, monkeypatch):
    """The frontend reads this (no LLM call) to offer the fare calendar."""
    from app.core.config import settings

    monkeypatch.setattr(settings, "serpapi_key", "")
    assert client.get("/health").json()["serpapi_configured"] is False
    monkeypatch.setattr(settings, "serpapi_key", "k")
    assert client.get("/health").json()["serpapi_configured"] is True


def test_health_has_no_backup_fields_outside_vm_mode(client):
    body = client.get("/health").json()
    assert "backup_ok" not in body


def test_health_reports_vm_backup_status(client, monkeypatch):
    """The uptime check content-matches "backup_ok":true."""
    import time
    from types import SimpleNamespace

    from app.db import vm_backup

    state = vm_backup.BackupState(started_at=time.time())
    monkeypatch.setattr(vm_backup, "_state", state)
    free = {"now": 50}
    monkeypatch.setattr(
        "app.services.disk_space.shutil.disk_usage",
        lambda _p: SimpleNamespace(total=100, free=free["now"]),
    )
    r = client.get("/health")
    assert '"backup_ok":true' in r.text and r.json()["disk_ok"] is True
    # a nearly full disk alerts through the same check
    free["now"] = 5
    body = client.get("/health").json()
    assert (body["disk_ok"], body["backup_ok"]) == (False, False)
    free["now"] = 50
    state.last_error = "ConnectionError: gcs down gs://private-bucket"
    body = client.get("/health").json()
    assert body["backup_ok"] is False
    assert body["backup"]["error"] == "ConnectionError"


def test_internal_streams_reports_the_open_stream_count(client, monkeypatch):
    """deploy.sh (on the VM, straight to the app container) waits for this to
    reach 0 before it recreates Caddy."""
    from app.core import sse

    monkeypatch.setattr(sse, "_active", 3)
    r = client.get("/internal/streams")
    assert r.status_code == 200
    assert r.json() == {"active_streams": 3}


def test_internal_streams_is_refused_when_forwarded(client):
    """Caddy never routes /internal/*. Should a later proxy rule widen the
    match, a forwarded request still gets a plain 404."""
    for header in ("X-Forwarded-For", "X-Real-IP", "Forwarded"):
        r = client.get("/internal/streams", headers={header: "203.0.113.9"})
        assert r.status_code == 404, header


async def test_simultaneous_agent_checks_share_one_model_call(monkeypatch):
    import asyncio
    from types import SimpleNamespace

    import httpx

    from app.core import llm
    from app.core.cache import get_cache
    from app.main import app

    calls = []

    async def generate(*_a, **_kw):
        calls.append(1)
        await asyncio.sleep(0.05)
        return SimpleNamespace(text="OK")

    monkeypatch.setattr(llm, "generate", generate)
    get_cache().pop("health:agents", None)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        answers = await asyncio.gather(*(c.get("/health/agents") for _ in range(25)))
    get_cache().pop("health:agents", None)
    assert {r.status_code for r in answers} == {200}
    assert {r.json()["llm"] for r in answers} == {"ok"}
    assert len(calls) == 1


def test_agent_check_hides_the_error_type_from_visitors(client, admin_headers):
    from app.core.cache import get_cache

    get_cache()["health:agents"] = {"llm": "error: RefusedError", "llm_provider": "x"}
    try:
        assert client.get("/health/agents").json()["llm"] == "error"
        full = client.get("/health/agents", headers=admin_headers).json()
        assert full["llm"] == "error: RefusedError"
    finally:
        get_cache().pop("health:agents", None)
