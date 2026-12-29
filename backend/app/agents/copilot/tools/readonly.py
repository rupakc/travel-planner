"""Read-only co-pilot tools (no confirmation; run immediately)."""

from __future__ import annotations

from ....services import app_features, copilot_context, trip_cost
from ..registry import ToolCtx, ToolResult


def _itinerary(ctx: ToolCtx) -> dict | None:
    itin = (ctx.search_results or {}).get("itinerary")
    if isinstance(itin, dict) and itin.get("days"):
        return itin
    # Fall back to the trip's saved plan when nothing is on screen.
    trip = ctx.trip or {}
    plan = _load_plan(ctx, trip.get("id"))
    if plan:
        sd = plan.get("search_data") or {}
        sel = plan.get("selections") or {}
        for src in (sel.get("itinerary"), sd.get("itinerary")):
            if isinstance(src, dict) and src.get("days"):
                return src
    return None


def _load_plan(ctx: ToolCtx, plan_id) -> dict | None:
    if not plan_id or not ctx.user:
        return None
    try:
        from ....db.plans_db import get_plan

        plan = get_plan(int(plan_id))
    except Exception:
        return None
    if plan and plan.get("username") == ctx.user.get("username"):
        return plan
    return None


async def explain_feature(ctx: ToolCtx, args: dict) -> ToolResult:
    query = str(args.get("query") or "")
    if not query and ctx.messages:
        query = ctx.messages[-1].get("content") or ""
    feats = app_features.find_features(query, ctx.locale)
    if not feats:
        return ToolResult(
            ok=True,
            summary="No matching feature.",
            data={"features": []},
            follow_up=(
                "No app feature matched. Say briefly that you're not certain how "
                "that specific thing works, and point the traveller to where "
                "features live (Search, Results sections, My Plan, Alerts, "
                "Preferences). Do NOT invent steps."
            ),
        )
    trimmed = [
        {
            "title": f.get("title"),
            "summary": f.get("summary"),
            "steps": f.get("steps"),
            "where": f.get("where"),
            "related_tool": f.get("related_tool"),
        }
        for f in feats
    ]
    return ToolResult(
        ok=True,
        summary=trimmed[0]["title"] or "",
        data={"features": trimmed},
        follow_up=(
            "Answer ONLY from the feature steps in the tool result above. Give the "
            "steps plainly in your own warm voice; if several features matched, "
            "cover the most relevant. Never invent a step that isn't listed."
        ),
    )


async def summarize_itinerary(ctx: ToolCtx, args: dict) -> ToolResult:
    itin = _itinerary(ctx)
    summary = ctx.agent._summarize_itinerary(itin) if itin else ""
    if not summary:
        return ToolResult(
            ok=False,
            summary="No itinerary is available yet.",
            follow_up=(
                "There is no day-by-day itinerary yet. Say so briefly and offer to "
                "plan one if the traveller gives a destination and dates."
            ),
        )
    return ToolResult(
        ok=True,
        summary="Here is the current itinerary.",
        data={"summary": summary},
        follow_up="Summarize the itinerary above warmly; keep it tight, by day.",
    )


async def explain_section(ctx: ToolCtx, args: dict) -> ToolResult:
    section = str(args.get("section") or ctx.page_context.get("active_section") or "")
    data = (ctx.search_results or {}).get(section)
    if not section or data is None:
        return ToolResult(
            ok=False,
            summary=f"No loaded data for '{section}'.",
            follow_up=(
                "That section isn't loaded yet. Explain what it covers in general "
                "and how to load it (run a search), without inventing specifics."
            ),
        )
    lines = copilot_context._section_lines(ctx.agent, section, data)
    return ToolResult(
        ok=True,
        summary=f"Summary of the {section} section.",
        data={"section": section, "items": lines},
        follow_up=(
            f"Summarize and explain the {section} section from the lines above. "
            "Point out the standouts and trade-offs; label estimates; the app gives "
            "the budget verdict, so never say a plan 'fits' the budget."
        ),
    )


async def answer_itinerary_qa(ctx: ToolCtx, args: dict) -> ToolResult:
    itin = _itinerary(ctx)
    summary = ctx.agent._summarize_itinerary(itin) if itin else ""
    return ToolResult(
        ok=True,
        summary="Answering about the current itinerary.",
        data={"summary": summary},
        follow_up=(
            "## The traveller's current itinerary\n"
            + (summary or "No day-by-day itinerary is available yet.")
            + "\n\nAnswer the user's question about THIS itinerary (why an item is "
            "placed in its slot, or a better alternative for a slot). Ground it in "
            "pacing, nearby stops, the day's theme, typical hours, weather and the "
            "traveller's interests. A few sentences; do NOT rebuild the whole "
            "itinerary, and never invent prices, hours as fact, or bookings."
        ),
    )


