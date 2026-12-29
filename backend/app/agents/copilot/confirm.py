"""Confirm tokens for side-effect co-pilot tools (frozen \u00a72.5).

A side-effect tool is never executed without a valid token. The token is an
HMAC over ``{uid, tool, canonical_args_hash, exp}`` keyed by the app's
``JWT_SECRET_KEY`` \u2014 the same secret already trusted for auth, so a token cannot
be forged by injected context (which never sees the secret) and cannot be
replayed for a different user, a different tool, or different arguments.

Pure and dependency-light: ``hmac``/``hashlib``/``json`` + the settings secret.
No DB, no network, no LLM.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time

from ...core.config import settings

_TTL_SECONDS = 600  # 10 minutes (frozen)


def _secret() -> bytes:
    return (settings.jwt_secret_key or "").encode("utf-8")


def args_hash(args: dict | None) -> str:
    """A stable hash of the proposed args, independent of key order/whitespace."""
    canonical = json.dumps(
        args or {}, sort_keys=True, separators=(",", ":"), default=str
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def mint(uid, tool: str, args: dict | None, ttl: int = _TTL_SECONDS) -> str:
    """A confirm token for ``(uid, tool, args)`` valid for ``ttl`` seconds."""
    exp = int(time.time()) + int(ttl)
    payload = {
        "uid": "" if uid is None else str(uid),
        "tool": tool,
        "ah": args_hash(args),
        "exp": exp,
    }
    body = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    body_b64 = _b64(body.encode("utf-8"))
    sig = hmac.new(_secret(), body_b64.encode("ascii"), hashlib.sha256).digest()
    return f"{body_b64}.{_b64(sig)}"


def verify(token: str | None, uid, tool: str, args: dict | None) -> tuple[bool, str]:
    """``(ok, reason)``. ``reason`` is ``ok``/``malformed``/``bad_signature``/
    ``expired``/``uid_mismatch``/``tool_mismatch``/``args_mismatch``. The caller
    turns any failure into a refusal delta and performs NO mutation."""
    if not token or "." not in token:
        return False, "malformed"
    body_b64, sig_b64 = token.split(".", 1)
    expected = hmac.new(_secret(), body_b64.encode("ascii"), hashlib.sha256).digest()
    try:
        given = base64.urlsafe_b64decode(sig_b64 + "=" * (-len(sig_b64) % 4))
    except Exception:
        return False, "malformed"
    if not hmac.compare_digest(expected, given):
        return False, "bad_signature"
    try:
        body = base64.urlsafe_b64decode(body_b64 + "=" * (-len(body_b64) % 4))
        payload = json.loads(body)
    except Exception:
        return False, "malformed"
    if int(payload.get("exp", 0)) < int(time.time()):
        return False, "expired"
    if payload.get("uid") != ("" if uid is None else str(uid)):
        return False, "uid_mismatch"
    if payload.get("tool") != tool:
        return False, "tool_mismatch"
    if payload.get("ah") != args_hash(args):
        return False, "args_mismatch"
    return True, "ok"
