"""Travel Ease (confidence) agent.

Agentic replacement for the static ``get_confidence_score`` lookup. The LLM
supplies *per-destination* judgement — the five sub-scores and location-specific
rationale — grounded in the real visa requirements produced by the visa agent.
The scoring *algorithm* is unchanged: this module reuses the exact weights,
0–100 weighted formula, grade bands, cumulative (nights-weighted) rollup and
methodology from ``static_results`` so the output contract is identical to the
static score, only better-personalised.

Flow (``run``): build prompt (trip + authoritative visa facts + per-day budget
+ static baseline as reference) → draft → self-critique pass → assemble the
contract deterministically. Any failure returns ``{"error": ...}`` so the
orchestrator keeps the Phase-0 static score.
"""

from __future__ import annotations

import logging
import re

from ..schemas.request import TravelSearchRequest
from ..services.party import budget_line as party_budget_line
from ..services.party import budget_per_person_per_day
from .base_agent import BaseAgent, locale_kw
from .loader import load_agent_definition
from .static_results import (
    _CONFIDENCE_LABELS,
    _CONFIDENCE_METHODOLOGY,
    _CONFIDENCE_WEIGHTS,
    _CONFIDENCE_WHY,
    _SUB_MAX,
    _confidence_days,
    _confidence_grade,
    _weighted_total,
    get_confidence_score,
)

logger = logging.getLogger(__name__)

# visa_type → (min, max) band the agent's visa_ease is clamped into when the
# visa specialist reports a structured requirement for the primary destination.
_VISA_BANDS: dict[str, tuple[int, int]] = {
    "visa-free": (18, 20),
    "eta": (15, 17),
    "esta": (15, 17),
    "visa-on-arrival": (14, 16),
    "e-visa": (11, 13),
    "evisa": (11, 13),
    "visa-required": (5, 8),
}


# A cost note must name an estimate, say "per person" and say that flights are
# not counted: that needs more room than the old 220 characters.
NOTE_LIMIT = 320
TIP_LIMIT = 160


def _clamp_score(value, default: int = 10) -> int:
    try:
        n = int(round(float(value)))
    except (TypeError, ValueError):
        return default
    return max(0, min(_SUB_MAX, n))


# cost_vs_budget defaults to 12 when the agent omits it, matching the static
# scorer's no-budget default (static_results._cost_sub).
_SCORE_DEFAULTS: dict[str, int] = {"cost_vs_budget": 12}


def _normalize_visa_type(visa_type: str | None) -> str | None:
    """Canonicalise a visa_type string before the band lookup so spacing /
    casing / common synonyms don't silently skip the authoritative clamp."""
    if not visa_type:
        return None
    t = visa_type.strip().lower().replace("_", "-").replace(" ", "-")
    synonyms = {
        "visafree": "visa-free",
        "visa-waiver": "visa-free",
        "visa-not-required": "visa-free",
        "evisa": "e-visa",
        "electronic-visa": "e-visa",
        "voa": "visa-on-arrival",
        "arrival-visa": "visa-on-arrival",
        "visa-required-in-advance": "visa-required",
        "visa-needed": "visa-required",
    }
    return synonyms.get(t, t)


# Marks that end a sentence wherever they stand (no space follows them in
# Chinese; the danda ends a Hindi or Bengali sentence).
_HARD_ENDS = "。！？।॥"
# A "." after one of these is an abbreviation, not the end of a sentence.
_ABBREVIATIONS = {
    "e.g",
    "i.e",
    "vs",
    "approx",
    "mr",
    "mrs",
    "ms",
    "dr",
    "st",
    "no",
    "ca",
}
_INITIALS = re.compile(r"(?:[^\W\d_]\.)*[^\W\d_]$")


def _sentence_ends(text: str) -> list[int]:
    """Index just past each sentence end in ``text``.

    "." "!" "?" end a sentence only before whitespace or the end of the text,
    and a "." does not when it closes an abbreviation ("U.S.", "e.g.", a
    single letter). "。！？" and the danda "।" end one wherever they stand.
    """
    ends = []
    for i, ch in enumerate(text):
        if ch in _HARD_ENDS:
            ends.append(i + 1)
        elif ch in ".!?" and (i + 1 == len(text) or text[i + 1].isspace()):
            if ch == ".":
                word = text[:i].rsplit(None, 1)[-1] if text[:i].strip() else ""
                word = word.lstrip("(\"'“‘")
                if word.lower() in _ABBREVIATIONS or _INITIALS.fullmatch(word):
                    continue
            ends.append(i + 1)
    return ends


