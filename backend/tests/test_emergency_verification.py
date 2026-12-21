"""Emergency card + visa verification from independent sources (#13, C3).

The search seam is stubbed: no network, no model.
"""

import asyncio
import copy
import json
from datetime import date

import pytest

from app.schemas.request import TravelSearchRequest
from app.services import emergency_verification as ev
from app.services.verification import checks_status
from app.services.verification import verify_section as section_label


def _req(**kw) -> TravelSearchRequest:
    base = {
        "origin": "NYC",
        "destination": "Tokyo",
        "departure_date": date(2026, 11, 1),
        "return_date": date(2026, 11, 8),
        "interests": ["food"],
        "nationality": "American",
        "residence_permits": [],
        "existing_visas": [],
        "budget_usd": 3000,
        "num_travelers": 1,
        "destinations": [],
    }
    base.update(kw)
    return TravelSearchRequest.model_construct(**base)


REQ = _req()  # American → Tokyo: in the reference emergency + visa tables


@pytest.fixture(scope="module", autouse=True)
def _nationalities():
    """'American' → 'United States' comes from the local nationalities table."""
    from app.db.seed_nationalities import seed

    seed()


@pytest.fixture(autouse=True)
def _fresh_cache():
    ev.clear_cache()
    yield
    ev.clear_cache()


def _search(mapping, calls=None):
    async def search(query):
        if calls is not None:
            calls.append(query)
        for key, hits in mapping.items():
            if key.lower() in query.lower():
                if isinstance(hits, Exception):
                    raise hits
                return hits
        return []

    return search


def _hit(title, url, snippet=""):
    return {"title": title, "url": url, "snippet": snippet}


NPA = _hit(
    "Emergency calls | National Police Agency",
    "https://www.npa.go.jp/english/emergency.html",
    "In an emergency dial 110 for police. Dial 119 for fire and ambulance services.",
)


def _card(**numbers):
    return {
        "emergency_numbers": numbers
        or {"police": "110", "ambulance": "119", "fire": "119"},
        "embassy": None,
    }


def _run(fn, data, search, **kw):
    return asyncio.run(fn(data, REQ, search=search, **kw))


# ── emergency numbers ────────────────────────────────────────────────────


def test_reference_plus_official_page_verifies_each_number():
    out = _run(ev.verify_emergency, _card(), _search({"emergency": [NPA]}))
    vb = out["verified_by"]
    assert set(vb) == {"police", "ambulance", "fire"}
    for checks in vb.values():
        assert isinstance(checks, list)
        st = checks_status(checks)
        assert st["status"] == "verified"
        assert st["passed"] == 2
        assert {c["label"] for c in checks} == {"Reference table", "Official web page"}
        for c in checks:
            assert set(c) == {"label", "status", "detail", "url"}
    # Values stay plain strings
    assert out["emergency_numbers"] == {
        "police": "110",
        "ambulance": "119",
        "fire": "119",
    }
    sec = out["verification"]
    assert sec["level"] == "verified"
    assert sec["pending"] is False
    assert "two independent sources" in sec["summary"]
    assert '"error"' not in json.dumps(sec)


def test_one_source_is_only_partial():
    out = _run(
        ev.verify_emergency, _card(), _search({"emergency": RuntimeError("down")})
    )
    assert checks_status(out["verified_by"]["police"])["status"] == "partial"
    assert out["verification"]["level"] == "partial"


def test_unofficial_pages_do_not_count():
    blog = _hit(
        "Japan emergency numbers",
        "https://someblog.example/jp",
        "police 110 ambulance 119",
    )
    out = _run(ev.verify_emergency, _card(), _search({"emergency": [blog]}))
    by = {c["label"]: c for c in out["verified_by"]["police"]}
    assert by["Official web page"]["status"] == "info"
    assert out["verification"]["level"] == "partial"


def test_reference_mismatch_is_flagged_as_conflict():
    out = _run(
        ev.verify_emergency,
        _card(police="911", ambulance="119", fire="119"),
        _search({"emergency": [NPA]}),
    )
    police = out["verified_by"]["police"]
    assert checks_status(police)["status"] == "conflict"
    # Both the table and the official page say 110: two sources against it
    statuses = {c["label"]: c["status"] for c in police}
    assert statuses == {"Reference table": "fail", "Official web page": "fail"}
    sec = out["verification"]
    assert sec["level"] == "conflict"
    assert "Police" in sec["summary"]
    # The value is flagged, never silently rewritten
    assert out["emergency_numbers"]["police"] == "911"


