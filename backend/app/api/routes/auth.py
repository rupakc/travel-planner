import re

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from ...core.auth import fresh_login, get_current_user
from ...core.errors import ApiError
from ...core.passwords import (
    MAX_PASSWORD_LENGTH,
    MIN_PASSWORD_LENGTH_V2,
    password_problem,
)
from ...core.rate_limit import (
    caller_key,
    login_locked,
    rate_limit,
    record_login_failure,
    too_many,
)
from ...core.session import (
    Client,
    email_hint,
    is_mobile,
    issue_session,
    session_tokens,
)
from ...core.session_payload import user_payload
from ...core.urls import public_url
from ...db import email_undo_db
from ...db.account_tokens_db import issue_token
from ...db.sessions_db import device_seen, revoke_all
from ...db.users_db import (
    _verify,
    authenticate_user,
    bump_token_version,
    change_password,
    drop_pending_email,
    email_owned_by_other,
    get_user_by_id,
    get_user_by_login,
    set_email,
    set_pending_email,
)

router = APIRouter()

PASSWORD_DETAIL = {
    "password_too_short": f"Use at least {MIN_PASSWORD_LENGTH_V2} characters.",
    "password_too_long": f"Use at most {MAX_PASSWORD_LENGTH} characters.",
    "password_common": "That password is too common. Pick something less guessable.",
    "password_matches_identity": "Don't use your username or email as the password.",
}


# Accepted input, well past any real value: a new password over
# MAX_PASSWORD_LENGTH still gets its own message.
MAX_LOGIN_LENGTH = 254
MAX_PASSWORD_INPUT = 1024


class LoginRequest(BaseModel):
    username: str = Field(max_length=MAX_LOGIN_LENGTH)
    password: str = Field(max_length=MAX_PASSWORD_INPUT)
    client: Client = "web"
    device_name: str | None = Field(None, max_length=64)


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(max_length=MAX_PASSWORD_INPUT)
    new_password: str = Field(max_length=MAX_PASSWORD_INPUT)
    client: Client = "web"
    device_name: str | None = Field(None, max_length=64)


# A fixed bcrypt hash, verified when the login names no usable account so
# unknown, inactive and password-less logins cost the same time as a real one.
_DUMMY_HASH = "$2b$12$kRZsB.iPBmEFn5Bh.S/lAOYgfSJCh1jANaXySDq1FqSmN/zlVon9."


@router.post("/auth/login", dependencies=[Depends(rate_limit("login"))])
def login(req: LoginRequest, request: Request, background: BackgroundTasks):
    # Per-IP attempts are the "login" bucket. Failures lock this account for
    # this IP (and, far higher, from everywhere), checked before bcrypt so a
    # guesser learns nothing; other IPs can't lock the real user out.
    caller = caller_key(request, None)
    # ``username`` may also be the account's email. The lock is keyed on the
    # resolved account, so alternating username and email gains nothing.
    found = get_user_by_login(req.username)
    lock_key = found["username"].lower() if found else req.username
    wait = login_locked(lock_key, caller)
    if wait is not None:
        raise too_many(wait)
    if found and found["is_active"] and found.get("password_hash") != "!":
        user = authenticate_user(found["username"], req.password)
    else:
        _verify(req.password, _DUMMY_HASH)  # timing parity, result ignored
        user = None
    if not user:
        record_login_failure(lock_key, caller)
        raise HTTPException(status_code=401, detail="Invalid username or password")
    if user.get("account_status", "active") == "pending":
        # only revealed once the password was right
        raise ApiError(
            403,
            "account_pending",
            "Confirm your email to finish creating your account.",
            email_hint=email_hint(user.get("pending_email")),
        )
    notify_new_device(user, req.client, req.device_name, background)
    return issue_session(user, req.client, req.device_name)


def confirm_password(user: dict, password: str, request: Request) -> bool:
    """Whether ``password`` is the signed-in user's. Wrong guesses count with
    failed logins (429 past the limit), so a borrowed session is no way around
    the login lock."""
    lock_key, caller = user["username"].lower(), caller_key(request, None)
    wait = login_locked(lock_key, caller)
    if wait is not None:
        raise too_many(wait)
    if authenticate_user(user["username"], password):
        return True
    record_login_failure(lock_key, caller)
    return False


def reauthenticate(
    user: dict, password: str | None, request: Request, fresh: bool
) -> None:
    """Before a sensitive change: the account's password, or for an account
    without one a sign-in from the last few minutes. Raises 403 otherwise."""
    if user_payload(user)["has_password"]:
        if not password:
            raise ApiError(
                403, "reauth_required", "Enter your password to make this change."
            )
        if not confirm_password(user, password, request):
            raise ApiError(403, "password_incorrect", "That password is incorrect.")
    elif not fresh:
        raise ApiError(
            403,
            "fresh_login_required",
            "Sign out and sign in again, then make this change.",
        )


