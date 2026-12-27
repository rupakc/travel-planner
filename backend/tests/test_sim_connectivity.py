"""SIM v2 — portable WiFi / pocket routers + Starlink availability.

The static seed and the SIM agent must emit the additive ``portable_wifi`` and
``starlink`` blocks in the frozen shape alongside the existing ``plans`` list,
be honest about Starlink availability (never a guessed definite yes/no), always
carry ``starlink.as_of``, and never surface a model-invented booking URL.
"""

from datetime import date

import pytest

from app.agents import static_results as s
from app.agents.sim_agent import SimAgent
from app.core.config import settings
from app.schemas.request import TravelSearchRequest


def _req(destination: str) -> TravelSearchRequest:
    return TravelSearchRequest.model_construct(
        origin="New York",
        destination=destination,
        departure_date=date(2026, 5, 1),
        return_date=date(2026, 5, 8),
        nationality="American",
        budget_usd=3000,
        num_travelers=2,
    )


# ── Static shape ─────────────────────────────────────────────────────────────


def test_static_sim_carries_additive_blocks_without_touching_plans():
    out = s.get_static_sim(_req("Tokyo, Japan"))
    assert isinstance(out["plans"], list) and out["plans"]  # unchanged
    assert "portable_wifi" in out and "starlink" in out


def test_portable_wifi_shape_and_location_tags():
    pw = s.get_static_sim(_req("Tokyo, Japan"))["portable_wifi"]
    assert pw["available"] is True
    assert pw["items"]
    for it in pw["items"]:
        assert it["name"]
        assert it["type"] in ("rental", "purchase")
        assert isinstance(it["locations"], list) and it["locations"]
        # Static seed never invents a booking URL.
        assert it["booking_url"] is None
    # Japan's country-specific provider leads, then the global fallbacks.
    names = [it["name"] for it in pw["items"]]
    assert any("NINJA" in n for n in names)
    assert any("GlocalMe" in n for n in names)


def test_portable_wifi_global_options_everywhere():
    """A destination with no local pocket-WiFi market still gets global routers."""
    pw = s.get_static_sim(_req("Reykjavik, Iceland"))["portable_wifi"]
    assert pw["available"] is True
    assert all(
        isinstance(it["locations"], list) and it["locations"] for it in pw["items"]
    )


# ── Starlink: always an as-of year, honest tri-state availability ────────────


def test_starlink_as_of_is_always_present():
    for dest in ("Tokyo, Japan", "Reykjavik, Iceland", "Mumbai, India", "Dubai, UAE"):
        sl = s.get_static_sim(_req(dest))["starlink"]
        assert sl["as_of"], dest
        assert sl["available"] in (True, False, None), dest
        assert isinstance(sl["locations"], list)


def test_starlink_available_true_tags_locations():
    sl = s.get_static_sim(_req("Tokyo, Japan"))["starlink"]
    assert sl["available"] is True
    assert sl["service"]
    assert sl["locations"]  # precise place tags present when available


def test_starlink_unknown_destination_is_null_not_a_guess():
    """When coverage cannot be determined we say so — never a definite yes/no."""
    sl = s.get_static_sim(_req("Reykjavik, Iceland"))["starlink"]
    assert sl["available"] is None
    assert sl["as_of"]
    assert sl["locations"] == []


def test_starlink_pending_country_is_false_with_reason():
    sl = s.get_static_sim(_req("Mumbai, India"))["starlink"]
    assert sl["available"] is False
    assert "pending" in sl["notes"].lower()


# ── Agent prompt + backfill ──────────────────────────────────────────────────


def test_sim_prompt_asks_for_both_blocks():
    prompt = SimAgent(settings.agents_dir).definition.system_prompt.lower()
    assert "portable_wifi" in prompt or "portable wifi" in prompt
    assert "starlink" in prompt
    assert "as_of" in prompt


def test_sim_prompt_asks_for_sources():
    prompt = SimAgent(settings.agents_dir).definition.system_prompt.lower()
    assert "sources" in prompt
    assert "publisher" in prompt


def test_backfill_adds_missing_blocks_from_static():
    agent = SimAgent(settings.agents_dir)
    result = {"plans": [{"provider": "Airalo"}]}  # model omitted the new blocks
    agent._backfill_connectivity(result, "Tokyo, Japan")
    assert result["portable_wifi"]["items"]
    assert result["starlink"]["as_of"]
    assert result["starlink"]["available"] is True


def test_backfill_never_leaves_a_guessed_starlink_yes_no():
    agent = SimAgent(settings.agents_dir)
    # A malformed availability ("yes") is coerced to the honest null tri-state.
    result = {
        "plans": [],
        "starlink": {"available": "yes", "service": "Roam", "locations": []},
    }
    agent._backfill_connectivity(result, "Nowhereland")
    assert result["starlink"]["available"] is None
    assert result["starlink"]["as_of"]  # always filled


def test_backfill_clamps_model_starlink_to_curated_table():
    agent = SimAgent(settings.agents_dir)
    # Known country the curated table marks NOT available (India, pending): a
    # hallucinated model "available: true" must be overridden to the verified
    # value — no false positive can reach the UI.
    result = {
        "plans": [],
        "starlink": {"available": True, "service": "Roam", "locations": ["India"]},
    }
    agent._backfill_connectivity(result, "Mumbai, India")
    assert result["starlink"]["available"] is False
    # Unknown country (not in the table): a model "available: true" is a guess,
    # so it is downgraded to the honest null (unconfirmed), never shown.
    result2 = {
        "plans": [],
        "starlink": {"available": True, "service": "Roam", "locations": ["Narnia"]},
    }
    agent._backfill_connectivity(result2, "Reykjavik, Iceland")
    assert result2["starlink"]["available"] is None
    assert result2["starlink"]["as_of"]


