"""Adversarial, iterative itinerary optimisation (itinerary <-> stress test).

After the itinerary agent produces a plan, the stress-test agent audits it.
When the audit has ``high`` findings, the itinerary agent revises the plan
with those findings as MUST-FIX constraints and the stress test re-checks the
revision; at most :data:`MAX_ROUNDS` revision rounds, all inside a fixed time
budget. A clean plan (no ``high`` finding) costs exactly one stress-test call,
as before.

The final stress-test verdict always describes the itinerary that is shown:
a revision is only kept when its own audit is in and is no worse than the
previous one (fewer high findings, or as many with a score at least as good).

The score and the overall colour are never the agent's own: they are derived
from the findings (:func:`_derived_score`), so the same findings always give
the same score and a revision is kept or dropped for reasons that can be
repeated. Rule-based findings (the budget check of ``services/trip_cost.py``)
join the agent's through :func:`merge_engine`; an agent cannot pose as the
engine, because :func:`normalize_verdict` removes the engine's fields from
whatever the agent sent.
Anything else (timeout, error, empty plan, worse audit) keeps the last audited
plan and marks its remaining high findings ``unresolved: true``.

Final verdict shape (additive over the agent's ``overall``/``summary``/
``score``/``findings``):

- ``findings``: medium/low findings, plus any high one that could not be fixed
  (``unresolved: true``); each with a stable ``id`` (slug), ``severity``,
  ``title``, ``detail``, ``suggestion`` (and the legacy ``issue`` text);
- ``mitigated``: ``[{id, title, severity: "high", resolution}]``;
- ``iterations``: number of plan versions audited (1 = no revision);
- ``revisions``: number of accepted revisions.

Pure orchestration over two injected coroutines (no model or network code
here), so it is testable with stubs and shared by ``stream_run`` and ``run``.
"""

from __future__ import annotations

import asyncio
import logging
import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

logger = logging.getLogger(__name__)

MAX_ROUNDS = 2
# Per-call ceilings (the stress test's is the pre-existing 90 s; a revision
# gets the itinerary agent's 60 s) and one ceiling for the whole loop, so a
# plan with high findings adds at most ~60 s over today's worst case.
STRESS_TIMEOUT = 90.0
REVISION_TIMEOUT = 60.0
TOTAL_BUDGET = 150.0
# Do not start a revision round with less time than this left.
MIN_ROUND_SECONDS = 8.0

SEVERITIES = ("high", "medium", "low")
_SEVERITY_ALIASES = {
    "critical": "high",
    "severe": "high",
    "major": "high",
    "moderate": "medium",
    "minor": "low",
    "info": "low",
}
_SEVERITY_ORDER = {"high": 0, "medium": 1, "low": 2}
_MAX_ID = 60
_MAX_TITLE = 90
_TIMEOUT = object()


@dataclass
class OptimizationOutcome:
    itinerary: dict | None
    stress: dict
    revised: bool = False


def selected_optimizations(request, limit: int = 12) -> list[dict]:
    """The Trip Optimization suggestions the user selected for a re-plan
    (``request.optimizations``), as plain dicts ``{id, title, detail,
    category}``. Read defensively: the field may be absent (older request
    model), objects or dicts; entries without a title are dropped."""
    out: list[dict] = []
    for opt in (getattr(request, "optimizations", None) or [])[:limit]:
        if isinstance(opt, dict):
            get = opt.get
        else:

            def get(key, _o=opt):
                return getattr(_o, key, None)

        title = _text(get("title"))
        if not title:
            continue
        out.append(
            {
                "id": _text(get("id")) or slugify(title),
                "title": title,
                "detail": _text(get("detail")) or None,
                "category": _text(get("category")) or None,
            }
        )
    return out


# ── Normalisation ────────────────────────────────────────────────────────


def slugify(text) -> str:
    if not isinstance(text, str):
        return ""
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return slug[:_MAX_ID].strip("-")


def _text(v) -> str:
    return v.strip() if isinstance(v, str) else ""


def _short_title(text: str) -> str:
    first = re.split(r"(?<=[.!?])\s", text, maxsplit=1)[0].strip()
    if len(first) <= _MAX_TITLE:
        return first.rstrip(".")
    cut = first[: _MAX_TITLE - 1].rsplit(" ", 1)[0]
    return cut.rstrip(",;:") + "…"


