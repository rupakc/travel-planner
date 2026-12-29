"""SQLite persistence for saved travel plans."""

import json
from datetime import UTC, date, datetime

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
        # Collaborative-editing migration (additive): a monotonic version for
        # optimistic concurrency, who/when last edited, and per-section
        # attribution (JSON {section: {by, at, version}}). Existing rows get
        # version 1 and no attribution — an older client that never sends
        # base_version keeps working (last-write-wins as before).
        for col, decl in (
            ("version", "INTEGER NOT NULL DEFAULT 1"),
            ("last_edited_by", "TEXT"),
            ("last_edited_at", "TEXT"),
            ("section_meta", "TEXT NOT NULL DEFAULT '{}'"),
        ):
            if col not in cols:
                conn.execute(f"ALTER TABLE plans ADD COLUMN {col} {decl}")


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
    # Collaborative-editing fields (additive; older DB rows default sanely).
    d["version"] = int(d.get("version") or 1)
    d["section_meta"] = load_json_object(d.get("section_meta") or "{}", what=what)
    return d


def _now_iso() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _diff_sections(old: dict, new: dict) -> list[str]:
    """Top-level selection keys whose value changed between two blobs."""
    return sorted(k for k in set(old) | set(new) if old.get(k) != new.get(k))


def _merge_sections(current: dict, patch: dict) -> tuple[dict, list[str]]:
    """Shallow top-level merge: each key in ``patch`` replaces that whole
    section; a ``None`` value clears it. Returns (merged, changed keys)."""
    out = dict(current)
    changed: list[str] = []
    for key, val in patch.items():
        if val is None:
            if key in out:
                del out[key]
                changed.append(key)
        elif out.get(key) != val:
            out[key] = val
            changed.append(key)
    return out, changed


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


def write_plan(
    plan_id: int,
    editor: str,
    *,
    name: str | None = None,
    selections: dict | None = None,
    sections: dict | None = None,
    base_version: int | None = None,
    owner_username: str | None = None,
    now: str | None = None,
) -> dict:
    """The single write engine for a saved plan, in one ``BEGIN IMMEDIATE``
    transaction. The caller must already have checked edit permission.

    Give at most one of ``selections`` (whole-blob replace, the legacy shape)
    or ``sections`` (a shallow top-level merge, so two people editing different
    sections never collide); ``name`` may accompany either or stand alone.

    ``base_version`` turns on optimistic concurrency: when it is given and no
    longer equals the plan's current ``version``, nothing is written and the
    result is ``{"status": "conflict", "plan": <current>}`` so the client can
    rebase its change onto the latest and retry. ``owner_username`` keeps the
    legacy owner-only guard for :func:`update_plan`.

    Every write bumps ``version`` and records ``last_edited_by/at`` plus
    per-section attribution. Returns ``{"status", "plan", "changed"}`` with
    status one of ``ok`` | ``conflict`` | ``missing`` | ``forbidden``.
    Raises :class:`PlanLimitError` when the plan would grow past its cap.
    """
    now = now or _now_iso()
    with get_connection() as conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute("SELECT * FROM plans WHERE id = ?", (plan_id,)).fetchone()
        if row is None:
            return {"status": "missing", "plan": None, "changed": []}
        if owner_username is not None and row["username"] != owner_username:
            return {"status": "forbidden", "plan": _row_to_dict(row), "changed": []}
        keys = row.keys()
        cur_version = int(row["version"]) if "version" in keys and row["version"] else 1
        if base_version is not None and int(base_version) != cur_version:
            return {"status": "conflict", "plan": _row_to_dict(row), "changed": []}
        cur_sel = load_json_object(row["selections"], what=f"plan {plan_id}")
        meta = load_json_object(
            (row["section_meta"] if "section_meta" in keys else None) or "{}",
            what=f"plan {plan_id}",
        )
        if selections is not None:
            new_sel: dict | None = selections
            changed = _diff_sections(cur_sel, selections)
        elif sections is not None:
            new_sel, changed = _merge_sections(cur_sel, sections)
        else:
            new_sel, changed = None, []
        if new_sel is not None:
            _check_update(conn, plan_id, json.dumps(new_sel))
        bump = bool(changed) or name is not None
        new_version = cur_version + 1 if bump else cur_version
        sets = [
            "updated_at = datetime('now')",
            "version = ?",
            "last_edited_by = ?",
            "last_edited_at = ?",
        ]
        vals: list = [new_version, editor, now]
        if new_sel is not None:
            for k in changed:
                meta[k] = {"by": editor, "at": now, "version": new_version}
            sets += ["selections = ?", "section_meta = ?"]
            vals += [json.dumps(new_sel), json.dumps(meta)]
        if name is not None:
            # a renamed plan is a renamed trip
            sets += ["name = ?", "title = NULL"]
            vals.append(name)
        vals.append(plan_id)
        sql = f"UPDATE plans SET {', '.join(sets)} WHERE id = ?"  # nosec B608
        conn.execute(sql, vals)
        updated = conn.execute(
            "SELECT * FROM plans WHERE id = ?", (plan_id,)
        ).fetchone()
    return {"status": "ok", "plan": _row_to_dict(updated), "changed": changed}


def update_plan(
    plan_id: int,
    username: str,
    name: str | None,
    selections: dict | None,
    *,
    editor: str | None = None,
) -> dict | None:
    """Owner write (legacy full-blob). Kept for existing callers; now also
    bumps version and records attribution via :func:`write_plan`."""
    res = write_plan(
        plan_id,
        editor or username,
        name=name,
        selections=selections,
        owner_username=username,
    )
    return res["plan"]


def update_plan_by_id(
    plan_id: int,
    name: str | None,
    selections: dict | None,
    *,
    editor: str | None = None,
) -> dict | None:
    """Update a plan by id only (no owner filter). The caller must already have
    checked edit permission — used when a collaborator, not the owner, edits."""
    res = write_plan(plan_id, editor or "", name=name, selections=selections)
    return res["plan"]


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
            conn.execute("DELETE FROM plan_votes WHERE plan_id = ?", (plan_id,))
