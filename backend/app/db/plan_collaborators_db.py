"""Shared-plan collaboration: people (besides the owner) who can open and edit
a saved plan. Additive over the plans table — the owner stays `plans.username`;
this table only grants extra access. Roles: 'editor' (read and write) and
'viewer' (read only).

Edits are last-write-wins (the whole `selections` blob is replaced on PUT);
there is no live merge, which is acceptable for a small group editing a trip.
"""

from .database import get_connection

MAX_COLLABORATORS = 10
ROLES = ("editor", "viewer")


def create_plan_collaborators_table() -> None:
    with get_connection() as conn:
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS plan_collaborators (
                plan_id    INTEGER NOT NULL,
                username   TEXT    NOT NULL,
                role       TEXT    NOT NULL DEFAULT 'editor',
                invited_by TEXT    NOT NULL,
                created_at TEXT    DEFAULT (datetime('now')),
                PRIMARY KEY (plan_id, username)
            );
            CREATE INDEX IF NOT EXISTS idx_plan_collab_username
                ON plan_collaborators (username);
            CREATE INDEX IF NOT EXISTS idx_plan_collab_plan
                ON plan_collaborators (plan_id);
        """)


def add_collaborator(
    plan_id: int, username: str, invited_by: str, role: str = "editor"
) -> dict:
    role = role if role in ROLES else "viewer"
    with get_connection() as conn:
        conn.execute(
            "INSERT INTO plan_collaborators (plan_id, username, role, invited_by) "
            "VALUES (?,?,?,?) ON CONFLICT(plan_id, username) DO UPDATE SET role = excluded.role",
            (plan_id, username, role, invited_by),
        )
        row = conn.execute(
            "SELECT username, role, invited_by, created_at FROM plan_collaborators "
            "WHERE plan_id = ? AND username = ?",
            (plan_id, username),
        ).fetchone()
    return dict(row)


def set_role(plan_id: int, username: str, role: str) -> dict | None:
    """Change what a collaborator may do; None when they aren't one."""
    if role not in ROLES:
        raise ValueError(role)
    with get_connection() as conn:
        conn.execute(
            "UPDATE plan_collaborators SET role = ? WHERE plan_id = ? AND username = ?",
            (role, plan_id, username),
        )
    return get_collaborator(plan_id, username)


def remove_collaborator(plan_id: int, username: str) -> bool:
    with get_connection() as conn:
        cur = conn.execute(
            "DELETE FROM plan_collaborators WHERE plan_id = ? AND username = ?",
            (plan_id, username),
        )
    return bool(cur.rowcount)


def list_collaborators(plan_id: int) -> list[dict]:
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT username, role, invited_by, created_at FROM plan_collaborators "
            "WHERE plan_id = ? ORDER BY created_at",
            (plan_id,),
        ).fetchall()
    return [dict(r) for r in rows]


def get_collaborator(plan_id: int, username: str) -> dict | None:
    with get_connection() as conn:
        row = conn.execute(
            "SELECT username, role, invited_by, created_at FROM plan_collaborators "
            "WHERE plan_id = ? AND username = ?",
            (plan_id, username),
        ).fetchone()
    return dict(row) if row else None


def count_collaborators(plan_id: int) -> int:
    with get_connection() as conn:
        row = conn.execute(
            "SELECT COUNT(*) AS n FROM plan_collaborators WHERE plan_id = ?",
            (plan_id,),
        ).fetchone()
    return int(row["n"])


def get_collaborated_plan_ids(username: str) -> list[int]:
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT plan_id FROM plan_collaborators WHERE username = ?",
            (username,),
        ).fetchall()
    return [int(r["plan_id"]) for r in rows]


def remove_all_for_plan(plan_id: int) -> None:
    """Drop every collaborator of a plan (called when the plan is deleted)."""
    with get_connection() as conn:
        conn.execute("DELETE FROM plan_collaborators WHERE plan_id = ?", (plan_id,))
