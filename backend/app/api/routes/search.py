import asyncio
import json
import logging
from collections.abc import AsyncIterator, Callable

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse

from ...agents.orchestrator import TravelOrchestrator
from ...core.auth import get_optional_user
from ...core.cache import get_cache, request_digest
from ...core.config import settings
from ...core.sse import guarded_stream
from ...db.preferences_db import get_preferences
from ...db.taste_db import derive_taste_context
from ...schemas.request import TravelSearchRequest
from ...services.party import apply_spending_style

logger = logging.getLogger(__name__)

router = APIRouter()


def get_orchestrator() -> TravelOrchestrator:
    return TravelOrchestrator(agents_dir=settings.agents_dir)


# Searches running right now, by cache key. A second identical search that
# arrives while the first is still streaming waits for it and replays the
# cached events (identical output), instead of running the orchestrator again.
_inflight: dict[str, asyncio.Event] = {}


async def _cached_or_singleflight(
    cache,
    cache_key: str,
    make_stream: Callable[[], AsyncIterator[str]],
) -> AsyncIterator[str]:
    """Yield ``cache_key``'s cached events if present; otherwise run
    ``make_stream()`` once — streaming its chunks and caching them when the
    run is complete and error-free. A concurrent identical request that
    arrives while a leader is still streaming waits for the leader and then
    replays from cache. If the leader produced nothing cacheable (error or
    early end), a waiter re-checks and competes to lead the next run — so N
    waiters behind a failed leader re-run one at a time rather than all at
    once; each one past the first replays the eventual success from cache.
    (A single waiter behind a failed leader still pays the wait before running
    itself: that serial cost is inherent to de-duplicating — the common case,
    a successful leader, lets every waiter replay instantly.) Keepalive
    comments are streamed but never cached.
    """
    # Resolve to either a cache replay or leadership of a fresh run.
    while True:
        cached = cache.get(cache_key)
        if cached is not None:
            for chunk in cached:
                yield chunk
            return
        # Claim leadership (or find the current leader) with no await between
        # the check and the set, so it is atomic under asyncio's
        # single-threaded scheduler.
        leader = _inflight.get(cache_key)
        if leader is None:
            event = asyncio.Event()
            _inflight[cache_key] = event
            break  # we lead this run
        # A leader is in flight: wait for it, then loop to re-check the cache
        # and, on a miss, compete to lead the next run ourselves.
        await leader.wait()

    collected: list[str] = []
    try:
        async for chunk in make_stream():
            if not chunk.startswith(": "):  # don't cache keepalive comments
                collected.append(chunk)
            yield chunk
        if _is_cacheable_run(collected):
            cache[cache_key] = collected
        else:
            logger.warning(
                "Search run had errored sections or ended early — not cached"
            )
    finally:
        event.set()
        if _inflight.get(cache_key) is event:
            del _inflight[cache_key]


def _is_cacheable_run(events: list[str]) -> bool:
    """Only fully-successful, complete runs may be cached and replayed."""
    saw_done = False
    for chunk in events:
        if not chunk.startswith("data: "):
            continue
        try:
            event = json.loads(chunk[len("data: ") :].strip())
        except (ValueError, TypeError):
            continue
        if event.get("type") == "done":
            saw_done = True
        data = event.get("data")
        if isinstance(data, dict) and data.get("error"):
            return False
    return saw_done


def _apply_taste_context(request: TravelSearchRequest, user: dict | None) -> None:
    """Overwrite taste_context from the user's Taste Graph (never trust client)."""
    request.taste_context = derive_taste_context(user["username"]) if user else None


def _apply_spending_style(request: TravelSearchRequest, user: dict | None) -> None:
    """Overwrite spending_style from the user's saved Preferences (never trust
    the client). It is a hint, set only when the request carries no budget."""
    if user is None:
        request.spending_style = None
        return
    try:
        preferences = get_preferences(user["username"])
    except Exception:
        logger.warning("spending style: preferences could not be read")
        preferences = None
    apply_spending_style(request, preferences)


@router.post("/search")
async def search(
    request: TravelSearchRequest,
    user: dict | None = Depends(get_optional_user),
):
    """Stream travel planning results; cache full event sequence for 30 min."""
    _apply_taste_context(request, user)
    _apply_spending_style(request, user)
    cache_key = "search:" + request_digest(request)
    cache = get_cache()

    async def generate():
        # The orchestrator is constructed lazily (only on the leader path),
        # so cache hits and followers never pay for it. NEVER cache a run
        # containing failures — a cached error sequence would be replayed
        # verbatim for 30 minutes, so one transient failure would keep
        # "failing" on every retry long after the cause is gone
        # (_is_cacheable_run, enforced inside the helper).
        async for chunk in _cached_or_singleflight(
            cache, cache_key, lambda: get_orchestrator().stream_run(request)
        ):
            yield chunk

    # Keepalives while agents think; agents cancelled if the client leaves
    return StreamingResponse(
        guarded_stream(generate(), keepalive=settings.sse_keepalive_seconds),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.post("/search/sync")
async def search_sync(
    request: TravelSearchRequest,
    user: dict | None = Depends(get_optional_user),
):
    """Non-streaming search that waits for all results. For testing."""
    _apply_taste_context(request, user)
    _apply_spending_style(request, user)
    orchestrator = get_orchestrator()
    result = await orchestrator.run(request)
    return result
