"""GET /api/config: public client config."""

from app.core.config import settings


def test_config_shape(client, monkeypatch):
    monkeypatch.setattr(settings, "public_base_url", "")
    r = client.get("/api/config")
    assert r.status_code == 200
    body = r.json()
    assert body["public_base_url"].startswith("http")
    assert body["telemetry"] == {
        "enabled": True,
        "flush_interval_s": 15,
        "max_batch": 50,
    }
    assert body["features"] == {
        "telemetry": True,
        "accounts": True,
        "game": True,
        "play": 1,
        "trips": True,
        "journey": True,
        "workspace_v2": True,
        "offline_pack": True,
        "alerts_api": 2,
        "notifications_api": 1,
        "notifications_v2": True,
        "apns": False,
        "price_alerts_v2": True,
        "sharing": 1,
        "social": 0,
        "live_prices": False,
        "tripadvisor": False,
        "nearby_places": 0,
        "crawler_data": False,
        "carbon": 1,
        "multimodal_transport": 1,
        "live_transit": False,
        "place_facts": 1,
        "layover_details": 1,
        "item_images": 0,
        "trip_ledgers": 1,
        "trip_type": True,
        "carbon_appetite": True,
        "carbon_replan": True,
        "optimization_replan": True,
        "plan_namer": True,
        "spending_style": True,
        "copilot_v2": True,
        "collab_live": 1,
        "collab_voting": 1,
        "import_stream": True,
        "import_video": False,
        "import_low_confidence_threshold": 0.35,
    }
    assert body["alerts"] == {
        "api": 2,
        "price_alerts_v2": True,
        "live_prices": False,
        "kinds": ["flight", "hotel", "activity", "trip"],
        "create_requires_live_prices": True,
    }
    assert r.headers["cache-control"] == "max-age=300"


def test_config_exposes_multimodal_flags(client, monkeypatch):
    monkeypatch.setattr(settings, "multimodal_transport_enabled", True)
    monkeypatch.setattr(settings, "serpapi_key", "")
    feats = client.get("/api/config").json()["features"]
    assert feats["multimodal_transport"] == 1
    assert feats["live_transit"] is False
    # pre-existing keys still present (backward-compatible)
    for key in ("journey", "carbon", "live_prices"):
        assert key in feats


def test_config_multimodal_flag_reflects_setting(client, monkeypatch):
    monkeypatch.setattr(settings, "multimodal_transport_enabled", False)
    feats = client.get("/api/config").json()["features"]
    assert feats["multimodal_transport"] == 0


def test_config_uses_setting_when_set(client, monkeypatch):
    monkeypatch.setattr(settings, "public_base_url", "https://voyager.example")
    body = client.get("/api/config").json()
    assert body["public_base_url"] == "https://voyager.example"


def test_config_reflects_disabled(client, monkeypatch):
    monkeypatch.setattr(settings, "telemetry_enabled", False)
    body = client.get("/api/config").json()
    assert body["telemetry"]["enabled"] is False
    assert body["features"]["telemetry"] is False


def test_config_auth_block(client, monkeypatch):
    monkeypatch.setattr(settings, "smtp_host", "smtp.example")
    monkeypatch.setattr(settings, "signup_mode", "invite")
    monkeypatch.setattr(settings, "game_enabled", False)
    monkeypatch.setattr(settings, "public_base_url", "")
    monkeypatch.setattr(settings, "app_base_url", "https://app.example/")
    body = client.get("/api/config").json()
    assert body["public_base_url"] == "https://app.example"
    assert body["auth"] == {
        "signup_mode": "invite",
        "signup_available": True,
        "password_reset_available": True,
        "min_password_length": 10,
        "verify_ttl_s": 1800,
    }
    assert body["features"]["accounts"] is True
    assert body["features"]["game"] is False


def test_config_signup_unavailable_without_email(client, monkeypatch):
    monkeypatch.setattr(settings, "smtp_host", "")
    monkeypatch.setattr(settings, "email_log_links", False)
    monkeypatch.setattr(settings, "public_base_url", "https://voyager.example")
    auth = client.get("/api/config").json()["auth"]
    assert auth["signup_available"] is False
    assert auth["password_reset_available"] is False


def test_config_features_trips(client, monkeypatch):
    f = client.get("/api/config").json()["features"]
    assert f["trips"] is True and f["journey"] is True and f["offline_pack"] is True
    monkeypatch.setattr(settings, "journey_ui_enabled", False)
    monkeypatch.setattr(settings, "offline_pack_enabled", False)
    f = client.get("/api/config").json()["features"]
    assert f["journey"] is False and f["offline_pack"] is False


def test_config_features_nearby_places(client, monkeypatch):
    assert client.get("/api/config").json()["features"]["nearby_places"] == 0
    monkeypatch.setattr(settings, "google_places_api_key", "a-key")
    assert client.get("/api/config").json()["features"]["nearby_places"] == 1


def test_config_features_workspace_v2(client, monkeypatch):
    # On by default (the 4-tab workspace is the default experience); can be
    # forced off for everyone via WORKSPACE_V2_ENABLED=false.
    assert client.get("/api/config").json()["features"]["workspace_v2"] is True
    monkeypatch.setattr(settings, "workspace_v2_enabled", False)
    assert client.get("/api/config").json()["features"]["workspace_v2"] is False


def test_config_alert_features(client, monkeypatch):
    monkeypatch.setattr(settings, "serpapi_key", "")
    f = client.get("/api/config").json()["features"]
    assert f["alerts_api"] == 2
    assert f["price_alerts_v2"] is True
    assert f["live_prices"] is False
    monkeypatch.setattr(settings, "serpapi_key", "fake-key")
    monkeypatch.setattr(settings, "price_alerts_v2_enabled", True)
    f = client.get("/api/config").json()["features"]
    assert f["live_prices"] is True and f["price_alerts_v2"] is True


def test_config_alerts_block(client, monkeypatch):
    # The dedicated alerts discovery block: all four kinds are always
    # reported (so the UI shows them keyless), live_prices mirrors SerpAPI,
    # and creating a watch is flagged as needing live prices.
    monkeypatch.setattr(settings, "serpapi_key", "")
    monkeypatch.setattr(settings, "price_alerts_v2_enabled", True)
    alerts = client.get("/api/config").json()["alerts"]
    assert alerts["api"] == 2
    assert alerts["kinds"] == ["flight", "hotel", "activity", "trip"]
    assert alerts["price_alerts_v2"] is True
    assert alerts["live_prices"] is False
    assert alerts["create_requires_live_prices"] is True

    monkeypatch.setattr(settings, "serpapi_key", "fake-key")
    monkeypatch.setattr(settings, "price_alerts_v2_enabled", False)
    alerts = client.get("/api/config").json()["alerts"]
    assert alerts["live_prices"] is True
    assert alerts["price_alerts_v2"] is False
    # The kinds list never shrinks with the flags.
    assert alerts["kinds"] == ["flight", "hotel", "activity", "trip"]


def test_social_and_play_flags(client, monkeypatch):
    monkeypatch.setattr(settings, "social_enabled", True)
    monkeypatch.setattr(settings, "play_enabled", True)
    f = client.get("/api/config").json()["features"]
    assert (f["social"], f["play"]) == (1, 1)
    monkeypatch.setattr(settings, "game_enabled", False)  # Play needs the game
    assert client.get("/api/config").json()["features"]["play"] == 0
