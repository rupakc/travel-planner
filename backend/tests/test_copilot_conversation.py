"""Co-pilot v2: a plain conversational answer ends with tappable follow-up
QUESTION chips (requirement 6) — never dashed/plain-text follow-ups in prose."""

import json
from unittest.mock import patch

from app.agents.chat_agent import ChatAgent

USER = {"id": 7, "username": "trav"}
CAPS = {"tools": True, "confirm": True, "chips_v2": True}
SESSION = {
    "destination": "Tokyo",
    "departure_date": "2026-04-01",
    "return_date": "2026-04-08",
}

_FOLLOWUPS = ["What neighbourhood should I stay in?", "Is the metro easy to use?"]


def _agent():
    from app.core.config import settings

    return ChatAgent(agents_dir=settings.agents_dir)


def _fake_generate(tool=None, scope="in_scope"):
    async def gen(messages, **kwargs):
        label = kwargs.get("label", "")

        class R:
            text = ""

        if label == "copilot-scope":
            R.text = scope
        elif label == "copilot-select-tool":
            R.text = json.dumps({"tool": tool, "args": {}, "reason": "t"})
        elif label == "copilot-followups":
            R.text = json.dumps(_FOLLOWUPS)
        elif label == "chat-routing":
            R.text = "knowledge"
        else:
            R.text = "{}"
        return R()

    return gen


async def _fake_stream(messages, **kwargs):
    # The model answers cleanly, with NO dashed follow-up lines in its prose.
    yield "Tipping is not expected in Japan — great service is simply the norm."


async def _run(msg, caps=CAPS, session=None):
    agent = _agent()
    with (
        patch("app.core.llm.generate", _fake_generate()),
        patch("app.core.llm.stream", _fake_stream),
    ):
        events = []
        async for chunk in agent.stream(
            [{"role": "user", "content": msg}],
            selections={},
            search_results={},
            session_context=session or SESSION,
            client_capabilities=caps,
            user=USER,
        ):
            events.append(json.loads(chunk))
        return events


async def test_conversational_answer_emits_question_chips():
    events = await _run("what is the tipping culture like?")
    types = [e["type"] for e in events]
    assert "delta" in types
    assert "chips" in types
    chips = next(e for e in events if e["type"] == "chips")["chips"]
    assert chips, "expected non-empty follow-up chips"
    assert all(c["kind"] == "question" for c in chips)
    assert [c["label"] for c in chips] == _FOLLOWUPS
    # Each question chip is tappable: carries a prompt to re-send.
    assert all(c.get("prompt") for c in chips)
    # Chips land before the terminal done.
    assert types.index("chips") < len(types) - 1
    assert types[-1] == "done"


async def test_answer_prose_has_no_dashed_followup_lines():
    events = await _run("what is the tipping culture like?")
    prose = "".join(e.get("text", "") for e in events if e["type"] == "delta")
    for line in prose.splitlines():
        assert not line.lstrip().startswith(("—", "– ", "- ")), (
            f"follow-ups must be chips, not dashed prose: {line!r}"
        )


async def test_old_spa_without_capabilities_gets_no_chips_event():
    # v1 client (no client_capabilities) must stay byte-identical: no chips event.
    events = await _run("what is the tipping culture like?", caps=None)
    assert "chips" not in [e["type"] for e in events]