def _severity(v) -> str:
    s = _text(v).lower()
    s = _SEVERITY_ALIASES.get(s, s)
    return s if s in SEVERITIES else "medium"


def normalize_findings(findings) -> list[dict]:
    """Every finding gets a unique stable ``id``, a known ``severity``,
    ``title``, ``detail``, ``suggestion`` and the legacy ``issue`` text.
    Non-dict or empty entries are dropped; other keys are kept."""
    out: list[dict] = []
    seen: set[str] = set()
    for raw in findings if isinstance(findings, list) else []:
        if not isinstance(raw, dict):
            continue
        detail = _text(raw.get("detail")) or _text(raw.get("issue"))
        title = _text(raw.get("title")) or (_short_title(detail) if detail else "")
        if not title and not detail:
            continue
        f = dict(raw)
        f["severity"] = _severity(raw.get("severity"))
        f["title"] = title
        f["detail"] = detail or title
        f["issue"] = _text(raw.get("issue")) or f["detail"]
        f["suggestion"] = _text(raw.get("suggestion"))
        base = slugify(raw.get("id")) or slugify(
            f"{_text(raw.get('category'))}-{title}"
        )
        base = base or "finding"
        fid, n = base, 2
        while fid in seen:
            fid = f"{base}-{n}"
            n += 1
        seen.add(fid)
        f["id"] = fid
        out.append(f)
    return out


def _resolved_map(verdict: dict) -> dict[str, str] | None:
    """``{id: resolution}`` from the agent's ``resolved`` list, or ``None``
    when the agent gave no list at all."""
    raw = verdict.get("resolved")
    if not isinstance(raw, list):
        return None
    out: dict[str, str] = {}
    for r in raw:
        if isinstance(r, str):
            rid, why = slugify(r), ""
        elif isinstance(r, dict):
            rid, why = slugify(r.get("id")), _text(r.get("resolution"))
        else:
            continue
        if rid:
            out[rid] = why
    return out


# What only the rule-based checks may say about a finding.
ENGINE_FIELDS = ("engine_check", "certainty", "code", "params", "facts_used")


def normalize_verdict(verdict):
    """A copy of an AGENT verdict with normalised findings, every finding
    marked ``origin: "agent"`` (engine-only fields removed), and the score
    and colour derived from the findings. Errors and non-dicts are returned
    unchanged. Apply it to an agent's answer only, before
    :func:`merge_engine`."""
    if not isinstance(verdict, dict) or verdict.get("error"):
        return verdict
    if not isinstance(verdict.get("findings"), list):
        # Without a findings list there is nothing to derive a score from;
        # "no list" must not read as "a flawless plan".
        return {"error": "Invalid stress-test result"}
    out = {k: v for k, v in verdict.items() if k != "budget_check"}
    findings = normalize_findings(verdict.get("findings"))
    for f in findings:
        for key in ENGINE_FIELDS:
            f.pop(key, None)
        f["origin"] = "agent"
    out["findings"] = findings
    return _with_derived_score(out)


def _with_derived_score(verdict: dict) -> dict:
    verdict["score"] = _derived_score(verdict["findings"])
    verdict["overall"] = _derived_overall(verdict["findings"])
    return verdict


def merge_engine(verdict, engine: dict | None):
    """``verdict`` (already normalised) with the rule-based checks' results:
    ``engine["findings"]`` are added (an agent finding with the same id gives
    way) and ``engine["budget_check"]`` is attached. The score is derived
    again. ``engine`` None (checks off, or failed) changes nothing."""
    if not isinstance(verdict, dict) or verdict.get("error") or not engine:
        return verdict
    out = dict(verdict)
    extra = [dict(f, origin="engine") for f in engine.get("findings") or []]
    taken = {f["id"] for f in extra}
    out["findings"] = [
        f for f in out.get("findings") or [] if f.get("id") not in taken
    ] + extra
    if engine.get("budget_check"):
        out["budget_check"] = engine["budget_check"]
    return _with_derived_score(out)


def safe_check(check: Callable[[dict | None], dict | None] | None, itinerary):
    """The rule-based checks for ``itinerary``; None when there are none or
    they failed (a failure of ours must never cost the traveller the audit)."""
    if check is None:
        return None
    try:
        return check(itinerary)
    except Exception:  # noqa: BLE001
        logger.exception("Rule-based trip checks failed; audit continues without")
        return None


