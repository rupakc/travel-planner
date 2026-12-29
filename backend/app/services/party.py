"""What the budget covers, said the same way to every agent.

The budget on a request (``budget_usd``) is for the whole party and the whole
trip. Agents used to be told different things ("total", "/person", or
nothing), so each could read it differently.

The saved Preferences setting ``budget_category`` (low / medium / high) is
something else: a **spending style**, a hint about the kind of places the
traveller usually likes. It is never an amount of money. It used to be
turned into $1,000 / $3,000 / $8,000 and sent to the agents as if the
traveller had typed that budget, whatever the party size or the length of
the trip. ``spending_style_hint`` is the one wording every prompt uses.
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


# The saved Preferences ``budget_category`` values, in the words the
# Preferences screen shows beside each one.
SPENDING_STYLES: dict[str, tuple[str, str]] = {
    "low": ("Budget", "hostels, street food, public transport"),
    "medium": ("Mid-range", "comfortable hotels, nice restaurants"),
    "high": ("Luxury", "premium hotels, fine dining, private tours"),
}

# "medium" is also what the database holds for someone who never chose, so
# it is never sent to an agent as a choice: only these two are.
_STYLES_SENT = frozenset({"low", "high"})


def spending_style_of(preferences) -> str | None:
    """The saved spending style when it is one an agent should hear about
    (``low`` or ``high``), else ``None``. ``medium`` is the stored default of
    a traveller who never chose, so it says nothing."""
    if not isinstance(preferences, dict):
        return None
    style = preferences.get("budget_category")
    return style if isinstance(style, str) and style in _STYLES_SENT else None


def spending_style_label(style) -> str | None:
    """'Luxury (premium hotels, fine dining, private tours)', or ``None`` for
    a value that is not a known style."""
    known = SPENDING_STYLES.get(style) if isinstance(style, str) else None
    return f"{known[0]} ({known[1]})" if known else None


def spending_style_hint(style) -> str | None:
    """The one sentence that tells a model about the saved spending style:
    a hint, never a budget."""
    label = spending_style_label(style)
    if not label:
        return None
    return (
        f"SPENDING STYLE (a hint from the traveller's saved preferences, NOT a "
        f"budget): the traveller usually travels in this style: {label}. No amount of money comes with it: never turn it "
        "into a budget figure, never say the trip is over or under budget "
        "because of it, and never call it a limit."
    )


def clear_client_style(request) -> None:
    """Routes that do not read the caller's Preferences call this: the style
    is only ever set by the server, so a value a client sent is dropped."""
    if hasattr(request, "spending_style"):
        request.spending_style = None


def apply_spending_style(request, preferences) -> None:
    """Set ``request.spending_style`` from the caller's saved preferences
    (server-side, never from the client). A request that carries a budget
    gets none: the amount the traveller typed is the wish, and a style
    beside it could only contradict it."""
    if not hasattr(request, "spending_style"):
        return
    style = spending_style_of(preferences)
    request.spending_style = (
        style if style and not getattr(request, "budget_usd", None) else None
    )
