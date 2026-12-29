"""Account-scoped co-pilot tools: saved plans, preferences, share links.

Each reuses the real user-scoped service/route so the co-pilot never does more
than the signed-in user could do in the UI, and permission is re-checked at
execution (not trusted from page_context.auth)."""

from __future__ import annotations

import logging

from ..registry import ToolCtx, ToolResult

logger = logging.getLogger(__name__)

# Preference keys the co-pilot may change (a safe, UI-equivalent subset).
_PREF_KEYS = {
    "interests",
    "current_residence",
    "num_travelers",
    "nationality",
    "budget_category",
    "residence_permits",
    "existing_visas",
}


def _search_data(ctx: ToolCtx) -> dict:
    crit = ctx.page_context.get("search_criteria")
    if isinstance(crit, dict) and crit:
        return dict(crit)
    sc = ctx.session_context or {}
    return {
        k: sc.get(k)
        for k in (
            "origin",
            "destination",
            "destinations",
            "departure_date",
            "return_date",
            "num_travelers",
            "budget_usd",
            "interests",
            "nationality",
        )
        if sc.get(k) is not None
    }


def _auto_name(ctx: ToolCtx) -> str:
    sd = _search_data(ctx)
    dest = sd.get("destination")
    if not dest and isinstance(sd.get("destinations"), list) and sd["destinations"]:
        dest = sd["destinations"][0]
    return f"Trip to {dest}" if dest else "My trip plan"


async def save_plan(ctx: ToolCtx, args: dict) -> ToolResult:
    if not ctx.user:
        return ToolResult(ok=False, summary="Sign in to save a plan.")
    from ....db.plans_db import save_plan as db_save

    name = str(args.get("name") or "").strip() or _auto_name(ctx)
    try:
        plan = db_save(
            ctx.user["username"], name, _search_data(ctx), ctx.selections or {}
        )
    except Exception as e:
        logger.warning("copilot save_plan failed: %s", e)
        return ToolResult(ok=False, summary="I couldn't save the plan just now.")
    return ToolResult(
        ok=True,
        summary=f"Saved your plan as {name}.",
        data={"id": plan.get("id"), "name": plan.get("name")},
        follow_up="Confirm the plan is saved to their account in one short line.",
    )


async def update_plan(ctx: ToolCtx, args: dict) -> ToolResult:
    if not ctx.user:
        return ToolResult(ok=False, summary="Sign in to update a plan.")
    pid = args.get("plan_id") or (ctx.trip or {}).get("id")
    if not pid:
        return ToolResult(ok=False, summary="Tell me which saved plan to update.")
    from ....db.plans_db import get_plan
    from ....db.plans_db import update_plan as db_update

    plan = get_plan(int(pid))
    if not plan or plan.get("username") != ctx.user["username"]:
        return ToolResult(ok=False, summary="I couldn't find that saved plan.")
    name = args.get("name")
    try:
        db_update(int(pid), ctx.user["username"], name, ctx.selections or {})
    except Exception as e:
        logger.warning("copilot update_plan failed: %s", e)
        return ToolResult(ok=False, summary="I couldn't update the plan just now.")
    return ToolResult(
        ok=True,
        summary=f"Updated your plan {plan.get('name')}.",
        data={"id": int(pid)},
        follow_up="Confirm the saved plan now has their latest selections.",
    )


async def delete_plan(ctx: ToolCtx, args: dict) -> ToolResult:
    if not ctx.user:
        return ToolResult(ok=False, summary="Sign in to delete a plan.")
    pid = args.get("plan_id") or (ctx.trip or {}).get("id")
    if not pid:
        return ToolResult(ok=False, summary="Tell me which saved plan to delete.")
    from ....db.plans_db import delete_plan as db_delete
    from ....db.plans_db import get_plan

    plan = get_plan(int(pid))
    if not plan or plan.get("username") != ctx.user["username"]:
        return ToolResult(ok=False, summary="I couldn't find that saved plan.")
    try:
        db_delete(int(pid), ctx.user["username"])
    except Exception as e:
        logger.warning("copilot delete_plan failed: %s", e)
        return ToolResult(ok=False, summary="I couldn't delete the plan just now.")
    return ToolResult(
        ok=True,
        summary=f"Deleted the plan {plan.get('name')}.",
        data={"deleted": True},
        follow_up="Confirm the plan was deleted in one short line.",
    )


async def update_preferences(ctx: ToolCtx, args: dict) -> ToolResult:
    if not ctx.user:
        return ToolResult(ok=False, summary="Sign in to change preferences.")
    changes = args.get("changes")
    if not isinstance(changes, dict) or not changes:
        return ToolResult(
            ok=False, summary="Tell me what to change in your preferences."
        )
    safe = {k: v for k, v in changes.items() if k in _PREF_KEYS}
    if not safe:
        return ToolResult(ok=False, summary="I can't change that preference from here.")
    from ....db.preferences_db import get_preferences, save_preferences

    try:
        current = get_preferences(ctx.user["username"]) or {}
        merged = {**current, **safe}
        save_preferences(ctx.user["username"], merged)
    except Exception as e:
        logger.warning("copilot update_preferences failed: %s", e)
        return ToolResult(
            ok=False, summary="I couldn't update your preferences just now."
        )
    return ToolResult(
        ok=True,
        summary="Updated your preferences.",
        data={"updated": safe},
        follow_up="Confirm which preferences you changed, briefly.",
    )


async def create_share_link(ctx: ToolCtx, args: dict) -> ToolResult:
    if not ctx.user:
        return ToolResult(ok=False, summary="Sign in to share a plan.")
    pid = args.get("plan_id") or (ctx.trip or {}).get("id")
    if not pid:
        return ToolResult(ok=False, summary="Save the plan first, then I can share it.")
    from ....api.routes import shares as shares_route
    from ....core.errors import ApiError

    try:
        body = shares_route.CreateShareBody(
            kind=str(args.get("kind") or "plan"),
            plan_id=int(pid),
            locale=ctx.locale,
        )
        out = shares_route.create_share(body, request=None, user=ctx.user)
    except ApiError as e:
        return ToolResult(ok=False, summary=e.detail)
    except Exception as e:
        logger.warning("copilot create_share_link failed: %s", e)
        return ToolResult(ok=False, summary="I couldn't create a share link just now.")
    url = out.get("url") if isinstance(out, dict) else None
    return ToolResult(
        ok=True,
        summary="Created a private share link.",
        data={"url": url, "token": out.get("token") if isinstance(out, dict) else None},
        follow_up=(
            "Give them the share link from the result and note it's private by "
            "default (dates and origin hidden) and can be revoked any time."
        ),
    )


async def revoke_share_link(ctx: ToolCtx, args: dict) -> ToolResult:
    if not ctx.user:
        return ToolResult(ok=False, summary="Sign in to manage share links.")
    token = str(args.get("token") or "").strip()
    if not token:
        return ToolResult(ok=False, summary="Tell me which share link to revoke.")
    from ....db import shares_db
    from ....services import share_card

    if not shares_db.delete_share(token, ctx.user["username"]):
        return ToolResult(ok=False, summary="I couldn't find that share link.")
    try:
        share_card.invalidate(token)
    except Exception:
        pass
    return ToolResult(
        ok=True,
        summary="Revoked the share link.",
        data={"revoked": True},
        follow_up="Confirm the link no longer works, in one short line.",
    )
