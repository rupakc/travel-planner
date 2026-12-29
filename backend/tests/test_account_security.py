"""Who an email address belongs to, and what a sensitive change asks for."""

import time
import uuid
from urllib.parse import parse_qs, urlparse

import pytest
from fastapi.testclient import TestClient

from app.core.auth import create_access_token
from app.core.config import settings
from app.db import account_tokens_db, oauth_db, sessions_db, users_db
from app.db.accounts_schema import create_account_tables
from app.db.database import get_connection
from app.services import account_email
from app.services.oauth import flow
from app.services.oauth.base import ProviderProfile

PW = "Correct-Horse-Battery-9"
OTHER_PW = "Different-Phrase-Here-7"


def _name() -> str:
    return "s" + uuid.uuid4().hex[:10]


def _email() -> str:
    return f"{_name()}@example.com"


@pytest.fixture
def sent(monkeypatch):
    out: list[dict] = []

    async def fake(kind, to, *, link, locale, username):
        out.append({"kind": kind, "to": to, "link": link, "user": username})
        return True

    monkeypatch.setattr(account_email, "send_account_email", fake)
    monkeypatch.setattr(settings, "smtp_host", "")
    monkeypatch.setattr(settings, "email_log_links", True)
    monkeypatch.setattr(settings, "signup_mode", "open")
    return out


@pytest.fixture
def browser(client):
    """A function making separate browsers (each with its own cookies)."""
    from app.main import app

    return lambda: TestClient(app)


def _token(mail: dict) -> str:
    return parse_qs(urlparse(mail["link"]).query)["token"][0]


def _signup(tc, email, password=PW, name=None):
    name = name or _name()
    r = tc.post(
        "/api/auth/signup",
        json={"username": name, "email": email, "password": password},
    )
    assert r.status_code == 202, r.text
    return name


def _verify(tc, token, headers=None, **body):
    return tc.post(
        "/api/auth/verify-email", json={"token": token, **body}, headers=headers
    )


def _account(client, email=None, *, verified=True):
    u = users_db.create_user(
        _name(), PW, email=email, is_first_login=False, email_verified=verified
    )
    r = client.post("/api/auth/login", json={"username": u["username"], "password": PW})
    return u, {"Authorization": f"Bearer {r.json()['access_token']}"}


def _bearer(u, **claims):
    tok = create_access_token(
        {"sub": u["username"], "uid": u["id"], "tv": u["token_version"], **claims}
    )
    return {"Authorization": f"Bearer {tok}"}


def _error(r) -> tuple[int, str]:
    return r.status_code, r.json()["error_code"]


# ── sign-up: the address is nobody's until its link is used ──────────────────


def test_two_people_can_sign_up_with_one_address(browser, sent):
    email = _email()
    a, b = browser(), browser()
    first = _signup(a, email)
    second = _signup(b, email, OTHER_PW)
    assert [m["kind"] for m in sent] == ["verify", "verify"]
    # the owner opens the other sign-up's link: it isn't their account
    r = _verify(b, _token(sent[0]))
    assert _error(r) == (403, "confirm_password_required")
    r = _verify(b, _token(sent[0]), password=OTHER_PW)
    assert _error(r) == (403, "password_incorrect")
    # their own link works, and then the address is taken
    r = _verify(b, _token(sent[1]))
    assert r.status_code == 200
    assert r.json()["session"]["user"]["username"] == second
    assert _error(_verify(a, _token(sent[0]))) == (409, "email_changed")
    r = b.post("/api/auth/login", json={"username": email, "password": PW})
    assert r.status_code == 401  # the first sign-up's password opens nothing
    assert users_db.get_user_by_login(email)["username"] == second
    assert users_db.get_user_by_username(first)["account_status"] == "pending"


def test_link_opened_elsewhere_asks_for_the_password(browser, sent):
    email = _email()
    _signup(browser(), email)
    phone = browser()
    token = _token(sent[0])
    assert _error(_verify(phone, token)) == (403, "confirm_password_required")
    # neither attempt used the link up
    assert _verify(phone, token, password=PW).status_code == 200


