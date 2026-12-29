"""Native accounts: sign-up, email verification and password reset.

Nothing here reveals whether an email address has an account: resend and
reset-request always answer 202, and sign-up with an already registered
email answers exactly like a new sign-up (the owner gets an "already
registered" email instead). Emails are sent in the background, after the
response, and every send also counts against a silent per-address limit
(``email_address``, keyed by the address's SHA-256) that skips the send but
still answers 202. Tokens are never logged.

An address belongs to an account only once its link was used *and* whoever
used it showed that the account is theirs: the browser that signed up, a
session that re-authenticated, or the password. Until then anyone else can
still sign up with it, and the first to prove both gets it.
"""

import hashlib
import hmac
import logging
import re
import secrets
from datetime import UTC, datetime

from fastapi import APIRouter, BackgroundTasks, Depends, Request, Response
from pydantic import BaseModel, Field

from ...core.auth import fresh_login, get_current_user, get_optional_user
from ...core.config import settings
from ...core.errors import ApiError
from ...core.passwords import password_problem
from ...core.rate_limit import caller_key, try_consume
from ...core.session import Client, issue_session
from ...core.session_payload import user_payload
from ...core.urls import public_base_url, public_url
from ...db import account_tokens_db as tokens
from ...db import email_undo_db, invites_db, users_db
from ...db.reserved_usernames import RESERVED_USERNAMES
from ...db.sessions_db import revoke_all
from ...game import hooks
from ...services import account_email
from .account import _display_name
from .auth import (
    _EMAIL_RE,
    PASSWORD_DETAIL,
    confirm_password,
    notify_old_email,
    reauthenticate,
)

logger = logging.getLogger(__name__)

router = APIRouter()

_USERNAME_RE = re.compile(r"^[a-z0-9_]{3,20}$")
_LOCALES = frozenset({"en", "es", "de", "fr", "hi", "zh", "bn"})

_TOKEN_ERRORS = {
    "invalid": (400, "token_invalid", "This link is not valid."),
    "expired": (410, "token_expired", "This link has expired. Ask for a new one."),
    "used": (409, "token_used", "This link was already used."),
}


def _now() -> datetime:
    return datetime.now(UTC)


def _ttl_s() -> int:
    return int(settings.account_token_ttl_minutes) * 60


def _limited(bucket: str):
    """Rate-limit dependency answering the contract ``429 rate_limited``."""

    async def enforce(
        request: Request, user: dict | None = Depends(get_optional_user)
    ) -> None:
        wait = try_consume(bucket, caller_key(request, user))
        if wait is not None:
            raise ApiError(
                429,
                "rate_limited",
                f"Too many requests — please wait {wait} seconds and try again.",
                headers={"Retry-After": str(wait)},
            )

    return enforce


def _require_email() -> None:
    if not account_email.email_delivery_available():
        raise ApiError(
            503, "email_unavailable", "Email can't be sent right now. Try again later."
        )


def _locale(value: str | None) -> str | None:
    v = (value or "").strip().lower()
    return v if v in _LOCALES else None


def address_allowed(to: str, kind: str) -> bool:
    """Take one ``email_address`` token for this address (keyed by its
    SHA-256). False when over the limit: the caller skips the send silently.
    Every account email passes through here."""
    key = hashlib.sha256(to.strip().lower().encode()).hexdigest()
    if try_consume("email_address", key) is not None:
        logger.info("account_email.address_limited kind=%s", kind)
        return False
    return True


def _send(
    background: BackgroundTasks,
    kind: str,
    to: str,
    *,
    link: str | None,
    locale: str | None,
    username: str,
) -> None:
    """Queue an account email. The caller checked ``address_allowed`` first
    (before issuing a link, so a refused email never touches earlier links)."""
    background.add_task(
        account_email.send_account_email,
        kind,
        to,
        link=link,
        locale=locale,
        username=username,
    )


def _send_verify(background, user: dict, email: str, locale: str | None) -> None:
    if not address_allowed(email, "verify"):
        return
    token = tokens.issue_token(user["id"], "verify_email", email, now=_now())
    _send(
        background,
        "verify",
        email,
        link=public_url(f"/verify?token={token}"),
        locale=locale or user.get("locale"),
        username=user["username"],
    )


def _token_error(err: tokens.TokenError) -> ApiError:
    status, code, detail = _TOKEN_ERRORS[err.reason]
    return ApiError(status, code, detail)


def _password(password: str, username: str, email: str | None) -> None:
    problem = password_problem(password, username=username, email=email)
    if problem:
        raise ApiError(422, problem, PASSWORD_DETAIL[problem])


# ── the browser that signed up ───────────────────────────────────────────────

SIGNUP_COOKIE = "tp_signup"
_COOKIE_PATH = "/api/auth"
_COOKIE_DAYS = 7


