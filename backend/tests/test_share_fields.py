"""Public share links show listed fields only (``services/share_fields.py``)."""

import json

import pytest

from app.services import share_fields, share_public

SECRET = "PRIVATE-MARK"


def _marked(spec):
    """A value with every listed field, plus unlisted ones at each level."""
    if isinstance(spec, dict):
        out = {k: _marked(v) for k, v in spec.items()}
        return {**out, "notes": SECRET, "new_field": SECRET, "nested": {"x": SECRET}}
    if isinstance(spec, list):
        return [_marked(spec[0])]
    if spec is share_fields._LAYOUT:
        return {
            "fingerprint": "1abc",
            "positions": {"1-morning": "2-evening", "2-evening": None, SECRET: SECRET},
            "note": SECRET,
        }
    return "shown"


SELECTIONS = {
    **_marked(share_fields.SELECTIONS),
    "itinerary_notes": {"1-morning": SECRET},
    "itinerary_edits": {"1-morning": {"activity": SECRET}},
    "packing_list": {"categories": [{"name": SECRET}], "checked_items": [SECRET]},
}
PLAN = {
    "name": "Trip",
    "created_at": "2026-01-01",
    "updated_at": "2026-01-02",
    "search_data": {
        "destination": "Tokyo",
        "origin": "Oslo",
        "departure_date": "2026-08-10",
        "interests": ["food", {"x": SECRET}],
        "nationality": SECRET,
        "budget_usd": SECRET,
        "pace": {"x": SECRET},
    },
    "selections": SELECTIONS,
}


@pytest.mark.parametrize(
    "body",
    [
        share_public.sanitize_legacy_plan(PLAN),
        share_public.sanitize_plan(PLAN, {}, None),
        share_public.sanitize_plan(PLAN, {"dates": "month"}, None),
        share_public.sanitize_plan(
            PLAN, {"dates": "exact", "show_origin": True, "show_name": True}, "Jo"
        ),
    ],
)
def test_nothing_unlisted_is_public(body):
    assert SECRET not in json.dumps(body)
    assert body["search_data"]["destination"] == "Tokyo"
    assert body["search_data"]["interests"] == ["food"]
    assert body["selections"]["hotel"]["name"] == "shown"
    assert body["selections"]["itinerary"]["days"][0]["slots"][0]["activity"] == "shown"


def test_an_older_link_keeps_its_dates_origin_and_moves():
    body = share_public.sanitize_legacy_plan(PLAN)
    assert body["search_data"]["origin"] == "Oslo"
    assert body["search_data"]["departure_date"] == "2026-08-10"
    assert body["selections"]["flight"]["outbound"]["departure_time"] == "shown"
    assert body["selections"]["itinerary_layout"] == {
        "fingerprint": "1abc",
        "positions": {"1-morning": "2-evening", "2-evening": None},
    }


def test_values_of_another_type_are_dropped():
    pick = share_fields.public_selections
    assert pick("x") == {} and pick(None) == {}
    odd = {
        "hotel": ["x"],
        "activities": {"name": "x"},
        "tips": ["x", {"title": {"deep": "x"}}, {"title": "T"}],
        "sim": {"price_usd": float("nan"), "provider": None},
        "itinerary_layout": {"fingerprint": "UP!", "positions": {}},
    }
    assert pick(odd) == {"tips": [{}, {"title": "T"}], "sim": {"provider": None}}


def test_layovers_selection_survives_public_selections():
    """A layover added to the plan is whitelisted (generic guidance + public
    URLs only), so it appears on public shares. A stray field is dropped."""
    sel = {
        "layovers": [
            {
                "airport_code": "ICN",
                "leg_key": "out|JFK-ICN",
                "title": "Layover at ICN (3h)",
                "summary": "A 3h layover at Incheon.",
                "bullets": ["Check bags are through-checked"],
                "sources": [
                    {
                        "title": "Incheon Airport — Transit",
                        "url": "https://www.airport.kr/transit",
                        "publisher": "airport.kr",
                        "as_of": "2026-01-15",
                    }
                ],
                "secret_field": "should not survive",
            }
        ]
    }
    out = share_fields.public_selections(sel)
    assert out == {
        "layovers": [
            {
                "airport_code": "ICN",
                "leg_key": "out|JFK-ICN",
                "title": "Layover at ICN (3h)",
                "summary": "A 3h layover at Incheon.",
                "bullets": ["Check bags are through-checked"],
                "sources": [
                    {
                        "title": "Incheon Airport — Transit",
                        "url": "https://www.airport.kr/transit",
                        "publisher": "airport.kr",
                        "as_of": "2026-01-15",
                    }
                ],
            }
        ]
    }


def test_long_text_and_lists_are_cut():
    out = share_fields.public_selections({"tips": [{"title": "x" * 9000}] * 500})
    assert len(out["tips"]) == share_fields.MAX_ITEMS
    assert len(out["tips"][0]["title"]) == share_fields.MAX_TEXT


def test_a_shared_fare_says_what_its_price_covers():
    """The page needs it to total a live (whole-party) and a per-person fare."""
    fares = [{"price_usd": 900, "live_fare": True}, {"price_usd": 100}]
    shown = share_fields.public_selections({"flight": fares[0], "flights": fares})
    assert shown == {"flight": fares[0], "flights": fares}
