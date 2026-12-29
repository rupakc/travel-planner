import logging
import secrets
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, field_validator

from ...core.auth import get_current_user
from ...core.json_guard import CleanText, JsonObject
from ...core.rate_limit import caller_key, rate_limit, too_many, try_consume
from ...db import plan_invites_db, social_db
from ...db.plan_collaborators_db import (
    MAX_COLLABORATORS,
    count_collaborators,
    get_collaborated_plan_ids,
    get_collaborator,
    list_collaborators,
    remove_collaborator,
    set_role,
)
from ...db.plans_db import (
    delete_plan,
    get_plan,
    get_plan_by_share_token,
    get_user_plans,
    save_plan,
    set_share_token,
    update_plan,
    update_plan_by_id,
)
from ...db.taste_db import record_plan_signals
from ...db.users_db import get_user_by_username
from ...game import trip_hooks
from ...services import share_public

logger = logging.getLogger(__name__)

router = APIRouter()

NAME_MAX = 200


def _clip_name(value):
    """Plan names are truncated (never rejected) to NAME_MAX characters."""
    return value[:NAME_MAX] if isinstance(value, str) else value


class SavePlanRequest(BaseModel):
    name: CleanText
    search_data: JsonObject
    selections: JsonObject

    _clip = field_validator("name")(_clip_name)


class UpdatePlanRequest(BaseModel):
    name: CleanText | None = None
    selections: JsonObject | None = None

    _clip = field_validator("name")(_clip_name)


Role = Literal["editor", "viewer"]


class AddCollaboratorRequest(BaseModel):
    username: str
    role: Role = "editor"

    @field_validator("username")
    @classmethod
    def _strip(cls, v):
        return (v or "").strip()[:150]


class CollaboratorRoleRequest(BaseModel):
    role: Role


def _accessible_plan(plan_id: int, user: dict) -> dict | None:
    """The plan if the user owns it or collaborates on it, else None (→ 404)."""
    plan = get_plan(plan_id)
    return plan if plan and _access(plan, user) else None


def _access(plan: dict, user: dict) -> str | None:
    """What the user may do with the plan: owner, editor, viewer or None."""
    if plan["username"] == user["username"]:
        return "owner"
    collab = get_collaborator(plan["id"], user["username"])
    if not collab:
        return None
    return "editor" if collab["role"] == "editor" else "viewer"


def _plan_out(plan: dict, access: str) -> dict:
    """The plan as this person sees it. The public link belongs to the owner."""
    out = {**plan, "access": access}
    if access != "owner":
        out["share_token"] = None
    return out


@router.get("/plans")
def list_plans(current_user: dict = Depends(get_current_user)):
    plans = [_plan_out(p, "owner") for p in get_user_plans(current_user["username"])]
    seen = {p["id"] for p in plans}
    for pid in get_collaborated_plan_ids(current_user["username"]):
        if pid not in seen:
            shared = get_plan(pid)
            access = _access(shared, current_user) if shared else None
            if access:
                plans.append(_plan_out(shared, access))
    return plans


@router.post("/plans")
def create_plan(req: SavePlanRequest, current_user: dict = Depends(get_current_user)):
    plan = save_plan(
        current_user["username"], req.name, req.search_data, req.selections
    )
    record_plan_signals(current_user["username"], req.search_data, req.selections)
    try:  # the award never blocks the save; the response keys are unchanged
        trip_hooks.on_plan_saved(current_user["id"], plan["id"])
    except Exception as exc:
        logger.warning("plan_saved hook failed (%s)", type(exc).__name__)
    return _plan_out(plan, "owner")


@router.get("/plans/{plan_id}")
def get_one_plan(plan_id: int, current_user: dict = Depends(get_current_user)):
    plan = get_plan(plan_id)
    access = _access(plan, current_user) if plan else None
    if not access:
        raise HTTPException(status_code=404, detail="Plan not found")
    return _plan_out(plan, access)


