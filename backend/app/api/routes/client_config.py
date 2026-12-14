"""Public client configuration (``GET /api/config``)."""

from fastapi import APIRouter, Response

from ...core.config import settings
from ...core.passwords import MIN_PASSWORD_LENGTH_V2
from ...core.urls import public_base_url
from ...db.telemetry_db import telemetry_active
from ...services import crawler_client, tripadvisor
from ...services.account_email import email_delivery_available
from ...services.notify_settings import apns_configured

router = APIRouter()


@router.get("/config")
def client_config(response: Response) -> dict:
    response.headers["Cache-Control"] = "max-age=300"
    telemetry = telemetry_active()
    email = email_delivery_available()
    return {
        "public_base_url": public_base_url(),
        "telemetry": {
            "enabled": telemetry,
            "flush_interval_s": 15,
            "max_batch": 50,
        },
        "auth": {
            "signup_mode": settings.signup_mode,
            "signup_available": email and bool(settings.signup_enabled),
            "password_reset_available": email,
            "min_password_length": MIN_PASSWORD_LENGTH_V2,
            "verify_ttl_s": int(settings.account_token_ttl_minutes) * 60,
        },
        "features": {
            "telemetry": telemetry,
            "accounts": True,
            "game": bool(settings.game_enabled),
            "play": 1 if (settings.play_enabled and settings.game_enabled) else 0,
            "trips": True,
            "journey": bool(settings.journey_ui_enabled),
            # Workspace v2: 4-tab results UI (docs/Feature-Parity.md)
            "workspace_v2": bool(settings.workspace_v2_enabled),
            "offline_pack": bool(settings.offline_pack_enabled),
            "alerts_api": 2,
            "price_alerts_v2": bool(settings.price_alerts_v2_enabled),
            "sharing": 1 if settings.sharing_v2_enabled else 0,
            "social": 1 if settings.social_enabled else 0,
            "notifications_api": 1,
            "notifications_v2": bool(settings.notifications_v2_enabled),
            "apns": apns_configured(),
            "live_prices": bool(settings.serpapi_key),
            # On-demand Tripadvisor ratings (flag + key; docs/Tripadvisor.md)
            "tripadvisor": tripadvisor.enabled(),
            # Official facts from the crawler with attribution (docs/Crawler-Data.md)
            "crawler_data": crawler_client.configured(),
            # Trip carbon footprint, POST /carbon/trip (docs/Carbon-Footprint.md)
            "carbon": 1 if settings.carbon_footprint_enabled else 0,
            # Place facts section + POST /place-facts (docs/Place-Facts.md)
            "place_facts": 1 if settings.place_facts_enabled else 0,
        },
    }