def _clean_text(value, limit: int) -> str | None:
    """The model's text, at most ``limit`` characters. A longer text is cut at
    the end of its last whole sentence, never mid-sentence: half a sentence
    ("…your budget pays for") can say the opposite of the whole. With no
    sentence end inside the limit it is cut at a word and marked with "…"."""
    if not isinstance(value, str):
        return None
    text = value.strip()
    if not text or text.lower() in {"null", "none", "n/a"}:
        return None
    if len(text) <= limit:
        return text
    ends = [e for e in _sentence_ends(text) if e <= limit]
    if ends and ends[-1] >= limit // 3:
        return text[: ends[-1]].strip()
    head = text[: limit - 1]
    cut = head.rsplit(None, 1)[0] if len(head.split()) > 1 else head
    return cut.rstrip(" ,;:—-、，") + "…"


def _per_day_budget(request: TravelSearchRequest, days: int) -> float | None:
    """The budget per person and day: the destination's typical daily spend
    it is compared with is per person too."""
    return budget_per_person_per_day(request, days)


def _requested_destinations(request: TravelSearchRequest) -> list[str]:
    return (
        list(request.destinations) if request.is_multi_city else [request.destination]
    )


def _norm(name: str) -> str:
    return "".join(ch for ch in (name or "").lower() if ch.isalnum())


