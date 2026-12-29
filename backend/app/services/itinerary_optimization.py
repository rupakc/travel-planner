"""Adversarial, iterative itinerary optimisation (itinerary <-> stress test).

After the itinerary agent produces a plan, the stress-test agent audits it.
While the audit has ``high`` findings the itinerary can fix ("plan faults"),
the itinerary agent revises the plan with them as MUST-FIX constraints and
the stress test re-checks the revision. The rounds go on until no plan fault
is left, bounded by ``ITINERARY_MAX_REVISIONS`` (default 5), by the time
budget ``ITINERARY_REVIEW_BUDGET_S`` (default 300 s) and by a no-progress
rule: two rounds running that leave the same plan faults end the loop. A
clean plan costs exactly one stress-test call, whatever the settings.

Two kinds of high finding (:func:`actionable`):

- a **plan fault** can be fixed by changing the day plan (a tour before the
  flight lands, a museum on its closing day, an overloaded day). The loop
  must clear it;
- an **advisory** cannot (a visa that takes longer than the days left, a
  passport rule, a storm season on fixed dates, an engine finding). No
  revision is spent on it and it is never dropped: it stays in ``findings``
  with ``advisory: true``, for the traveller to act on.

The class is decided here, not by the agent alone: a rule-based (engine)
finding goes by its code, an agent finding by its category where the
category settles it (``visa`` is never a plan fault, ``pacing`` always is)
and by the agent's ``actionable_in_itinerary`` flag otherwise (missing =
plan fault, the careful reading). A finding keeps the class it first had, so
an auditor cannot "fix" a plan fault by calling it an advisory later.

The final verdict always describes the itinerary that is shown: a revision
is only kept when its own audit is in and is no worse than the previous one
(fewer plan faults, or as many with a score at least as good).

When plan faults survive the last round, the rule-based fixes of
``services/itinerary_fixes.py`` (move or drop the slot the auditor named)
are tried once and audited like any revision. What still survives is an
**open issue**: ``unresolved: true`` in ``findings``, ``resolved: false`` on
the verdict. A plan is never reported clean when it is not.

The score and the overall colour are never the agent's own: they are derived
from the findings (:func:`_derived_score`), so the same findings always give
the same score and a revision is kept or dropped for reasons that can be
repeated. An advisory costs what any high finding costs (20 points): it is a
real risk to the trip, and showing it calmly does not make the trip safer.
Rule-based findings (the budget check of ``services/trip_cost.py``) join the
agent's through :func:`merge_engine`; an agent cannot pose as the engine,
because :func:`normalize_verdict` removes the engine's fields from whatever
the agent sent.
Anything else (timeout, error, empty plan, worse audit) keeps the last audited
plan.

Final verdict shape (additive over the agent's ``overall``/``summary``/
``score``/``findings``):

- ``findings``: medium/low findings, plus every high one that is left: an
  open issue (``unresolved: true``) or an advisory (``advisory: true``, and
  ``unresolved: true`` as well, for clients that only know that flag); each
  with a stable ``id`` (slug), ``severity``, ``title``, ``detail``,
  ``suggestion``, ``actionable_in_itinerary`` (and the legacy ``issue``);
- ``mitigated``: ``[{id, title, severity: "high", resolution}]`` (and
  ``fix`` when a rule made the change);
- ``iterations``: number of plan versions audited (1 = no revision);
- ``revisions``: number of accepted revisions;
- ``rounds`` / ``max_rounds``: revision rounds run / allowed;
- ``resolved``: true when no plan fault is left (advisories may remain);
- ``stop_reason``: ``clean`` | ``cap`` | ``time`` | ``no_progress`` |
  ``ai_limit`` | ``audit_only``;
- ``fallback``: true when a rule-based fix was kept.

Pure orchestration over two injected coroutines (no model or network code
here), so it is testable with stubs and shared by ``stream_run``, ``run``
and ``POST /api/stress-test``.
"""

from __future__ import annotations

import asyncio
import logging
import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from . import itinerary_fixes

logger = logging.getLogger(__name__)

# Defaults of the settings ITINERARY_MAX_REVISIONS and
# ITINERARY_REVIEW_BUDGET_S (core/config.py), which win when set.
MAX_ROUNDS = 5
# Per-call ceilings (the stress test's is the pre-existing 90 s; a revision
# gets the itinerary agent's 60 s) and one ceiling for the whole loop.
STRESS_TIMEOUT = 90.0
REVISION_TIMEOUT = 60.0
TOTAL_BUDGET = 300.0
# Do not start a revision round with less time than this left.
MIN_ROUND_SECONDS = 8.0
# Two rounds running that leave the same plan faults end the loop.
MAX_STALLED_ROUNDS = 2
# The audit of a rule-based fix may run this long past the budget, so that a
# loop that used its whole budget can still say whether the fix worked.
FALLBACK_AUDIT_SECONDS = 40.0

