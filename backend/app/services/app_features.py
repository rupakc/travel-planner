"""Feature-knowledge manifest for the Trip Co-pilot (requirement 2).

Single source of truth: ``app/data/app_features.json`` (hand-curated, validated
by ``tests/test_app_features.py``). Consumed SERVER-SIDE only by the co-pilot's
``explain_feature`` tool, so web and Android get identical how-to guidance with
no client copy to drift.

``find_features`` is a cheap keyword/substring match — no LLM, no network. The
``explain_feature`` tool then passes the matched feature's ``steps``/``where`` to
the model as the ONLY permitted source: the model answers only from those steps
and never invents how a feature works (the never-invent-data rule for guidance).
"""

from __future__ import annotations

import json
import logging
import re
from functools import lru_cache
from pathlib import Path

logger = logging.getLogger(__name__)

_DATA = Path(__file__).resolve().parent.parent / "data" / "app_features.json"

# Short, common words that would match everything and add no signal.
_STOP = {
    "the",
    "a",
    "an",
    "to",
    "of",
    "in",
    "on",
    "for",
    "and",
    "or",
    "my",
    "me",
    "how",
    "do",
    "i",
    "can",
    "is",
    "it",
    "what",
    "with",
    "use",
    "using",
    "app",
    "trip",
    "travel",
    "you",
    "this",
    "that",
    "add",
    "get",
    "see",
    "show",
}

_WORD = re.compile(r"[a-z0-9]+")


@lru_cache(maxsize=1)
def _manifest() -> dict:
    try:
        return json.loads(_DATA.read_text(encoding="utf-8"))
    except Exception as e:  # pragma: no cover - a corrupt manifest must not 500
        logger.error("app_features.json unreadable: %s", e)
        return {"version": 0, "features": []}


def all_features() -> list[dict]:
    feats = _manifest().get("features")
    return list(feats) if isinstance(feats, list) else []


def feature_by_id(fid: str) -> dict | None:
    return next((f for f in all_features() if f.get("id") == fid), None)


def _haystack(feature: dict) -> str:
    parts = [
        str(feature.get("title") or ""),
        str(feature.get("summary") or ""),
        str(feature.get("area") or ""),
    ]
    parts += [str(k) for k in (feature.get("keywords") or [])]
    return " ".join(parts).lower()


def _score(feature: dict, terms: list[str], raw: str) -> int:
    hay = _haystack(feature)
    kws = [str(k).lower() for k in (feature.get("keywords") or [])]
    score = 0
    # A keyword phrase appearing verbatim in the query is the strongest signal.
    for kw in kws:
        if kw and kw in raw:
            score += 5
    for term in terms:
        if term in kws:
            score += 3
        elif term in hay:
            score += 1
    return score


def find_features(query: str, locale: str | None = None, limit: int = 3) -> list[dict]:
    """Features most relevant to ``query`` (best first; empty when none match).

    ``locale`` is accepted for forward-compat with a future per-language overlay
    (``app_features.<lang>.json``); v1 copy is English and ``locale`` is unused.
    """
    raw = (query or "").lower()
    terms = [t for t in _WORD.findall(raw) if t not in _STOP and len(t) > 1]
    scored = []
    for feature in all_features():
        s = _score(feature, terms, raw)
        if s > 0:
            scored.append((s, feature))
    scored.sort(key=lambda pair: pair[0], reverse=True)
    return [f for _, f in scored[: max(1, limit)]]
