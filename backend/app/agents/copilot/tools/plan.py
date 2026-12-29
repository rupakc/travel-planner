"""My Plan co-pilot tools (side-effect; emit plan_action events the client
applies \u2014 the same mechanism the plain plan commands use, so there is no
parallel path and the co-pilot never does more than the UI could)."""

from __future__ import annotations

from .. import strings
from ..registry import ToolCtx, ToolResult

_SET_FIELDS = {"flight", "hotel", "sim"}
_REF_FIELD = {"F": "flight", "H": "hotel", "A": "activities"}


def _plan_chips(ctx: ToolCtx) -> list[dict]:
    return [
        {
            "id": "open_plan",
            "kind": "action",
            "label": strings.t("chip.openPlan", ctx.locale),
            "tool": "list_my_plan",
            "args": {},
            "confirm": False,
        },
    ]


async def add_to_plan(ctx: ToolCtx, args: dict) -> ToolResult:
    ref = str(args.get("ref") or "").strip().upper()
    field = str(args.get("field") or "").strip()
    name = str(args.get("name") or "").strip()
    raw = None
    if ref:
        section = {"F": "flights", "H": "hotels", "A": "activities"}.get(ref[:1])
        action = "add" if section == "activities" else "set"
        raw = {
            "action": action,
            "field": _REF_FIELD.get(ref[:1], field),
            "data": {"ref": ref},
        }
    elif field:
        action = "add" if field in ("activities", "tips", "getting_around") else "set"
        raw = {"action": action, "field": field, "data": {"name": name} if name else {}}
    if raw is None:
        return ToolResult(ok=False, summary="I couldn't tell which item to add.")
    resolved = ctx.agent._resolve_plan_actions([raw], ctx.search_results or {})
    # _resolve_plan_actions drops a bad ref; a ref-only action with no data left
    # means nothing resolved.
    resolved = [
        a for a in resolved if a.get("data") and "ref" not in (a.get("data") or {})
    ]
    if not resolved:
        return ToolResult(ok=False, summary="I couldn't find that item in the results.")
    data = resolved[0].get("data") or {}
    label = (
        data.get("airline")
        or data.get("name")
        or data.get("provider")
        or name
        or "the item"
    )
    return ToolResult(
        ok=True,
        summary=f"Added {label} to your plan.",
        data={"added": ctx.agent._clean(str(label), 80)},
        plan_actions=resolved,
        action_chips=[
            {
                "id": "open_plan",
                "kind": "action",
                "label": strings.t("chip.openPlan", ctx.locale),
                "tool": "list_my_plan",
                "args": {},
                "confirm": False,
            },
        ],
        follow_up="Confirm warmly that the item is now in their plan; one short line.",
    )


async def remove_from_plan(ctx: ToolCtx, args: dict) -> ToolResult:
    field = str(args.get("field") or "").strip()
    name = str(args.get("name") or "").strip()
    if not field:
        return ToolResult(ok=False, summary="Tell me what to remove (e.g. the hotel).")
    if field == "all":
        action = {"action": "clear", "field": "all", "data": None}
    elif name and field in ("activities", "tips", "getting_around"):
        action = {"action": "remove", "field": field, "data": {"name": name}}
    else:
        action = {"action": "clear", "field": field, "data": None}
    return ToolResult(
        ok=True,
        summary=f"Removed {name or field} from your plan.",
        data={"removed": ctx.agent._clean(name or field, 80)},
        plan_actions=[action],
        action_chips=_plan_chips(ctx),
        follow_up="Confirm the removal in one short line.",
    )


async def add_best_value_package(ctx: ToolCtx, args: dict) -> ToolResult:
    actions = ctx.agent._auto_build_plan(ctx.search_results or {})
    if not actions:
        return ToolResult(ok=False, summary="No results yet to build a package from.")
    return ToolResult(
        ok=True,
        summary=f"Added the best-value package ({len(actions)} items).",
        data={"count": len(actions)},
        plan_actions=actions,
        action_chips=[
            {
                "id": "undo",
                "kind": "action",
                "label": strings.t("chip.undo", ctx.locale),
                "tool": "remove_from_plan",
                "args": {"field": "all"},
                "confirm": True,
                "confirm_text": strings.t(
                    "ct.remove_from_plan", ctx.locale, item="the package"
                ),
            },
            {
                "id": "open_plan",
                "kind": "action",
                "label": strings.t("chip.openPlan", ctx.locale),
                "tool": "list_my_plan",
                "args": {},
                "confirm": False,
            },
        ],
        follow_up=(
            "Confirm the best-value package is in their plan and name a couple of "
            "highlights from the context. Label estimates; don't claim it fits a budget."
        ),
    )