def _results_items(ctx: ToolCtx, section: str) -> list[dict]:
    return ctx.agent._result_items(ctx.search_results, section)


async def filter_results(ctx: ToolCtx, args: dict) -> ToolResult:
    section = str(args.get("section") or ctx.page_context.get("active_section") or "")
    items = _results_items(ctx, section)
    if not items:
        return ToolResult(
            ok=False, summary=f"No loaded {section or 'results'} to filter."
        )
    max_price = args.get("max_price_usd")
    sort = str(args.get("sort") or "").lower()
    limit = args.get("limit")

    def price(it: dict):
        return (
            it.get("price_usd")
            or it.get("total_price_usd")
            or it.get("price_per_night_usd")
        )

    out = list(items)
    if isinstance(max_price, (int, float)) and not isinstance(max_price, bool):
        out = [i for i in out if (price(i) or float("inf")) <= max_price]
    if "price" in sort or "cheap" in sort:
        out.sort(key=lambda i: price(i) if price(i) is not None else float("inf"))
    elif "rating" in sort or "best" in sort or "top" in sort:
        out.sort(
            key=lambda i: (
                i.get("rating") or i.get("review_score") or i.get("star_rating") or 0
            ),
            reverse=True,
        )
    if isinstance(limit, int) and limit > 0:
        out = out[:limit]
    else:
        out = out[:8]
    lines = [
        copilot_context._section_lines(ctx.agent, section, {"results": [i]})[0]
        for i in out
        if copilot_context._section_lines(ctx.agent, section, {"results": [i]})
    ]
    return ToolResult(
        ok=True,
        summary=f"{len(out)} {section} match.",
        data={"section": section, "items": lines, "count": len(out)},
        follow_up=(
            f"Present these filtered {section} from the loaded results (no new "
            "search was run). Label estimates; don't say a plan fits the budget."
        ),
    )


async def list_my_plan(ctx: ToolCtx, args: dict) -> ToolResult:
    summary = ctx.agent._summarize_selections(ctx.selections or {})
    return ToolResult(
        ok=True,
        summary="Here's what's in your plan.",
        data={"summary": summary},
        follow_up="Summarize My Plan from the lines above, warmly and briefly.",
    )


async def compute_cost(ctx: ToolCtx, args: dict) -> ToolResult:
    crit = ctx.page_context.get("search_criteria") or {}
    req = {
        "selections": ctx.selections or {},
        "num_travelers": crit.get("num_travelers")
        or ctx.session_context.get("num_travelers"),
        "budget_usd": crit.get("budget_usd") or ctx.session_context.get("budget_usd"),
        "destinations": crit.get("destinations")
        or ctx.session_context.get("destinations"),
        "destination": crit.get("destination")
        or ctx.session_context.get("destination"),
        "departure_date": crit.get("departure_date")
        or ctx.session_context.get("departure_date"),
        "return_date": crit.get("return_date")
        or ctx.session_context.get("return_date"),
    }
    try:
        cost = trip_cost.compute(req)
    except Exception:
        return ToolResult(ok=False, summary="Couldn't price the plan right now.")
    return ToolResult(
        ok=True,
        summary="Here's the plan cost.",
        data=cost,
        follow_up=(
            "State the plan cost from the ledger above. A missing price is unknown "
            "and listed, never counted as $0; totals on AI-written prices say 'by "
            "estimates'. The app gives the budget verdict \u2014 never say the plan "
            "'fits' or is 'under' budget yourself, and never promise a saving."
        ),
    )


async def preview_best_value(ctx: ToolCtx, args: dict) -> ToolResult:
    actions = ctx.agent._auto_build_plan(ctx.search_results or {})
    if not actions:
        return ToolResult(ok=False, summary="No results yet to build a package from.")
    labels: list[str] = []
    for a in actions:
        data = a.get("data") or {}
        name = (
            data.get("airline")
            or data.get("name")
            or data.get("provider")
            or data.get("activity")
            or data.get("title")
        )
        if name:
            labels.append(ctx.agent._clean(str(name), 60))
    return ToolResult(
        ok=True,
        summary=f"The best-value package would be {len(labels)} items.",
        data={"items": labels[:12], "count": len(actions)},
        follow_up=(
            "Describe the best-value package from the items above WITHOUT adding it. "
            "Offer to add it if they like (that's a separate confirmed action). "
            "Label any estimated prices; don't claim it fits a budget."
        ),
        action_chips=[],
    )