def high_findings(verdict) -> list[dict]:
    if not isinstance(verdict, dict) or verdict.get("error"):
        return []
    return [f for f in verdict.get("findings") or [] if f.get("severity") == "high"]


def _score(verdict) -> int | None:
    v = verdict.get("score") if isinstance(verdict, dict) else None
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    if isinstance(v, int) and not isinstance(v, bool) and 0 <= v <= 100:
        return v
    return None


def _derived_score(findings: list[dict]) -> int:
    penalty = {"high": 20, "medium": 8, "low": 3}
    return max(0, 100 - sum(penalty[f["severity"]] for f in findings))


def _derived_overall(findings: list[dict]) -> str:
    highs = sum(1 for f in findings if f["severity"] == "high")
    mediums = sum(1 for f in findings if f["severity"] == "medium")
    if highs >= 2:
        return "red"
    if highs or mediums >= 2:
        return "amber"
    return "green"


def is_better(new: dict, old: dict) -> bool:
    """A revision is kept when its audit has fewer high findings, or as many
    with a score at least as good."""
    nh, oh = len(high_findings(new)), len(high_findings(old))
    if nh != oh:
        return nh < oh
    ns, os_ = _score(new), _score(old)
    if ns is None or os_ is None:
        return False
    return ns >= os_


def valid_itinerary(itinerary, previous: dict | None = None) -> bool:
    if not isinstance(itinerary, dict) or itinerary.get("error"):
        return False
    days = itinerary.get("days")
    if not isinstance(days, list) or not days:
        return False
    if previous and isinstance(previous.get("days"), list):
        # A revision must keep the trip's days (one of slack for an off-by-one
        # in the first draft), never collapse it to a stub.
        return len(days) >= max(1, len(previous["days"]) - 1)
    return True


def _revision_notes(itinerary: dict) -> dict[str, str]:
    notes = itinerary.get("revision_notes")
    out: dict[str, str] = {}
    for n in notes if isinstance(notes, list) else []:
        if isinstance(n, dict):
            nid, change = slugify(n.get("id")), _text(n.get("change"))
            if nid and change:
                out[nid] = change
    return out


def resolved_highs(prior: list[dict], recheck: dict, revised: dict) -> dict[str, str]:
    """``{id: resolution}`` of the prior high findings the recheck shows fixed.

    Deterministic id matching first: a prior high that is still a high finding
    (same id) is never resolved. When the agent lists ``resolved`` ids, only
    those count; without a list, an id that disappeared counts only if the
    number of high findings dropped (so a re-worded finding with a new id is
    not taken for a fix).
    """
    new = recheck.get("findings") or []
    still_high = {f["id"] for f in new if f.get("severity") == "high"}
    agent = _resolved_map(recheck)
    notes = _revision_notes(revised)
    dropped = len(still_high) < len(prior)
    out: dict[str, str] = {}
    for h in prior:
        hid = h["id"]
        if hid in still_high:
            continue
        if agent is not None:
            if hid not in agent:
                continue
            why = agent[hid]
        elif dropped:
            why = ""
        else:
            continue
        out[hid] = (
            why
            or notes.get(hid)
            or (
                f"Plan revised: {h['suggestion']}"
                if h.get("suggestion")
                else "Addressed in the revised itinerary."
            )
        )
    return out


def finalize(
    verdict: dict, mitigated: dict[str, dict], iterations: int, revisions: int
) -> dict:
    """The verdict as streamed: medium/low findings (+ unresolved highs),
    ``mitigated``, ``iterations``, ``revisions``; score/overall of the final
    plan, always derived from its findings."""
    if not isinstance(verdict, dict) or verdict.get("error"):
        return verdict
    findings = normalize_findings(verdict.get("findings"))
    final_high = {f["id"] for f in findings if f["severity"] == "high"}
    for f in findings:
        if f["severity"] == "high":
            f["unresolved"] = True
    findings.sort(key=lambda f: _SEVERITY_ORDER[f["severity"]])
    out = {k: v for k, v in verdict.items() if k != "resolved"}
    out["findings"] = findings
    out["mitigated"] = [m for mid, m in mitigated.items() if mid not in final_high]
    out["iterations"] = iterations
    out["revisions"] = revisions
    return _with_derived_score(out)