def test_backfill_strips_model_written_booking_url():
    agent = SimAgent(settings.agents_dir)
    result = {
        "plans": [],
        "portable_wifi": {
            "available": True,
            "items": [
                {"name": "Made Up WiFi", "booking_url": "not a real url"},
                {"name": "Another", "booking_url": "https://example.com/book"},
            ],
            "notes": "",
        },
        "starlink": {
            "available": True,
            "service": "Roam",
            "locations": ["X"],
            "as_of": "2026",
        },
    }
    agent._backfill_connectivity(result, "Tokyo, Japan")
    items = result["portable_wifi"]["items"]
    assert items[0]["booking_url"] is None  # junk URL dropped
    assert items[1]["booking_url"] == "https://example.com/book"  # clean URL kept


def test_backfill_leaves_errors_untouched():
    agent = SimAgent(settings.agents_dir)
    result = {"error": "boom"}
    agent._backfill_connectivity(result, "Tokyo, Japan")
    assert result == {"error": "boom"}


# ── Sources (SIM v2 — grounded provenance, clean-URL gated) ──────────────────


def test_static_portable_wifi_items_carry_clean_sources():
    """Every static portable-WiFi item carries a real official source link."""
    pw = s.get_static_sim(_req("Tokyo, Japan"))["portable_wifi"]
    for it in pw["items"]:
        assert isinstance(it.get("sources"), list) and it["sources"], it["name"]
        for src in it["sources"]:
            assert src["url"] and SimAgent._is_clean_url(src["url"]), it["name"]
            assert src.get("publisher")
            assert src.get("as_of")


def test_static_starlink_carries_clean_sources():
    """The Starlink block cites its official availability source (any tri-state)."""
    for dest in ("Tokyo, Japan", "Mumbai, India", "Reykjavik, Iceland"):
        sl = s.get_static_sim(_req(dest))["starlink"]
        assert isinstance(sl.get("sources"), list) and sl["sources"], dest
        for src in sl["sources"]:
            assert src["url"] and SimAgent._is_clean_url(src["url"]), dest


def test_verify_sim_provenance_drops_unclean_but_keeps_clean():
    agent = SimAgent(settings.agents_dir)
    data = {
        "plans": [],
        "portable_wifi": {
            "available": True,
            "items": [
                {
                    "name": "Cited WiFi",
                    "sources": [
                        {"title": "ok", "url": "https://provider.example/info"},
                        {"title": "junk", "url": "not a url"},
                        {"title": "pdf", "url": "https://provider.example/x.pdf"},
                        {"title": "ad", "url": "https://facebook.com/provider"},
                    ],
                },
            ],
        },
        "starlink": {
            "available": True,
            "service": "Roam",
            "locations": ["X"],
            "as_of": "2026",
            "sources": [
                {"title": "map", "url": "https://www.starlink.com/map"},
                {"title": "bad", "url": "ftp://nope"},
            ],
        },
    }
    agent._verify_sim_provenance(data)
    item_srcs = data["portable_wifi"]["items"][0]["sources"]
    assert [x["url"] for x in item_srcs] == ["https://provider.example/info"]
    sl_srcs = data["starlink"]["sources"]
    assert [x["url"] for x in sl_srcs] == ["https://www.starlink.com/map"]


def test_verify_sim_provenance_tolerates_absent_sources():
    agent = SimAgent(settings.agents_dir)
    # No `sources` key anywhere → untouched, no crash.
    data = {
        "plans": [],
        "portable_wifi": {"available": True, "items": [{"name": "Plain"}]},
        "starlink": {"available": False, "as_of": "2026"},
    }
    agent._verify_sim_provenance(data)
    assert "sources" not in data["portable_wifi"]["items"][0]
    assert "sources" not in data["starlink"]
    # Errors and non-dicts are left untouched.
    err = {"error": "boom"}
    agent._verify_sim_provenance(err)
    assert err == {"error": "boom"}


def test_run_backfill_then_verify_keeps_static_sources_clean():
    """After backfill the static sources survive provenance verification."""
    agent = SimAgent(settings.agents_dir)
    result = s.get_static_sim(_req("Tokyo, Japan"))
    agent._verify_sim_provenance(result)
    assert all(it["sources"] for it in result["portable_wifi"]["items"])
    assert result["starlink"]["sources"]


@pytest.mark.asyncio
async def test_enrich_portable_wifi_only_sets_clean_urls(monkeypatch):
    agent = SimAgent(settings.agents_dir)
    agent._destination = "Tokyo, Japan"

    async def fake_search(query, match_name=None):
        return "https://realprovider.example/rent" if "Good" in query else None

    monkeypatch.setattr(agent, "_search_url", fake_search)
    data = {
        "plans": [],
        "portable_wifi": {
            "available": True,
            "items": [
                {"name": "Good WiFi", "booking_url": None},
                {"name": "No Hit WiFi", "booking_url": None},
            ],
        },
    }
    await agent._enrich_portable_wifi(data)
    items = data["portable_wifi"]["items"]
    assert items[0]["booking_url"] == "https://realprovider.example/rent"
    assert items[1]["booking_url"] is None  # no real URL → stays null
