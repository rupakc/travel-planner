"""Notifications for shared-plan collaboration.

- An **invite** is worth a push: it goes through ``notify_center`` (in-app row
  always written, push subject to the user's quiet hours and daily cap).
- A **change** is in-app only and coalesced to at most one per plan per hour
  per person, and is skipped for anyone currently watching the plan live (the
  SSE stream already shows them the edit) and for the editor themselves — so an
  active group editing session never buries phones in pings.

Text is concise server English; clients render the in-app list as-is. (The
push path localizes its own envelope via ``notify_center.user_locale``.)
"""

import logging
from datetime import UTC, datetime, timedelta

from ..db import notifications_db
from ..db.users_db import get_user_by_username
from . import notify_center, plan_live

logger = logging.getLogger(__name__)

CHANGE_COALESCE_MINUTES = 60


def _active_uid(username: str) -> str | None:
    user = get_user_by_username(username)
    return user["id"] if user and user.get("is_active") else None


def notify_invite(
    invitee_username: str, inviter: str, plan_id: int, plan_name: str, role: str
) -> None:
    uid = _active_uid(invitee_username)
    if not uid:
        return
    verb = "edit" if role == "editor" else "view"
    now = datetime.now(UTC)
    try:
        notify_center.enqueue_category(
            uid,
            plan_id,
            "plan_invite",
            "collab",
            f"collab_invite:{plan_id}:{invitee_username}",
            "Trip plan invitation",
            f"{inviter} invited you to {verb} \u201c{plan_name}\u201d",
            {"link": "/trips"},
            now,
        )
    except Exception:  # noqa: BLE001 — a notification never blocks the invite
        logger.warning("collab invite notification failed", exc_info=True)


def notify_change(
    plan_id: int, plan_name: str, editor: str, recipients: set[str], changed: list[str]
) -> None:
    now = datetime.now(UTC)
    present = plan_live.present_usernames(plan_id)
    since = now - timedelta(minutes=CHANGE_COALESCE_MINUTES)
    for username in recipients:
        if username == editor or username in present:
            continue
        uid = _active_uid(username)
        if not uid:
            continue
        try:
            if notifications_db.exists_recent_for_plan(
                uid, "plan_changed", plan_id, since=since
            ):
                continue
            notifications_db.add_notification(
                uid,
                "plan_changed",
                f"\u201c{plan_name}\u201d was updated",
                f"{editor} edited the trip plan",
                {"link": "/trips", "plan_id": plan_id},
                now=now,
            )
        except Exception:  # noqa: BLE001
            logger.warning("collab change notification failed", exc_info=True)