# Where the category settles the class of an agent's finding. Documents are
# never fixed by a day plan; pacing is nothing but the day plan.
NEVER_ACTIONABLE_CATEGORIES = frozenset({"visa"})
ALWAYS_ACTIONABLE_CATEGORIES = frozenset({"pacing"})
# Codes of rule-based findings a revision of the itinerary can clear. None
# today: `over_budget` is flights + stay + activities against the budget,
# and the traveller decides which of them gives.
ENGINE_ACTIONABLE_CODES: frozenset[str] = frozenset()
_SPEND_CODES = frozenset({"ai_limit", "ai_billing"})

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


def configured_max_rounds() -> int:
    """``ITINERARY_MAX_REVISIONS``, kept within 0..12."""
    from ..core.config import settings

    try:
        return max(0, min(12, int(settings.itinerary_max_revisions)))
    except (TypeError, ValueError):
        return MAX_ROUNDS


def configured_budget() -> float:
    """``ITINERARY_REVIEW_BUDGET_S``, kept within 30..900 seconds."""
    from ..core.config import settings

    try:
        return max(30.0, min(900.0, float(settings.itinerary_review_budget_s)))
    except (TypeError, ValueError):
        return TOTAL_BUDGET


def outer_deadline() -> float:
    """Seconds after which the caller may give the loop up: the budget, the
    audit of a rule-based fix and a margin."""
    return configured_budget() + FALLBACK_AUDIT_SECONDS + 10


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
        f.pop("advisory", None)
        f["actionable_in_itinerary"] = actionable(f)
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
    for f in extra:
        f["actionable_in_itinerary"] = actionable(f)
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


def actionable(finding: dict) -> bool:
    """Whether changing the itinerary can fix ``finding`` (see the module
    docstring). Deterministic; the agent's flag only counts where neither
    the origin nor the category settles it."""
    if finding.get("origin") == "engine":
        return finding.get("code") in ENGINE_ACTIONABLE_CODES
    category = _text(finding.get("category")).lower()
    if category in NEVER_ACTIONABLE_CATEGORIES:
        return False
    if category in ALWAYS_ACTIONABLE_CATEGORIES:
        return True
    flag = finding.get("actionable_in_itinerary")
    return flag if isinstance(flag, bool) else True


def high_findings(verdict) -> list[dict]:
    if not isinstance(verdict, dict) or verdict.get("error"):
        return []
    return [f for f in verdict.get("findings") or [] if f.get("severity") == "high"]


def plan_faults(verdict) -> list[dict]:
    """The high findings a revision of the itinerary must clear."""
    return [
        f
        for f in high_findings(verdict)
        if f.get("actionable_in_itinerary") is not False
    ]


def advisories(verdict) -> list[dict]:
    """The high findings only the traveller can act on."""
    return [
        f for f in high_findings(verdict) if f.get("actionable_in_itinerary") is False
    ]


def _pin_classes(verdict: dict, known: dict[str, bool]) -> None:
    """A finding keeps the class its id first had in this review."""
    for f in verdict.get("findings") or []:
        fid = f.get("id")
        if fid in known:
            f["actionable_in_itinerary"] = known[fid]
        elif isinstance(fid, str):
            known[fid] = f.get("actionable_in_itinerary") is not False


def _is_spend_stop(result) -> bool:
    return isinstance(result, dict) and result.get("error_code") in _SPEND_CODES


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
    """A revision is kept when its audit has fewer plan faults (high findings
    the itinerary can fix), or as many with a score at least as good. The
    score counts every finding, advisories included."""
    nh, oh = len(plan_faults(new)), len(plan_faults(old))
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
    # Advisories are not what the revision was for: only plan faults count
    # towards "fewer than before".
    dropped = len(plan_faults(recheck)) < len(prior)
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
    verdict: dict,
    mitigated: dict[str, dict],
    iterations: int,
    revisions: int,
    *,
    rounds: int = 0,
    max_rounds: int = 0,
    stop_reason: str = "clean",
    fallback: bool = False,
) -> dict:
    """The verdict as streamed: medium/low findings, open issues and
    advisories, ``mitigated``, the loop's counters and ``resolved``;
    score/overall of the final plan, always derived from its findings."""
    if not isinstance(verdict, dict) or verdict.get("error"):
        return verdict
    findings = normalize_findings(verdict.get("findings"))
    final_high = {f["id"] for f in findings if f["severity"] == "high"}
    open_issues = 0
    for f in findings:
        f["actionable_in_itinerary"] = f.get("actionable_in_itinerary") is not False
        f.pop("advisory", None)
        if f["severity"] != "high":
            continue
        # Both kinds keep `unresolved`: a client that only knows that flag
        # shows the finding instead of hiding it.
        f["unresolved"] = True
        if f["actionable_in_itinerary"]:
            open_issues += 1
        else:
            f["advisory"] = True
    findings.sort(key=lambda f: _SEVERITY_ORDER[f["severity"]])
    out = {k: v for k, v in verdict.items() if k != "resolved"}
    out["findings"] = findings
    out["mitigated"] = [m for mid, m in mitigated.items() if mid not in final_high]
    out["iterations"] = iterations
    out["revisions"] = revisions
    out["rounds"] = rounds
    out["max_rounds"] = max_rounds
    out["resolved"] = open_issues == 0
    out["stop_reason"] = stop_reason
    out["fallback"] = fallback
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


