"""Public client configuration (``GET /api/config``)."""

from fastapi import APIRouter, Response

from ...core.config import settings
from ...core.passwords import MIN_PASSWORD_LENGTH_V2
from ...core.urls import public_base_url
from ...db.telemetry_db import telemetry_active
from ...services import crawler_client, map_tiles, nearby_places, tripadvisor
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
            # Collaborative plan editing: live sync + presence (SSE) and group
            # voting. Clients feature-detect; absent/0 ⇒ the client keeps the
            # async invite-and-save behaviour with no live stream or vote pills.
            "collab_live": 1 if settings.collab_live_enabled else 0,
            "collab_voting": 1 if settings.collab_voting_enabled else 0,
            "social": 1 if settings.social_enabled else 0,
            "notifications_api": 1,
            "notifications_v2": bool(settings.notifications_v2_enabled),
            "apns": apns_configured(),
            "live_prices": bool(settings.serpapi_key),
            # On-demand Tripadvisor ratings (flag + key; docs/Tripadvisor.md)
            "tripadvisor": tripadvisor.enabled(),
            # Near Me cards enriched with Google Places Details (rating, review
            # count, price, distance, hours) for the pills + detail modal. On
            # only when GOOGLE_PLACES_API_KEY is set; clients feature-detect to
            # decide whether to expect pills (docs/Trip-Planning-Features.md).
            "nearby_places": 1 if nearby_places.configured() else 0,
            # Official facts from the crawler with attribution (docs/Crawler-Data.md)
            "crawler_data": crawler_client.configured(),
            # Trip carbon footprint, POST /carbon/trip (docs/Carbon-Footprint.md)
            "carbon": 1 if settings.carbon_footprint_enabled else 0,
            # Multimodal transport mode picker (trains/buses/car) + plumbing;
            # live_transit = real transit routing available (SerpAPI key present)
            "multimodal_transport": 1 if settings.multimodal_transport_enabled else 0,
            "live_transit": bool(settings.serpapi_key),
            # Place facts section + POST /place-facts (docs/Place-Facts.md)
            "place_facts": 1 if settings.place_facts_enabled else 0,
            # Layover Details modal + POST /layover/details (docs/Layover-Details.md)
            "layover_details": 1 if settings.layover_details_enabled else 0,
            # Hero images on result cards (services/item_images.py). Off by
            # default on the free production VM; when false, clients neither show
            # a hero nor ask /item-images, so cards render calmly with no shimmer.
            "item_images": 1 if settings.item_images_enabled else 0,
            # Trip Co-pilot v2: context digest, tool registry + confirm flow,
            # typed chips / tool_* SSE events. Clients feature-detect this and
            # send client_capabilities on /api/chat; absent/false ⇒ v1 chat.
            "copilot_v2": bool(settings.copilot_v2_enabled),
            # Budget check on the Trip Health Check + carbon target check
            "trip_ledgers": 1 if settings.trip_ledgers_enabled else 0,
            # Search request fields + re-plan buttons (TravelSearchRequest:
            # trip_type, carbon_appetite, carbon_target_kg/targets, optimizations)
            "trip_type": True,
            "carbon_appetite": True,
            "carbon_replan": True,
            "optimization_replan": True,
            # Catchy auto plan name, POST /plan-name (always available: the
            # route has a deterministic non-AI fallback).
            "plan_namer": True,
            # Plan-from-a-link streaming + video (docs/Feature-Parity.md). The
            # SSE endpoint POST /import/extract/stream is always present;
            # import_video gates full YouTube video understanding and ships
            # false until the cost spike confirms viability. Clients
            # feature-detect: absent/false ⇒ caption-only, no streaming, no
            # auto-untick. The threshold drives the low-confidence auto-untick.
            "import_stream": True,
            "import_video": bool(settings.import_video_enabled),
            "import_low_confidence_threshold": settings.import_low_confidence_threshold,
            # The saved Preferences spending style (budget_category) reaches
            # the agents as a hint when a search has no budget; it is never
            # turned into an amount. Clients say so on the Search form only
            # when this is set.
            "spending_style": True,
        },
        # Price alerts 2.0 discovery block (additive; docs/Alerts-API.md).
        # Self-contained so a client can render the full Alerts UI for all
        # four watch kinds whether or not live prices are configured. The
        # legacy scalar flags above (features.alerts_api / price_alerts_v2 /
        # live_prices) stay unchanged for older clients.
        "alerts": {
            "api": 2,  # the /api/alerts/* routes exist
            "price_alerts_v2": bool(settings.price_alerts_v2_enabled),
            "live_prices": bool(settings.serpapi_key),
            # Every watch kind the backend can track, SerpAPI or not. Clients
            # show all four; read/list/manage work with no key, while creating
            # a new watch (and the one-tap button / suggestions) needs live
            # prices — see create_requires_live_prices.
            "kinds": ["flight", "hotel", "activity", "trip"],
            "create_requires_live_prices": True,
        },
        # Map tiles for every client map (additive; docs/Map-Tiles.md):
        # English, Google-Maps-like tiles when configured, else OSM.
        "map": map_tiles.map_block(),
    }