def test_official_page_alone_cannot_contradict():
    # No reference row for this place: a different number on an official page
    # is reported, not treated as a contradiction
    req = _req(destination="Xyzzyville")
    page = _hit("Emergency", "https://www.gov.example.gov/e", "Police: 117")
    out = asyncio.run(
        ev.verify_emergency(
            _card(police="113"), req, search=_search({"emergency": [page]})
        )
    )
    by = {c["label"]: c for c in out["verified_by"]["police"]}
    assert by["Official web page"]["status"] == "info"
    assert checks_status(out["verified_by"]["police"])["status"] == "unverified"


def test_crawler_official_numbers_win_over_a_stale_table():
    card = _card(police="110", ambulance="118", fire="119")
    card["emergency_numbers_source"] = {
        "name": "Official list",
        "url": "https://gov.example.gov/n",
    }
    out = _run(ev.verify_emergency, card, _search({"emergency": [NPA]}))
    amb = {c["label"]: c["status"] for c in out["verified_by"]["ambulance"]}
    assert amb["Official source"] == "pass" and amb["Reference table"] == "info"
    assert checks_status(out["verified_by"]["ambulance"])["status"] == "partial"
    assert checks_status(out["verified_by"]["police"])["status"] == "verified"
    assert out["verification"]["level"] == "partial"


def test_embassy_phone_from_an_official_page():
    card = _card()
    card["embassy"] = {"name": "U.S. Embassy Tokyo", "phone": "+81-3-3224-5000"}
    hits = {
        "emergency": [NPA],
        "embassy": [
            _hit(
                "U.S. Embassy Tokyo",
                "https://jp.usembassy.gov/contact",
                "Phone: 03-3224-5000",
            )
        ],
    }
    out = _run(ev.verify_emergency, card, _search(hits))
    emb = out["verified_by"]["embassy"]
    assert (
        checks_status(emb)["status"] == "partial"
    )  # one source: never verified by search alone
    sec = out["verification"]
    assert sec["level"] == "verified"  # core numbers verified; embassy listed
    assert "Embassy phone" in sec["summary"]


def test_unverified_embassy_phone_is_skipped():
    card = _card()
    card["embassy"] = {"name": "E", "phone": None, "phone_unverified": True}
    out = _run(ev.verify_emergency, card, _search({"emergency": [NPA]}))
    assert "embassy" not in out["verified_by"]


def test_multi_city_entries():
    data = {
        "cities": [
            {
                "city": "Tokyo",
                "emergency_numbers": {"police": "110", "ambulance": "119"},
            },
            {"city": "Xyzzyville", "emergency_numbers": {"police": "999"}},
        ]
    }
    out = _run(ev.verify_emergency, data, _search({"Japan emergency": [NPA]}))
    assert (
        checks_status(out["cities"][0]["verified_by"]["police"])["status"] == "verified"
    )
    assert (
        checks_status(out["cities"][1]["verified_by"]["police"])["status"]
        == "unverified"
    )
    assert out["verification"]["level"] == "partial"


def test_emergency_failure_safety_and_no_mutation():
    data = _card()
    before = copy.deepcopy(data)

    async def slow(q):
        await asyncio.sleep(5)
        return []

    out = _run(ev.verify_emergency, data, slow, budget_s=0.2)
    assert data == before
    assert "verified_by" not in out
    assert out["verification"]["pending"] is False
    err = {"error": "x"}
    assert asyncio.run(ev.verify_emergency(err, REQ, search=slow)) is err


def test_search_results_are_cached():
    calls: list[str] = []
    search = _search({"emergency": [NPA]}, calls)
    _run(ev.verify_emergency, _card(), search)
    _run(ev.verify_emergency, _card(), search)
    assert len(calls) == 1


def test_legacy_emergency_label_unchanged_without_verified_by():
    v = section_label("emergency_card", _card(), REQ)
    assert v["level"] == "verified"
    assert v["summary"] == "Emergency numbers match our reference table."


# ── confidence (0.0–1.0, from the per-number tallies) ─────────────────────


def test_emergency_confidence_full_vs_single_source():
    verified = _run(ev.verify_emergency, _card(), _search({"emergency": [NPA]}))
    assert verified["verification"]["level"] == "verified"
    assert verified["verification"]["confidence"] == 1.0
    ev.clear_cache()  # the two sub-cases reuse the same search query
    # every number confirmed by one source only → partial, half-weight each
    partial = _run(
        ev.verify_emergency, _card(), _search({"emergency": RuntimeError("down")})
    )
    assert partial["verification"]["level"] == "partial"
    assert partial["verification"]["confidence"] == 0.5


