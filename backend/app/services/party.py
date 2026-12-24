"""What the budget covers, said the same way to every agent.

The budget on a request (``budget_usd``) is for the whole party and the whole
trip. Agents used to be told different things ("total", "/person", or
nothing), so each could read it differently.
"""

from __future__ import annotations


def party_size(request) -> int:
    n = getattr(request, "num_travelers", 1)
    return n if isinstance(n, int) and not isinstance(n, bool) and n >= 1 else 1


def budget_line(request) -> str:
    """'$3000 total for the whole party of 2 traveller(s), whole trip', or
    'flexible' without a budget."""
    budget = getattr(request, "budget_usd", None)
    if not budget:
        return "flexible"
    return (
        f"${int(budget)} total for the whole party of {party_size(request)} "
        "traveller(s), whole trip"
    )


def budget_per_person_per_day(request, days: int) -> float | None:
    budget = getattr(request, "budget_usd", None)
    if not budget:
        return None
    return round(budget / party_size(request) / max(1, days), 2)