def test_wrong_passwords_on_a_link_count_as_failed_logins(browser, sent, monkeypatch):
    from app.core import rate_limit

    monkeypatch.setattr(settings, "rate_limit_enabled", True)
    monkeypatch.setattr(rate_limit, "limiter", rate_limit.SlidingWindowLimiter())
    _signup(browser(), _email())
    codes = [
        _verify(browser(), _token(sent[0]), password="nope").status_code
        for _ in range(25)
    ]
    assert codes[0] == 403 and codes[-1] == 429


def test_signup_answers_look_the_same_for_a_taken_address(browser, sent):
    taken, free = _email(), _email()
    users_db.create_user(_name(), PW, email=taken, email_verified=True)
    out = []
    for email in (taken, free):
        r = browser().post(
            "/api/auth/signup",
            json={"username": _name(), "email": email, "password": PW},
        )
        cookie = r.headers["set-cookie"].lower()
        assert "httponly" in cookie and "samesite=lax" in cookie
        out.append((r.status_code, set(r.json()), "tp_signup" in cookie))
    assert out[0] == out[1]


def test_only_its_own_signup_can_be_resubmitted(browser, sent):
    email, name = _email(), _name()
    _signup(browser(), email, name=name)
    r = browser().post(
        "/api/auth/signup",
        json={"username": name, "email": email, "password": OTHER_PW},
    )
    assert _error(r) == (409, "username_taken")


def test_a_confirmed_owner_displaces_an_unconfirmed_address(client, browser, sent):
    """An address set on an account but never confirmed doesn't lock its owner
    out of signing up."""
    email = _email()
    holder, h = _account(client, email, verified=False)
    b = browser()
    name = _signup(b, email)
    assert sent[-1]["kind"] == "verify"
    assert _verify(b, _token(sent[-1])).status_code == 200
    assert users_db.get_user_by_email(email)["username"] == name
    me = client.get("/api/auth/me", headers=h).json()
    assert me["email"] == email and me["email_verified"] is False
    assert users_db.get_user_by_id(holder["id"])["email"] is None


def test_a_deactivated_account_keeps_its_address(client, browser, sent):
    email = _email()
    u, _ = _account(client, email, verified=False)
    users_db.deactivate_user(u["username"])
    _signup(browser(), email)
    assert sent == []


def test_reset_on_a_signup_makes_it_the_address_owners(browser, sent):
    email = _email()
    _signup(browser(), email)
    b = browser()
    b.post("/api/auth/password-reset/request", json={"email": email})
    r = b.post(
        "/api/auth/password-reset/confirm",
        json={"token": _token(sent[-1]), "new_password": OTHER_PW},
    )
    assert r.status_code == 200
    r = b.post("/api/auth/login", json={"username": email, "password": PW})
    assert r.status_code == 401


def test_old_pending_rows_move_to_pending_email():
    u = users_db.create_user(_name(), PW, email=_email(), account_status="pending")
    create_account_tables()
    got = users_db.get_user_by_id(u["id"])
    assert got["email"] is None and got["pending_email"] == u["email"]


# ── changing the address ─────────────────────────────────────────────────────


def _put(tc, h, email, **body):
    return tc.put("/api/auth/email", json={"email": email, **body}, headers=h)


def test_changing_a_confirmed_address_needs_the_password(client, sent):
    old, new = _email(), _email()
    u, h = _account(client, old)
    for value in (new, ""):
        assert _error(_put(client, h, value)) == (403, "reauth_required")
        r = _put(client, h, value, password="wrong")
        assert _error(r) == (403, "password_incorrect")
    assert sent == []
    r = _put(client, h, new, password=PW)
    assert r.json() == {
        "email": old,
        "email_verified": True,
        "pending_email": new,
        "verification_sent": True,
    }
    # the old address stays in use until the new one is confirmed
    assert users_db.get_user_by_email(old)["id"] == u["id"]
    assert users_db.get_user_by_email(new) is None
    assert _verify(client, _token(sent[0]), headers=h).status_code == 200
    me = client.get("/api/auth/me", headers=h).json()
    assert me["email"] == new and me["email_verified"] and not me["pending_email"]
    assert [(m["kind"], m["to"]) for m in sent] == [
        ("verify", new),
        ("email_changed", old),
    ]


def test_setting_the_old_address_again_cancels_the_change(client, sent):
    old, new = _email(), _email()
    _, h = _account(client, old)
    _put(client, h, new, password=PW)
    r = _put(client, h, old)
    assert r.json()["pending_email"] is None and r.json()["email"] == old
    assert _error(_verify(client, _token(sent[0]), headers=h)) == (409, "email_changed")