@router.put("/plans/{plan_id}")
def update_one_plan(
    plan_id: int, req: UpdatePlanRequest, current_user: dict = Depends(get_current_user)
):
    plan = get_plan(plan_id)
    access = _access(plan, current_user) if plan else None
    if not access:
        raise HTTPException(status_code=404, detail="Plan not found")
    if access == "viewer":
        raise HTTPException(status_code=403, detail="You can only view this plan")
    if access == "owner":
        updated = update_plan(
            plan_id, current_user["username"], req.name, req.selections
        )
    else:  # an invited editor, not the owner
        updated = update_plan_by_id(plan_id, req.name, req.selections)
    if req.selections is not None:
        record_plan_signals(
            current_user["username"], plan["search_data"], req.selections
        )
    return _plan_out(updated, access)


@router.post("/plans/{plan_id}/share")
def share_plan(plan_id: int, current_user: dict = Depends(get_current_user)):
    """Generate (or return the existing) public share token for a plan."""
    plan = get_plan(plan_id)
    if not plan or plan["username"] != current_user["username"]:
        raise HTTPException(status_code=404, detail="Plan not found")
    token = plan.get("share_token") or secrets.token_urlsafe(16)
    updated = set_share_token(plan_id, current_user["username"], token)
    return {"share_token": updated["share_token"]}


@router.delete("/plans/{plan_id}/share")
def revoke_share(plan_id: int, current_user: dict = Depends(get_current_user)):
    """Revoke the public share link for a plan."""
    plan = get_plan(plan_id)
    if not plan or plan["username"] != current_user["username"]:
        raise HTTPException(status_code=404, detail="Plan not found")
    set_share_token(plan_id, current_user["username"], None)
    return {"success": True}


@router.get("/share/{token}", dependencies=[Depends(rate_limit("share_public"))])
def get_shared_plan(token: str):
    """Public, read-only view of a shared plan — no authentication required.

    Legacy plan tokens answer exactly as before; otherwise a Phase 4 share
    (``shares`` table) answers with its options applied."""
    plan = get_plan_by_share_token(token)
    if plan:
        return share_public.sanitize_legacy_plan(plan)
    from .shares import public_payload

    payload = public_payload(token)
    if payload is None:
        raise HTTPException(status_code=404, detail="Shared plan not found")
    return payload


@router.delete("/plans/{plan_id}")
def delete_one_plan(plan_id: int, current_user: dict = Depends(get_current_user)):
    plan = _accessible_plan(plan_id, current_user)
    if not plan:
        raise HTTPException(status_code=404, detail="Plan not found")
    if plan["username"] != current_user["username"]:
        # a collaborator can leave the plan, but not delete it
        raise HTTPException(
            status_code=403, detail="Only the owner can delete this plan"
        )
    delete_plan(plan_id, current_user["username"])
    return {"success": True}


# ── Collaborators (shared-plan editing) ─────────────────────────────────────


@router.get("/plans/{plan_id}/collaborators")
def get_plan_collaborators(
    plan_id: int, current_user: dict = Depends(get_current_user)
):
    """List a plan's collaborators. Visible to the owner and to collaborators."""
    plan = _accessible_plan(plan_id, current_user)
    if not plan:
        raise HTTPException(status_code=404, detail="Plan not found")
    people = [{**c, "status": "accepted"} for c in list_collaborators(plan_id)]
    if plan["username"] == current_user["username"]:
        people += plan_invites_db.list_for_plan(plan_id)
    return {"owner": plan["username"], "collaborators": people}


def _invitee(username: str, owner: dict) -> str | None:
    """The account an invitation reaches, or None. The owner isn't told which:
    the answer would say who has an account and who blocked them."""
    target = get_user_by_username(username)
    if not target or not target.get("is_active"):
        return None
    if social_db.is_blocked_either_way(owner["id"], target["id"]):
        return None
    return target["username"]


