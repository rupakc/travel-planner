"""Guarded quantities: amounts that carry their unit and how they were obtained.

Money and carbon figures in this app come from very different places: a live
fare read from a booking site, a published factor, or a number an AI agent
wrote. Adding them as bare floats loses that, and mixes units (a price per
person added to a price for the whole party). A :class:`Quantity` keeps the
unit, a low and a high end, and a *basis*; sums refuse mixed units and take
the weakest basis; a line with no figure stays unknown, never zero.

Amounts are integers (cents, or tenths of a kilogram) so sums are exact.
Design: docs/Verification-Architecture.md, sections 11.9 and F19. Pure.
"""

from __future__ import annotations

from dataclasses import dataclass

BASES = ("agent", "estimate", "factor", "published", "observed")  # weakest first
UNITS = ("USD/trip", "USD/person", "USD/room-night", "USD/room-stay", "kg/trip")
VERDICTS = ("over", "may_be_over", "cannot_tell", "within", "depends")


class UnitError(ValueError):
    """Two quantities of different units were combined, or a unit is unknown."""


def _is_int(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


@dataclass(frozen=True)
class Quantity:
    lo: int
    hi: int
    unit: str
    basis: str

    def __post_init__(self) -> None:
        if self.unit not in UNITS:
            raise UnitError(f"unknown unit: {self.unit!r}")
        if self.basis not in BASES:
            raise ValueError(f"unknown basis: {self.basis!r}")
        if not _is_int(self.lo) or not _is_int(self.hi):
            raise ValueError("amounts must be integers")
        if self.lo < 0 or self.lo > self.hi:
            raise ValueError("amounts must satisfy 0 <= lo <= hi")


def exact(value: int, unit: str, basis: str) -> Quantity:
    return Quantity(value, value, unit, basis)


def weaker(a: str, b: str) -> str:
    """The weaker of two bases."""
    for basis in (a, b):
        if basis not in BASES:
            raise ValueError(f"unknown basis: {basis!r}")
    return a if BASES.index(a) <= BASES.index(b) else b


def add(a: Quantity, b: Quantity) -> Quantity:
    if a.unit != b.unit:
        raise UnitError(f"cannot add {a.unit} and {b.unit}")
    return Quantity(a.lo + b.lo, a.hi + b.hi, a.unit, weaker(a.basis, b.basis))


def _count(name: str, v) -> int:
    if not _is_int(v) or v < 1:
        raise ValueError(f"{name} must be an integer of 1 or more")
    return v


def per_trip(
    q: Quantity,
    *,
    travellers: int = 1,
    nights: int = 1,
    rooms: int = 1,
    assumed: bool = False,
) -> Quantity:
    """``q`` as an amount for the whole trip and party.

    ``assumed=True`` says one of the counts is our own assumption (rooms by a
    default rule, say); the result is then at most an ``estimate``.
    """
    travellers = _count("travellers", travellers)
    nights = _count("nights", nights)
    rooms = _count("rooms", rooms)
    if q.unit == "USD/trip":
        return q
    if q.unit == "USD/person":
        factor = travellers
    elif q.unit == "USD/room-night":
        factor = nights * rooms
    elif q.unit == "USD/room-stay":
        factor = rooms
    else:
        raise UnitError(f"cannot convert {q.unit} to USD/trip")
    basis = weaker(q.basis, "estimate") if assumed else q.basis
    return Quantity(q.lo * factor, q.hi * factor, "USD/trip", basis)


def _known(lines: list[Quantity | None]) -> list[Quantity]:
    known = [q for q in lines if q is not None]
    if len({q.unit for q in known}) > 1:
        raise UnitError("lines differ in unit")
    return known


def total(lines: list[Quantity | None]) -> tuple[Quantity | None, int]:
    """The sum of the known lines, and how many lines are unknown."""
    known = _known(lines)
    unknown = len(lines) - len(known)
    if not known:
        return None, unknown
    out = known[0]
    for q in known[1:]:
        out = add(out, q)
    return out, unknown


def sure_low(lines: list[Quantity | None]) -> int:
    """What the trip costs at the very least: the low ends of the lines that
    were observed. Every other line could, for all we know, be lower."""
    return sum(q.lo for q in _known(lines) if q.basis == "observed")


def compare(q: Quantity | None, unknown: int, limit: int, sure_lo: int = 0) -> str:
    """How a total stands against a limit, in one of five words.

    ``over`` only on observed amounts; ``may_be_over`` when even the low end
    of the figures we have is above the limit; ``cannot_tell`` while a line
    is unknown; ``within`` when the high end fits; else ``depends`` (on which
    option is chosen). The caller keeps ``sure_lo <= q.lo``.
    """
    for name, v in (("limit", limit), ("unknown", unknown), ("sure_lo", sure_lo)):
        if not _is_int(v) or v < 0:
            raise ValueError(f"{name} must be an integer of 0 or more")
    if sure_lo > limit:
        return "over"
    if q is not None and q.lo > limit:
        return "may_be_over"
    if unknown > 0 or q is None:
        return "cannot_tell"
    if q.hi <= limit:
        return "within"
    return "depends"