def test_someone_elses_link_does_not_attach_their_address(client, browser, sent):
    """Asking for an address one doesn't own: its owner opening the link in
    their own browser, signed in or not, confirms nothing."""
    theirs = _email()
    u, h = _account(client)
    assert _put(client, h, theirs, password=PW).json()["verification_sent"] is True
    _, owner = _account(client, _email())
    token = _token(sent[0])
    for headers in (None, owner):
        r = _verify(browser(), token, headers=headers)
        assert _error(r) == (403, "confirm_password_required")
    assert users_db.get_user_by_id(u["id"])["email"] is None


def test_first_address_without_the_password_is_confirmed_with_it(client, sent):
    """Older apps send only the address; the link then asks for the password."""
    email = _email()
    _, h = _account(client)
    r = _put(client, h, email)
    assert r.status_code == 200 and r.json()["email"] == email
    token = _token(sent[0])
    assert _error(_verify(client, token, headers=h)) == (
        403,
        "confirm_password_required",
    )
    assert _verify(client, token, headers=h, password=PW).status_code == 200


def test_the_old_address_can_undo_the_change(client, sent):
    old, new = _email(), _email()
    u, h = _account(client, old)
    oauth_db.add_identity(u["id"], "github", uuid.uuid4().hex, email=new,
                          email_verified=True, display_name=None, picture_url=None,
                          secret_enc=None)  # fmt: skip
    _put(client, h, new, password=PW)
    _verify(client, _token(sent[0]), headers=h)
    third = _email()
    _put(client, h, third, password=PW)
    _verify(client, _token(sent[2]), headers=h)
    undo, later = _token(sent[1]), _token(sent[3])
    assert [m["to"] for m in sent] == [new, old, third, new]
    r = client.post(
        "/api/auth/password-reset/confirm",
        json={"token": undo, "new_password": OTHER_PW},
    )
    assert r.status_code == 200, r.text
    assert r.json()["session"]["user"]["email"] == old
    assert r.json()["session"]["user"]["email_verified"] is True
    assert _error(client.get("/api/auth/me", headers=h)) == (401, "session_revoked")
    r = client.post("/api/auth/login", json={"username": old, "password": PW})
    assert r.status_code == 401
    with get_connection() as conn:
        left = conn.execute(
            "SELECT COUNT(*) FROM user_identities WHERE user_id = ?", (u["id"],)
        ).fetchone()[0]
    assert left == 0
    # the later change's undo link and this one are spent
    for token, want in ((later, "token_invalid"), (undo, "token_used")):
        r = client.post(
            "/api/auth/password-reset/confirm",
            json={"token": token, "new_password": PW},
        )
        assert r.json()["error_code"] == want


def test_removing_the_address_also_tells_it(client, sent):
    old = _email()
    _, h = _account(client, old)
    assert _put(client, h, "", password=PW).json()["email"] is None
    assert [(m["kind"], m["to"]) for m in sent] == [("email_changed", old)]


# ── adding a sign-in method, passwordless accounts ───────────────────────────


@pytest.fixture
def github(monkeypatch):
    monkeypatch.setattr("app.api.routes.oauth._configured", lambda p: True)


def _link(client, h, **body):
    return client.post(
        "/api/auth/oauth/link-ticket", json={"provider": "github", **body}, headers=h
    )


def test_linking_needs_the_password(client, github):
    _, h = _account(client)
    assert _error(_link(client, h)) == (403, "reauth_required")
    assert _error(_link(client, h, password="no")) == (403, "password_incorrect")
    assert _link(client, h, password=PW).status_code == 200


def test_without_a_password_a_fresh_sign_in_counts(client, github):
    u = users_db.create_user(_name(), password_hash="!", signup_method="oauth")
    now = int(time.time())
    for claims in ({}, {"auth_time": now - 3600}, {"auth_time": now + 3600}):
        r = _link(client, _bearer(u, **claims))
        assert _error(r) == (403, "fresh_login_required")
    assert _link(client, _bearer(u, auth_time=now)).status_code == 200


