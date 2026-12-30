"""Per-leg CO2e for transport options, from the DESNZ ground factors.

Pure and deterministic (factors from the committed carbon_factors.json via
carbon.factors()). Party totals, matching the carbon card: passenger.km modes
(rail/bus) scale with travellers; vehicle.km modes (car) do not. Every result
is a labelled estimate (basis "factor"); unknown mode / no distance → (None, None).
"""

from .carbon import factors

# mode → ground factor key in carbon_factors.json
_MODE_FACTOR = {
    "train": "rail_national",
    "bus": "coach",
    "car": "car_average",
}
# vehicle.km basis: the whole vehicle, independent of occupancy
_VEHICLE_MODES = {"car"}


def option_carbon_kg(
    mode: str,
    distance_km: float | None,
    travelers: int = 1,
    international: bool = False,
) -> tuple[float | None, str | None]:
    """CO2e (kg, "factor") for one ground option over ``distance_km`` for the
    party, or (None, None) when the mode is unknown or the distance is missing."""
    if not distance_km or distance_km <= 0:
        return None, None
    key = _MODE_FACTOR.get(mode)
    if mode == "train" and international:
        key = "rail_international"
    if not key:
        return None, None
    factor = factors().get("ground", {}).get(key)
    if not factor or "value" not in factor:
        return None, None
    multiplier = 1 if mode in _VEHICLE_MODES else max(1, int(travelers or 1))
    return round(distance_km * factor["value"] * multiplier, 1), "factor"


def cheapest_option(leg: dict) -> dict | None:
    """The leg's option with the smallest usable ``price["amount"]``.

    None/≤0 prices sort last (treated as +inf); ties and all-unpriced legs
    keep the first option's position (stable). Returns None when the leg has
    no options.
    """
    options = [o for o in ((leg or {}).get("options") or []) if isinstance(o, dict)]
    if not options:
        return None

    def _key(indexed):
        i, opt = indexed
        amount = ((opt or {}).get("price") or {}).get("amount")
        try:
            amount = float(amount)
        except (TypeError, ValueError):
            amount = None
        rank = amount if (amount is not None and amount > 0) else float("inf")
        return (rank, i)

    return min(enumerate(options), key=_key)[1]
