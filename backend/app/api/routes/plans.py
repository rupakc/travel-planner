import logging
import secrets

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

# search_data fields safe to expose on a public share link.
# Personal fields (nationality, visas, permits, accessibility) are dropped.
_PUBLIC_SEARCH_FIELDS = (
    "origin",
    "destination",
    "destinations",
    "departure_date",
    "return_date",
    "interests",
    "num_travelers",
    "adults",
    "children",
    "seniors",
    "infants",
    "pace",
)


_public_import_source = share_public.public_import_source


def _sanitize_shared_plan(plan: dict) -> dict:
    search_data = plan.get("search_data") or {}
    public = {k: v for k, v in search_data.items() if k in _PUBLIC_SEARCH_FIELDS}
    import_source = _public_import_source(search_data.get("import_source"))
    if import_source:
        public["import_source"] = import_source
    return {
        "name": plan.get("name"),
        "created_at": plan.get("created_at"),
        "updated_at": plan.get("updated_at"),
        "search_data": public,
        "selections": plan.get("selections") or {},
    }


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


class AddCollaboratorRequest(BaseModel):
    username: str

    @field_validator("username")
    @classmethod
    def _strip(cls, v):
        return (v or "").strip()[:150]


def _accessible_plan(plan_id: int, user: dict) -> dict | None:
    """The plan if the user owns it or collaborates on it, else None (→ 404)."""
    plan = get_plan(plan_id)
    if not plan:
        return None
    if plan["username"] == user["username"] or get_collaborator(
        plan_id, user["username"]
    ):
        return plan
    return None


def _can_edit(plan: dict, user: dict) -> bool:
    if plan["username"] == user["username"]:
        return True
    collab = get_collaborator(plan["id"], user["username"])
    return bool(collab and collab["role"] == "editor")


@router.get("/plans")
def list_plans(current_user: dict = Depends(get_current_user)):
    plans = get_user_plans(current_user["username"])
    seen = {p["id"] for p in plans}
    for pid in get_collaborated_plan_ids(current_user["username"]):
        if pid not in seen:
            shared = get_plan(pid)
            if shared:
                plans.append(shared)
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
    return plan


@router.get("/plans/{plan_id}")
def get_one_plan(plan_id: int, current_user: dict = Depends(get_current_user)):
    plan = _accessible_plan(plan_id, current_user)
    if not plan:
        raise HTTPException(status_code=404, detail="Plan not found")
    return plan


@router.put("/plans/{plan_id}")
def update_one_plan(
    plan_id: int, req: UpdatePlanRequest, current_user: dict = Depends(get_current_user)
):
    plan = _accessible_plan(plan_id, current_user)
    if not plan:
        raise HTTPException(status_code=404, detail="Plan not found")
    if not _can_edit(plan, current_user):
        raise HTTPException(status_code=403, detail="You can't edit this plan")
    if plan["username"] == current_user["username"]:
        updated = update_plan(
            plan_id, current_user["username"], req.name, req.selections
        )
    else:  # an invited editor, not the owner
        updated = update_plan_by_id(plan_id, req.name, req.selections)
    if req.selections is not None:
        record_plan_signals(
            current_user["username"], plan["search_data"], req.selections
        )
    return updated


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
        return _sanitize_shared_plan(plan)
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
    """Invite a user (by username) to co-edit. Owner only. They get access once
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
    )


@router.get("/plan-invites")
def list_plan_invites(current_user: dict = Depends(get_current_user)):
    """Plans other people asked the caller to co-edit, waiting for an answer."""
    return {"invites": plan_invites_db.list_for_user(current_user["username"])}


@router.post("/plan-invites/{plan_id}/accept")
def accept_plan_invite(plan_id: int, current_user: dict = Depends(get_current_user)):
    """Join a plan as a co-editor; it then shows up in ``GET /plans``."""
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
    remove themselves (leave the plan)."""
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
    if not (remove_collaborator(plan_id, username) or withdrawn):
        raise HTTPException(status_code=404, detail="Not a collaborator on this plan")
    return {"success": True}
