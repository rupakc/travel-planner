"""Collaborative plan editing v2: versioning + attribution, conflict-safe
section merge (optimistic concurrency), group voting, presence heartbeat, the
SSE events stream, and collaboration notifications."""

import asyncio
import json
import uuid

import pytest

from app.core.auth import create_access_token
from app.db import notifications_db
from app.db.users_db import create_user


@pytest.fixture(autouse=True)
def _tables(client, monkeypatch):
    monkeypatch.setattr("app.db.users_db._hash", lambda pw: "unused")
    from app.db.plan_collaborators_db import create_plan_collaborators_table
    from app.db.plan_invites_db import create_plan_invites_table
    from app.db.plan_votes_db import create_plan_votes_table
    from app.services import plan_live

    create_plan_collaborators_table()
    create_plan_invites_table()
    create_plan_votes_table()
    plan_live.reset()
    yield
    plan_live.reset()


def _user(**kw):
    u = create_user(f"clab-{uuid.uuid4().hex[:8]}", "pw-123456789", **kw)
    return u, {"Authorization": f"Bearer {create_access_token({'sub': u['username']})}"}


def _make_plan(client, headers, name="Trip"):
    r = client.post(
        "/api/plans",
        json={"name": name, "search_data": {"destination": "Tokyo"}, "selections": {}},
        headers=headers,
    )
    assert r.status_code == 200, r.text
    return r.json()["id"]


def _join(client, pid, username, owner_headers, headers, role="editor"):
    r = client.post(
        f"/api/plans/{pid}/collaborators",
        json={"username": username, "role": role},
        headers=owner_headers,
    )
    assert r.status_code == 200, r.text
    assert (
        client.post(f"/api/plan-invites/{pid}/accept", headers=headers).status_code
        == 200
    )


# ── Versioning + attribution ────────────────────────────────────────────────


def test_new_plan_starts_at_version_one(client):
    _, oh = _user()
    pid = _make_plan(client, oh)
    plan = client.get(f"/api/plans/{pid}", headers=oh).json()
    assert plan["version"] == 1
    assert plan["section_meta"] == {}


def test_edit_bumps_version_and_records_attribution(client):
    owner, oh = _user()
    pid = _make_plan(client, oh)
    r = client.put(
        f"/api/plans/{pid}", json={"sections": {"hotel": {"name": "H"}}}, headers=oh
    )
    assert r.status_code == 200, r.text
    plan = r.json()
    assert plan["version"] == 2
    assert plan["section_meta"]["hotel"]["by"] == owner["username"]
    assert plan["section_meta"]["hotel"]["version"] == 2
    assert plan["last_edited_by"] == owner["username"]


# ── Conflict-safe section merge ──────────────────────────────────────────────


def test_different_sections_never_clobber(client):
    owner, oh = _user()
    friend, fh = _user()
    pid = _make_plan(client, oh)
    _join(client, pid, friend["username"], oh, fh)

    v1 = client.get(f"/api/plans/{pid}", headers=oh).json()["version"]
    # both edit against the same base version but different sections
    r1 = client.put(
        f"/api/plans/{pid}",
        json={"sections": {"hotel": {"name": "H"}}, "base_version": v1},
        headers=oh,
    )
    assert r1.status_code == 200, r1.text
    # friend's base is now stale for the *plan*, but they touch a different
    # section — they refetch the version and retry (what the client does)
    v2 = client.get(f"/api/plans/{pid}", headers=fh).json()["version"]
    r2 = client.put(
        f"/api/plans/{pid}",
        json={"sections": {"activities": [{"name": "A"}]}, "base_version": v2},
        headers=fh,
    )
    assert r2.status_code == 200, r2.text
    final = client.get(f"/api/plans/{pid}", headers=oh).json()["selections"]
    assert final["hotel"]["name"] == "H"
    assert final["activities"][0]["name"] == "A"


def test_stale_base_version_conflicts_without_writing(client):
    _, oh = _user()
    pid = _make_plan(client, oh)
    v1 = client.get(f"/api/plans/{pid}", headers=oh).json()["version"]
    assert (
        client.put(
            f"/api/plans/{pid}",
            json={"sections": {"hotel": {"name": "A"}}, "base_version": v1},
            headers=oh,
        ).status_code
        == 200
    )
    # a second write against the SAME (now stale) base is rejected, untouched
    r = client.put(
        f"/api/plans/{pid}",
        json={"sections": {"hotel": {"name": "B"}}, "base_version": v1},
        headers=oh,
    )
    assert r.status_code == 409
    body = r.json()["detail"]
    assert body["code"] == "conflict"
    assert body["plan"]["version"] == v1 + 1
    assert body["plan"]["selections"]["hotel"]["name"] == "A"  # the first write stands


def test_section_patch_replaces_only_its_keys_and_null_clears(client):
    _, oh = _user()
    pid = _make_plan(client, oh)
    client.put(
        f"/api/plans/{pid}",
        json={"sections": {"hotel": {"name": "H"}, "sim": {"plan": "5GB"}}},
        headers=oh,
    )
    # patch only hotel; sim is untouched
    client.put(
        f"/api/plans/{pid}", json={"sections": {"hotel": {"name": "H2"}}}, headers=oh
    )
    sel = client.get(f"/api/plans/{pid}", headers=oh).json()["selections"]
    assert sel["hotel"]["name"] == "H2" and sel["sim"]["plan"] == "5GB"
    # null clears a section
    client.put(f"/api/plans/{pid}", json={"sections": {"sim": None}}, headers=oh)
    assert "sim" not in client.get(f"/api/plans/{pid}", headers=oh).json()["selections"]