def _binding_hash(value: str | None) -> str | None:
    return hashlib.sha256(value.encode()).hexdigest() if value else None


def _set_signup_cookie(response: Response) -> str:
    value = secrets.token_urlsafe(32)
    response.set_cookie(
        SIGNUP_COOKIE,
        value,
        max_age=_COOKIE_DAYS * 86400,
        path=_COOKIE_PATH,
        httponly=True,
        secure=public_base_url().startswith("https://"),
        samesite="lax",
    )
    return value


def _same_browser(user: dict, request: Request) -> bool:
    want = user.get("signup_binding_hash")
    got = _binding_hash(request.cookies.get(SIGNUP_COOKIE))
    return bool(want and got and hmac.compare_digest(want, got))


def _own_signup(rows: list[dict], request: Request) -> dict | None:
    """Of the unconfirmed sign-ups for one address, this browser's, else the
    newest."""
    rows = [u for u in rows if u["is_active"]]
    return next((u for u in rows if _same_browser(u, request)), None) or next(
        iter(rows), None
    )


# ── sign-up ──────────────────────────────────────────────────────────────────


class SignupRequest(BaseModel):
    username: str = Field(..., max_length=256)
    email: str = Field(..., max_length=1024)
    password: str = Field(..., max_length=1024)
    display_name: str | None = Field(None, max_length=1024)
    invite_code: str | None = Field(None, max_length=64)
    locale: str | None = Field(None, max_length=16)
    client: Client = "web"


def _clean_signup(req: SignupRequest) -> tuple[str, str, str | None]:
    username = req.username.strip().lower()
    if not _USERNAME_RE.match(username):
        raise ApiError(
            422,
            "username_invalid",
            "Use 3–20 letters, digits or underscores for the username.",
        )
    if username in RESERVED_USERNAMES:
        raise ApiError(422, "username_reserved", "That username is reserved.")
    email = req.email.strip().lower()
    if len(email) > 254 or not _EMAIL_RE.match(email):
        raise ApiError(422, "email_invalid", "That doesn't look like an email address.")
    _password(req.password, username, email)
    display = None if req.display_name is None else _display_name(req.display_name)
    return username, email, display


@router.post(
    "/auth/signup", status_code=202, dependencies=[Depends(_limited("signup"))]
)
def signup(
    req: SignupRequest,
    request: Request,
    response: Response,
    background: BackgroundTasks,
):
    if not settings.signup_enabled:  # operator opt-in (SIGNUP_ENABLED)
        raise ApiError(
            503, "email_unavailable", "Email can't be sent right now. Try again later."
        )
    _require_email()
    username, email, display = _clean_signup(req)
    locale = _locale(req.locale)
    accepted = {"status": "verification_sent", "email": email, "expires_in": _ttl_s()}

    code = (req.invite_code or "").strip()
    if settings.signup_mode == "invite":
        if not code:
            raise ApiError(403, "invite_required", "Sign-up needs an invite code.")
        if invites_db.check_invite(code) is None:
            raise ApiError(403, "invite_invalid", "That invite code is not valid.")

    # Set for every answer, so it says nothing about the address either.
    binding = _set_signup_cookie(response) if req.client == "web" else None
    owner = users_db.get_user_by_email(email)
    if owner and owner["is_active"] and not owner.get("email_verified"):
        owner = None  # never confirmed: whoever confirms it first gets it
    # Re-submitting one's own pending sign-up (same username + email, from the
    # same browser or with the same password) is not "taken": it replaces it.
    mine = next(
        (
            u
            for u in users_db.pending_signups(email)
            if u["username"].lower() == username
            and (
                _same_browser(u, request)
                or users_db._verify(req.password, u["password_hash"])
            )
        ),
        None,
    )
    if mine is None and not users_db.username_available(username, _now()):
        raise ApiError(409, "username_taken", "That username is taken.")

    def already_registered(owner: dict | None) -> dict:
        if (
            owner
            and owner["is_active"]
            and address_allowed(email, "already_registered")
        ):
            _send(
                background,
                "already_registered",
                email,
                link=None,
                locale=locale or owner.get("locale"),
                username=owner["username"],
            )
        return accepted

    if owner:
        users_db._hash(req.password)  # same bcrypt cost as a real sign-up
        return already_registered(owner)

    invite_id = None
    if settings.signup_mode == "invite":
        invite_id = invites_db.consume_invite(code)
        if invite_id is None:  # lost the race for the last use
            raise ApiError(403, "invite_invalid", "That invite code is not valid.")
    try:
        user = users_db.create_pending_user(
            username,
            email,
            req.password,
            display,
            locale,
            invite_id,
            replaces=mine["id"] if mine else None,
            binding_hash=_binding_hash(binding),
        )
    except users_db.UsernameTakenError:
        if invite_id is not None:
            logger.info("signup.race_lost invite_use_kept invite_id=%s", invite_id)
        raise ApiError(409, "username_taken", "That username is taken.")
    except users_db.EmailInUseError:
        if invite_id is not None:
            logger.info("signup.race_lost invite_use_kept invite_id=%s", invite_id)
        return already_registered(users_db.get_user_by_email(email))
    _send_verify(background, user, email, locale)
    return accepted