def test_a_refreshed_session_is_not_a_fresh_sign_in(client, github):
    u = users_db.create_user(_name(), password_hash="!", signup_method="oauth")
    token = sessions_db.create_refresh(u["id"], "android", None, u["token_version"])
    r = client.post("/api/auth/refresh", json={"refresh_token": token})
    h = {"Authorization": f"Bearer {r.json()['access_token']}"}
    assert _error(_link(client, h)) == (403, "fresh_login_required")


def _google(email):
    return ProviderProfile(
        subject=uuid.uuid4().hex,
        email=email,
        email_verified=True,
        email_trusted=True,
        display_name=None,
        picture_url=None,
    )


def _resolve(email):
    return flow.resolve_identity(
        _google(email), "google", link_user_id=None, secret=None
    )


def test_first_social_sign_in_drops_a_password_set_before_proof(client):
    email = _email()
    u, h = _account(client, email)  # verified without proof of the account
    out = _resolve(email)
    assert isinstance(out, flow.SignedIn) and out.user["id"] == u["id"]
    assert out.user["password_hash"] == "!"
    assert _error(client.get("/api/auth/me", headers=h)) == (401, "session_revoked")


def test_first_social_sign_in_keeps_a_proven_password(client):
    email = _email()
    u, h = _account(client)
    users_db.set_pending_email(u["id"], email, authed=True)
    assert users_db.confirm_email(u["id"], email)
    assert _resolve(email).user["id"] == u["id"]
    assert client.get("/api/auth/me", headers=h).status_code == 200


# ── reset links ──────────────────────────────────────────────────────────────


def _reset(client, token, pw=OTHER_PW):
    return client.post(
        "/api/auth/password-reset/confirm", json={"token": token, "new_password": pw}
    )


def test_asking_again_keeps_the_last_links_working(client, sent):
    email = _email()
    _account(client, email)
    for _ in range(4):
        client.post("/api/auth/password-reset/request", json={"email": email})
    links = [_token(m) for m in sent]
    assert len(links) == 4
    assert _error(_reset(client, links[0])) == (400, "token_invalid")
    assert _reset(client, links[1]).status_code == 200
    for link in links[2:]:  # one was used: the others no longer work
        assert _reset(client, link, PW).status_code in (400, 409)


def test_requests_over_the_limit_do_not_touch_earlier_links(client, sent, monkeypatch):
    from app.core import rate_limit

    email = _email()
    _account(client, email)
    monkeypatch.setattr(settings, "rate_limit_enabled", True)
    monkeypatch.setattr(settings, "rate_limit_email_address", 1)
    monkeypatch.setattr(settings, "rate_limit_auth_email", 100)
    monkeypatch.setattr(rate_limit, "limiter", rate_limit.SlidingWindowLimiter())
    for _ in range(6):
        r = client.post("/api/auth/password-reset/request", json={"email": email})
        assert r.status_code == 202
    assert len(sent) == 1
    assert _reset(client, _token(sent[0])).status_code == 200


def test_a_password_change_cancels_reset_links(client, sent):
    email = _email()
    u, h = _account(client, email)
    client.post("/api/auth/password-reset/request", json={"email": email})
    r = client.post(
        "/api/auth/change-password",
        json={"current_password": PW, "new_password": OTHER_PW},
        headers=h,
    )
    assert r.status_code == 200
    assert _error(_reset(client, _token(sent[0]))) == (400, "token_invalid")
    client.post("/api/auth/password-reset/request", json={"email": email})
    users_db.admin_reset_password(u["username"], PW)
    assert _error(_reset(client, _token(sent[1]))) == (400, "token_invalid")


def test_a_link_for_another_address_goes_when_a_new_one_is_sent():
    u = users_db.create_user(_name(), PW)
    first = account_tokens_db.issue_token(u["id"], "verify_email", "a@example.com")
    account_tokens_db.issue_token(u["id"], "verify_email", "b@example.com")
    from datetime import UTC, datetime

    out = account_tokens_db.peek_token(first, "verify_email", datetime.now(UTC))
    assert out == account_tokens_db.TokenError("invalid")


def test_admin_list_hides_secrets_and_shows_the_waiting_address(client, admin_headers):
    u = users_db.create_pending_user(
        _name(), _email(), PW, None, None, None, binding_hash="x"
    )
    rows = client.get("/api/admin/users", headers=admin_headers).json()
    row = next(r for r in rows if r["id"] == u["id"])
    assert row["email"] == u["pending_email"]
    assert not {"password_hash", "signup_binding_hash"} & set(row)
