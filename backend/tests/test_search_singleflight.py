"""Singleflight: identical searches that overlap in time run the orchestrator
once; waiters replay the leader's cached events (byte-identical output). A
leader that produces nothing cacheable does not trap waiters — they run
themselves.
"""

import asyncio
import json

import pytest

from app.api.routes.search import _cached_or_singleflight
from app.core.cache import get_cache


@pytest.fixture(autouse=True)
def _clear():
    get_cache().clear()
    yield
    get_cache().clear()


def _ev(payload):
    return f"data: {json.dumps(payload)}\n\n"


def _complete_run():
    return [_ev({"type": "flights", "data": {"results": [1]}}), _ev({"type": "done"})]


async def _drain(key, make_stream):
    cache = get_cache()
    return [chunk async for chunk in _cached_or_singleflight(cache, key, make_stream)]


async def test_concurrent_identical_searches_run_once_and_match():
    calls = 0
    started = asyncio.Event()
    release = asyncio.Event()

    async def make_stream():
        nonlocal calls
        calls += 1
        started.set()
        await release.wait()  # hold the leader so a follower arrives mid-flight
        for chunk in _complete_run():
            yield chunk

    leader = asyncio.create_task(_drain("search:x", make_stream))
    await started.wait()
    follower = asyncio.create_task(_drain("search:x", make_stream))
    await asyncio.sleep(0)  # let the follower reach the in-flight wait
    release.set()
    out_leader, out_follower = await asyncio.gather(leader, follower)

    assert calls == 1
    assert out_leader == _complete_run()
    assert out_follower == out_leader


async def test_cache_hit_replays_without_running():
    get_cache()["search:y"] = _complete_run()
    calls = 0

    async def make_stream():
        nonlocal calls
        calls += 1
        for chunk in _complete_run():
            yield chunk

    out = await _drain("search:y", make_stream)
    assert calls == 0
    assert out == _complete_run()


async def test_follower_runs_itself_when_leader_result_not_cacheable():
    calls = 0
    started = asyncio.Event()
    release = asyncio.Event()

    async def make_stream():
        nonlocal calls
        calls += 1
        started.set()
        await release.wait()
        # An incomplete run (no "done") is never cacheable.
        yield _ev({"type": "flights", "data": {"results": [1]}})

    leader = asyncio.create_task(_drain("search:z", make_stream))
    await started.wait()
    follower = asyncio.create_task(_drain("search:z", make_stream))
    await asyncio.sleep(0)
    release.set()
    await asyncio.gather(leader, follower)

    # Leader's output was not cacheable, so the follower could not replay and
    # ran the orchestrator itself rather than returning nothing.
    assert calls == 2
    assert get_cache().get("search:z") is None
