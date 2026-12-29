"""Trip access checks shared by every trips route.

A trip is a saved plan. ``owned_trip`` is the owner-only gate used by the
personal trip resources (prep, expenses, journal, check-ins, recap, snapshot,
delete) — those are per-owner data and are never shared. ``accessible_trip``
is the collaboration-aware gate: the plan's owner, or anyone the owner has
invited and who has accepted (an ``editor`` or ``viewer`` in
``plan_collaborators``), so a shared trip shows up and opens on the journey
surface just as it already does in the My Plan drawer (``/api/plans``).
"""

from ..db import plans_db
from ..db.plan_collaborators_db import get_collaborator
from .errors import ApiError


def _not_found() -> ApiError:
    return ApiError(404, "trip_not_found", "Trip not found")


def owned_trip(plan_id: int, user: dict) -> dict:
    plan = plans_db.get_plan(plan_id)
    owner = plan.get("username") if plan else None
    if not owner or owner != user.get("username"):
        raise _not_found()
    return plan


def trip_access(plan: dict | None, user: dict) -> str | None:
    """``owner`` / ``editor`` / ``viewer`` for ``user`` on ``plan``, or ``None``.

    Pure lookup (no raise) so callers can list without exceptions.
    """
    if not plan:
        return None
    if plan.get("username") == user.get("username"):
        return "owner"
    collab = get_collaborator(plan["id"], user.get("username"))
    if not collab:
        return None
    return "editor" if collab.get("role") == "editor" else "viewer"


def accessible_trip(plan_id: int, user: dict) -> tuple[dict, str]:
    """The plan and the caller's access (owner/editor/viewer), or 404 if none."""
    plan = plans_db.get_plan(plan_id)
    access = trip_access(plan, user)
    if not access:
        raise _not_found()
    return plan, access
