"""What the budget and a price cover, the same everywhere: the budget is the
whole party's; a live fare is the party's total, an AI fare is per person."""

from datetime import date
from types import SimpleNamespace

from app.agents import static_results as s
from app.agents.travel_ease_agent import _per_day_budget
from app.core.config import settings
from app.schemas.request import TravelSearchRequest
from app.services import party, trip_checks
from app.services.compare import summarize_destination
from app.services.serp_flights import _build_params


def _req(**kw) -> TravelSearchRequest:
    base = dict(
        origin="JFK",
        destination="Tokyo, Japan",
        departure_date=date(2027, 4, 1),
        return_date=date(2027, 4, 8),
        nationality="American",
        num_travelers=2,
        budget_usd=3000,
    )
    base.update(kw)
    return TravelSearchRequest(**base)


def test_budget_line_names_the_party():
    assert party.budget_line(_req()) == (
        "$3000 total for the whole party of 2 traveller(s), whole trip"
    )
    assert party.budget_line(_req(budget_usd=None)) == "flexible"
    assert party.party_size(SimpleNamespace(num_travelers=True)) == 1
    assert party.party_size(SimpleNamespace()) == 1


def test_every_agent_prompt_says_the_same_about_the_budget():
    """No agent is told "/person", and none gets a bare figure."""
    from pathlib import Path

    agents = Path(__file__).resolve().parents[1] / "app" / "agents"
    for name in (
        "flights_agent.py",
        "hotels_agent.py",
        "getting_around_agent.py",
        "discovery_agent.py",
        "chat_itinerary_agent.py",
    ):
        text = (agents / name).read_text()
        assert "budget_line(request)" in text, name
        assert "/person" not in text, name
        assert "str(int(request.budget_usd))" not in text, name


def test_per_day_budget_is_per_person():
    assert party.budget_per_person_per_day(_req(), 7) == round(3000 / 2 / 7, 2)
    assert _per_day_budget(_req(num_travelers=1), 7) == round(3000 / 7, 2)
    assert _per_day_budget(_req(budget_usd=None), 7) is None


def test_travel_ease_cost_score_divides_the_budget_by_the_party():
    solo = s.get_confidence_score(_req(num_travelers=1))["sub_scores"]["cost_vs_budget"]
    four = s.get_confidence_score(_req(num_travelers=4))["sub_scores"]["cost_vs_budget"]
    # the same $3,000 goes four times less far for four travellers
    assert four["score"] < solo["score"]
    assert "for 4 travellers" in four["note"]
    assert "travellers" not in solo["note"]
    assert four["tip"] and not solo["tip"]


def test_live_price_filter_is_per_person_but_google_prices_the_party():
    assert _build_params("k", _req(), {"max_price_usd": 500.99})["max_price"] == "1001"
    assert (
        _build_params("k", _req(num_travelers=1), {"max_price_usd": 500.99})[
            "max_price"
        ]
        == "500"
    )


def _fare(price, live):
    f = {
        "price_usd": price,
        "outbound": {"airline": "ANA", "stops": 0, "duration_minutes": 600},
    }
    if live:
        f["live_fare"] = True
    return {"results": [f]}


def test_compare_reads_a_live_fare_as_the_party_total():
    live = summarize_destination(_req(), _fare(1600, True), None, None, None, None)
    ai = summarize_destination(_req(), _fare(800, False), None, None, None, None)
    assert live["flight"]["price_covers"] == "party"
    assert ai["flight"]["price_covers"] == "person"
    # per traveller both are $800
    assert live["estimate"]["flight_usd"] == ai["estimate"]["flight_usd"] == 800
    assert live["estimate"]["total_usd"] == ai["estimate"]["total_usd"]


def test_trip_checks_switch(monkeypatch):
    results = {
        "flights": _fare(2000, False),
        "hotels": {"results": [{"name": "H", "price_per_night_usd": 100}]},
    }
    out = trip_checks.run(_req(), results, None)
    assert out["budget_check"]["verdict"] == "may_be_over"
    assert [f["id"] for f in out["findings"]] == ["budget-over-budget-ledger"]
    assert trip_checks.run(_req(budget_usd=None), results, None) is None
    monkeypatch.setattr(settings, "trip_ledgers_enabled", False)
    assert trip_checks.run(_req(), results, None) is None
