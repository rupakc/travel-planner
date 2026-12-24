"""Guarded quantities (services/quantity.py)."""

import random

import pytest

from app.services import quantity as Q
from app.services.quantity import Quantity, UnitError


def usd(lo, hi=None, basis="agent", unit="USD/trip"):
    return Quantity(lo, lo if hi is None else hi, unit, basis)


def test_units_never_mix():
    with pytest.raises(UnitError):
        Q.add(usd(100, unit="USD/person"), usd(100))
    with pytest.raises(UnitError):
        Q.total([usd(100, unit="USD/person"), usd(100)])
    with pytest.raises(UnitError):
        Q.sure_low([usd(100, unit="kg/trip", basis="observed"), usd(100)])


def test_weaker_basis_wins():
    assert Q.add(usd(1, basis="observed"), usd(1, basis="agent")).basis == "agent"
    assert Q.weaker("published", "factor") == "factor"
    with pytest.raises(ValueError):
        Q.weaker("observed", "hearsay")


def test_per_trip():
    nightly = Q.exact(14000, "USD/room-night", "agent")
    assert Q.per_trip(nightly, nights=6, rooms=2) == usd(168000)
    assert Q.per_trip(Q.exact(500, "USD/person", "agent"), travellers=3) == usd(1500)
    assert Q.per_trip(Q.exact(900, "USD/room-stay", "agent"), rooms=2) == usd(1800)
    assert Q.per_trip(usd(700), travellers=4, nights=9, rooms=3) == usd(700)
    with pytest.raises(UnitError):
        Q.per_trip(Q.exact(5, "kg/trip", "factor"))


def test_assumed_count_lowers_basis():
    nightly = Q.exact(14000, "USD/room-night", "observed")
    assert Q.per_trip(nightly, nights=2, rooms=1, assumed=True).basis == "estimate"
    assert Q.per_trip(nightly, nights=2, rooms=1).basis == "observed"
    # nothing is multiplied for a whole-trip amount, so nothing is assumed
    assert Q.per_trip(usd(5, basis="observed"), assumed=True).basis == "observed"
    # an assumption never raises a weak basis
    weak = Q.exact(100, "USD/person", "agent")
    assert Q.per_trip(weak, travellers=2, assumed=True).basis == "agent"


def test_unknown_is_not_zero():
    q = usd(100000)
    assert Q.total([q, None]) == (q, 1)
    assert Q.compare(q, 1, 300000) == "cannot_tell"
    assert Q.total([None, None]) == (None, 2)
    assert Q.total([]) == (None, 0)
    assert Q.compare(None, 0, 300000) == "cannot_tell"


def test_over_needs_observed():
    seen = [usd(200000, basis="observed"), usd(150000, basis="observed")]
    t, unknown = Q.total(seen)
    assert Q.compare(t, unknown, 300000, Q.sure_low(seen)) == "over"
    told = [usd(200000), usd(150000)]
    t, unknown = Q.total(told)
    assert Q.sure_low(told) == 0
    assert Q.compare(t, unknown, 300000, Q.sure_low(told)) == "may_be_over"


def test_may_be_over_beats_unknown():
    assert Q.compare(usd(310000), 1, 300000) == "may_be_over"


def test_depends_and_within():
    assert Q.compare(usd(250000, 350000), 0, 300000) == "depends"
    assert Q.compare(usd(250000, 300000), 0, 300000) == "within"


@pytest.mark.parametrize(
    "make",
    [
        lambda: usd(1.5),
        lambda: usd(True),
        lambda: usd(-1),
        lambda: usd(5, 4),
        lambda: usd(1, unit="EUR/trip"),
        lambda: usd(1, basis="guess"),
        lambda: Q.per_trip(Q.exact(1, "USD/person", "agent"), travellers=0),
        lambda: Q.per_trip(Q.exact(1, "USD/person", "agent"), travellers=True),
        lambda: Q.per_trip(usd(1), nights=1.0),
        lambda: Q.compare(usd(1), 0, -1),
        lambda: Q.compare(usd(1), 0, 1.0),
        lambda: Q.compare(usd(1), -1, 1),
    ],
)
def test_bad_values(make):
    with pytest.raises(ValueError):
        make()


def test_sound_on_random_totals():
    rng = random.Random(7)
    for _ in range(5000):
        lines, true_total = [], 0
        for _ in range(rng.randint(1, 6)):
            if rng.random() < 0.2:
                lines.append(None)
                true_total += rng.randint(0, 200000)
                continue
            lo = rng.randint(0, 200000)
            hi = lo + rng.choice([0, 0, rng.randint(0, 100000)])
            basis = rng.choice(Q.BASES)
            lines.append(usd(lo, hi, basis))
            # an observed figure is the true one; others are true within range
            true_total += (
                lo if basis == "observed" and lo == hi else rng.randint(lo, hi)
            )
        limit = rng.randint(0, 600000)
        t, unknown = Q.total(lines)
        verdict = Q.compare(t, unknown, limit, Q.sure_low(lines))
        if verdict in ("over", "may_be_over"):
            assert t is not None and t.lo > limit
        if verdict == "over":
            assert true_total > limit
        if verdict == "within":
            assert unknown == 0 and true_total <= limit
