"""The rule-based checks that join the Trip Health Check.

Today that is one: the money ledger's budget check (``services/trip_cost.py``).
The time engine of docs/Verification-Architecture.md (step 1) will join
here. Everything is pure and instant; ``TRIP_LEDGERS_ENABLED=false`` turns it
off, and the audit is then the reviewing agent's alone.
"""

from __future__ import annotations

from collections.abc import Callable

from ..core.config import settings
from . import trip_cost


def ledger_for(request, results: dict, itinerary: dict | None) -> dict:
    return trip_cost.search_ledger(request, results, itinerary)


def run(request, results: dict, itinerary: dict | None) -> dict | None:
    """``{"findings", "budget_check"}`` for one plan version, or None when
    the checks are off or the trip has no budget."""
    if not settings.trip_ledgers_enabled:
        return None
    ledger = ledger_for(request, results, itinerary)
    check = trip_cost.budget_check(ledger)
    if check is None:
        return None
    return {"findings": trip_cost.ledger_findings(ledger), "budget_check": check}


def for_search(request, results: dict) -> Callable[[dict | None], dict | None]:
    """The check as the optimisation loop wants it: itinerary in, result out."""
    return lambda itinerary: run(request, results, itinerary)
