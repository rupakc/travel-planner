import json
import logging
from typing import Literal

from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from ...agents.chat_agent import ChatAgent
from ...core.auth import get_current_user
from ...core.config import settings
from ...core.rate_limit import caller_key
from ...core.sse import guarded_stream
from ...db.preferences_db import get_preferences
from ...db.taste_db import derive_taste_context

router = APIRouter()

logger = logging.getLogger(__name__)


class ChatMessage(BaseModel):
    role: str  # "user" or "assistant"
    content: str


class ChatRequest(BaseModel):
    messages: list[ChatMessage]
    selections: dict = {}
    search_results: dict = {}
    session_context: dict = {}
    locale: Literal["en", "es", "de", "fr", "hi", "zh", "bn"] | None = None
    # An explicit co-pilot action (e.g. "itinerary_qa" for the timeline
    # Swap / Why-here pills) so it is answered about the existing itinerary
    # instead of being mis-routed into a full re-plan. Free-form + optional for
    # forward-compatibility; the agent only acts on values it knows.
    intent: str | None = None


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
    prefs = get_preferences(user["username"])
    try:
        taste = derive_taste_context(user["username"])
    except Exception:
        taste = None
    agent = ChatAgent(agents_dir=settings.agents_dir)
    messages = [{"role": m.role, "content": m.content} for m in request.messages]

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
