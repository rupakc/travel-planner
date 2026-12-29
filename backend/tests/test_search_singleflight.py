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


async def test_followers_rededupe_after_failed_leader():
    # When a leader produces nothing cacheable and several followers are
    # parked, exactly one should re-run; the rest dedupe behind that re-run
    # and replay its cache, instead of each launching its own orchestration.
    # The re-run blocks mid-flight (release2) so followers would interleave if
    # they did not re-dedupe.
    calls = 0
    started1 = asyncio.Event()
    release1 = asyncio.Event()
    release2 = asyncio.Event()

    async def make_stream():
        nonlocal calls
        calls += 1
        if calls == 1:
            started1.set()
            await release1.wait()
            yield _ev({"type": "flights", "data": {"results": [1]}})  # incomplete
        else:
            await release2.wait()  # hold the re-run so a 2nd follower could race
            for chunk in _complete_run():
                yield chunk

    leader = asyncio.create_task(_drain("search:f", make_stream))
    await started1.wait()
    f1 = asyncio.create_task(_drain("search:f", make_stream))
    f2 = asyncio.create_task(_drain("search:f", make_stream))
    await asyncio.sleep(0.05)  # both followers park on the leader
    release1.set()  # leader finishes uncacheable
    await asyncio.sleep(0.05)  # one follower re-runs (parks on release2); other decides
    release2.set()
    outs = await asyncio.gather(leader, f1, f2)

    # Exactly ONE follower re-ran (calls == 2): leader + one re-run. Without
    # re-dedup both followers would have launched (calls == 3).
    assert calls == 2
    assert get_cache().get("search:f") == _complete_run()
    assert outs.count(_complete_run()) == 2  # both followers got the result
