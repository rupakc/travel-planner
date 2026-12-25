import json
import logging
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from ...agents.chat_agent import ChatAgent
from ...core.auth import get_current_user
from ...core.config import settings
from ...core.json_guard import CleanText, JsonObject
from ...core.rate_limit import caller_key
from ...core.sse import guarded_stream
from ...db.preferences_db import get_preferences
from ...db.taste_db import derive_taste_context

router = APIRouter()

logger = logging.getLogger(__name__)


# The newest message: as much text as "plan from a link" takes when pasted
MAX_MESSAGE_CHARS = 20_000
# Older turns: the agent reads the last 50, so a long chat keeps working
MAX_HISTORY = 60


class ChatMessage(BaseModel):
    role: str = Field(max_length=32)  # "user" or "assistant"
    content: CleanText


class CopilotAction(BaseModel):
    """A tapped co-pilot ACTION / confirm chip (co-pilot v2). Present only when
    the user accepted a side-effect tool: the server verifies the token before
    any mutation (agents/copilot/confirm.py)."""

    tool: str = Field(max_length=64)
    args: JsonObject = {}
    confirm_token: str | None = Field(None, max_length=512)


class ChatRequest(BaseModel):
    messages: list[ChatMessage]
    selections: JsonObject = {}
    search_results: JsonObject = {}
    session_context: JsonObject = {}
    locale: Literal["en", "es", "de", "fr", "hi", "zh", "bn"] | None = None
    # An explicit co-pilot action (e.g. "itinerary_qa" for the timeline
    # Swap / Why-here pills) so it is answered about the existing itinerary
    # instead of being mis-routed into a full re-plan. Free-form + optional for
    # forward-compatibility; the agent only acts on values it knows.
    intent: str | None = Field(None, max_length=64)
    # ── Co-pilot v2 (additive, all optional; absent ⇒ v1 behaviour) ──
    # Where the traveller is and what they are looking at (never the URL).
    page_context: JsonObject | None = None
    # What THIS client can render (tools / confirm / chips_v2). Absent ⇒ no
    # tools offered, so a new backend + old SPA stays byte-identical to today.
    client_capabilities: JsonObject | None = None
    # A tapped ACTION/confirm chip; verified server-side before any mutation.
    action: CopilotAction | None = None


def _bounded_history(messages: list[ChatMessage]) -> list[dict]:
    """The turns the agent reads: the newest MAX_HISTORY, older ones cut to
    MAX_MESSAGE_CHARS. A newest message over that is refused, never cut: an
    answer to half a question would look like an answer to all of it."""
    if messages and len(messages[-1].content) > MAX_MESSAGE_CHARS:
        raise HTTPException(
            status_code=422,
            detail="That message is too long. Please keep it under "
            f"{MAX_MESSAGE_CHARS:,} characters.",
        )
    return [
        {"role": m.role, "content": m.content[:MAX_MESSAGE_CHARS]}
        for m in messages[-MAX_HISTORY:]
    ]


@router.post("/chat")
async def chat(
    request: ChatRequest,
    http_request: Request,
    user: dict = Depends(get_current_user),
):
    """Stream a conversational travel planning response.

    The route itself costs one ``chat`` token; the agent also takes one
    ``search`` token (same caller key) when it starts a full trip plan.
    """
    messages = _bounded_history(request.messages)
    prefs = get_preferences(user["username"])
    try:
        taste = derive_taste_context(user["username"])
    except Exception:
        taste = None
    agent = ChatAgent(agents_dir=settings.agents_dir)

    async def generate():
        # An uncaught exception here would silently truncate the SSE stream —
        # the user would see a blank reply. Always close with error + done.
        try:
            async for chunk in agent.stream(
                messages,
                preferences=prefs,
                selections=request.selections,
                search_results=request.search_results,
                session_context=request.session_context,
                taste_context=taste,
                rate_limit_key=caller_key(http_request, user),
                locale=request.locale,
                intent=request.intent,
                page_context=request.page_context,
                client_capabilities=request.client_capabilities,
                action=request.action.model_dump() if request.action else None,
                user=user,
            ):
                yield f"data: {chunk}\n\n"
        except Exception as e:
            logger.exception("Chat stream failed")
            fallback = {
                "type": "delta",
                "text": (
                    "Sorry — something went wrong while answering that. "
                    "Please try again."
                ),
            }
            yield f"data: {json.dumps(fallback)}\n\n"
            yield f"data: {json.dumps({'type': 'error', 'text': str(e)})}\n\n"
            yield f"data: {json.dumps({'type': 'done'})}\n\n"

    # Keepalives while agents think; agents cancelled if the client leaves
    return StreamingResponse(
        guarded_stream(generate(), keepalive=settings.sse_keepalive_seconds),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