@router.post("/auth/change-password", dependencies=[Depends(rate_limit("account"))])
def change_password_endpoint(
    req: ChangePasswordRequest,
    request: Request,
    current_user: dict = Depends(get_current_user),
    fresh: bool = Depends(fresh_login),
):
    if current_user.get("password_hash") == "!":  # setting the first one
        reauthenticate(current_user, None, request, fresh)
    elif not confirm_password(current_user, req.current_password, request):
        raise HTTPException(status_code=400, detail="Current password is incorrect")
    problem = password_problem(
        req.new_password,
        username=current_user["username"],
        email=current_user.get("email"),
    )
    if problem:
        raise ApiError(400, problem, PASSWORD_DETAIL[problem])
    change_password(current_user["username"], req.new_password)
    # Signs every other session out; the token below keeps this one alive.
    bump_token_version(current_user["id"])
    revoke_all(current_user["id"])
    user = get_user_by_id(current_user["id"])
    return session_tokens(user, req.client, req.device_name)


@router.get("/auth/me")
def me(current_user: dict = Depends(get_current_user)):
    return user_payload(current_user)


# local@domain.tld — deliberately simple; the mail server has the final word
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s.]+(\.[^@\s.]+)+$")


class EmailUpdate(BaseModel):
    email: str = Field("", max_length=254)
    password: str | None = Field(None, max_length=MAX_PASSWORD_INPUT)


def _queue_verification(user: dict, email: str, background: BackgroundTasks) -> bool:
    """Queue a verify link for a newly set email; False when no account-email
    sender is available yet."""
    from ...services.account_email import email_delivery_available, send_account_email
    from .signup import address_allowed

    if not email_delivery_available():
        return False
    if not address_allowed(email, "verify"):
        return True  # silent per-address limit: answers as if sent
    token = issue_token(user["id"], "verify_email", email)
    background.add_task(
        send_account_email,
        "verify",
        email,
        link=public_url(f"/verify?token={token}"),
        locale=user.get("locale"),
        username=user["username"],
    )
    return True


def notify_old_email(user: dict, old_email: str, background: BackgroundTasks) -> None:
    """Tell a confirmed address that it was replaced or removed, with a link
    that puts it back. Not counted against the per-address limit: every one
    follows a change its owner may need to know about."""
    from ...services.account_email import email_delivery_available, send_account_email

    if not email_delivery_available():
        return
    token = email_undo_db.issue(user["id"], old_email)
    background.add_task(
        send_account_email,
        "email_changed",
        old_email,
        link=public_url(f"/reset-password?token={token}"),
        locale=user.get("locale"),
        username=user["username"],
    )


def notify_new_device(
    user: dict, client: str, device_name: str | None, background: BackgroundTasks
) -> None:
    """Tell a confirmed address that the app signed in on a phone it wasn't
    used on before. Call it before the session is issued. The email never
    quotes the device's name, which the caller chose."""
    from ...services.account_email import email_delivery_available, send_account_email

    if (
        not is_mobile(client)
        or not (user.get("email") and user.get("email_verified"))
        or not user.get("last_login_at")  # the account's first sign-in
        or not email_delivery_available()
        or device_seen(user["id"], client, device_name)
    ):
        return
    background.add_task(
        send_account_email,
        "new_device",
        user["email"],
        link=public_url("/forgot-password"),
        locale=user.get("locale"),
        username=user["username"],
    )


@router.put("/auth/email", dependencies=[Depends(rate_limit("light_ai"))])
def update_email(
    req: EmailUpdate,
    request: Request,
    background: BackgroundTasks,
    current_user: dict = Depends(get_current_user),
    fresh: bool = Depends(fresh_login),
):
    """Set or clear (empty string) the account's email, used for fare alerts
    and to recover the account. A new address is only asked for here: it
    becomes the account's when its link is used. Replacing or removing a
    confirmed address needs the password (or, without one, a fresh sign-in)."""
    uid = current_user["id"]
    email = req.email.strip().lower() or None
    if email and not _EMAIL_RE.match(email):
        raise HTTPException(
            status_code=422, detail="That doesn't look like an email address."
        )
    current = (current_user.get("email") or "").lower() or None
    confirmed = bool(current and current_user.get("email_verified"))
    has_password = user_payload(current_user)["has_password"]
    authed = False
    if email != current and (confirmed or req.password):
        reauthenticate(current_user, req.password, request, fresh)
        authed = True
    elif not has_password:
        authed = fresh
    if email and email_owned_by_other(email, uid):
        raise HTTPException(
            status_code=409, detail="Another account already uses that email."
        )
    sent = False
    if email is None:
        set_email(current_user["username"], None)
        # nowhere to send fare or price alerts any more
        from ...db import fare_watch_db, price_watch_db

        fare_watch_db.disable_email_for_user(uid)
        price_watch_db.disable_email_for_user(uid)
        if confirmed:
            notify_old_email(current_user, current, background)
    elif email == current:
        drop_pending_email(uid)
    else:
        asked = (current_user.get("pending_email") or "").lower() == email
        # asking again for the same address doesn't weaken an earlier proof
        authed = authed or bool(asked and current_user.get("pending_email_authed"))
        set_pending_email(uid, email, authed=authed)
        if not asked:
            sent = _queue_verification(current_user, email, background)
    user = user_payload(get_user_by_id(uid) or current_user)
    return {
        "email": user["email"],
        "email_verified": user["email_verified"],
        "pending_email": user["pending_email"],
        "verification_sent": sent,
    }