@router.post("/plans/{plan_id}/collaborators")
def add_plan_collaborator(
    plan_id: int,
    req: AddCollaboratorRequest,
    request: Request,
    current_user: dict = Depends(get_current_user),
):
    """Invite a user (by username) to edit or view. Owner only. They get access once
    they accept (``/plan-invites``); until then the entry is ``pending``."""
    plan = get_plan(plan_id)
    if not plan or plan["username"] != current_user["username"]:
        raise HTTPException(status_code=404, detail="Plan not found")
    if not req.username:
        raise HTTPException(status_code=400, detail="A username is required")
    if req.username == plan["username"]:
        raise HTTPException(status_code=400, detail="The owner already has full access")
    existing = get_collaborator(plan_id, req.username)
    if existing:
        return {**existing, "status": "accepted"}
    wait = try_consume("collaborate", caller_key(request, current_user))
    if wait is not None:
        raise too_many(wait)
    waiting = plan_invites_db.list_for_plan(plan_id)
    if (
        req.username not in {i["username"] for i in waiting}
        and count_collaborators(plan_id) + len(waiting) >= MAX_COLLABORATORS
    ):
        raise HTTPException(
            status_code=409,
            detail=f"A plan can have at most {MAX_COLLABORATORS} collaborators",
        )
    return plan_invites_db.add_invite(
        plan_id,
        req.username,
        _invitee(req.username, current_user),
        invited_by=current_user["username"],
        role=req.role,
    )


@router.put("/plans/{plan_id}/collaborators/{username}")
def change_collaborator_role(
    plan_id: int,
    username: str,
    req: CollaboratorRoleRequest,
    current_user: dict = Depends(get_current_user),
):
    """Let a collaborator edit, or only view. Owner only."""
    plan = get_plan(plan_id)
    if not plan or plan["username"] != current_user["username"]:
        raise HTTPException(status_code=404, detail="Plan not found")
    person = set_role(plan_id, username, req.role)
    if person:
        return {**person, "status": "accepted"}
    waiting = plan_invites_db.set_role(plan_id, username, req.role)
    if not waiting:
        raise HTTPException(status_code=404, detail="Not a collaborator on this plan")
    return waiting


@router.get("/plan-invites")
def list_plan_invites(current_user: dict = Depends(get_current_user)):
    """Plans other people asked the caller to co-edit, waiting for an answer."""
    return {"invites": plan_invites_db.list_for_user(current_user["username"])}


@router.post("/plan-invites/{plan_id}/accept")
def accept_plan_invite(plan_id: int, current_user: dict = Depends(get_current_user)):
    """Join a plan; it then shows up in ``GET /plans``."""
    if not plan_invites_db.accept(plan_id, current_user["username"]):
        raise HTTPException(status_code=404, detail="Invitation not found")
    return {"success": True}


@router.delete("/plan-invites/{plan_id}")
def decline_plan_invite(plan_id: int, current_user: dict = Depends(get_current_user)):
    """Turn an invitation down. The owner isn't told."""
    if not plan_invites_db.decline(plan_id, current_user["username"]):
        raise HTTPException(status_code=404, detail="Invitation not found")
    return {"success": True}


@router.delete("/plans/{plan_id}/collaborators/{username}")
def remove_plan_collaborator(
    plan_id: int, username: str, current_user: dict = Depends(get_current_user)
):
    """Remove a collaborator. The owner can remove anyone; a collaborator can
    remove themselves (leave the plan). Collaborators used to be shown the
    plan's public link, so an existing one is replaced when somebody goes."""
    plan = get_plan(plan_id)
    if not plan:
        raise HTTPException(status_code=404, detail="Plan not found")
    is_owner = plan["username"] == current_user["username"]
    is_self = username == current_user["username"]
    if not (is_owner or is_self):
        raise HTTPException(
            status_code=403, detail="You can't remove this collaborator"
        )
    withdrawn = is_owner and plan_invites_db.withdraw(plan_id, username)
    removed = remove_collaborator(plan_id, username)
    if not (removed or withdrawn):
        raise HTTPException(status_code=404, detail="Not a collaborator on this plan")
    replaced = bool(removed and plan.get("share_token"))
    if replaced:
        set_share_token(plan_id, plan["username"], secrets.token_urlsafe(16))
    out = {"success": True}
    if is_owner:
        out["share_link_replaced"] = replaced
    return out