def test_legacy_full_selections_still_works(client):
    """An older client (no base_version, whole `selections`) keeps working and
    still bumps the version."""
    _, oh = _user()
    pid = _make_plan(client, oh)
    r = client.put(
        f"/api/plans/{pid}", json={"selections": {"hotel": {"name": "Z"}}}, headers=oh
    )
    assert r.status_code == 200 and r.json()["version"] == 2
    assert r.json()["selections"] == {"hotel": {"name": "Z"}}


# ── Group voting ─────────────────────────────────────────────────────────────


def test_votes_tally_and_clear(client):
    owner, oh = _user()
    viewer, vh = _user()
    pid = _make_plan(client, oh)
    _join(client, pid, viewer["username"], oh, vh, role="viewer")

    body = {
        "item_kind": "activity",
        "item_key": "teamlab",
        "vote": 1,
        "label": "teamLab",
    }
    r = client.put(f"/api/plans/{pid}/votes", json=body, headers=oh)
    assert r.status_code == 200, r.text
    assert r.json()["mine"]["activity:teamlab"] == 1
    # a viewer may vote too — it is consensus, not an edit
    r = client.put(f"/api/plans/{pid}/votes", json=body, headers=vh)
    assert r.status_code == 200
    tally = {t["item_key"]: t for t in r.json()["tally"]}
    assert tally["teamlab"]["up"] == 2 and tally["teamlab"]["score"] == 2
    # flip the viewer to a downvote, then clear it
    client.put(
        f"/api/plans/{pid}/votes",
        json={**body, "vote": -1},
        headers=vh,
    )
    client.put(f"/api/plans/{pid}/votes", json={**body, "vote": 0}, headers=vh)
    tally = {
        t["item_key"]: t
        for t in client.get(f"/api/plans/{pid}/votes", headers=oh).json()["tally"]
    }
    assert tally["teamlab"]["score"] == 1 and tally["teamlab"]["up"] == 1


def test_votes_need_plan_access(client):
    _, oh = _user()
    _, sh = _user()
    pid = _make_plan(client, oh)
    body = {"item_kind": "hotel", "item_key": "x", "vote": 1}
    assert (
        client.put(f"/api/plans/{pid}/votes", json=body, headers=sh).status_code == 404
    )
    assert client.get(f"/api/plans/{pid}/votes", headers=sh).status_code == 404


# ── Presence ─────────────────────────────────────────────────────────────────


def test_presence_heartbeat_lists_the_caller(client):
    owner, oh = _user()
    _, sh = _user()
    pid = _make_plan(client, oh)
    r = client.post(f"/api/plans/{pid}/presence", json={"editing": True}, headers=oh)
    assert r.status_code == 200
    viewers = r.json()["viewers"]
    assert viewers == [
        {"username": owner["username"], "role": "owner", "editing": True}
    ]
    # no access → no presence
    assert (
        client.post(
            f"/api/plans/{pid}/presence", json={"editing": True}, headers=sh
        ).status_code
        == 404
    )


# ── SSE events stream ────────────────────────────────────────────────────────


def test_events_stream_opens_with_hello(client):
    _, oh = _user()
    pid = _make_plan(client, oh)
    with client.stream("GET", f"/api/plans/{pid}/events", headers=oh) as r:
        assert r.status_code == 200
        assert "text/event-stream" in r.headers["content-type"]
        payload = None
        for line in r.iter_lines():
            if line.startswith("data:"):
                payload = json.loads(line[len("data:") :].strip())
                break
        assert payload["type"] == "hello"
        assert payload["version"] == 1


# ── Live layer unit (pub/sub + presence) ────────────────────────────────────


def test_plan_live_pubsub_and_presence():
    from app.services import plan_live

    async def run():
        plan_live.reset()
        plan_live.set_loop(asyncio.get_running_loop())
        q = plan_live.subscribe(7)
        plan_live.publish_plan_updated(7, version=3, by="a", changed=["hotel"])
        ev = await asyncio.wait_for(q.get(), 1)
        assert ev == {
            "type": "plan_updated",
            "version": 3,
            "by": "a",
            "sections": ["hotel"],
        }
        viewers = plan_live.touch_presence(7, "a", "editor", True)
        assert viewers == [{"username": "a", "role": "editor", "editing": True}]
        assert plan_live.present_usernames(7) == {"a"}
        plan_live.drop_presence(7, "a")
        assert plan_live.present_usernames(7) == set()
        plan_live.unsubscribe(7, q)

    asyncio.run(run())
    from app.services import plan_live as pl

    pl.reset()


# ── Notifications ────────────────────────────────────────────────────────────


def test_invite_notifies_the_invitee(client):
    owner, oh = _user()
    friend, fh = _user()
    pid = _make_plan(client, oh, name="Kyoto")
    client.post(
        f"/api/plans/{pid}/collaborators",
        json={"username": friend["username"]},
        headers=oh,
    )
    notes = notifications_db.list_notifications(friend["id"])["items"]
    assert any(n["kind"] == "plan_invite" for n in notes)


def test_change_notifies_absent_collaborators_not_the_editor(client):
    owner, oh = _user()
    friend, fh = _user()
    pid = _make_plan(client, oh, name="Osaka")
    _join(client, pid, friend["username"], oh, fh)
    client.put(
        f"/api/plans/{pid}", json={"sections": {"hotel": {"name": "H"}}}, headers=oh
    )
    friend_notes = notifications_db.list_notifications(friend["id"])["items"]
    owner_notes = notifications_db.list_notifications(owner["id"])["items"]
    assert any(n["kind"] == "plan_changed" for n in friend_notes)
    assert not any(n["kind"] == "plan_changed" for n in owner_notes)