# ── verify ───────────────────────────────────────────────────────────────────


class EmailRequest(BaseModel):
    email: str = Field(..., max_length=1024)
    locale: str | None = Field(None, max_length=16)


@router.post(
    "/auth/verify-email/resend",
    status_code=202,
    dependencies=[Depends(_limited("auth_email"))],
)
def resend_verification(
    req: EmailRequest,
    request: Request,
    background: BackgroundTasks,
    current: dict | None = Depends(get_optional_user),
):
    _require_email()
    email = req.email.strip().lower()
    if email:
        user = _own_signup(users_db.pending_signups(email), request)
        if user is None:
            user = users_db.get_user_by_email(email)
        if current and (current.get("pending_email") or "").lower() == email:
            user = current  # a signed-in account changing to this address
        if user and user["is_active"] and not _confirmed(user, email):
            _send_verify(background, user, email, _locale(req.locale))
    return {"status": "verification_sent"}


def _confirmed(user: dict, email: str) -> bool:
    return bool(user.get("email_verified")) and (
        (user.get("email") or "").lower() == email
    )


class VerifyRequest(BaseModel):
    token: str = Field(..., max_length=256)
    password: str | None = Field(None, max_length=1024)
    client: Client = "web"
    device_name: str | None = Field(None, max_length=64)


def _prove_account(
    user: dict,
    email: str,
    password: str | None,
    request: Request,
    current: dict | None,
    fresh: bool,
) -> None:
    """The link proves the address; this proves the account. Raises 403 when
    whoever opened the link hasn't shown that the account is theirs."""
    if password:
        if not user_payload(user)["has_password"] or not confirm_password(
            user, password, request
        ):
            raise ApiError(403, "password_incorrect", "That password is incorrect.")
        return
    if user.get("account_status") == "pending":
        if _same_browser(user, request):
            return
    elif current and current["id"] == user["id"]:
        asked = (user.get("pending_email") or "").lower() == email
        if asked and user.get("pending_email_authed"):
            return
        if not user_payload(user)["has_password"]:
            reauthenticate(user, None, request, fresh)
            return
    if user_payload(user)["has_password"]:
        raise ApiError(
            403,
            "confirm_password_required",
            "Enter your Argonaut password to confirm this email address.",
        )
    raise ApiError(
        403,
        "confirm_sign_in_required",
        "Sign in to your account, then open this link again.",
    )


@router.post("/auth/verify-email", dependencies=[Depends(_limited("account"))])
def verify_email(
    req: VerifyRequest,
    request: Request,
    background: BackgroundTasks,
    current: dict | None = Depends(get_optional_user),
    fresh: bool = Depends(fresh_login),
):
    found = tokens.peek_token(req.token, "verify_email", _now())
    if isinstance(found, tokens.TokenError):
        raise _token_error(found)
    user = users_db.get_user_by_id(found["user_id"])
    if not user:
        raise _token_error(tokens.TokenError("invalid"))
    changed = ApiError(409, "email_changed", "This link was for another email.")
    email = found["email"]
    if not users_db.awaits_email(user, email) or users_db.email_owned_by_other(
        email, user["id"]
    ):
        raise changed
    # Before the link is used up: a missing or wrong password can be retried.
    _prove_account(user, email, req.password, request, current, fresh)
    res = tokens.redeem_token(req.token, "verify_email", _now())
    if isinstance(res, tokens.TokenError):
        raise _token_error(res)
    if not users_db.confirm_email(user["id"], email):
        raise changed
    old = (user.get("email") or "").lower()
    if old and old != email and user.get("email_verified"):
        notify_old_email(user, old, background)
    game = hooks.on_email_verified(user["id"])
    session = None
    if user.get("account_status") == "pending" and user["is_active"]:
        user = users_db.get_user_by_id(user["id"])
        session = issue_session(user, req.client, req.device_name)
    return {"status": "verified", "session": session, "game": game}


# ── password reset ───────────────────────────────────────────────────────────