# ── The loop ─────────────────────────────────────────────────────────────


async def _bounded(make: Callable[[], Awaitable], timeout: float):
    """Await ``make()`` within ``timeout``: the result, ``_TIMEOUT``, or an
    ``{"error"}`` dict. Cancellation propagates."""
    try:
        return await asyncio.wait_for(make(), timeout=timeout)
    except TimeoutError:
        return _TIMEOUT
    except asyncio.CancelledError:
        raise
    except Exception as e:  # noqa: BLE001 — an agent failure is a value here
        return {"error": str(e) or type(e).__name__}


async def optimize(
    itinerary: dict | None,
    run_stress: Callable[[dict, list[dict] | None], Awaitable],
    run_revision: Callable[[dict, list[dict]], Awaitable],
    *,
    max_rounds: int = MAX_ROUNDS,
    stress_timeout: float = STRESS_TIMEOUT,
    revision_timeout: float = REVISION_TIMEOUT,
    total_budget: float = TOTAL_BUDGET,
    min_round_seconds: float = MIN_ROUND_SECONDS,
    check: Callable[[dict | None], dict | None] | None = None,
) -> OptimizationOutcome:
    """Audit ``itinerary``; revise while high findings remain (bounded).

    ``run_stress(itinerary, prior_high_findings_or_None)`` and
    ``run_revision(itinerary, must_fix_findings)`` are the agent calls.
    ``check(itinerary)`` runs the rule-based checks (pure, instant) for a
    plan version: ``{"findings": [...], "budget_check": {...}}`` or None.
    """
    loop = asyncio.get_running_loop()
    deadline = loop.time() + total_budget

    def left() -> float:
        return deadline - loop.time()

    first = await _bounded(
        lambda: run_stress(itinerary, None), min(stress_timeout, left())
    )
    if first is _TIMEOUT:
        logger.warning("Stress test timed out after %ss", stress_timeout)
        return OptimizationOutcome(itinerary, {"error": "timed out"})
    if not isinstance(first, dict):
        return OptimizationOutcome(itinerary, {"error": "Invalid stress-test result"})
    if first.get("error"):
        return OptimizationOutcome(itinerary, first)

    current = itinerary
    audit = merge_engine(normalize_verdict(first), safe_check(check, itinerary))
    mitigated: dict[str, dict] = {}
    changes: list[str] = []
    iterations, revisions = 1, 0

    for round_no in range(1, max_rounds + 1):
        highs = high_findings(audit)
        if not highs or left() < min_round_seconds:
            break
        logger.info(
            "Itinerary optimisation round %d: %d high finding(s)", round_no, len(highs)
        )
        revised = await _bounded(
            lambda c=current, h=highs: run_revision(c, h),
            min(revision_timeout, left()),
        )
        if not valid_itinerary(revised, current):
            logger.warning("Itinerary revision %d unusable; keeping plan", round_no)
            break
        if left() <= 1:
            break
        recheck = await _bounded(
            lambda r=revised, h=highs: run_stress(r, h),
            min(stress_timeout, left()),
        )
        if not isinstance(recheck, dict) or recheck.get("error"):
            logger.warning("Re-check %d failed; keeping the audited plan", round_no)
            break
        iterations += 1
        recheck = merge_engine(normalize_verdict(recheck), safe_check(check, revised))
        if not is_better(recheck, audit):
            logger.info("Revision %d not better than its predecessor", round_no)
            break
        for hid, why in resolved_highs(highs, recheck, revised).items():
            h = next(x for x in highs if x["id"] == hid)
            mitigated[hid] = {
                "id": hid,
                "title": h["title"],
                "severity": "high",
                "resolution": why,
            }
        changes.extend(_revision_notes(revised).values())
        current, audit = revised, recheck
        revisions += 1

    final = finalize(audit, mitigated, iterations, revisions)
    if revisions:
        current = dict(current)
        current.pop("revision_notes", None)
        current["optimization"] = {
            "revisions": revisions,
            "mitigated": [m["id"] for m in final["mitigated"]],
            "changes": changes[:12],
        }
    return OptimizationOutcome(current, final, revised=revisions > 0)
