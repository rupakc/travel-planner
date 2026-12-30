import asyncio
import copy
import hashlib
import json
import logging
import re

from ..core import llm
from ..core.cache import get_cache
from ..services.name_match import (
    STOP_WORDS,
    distinctive_words,
    match_score,
    min_matches,
)
from .loader import AgentDefinition
from .trip_context import TripGuidance, has_trip_settings, resolve_trip_context

logger = logging.getLogger(__name__)

_MAX_RETRIES = 4
# Multi-city responses (per-city coverage quotas x 3 cities) can exceed 8192
# output tokens; a truncated response is unparseable JSON and the whole
# section "fails". Both providers support far larger outputs — cap generously.
_MAX_TOKENS = 16384

# All specialist agents fire at once when a search starts. A burst of 12
# concurrent large-output calls trips org rate limits (429/529) and every
# section fails together. The semaphore smooths the burst; the SSE stream
# already renders sections as they finish, so queueing is invisible.
_semaphore: asyncio.Semaphore | None = None


def _get_semaphore() -> asyncio.Semaphore:
    global _semaphore
    if _semaphore is None:
        from ..core.config import settings

        _semaphore = asyncio.Semaphore(
            getattr(settings, "agent_max_concurrency", 6) or 6
        )
    return _semaphore


# A video read holds the model for up to import_video_timeout_s (~240s). Routed
# through its own tiny gate so a long video hold can never starve the 6-slot
# agent semaphore that every search burst shares on the single-worker VM.
_VIDEO_CONCURRENCY = 2
_video_semaphore: asyncio.Semaphore | None = None


def _get_video_semaphore() -> asyncio.Semaphore:
    global _video_semaphore
    if _video_semaphore is None:
        _video_semaphore = asyncio.Semaphore(_VIDEO_CONCURRENCY)
    return _video_semaphore


class _NullGate:
    """A no-op async gate. The video path acquires the real video semaphore
    itself with a bounded wait (so a slot it can't get in time falls back to
    the caption path instead of hanging), then passes this to ``execute`` so
    the model call is not gated a second time."""

    async def __aenter__(self) -> "_NullGate":
        return self

    async def __aexit__(self, *exc) -> bool:
        return False


_NULL_GATE = _NullGate()


_LANGUAGE_NAMES = {
    "es": "Spanish",
    "de": "German",
    "fr": "French",
    "hi": "Hindi",
    "zh": "Simplified Chinese",
    "bn": "Bengali",
}


def language_instruction(locale: str | None) -> str:
    """System-prompt suffix asking for human-readable text in the user's
    language. Empty for ``None``/``en`` so English prompts are unchanged.
    Names stay as in English output: enrichment, verification and price
    lookups key on them."""
    name = _LANGUAGE_NAMES.get(locale or "")
    if not name:
        return ""
    return (
        f"Write every human-readable text value in {name}. Keep JSON keys, "
        "enum values, codes, URLs, prices, currency codes, dates and names of "
        "places, venues, hotels, restaurants, tours, events and airlines "
        "exactly as you would in English output."
    )


def locale_kw(request) -> dict:
    """``execute()`` kwargs for ``request``: the UI language and the trip
    settings (``trip_context``: trip type, carbon dial and targets, selected
    optimizations — resolved per agent by ``execute``). Empty for an
    English/absent locale with default trip settings, so those calls are
    exactly ``execute(prompt)``."""
    kw: dict = {}
    loc = getattr(request, "locale", None)
    if loc and loc != "en":
        kw["locale"] = loc
    if has_trip_settings(request):
        kw["trip_context"] = TripGuidance(request)
    return kw


def with_language(system: str, locale: str | None) -> str:
    extra = language_instruction(locale)
    return f"{system}\n\n{extra}" if extra else system


def with_trip_guidance(system: str, guidance: str | None) -> str:
    """``system`` plus the trip-settings guidance (unchanged for ``None``)."""
    return f"{system}\n\n{guidance}" if guidance else system