class TravelEaseAgent(BaseAgent):
    def __init__(self, agents_dir: str):
        super().__init__(load_agent_definition(agents_dir, "travel_ease"))

    # ── prompt building ────────────────────────────────────────────────────
    @staticmethod
    def _visa_facts(visa: dict | None) -> tuple[str, str | None]:
        """Authoritative visa summary for the prompt + the primary visa_type."""
        if not visa or visa.get("error"):
            return ("No authoritative visa data was available for this trip.", None)
        req = visa.get("requirement") or {}
        if not isinstance(req, dict) or not req:
            return ("No authoritative visa data was available for this trip.", None)
        visa_type = _normalize_visa_type(req.get("visa_type"))
        parts: list[str] = []
        if req.get("visa_type"):
            parts.append(f"visa type: {req['visa_type']}")
        if req.get("max_stay_days"):
            parts.append(f"max stay: {req['max_stay_days']} days")
        reqs = req.get("requirements")
        if isinstance(reqs, list) and reqs:
            parts.append("requirements: " + "; ".join(str(r) for r in reqs[:6]))
        if req.get("notes"):
            parts.append(f"notes: {req['notes']}")
        summary = ". ".join(parts) if parts else "visa details unspecified"
        return (summary, visa_type)

    def _build_prompt(
        self,
        request: TravelSearchRequest,
        destinations: list[str],
        days: int,
        visa_summary: str,
    ) -> str:
        per_day = _per_day_budget(request, days)
        # The budget said the one way every agent hears it, then the per-day
        # figure the cost factor compares (flights are not taken off it).
        budget_line = (
            f"Budget: {party_budget_line(request)}. Per-day budget: ~${per_day:.0f} "
            f"per person per day over {days} days, before flights (the budget "
            "must pay for the flights too)."
            if per_day
            else "Per-day budget: not provided (score cost_vs_budget 12)."
        )
        nat = (request.nationality or "unspecified").strip()
        held = []
        if getattr(request, "residence_permits", None):
            held.append("residence permits: " + ", ".join(request.residence_permits))
        if getattr(request, "existing_visas", None):
            held.append("held visas: " + ", ".join(request.existing_visas))
        held_line = ("; ".join(held)) if held else "no residence permits or held visas"
        interests = (
            ", ".join(request.interests)
            if getattr(request, "interests", None)
            else "general"
        )
        access = getattr(request, "accessibility_needs", None)
        access_line = f"\nAccessibility needs: {access}." if access else ""

        dest_lines = "\n".join(f"  - {d}" for d in destinations)
        return (
            f"Rate Travel Ease for this traveler and trip.\n\n"
            f"Traveler nationality: {nat} ({held_line}).\n"
            f"{budget_line}\n"
            f"Trip length: {days} days. Interests: {interests}.{access_line}\n\n"
            f"Destinations to score (one object each, exact names):\n{dest_lines}\n\n"
            f"AUTHORITATIVE visa facts (from the visa specialist — your visa_ease "
            f"MUST be consistent with these for the traveler's nationality):\n"
            f"  {visa_summary}\n\n"
            f"Score all five factors 0–20 for EACH destination with a specific, "
            f"location-grounded note and an optional actionable tip. Differentiate "
            f"destinations that genuinely differ. Then self-critique and correct "
            f"before returning the JSON."
        )

    def _critique_prompt(self, base_prompt: str, draft: dict) -> str:
        import json

        return (
            base_prompt
            + "\n\nA draft scoring is below. Critically review it and return a "
            "CORRECTED version in the same JSON format. Specifically check: visa_ease "
            "matches the authoritative visa facts and nationality; the five scores for "
            "each destination are genuinely differentiated by location (no copy-paste "
            "between destinations); every note is concrete and specific to that "
            "destination; cost scores match the per-day budget, and each cost note calls "
            "its figure an estimate per person, leaves flights out and gives no "
            "'fits / within / under budget' verdict; scores are consistent "
            "with their notes. Fix anything wrong. Return ONLY the corrected JSON.\n\n"
            "DRAFT:\n" + json.dumps(draft)
        )

    # ── assembly (unchanged algorithm) ──────────────────────────────────────
    @staticmethod
    def _entry(dest_display: str, agent_subs: dict, visa_clamp: tuple | None) -> dict:
        sub_scores: dict[str, dict] = {}
        raw: dict[str, int] = {}
        for key in _CONFIDENCE_WEIGHTS:
            s = agent_subs.get(key) if isinstance(agent_subs, dict) else None
            s = s if isinstance(s, dict) else {}
            score = _clamp_score(s.get("score"), default=_SCORE_DEFAULTS.get(key, 10))
            if key == "visa_ease" and visa_clamp:
                lo, hi = visa_clamp
                score = max(lo, min(hi, score))
            raw[key] = score
            sub_scores[key] = {
                "score": score,
                "max": _SUB_MAX,
                "weight": _CONFIDENCE_WEIGHTS[key],
                "label": _CONFIDENCE_LABELS[key],
                "note": _clean_text(s.get("note"), NOTE_LIMIT),
                "tip": _clean_text(s.get("tip"), TIP_LIMIT),
                "why": _CONFIDENCE_WHY[key],
            }
        total = _weighted_total(raw)
        return {
            "destination": dest_display,
            "known": True,
            "total": total,
            "grade": _confidence_grade(total),
            "sub_scores": sub_scores,
        }

    def _assemble(
        self,
        request: TravelSearchRequest,
        destinations: list[str],
        parsed: dict,
        visa_type: str | None,
        baseline: dict | None,
    ) -> dict | None:
        # Ordered agent entries + name index. Positional fallback (below) covers
        # the common case where the model lightly reformats a destination name
        # ("Tokyo" vs "Tokyo, Japan") — without it the whole agentic result would
        # be silently discarded in favour of the static baseline.
        agent_list: list[dict] = [
            item.get("sub_scores") or {}
            for item in (parsed.get("destinations") or [])
            if isinstance(item, dict)
        ]
        by_name: dict[str, dict] = {}
        for item in parsed.get("destinations") or []:
            if isinstance(item, dict) and item.get("destination"):
                by_name[_norm(item["destination"])] = item.get("sub_scores") or {}
        baseline_by_name: dict[str, dict] = {}
        for entry in (baseline or {}).get("destinations") or []:
            baseline_by_name[_norm(entry["destination"])] = entry

        stays = request.city_stays if request.is_multi_city else None
        nights_weighted = bool(
            request.is_multi_city and request.destination_nights and stays
        )

        # Positional match is trustworthy only when the agent returned exactly as
        # many destinations as were requested (so index i lines up).
        positional_ok = len(agent_list) == len(destinations)

        scored: list[tuple[dict, float]] = []
        unknown: list[str] = []
        # The structured visa_type describes a single destination, so the hard
        # authoritative clamp is applied only for a single-city trip; in a
        # multi-city trip each destination's visa_ease stays agent-grounded
        # (the prompt still feeds it the authoritative visa facts).
        single_clamp = None
        if visa_type and not request.is_multi_city:
            single_clamp = _VISA_BANDS.get(visa_type)
            if single_clamp is None:
                logger.warning(
                    "travel_ease: visa_type %r did not map to an authoritative "
                    "band — visa_ease left ungrounded",
                    visa_type,
                )
        for i, dest in enumerate(destinations):
            agent_subs = by_name.get(_norm(dest))
            if not agent_subs and positional_ok and agent_list[i]:
                agent_subs = agent_list[i]  # name reformatted — match by position
                logger.info(
                    "travel_ease: matched destination %r to agent output by "
                    "position (name mismatch)",
                    dest,
                )
            clamp = single_clamp if i == 0 else None
            if agent_subs:
                entry = self._entry(dest, agent_subs, clamp)
            elif _norm(dest) in baseline_by_name:
                entry = baseline_by_name[_norm(dest)]  # graceful static fallback
                logger.info(
                    "travel_ease: no agent score for %r — kept static baseline", dest
                )
            else:
                unknown.append(dest)
                continue
            weight = (
                float(stays[i]["nights"])
                if (nights_weighted and stays and i < len(stays))
                else 1.0
            )
            scored.append((entry, weight))

        if not scored:
            return None

        destinations_out = [e for e, _ in scored]
        if not request.is_multi_city:
            primary = destinations_out[0]
            return {
                "total": primary["total"],
                "grade": primary["grade"],
                "destination": primary["destination"],
                "sub_scores": primary["sub_scores"],
                "destinations": destinations_out,
                "overall": {"total": primary["total"], "grade": primary["grade"]},
                "methodology": dict(_CONFIDENCE_METHODOLOGY),
                "unknown_destinations": unknown,
            }

        from .static_results import _cumulative_scores

        overall_subs, overall_total = _cumulative_scores(scored, nights_weighted)
        overall_grade = _confidence_grade(overall_total)
        summary = (
            destinations_out[0]["destination"]
            if len(destinations_out) == 1
            else f"{len(destinations_out)} destinations"
        )
        return {
            "total": overall_total,
            "grade": overall_grade,
            "destination": summary,
            "sub_scores": overall_subs,
            "destinations": destinations_out,
            "overall": {"total": overall_total, "grade": overall_grade},
            "methodology": dict(_CONFIDENCE_METHODOLOGY),
            "unknown_destinations": unknown,
        }

    # ── entry point ──────────────────────────────────────────────────────────
    async def run(self, request: TravelSearchRequest, visa: dict | None = None) -> dict:
        try:
            days = _confidence_days(request)
            destinations = _requested_destinations(request)
            if not destinations:
                return {"error": "no destination"}
            visa_summary, visa_type = self._visa_facts(visa)
            baseline = get_confidence_score(request)

            prompt = self._build_prompt(request, destinations, days, visa_summary)
            draft = await self.execute(prompt, **locale_kw(request))
            if not isinstance(draft, dict) or draft.get("error"):
                return draft if isinstance(draft, dict) else {"error": "no result"}
            if not draft.get("destinations"):
                return {"error": "no destinations in result"}

            # Self-critique / self-review pass (best-effort: keep draft on failure)
            final = draft
            try:
                critiqued = await self.execute(
                    self._critique_prompt(prompt, draft), **locale_kw(request)
                )
                if isinstance(critiqued, dict) and critiqued.get("destinations"):
                    final = critiqued
            except Exception as e:  # pragma: no cover - defensive
                logger.warning(f"travel_ease self-critique pass failed: {e}")

            assembled = self._assemble(
                request, destinations, final, visa_type, baseline
            )
            if not assembled:
                return {"error": "could not assemble travel ease score"}
            return assembled
        except Exception as e:
            logger.warning(f"travel_ease agent failed: {e}")
            return {"error": str(e)}
