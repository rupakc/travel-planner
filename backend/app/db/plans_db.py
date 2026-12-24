"""SQLite persistence for saved travel plans."""

import json
from datetime import date

from ..core.json_guard import load_json_object
from ..core.places import MAX_PLACE_LENGTH
from .database import get_connection
from .trip_children import delete_trip_children


def create_plans_table() -> None:
    with get_connection() as conn:
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS plans (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                username    TEXT    NOT NULL,
                name        TEXT    NOT NULL,
                search_data TEXT    NOT NULL,
                selections  TEXT    NOT NULL DEFAULT '{}',
                created_at  TEXT    DEFAULT (datetime('now')),
                updated_at  TEXT    DEFAULT (datetime('now'))
            );
            CREATE INDEX IF NOT EXISTS idx_plans_username ON plans (username);
        """)
        # Migration: share_token for public read-only links (NULL = not shared)
        cols = {
            row["name"] for row in conn.execute("PRAGMA table_info(plans)").fetchall()
        }
        if "share_token" not in cols:
            conn.execute("ALTER TABLE plans ADD COLUMN share_token TEXT")
        conn.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_plans_share_token "
            "ON plans (share_token) WHERE share_token IS NOT NULL"
        )


# What one person's saved plans may take on disk
MAX_PLANS = 300
MAX_PLAN_CHARS = 1_000_000  # one plan's search and selections, as JSON
MAX_TOTAL_CHARS = 60_000_000  # all plans of one person


class PlanLimitError(Exception):
    """``code``: ``plan_too_large``, ``plan_limit`` or ``plan_storage_full``."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


_SIZE = "length(search_data) + length(selections)"


def _check_new(conn, username: str, size: int) -> None:
    if size > MAX_PLAN_CHARS:
        raise PlanLimitError("plan_too_large")
    n, total = conn.execute(
        f"SELECT COUNT(*), COALESCE(SUM({_SIZE}), 0) FROM plans WHERE username = ?",  # nosec B608
        (username,),
    ).fetchone()
    if n >= MAX_PLANS:
        raise PlanLimitError("plan_limit")
    if total + size > MAX_TOTAL_CHARS:
        raise PlanLimitError("plan_storage_full")


def _check_update(conn, plan_id: int, selections: str) -> None:
    """A plan may always shrink, also one saved before there were limits."""
    row = conn.execute(
        "SELECT username, length(search_data) AS search,"
        " length(selections) AS selections FROM plans WHERE id = ?",
        (plan_id,),
    ).fetchone()
    if row is None or len(selections) <= row["selections"]:
        return
    if row["search"] + len(selections) > MAX_PLAN_CHARS:
        raise PlanLimitError("plan_too_large")
    total = conn.execute(
        f"SELECT SUM({_SIZE}) FROM plans WHERE username = ?",  # nosec B608
        (row["username"],),
    ).fetchone()[0]
    if total + len(selections) - row["selections"] > MAX_TOTAL_CHARS:
        raise PlanLimitError("plan_storage_full")


_PLACE_FIELDS = ("origin", "destination", "nationality")
_MAX_STOPS = 20


def _bounded_places(search: dict) -> dict:
    """``search_data`` with its place names cut to the length a search accepts:
    trip prep, reminders and pushes look them up on every pass."""
    out = dict(search)
    for key in _PLACE_FIELDS:
        if isinstance(out.get(key), str):
            out[key] = out[key][:MAX_PLACE_LENGTH]
    if isinstance(out.get("destinations"), list):
        out["destinations"] = [
            d[:MAX_PLACE_LENGTH] if isinstance(d, str) else d
            for d in out["destinations"][:_MAX_STOPS]
        ]
    return out


def _row_to_dict(row) -> dict:
    d = dict(row)
    what = f"plan {d['id']}"
    d["search_data"] = _bounded_places(load_json_object(d["search_data"], what=what))
    d["selections"] = load_json_object(d["selections"], what=what)
    return d


def _iso_day(value) -> str | None:
    """A ``YYYY-MM-DD`` string that is a real calendar day, else None."""
    if not isinstance(value, str) or len(value) != 10:
        return None
    try:
        return date.fromisoformat(value).isoformat()
    except ValueError:
        return None