class BaseAgent:
    def __init__(self, definition: AgentDefinition):
        self.definition = definition

    @property
    def agent_name(self) -> str:
        """The agent's name from its definition ("" when it has none)."""
        return str(getattr(self.definition, "name", "") or "")

    def trip_guidance(self, trip_context) -> str | None:
        """``execute``'s ``trip_context`` resolved for this agent."""
        return resolve_trip_context(trip_context, self.agent_name)

    async def execute(
        self,
        prompt: str | list[dict],
        locale: str | None = None,
        trip_context: "TripGuidance | str | None" = None,
        *,
        timeout: float | None = None,
        max_attempts: int | None = None,
        gate: "asyncio.Semaphore | None" = None,
    ) -> dict:
        """Execute the agent with one model call per attempt (``core.llm``,
        JSON output) and return parsed JSON.

        ``prompt`` is the user message: a string, or a list of content blocks
        (text and base64 image blocks for vision). ``trip_context`` (from
        ``locale_kw``) adds this agent's trip-settings guidance to the system
        prompt; ``None`` leaves the prompt unchanged.

        ``timeout`` bounds each model call (passed to ``llm.generate``).
        ``max_attempts`` overrides the default retry count (the video path caps
        it at 1 — a 240s call retried 4× would run ~16 min). ``gate`` runs the
        call behind a different concurrency semaphore than the shared agent one
        (the video path uses its own small gate)."""
        attempts = max_attempts if max_attempts is not None else _MAX_RETRIES
        semaphore = gate if gate is not None else _get_semaphore()
        guidance = self.trip_guidance(trip_context)
        compact_nudge = ""
        for attempt in range(1, attempts + 1):
            try:
                system = (
                    self.definition.system_prompt
                    + "\n\nReturn ONLY valid JSON. No prose, no tool calls, no markdown."
                    + compact_nudge
                )
                system = with_trip_guidance(system, guidance)
                system = with_language(system, locale)
                async with semaphore:
                    response = await llm.generate(
                        [{"role": "user", "content": prompt}],
                        role="agent",
                        system=system,
                        max_tokens=_MAX_TOKENS,
                        json_output=True,
                        label=self.definition.name,
                        timeout=timeout,
                    )
                result_text = response.text
            except Exception as e:
                if isinstance(e, llm.LLMError) and e.user_facing:
                    # Spend cap / billing off: retrying can't help
                    return e.as_result()
                # Rate limits and overloads need real backoff, not 0.5s bursts
                is_capacity = isinstance(e, llm.LLMError) and e.retryable
                logger.warning(
                    f"Agent {self.definition.name} attempt {attempt}/{attempts} "
                    f"failed: {e}"
                )
                if attempt < attempts:
                    await asyncio.sleep(
                        min(2**attempt, 10) if is_capacity else 2 * attempt
                    )
                    continue
                return {"error": str(e)}

            if response.truncated:
                # Truncated output = unparseable JSON. Ask for a tighter
                # response instead of burning retries on the same failure.
                logger.warning(
                    f"Agent {self.definition.name} attempt {attempt}/{attempts} "
                    f"hit the output-token cap — retrying with compact instruction"
                )
                compact_nudge = (
                    "\nIMPORTANT: your previous response was cut off for being "
                    "too long. Be compact: shorter descriptions, omit optional "
                    "fields, keep every list to the stated minimum count."
                )
                if attempt < attempts:
                    continue

            parsed = self._parse_json(result_text)
            if parsed:
                return parsed

            logger.warning(
                f"Agent {self.definition.name} attempt {attempt}/{attempts} "
                f"returned empty/unparseable result: {result_text[:200]}"
            )
            if attempt < attempts:
                await asyncio.sleep(1)
                continue

        return {
            "error": f"Agent returned no parseable result after {attempts} attempts"
        }

    async def execute_cached(
        self,
        prompt: str | list[dict],
        locale: str | None = None,
        trip_context: "TripGuidance | str | None" = None,
    ) -> dict:
        """Like :meth:`execute`, but memoised on the exact model inputs.

        The model's output is a function only of this agent's static system
        prompt (identified by ``agent_name``), the user ``prompt``, the
        ``locale`` language instruction and the resolved trip guidance — so a
        request with identical values returns the answer the shared cache
        already holds, at the same 30-min TTL as the whole-run search cache
        (no new staleness window). Only complete, error-free results are
        cached, and every stored and returned value is a deep copy, so a
        caller that mutates the result (e.g. a later merge step) can never
        corrupt the cache. Use only where :meth:`execute` is called with a
        string ``prompt`` and no other model inputs — the stable,
        static-backed agents whose answers do not depend on live data.
        """
        guidance = self.trip_guidance(trip_context)
        key = (
            "agentcall:"
            + hashlib.md5(
                json.dumps(
                    [self.agent_name, prompt, locale or "", guidance or ""],
                    sort_keys=True,
                    default=str,
                ).encode(),
                usedforsecurity=False,
            ).hexdigest()
        )
        cache = get_cache()
        hit = cache.get(key)
        if hit is not None:
            return copy.deepcopy(hit)
        # Forward only the inputs actually supplied, so execute() is called
        # exactly as it would be without the cache (locale_kw omits defaults).
        kwargs: dict = {}
        if locale is not None:
            kwargs["locale"] = locale
        if trip_context is not None:
            kwargs["trip_context"] = trip_context
        result = await self.execute(prompt, **kwargs)
        if isinstance(result, dict) and not result.get("error"):
            cache[key] = copy.deepcopy(result)
        return result

    def _parse_json(self, text: str) -> dict:
        """Parse JSON from agent output with 3 fallback strategies."""
        if not text:
            return {}

        # Strategy 1: Direct parse
        try:
            return json.loads(text.strip())
        except json.JSONDecodeError:
            pass

        # Strategy 2: Extract JSON code block
        match = re.search(r"```(?:json)?\s*\n?(.*?)\n?```", text, re.DOTALL)
        if match:
            try:
                return json.loads(match.group(1).strip())
            except json.JSONDecodeError:
                pass

        # Strategy 3: Find first {...} block
        match = re.search(r"\{.*\}", text, re.DOTALL)
        if match:
            try:
                return json.loads(match.group(0))
            except json.JSONDecodeError:
                pass

        logger.warning(
            f"Agent {self.definition.name} could not parse JSON from output: {text[:200]}"
        )
        return {}


