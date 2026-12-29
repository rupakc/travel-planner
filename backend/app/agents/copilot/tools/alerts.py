"""Alerts / watch co-pilot tools.

Each reuses the real watch route or service (user-scoped). They are gated by the
same flags as the UI (live prices for creation, fare-watch for management), so a
server without SerpAPI never offers the create tools. Handlers are defensive:
any backend refusal (e.g. 503 no live prices) becomes a clean ok=False with the
backend's own ``detail`` text."""

from __future__ import annotations

import logging

from ..registry import ToolCtx, ToolResult

logger = logging.getLogger(__name__)


def _trip_id(ctx: ToolCtx, args: dict):
    pid = args.get("plan_id") or (ctx.trip or {}).get("id")
    return int(pid) if isinstance(pid, int) and not isinstance(pid, bool) else None


async def create_fare_watch(ctx: ToolCtx, args: dict) -> ToolResult:
    pid = _trip_id(ctx, args)
    if not pid:
        return ToolResult(
            ok=False, summary="Save the trip first, then I can watch its fare."
        )
    from ....api.routes.fare_watches import FareWatchCreate
    from ....api.routes.fare_watches import create_fare_watch as route
    from ....core.errors import ApiError

    try:
        watch = await route(FareWatchCreate(plan_id=pid), user=ctx.user)
    except ApiError as e:
        return ToolResult(ok=False, summary=e.detail)
    except Exception as e:
        return ToolResult(
            ok=False, summary=_detail(e, "I couldn't start the fare watch just now.")
        )
    return ToolResult(
        ok=True,
        summary="Watching this fare \u2014 I'll alert you on a real drop.",
        data={"id": watch.get("id") if isinstance(watch, dict) else None},
        follow_up="Confirm the fare watch is on and note alerts fire only on a real drop.",
    )


async def create_price_watch(ctx: ToolCtx, args: dict) -> ToolResult:
    pid = _trip_id(ctx, args)
    kind = str(args.get("kind") or "trip")
    if kind == "trip" and not pid:
        return ToolResult(
            ok=False, summary="Save the trip first, then I can watch its price."
        )
    from ....api.routes.price_watches import PriceWatchCreate
    from ....api.routes.price_watches import create_price_watch as route
    from ....core.errors import ApiError

    try:
        body = PriceWatchCreate(kind=kind, plan_id=pid)
        watch = await route(body, user=ctx.user)
    except ApiError as e:
        return ToolResult(ok=False, summary=e.detail)
    except Exception as e:
        return ToolResult(
            ok=False,
            summary=_detail(
                e,
                "I couldn't start that price watch from here \u2014 try the Alerts page.",
            ),
        )
    return ToolResult(
        ok=True,
        summary="Watching this price for drops.",
        data={"id": watch.get("id") if isinstance(watch, dict) else None},
        follow_up="Confirm the price watch is on; estimated prices never alert.",
    )


async def quick_watch(ctx: ToolCtx, args: dict) -> ToolResult:
    pid = _trip_id(ctx, args)
    kind = str(args.get("kind") or "trip")
    title = ctx.session_context.get("destination") or "your trip"
    from ....api.routes.alerts import QuickWatchBody
    from ....api.routes.alerts import quick_watch as route
    from ....core.errors import ApiError

    try:
        body = QuickWatchBody(
            kind=kind, title=str(title)[:120], spec={}, plan_id=pid, surface="chat"
        )
        watch = route(body, user=ctx.user)
    except ApiError as e:
        return ToolResult(ok=False, summary=e.detail)
    except Exception as e:
        return ToolResult(
            ok=False,
            summary=_detail(
                e, "I couldn't set up that watch from here \u2014 try the Alerts page."
            ),
        )
    return ToolResult(
        ok=True,
        summary="Started a price watch.",
        data={"id": watch.get("id") if isinstance(watch, dict) else None},
        follow_up="Confirm the watch is set; its first check runs shortly.",
    )


async def modify_watch(ctx: ToolCtx, args: dict) -> ToolResult:
    kind = str(args.get("kind") or "fare")
    wid = args.get("watch_id")
    change = args.get("change") if isinstance(args.get("change"), dict) else {}
    if not isinstance(wid, int) or isinstance(wid, bool):
        return ToolResult(ok=False, summary="Tell me which watch to change.")
    from ....core.errors import ApiError

    try:
        if kind in ("fare", "flight"):
            from ....api.routes.fare_watches import FareWatchUpdate
            from ....api.routes.fare_watches import update_fare_watch as route

            route(wid, FareWatchUpdate(**change), user=ctx.user)
        else:
            from ....api.routes.price_watches import PriceWatchUpdate
            from ....api.routes.price_watches import update_price_watch as route

            route(wid, PriceWatchUpdate(**change), user=ctx.user)
    except ApiError as e:
        return ToolResult(ok=False, summary=e.detail)
    except Exception as e:
        return ToolResult(
            ok=False, summary=_detail(e, "I couldn't change that watch just now.")
        )
    return ToolResult(
        ok=True,
        summary="Updated the watch.",
        data={"updated": True},
        follow_up="Confirm the watch change in one line.",
    )


async def delete_watch(ctx: ToolCtx, args: dict) -> ToolResult:
    kind = str(args.get("kind") or "fare")
    wid = args.get("watch_id")
    if not isinstance(wid, int) or isinstance(wid, bool):
        return ToolResult(ok=False, summary="Tell me which watch to stop.")
    from ....core.errors import ApiError

    try:
        if kind in ("fare", "flight"):
            from ....api.routes.fare_watches import delete_fare_watch as route
        else:
            from ....api.routes.price_watches import delete_price_watch as route
        route(wid, user=ctx.user)
    except ApiError as e:
        return ToolResult(ok=False, summary=e.detail)
    except Exception as e:
        return ToolResult(
            ok=False, summary=_detail(e, "I couldn't stop that watch just now.")
        )
    return ToolResult(
        ok=True,
        summary="Stopped the watch.",
        data={"deleted": True},
        follow_up="Confirm the watch was stopped in one line.",
    )


async def update_alert_preferences(ctx: ToolCtx, args: dict) -> ToolResult:
    changes = args.get("changes")
    if not isinstance(changes, dict) or not changes:
        return ToolResult(ok=False, summary="Tell me which alert setting to change.")
    from ....api.routes.alerts import put_preferences as route
    from ....core.errors import ApiError

    try:
        route(body=changes, user=ctx.user)
    except ApiError as e:
        return ToolResult(ok=False, summary=e.detail)
    except Exception as e:
        return ToolResult(
            ok=False,
            summary=_detail(e, "I couldn't change your alert settings just now."),
        )
    return ToolResult(
        ok=True,
        summary="Updated your alert settings.",
        data={"updated": True},
        follow_up="Confirm which alert settings changed, briefly.",
    )


def _detail(exc: Exception, fallback: str) -> str:
    detail = getattr(exc, "detail", None)
    return str(detail) if detail else fallback