def _tell(on_progress, **event) -> None:
    """Report progress; a listener's failure never costs the review."""
    if on_progress is None:
        return
    try:
        on_progress(event)
    except Exception:  # noqa: BLE001
        logger.exception("Review progress listener failed")


def _prior(audit: dict, faults: list[dict]) -> list[dict]:
    """What the auditor is told about the previous audit: the plan faults the
    revision targeted first, then every other finding (so that it keeps
    their ids and does not raise the same thing under a new name)."""
    targeted = {f["id"] for f in faults}
    others = [
        dict(f, targeted=False)
        for f in audit.get("findings") or []
        if f.get("id") not in targeted
    ]
    return [dict(f, targeted=True) for f in faults] + others


def _note_mitigated(
    mitigated: dict[str, dict],
    faults: list[dict],
    recheck: dict,
    revised: dict,
    fixes: dict[str, dict] | None = None,
) -> None:
    for hid, why in resolved_highs(faults, recheck, revised).items():
        h = next(x for x in faults if x["id"] == hid)
        mitigated[hid] = {
            "id": hid,
            "title": h["title"],
            "severity": "high",
            "resolution": why,
        }
        if fixes and hid in fixes:
            # A rule made the change: its own sentence, and the fields a
            # client needs to say it in the traveller's language.
            mitigated[hid]["fix"] = fixes[hid]
            mitigated[hid]["resolution"] = itinerary_fixes.describe(fixes[hid])


