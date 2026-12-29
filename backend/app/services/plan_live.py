"""In-process live layer for collaborative plan editing: a tiny pub/sub plus
presence, feeding the ``GET /api/plans/{id}/events`` SSE stream.

Production runs **one** uvicorn worker (see docs/Architecture), so plain
module-level dicts are a correct, zero-dependency fan-out: every open stream
for a plan lives in this process. If the app is ever run with >1 worker, live
updates and presence simply scope to each worker — saves stay correct because
persistence and the optimistic-version check live in SQLite, not here.

FastAPI runs the plans routes as **sync** functions, i.e. on a threadpool
thread, while the SSE generators run on the event loop. Publishing therefore
hops back onto the loop with ``call_soon_threadsafe`` so the ``asyncio.Queue``
of each subscriber is only ever touched from the loop thread.
"""

from __future__ import annotations

import asyncio
import time

# plan_id -> set of per-subscriber queues
_subscribers: dict[int, set[asyncio.Queue]] = {}
# plan_id -> {username: {"role": str, "editing": bool, "at": monotonic}}
_presence: dict[int, dict[str, dict]] = {}
_loop: asyncio.AbstractEventLoop | None = None

PRESENCE_TTL = 45.0  # seconds a heartbeat keeps someone "present"
MAX_QUEUE = 64  # per subscriber; a slow client drops old events, never blocks


def set_loop(loop: asyncio.AbstractEventLoop | None) -> None:
    """Record the event loop at startup so :func:`publish` can be called from
    the sync route threadpool safely."""
    global _loop
    _loop = loop


def subscribe(plan_id: int) -> asyncio.Queue:
    q: asyncio.Queue = asyncio.Queue(maxsize=MAX_QUEUE)
    _subscribers.setdefault(plan_id, set()).add(q)
    return q


def unsubscribe(plan_id: int, q: asyncio.Queue) -> None:
    subs = _subscribers.get(plan_id)
    if subs:
        subs.discard(q)
        if not subs:
            _subscribers.pop(plan_id, None)


def has_subscribers(plan_id: int) -> bool:
    return bool(_subscribers.get(plan_id))


def publish(plan_id: int, event: dict) -> None:
    """Fan ``event`` out to every open stream for the plan. Safe to call from
    any thread; never raises and never blocks."""
    subs = _subscribers.get(plan_id)
    if not subs:
        return
    queues = list(subs)

    def deliver() -> None:
        for q in queues:
            try:
                q.put_nowait(event)
            except asyncio.QueueFull:  # slow consumer: drop the oldest, keep it live
                try:
                    q.get_nowait()
                    q.put_nowait(event)
                except Exception:  # noqa: BLE001
                    pass

    loop = _loop
    if loop is not None:
        try:
            loop.call_soon_threadsafe(deliver)
            return
        except RuntimeError:  # loop closed (shutdown) — fall through
            pass
    deliver()


# ── Presence ────────────────────────────────────────────────────────────────


def _prune(plan_id: int, now: float) -> dict[str, dict]:
    people = _presence.get(plan_id)
    if not people:
        return {}
    live = {u: p for u, p in people.items() if now - p["at"] <= PRESENCE_TTL}
    if live:
        _presence[plan_id] = live
    else:
        _presence.pop(plan_id, None)
    return live


def touch_presence(plan_id: int, username: str, role: str, editing: bool) -> list[dict]:
    """Mark someone present (heartbeat). Returns the current viewer list and
    broadcasts it to the plan's streams."""
    now = time.monotonic()
    people = _presence.setdefault(plan_id, {})
    people[username] = {"role": role, "editing": bool(editing), "at": now}
    return _broadcast_presence(plan_id, now)


def drop_presence(plan_id: int, username: str) -> list[dict]:
    now = time.monotonic()
    people = _presence.get(plan_id)
    if people and username in people:
        del people[username]
        if not people:
            _presence.pop(plan_id, None)
    return _broadcast_presence(plan_id, now)


def presence_snapshot(plan_id: int) -> list[dict]:
    live = _prune(plan_id, time.monotonic())
    return [
        {"username": u, "role": p["role"], "editing": p["editing"]}
        for u, p in sorted(live.items())
    ]


def present_usernames(plan_id: int) -> set[str]:
    """Who is viewing the plan right now — used to skip change-notifications
    for people who are already watching it live."""
    return set(_prune(plan_id, time.monotonic()).keys())


def _broadcast_presence(plan_id: int, now: float) -> list[dict]:
    live = _prune(plan_id, now)
    viewers = [
        {"username": u, "role": p["role"], "editing": p["editing"]}
        for u, p in sorted(live.items())
    ]
    publish(plan_id, {"type": "presence", "viewers": viewers})
    return viewers


def publish_plan_updated(
    plan_id: int, *, version: int, by: str, changed: list[str]
) -> None:
    publish(
        plan_id,
        {"type": "plan_updated", "version": version, "by": by, "sections": changed},
    )


def publish_votes_updated(plan_id: int, *, by: str) -> None:
    publish(plan_id, {"type": "votes_updated", "by": by})


def reset() -> None:
    """Drop all state — for tests."""
    _subscribers.clear()
    _presence.clear()
