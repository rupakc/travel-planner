"""Did the trip meet the carbon targets it was re-planned for?

The Carbon planner sends a whole-trip target and per-category targets with a
re-plan; until now nothing checked the new plan against them. This module
compares the measured footprint (``services/carbon.py``) with those targets
and, when one is missed, names the smallest set of changes that would reach
it. Pure: it reads only the calculator's own answer, so the verdict can
never disagree with the figures on screen.

Design: docs/Verification-Architecture.md, sections 11.11, 11.12, F20 and
19.5 (package 1b-3).
"""

from __future__ import annotations

import math
from itertools import product

LEFT_OUT_CODES = (
    "flights_none",
    "stays_none",
    "flight_unknown_airport",
    "intercity_unknown",
    "activities_unmodelled",
)
# With any of these the total is missing a whole part of the trip.
INCOMPLETE_CODES = ("flights_none", "stays_none", "flight_unknown_airport")
TARGET_KEYS = ("flights", "stays", "transport", "activities", "food")
_METHOD_ORDER = ("estimate", "factor", "measured_tim")  # weakest first
# Which levers together make a category's floor. Food and activities have
# none: there the best single lever is the floor.
_FLOOR_LEVERS = {
    "flights": None,  # every flight lever present
    "stays": None,  # every stay lever present
    "ground": ("walk_cycle", "intercity_rail"),
}
MAX_LEVERS = 4
CATEGORY_TOLERANCE_KG = 0.05
# The clients send the total as a whole number of kilograms.
TOTAL_TOLERANCE_KG = 0.5


def _num(v) -> float | None:
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return None
    return float(v) if math.isfinite(v) else None


def _tenths(kg: float) -> int:
    return round(kg * 10)


def clean_targets(raw) -> dict[str, float]:
    """Per-category targets with unknown keys and bad values dropped."""
    out: dict[str, float] = {}
    for key in TARGET_KEYS:
        v = _num(raw.get(key)) if isinstance(raw, dict) else None
        if v is not None and v >= 0:
            out[key] = v
    return out


def _options(cat: dict) -> list[dict]:
    """A category's choices, in order: no change, each lever on its own
    (largest saving first), then the floor (all of them together)."""
    levers = [lv for lv in cat.get("levers") or [] if isinstance(lv, dict)]
    levers = [lv for lv in levers if _tenths(_num(lv.get("saving_kg")) or 0) > 0]
    levers.sort(key=lambda lv: -_tenths(lv["saving_kg"]))
    levers = levers[:MAX_LEVERS]
    key = cat.get("key")
    out = [{"saving": 0, "changes": 0, "entry": None}]
    for lv in levers:
        out.append(
            {
                "saving": _tenths(lv["saving_kg"]),
                "changes": 1,
                "entry": {
                    "category": key,
                    "code": lv.get("code"),
                    "label": lv.get("label"),
                    "saving_kg": lv["saving_kg"],
                    "params": lv.get("params") or {},
                },
            }
        )
    if key in _FLOOR_LEVERS and levers:
        wanted = _FLOOR_LEVERS[key]
        made_by = [lv for lv in levers if wanted is None or lv.get("code") in wanted]
        current, floor = _num(cat.get("current_kg")), _num(cat.get("floor_kg"))
        if made_by and current is not None and floor is not None:
            saving = _tenths(current - floor)
            if saving > _tenths(levers[0]["saving_kg"]) + 1:
                out.append(
                    {
                        "saving": saving,
                        "changes": len(made_by),
                        "entry": {
                            "category": key,
                            "code": "all",
                            "label": " + ".join(str(lv.get("label")) for lv in made_by),
                            "saving_kg": saving / 10,
                            "params": {},
                            "levers": [
                                {
                                    "code": lv.get("code"),
                                    "params": lv.get("params") or {},
                                }
                                for lv in made_by
                            ],
                        },
                    }
                )
    return out