class ToolAgent(BaseAgent):
    """Agent that generates results via the model, then can enrich URLs separately.

    execute() returns the fast model result immediately.
    enrich() runs web searches for real URLs — called in the background by
    the orchestrator AFTER the initial result has been streamed.
    """

    async def enrich(self, data: dict) -> dict:
        """Run URL enrichment on already-returned data. Called by orchestrator."""
        if data.get("error"):
            return data
        return await self._enrich_urls(data)

    async def _enrich_urls(self, data: dict) -> dict:
        """Override in subclasses to search for real URLs."""
        return data


class _URLSearchMixin:
    """Shared logic for searching real URLs via web search."""

    _JUNK_DOMAINS = {
        "bing.com/aclick",
        "googleadservices.com",
        "ad.doubleclick.net",
        "wikipedia.org",
        "pinterest.com",
        "pinterest.co",
        "tiktok.com",
        "youtube.com",
        "youtu.be",
        "facebook.com",
        "instagram.com",
        "twitter.com",
        "x.com",
        "reddit.com",
        "quora.com",
        "medium.com",
        "amazon.com",
        "ebay.com",
    }

    @classmethod
    def _is_clean_url(cls, url: str) -> bool:
        if not url or not url.startswith("http"):
            return False
        if url.endswith(".pdf"):
            return False
        return not any(d in url for d in cls._JUNK_DOMAINS)

    _STOP_WORDS = STOP_WORDS

    @staticmethod
    async def _search_url(
        query: str, match_name: str = "", exclude_words: tuple[str, ...] = ()
    ) -> str | None:
        """Search and return the best matching URL.

        Matching uses word overlap on distinctive words (common/stop words
        filtered out). Requires >=50% of distinctive name words to appear
        in the result title, with a floor of 2 absolute matches.
        """
        from .web_tools import execute_tool

        result = await execute_tool("web_search", {"query": query})
        lines = result.split("\n")
        pairs = []
        i = 0
        while i < len(lines):
            title = url = ""
            if lines[i].startswith("Title: "):
                title = lines[i][7:].strip().lower()
            if i + 1 < len(lines) and lines[i + 1].startswith("URL: "):
                url = lines[i + 1][5:].strip()
            if title and _URLSearchMixin._is_clean_url(url):
                pairs.append((title, url))
            i += 1

        if not pairs:
            return None

        if not match_name:
            return pairs[0][1]

        # Shared with the activity/place resolvers (services.name_match).
        # ``exclude_words`` (e.g. destination tokens) never count as
        # distinctive; a name with nothing distinctive left cannot match.
        name_words = distinctive_words(match_name, exclude_words)
        if not name_words:
            return None
        needed = min_matches(name_words)

        best_url = None
        best_score = 0
        for title, url in pairs:
            score = match_score(name_words, title)
            if score > best_score:
                best_score = score
                best_url = url

        if best_url and best_score >= needed:
            return best_url

        # Fallback: check URL path for distinctive name words
        for _title, url in pairs:
            if match_score(name_words, url) >= needed:
                return url

        # No good match found — return None so caller can try alternatives
        return None

    @staticmethod
    async def _batch_search(query: str) -> list[tuple[str, str]]:
        """Run a single search and return list of (title, url) pairs."""
        from .web_tools import execute_tool

        result = await execute_tool("web_search", {"query": query})
        pairs = []
        lines = result.split("\n")
        i = 0
        while i < len(lines):
            title = url = ""
            if lines[i].startswith("Title: "):
                title = lines[i][7:].strip().lower()
            if i + 1 < len(lines) and lines[i + 1].startswith("URL: "):
                url = lines[i + 1][5:].strip()
            if title and _URLSearchMixin._is_clean_url(url):
                pairs.append((title, url))
            i += 1
        return pairs


def strip_link_verified(data: dict) -> dict:
    """Drop model-supplied evidence flags — only URL enrichment may set them."""
    results = data.get("results") if isinstance(data, dict) else None
    if isinstance(results, list):
        for item in results:
            if isinstance(item, dict):
                item.pop("link_verified", None)
                item.pop("link_checked", None)
    return data
