"""Invitations to co-edit a saved plan, until the invited person answers.

Nobody becomes a collaborator (``plan_collaborators``) without accepting. The
row keeps the name exactly as the owner typed it; ``invitee`` is the account it
belongs to, or NULL when it can't be invited (no such account, blocked), so the
owner's view is the same either way. A declined invitation stays as a row: the
owner still sees it as waiting, and sending it again doesn't bring it back.
"""

from .database import get_connection

# Newest invitations a person is shown at once
MAX_LISTED = 50


def create_plan_invites_table() -> None:
    with get_connection() as conn:
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS plan_invites (
                plan_id    INTEGER NOT NULL,
                username   TEXT    NOT NULL,
                invitee    TEXT,
                invited_by TEXT    NOT NULL,
                declined   INTEGER NOT NULL DEFAULT 0,
                created_at TEXT    DEFAULT (datetime('now')),
                PRIMARY KEY (plan_id, username)
            );
            CREATE INDEX IF NOT EXISTS idx_plan_invites_invitee
                ON plan_invites (invitee);
        """)
        cols = {r["name"] for r in conn.execute("PRAGMA table_info(plan_invites)")}
        if "role" not in cols:
            conn.execute(
                "ALTER TABLE plan_invites ADD COLUMN role TEXT NOT NULL"
                " DEFAULT 'editor'"
            )


def _entry(row) -> dict:
    """The invitation as the owner sees it, shaped like a collaborator."""
    return {
        "username": row["username"],
        "role": row["role"],
        "invited_by": row["invited_by"],
        "created_at": row["created_at"],
        "status": "pending",
    }


def add_invite(
    plan_id: int,
    username: str,
    invitee: str | None,
    invited_by: str,
    role: str = "editor",
) -> dict:
    """Record an invitation; for one already sent only the role changes."""
    with get_connection() as conn:
        conn.execute(
            "INSERT INTO plan_invites (plan_id, username, invitee, invited_by,"
            " role) VALUES (?,?,?,?,?)"
            " ON CONFLICT(plan_id, username) DO UPDATE SET role = excluded.role",
            (plan_id, username, invitee, invited_by, role),
        )
        row = conn.execute(
            "SELECT * FROM plan_invites WHERE plan_id = ? AND username = ?",
            (plan_id, username),
        ).fetchone()
    return _entry(row)


def list_for_plan(plan_id: int) -> list[dict]:
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT * FROM plan_invites WHERE plan_id = ? ORDER BY created_at",
            (plan_id,),
        ).fetchall()
    return [_entry(r) for r in rows]


def list_for_user(username: str) -> list[dict]:
    """Invitations waiting for this person's answer, newest first."""
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT i.plan_id, p.name AS plan_name, i.invited_by, i.role,"
            " i.created_at"
            " FROM plan_invites i JOIN plans p ON p.id = i.plan_id"
            " AND p.username = i.invited_by"
            " WHERE i.invitee = ? AND i.declined = 0"
            # blocked since: the invitation is no longer shown
            " AND NOT EXISTS (SELECT 1 FROM social_blocks b"
            " JOIN users me ON me.id = b.blocker_id"
            " JOIN users them ON them.id = b.blocked_id"
            " WHERE me.username = i.invitee AND them.username = i.invited_by)"
            " ORDER BY i.created_at DESC, i.rowid DESC LIMIT ?",
            (username, MAX_LISTED),
        ).fetchall()
    return [dict(r) for r in rows]


def accept(plan_id: int, username: str) -> bool:
    """Turn a waiting invitation into a collaborator, in one transaction."""
    with get_connection() as conn:
        row = conn.execute(
            "SELECT invited_by, role FROM plan_invites WHERE plan_id = ?"
            " AND invitee = ? AND declined = 0",
            (plan_id, username),
        ).fetchone()
        if row is None:
            return False
        conn.execute(
            "INSERT OR IGNORE INTO plan_collaborators"
            " (plan_id, username, role, invited_by) VALUES (?,?,?,?)",
            (plan_id, username, row["role"], row["invited_by"]),
        )
        conn.execute(
            "DELETE FROM plan_invites WHERE plan_id = ? AND invitee = ?",
            (plan_id, username),
        )
    return True


def decline(plan_id: int, username: str) -> bool:
    with get_connection() as conn:
        cur = conn.execute(
            "UPDATE plan_invites SET declined = 1 WHERE plan_id = ?"
            " AND invitee = ? AND declined = 0",
            (plan_id, username),
        )
    return bool(cur.rowcount)


def set_role(plan_id: int, username: str, role: str) -> dict | None:
    """Change what a waiting invitation gives; None when there is none."""
    with get_connection() as conn:
        conn.execute(
            "UPDATE plan_invites SET role = ? WHERE plan_id = ? AND username = ?",
            (role, plan_id, username),
        )
        row = conn.execute(
            "SELECT * FROM plan_invites WHERE plan_id = ? AND username = ?",
            (plan_id, username),
        ).fetchone()
    return _entry(row) if row else None


def withdraw(plan_id: int, username: str) -> bool:
    """The owner takes an invitation back (by the name they typed)."""
    with get_connection() as conn:
        cur = conn.execute(
            "DELETE FROM plan_invites WHERE plan_id = ? AND username = ?",
            (plan_id, username),
        )
    return bool(cur.rowcount)
