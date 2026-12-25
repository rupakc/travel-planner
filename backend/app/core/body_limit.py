"""Refuse oversized request bodies before the app reads them.

Every request has a small default limit. The few routes with larger real
payloads (a plan, the chat's search results, screenshots) have a rule of their
own; most of those also need a valid sign-in before anything past the default
is read. Bodies past the default share one memory budget, so several large
uploads at once wait their turn instead of filling the server.

Pure ASGI, so it sees the body as it streams: a declared Content-Length over
the limit is refused at once, and a body without one (chunked) is counted as
it arrives and refused once it passes the limit. Accepted bodies are replayed
to the app unchanged.
"""

import json
import re
from collections.abc import Sequence
from dataclasses import dataclass

from fastapi import HTTPException

from .auth import decode_token

KB = 1024
MB = 1024 * 1024
DEFAULT_MAX_BYTES = 256 * KB
DEFAULT_MESSAGE = "That request is too big."
# Bytes of larger-than-default bodies held at once, across all requests
LARGE_BODY_BUDGET = 64 * MB
_BODY_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


@dataclass(frozen=True)
class BodyRule:
    """``path`` is a regex matched from the start of the request path."""

    path: str
    max_bytes: int
    message: str = DEFAULT_MESSAGE
    error_code: str | None = None
    # Past the default limit, the caller must be signed in
    signed_in: bool = True


class BodySizeLimits:
    def __init__(
        self,
        app,
        *,
        rules: Sequence[BodyRule] = (),
        default_max: int = DEFAULT_MAX_BYTES,
        budget: int = LARGE_BODY_BUDGET,
    ) -> None:
        self.app = app
        self.rules = [(re.compile(r.path), r) for r in rules]
        self.default = BodyRule("", default_max, signed_in=False)
        self.default_max = default_max
        self.budget = budget
        self.held = 0  # single event loop: plain arithmetic is enough

    def _rule(self, path: str) -> BodyRule:
        return next((r for rx, r in self.rules if rx.match(path)), self.default)

    @staticmethod
    async def _refuse(
        send, status: int, detail: str, code: str | None = None, headers=()
    ) -> None:
        payload = {"detail": detail}
        if code:
            payload["error_code"] = code
        body = json.dumps(payload).encode()
        await send(
            {
                "type": "http.response.start",
                "status": status,
                "headers": [
                    (b"content-type", b"application/json"),
                    (b"content-length", str(len(body)).encode()),
                    *headers,
                ],
            }
        )
        await send({"type": "http.response.body", "body": body})

    @staticmethod
    def _sign_in_problem(headers: dict[bytes, bytes]) -> str | None:
        """Why the request has no usable access token, or None when it has."""
        scheme, _, token = (
            headers.get(b"authorization", b"").decode("latin-1").partition(" ")
        )
        if scheme.lower() != "bearer" or not token.strip():
            return "Not authenticated"
        try:
            decode_token(token.strip())
        except HTTPException as exc:
            return str(exc.detail)
        return None

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["method"] not in _BODY_METHODS:
            return await self.app(scope, receive, send)
        rule = self._rule(scope["path"])
        headers = dict(scope.get("headers") or [])
        try:
            declared = int(headers.get(b"content-length", b"0") or 0)
        except ValueError:
            declared = 0
        if declared > rule.max_bytes:
            return await self._refuse(send, 413, rule.message, rule.error_code)

        def problem() -> str | None:
            return self._sign_in_problem(headers) if rule.signed_in else None

        large = declared > self.default_max
        if large and (why := problem()):
            return await self._refuse(
                send, 401, why, headers=[(b"www-authenticate", b"Bearer")]
            )

        chunks: list[bytes] = []
        total = reserved = 0
        try:
            while True:
                message = await receive()
                if message["type"] == "http.disconnect":
                    return
                chunk = message.get("body", b"")
                total += len(chunk)
                if total > rule.max_bytes:
                    return await self._refuse(send, 413, rule.message, rule.error_code)
                if total > self.default_max:
                    if not large:  # undeclared (chunked): the same check, now
                        large = True
                        if why := problem():
                            return await self._refuse(
                                send,
                                401,
                                why,
                                headers=[(b"www-authenticate", b"Bearer")],
                            )
                    if self.held + total - reserved > self.budget:
                        return await self._refuse(
                            send,
                            503,
                            "We're handling a lot of uploads right now. "
                            "Please try again in a few seconds.",
                            headers=[(b"retry-after", b"5")],
                        )
                    self.held += total - reserved
                    reserved = total
                if chunk:
                    chunks.append(chunk)
                if not message.get("more_body"):
                    break

            chunks.reverse()
            ended = False

            async def replay():
                nonlocal ended
                if chunks:
                    body = chunks.pop()
                    return {
                        "type": "http.request",
                        "body": body,
                        "more_body": bool(chunks),
                    }
                if not ended and total == 0:
                    ended = True
                    return {"type": "http.request", "body": b"", "more_body": False}
                return await receive()

            return await self.app(scope, replay, send)
        finally:
            self.held -= reserved
