"""Guard that the detail-enrichment prompt contracts stay intact.

The "View details" / "Book" modal on the frontend relies on a set of optional,
additive per-item fields documented in the agent prompt files (`.agents/*.md`).
These are prompt-only changes (no Python schema), so this test asserts the new
field names and the strict no-fabrication / real-URL rules remain present in the
prompts and that no pre-existing load-bearing field was dropped.
"""

from pathlib import Path

import pytest

AGENTS_DIR = Path(__file__).resolve().parents[2] / ".agents"


def _read(name: str) -> str:
    path = AGENTS_DIR / name
    assert path.exists(), f"missing agent prompt: {path}"
    return path.read_text(encoding="utf-8")


# New optional detail keys each prompt must document, plus existing fields that
# the modal / Book button depend on and must NOT be removed.
EXPECTED = {
    "activities.md": [
        "highlights",
        "duration",
        "best_time",
        "whats_included",
        "price_usd",  # existing, must stay
    ],
    "places.md": [
        "why_visit",
        "visit_duration",
        "best_time",
        "highlights",
        "info_url",  # existing, server-set, must stay
    ],
    "hotels.md": [
        "amenities",
        "why_pick",
        "neighborhood",
        "booking_url",  # existing, must stay
        "price_per_night_usd",  # existing, must stay
        "review_score",  # existing, must stay
    ],
    "walking_tours.md": [
        "highlights",
        "meeting_point",
        "duration",
        "languages",
    ],
    "events.md": [
        "description",
        "venue",
        "url",
    ],
    "shopping.md": [
        "kind",
        "things_to_buy",
        "where_to_buy",
        "price_note",
        "local_impact",
        "info_url",  # server-set, must stay null from the model
    ],
    "flights.md": [
        "booking_url",  # existing, must stay
    ],
}


@pytest.mark.parametrize("filename,fields", EXPECTED.items())
def test_detail_fields_documented(filename, fields):
    text = _read(filename)
    for field in fields:
        assert field in text, f"{filename} no longer documents `{field}`"


@pytest.mark.parametrize("filename", EXPECTED.keys())
def test_no_fabrication_rule_present(filename):
    """Every edited prompt must carry an explicit anti-fabrication instruction."""
    text = _read(filename).lower()
    assert "fabricat" in text or "never invent" in text or "do not fabricate" in text, (
        f"{filename} is missing an explicit no-fabrication rule"
    )


@pytest.mark.parametrize(
    "filename",
    [
        "activities.md",
        "places.md",
        "hotels.md",
        "walking_tours.md",
        "events.md",
        "flights.md",
        "shopping.md",
    ],
)
def test_json_only_contract_intact(filename):
    """The 'JSON only, no prose' contract must remain in each prompt."""
    text = _read(filename).lower()
    assert "json" in text


def test_events_url_is_conditional():
    """Events `url` must be gated on being a real page (Book button is optional)."""
    text = _read("events.md").lower()
    assert "omit" in text and "url" in text
    # Must warn against inventing URLs.
    assert "invent" in text or "guess" in text


def test_walking_tours_keeps_no_url_rule():
    """Walking tours must still forbid the agent from emitting URLs directly."""
    text = _read("walking_tours.md").lower()
    assert "never output urls" in text