def smallest_levers(hint: dict, need_kg: float) -> list[dict] | None:
    """The fewest changes whose measured savings reach ``need_kg``; among
    those, the set that cuts least beyond the need. ``[]`` when nothing is
    needed, ``None`` when no combination is enough. Every combination is
    tried (at most 6 options in each of 5 categories)."""
    need = _tenths(need_kg) if _num(need_kg) is not None else 0
    if need < 1:
        return []
    cats = [c for c in (hint or {}).get("categories") or [] if isinstance(c, dict)][:5]
    choices = [_options(c) for c in cats]
    best_key, best = None, None
    for combo in product(*(range(len(c)) for c in choices)):
        picked = [choices[i][j] for i, j in enumerate(combo)]
        saving = sum(p["saving"] for p in picked)
        if saving < need:
            continue
        positions = [i for i, j in enumerate(combo) if j]
        key = (sum(p["changes"] for p in picked), saving, positions, list(combo))
        if best_key is None or key < best_key:
            best_key, best = key, picked
    if best is None:
        return None
    return [p["entry"] for p in best if p["entry"] is not None]


def _state(actual: float, target: float, tolerance: float, countable: bool) -> dict:
    if not countable:
        state = "cannot_tell"
    else:
        state = "met" if actual <= target + tolerance else "missed"
    over = round(actual - target, 1) if state == "missed" else 0.0
    return {
        "target_kg": target,
        "actual_kg": actual,
        "over_kg": over,
        "state": state,
        "met": state == "met",
    }


def target_check(answer: dict, req: dict) -> dict | None:
    """The verdict for ``answer`` (a ``carbon.compute`` result) against the
    request's ``target_kg``, ``targets`` and ``previous_total_kg``; None when
    none of the three was sent."""
    target = _num(req.get("target_kg"))
    targets = clean_targets(req.get("targets"))
    previous = _num(req.get("previous_total_kg"))
    if target is None and not targets and previous is None:
        return None
    lines = answer.get("lines") or []
    hint = answer.get("targets_hint") or {}
    actual = answer["total_kg"]

    codes = {a.get("code") for a in answer.get("assumptions") or []}
    # A total that leaves out the flights or the stay is not the trip's
    # footprint: it can neither meet a target nor be "not higher".
    # A search whose flight search failed has no flight line and (unlike a
    # plan) no "flights_none" assumption: the figure is just as incomplete.
    cats_in = {c.get("key"): c.get("included") for c in answer.get("categories") or []}
    if cats_in.get("flights") is False:
        codes.add("flights_none")
    whole = bool(lines) and not (codes & set(INCOMPLETE_CODES))
    total = None
    if target is not None:
        total = _state(actual, target, TOTAL_TOLERANCE_KG, whole)

    by_key = {c["key"]: c for c in hint.get("categories") or []}
    categories, missed = [], []
    for cat in answer.get("categories") or []:
        hinted = by_key.get(cat["key"]) or {}
        tkey = hinted.get("target_key")
        if tkey not in targets:
            continue
        entry = {
            "key": cat["key"],
            "target_key": tkey,
            **_state(
                cat["kg"], targets[tkey], CATEGORY_TOLERANCE_KG, bool(cat["included"])
            ),
        }
        categories.append(entry)
        if entry["state"] == "missed":
            missed.append((entry, hinted))

    judged = {c["key"] for c in categories}
    methods = [
        ln.get("method")
        for ln in lines
        if total is not None or ln.get("category") in judged
    ]
    methods = [m for m in methods if m in _METHOD_ORDER]
    reachable, levers = True, []
    if total is not None and total["state"] == "missed":
        levers = smallest_levers(hint, total["over_kg"])
        reachable = levers is not None
    for entry, hinted in missed:
        own = smallest_levers({"categories": [hinted]}, entry["over_kg"])
        if own is None:
            reachable = False
        elif not (total is not None and total["state"] == "missed"):
            levers = (levers or []) + own
    if not reachable:
        levers = None

    return {
        "total": total,
        "categories": categories,
        "not_higher": None
        if previous is None or not whole
        else actual <= previous + CATEGORY_TOLERANCE_KG,
        "weakest_method": min(methods, key=_METHOD_ORDER.index) if methods else None,
        "flight_methods": sorted(
            {
                ln["method"]
                for ln in lines
                if ln.get("category") == "flights" and ln.get("method")
            }
        ),
        "left_out": [c for c in LEFT_OUT_CODES if c in codes],
        "floor_kg": hint.get("floor_kg"),
        "reachable": reachable,
        "levers": levers,
    }