def test_emergency_confidence_conflict_is_agreeing_fraction():
    out = _run(
        ev.verify_emergency,
        _card(police="911", ambulance="119", fire="119"),
        _search({"emergency": [NPA]}),
    )
    sec = out["verification"]
    assert sec["level"] == "conflict"
    # ambulance + fire agree (pass), police conflicts (fail) → 2 of 3
    assert sec["confidence"] == 0.67


# ── visa ─────────────────────────────────────────────────────────────────

MOFA = _hit(
    "Visa exemption arrangements | Ministry of Foreign Affairs of Japan",
    "https://www.mofa.go.jp/j_info/visit/visa/short/novisa.html",
    "Nationals of the United States do not need a visa for short stays in Japan of up to 90 days.",
)


def _visa(vtype="visa-free"):
    return {"requirement": {"visa_type": vtype, "max_stay_days": 90}}


def test_visa_reference_plus_official_page_is_verified():
    out = _run(ev.verify_visa, _visa(), _search({"visa requirements": [MOFA]}))
    ver = out["visa_type_verification"]
    assert ver["status"] == "verified" and ver["passed"] == 2
    assert ver["visa_type"] == "visa-free"
    sec = out["verification"]
    assert sec["level"] == "verified"
    assert "our reference table and an official web page" in sec["summary"]


def test_visa_page_about_another_nationality_does_not_confirm():
    page = _hit(
        "Visa | Ministry of Foreign Affairs of Japan",
        "https://www.mofa.go.jp/x",
        "Nationals of Brazil do not need a visa. Nationals of the United States "
        "must obtain a visa before travelling.",
    )
    out = _run(ev.verify_visa, _visa(), _search({"visa requirements": [page]}))
    by = {v["id"]: v["status"] for v in out["visa_type_verification"]["verifiers"]}
    assert by["web_search"] == "info"
    assert out["verification"]["level"] == "partial"


def test_visa_one_source_is_partial():
    out = _run(ev.verify_visa, _visa(), _search({"visa requirements": []}))
    assert out["visa_type_verification"]["status"] == "partial"
    assert out["verification"]["level"] == "partial"
    assert out["verification"]["confidence"] == 0.5


def test_visa_confidence_verified_and_conflict():
    ok = _run(ev.verify_visa, _visa(), _search({"visa requirements": [MOFA]}))
    assert ok["verification"]["level"] == "verified"
    assert ok["verification"]["confidence"] == 1.0
    ev.clear_cache()  # the two sub-cases reuse the same search query
    bad = _run(
        ev.verify_visa, _visa("visa-required"), _search({"visa requirements": [MOFA]})
    )
    assert bad["verification"]["level"] == "conflict"
    # one source disagrees (reference), one matches → agreeing fraction 0.5
    assert bad["verification"]["confidence"] == 0.5


def test_visa_crawler_official_entry_counts_and_wins():
    data = _visa("e-visa")
    data["official_entry"] = [
        {
            "rules": [
                {
                    "visa_type": "eta",
                    "source": {
                        "name": "Immigration Bureau",
                        "url": "https://isa.go.jp/x",
                    },
                }
            ]
        }
    ]
    out = _run(ev.verify_visa, data, _search({"visa requirements": []}))
    by = {v["id"]: v["status"] for v in out["visa_type_verification"]["verifiers"]}
    # Table says visa-free, the official rule (ETA = e-visa family) wins
    assert by == {"official_source": "pass", "reference": "info", "web_search": "info"}
    assert out["verification"]["level"] == "partial"


def test_visa_contradiction_is_conflict():
    out = _run(
        ev.verify_visa, _visa("visa-required"), _search({"visa requirements": [MOFA]})
    )
    assert out["visa_type_verification"]["status"] == "conflict"
    sec = out["verification"]
    assert sec["level"] == "conflict"
    assert "Reference table says visa-free" in sec["summary"]


def test_visa_without_type_and_legacy_label():
    out = _run(ev.verify_visa, {"requirement": {}}, _search({}))
    assert "visa_type_verification" not in out
    v = section_label("visa", _visa(), REQ)
    assert v["summary"] == "Visa type matches our reference table."


def test_pending_visa_and_emergency_labels():
    assert section_label("visa", _visa(), REQ, pending=True)["pending"] is True
    assert (
        section_label("emergency_card", _card(), REQ, pending=True)["pending"] is True
    )
