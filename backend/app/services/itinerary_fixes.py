"""Rule-based fixes for plan faults the review loop's model did not fix.

The last resort of ``services/itinerary_optimization.py``: when a high
finding that the itinerary can fix is still there after the last revision
round, and the auditor named the slot and the change (the finding's ``fix``
hint: ``{"action": "move" | "remove", "activity": ..., "to_day": ...,
"to_time_of_day": ...}``), the change is made here, without a model.

What this never does:

- invent anything: a slot is moved, swapped with another slot or taken out;
  no activity, price, time or place is written;
- touch a place the traveller asked for (``from_link`` slots of a link
  import) or travel and hotel logistics (arrival, check-in, transfers);
- act on a guess: the hint must name exactly one slot of the plan, and a
  move needs a target day that exists.

The result is audited again by the caller and kept only if that audit is no
worse, like every other revision. Pure: no model, no network.
"""

from __future__ import annotations

import copy
import re

from . import must_include

PERIODS = ("morning", "afternoon", "evening")
# Derived from the slot's place in the day: no longer true once it moves.
_STALE_ON_MOVE = ("start_time", "end_time", "transit_from_prev")


def _norm(text) -> str:
    return re.sub(r"\s+", " ", text).strip().casefold() if isinstance(text, str) else ""


def _int(v) -> int | None:
    if isinstance(v, bool):
        return None
    if isinstance(v, float) and v.is_integer():
        return int(v)
    if isinstance(v, str) and v.strip().isdigit():
        return int(v.strip())
    return v if isinstance(v, int) else None


def fix_hint(finding: dict) -> dict | None:
    """The finding's ``fix`` hint in one shape, or None when it is missing or
    not something this module can do."""
    raw = finding.get("fix")
    if not isinstance(raw, dict):
        return None
    action = _norm(raw.get("action"))
    activity = raw.get("activity")
    if action not in ("move", "remove") or not _norm(activity):
        return None
    period = _norm(raw.get("to_time_of_day"))
    return {
        "action": action,
        "activity": activity.strip(),
        "to_day": _int(raw.get("to_day")),
        "to_time_of_day": period if period in PERIODS else None,
    }


def _days(itinerary: dict) -> list[dict]:
    return [
        d
        for d in itinerary.get("days") or []
        if isinstance(d, dict) and isinstance(d.get("slots"), list)
    ]


def _day(days: list[dict], number: int | None) -> dict | None:
    if number is None:
        return None
    hits = [d for d in days if _int(d.get("day_number")) == number]
    return hits[0] if len(hits) == 1 else None


def _locate(days: list[dict], activity: str, day_number: int | None):
    """``(day, index)`` of the one slot called ``activity`` (on
    ``day_number`` when the finding names a day); None when no slot or more
    than one matches."""
    want = _norm(activity)
    hits = [
        (d, i)
        for d in days
        if day_number is None or _int(d.get("day_number")) == day_number
        for i, s in enumerate(d["slots"])
        if isinstance(s, dict) and _norm(s.get("activity")) == want
    ]
    return hits[0] if len(hits) == 1 else None


def protected(slot: dict) -> bool:
    """A slot no rule may move or drop: a place the traveller required, or
    travel and hotel logistics."""
    if slot.get("from_link") or slot.get("link_place") or slot.get("link_places"):
        return True
    return must_include.is_logistics_slot(slot)


def _same_city(a: dict, b: dict) -> bool:
    ca, cb = _norm(a.get("city")), _norm(b.get("city"))
    return not ca or not cb or ca == cb


def _moved(slot: dict, period: str | None) -> dict:
    out = {k: v for k, v in slot.items() if k not in _STALE_ON_MOVE}
    if period:
        out["time_of_day"] = period
    return out


def _sort(day: dict) -> None:
    order = {p: i for i, p in enumerate(PERIODS)}
    day["slots"].sort(
        key=lambda s: (
            order.get(s.get("time_of_day"), len(PERIODS))
            if isinstance(s, dict)
            else len(PERIODS)
        )
    )


def _unsettle(day: dict) -> None:
    """Travel times between stops were worked out for the old order."""
    for s in day["slots"]:
        if isinstance(s, dict):
            s.pop("transit_from_prev", None)


def _apply_one(days: list[dict], finding: dict) -> dict | None:
    hint = fix_hint(finding)
    if hint is None:
        return None
    found = _locate(days, hint["activity"], _int(finding.get("day_number")))
    if found is None:
        return None
    day, idx = found
    slot = day["slots"][idx]
    if protected(slot):
        return None
    from_day = _int(day.get("day_number"))
    name = slot.get("activity").strip()

    if hint["action"] == "remove":
        del day["slots"][idx]
        _unsettle(day)
        return {"code": "removed", "activity": name, "from_day": from_day}

    target = _day(days, hint["to_day"])
    if target is None or target is day or not _same_city(day, target):
        return None
    taken = {
        s.get("time_of_day"): i
        for i, s in enumerate(target["slots"])
        if isinstance(s, dict)
    }
    wanted = hint["to_time_of_day"] or slot.get("time_of_day")
    free = [p for p in PERIODS if p not in taken]
    if wanted in free:
        period = wanted
    elif free and hint["to_time_of_day"] is None:
        # The auditor named a day, not a time: any free part of it will do.
        period = free[0]
    else:
        period = None
    to_day = _int(target.get("day_number"))
    if period is not None:
        del day["slots"][idx]
        target["slots"].append(_moved(slot, period))
        _sort(target)
        _unsettle(day)
        _unsettle(target)
        return {
            "code": "moved",
            "activity": name,
            "from_day": from_day,
            "to_day": to_day,
        }
    # The target day is full at that time: the two slots change places.
    other_idx = taken.get(wanted)
    if other_idx is None:
        return None
    other = target["slots"][other_idx]
    if protected(other):
        return None
    day["slots"][idx] = _moved(other, slot.get("time_of_day"))
    target["slots"][other_idx] = _moved(slot, other.get("time_of_day"))
    _unsettle(day)
    _unsettle(target)
    return {
        "code": "swapped",
        "activity": name,
        "with_activity": other.get("activity"),
        "from_day": from_day,
        "to_day": to_day,
    }


def describe(fix: dict) -> str:
    """One English sentence for a fix (clients translate from the fields)."""
    if fix["code"] == "removed":
        return f"Removed “{fix['activity']}” from Day {fix['from_day']}."
    if fix["code"] == "swapped":
        return (
            f"Swapped “{fix['activity']}” (Day {fix['from_day']}) with "
            f"“{fix['with_activity']}” (Day {fix['to_day']})."
        )
    return (
        f"Moved “{fix['activity']}” from Day {fix['from_day']} to Day {fix['to_day']}."
    )


def apply(itinerary: dict | None, faults: list[dict]) -> tuple[dict | None, dict]:
    """``(fixed itinerary, {finding id: fix})`` for the faults a rule can
    fix; ``(None, {})`` when none can. The input is never changed. The fixed
    plan carries ``revision_notes`` like a model revision."""
    if not isinstance(itinerary, dict) or not faults:
        return None, {}
    fixed = copy.deepcopy(itinerary)
    days = _days(fixed)
    applied: dict[str, dict] = {}
    for f in faults:
        if not isinstance(f, dict) or not isinstance(f.get("id"), str):
            continue
        done = _apply_one(days, f)
        if done:
            applied[f["id"]] = done
    if not applied:
        return None, {}
    fixed["revision_notes"] = [
        {"id": fid, "change": describe(fix)} for fid, fix in applied.items()
    ]
    return fixed, applied