@router.post(
    "/auth/password-reset/request",
    status_code=202,
    dependencies=[Depends(_limited("auth_email"))],
)
def password_reset_request(
    req: EmailRequest, request: Request, background: BackgroundTasks
):
    _require_email()
    email = req.email.strip().lower()
    # Only to a proven address (or an unconfirmed sign-up, which reset
    # activates): an active account's unverified email may be someone else's
    # claim.
    user = users_db.get_user_by_email(email) if email else None
    if user and user["is_active"] and not user.get("email_verified"):
        user = None
    if user is None and email:
        user = _own_signup(users_db.pending_signups(email), request)
    if user and user["is_active"] and address_allowed(email, "reset"):
        token = tokens.issue_token(user["id"], "reset_password", email, now=_now())
        _send(
            background,
            "reset",
            email,
            link=public_url(f"/reset-password?token={token}"),
            locale=_locale(req.locale) or user.get("locale"),
            username=user["username"],
        )
    return {"status": "reset_sent"}


class ResetConfirm(BaseModel):
    token: str = Field(..., max_length=256)
    new_password: str = Field(..., max_length=1024)
    client: Client = "web"
    device_name: str | None = Field(None, max_length=64)


@router.post("/auth/password-reset/confirm")
def password_reset_confirm(req: ResetConfirm):
    """Choose a new password with a reset link, or with the link that undoes an
    email change (which also gives the account its old address back)."""
    now = _now()
    found = tokens.peek_token(req.token, "reset_password", now)
    undo = False
    if isinstance(found, tokens.TokenError) and found.reason == "invalid":
        found = email_undo_db.peek(req.token, now)
        undo = True
    if isinstance(found, tokens.TokenError):
        raise _token_error(found)
    invalid = _token_error(tokens.TokenError("invalid"))
    email = found["email"]
    user = users_db.get_user_by_id(found["user_id"])
    if (
        not user
        or not user["is_active"]
        or users_db.email_owned_by_other(email, user["id"])
    ):
        raise invalid
    pending = user.get("account_status") == "pending"
    # The link went to the address the account had then; a changed account
    # doesn't honour it.
    if not undo:
        address = user.get("pending_email") if pending else user.get("email")
        if (address or "").lower() != email:
            raise invalid
    # Check the password first: a rejected one doesn't use the link up.
    _password(req.new_password, user["username"], email)
    res = (
        email_undo_db.redeem(req.token, now)
        if undo
        else tokens.redeem_token(req.token, "reset_password", now)
    )
    if isinstance(res, tokens.TokenError):
        raise _token_error(res)
    if undo and not users_db.restore_email(user["id"], email):
        raise invalid
    # The email is proven: a pending account becomes active and verified. An
    # active account's unverified email is never marked verified by a reset.
    if pending and not users_db.confirm_email(user["id"], email):
        raise invalid
    users_db.change_password(user["username"], req.new_password)
    users_db.bump_token_version(user["id"])
    revoke_all(user["id"])
    if user.get("email_verified"):
        # the address and the password now come from the same person
        users_db.mark_email_bound(user["id"])
    if pending:
        hooks.on_email_verified(user["id"])
    user = users_db.get_user_by_id(user["id"])
    return {
        "status": "password_reset",
        "session": issue_session(user, req.client, req.device_name),
    }


# ── verify the signed-in account's email ─────────────────────────────────────


class LocaleBody(BaseModel):
    locale: str | None = Field(None, max_length=16)


def _pending_address(user: dict) -> str:
    """The address the account is waiting to confirm. A social sign-up from
    before ``pending_email`` existed has it in the newest unused verify token,
    else on the newest identity. "" when there is none, or another account
    owns it by now."""
    from ...db.database import get_connection

    email = user.get("pending_email")
    if not email and user.get("email"):
        return "" if user.get("email_verified") else user["email"].lower()
    if not email:
        email = tokens.latest_unused_email(user["id"], "verify_email")
    if not email:
        with get_connection() as conn:
            row = conn.execute(
                "SELECT email FROM user_identities WHERE user_id = ?"
                " AND email IS NOT NULL ORDER BY created_at DESC, id DESC LIMIT 1",
                (user["id"],),
            ).fetchone()
        email = row["email"] if row else None
    email = (email or "").strip().lower()
    if email and users_db.email_owned_by_other(email, user["id"]):
        return ""
    return email


@router.post(
    "/account/email/verify",
    status_code=202,
    dependencies=[Depends(_limited("auth_email"))],
)
def account_email_verify(
    background: BackgroundTasks,
    body: LocaleBody | None = None,
    user: dict = Depends(get_current_user),
):
    email = _pending_address(user)
    if not email and user.get("email_verified"):
        raise ApiError(409, "already_verified", "Your email is already confirmed.")
    if not email:
        raise ApiError(422, "no_email", "Add an email address first.")
    _require_email()
    _send_verify(background, user, email, _locale(body.locale if body else None))
    return {"status": "verification_sent", "email": email, "expires_in": _ttl_s()}
