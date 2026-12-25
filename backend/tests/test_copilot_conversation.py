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


# The model DISOBEYS the "no inline follow-ups" prompt rule: it appends a
# trailing block of dashed follow-up questions. The backend must strip them.
_DASHED_CHUNKS = [
    "Tipping is not expected in Japan",
    " — great service is simply the norm.",
    "\n\n",
    "— Would you like neighbourhood ideas?\n",
    "— Should I suggest a food tour?",
]


async def _fake_stream(messages, **kwargs):
    for part in _DASHED_CHUNKS:
        yield part


async def _fake_error_stream(messages, **kwargs):
    # A failed model call: the conversational path yields a sorry delta + error.
    yield "Sorry — I ran into a temporary problem answering that. Please try again."
    raise RuntimeError("boom")


async def _run(msg, caps=CAPS, session=None, stream=_fake_stream):
    agent = _agent()
    with (
        patch("app.core.llm.generate", _fake_generate()),
        patch("app.core.llm.stream", stream),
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


async def test_dashed_followups_are_stripped_from_the_streamed_prose():
    # The model wrote a trailing dashed block; the defensive strip removes it so
    # it never renders alongside the chips.
    events = await _run("what is the tipping culture like?")
    prose = "".join(e.get("text", "") for e in events if e["type"] == "delta")
    assert "Tipping is not expected in Japan" in prose  # real content kept
    assert "great service is simply the norm" in prose
    for line in prose.splitlines():
        assert not line.lstrip().startswith(("—", "– ", "- ")), (
            f"follow-ups must be chips, not dashed prose: {line!r}"
        )
    assert "neighbourhood ideas" not in prose  # the dashed question is gone
    assert "food tour" not in prose
    # The follow-ups still reach the user — as tappable chips.
    assert "chips" in [e["type"] for e in events]


async def test_error_reply_gets_no_followup_chips():
    # A failed model call: no chips (they'd be grounded on an error message).
    events = await _run("what is the tipping culture like?", stream=_fake_error_stream)
    types = [e["type"] for e in events]
    assert "chips" not in types
    assert types[-1] == "done"


async def test_old_spa_without_capabilities_keeps_dashed_prose_and_no_chips():
    # v1 client (no client_capabilities) must stay byte-identical: no chips event,
    # and the dashed follow-ups pass through untouched (its own client parses them).
    events = await _run("what is the tipping culture like?", caps=None)
    assert "chips" not in [e["type"] for e in events]
    prose = "".join(e.get("text", "") for e in events if e["type"] == "delta")
    assert "— Would you like neighbourhood ideas?" in prose


# ── _TrailingFollowupStripper unit tests (pure, no model) ───────────────────

from app.agents.chat_agent import _TrailingFollowupStripper  # noqa: E402


def _strip_all(chunks):
    s = _TrailingFollowupStripper()
    out = "".join(s.feed(c) for c in chunks)
    tail, stripped = s.finish()
    return out + tail, stripped


def test_stripper_drops_a_trailing_dashed_question_block():
    text, stripped = _strip_all(["Great city.\n\n", "— What dates?\n— Who's coming?"])
    assert stripped is True
    # The blank separator line is dropped with the trailing block.
    assert text == "Great city.\n"


def test_stripper_keeps_a_single_line_answer_with_no_followups():
    # A one-paragraph answer (no newline) must stream live, not be held back.
    s = _TrailingFollowupStripper()
    assert s.feed("Tipping is ") == "Tipping is "
    assert s.feed("not expected.") == "not expected."
    tail, stripped = s.finish()
    assert tail == "" and stripped is False


def test_stripper_keeps_mid_answer_questions_followed_by_content():
    text, stripped = _strip_all(
        ["Options:\n", "- Cheap?\n", "- Fancy?\n", "Pick whichever suits you."]
    )
    assert stripped is False
    assert text == "Options:\n- Cheap?\n- Fancy?\nPick whichever suits you."


def test_stripper_keeps_a_trailing_non_question_bulleted_list():
    # A legitimate trailing list (no "?") is content, never a follow-up block.
    text, stripped = _strip_all(["Stay in:\n", "- Shibuya\n", "- Shinjuku"])
    assert stripped is False
    assert text == "Stay in:\n- Shibuya\n- Shinjuku"


def test_stripper_drops_bare_offer_question_trailer():
    text, stripped = _strip_all(["Here's the plan.\n", "Would you like me to book it?"])
    assert stripped is True
    assert text == "Here's the plan.\n"
