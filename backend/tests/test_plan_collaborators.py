"""Shared-plan collaboration: inviting co-editors, their access to GET/PUT,
list-plans inclusion, and the owner/self removal rules."""

import uuid

import pytest

from app.core.auth import create_access_token
from app.db.plan_collaborators_db import (
    MAX_COLLABORATORS,
    create_plan_collaborators_table,
)
from app.db.plan_invites_db import create_plan_invites_table
from app.db.users_db import create_user


@pytest.fixture(autouse=True)
def _tables(client, monkeypatch):
    monkeypatch.setattr("app.db.users_db._hash", lambda pw: "unused")
    create_plan_collaborators_table()
    create_plan_invites_table()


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


def _invite(client, pid, username, headers):
    return client.post(
        f"/api/plans/{pid}/collaborators", json={"username": username}, headers=headers
    )


def _join(client, pid, username, owner_headers, headers):
    """Invite and accept."""
    r = _invite(client, pid, username, owner_headers)
    assert r.status_code == 200, r.text
    r = client.post(f"/api/plan-invites/{pid}/accept", headers=headers)
    assert r.status_code == 200, r.text


def _invites(client, headers):
    return client.get("/api/plan-invites", headers=headers).json()["invites"]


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
    assert r.json()["status"] == "pending"

    # an invitation alone gives no access and adds nothing to their list
    assert client.get(f"/api/plans/{pid}", headers=fh).status_code == 404
    assert client.get("/api/plans", headers=fh).json() == []
    assert client.post(f"/api/plan-invites/{pid}/accept", headers=fh).status_code == 200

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
    _join(client, pid, friend["username"], oh, fh)
    ids = [p["id"] for p in client.get("/api/plans", headers=fh).json()]
    assert pid in ids


def test_non_owner_cannot_invite_or_delete_plan(client):
    owner, oh = _user()
    friend, fh = _user()
    stranger, sh = _user()
    pid = _make_plan(client, oh)
    _join(client, pid, friend["username"], oh, fh)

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
    _join(client, pid, friend["username"], oh, fh)

    # friend removes themselves
    assert (
        client.delete(
            f"/api/plans/{pid}/collaborators/{friend['username']}", headers=fh
        ).status_code
        == 200
    )
    assert client.get(f"/api/plans/{pid}", headers=fh).status_code == 404

    # re-add, then owner removes
    _join(client, pid, friend["username"], oh, fh)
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
    assert _invite(client, pid, "  ", oh).status_code == 400
    # owner can't be their own collaborator
    assert _invite(client, pid, owner["username"], oh).status_code == 400


def test_an_unknown_name_answers_like_a_known_one(client):
    from app.db import social_db

    owner, oh = _user()
    friend, fh = _user()
    blocker, bh = _user()
    social_db.block(blocker["id"], owner["id"])
    pid = _make_plan(client, oh)
    answers = [
        _invite(client, pid, name, oh)
        for name in (friend["username"], "ghost-xyz", blocker["username"])
    ]
    assert {r.status_code for r in answers} == {200}
    assert len({tuple(sorted(r.json())) for r in answers}) == 1
    assert {r.json()["status"] for r in answers} == {"pending"}
    listed = client.get(f"/api/plans/{pid}/collaborators", headers=oh).json()
    assert [c["status"] for c in listed["collaborators"]] == ["pending"] * 3
    assert len(_invites(client, fh)) == 1
    assert _invites(client, bh) == []  # someone they blocked can't reach them


def test_invite_shows_who_and_what_and_only_to_the_invited(client):
    owner, oh = _user()
    friend, fh = _user()
    stranger, sh = _user()
    pid = _make_plan(client, oh, name="Tokyo in spring")
    _invite(client, pid, friend["username"], oh)
    (invite,) = _invites(client, fh)
    assert (invite["plan_id"], invite["plan_name"], invite["invited_by"]) == (
        pid,
        "Tokyo in spring",
        owner["username"],
    )
    assert _invites(client, sh) == []
    r = client.post(f"/api/plan-invites/{pid}/accept", headers=sh)
    assert r.status_code == 404
    assert client.get(f"/api/plans/{pid}", headers=sh).status_code == 404


def test_other_collaborators_do_not_see_pending_invites(client):
    owner, oh = _user()
    friend, fh = _user()
    pid = _make_plan(client, oh)
    _join(client, pid, friend["username"], oh, fh)
    _invite(client, pid, "someone-else", oh)
    seen = client.get(f"/api/plans/{pid}/collaborators", headers=fh).json()
    assert [(c["username"], c["status"]) for c in seen["collaborators"]] == [
        (friend["username"], "accepted")
    ]


def test_declined_invite_stays_away_and_the_owner_is_not_told(client):
    owner, oh = _user()
    friend, fh = _user()
    pid = _make_plan(client, oh)
    _invite(client, pid, friend["username"], oh)
    assert client.delete(f"/api/plan-invites/{pid}", headers=fh).status_code == 200
    assert _invites(client, fh) == []
    r = client.post(f"/api/plan-invites/{pid}/accept", headers=fh)
    assert r.status_code == 404
    # sent again: same answer for the owner, nothing new for the friend
    assert _invite(client, pid, friend["username"], oh).json()["status"] == "pending"
    assert _invites(client, fh) == []


def test_owner_can_withdraw_an_invite(client):
    owner, oh = _user()
    friend, fh = _user()
    pid = _make_plan(client, oh)
    _invite(client, pid, friend["username"], oh)
    url = f"/api/plans/{pid}/collaborators/{friend['username']}"
    assert client.delete(url, headers=oh).status_code == 200
    assert _invites(client, fh) == []
    assert client.delete(url, headers=oh).status_code == 404


def test_blocking_the_inviter_hides_the_invite(client):
    from app.db import social_db

    owner, oh = _user()
    friend, fh = _user()
    pid = _make_plan(client, oh)
    _invite(client, pid, friend["username"], oh)
    social_db.block(friend["id"], owner["id"])
    assert _invites(client, fh) == []


def test_invites_are_rate_limited(client, monkeypatch):
    from app.core import rate_limit
    from app.core.config import settings

    owner, oh = _user()
    pid = _make_plan(client, oh)
    monkeypatch.setattr(settings, "rate_limit_enabled", True)
    monkeypatch.setattr(settings, "rate_limit_collaborate", 2)
    monkeypatch.setattr(rate_limit, "limiter", rate_limit.SlidingWindowLimiter())
    codes = [_invite(client, pid, f"p{i}", oh).status_code for i in range(3)]
    assert codes == [200, 200, 429]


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
    _join(client, pid, friend["username"], oh, fh)
    assert client.delete(f"/api/plans/{pid}", headers=oh).status_code == 200
    # friend no longer lists it
    assert pid not in [p["id"] for p in client.get("/api/plans", headers=fh).json()]
