"""Co-pilot tool registry (frozen \u00a72).

The ``CopilotTool`` spec, the ``REGISTRY`` of every tool, and
``offered_tools(user, caps, settings)`` \u2014 the subset a given caller may use.

Safety is layered here and in ``dispatch``:
  * a tool is offered only if its ``enabled(settings)`` gate is true, the caller
    satisfies its ``auth``, and (for side-effect tools) the client can confirm;
  * a tool the model names that is not offered is dropped (never executed);
  * a side-effect tool is executed only after a valid confirm token (``confirm.py``).

Handlers live in ``tools/`` and each reuses an EXISTING service/route \u2014 never a
parallel code path \u2014 and never do what the signed-in user could not do in the UI.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any, Literal

from ...core.config import Settings


@dataclass
class ToolCtx:
    """Everything a handler may read. Scoped to the signed-in user; the target
    of any action is resolved from this context or the user-scoped DB."""

    agent: Any  # ChatAgent (avoids an import cycle)
    user: dict | None
    locale: str | None
    messages: list[dict]
    preferences: dict | None
    selections: dict
    search_results: dict
    session_context: dict
    page_context: dict
    taste: str | None = None
    trip: dict | None = None


@dataclass
class ToolResult:
    ok: bool
    summary: str = ""
    data: dict = field(default_factory=dict)
    # plan_action events to also emit (so legacy plan logic stays correct)
    plan_actions: list[dict] = field(default_factory=list)
    # extra grounding appended to the answer-generation prompt
    follow_up: str = ""
    # a ready answer that skips the answer-generation LLM call (optional)
    answer: str | None = None
    # an async iterator of JSON event strings (planning/search/replan tools)
    stream: Any | None = None
    # raw extra SSE events (e.g. import_link); dicts, emitted verbatim
    extra_events: list[dict] = field(default_factory=list)
    # explicit action chips to offer next (merged with question chips)
    action_chips: list[dict] = field(default_factory=list)


@dataclass(frozen=True)
class CopilotTool:
    name: str
    purpose: str
    input_schema: dict
    output_schema: dict
    side_effect: bool
    auth: Literal["anonymous", "user"]
    confirm_text: str | None  # i18n key (ct.<name>); required iff side_effect
    enabled: Callable[[Settings], bool]
    handler: Callable[[ToolCtx, dict], Awaitable[ToolResult]]
    # cost one AI unit → goes through the existing _full_plan_refusal accounting
    costs_unit: bool = False


def _obj(**props) -> dict:
    return {"type": "object", "properties": props, "additionalProperties": True}


def _always(_s: Settings) -> bool:
    return True


def _build_registry() -> dict[str, CopilotTool]:
    from .tools import account, alerts, plan, planning, readonly

    tools: list[CopilotTool] = [
        # ── READ-ONLY (no confirm) ────────────────────────────────────────
        CopilotTool(
            name="explain_feature",
            purpose="Explain how to use an app feature or workflow, using the maintained feature manifest (never invented steps).",
            input_schema=_obj(query={"type": "string"}),
            output_schema=_obj(features={"type": "array"}),
            side_effect=False,
            auth="anonymous",
            confirm_text=None,
            enabled=_always,
            handler=readonly.explain_feature,
        ),
        CopilotTool(
            name="summarize_itinerary",
            purpose="Summarize the traveller's current day-by-day itinerary.",
            input_schema=_obj(),
            output_schema=_obj(summary={"type": "string"}),
            side_effect=False,
            auth="anonymous",
            confirm_text=None,
            enabled=_always,
            handler=readonly.summarize_itinerary,
        ),
        CopilotTool(
            name="explain_section",
            purpose="Summarize or explain one loaded Discovery / Logistics section (flights, hotels, visa, forex, \u2026).",
            input_schema=_obj(section={"type": "string"}),
            output_schema=_obj(section={"type": "string"}, summary={"type": "string"}),
            side_effect=False,
            auth="anonymous",
            confirm_text=None,
            enabled=_always,
            handler=readonly.explain_section,
        ),
        CopilotTool(
            name="answer_itinerary_qa",
            purpose="Answer why an itinerary item is placed where it is, or suggest an alternative for a slot (the Swap / Why-here path).",
            input_schema=_obj(question={"type": "string"}),
            output_schema=_obj(summary={"type": "string"}),
            side_effect=False,
            auth="anonymous",
            confirm_text=None,
            enabled=_always,
            handler=readonly.answer_itinerary_qa,
        ),
        CopilotTool(
            name="filter_results",
            purpose="Filter or sort ALREADY-LOADED results (no new search): e.g. cheapest flights, hotels under a price, top-rated activities.",
            input_schema=_obj(
                section={"type": "string"},
                sort={"type": "string"},
                max_price_usd={"type": "number"},
                limit={"type": "integer"},
            ),
            output_schema=_obj(section={"type": "string"}, items={"type": "array"}),
            side_effect=False,
            auth="anonymous",
            confirm_text=None,
            enabled=_always,
            handler=readonly.filter_results,
        ),
        CopilotTool(
            name="list_my_plan",
            purpose="Summarize the items the traveller has selected into My Plan.",
            input_schema=_obj(),
            output_schema=_obj(summary={"type": "string"}),
            side_effect=False,
            auth="anonymous",
            confirm_text=None,
            enabled=_always,
            handler=readonly.list_my_plan,
        ),
        CopilotTool(
            name="compute_cost",
            purpose="Compute the plan/trip cost and budget status from loaded data (the money ledger; estimates labelled, missing prices listed not counted).",
            input_schema=_obj(),
            output_schema=_obj(total={"type": "object"}, budget={"type": "object"}),
            side_effect=False,
            auth="anonymous",
            confirm_text=None,
            enabled=_always,
            handler=readonly.compute_cost,
        ),
        CopilotTool(
            name="preview_best_value",
            purpose="Explain the best-value package WITHOUT adding it to the plan.",
            input_schema=_obj(),
            output_schema=_obj(items={"type": "array"}),
            side_effect=False,
            auth="anonymous",
            confirm_text=None,
            enabled=_always,
            handler=readonly.preview_best_value,
        ),
        # ── SIDE-EFFECT: My Plan (plan_action, no DB) ─────────────────────
        CopilotTool(
            name="add_to_plan",
            purpose="Add one loaded item (flight/hotel/activity/sim/tip/transport, by ref or name) to My Plan.",
            input_schema=_obj(
                ref={"type": "string"},
                field={"type": "string"},
                name={"type": "string"},
            ),
            output_schema=_obj(added={"type": "string"}),
            side_effect=True,
            auth="user",
            confirm_text="ct.add_to_plan",
            enabled=_always,
            handler=plan.add_to_plan,
        ),
        CopilotTool(
            name="remove_from_plan",
            purpose="Remove an item from My Plan, or clear a field.",
            input_schema=_obj(field={"type": "string"}, name={"type": "string"}),
            output_schema=_obj(removed={"type": "string"}),
            side_effect=True,
            auth="user",
            confirm_text="ct.remove_from_plan",
            enabled=_always,
            handler=plan.remove_from_plan,
        ),
        CopilotTool(
            name="add_best_value_package",
            purpose="Add the whole rule-picked best-value package to My Plan.",
            input_schema=_obj(),
            output_schema=_obj(count={"type": "integer"}),
            side_effect=True,
            auth="user",
            confirm_text="ct.add_best_value_package",
            enabled=_always,
            handler=plan.add_best_value_package,
        ),
        # ── SIDE-EFFECT: saved plans / preferences (user-scoped DB) ───────
        CopilotTool(
            name="save_plan",
            purpose="Save the current plan to the signed-in user's account.",
            input_schema=_obj(name={"type": "string"}),
            output_schema=_obj(id={"type": "integer"}, name={"type": "string"}),
            side_effect=True,
            auth="user",
            confirm_text="ct.save_plan",
            enabled=_always,
            handler=account.save_plan,
        ),
        CopilotTool(
            name="update_plan",
            purpose="Update one of the signed-in user's saved plans with the current selections.",
            input_schema=_obj(plan_id={"type": "integer"}, name={"type": "string"}),
            output_schema=_obj(id={"type": "integer"}),
            side_effect=True,
            auth="user",
            confirm_text="ct.update_plan",
            enabled=_always,
            handler=account.update_plan,
        ),
        CopilotTool(
            name="delete_plan",
            purpose="Delete one of the signed-in user's saved plans.",
            input_schema=_obj(plan_id={"type": "integer"}, name={"type": "string"}),
            output_schema=_obj(deleted={"type": "boolean"}),
            side_effect=True,
            auth="user",
            confirm_text="ct.delete_plan",
            enabled=_always,
            handler=account.delete_plan,
        ),
        CopilotTool(
            name="update_preferences",
            purpose="Change the signed-in user's saved preferences (interests, home city, group size, nationality, spending style).",
            input_schema=_obj(changes={"type": "object"}),
            output_schema=_obj(updated={"type": "object"}),
            side_effect=True,
            auth="user",
            confirm_text="ct.update_preferences",
            enabled=_always,
            handler=account.update_preferences,
        ),
        CopilotTool(
            name="create_share_link",
            purpose="Create a private share link for the current/saved plan.",
            input_schema=_obj(plan_id={"type": "integer"}, kind={"type": "string"}),
            output_schema=_obj(url={"type": "string"}),
            side_effect=True,
            auth="user",
            confirm_text="ct.create_share_link",
            enabled=lambda s: bool(s.sharing_v2_enabled),
            handler=account.create_share_link,
        ),
        CopilotTool(
            name="revoke_share_link",
            purpose="Revoke a share link the user created.",
            input_schema=_obj(token={"type": "string"}),
            output_schema=_obj(revoked={"type": "boolean"}),
            side_effect=True,
            auth="user",
            confirm_text="ct.revoke_share_link",
            enabled=lambda s: bool(s.sharing_v2_enabled),
            handler=account.revoke_share_link,
        ),
        # ── SIDE-EFFECT: planning (cost an AI unit; stream) ───────────────
        CopilotTool(
            name="start_replan",
            purpose="Re-plan the trip with carbon targets, a budget, or selected optimizations (one search unit).",
            input_schema=_obj(
                budget_usd={"type": "number"},
                carbon_target_kg={"type": "number"},
                optimizations={"type": "array"},
            ),
            output_schema=_obj(started={"type": "boolean"}),
            side_effect=True,
            auth="user",
            confirm_text="ct.start_replan",
            enabled=_always,
            handler=planning.start_replan,
            costs_unit=False,
        ),
        CopilotTool(
            name="run_search",
            purpose="Run a new full trip search and plan for a destination (one search unit).",
            input_schema=_obj(destination={"type": "string"}),
            output_schema=_obj(started={"type": "boolean"}),
            side_effect=True,
            auth="user",
            confirm_text="ct.run_search",
            enabled=_always,
            handler=planning.run_search,
            costs_unit=False,
        ),
        CopilotTool(
            name="refine_search",
            purpose="Refine the prior search (cheaper, longer, different dates/area) and re-plan (one search unit).",
            input_schema=_obj(change={"type": "string"}),
            output_schema=_obj(started={"type": "boolean"}),
            side_effect=True,
            auth="user",
            confirm_text="ct.refine_search",
            enabled=_always,
            handler=planning.refine_search,
            costs_unit=False,
        ),
        CopilotTool(
            name="compare_destinations",
            purpose="Compare 2\u20133 destinations on cost, flight, hotel, weather, visa and ease.",
            input_schema=_obj(destinations={"type": "array"}),
            output_schema=_obj(columns={"type": "array"}),
            side_effect=True,
            auth="user",
            confirm_text="ct.compare_destinations",
            enabled=_always,
            handler=planning.compare_destinations,
            costs_unit=True,
        ),
        CopilotTool(
            name="discover_destinations",
            purpose="Suggest five destination ideas (Surprise me).",
            input_schema=_obj(),
            output_schema=_obj(ideas={"type": "array"}),
            side_effect=True,
            auth="user",
            confirm_text="ct.discover_destinations",
            enabled=_always,
            handler=planning.discover_destinations,
            costs_unit=True,
        ),
        CopilotTool(
            name="import_from_link",
            purpose="Plan from a pasted link \u2014 hand off to the Plan-from-a-link flow.",
            input_schema=_obj(url={"type": "string"}),
            output_schema=_obj(url={"type": "string"}),
            side_effect=False,
            auth="anonymous",
            confirm_text=None,
            enabled=_always,
            handler=planning.import_from_link,
        ),
        # ── SIDE-EFFECT: alerts / watches (gated; reuse real routes) ──────
        CopilotTool(
            name="create_fare_watch",
            purpose="Start watching a flight fare for drops.",
            input_schema=_obj(plan_id={"type": "integer"}),
            output_schema=_obj(id={"type": "integer"}),
            side_effect=True,
            auth="user",
            confirm_text="ct.create_fare_watch",
            enabled=lambda s: bool(s.serpapi_key),
            handler=alerts.create_fare_watch,
        ),
        CopilotTool(
            name="create_price_watch",
            purpose="Start watching a hotel/activity/trip price for drops.",
            input_schema=_obj(kind={"type": "string"}, plan_id={"type": "integer"}),
            output_schema=_obj(id={"type": "integer"}),
            side_effect=True,
            auth="user",
            confirm_text="ct.create_price_watch",
            enabled=lambda s: bool(s.serpapi_key),
            handler=alerts.create_price_watch,
        ),
        CopilotTool(
            name="quick_watch",
            purpose="Create a one-tap pending watch for the trip or an item.",
            input_schema=_obj(kind={"type": "string"}, plan_id={"type": "integer"}),
            output_schema=_obj(id={"type": "integer"}),
            side_effect=True,
            auth="user",
            confirm_text="ct.quick_watch",
            enabled=lambda s: bool(s.serpapi_key),
            handler=alerts.quick_watch,
        ),
        CopilotTool(
            name="modify_watch",
            purpose="Change a watch the user owns.",
            input_schema=_obj(
                kind={"type": "string"},
                watch_id={"type": "integer"},
                change={"type": "object"},
            ),
            output_schema=_obj(updated={"type": "boolean"}),
            side_effect=True,
            auth="user",
            confirm_text="ct.modify_watch",
            enabled=lambda s: bool(s.fare_watch_enabled),
            handler=alerts.modify_watch,
        ),
        CopilotTool(
            name="delete_watch",
            purpose="Stop a watch the user owns.",
            input_schema=_obj(kind={"type": "string"}, watch_id={"type": "integer"}),
            output_schema=_obj(deleted={"type": "boolean"}),
            side_effect=True,
            auth="user",
            confirm_text="ct.delete_watch",
            enabled=lambda s: bool(s.fare_watch_enabled),
            handler=alerts.delete_watch,
        ),
        CopilotTool(
            name="update_alert_preferences",
            purpose="Change quiet hours, per-kind caps or the weekly digest.",
            input_schema=_obj(changes={"type": "object"}),
            output_schema=_obj(updated={"type": "boolean"}),
            side_effect=True,
            auth="user",
            confirm_text="ct.update_alert_preferences",
            enabled=lambda s: bool(s.price_alerts_v2_enabled),
            handler=alerts.update_alert_preferences,
        ),
    ]
    return {tcl.name: tcl for tcl in tools}


_REGISTRY: dict[str, CopilotTool] | None = None


def registry() -> dict[str, CopilotTool]:
    global _REGISTRY
    if _REGISTRY is None:
        _REGISTRY = _build_registry()
    return _REGISTRY


def get_tool(name: str) -> CopilotTool | None:
    return registry().get(name)


def _can_auth(tool: CopilotTool, user: dict | None) -> bool:
    if tool.auth == "anonymous":
        return True
    return bool(user)


def offered_tools(
    user: dict | None, caps: dict | None, settings: Settings
) -> dict[str, CopilotTool]:
    """The subset of tools a caller may use this turn (frozen \u00a72.2)."""
    caps = caps or {}
    can_confirm = bool(caps.get("confirm"))
    out: dict[str, CopilotTool] = {}
    for name, tool in registry().items():
        if not tool.enabled(settings):
            continue
        if not _can_auth(tool, user):
            continue
        # A side-effect tool needs a client that can render the confirm step;
        # without it the tool is never offered (so nothing could mutate).
        if tool.side_effect and not can_confirm:
            continue
        out[name] = tool
    return out


def manifest(offered: dict[str, CopilotTool]) -> list[dict]:
    """Compact per-tool manifest handed to the selection model (\u00a72.4)."""
    return [
        {
            "name": tool.name,
            "purpose": tool.purpose,
            "side_effect": tool.side_effect,
            "input_schema": tool.input_schema,
        }
        for tool in offered.values()
    ]
