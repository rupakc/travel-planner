"""BaseAgent.execute_cached: memoise a model call on its exact inputs
(agent name, prompt, locale, resolved trip guidance). Same inputs -> the
answer the shared cache already holds, same 30-min TTL as the whole-run
cache. Errors are never cached, and deep copies keep a caller's mutation
from corrupting the cache.
"""

import copy
from types import SimpleNamespace

import pytest

from app.agents.base_agent import BaseAgent
from app.core.cache import get_cache


@pytest.fixture(autouse=True)
def _clear():
    get_cache().clear()
    yield
    get_cache().clear()


class _FakeAgent(BaseAgent):
    def __init__(self, name="place_facts", payload=None):
        super().__init__(SimpleNamespace(name=name, system_prompt="sys"))
        self.calls = 0
        self.payload = payload if payload is not None else {"facts": ["a"]}

    async def execute(self, prompt, locale=None, trip_context=None):
        self.calls += 1
        return copy.deepcopy(self.payload)


async def test_identical_inputs_hit_cache():
    a = _FakeAgent()
    r1 = await a.execute_cached("P", locale="en")
    r2 = await a.execute_cached("P", locale="en")
    assert a.calls == 1
    assert r1 == r2 == {"facts": ["a"]}


async def test_different_prompt_or_locale_miss():
    a = _FakeAgent()
    await a.execute_cached("P", locale="en")
    await a.execute_cached("Q", locale="en")
    await a.execute_cached("P", locale="es")
    assert a.calls == 3


async def test_errors_are_not_cached():
    a = _FakeAgent(payload={"error": "boom"})
    await a.execute_cached("P")
    await a.execute_cached("P")
    assert a.calls == 2


async def test_caller_mutation_does_not_corrupt_cache():
    a = _FakeAgent()
    r1 = await a.execute_cached("P")
    r1["facts"].append("MUTATED")
    r2 = await a.execute_cached("P")
    assert a.calls == 1
    assert r2 == {"facts": ["a"]}


async def test_two_agents_same_prompt_do_not_collide():
    a = _FakeAgent(name="place_facts", payload={"x": 1})
    b = _FakeAgent(name="emergency_card", payload={"y": 2})
    ra = await a.execute_cached("P")
    rb = await b.execute_cached("P")
    assert ra == {"x": 1} and rb == {"y": 2}
    assert a.calls == 1 and b.calls == 1
