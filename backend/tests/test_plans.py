"""Tests for plans CRUD endpoints."""


class TestPlans:
    def test_list_plans_empty(self, client, admin_headers):
        r = client.get("/api/plans", headers=admin_headers)
        assert r.status_code == 200
        assert isinstance(r.json(), list)

    def test_create_plan(self, client, admin_headers):
        r = client.post(
            "/api/plans",
            json={
                "name": "Tokyo Trip",
                "search_data": {"origin": "MUC", "destination": "TYO"},
                "selections": {"flight": None, "hotel": None, "activities": []},
            },
            headers=admin_headers,
        )
        assert r.status_code in (200, 201)
        data = r.json()
        assert data["name"] == "Tokyo Trip"
        assert "id" in data

    def test_get_plan(self, client, admin_headers):
        # Create first
        r = client.post(
            "/api/plans",
            json={
                "name": "Paris Plan",
                "search_data": {},
                "selections": {},
            },
            headers=admin_headers,
        )
        plan_id = r.json()["id"]

        r = client.get(f"/api/plans/{plan_id}", headers=admin_headers)
        assert r.status_code == 200
        assert r.json()["name"] == "Paris Plan"

    def test_update_plan(self, client, admin_headers):
        r = client.post(
            "/api/plans",
            json={
                "name": "Rome Plan",
                "search_data": {},
                "selections": {},
            },
            headers=admin_headers,
        )
        plan_id = r.json()["id"]

        r = client.put(
            f"/api/plans/{plan_id}",
            json={
                "name": "Rome Plan Updated",
                "selections": {"activities": ["Colosseum"]},
            },
            headers=admin_headers,
        )
        assert r.status_code == 200
        assert r.json()["name"] == "Rome Plan Updated"

    def test_delete_plan(self, client, admin_headers):
        r = client.post(
            "/api/plans",
            json={
                "name": "Delete Me",
                "search_data": {},
                "selections": {},
            },
            headers=admin_headers,
        )
        plan_id = r.json()["id"]

        r = client.delete(f"/api/plans/{plan_id}", headers=admin_headers)
        assert r.status_code in (200, 204)

        r = client.get(f"/api/plans/{plan_id}", headers=admin_headers)
        assert r.status_code == 404

    def test_plans_require_auth(self, client):
        r = client.get("/api/plans")
        assert r.status_code in (401, 403)


# ── storage limits ────────────────────────────────────────────────────────────


def _plan_body(chars=10):
    return {"name": "Big", "search_data": {}, "selections": {"note": "x" * chars}}


def test_plan_storage_limits(client, admin_headers, monkeypatch):
    from app.db import plans_db

    have = len(client.get("/api/plans", headers=admin_headers).json())
    monkeypatch.setattr(plans_db, "MAX_PLAN_CHARS", 1000)
    monkeypatch.setattr(plans_db, "MAX_PLANS", have + 1)
    post = lambda n=10: client.post(  # noqa: E731
        "/api/plans", json=_plan_body(n), headers=admin_headers
    )
    r = post(2000)
    assert (r.status_code, r.json()["error_code"]) == (422, "plan_too_large")
    pid = post().json()["id"]
    r = post()
    assert (r.status_code, r.json()["error_code"]) == (409, "plan_limit")

    def put(n):
        return client.put(
            f"/api/plans/{pid}",
            json={"selections": {"note": "x" * n}},
            headers=admin_headers,
        )

    assert put(900).status_code == 200
    assert put(1500).json()["error_code"] == "plan_too_large"
    # a plan from before the limits may still shrink
    monkeypatch.setattr(plans_db, "MAX_PLAN_CHARS", 100)
    assert put(800).status_code == 200
    monkeypatch.setattr(plans_db, "MAX_PLAN_CHARS", 10_000)
    monkeypatch.setattr(plans_db, "MAX_TOTAL_CHARS", 500)
    r = put(900)
    assert (r.status_code, r.json()["error_code"]) == (409, "plan_storage_full")
    client.delete(f"/api/plans/{pid}", headers=admin_headers)