async def optimize(
    itinerary: dict | None,
    run_stress: Callable[[dict, list[dict] | None], Awaitable],
    run_revision: Callable[[dict, list[dict]], Awaitable],
    *,
    max_rounds: int | None = None,
    stress_timeout: float = STRESS_TIMEOUT,
    revision_timeout: float = REVISION_TIMEOUT,
    total_budget: float | None = None,
    min_round_seconds: float = MIN_ROUND_SECONDS,
    check: Callable[[dict | None], dict | None] | None = None,
    on_progress: Callable[[dict], None] | None = None,
    fallback: bool | None = None,
) -> OptimizationOutcome:
    """Audit ``itinerary``; revise until no plan fault remains (bounded).

    ``run_stress(itinerary, prior_findings_or_None)`` and
    ``run_revision(itinerary, must_fix_findings)`` are the agent calls.
    ``prior_findings`` are the previous audit's findings, the plan faults the
    revision targeted marked ``targeted: true``; ``must_fix_findings`` are
    the plan faults, followed by any ``avoid: true`` entries: the new high
    findings a rejected attempt introduced.
    ``check(itinerary)`` runs the rule-based checks (pure, instant) for a
    plan version: ``{"findings": [...], "budget_check": {...}}`` or None.
    ``on_progress({phase, round, max_rounds, high})`` is called before each
    model call of a round (``phase``: ``revising`` | ``checking`` |
    ``fallback``). ``max_rounds`` 0 audits only. Unset limits come from the
    settings.
    """
    if max_rounds is None:
        max_rounds = configured_max_rounds()
    if total_budget is None:
        total_budget = configured_budget()
    if fallback is None:
        from ..core.config import settings

        fallback = bool(settings.itinerary_fallback_fixes_enabled)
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
    known: dict[str, bool] = {}
    _pin_classes(audit, known)
    mitigated: dict[str, dict] = {}
    changes: list[str] = []
    iterations, revisions = 1, 0
    rounds, stalled = 0, 0
    avoid: list[dict] = []
    used_fallback = False

    def audited(raw: dict, plan: dict) -> dict:
        verdict = merge_engine(normalize_verdict(raw), safe_check(check, plan))
        _pin_classes(verdict, known)
        return verdict

    def preview() -> dict:
        """A finalized snapshot of the best plan audited so far, shaped exactly
        like the final verdict (see :func:`finalize`), so the stream can show
        it as a live preview that the final result then replaces. Pure: it
        reads the loop's current state and never mutates it."""
        return finalize(
            audit,
            mitigated,
            iterations,
            revisions,
            rounds=rounds,
            max_rounds=max_rounds,
            stop_reason="in_progress",
            fallback=used_fallback,
        )

    while True:
        faults = plan_faults(audit)
        if not faults:
            stop = "clean"
            break
        if max_rounds <= 0:
            stop = "audit_only"
            break
        if rounds >= max_rounds:
            stop = "cap"
            break
        if stalled >= MAX_STALLED_ROUNDS:
            stop = "no_progress"
            break
        if left() < min_round_seconds:
            stop = "time"
            break
        rounds += 1
        logger.info(
            "Itinerary review round %d of %d: %d plan fault(s)",
            rounds,
            max_rounds,
            len(faults),
        )
        # The snapshot carries the best plan so far (the first audit on round
        # 1, each accepted revision's audit on later rounds). The stream turns
        # it into an additive ``stress_test_partial`` event so Trip
        # Optimization fills in incrementally instead of appearing all at once.
        _tell(
            on_progress,
            phase="revising",
            round=rounds,
            max_rounds=max_rounds,
            high=len(faults),
            snapshot=preview(),
        )
        revised = await _bounded(
            lambda c=current, m=faults + avoid: run_revision(c, m),
            min(revision_timeout, left()),
        )
        avoid = []
        if _is_spend_stop(revised):
            stop = "ai_limit"
            break
        if not valid_itinerary(revised, current):
            logger.warning("Itinerary revision %d unusable; keeping plan", rounds)
            stalled += 1
            continue
        if left() <= 1:
            stop = "time"
            break
        _tell(
            on_progress,
            phase="checking",
            round=rounds,
            max_rounds=max_rounds,
            high=len(faults),
        )
        recheck = await _bounded(
            lambda r=revised, p=_prior(audit, faults): run_stress(r, p),
            min(stress_timeout, left()),
        )
        if _is_spend_stop(recheck):
            stop = "ai_limit"
            break
        if not isinstance(recheck, dict) or recheck.get("error"):
            # An unaudited revision is never shown.
            logger.warning("Re-check %d failed; keeping the audited plan", rounds)
            stalled += 1
            continue
        iterations += 1
        recheck = audited(recheck, revised)
        if not is_better(recheck, audit):
            logger.info("Revision %d not better than its predecessor", rounds)
            seen = {f["id"] for f in audit.get("findings") or []}
            avoid = [
                dict(f, avoid=True) for f in plan_faults(recheck) if f["id"] not in seen
            ]
            stalled += 1
            continue
        before = {f["id"] for f in faults}
        _note_mitigated(mitigated, faults, recheck, revised)
        changes.extend(_revision_notes(revised).values())
        current, audit = revised, recheck
        revisions += 1
        after = {f["id"] for f in plan_faults(audit)}
        stalled = stalled + 1 if after == before else 0

    # Last resort for plan faults the model left: the rule-based fixes,
    # audited like any revision and kept only if no worse.
    faults = plan_faults(audit)
    if faults and fallback and stop != "ai_limit":
        fixed, fixes = itinerary_fixes.apply(current, faults)
        if fixed is not None:
            _tell(
                on_progress,
                phase="fallback",
                round=rounds,
                max_rounds=max_rounds,
                high=len(faults),
                snapshot=preview(),
            )
            recheck = await _bounded(
                lambda: run_stress(fixed, _prior(audit, faults)),
                min(stress_timeout, max(left(), FALLBACK_AUDIT_SECONDS)),
            )
            if isinstance(recheck, dict) and not recheck.get("error"):
                iterations += 1
                recheck = audited(recheck, fixed)
                if is_better(recheck, audit):
                    _note_mitigated(mitigated, faults, recheck, fixed, fixes)
                    changes.extend(_revision_notes(fixed).values())
                    current, audit = fixed, recheck
                    revisions += 1
                    used_fallback = True
                    if not plan_faults(audit):
                        stop = "clean"

    final = finalize(
        audit,
        mitigated,
        iterations,
        revisions,
        rounds=rounds,
        max_rounds=max_rounds,
        stop_reason=stop,
        fallback=used_fallback,
    )
    if revisions:
        current = dict(current)
        current.pop("revision_notes", None)
        current["optimization"] = {
            "revisions": revisions,
            "mitigated": [m["id"] for m in final["mitigated"]],
            "changes": changes[:12],
        }
    return OptimizationOutcome(current, final, revised=revisions > 0)
