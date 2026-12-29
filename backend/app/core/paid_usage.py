"""What a caller's requests cost, on top of the request counts in ``ai_quota``.

Two amounts per UTC day, both in ``ai_usage_daily`` and both also added up for
the whole site (``user_key = 'site'``):

* ``ai_units``: every model call, weighted roughly by price (a generated token
  costs about six times one read; a grounded web search about 30,000). Once a
  caller passes their allowance, new AI requests answer ``ai_daily_quota``.
  When the site has used half its daily budget, allowances shrink, so the
  heaviest callers stop first and everybody else can go on.
* ``paid_searches``: SerpAPI calls made for a request. Fare and price watches
  have a budget of their own. Photos and booking links may use half of it; the
  rest is kept for fares.

``ai_quota.daily_quota`` notes who is calling; work without a caller (watches,
start-up checks) only counts for the site.
"""

import asyncio
import contextvars
import hashlib
import hmac
import logging
import sqlite3
from datetime import UTC, datetime

from ..db.database import get_connection
from .config import settings

logger = logging.getLogger(__name__)

AI_UNITS = "ai_units"
PAID_SEARCHES = "paid_searches"
SITE = "site"
KEPT = "kept:"  # usage of a deleted account, under a hash of who it was

_OUTPUT_WEIGHT = 6
_GROUNDED_SEARCH_UNITS = 30_000
_SHRINK_FROM = 0.5  # of the site's budget
_SMALLEST_SHARE = 0.1

# (user_key, unlimited) of the request being served; tasks inherit it
_caller: contextvars.ContextVar[tuple[str, bool] | None] = contextvars.ContextVar(
    "paid_usage_caller", default=None
)


def _day() -> str:
    return datetime.now(UTC).date().isoformat()


def set_caller(key: str, unlimited: bool) -> None:
    _caller.set((key, unlimited))


def used(key: str, bucket: str, day: str | None = None) -> int:
    with get_connection() as conn:
        row = conn.execute(
            "SELECT used FROM ai_usage_daily WHERE day = ? AND user_key = ?"
            " AND bucket = ?",
            (day or _day(), key, bucket),
        ).fetchone()
    return row["used"] if row else 0


def _add(conn: sqlite3.Connection, day: str, key: str, bucket: str, n: int) -> None:
    conn.execute(
        "INSERT INTO ai_usage_daily (day, user_key, bucket, used) VALUES (?,?,?,?)"
        " ON CONFLICT (day, user_key, bucket) DO UPDATE SET used = used + excluded.used",
        (day, key, bucket, n),
    )


# ── AI ────────────────────────────────────────────────────────────────────────


def ai_units(record: dict) -> int:
    """The weight of one model call (an ``llm`` usage record)."""
    fresh = record.get("input_tokens", 0) - record.get("cached_tokens", 0)
    made = record.get("output_tokens", 0) + record.get("thinking_tokens", 0)
    return (
        max(0, fresh)
        + _OUTPUT_WEIGHT * made
        + _GROUNDED_SEARCH_UNITS * (record.get("search_queries") or 0)
    )


def _store_ai(day: str, key: str | None, units: int) -> None:
    try:
        with get_connection() as conn:
            _add(conn, day, SITE, AI_UNITS, units)
            if key:
                _add(conn, day, key, AI_UNITS, units)
    except sqlite3.Error as exc:  # counting never breaks an answer
        logger.warning("could not count AI usage (%s)", type(exc).__name__)


def record_ai(record: dict) -> None:
    """Count one model call for the caller and the site."""
    units = ai_units(record)
    if units <= 0 or not settings.ai_daily_quota_enabled:
        return
    who = _caller.get()
    args = (_day(), who[0] if who else None, units)
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        _store_ai(*args)
    else:  # SQLite off the event loop
        loop.run_in_executor(None, _store_ai, *args)


def ai_allowance(day: str) -> int:
    """Units one caller may use today (0 = no limit)."""
    limit, budget = settings.ai_daily_units_user, settings.ai_daily_units_site
    if limit <= 0 or budget <= 0:
        return max(0, limit)
    spent = used(SITE, AI_UNITS, day) / budget
    share = 1 - (spent - _SHRINK_FROM) / (1 - _SHRINK_FROM)
    return max(1, int(limit * min(1.0, max(_SMALLEST_SHARE, share))))


def over_ai_allowance(key: str, day: str) -> bool:
    limit = ai_allowance(day)
    return limit > 0 and used(key, AI_UNITS, day) >= limit


# ── Paid searches ─────────────────────────────────────────────────────────────


def _take(key: str, unlimited: bool, n: int, extra: bool) -> bool:
    day = _day()
    limits = [(SITE, settings.serpapi_daily_call_budget)]
    if not unlimited:
        limits.append((key, settings.serpapi_user_daily_calls))
    with get_connection() as conn:
        conn.execute("BEGIN IMMEDIATE")
        for who, limit in limits:
            if limit <= 0:
                continue
            row = conn.execute(
                "SELECT used FROM ai_usage_daily WHERE day = ? AND user_key = ?"
                " AND bucket = ?",
                (day, who, PAID_SEARCHES),
            ).fetchone()
            top = limit // 2 if extra else limit
            if (row["used"] if row else 0) + n > top:
                return False
        for who in {SITE, key}:
            _add(conn, day, who, PAID_SEARCHES, n)
    return True


async def take_searches(n: int = 1, *, extra: bool = False) -> bool:
    """Reserve ``n`` paid searches for the caller, all or none. ``extra``:
    a photo or a link, which may only use the first half of the budget."""
    who = _caller.get()
    if who is None or not settings.ai_daily_quota_enabled:
        return True
    try:
        return await asyncio.to_thread(_take, *who, n, extra)
    except sqlite3.Error as exc:
        logger.warning("could not reserve a paid search (%s)", type(exc).__name__)
        return False


# ── Deleted accounts ──────────────────────────────────────────────────────────


def _kept_key(identity: str) -> str:
    mac = hmac.new(
        settings.jwt_secret_key.encode(), f"usage:{identity}".encode(), hashlib.sha256
    )
    return KEPT + mac.hexdigest()


def identity_of(provider: str, subject: str) -> str:
    return f"{provider}:{subject}"


def _copy(conn: sqlite3.Connection, source: str, target: str) -> None:
    conn.execute(
        "INSERT INTO ai_usage_daily (day, user_key, bucket, used)"
        " SELECT day, ?, bucket, used FROM ai_usage_daily"
        " WHERE day = ? AND user_key = ?"
        " ON CONFLICT (day, user_key, bucket)"
        " DO UPDATE SET used = MAX(used, excluded.used)",
        (target, _day(), source),
    )


def keep_for_identities(conn: sqlite3.Connection, user_id: str) -> None:
    """Before an account is deleted: keep today's usage under a keyed hash of
    its sign-in identities and email, so signing up again doesn't reset it.
    The rows go with the next day's clean-up."""
    who = [
        identity_of(r["provider"], r["subject"])
        for r in conn.execute(
            "SELECT provider, subject FROM user_identities WHERE user_id = ?",
            (user_id,),
        )
    ]
    row = conn.execute("SELECT email FROM users WHERE id = ?", (user_id,)).fetchone()
    if row and row["email"]:
        who.append(identity_of("email", row["email"].lower()))
    for identity in who:
        _copy(conn, f"user:{user_id}", _kept_key(identity))


def restore_for_identity(conn: sqlite3.Connection, user_id: str, identity: str) -> None:
    """A sign-in identity or email was confirmed for ``user_id``: usage kept
    for it today counts for this account."""
    _copy(conn, _kept_key(identity), f"user:{user_id}")