def save_plan(username: str, name: str, search_data: dict, selections: dict) -> dict:
    """Insert a plan; its trip dates come from ``search_data`` (Phase 2).
    Raises PlanLimitError."""
    sd = search_data if isinstance(search_data, dict) else {}
    start = _iso_day(sd.get("departure_date"))
    end = _iso_day(sd.get("return_date"))
    search_json, selections_json = json.dumps(search_data), json.dumps(selections)
    with get_connection() as conn:
        conn.execute("BEGIN IMMEDIATE")
        _check_new(conn, username, len(search_json) + len(selections_json))
        cur = conn.execute(
            "INSERT INTO plans (username, name, search_data, selections,"
            " start_date, end_date) VALUES (?,?,?,?,?,?)",
            (
                username,
                name,
                search_json,
                selections_json,
                start,
                end,
            ),
        )
        plan_id = cur.lastrowid
    return get_plan(plan_id)


def get_plan(plan_id: int) -> dict | None:
    with get_connection() as conn:
        row = conn.execute("SELECT * FROM plans WHERE id = ?", (plan_id,)).fetchone()
    return _row_to_dict(row) if row else None


def get_user_plans(username: str) -> list[dict]:
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT * FROM plans WHERE username = ? ORDER BY updated_at DESC",
            (username,),
        ).fetchall()
    return [_row_to_dict(r) for r in rows]


def update_plan(
    plan_id: int, username: str, name: str | None, selections: dict | None
) -> dict | None:
    sets, vals = ["updated_at = datetime('now')"], []
    if name is not None:
        sets.append("name = ?")
        vals.append(name)
        # a renamed plan is a renamed trip
        sets.append("title = NULL")
    if selections is not None:
        sets.append("selections = ?")
        vals.append(json.dumps(selections))
    vals += [plan_id, username]
    with get_connection() as conn:
        if selections is not None:
            conn.execute("BEGIN IMMEDIATE")
            _check_update(conn, plan_id, json.dumps(selections))
        sql = f"UPDATE plans SET {', '.join(sets)} WHERE id = ? AND username = ?"  # nosec B608
        conn.execute(sql, vals)
    return get_plan(plan_id)


def update_plan_by_id(
    plan_id: int, name: str | None, selections: dict | None
) -> dict | None:
    """Update a plan by id only (no owner filter). The caller must already have
    checked edit permission — used when a collaborator, not the owner, edits."""
    sets, vals = ["updated_at = datetime('now')"], []
    if name is not None:
        sets.append("name = ?")
        vals.append(name)
        sets.append("title = NULL")
    if selections is not None:
        sets.append("selections = ?")
        vals.append(json.dumps(selections))
    vals.append(plan_id)
    with get_connection() as conn:
        if selections is not None:
            conn.execute("BEGIN IMMEDIATE")
            _check_update(conn, plan_id, json.dumps(selections))
        sql = f"UPDATE plans SET {', '.join(sets)} WHERE id = ?"  # nosec B608
        conn.execute(sql, vals)
    return get_plan(plan_id)


def set_share_token(plan_id: int, username: str, token: str | None) -> dict | None:
    """Set (or clear with None) the public share token for a user's plan."""
    with get_connection() as conn:
        conn.execute(
            "UPDATE plans SET share_token = ? WHERE id = ? AND username = ?",
            (token, plan_id, username),
        )
    return get_plan(plan_id)


def get_plan_by_share_token(token: str) -> dict | None:
    if not token:
        return None
    with get_connection() as conn:
        row = conn.execute(
            "SELECT * FROM plans WHERE share_token = ?", (token,)
        ).fetchone()
    return _row_to_dict(row) if row else None


def delete_plan(plan_id: int, username: str) -> None:
    """Delete a user's plan and, in the same transaction, its trip rows."""
    with get_connection() as conn:
        cur = conn.execute(
            "DELETE FROM plans WHERE id = ? AND username = ?", (plan_id, username)
        )
        if cur.rowcount:
            delete_trip_children(conn, plan_id)
            conn.execute("DELETE FROM shares WHERE plan_id = ?", (plan_id,))
            conn.execute("DELETE FROM plan_collaborators WHERE plan_id = ?", (plan_id,))
            conn.execute("DELETE FROM plan_invites WHERE plan_id = ?", (plan_id,))
