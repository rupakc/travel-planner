"""Checks for free-form JSON objects clients send and the app stores.

Typed fields are checked by their Pydantic models. A plan's ``search_data`` and
``selections`` are open dicts, so they need their own rules: whatever is
accepted must be possible to send back as JSON, and what is already stored must
always load.
"""

import json
import logging
import math
import re
from typing import Annotated, Any

from pydantic import BeforeValidator

logger = logging.getLogger(__name__)

# Real plans nest about 12 levels; the encoder gives up in the hundreds.
MAX_DEPTH = 60
_SURROGATE = re.compile("[\ud800-\udfff]")
_ESCAPED_SURROGATE = re.compile(r"\\u[dD][89a-fA-F]")


def clean_text(text: str) -> str:
    """Text that can always be encoded: half an emoji (a lone surrogate, as
    left by cutting a string in JavaScript) becomes U+FFFD."""
    return _SURROGATE.sub("\ufffd", text) if _SURROGATE.search(text) else text


def _walk(value: Any, depth: int, strict: bool) -> Any:
    if isinstance(value, str):
        return clean_text(value)
    if isinstance(value, float) and not math.isfinite(value):
        if strict:
            raise ValueError("numbers must be finite")
        return None
    if isinstance(value, dict | list):
        if depth >= MAX_DEPTH:
            if strict:
                raise ValueError(f"nested more than {MAX_DEPTH} levels deep")
            return None
        if isinstance(value, list):
            return [_walk(v, depth + 1, strict) for v in value]
        return {
            clean_text(k) if isinstance(k, str) else k: _walk(v, depth + 1, strict)
            for k, v in value.items()
        }
    return value


def check_json(value: Any) -> Any:
    """``value`` ready to store: text cleaned; ValueError for a number JSON
    can't carry (NaN, Infinity) or nesting past MAX_DEPTH."""
    return _walk(value, 0, strict=True)


def load_json_object(raw: str | None, *, what: str = "row") -> dict:
    """A stored JSON object, always usable: values that can't be sent as JSON
    become null, and text that isn't a JSON object becomes ``{}``. Logged, so a
    bad row is found without failing the request that met it."""
    try:
        value = json.loads(raw or "{}", parse_constant=lambda _: None)
    except (ValueError, RecursionError):
        logger.warning("Unreadable JSON in %s", what)
        return {}
    if not isinstance(value, dict):
        logger.warning("Expected a JSON object in %s", what)
        return {}
    # Only text with these marks can need repair; most rows skip the walk.
    if (
        _ESCAPED_SURROGATE.search(raw or "")
        or (raw or "").count("[") + (raw or "").count("{") > MAX_DEPTH
    ):
        value = _walk(value, 0, strict=False)
    return value


JsonObject = Annotated[dict, BeforeValidator(check_json)]
CleanText = Annotated[
    str, BeforeValidator(lambda v: clean_text(v) if isinstance(v, str) else v)
]
