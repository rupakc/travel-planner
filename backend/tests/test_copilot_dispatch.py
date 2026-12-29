"""Co-pilot v2 dispatch: propose, confirm round-trip, cost accounting (§2.5, §9)."""

import json

from app.agents.chat_agent import ChatAgent
from app.agents.copilot import confirm

USER = {"id": 7, "username": "trav"}
CAPS = {"tools": True, "confirm": True, "chips_v2": True}
SEARCH = {
    "flights": {
        "results": [{"airline": "ANA", "price_usd": 820, "outbound": {"stops": 0}}]
    },
    "hotels": {"results": [{"name": "Park Hotel", "price_per_night_usd": 180}]},
}


def _agent():
    from app.core.config import settings

    return ChatAgent(agents_dir=settings.agents_dir)


def _fake_generate(tool=None, args=None, scope="in_scope"):
    async def gen(messages, **kwargs):
        label = kwargs.get("label", "")

        class R:
            text = ""

        if label == "copilot-scope":
            R.text = scope
        elif label == "copilot-select-tool":
            R.text = json.dumps({"tool": tool, "args": args or {}, "reason": "t"})
        elif label == "chat-suggestions":
            R.text = json.dumps(["Add food tours", "Best areas to stay?"])
        else:
            R.text = "{}"
        return R()

    return gen


async def _fake_stream(messages, **kwargs):
    yield "Done — here you go."


async def _collect(agen):
    return [json.loads(c) async for c in agen]


async def _run(agent, msg, action=None, tool=None, args=None, scope="in_scope"):
    from unittest.mock import patch

    with (
        patch("app.core.llm.generate", _fake_generate(tool, args, scope)),
        patch("app.core.llm.stream", _fake_stream),
    ):
        return await _collect(
            agent.stream(
                [{"role": "user", "content": msg}],
                selections={},
                search_results=SEARCH,
                client_capabilities=CAPS,
                user=USER,
                action=action,
            )
        )


async def test_read_only_tool_flow():
    events = await _run(_agent(), "what's in my plan?", tool="list_my_plan")
    types = [e["type"] for e in events]
    assert "tool_proposed" in types
    assert "tool_result" in types
    assert types.index("tool_proposed") < types.index("tool_result")
    assert types[-1] == "done"
    assert not any(e["type"] == "confirm_required" for e in events)
    tp = next(e for e in events if e["type"] == "tool_proposed")
    assert tp["side_effect"] is False


async def test_side_effect_proposes_and_mutates_nothing():
    events = await _run(
        _agent(), "add the ANA flight", tool="add_to_plan", args={"ref": "F1"}
    )
    types = [e["type"] for e in events]
    assert "confirm_required" in types
    assert not any(e["type"] == "plan_action" for e in events)  # nothing mutated
    cr = next(e for e in events if e["type"] == "confirm_required")
    assert cr["confirm_token"]
    assert cr["tool"] == "add_to_plan"
    chips = next(e for e in events if e["type"] == "chips")
    assert any(c.get("kind") == "action" and c.get("confirm") for c in chips["chips"])


async def test_confirmed_side_effect_mutates_with_valid_token():
    token = confirm.mint(USER["id"], "add_to_plan", {"ref": "F1"})
    action = {"tool": "add_to_plan", "args": {"ref": "F1"}, "confirm_token": token}
    events = await _run(_agent(), "yes", action=action)
    types = [e["type"] for e in events]
    assert "tool_result" in types
    assert "plan_action" in types  # also emits plan_action for legacy logic
    pa = next(e for e in events if e["type"] == "plan_action")
    assert pa.get("field") == "flight"
    assert (pa.get("data") or {}).get("airline") == "ANA"


async def test_forged_token_mutates_nothing():
    action = {
        "tool": "add_to_plan",
        "args": {"ref": "F1"},
        "confirm_token": "bogus.token",
    }
    events = await _run(_agent(), "yes", action=action)
    types = [e["type"] for e in events]
    assert "plan_action" not in types
    assert "tool_result" not in types
    assert types[-1] == "done"


async def test_expired_token_mutates_nothing():
    token = confirm.mint(USER["id"], "add_to_plan", {"ref": "F1"}, ttl=-1)
    action = {"tool": "add_to_plan", "args": {"ref": "F1"}, "confirm_token": token}
    events = await _run(_agent(), "yes", action=action)
    assert "plan_action" not in [e["type"] for e in events]


async def test_unit_costing_tool_checks_accounting_before_work(monkeypatch):
    # compare_destinations costs a unit → dispatch must run _full_plan_refusal
    # first; over-limit yields a friendly delta and no tool_result.
    agent = _agent()
    monkeypatch.setattr(
        agent,
        "_full_plan_refusal",
        lambda: [
            json.dumps({"type": "delta", "text": "limit"}),
            json.dumps({"type": "done"}),
        ],
    )
    token = confirm.mint(
        USER["id"], "compare_destinations", {"destinations": ["Tokyo", "Osaka"]}
    )
    action = {
        "tool": "compare_destinations",
        "args": {"destinations": ["Tokyo", "Osaka"]},
        "confirm_token": token,
    }
    events = await _run(agent, "compare them", action=action)
    types = [e["type"] for e in events]
    assert "tool_result" not in types
    assert any(e.get("text") == "limit" for e in events if e["type"] == "delta")


async def test_update_preferences_confirm_text_is_readable_not_raw_dict():
    events = await _run(
        _agent(),
        "set my interests to food and history",
        tool="update_preferences",
        args={"changes": {"interests": ["food", "history"]}},
    )
    cr = next(e for e in events if e["type"] == "confirm_required")
    assert "interests: food, history" in cr["confirm_text"]
    assert "{" not in cr["confirm_text"]  # never a raw dict/JSON


async def test_invalid_args_falls_through_to_conversation():
    # add_to_plan with a wrong-typed arg → tool dropped → conversational answer.
    events = await _run(_agent(), "add it", tool="add_to_plan", args={"ref": 123})
    types = [e["type"] for e in events]
    # No tool_proposed (dropped before emitting), a normal delta answer instead.
    assert "tool_proposed" not in types
    assert "delta" in types
