"""Group voting on the items of a shared plan (Future_Improvements #21).

Anyone with access to a plan (owner, editor or viewer) may up- or down-vote an
item — an activity, hotel, place, event, … — so a group can reach consensus
without a vote changing the plan's ``selections``. One row per
(plan, person, item); a vote of 0 clears it. Votes are a separate consensus
signal, never merged into the plan, its ranking, package or itinerary.
"""

from .database import get_connection

# Item kinds that may be voted on (mirrors the plan's selection sections).
KINDS = (
    "activity",
    "hotel",
    "place",
    "event",
    "walking_tour",
    "shopping",
    "restaurant",
)
MAX_KEY = 300  # a single item key (a name-based fingerprint)


def create_plan_votes_table() -> None:
    with get_connection() as conn:
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS plan_votes (
                plan_id    INTEGER NOT NULL,
                username   TEXT    NOT NULL,
                item_kind  TEXT    NOT NULL,
                item_key   TEXT    NOT NULL,
                vote       INTEGER NOT NULL,
                label      TEXT    NOT NULL DEFAULT '',
                created_at TEXT    DEFAULT (datetime('now')),
                updated_at TEXT    DEFAULT (datetime('now')),
                PRIMARY KEY (plan_id, username, item_kind, item_key)
            );
            CREATE INDEX IF NOT EXISTS idx_plan_votes_plan
                ON plan_votes (plan_id);
        """)


def set_vote(
    plan_id: int,
    username: str,
    item_kind: str,
    item_key: str,
    vote: int,
    label: str = "",
) -> None:
    """Record one person's vote on one item. ``vote`` is clamped to -1/0/+1;
    0 clears the vote. ``label`` is a short human name kept only so the UI can
    show what was voted on without re-deriving it."""
    vote = 1 if vote > 0 else (-1 if vote < 0 else 0)
    item_key = (item_key or "")[:MAX_KEY]
    label = (label or "")[:MAX_KEY]
    with get_connection() as conn:
        if vote == 0:
            conn.execute(
                "DELETE FROM plan_votes WHERE plan_id = ? AND username = ?"
                " AND item_kind = ? AND item_key = ?",
                (plan_id, username, item_kind, item_key),
            )
            return
        conn.execute(
            "INSERT INTO plan_votes (plan_id, username, item_kind, item_key,"
            " vote, label) VALUES (?,?,?,?,?,?)"
            " ON CONFLICT(plan_id, username, item_kind, item_key)"
            " DO UPDATE SET vote = excluded.vote, label = excluded.label,"
            " updated_at = datetime('now')",
            (plan_id, username, item_kind, item_key, vote, label),
        )


def tally(plan_id: int) -> list[dict]:
    """Per-item vote tallies for a plan: up, down and net score, newest item
    first. Does not reveal who voted which way (only counts)."""
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT item_kind, item_key,"
            " MAX(label) AS label,"
            " SUM(CASE WHEN vote > 0 THEN 1 ELSE 0 END) AS up,"
            " SUM(CASE WHEN vote < 0 THEN 1 ELSE 0 END) AS down,"
            " SUM(vote) AS score,"
            " MAX(updated_at) AS updated_at"
            " FROM plan_votes WHERE plan_id = ?"
            " GROUP BY item_kind, item_key"
            " ORDER BY score DESC, updated_at DESC",
            (plan_id,),
        ).fetchall()
    return [
        {
            "item_kind": r["item_kind"],
            "item_key": r["item_key"],
            "label": r["label"] or "",
            "up": int(r["up"]),
            "down": int(r["down"]),
            "score": int(r["score"]),
        }
        for r in rows
    ]


def my_votes(plan_id: int, username: str) -> dict[str, int]:
    """This person's own votes, keyed ``"{item_kind}:{item_key}"``."""
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT item_kind, item_key, vote FROM plan_votes"
            " WHERE plan_id = ? AND username = ?",
            (plan_id, username),
        ).fetchall()
    return {f"{r['item_kind']}:{r['item_key']}": int(r["vote"]) for r in rows}


def remove_all_for_plan(plan_id: int) -> None:
    with get_connection() as conn:
        conn.execute("DELETE FROM plan_votes WHERE plan_id = ?", (plan_id,))
