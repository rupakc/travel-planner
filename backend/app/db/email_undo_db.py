"""Undo links for a changed account email.

When a confirmed address is replaced or removed, the old address gets a link
that puts it back. Only the SHA-256 hex of a token is stored. Links work for
``TTL_DAYS`` and once; using one also drops the links issued after it, so
undoing the first of several changes undoes them all.
"""

import secrets
from datetime import UTC, datetime, timedelta

from .account_tokens_db import TokenError, _check, _hash, _iso
from .database import get_connection

TTL_DAYS = 7


def issue(user_id: str, old_email: str, *, now: datetime | None = None) -> str:
    """A new undo token for ``old_email``; returns the plaintext."""
    now = now or datetime.now(UTC)
    token = secrets.token_urlsafe(32)
    with get_connection() as conn:
        conn.execute(
            """INSERT INTO email_undo_tokens
               (user_id, token_hash, email, created_at, expires_at)
               VALUES (?, ?, ?, ?, ?)""",
            (user_id, _hash(token), old_email.strip().lower(), _iso(now),
             _iso(now + timedelta(days=TTL_DAYS))),
        )  # fmt: skip
    return token


def peek(token: str, now: datetime) -> dict | TokenError:
    with get_connection() as conn:
        row = conn.execute(
            "SELECT * FROM email_undo_tokens WHERE token_hash = ?",
            (_hash(token or ""),),
        ).fetchone()
    return _check(row, now) or {
        "id": row["id"],
        "user_id": row["user_id"],
        "email": row["email"],
    }


def redeem(token: str, now: datetime) -> dict | TokenError:
    """Use a token up; exactly one concurrent redeem wins."""
    found = peek(token, now)
    if isinstance(found, TokenError):
        return found
    with get_connection() as conn:
        cur = conn.execute(
            "UPDATE email_undo_tokens SET used_at = ? WHERE id = ? AND used_at IS NULL",
            (_iso(now), found["id"]),
        )
        if cur.rowcount != 1:
            return TokenError("used")
        conn.execute(
            "DELETE FROM email_undo_tokens WHERE user_id = ? AND id > ?",
            (found["user_id"], found["id"]),
        )
    return found
