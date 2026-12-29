"""Planning co-pilot tools: re-plan, search, refine (streaming via the agent's
existing planning flow), compare, discover, and the plan-from-a-link hand-off.

The streaming tools self-account through the agent's existing
``_full_plan_refusal`` (``charged=False`` path), so they are registered with
``costs_unit=False`` and dispatch does NOT pre-charge them (one accounting path).
Compare and discover cost one unit and are charged by dispatch (``costs_unit``)."""

from __future__ import annotations

import logging
from urllib.parse import quote

from ..registry import ToolCtx, ToolResult

logger = logging.getLogger(__name__)


def _base_request(ctx: ToolCtx):
    """A TravelSearchRequest from the session context, or None."""
    return ctx.agent._params_from_session_context()


async def run_search(ctx: ToolCtx, args: dict) -> ToolResult:
    dest = str(args.get("destination") or "").strip()
    if dest:
        ctx.agent._session_context.setdefault("destination", dest)
        ctx.agent._session_context["destination"] = dest
    params = await ctx.agent._extract_travel_params(ctx.messages, ctx.preferences)
    if params is None or not (params.destination or "").strip():
        return ToolResult(
            ok=False,
            summary="I need a destination and rough dates to search.",
            follow_up=(
                "Ask warmly for the destination and rough dates (and origin if not "
                "in their profile) so you can run the search."
            ),
        )
    ctx.agent._update_session_context(params)
    stream = ctx.agent._run_comprehensive_planning(
        params, ctx.messages, ctx.preferences, ctx.selections
    )
    return ToolResult(
        ok=True, summary=f"Planning {params.destination}\u2026", stream=stream
    )


async def refine_search(ctx: ToolCtx, args: dict) -> ToolResult:
    base = _base_request(ctx)
    if base is None:
        return ToolResult(
            ok=False,
            summary="There's no trip to refine yet \u2014 search for one first.",
        )
    change = str(
        args.get("change")
        or (ctx.messages[-1].get("content") if ctx.messages else "")
        or ""
    )
    modified = await ctx.agent._apply_modification_hint(base, change)
    affected = ctx.agent._diff_affected(base, modified) | set(
        ctx.agent._classify_intent(change)
    )
    ctx.agent._update_session_context(modified)
    stream = ctx.agent._run_refinement(
        modified, affected, ctx.preferences, ctx.selections
    )
    return ToolResult(ok=True, summary="Updating the trip\u2026", stream=stream)


async def start_replan(ctx: ToolCtx, args: dict) -> ToolResult:
    base = _base_request(ctx)
    if base is None:
        return ToolResult(
            ok=False,
            summary="There's no trip to re-plan yet \u2014 search for one first.",
        )
    budget = args.get("budget_usd")
    if isinstance(budget, (int, float)) and not isinstance(budget, bool) and budget > 0:
        base.budget_usd = budget
    carbon_kg = args.get("carbon_target_kg")
    if isinstance(carbon_kg, (int, float)) and not isinstance(carbon_kg, bool):
        try:
            base.carbon_target_kg = float(carbon_kg)
        except Exception:
            pass
    opts = args.get("optimizations")
    if isinstance(opts, list) and opts:
        try:
            base.optimizations = opts
        except Exception:
            pass
    ctx.agent._update_session_context(base)
    stream = ctx.agent._run_comprehensive_planning(
        base, ctx.messages, ctx.preferences, ctx.selections
    )
    return ToolResult(ok=True, summary="Re-planning your trip\u2026", stream=stream)


async def discover_destinations(ctx: ToolCtx, args: dict) -> ToolResult:
    from datetime import date, timedelta

    from ....agents.discovery_agent import DiscoveryAgent
    from ....core.config import settings
    from ....schemas.request import DiscoveryRequest

    prefs = ctx.preferences or {}
    sc = ctx.session_context or {}
    try:
        today = date.today()
        req = DiscoveryRequest(
            origin=sc.get("origin") or prefs.get("current_residence") or "",
            departure_date=ctx.agent._safe_date(
                sc.get("departure_date"), today + timedelta(days=30)
            ),
            return_date=ctx.agent._safe_date(
                sc.get("return_date"), today + timedelta(days=37)
            ),
            interests=sc.get("interests") or prefs.get("interests") or [],
            nationality=sc.get("nationality")
            or prefs.get("nationality")
            or "not specified",
            budget_usd=sc.get("budget_usd"),
            num_travelers=sc.get("num_travelers") or prefs.get("num_travelers") or 1,
            locale=ctx.locale,
        )
        result = await DiscoveryAgent(settings.agents_dir).run(
            req, taste_context=ctx.taste
        )
    except Exception as e:
        logger.warning("copilot discover failed: %s", e)
        return ToolResult(
            ok=False, summary="I couldn't fetch ideas just now \u2014 please retry."
        )
    ideas = result.get("destinations") or result.get("results") or []
    return ToolResult(
        ok=True,
        summary=f"{len(ideas)} destination ideas.",
        data={"ideas": ideas[:5]},
        follow_up=(
            "Present these destination ideas warmly with one reason each; costs are "
            "whole-trip estimates for the party \u2014 label them as estimates."
        ),
    )


async def compare_destinations(ctx: ToolCtx, args: dict) -> ToolResult:
    dests = args.get("destinations")
    if not isinstance(dests, list) or len(dests) < 2:
        return ToolResult(ok=False, summary="Give me 2\u20133 destinations to compare.")
    dests = [str(d) for d in dests[:3] if str(d).strip()]
    base = _base_request(ctx)
    if base is None:
        return ToolResult(
            ok=False,
            summary="I need rough dates and an origin to compare \u2014 tell me a bit about the trip first.",
        )
    from ....api.routes import compare as compare_route

    columns = []
    for dest in dests:
        req = base.model_copy(deep=True)
        req.destination = dest
        req.destinations = None
        try:
            summary = await compare_route.compare_destination(req, _user=ctx.user)
            columns.append(summary)
        except Exception as e:
            logger.warning("copilot compare %s failed: %s", dest, e)
            columns.append({"destination": dest, "error": True})
    return ToolResult(
        ok=True,
        summary=f"Compared {', '.join(dests)}.",
        data={"columns": columns},
        follow_up=(
            "Compare these destinations from the columns above (cost, flight, hotel, "
            "weather, visa, ease). Be opinionated about trade-offs; label estimated "
            "costs; don't declare a winner on budget alone."
        ),
    )


async def import_from_link(ctx: ToolCtx, args: dict) -> ToolResult:
    from ...chat_agent import import_link_request

    url = str(args.get("url") or "")
    resolved = import_link_request(url) or (
        url if url.lower().startswith(("http://", "https://")) else None
    )
    if not resolved:
        return ToolResult(
            ok=False, summary="That doesn't look like a link I can import."
        )
    return ToolResult(
        ok=True,
        summary="Open it in Plan from a link.",
        data={"url": resolved},
        extra_events=[
            {
                "type": "import_link",
                "url": resolved,
                "href": f"/?import={quote(resolved, safe='')}",
            }
        ],
        follow_up=(
            "Tell them you can pull every place from that link \u2014 open it in Plan "
            "from a link, review the places on a map, then plan the days around them."
        ),
    )
