"""Shared-plan collaboration: inviting co-editors, their access to GET/PUT,
list-plans inclusion, and the owner/self removal rules."""

import uuid

import pytest

from app.core.auth import create_access_token
from app.db.plan_collaborators_db import (
    MAX_COLLABORATORS,
    create_plan_collaborators_table,
)
from app.db.users_db import create_user


@pytest.fixture(autouse=True)
def _tables(client, monkeypatch):
    monkeypatch.setattr("app.db.users_db._hash", lambda pw: "unused")
    create_plan_collaborators_table()


def _user(**kw):
    u = create_user(f"collab-{uuid.uuid4().hex[:8]}", "pw-123456789", **kw)
    return u, {"Authorization": f"Bearer {create_access_token({'sub': u['username']})}"}


def _make_plan(client, headers, name="Trip"):
    r = client.post(
        "/api/plans",
        json={"name": name, "search_data": {"destination": "Tokyo"}, "selections": {}},
        headers=headers,
    )
    assert r.status_code == 200, r.text
    return r.json()["id"]


def test_owner_invites_and_collaborator_can_read_and_edit(client):
    owner, oh = _user()
    friend, fh = _user()
    pid = _make_plan(client, oh)

    # friend has no access yet
    assert client.get(f"/api/plans/{pid}", headers=fh).status_code == 404

    r = client.post(
        f"/api/plans/{pid}/collaborators",
        json={"username": friend["username"]},
        headers=oh,
    )
    assert r.status_code == 200, r.text
    assert r.json()["username"] == friend["username"]
    assert r.json()["role"] == "editor"

    # now friend can read and edit
    assert client.get(f"/api/plans/{pid}", headers=fh).status_code == 200
    r = client.put(
        f"/api/plans/{pid}", json={"selections": {"hotel": {"name": "X"}}}, headers=fh
    )
    assert r.status_code == 200, r.text
    # the edit is visible to the owner (last-write-wins, shared blob)
    assert (
        client.get(f"/api/plans/{pid}", headers=oh).json()["selections"]["hotel"][
            "name"
        ]
        == "X"
    )


def test_shared_plan_appears_in_collaborator_plan_list(client):
    owner, oh = _user()
    friend, fh = _user()
    pid = _make_plan(client, oh)
    client.post(
        f"/api/plans/{pid}/collaborators",
        json={"username": friend["username"]},
        headers=oh,
    )
    ids = [p["id"] for p in client.get("/api/plans", headers=fh).json()]
    assert pid in ids


def test_non_owner_cannot_invite_or_delete_plan(client):
    owner, oh = _user()
    friend, fh = _user()
    stranger, sh = _user()
    pid = _make_plan(client, oh)
    client.post(
        f"/api/plans/{pid}/collaborators",
        json={"username": friend["username"]},
        headers=oh,
    )

    # a collaborator can't invite others (owner-only) → 404 (not their plan to own)
    assert (
        client.post(
            f"/api/plans/{pid}/collaborators",
            json={"username": stranger["username"]},
            headers=fh,
        ).status_code
        == 404
    )
    # a collaborator can't delete the plan → 403
    assert client.delete(f"/api/plans/{pid}", headers=fh).status_code == 403
    # a stranger sees nothing
    assert client.get(f"/api/plans/{pid}", headers=sh).status_code == 404


def test_collaborator_can_leave_and_owner_can_remove(client):
    owner, oh = _user()
    friend, fh = _user()
    pid = _make_plan(client, oh)
    client.post(
        f"/api/plans/{pid}/collaborators",
        json={"username": friend["username"]},
        headers=oh,
    )

    # friend removes themselves
    assert (
        client.delete(
            f"/api/plans/{pid}/collaborators/{friend['username']}", headers=fh
        ).status_code
        == 200
    )
    assert client.get(f"/api/plans/{pid}", headers=fh).status_code == 404

    # re-add, then owner removes
    client.post(
        f"/api/plans/{pid}/collaborators",
        json={"username": friend["username"]},
        headers=oh,
    )
    assert (
        client.delete(
            f"/api/plans/{pid}/collaborators/{friend['username']}", headers=oh
        ).status_code
        == 200
    )
    assert (
        client.delete(
            f"/api/plans/{pid}/collaborators/{friend['username']}", headers=oh
        ).status_code
        == 404
    )


def test_invite_validation(client):
    owner, oh = _user()
    pid = _make_plan(client, oh)
    # unknown user
    assert (
        client.post(
            f"/api/plans/{pid}/collaborators",
            json={"username": "ghost-xyz"},
            headers=oh,
        ).status_code
        == 404
    )
    # owner can't be their own collaborator
    assert (
        client.post(
            f"/api/plans/{pid}/collaborators",
            json={"username": owner["username"]},
            headers=oh,
        ).status_code
        == 400
    )


def test_collaborator_limit(client):
    owner, oh = _user()
    pid = _make_plan(client, oh)
    for _ in range(MAX_COLLABORATORS):
        u, _h = _user()
        assert (
            client.post(
                f"/api/plans/{pid}/collaborators",
                json={"username": u["username"]},
                headers=oh,
            ).status_code
            == 200
        )
    over, _h = _user()
    r = client.post(
        f"/api/plans/{pid}/collaborators",
        json={"username": over["username"]},
        headers=oh,
    )
    assert r.status_code == 409


def test_deleting_plan_clears_collaborators(client):
    owner, oh = _user()
    friend, fh = _user()
    pid = _make_plan(client, oh)
    client.post(
        f"/api/plans/{pid}/collaborators",
        json={"username": friend["username"]},
        headers=oh,
    )
    assert client.delete(f"/api/plans/{pid}", headers=oh).status_code == 200
    # friend no longer lists it
    assert pid not in [p["id"] for p in client.get("/api/plans", headers=fh).json()]
