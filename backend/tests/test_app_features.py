"""Feature manifest validity + find_features (frozen §3)."""

from app.services import app_features

_AREAS = {
    "discovery",
    "itinerary_studio",
    "logistics_wallet",
    "account",
    "trips",
    "alerts",
}
_REQUIRED = {
    "id",
    "title",
    "area",
    "summary",
    "steps",
    "where",
    "platforms",
    "keywords",
}


def test_manifest_schema_is_valid():
    feats = app_features.all_features()
    assert feats
    ids = set()
    for f in feats:
        assert _REQUIRED <= set(f), f.get("id")
        assert f["area"] in _AREAS, f["id"]
        assert isinstance(f["steps"], list) and f["steps"], f["id"]
        assert isinstance(f["keywords"], list) and f["keywords"], f["id"]
        assert {"web", "android"} & set(f["where"]), f["id"]
        assert f["id"] not in ids, f"duplicate id {f['id']}"
        ids.add(f["id"])
        rt = f.get("related_tool")
        if rt is not None:
            # a referenced tool must exist in the registry
            from app.agents.copilot.registry import get_tool

            assert get_tool(rt) is not None, f"{f['id']} → unknown tool {rt}"


def test_covers_every_discovery_and_logistics_area():
    areas = {f["area"] for f in app_features.all_features()}
    # every area used at least once
    assert {
        "discovery",
        "itinerary_studio",
        "logistics_wallet",
        "account",
        "alerts",
    } <= areas


def test_find_features_matches_keywords():
    hits = app_features.find_features("how do I add a hotel to my plan")
    assert hits
    assert hits[0]["id"] == "add_hotel_to_plan"


def test_find_features_empty_on_unrelated():
    assert app_features.find_features("asdfqwerty zzz") == []


def test_find_features_surfaces_fare_watch():
    hits = app_features.find_features("set up a fare watch price alert")
    assert hits and hits[0]["id"] == "fare_watch"
