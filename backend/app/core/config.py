from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict

# This file lives at backend/app/core/config.py.
# In the Docker container WORKDIR /app corresponds to the backend/ directory,
# so going 4 levels up reaches "/" (container root), not the project root.
# All production paths are therefore set explicitly via env vars (AGENTS_DIR,
# DATA_DIR, BACKUP_BUCKET) injected by the deployment (deploy/gcp/app.env).
_BACKEND_ROOT = Path(
    __file__
).parent.parent.parent  # /app in container, backend/ locally
_PROJECT_ROOT = _BACKEND_ROOT.parent  # / in container, project root locally


class Settings(BaseSettings):
    # LLM provider for every model call (core/llm.py): "gemini" = Gemini on
    # Vertex AI with Application Default Credentials (no API key);
    # "anthropic" = Claude via ANTHROPIC_API_KEY (local dev / rollback);
    # "auto" = gemini when GCP_PROJECT is set (or, without an Anthropic key,
    # when ADC resolves a project), otherwise anthropic
    llm_provider: str = "auto"
    anthropic_api_key: str = ""
    # Vertex AI project (empty = GOOGLE_CLOUD_PROJECT / the ADC project) and
    # location ("global" routes to any region with capacity)
    gcp_project: str = ""
    gcp_location: str = "global"
    # Specialists, routing, extraction, itineraries → the cheap model;
    # conversational chat answers and narrative → the stronger one
    gemini_model_agent: str = "gemini-3.5-flash-lite"
    gemini_model_chat: str = "gemini-3.8-flash"
    # Model for the link-import VIDEO read (one Gemini call with a YouTube
    # file_data part). Empty = use the agent model (flash-lite, cheapest). Set
    # GEMINI_MODEL_VIDEO to a stronger tier (e.g. gemini-3.8-flash) if the cost
    # spike shows flash-lite's recall on travel vlogs is too low — no code
    # change. The video read automatically uses `low` thinking for a tier that
    # rejects `minimal` (3.7/3.8 Flash), so such a tier works out of the box.
    gemini_model_video: str = ""
    # Thinking level (minimal | low | medium | high); 3.8 Flash rejects minimal
    gemini_thinking_agent: str = "minimal"
    gemini_thinking_chat: str = "low"
    # AGENTS_DIR env var overrides this; falls back to project-root .agents/ for local dev
    agents_dir: str = str(_PROJECT_ROOT / ".agents")
    cache_ttl_seconds: int = 1800
    cache_maxsize: int = 1000

    # Security
    jwt_secret_key: str = ""
    cors_origins: list[str] = ["http://localhost:5174", "http://localhost:5173"]

    # Storage — DATA_DIR env var overrides in production
    data_dir: str = str(_BACKEND_ROOT / "data")
    backup_bucket: str = ""  # GCS bucket name; empty = backup disabled
    # "cloudrun" (default, legacy): restore at every start, periodic merge-safe
    # uploads. "vm": the persistent disk is authoritative: restore only when
    # the DB is missing (DATA_DIR must hold the .voyager-data-disk marker),
    # never merge, upload the user tables when they changed (app/db/vm_backup.py)
    backup_mode: str = "cloudrun"
    backup_interval_seconds: int = 300  # vm mode cadence
    backup_export_dir: str = ""  # vm mode scratch dir (a tmpfs); "" = system temp

    # Third-party API keys
    serpapi_key: str = ""  # SerpAPI key; empty = AI agent fallback for flights
    # Trip carbon footprint, POST /api/carbon/trip (docs/Carbon-Footprint.md):
    # pure computation from the committed factor table; on by default
    carbon_footprint_enabled: bool = True
    # Multimodal transport (trains/buses/car) mode picker + request plumbing
    # (docs/superpowers/specs/2026-12-30-multimodal-transport-design.md)
    multimodal_transport_enabled: bool = True
    # Place facts section on Results + POST /api/place-facts
    # (docs/Place-Facts.md): crawler facts first, AI fills empty groups
    place_facts_enabled: bool = True
    # Layover Details modal + POST /api/layover/details (docs/Layover-Details.md):
    # source-grounded info for a flight's layover airport. On by default.
    layover_details_enabled: bool = True
    # Layover Details v2 pre-fetch: during /api/search, once flights are known,
    # the orchestrator computes a per-(airport, duration bucket) LayoverDetails
    # for every distinct flight layover in the background and streams a
    # `layover_details` SSE event, cached with the 30-min search cache, so the
    # modal opens instantly (SLA < 2s). Never blocks the flights stream, never
    # raises. These bound the work: concurrent model calls, total distinct
    # targets, and the overall prefetch deadline (seconds).
    # Layover Details search-time pre-fetch. Kept deliberately light: it runs on
    # the small production VM alongside the main search agents, so a big fan-out
    # of deep retrieval + LLM calls per search would starve CPU/RAM/LLM slots and
    # slow (or 502) the search itself. It never gates the search stream — see
    # ``layover_prefetch_grace_s``; anything not ready in time falls back to the
    # on-demand endpoint when the modal opens.
    layover_prefetch_concurrency: int = 2
    layover_prefetch_max_targets: int = 4
    # Short grace (seconds) the finished search waits for the pre-fetch before
    # streaming ``done`` without it. NOT a time budget for the whole pre-fetch —
    # it streams opportunistically during the search; this only bounds the tail.
    layover_prefetch_grace_s: int = 6
    layover_prefetch_timeout_s: int = 150
    # On-demand /api/layover/details (the modal's cache-miss fallback) latency.
    # That path is what the user waits on, so it is kept to a SINGLE model call:
    # the independent review pass (a best-effort pruning step with a defined
    # "no review" fallback) is skipped here, and the visa/transit lookup runs
    # CONCURRENTLY with generation rather than before it. The background search
    # pre-fetch still reviews (it is not latency-critical). Flip this to True to
    # also review on the on-demand path (slower: two serial model calls).
    layover_details_review_on_demand: bool = False
    # The money and carbon ledgers (docs/Verification-Architecture.md, step
    # 1b): the Trip Health Check carries a rule-based budget check
    # (services/trip_cost.py) and POST /api/carbon/trip answers whether a
    # re-plan met its carbon targets (services/carbon_targets.py). No model,
    # no network. Off = neither is sent.
    trip_ledgers_enabled: bool = True
    # The adversarial review of the itinerary (services/itinerary_optimization
    # .py): the plan is audited, revised and audited again until no high
    # finding the itinerary can fix is left. At most this many revision
    # rounds (0 = audit only, never revise); a clean first audit costs one
    # model call whatever the value.
    itinerary_max_revisions: int = 5
    # Wall-clock budget of the whole review, in seconds; no new round starts
    # with less than 8 s of it left. The search stream stays open for it
    # (keepalives every sse_keepalive_seconds).
    itinerary_review_budget_s: float = 300.0
    # After the last round, try the rule-based fixes (move or drop the slot
    # the auditor named) for plan faults the model did not fix, then audit
    # once more.
    itinerary_fallback_fixes_enabled: bool = True
    # Background passes after each search section (never block first paint):
    # real hero images (item page og:image, licensed Wikimedia photos —
    # services/item_images.py) and independent multi-verifier checks
    # (services/item_verification.py, emergency_verification.py). Kill switches.
    #
    # Hero images are OFF BY DEFAULT. Relevant hero images need a reliable,
    # budget-viable image-search source; the always-free e2-micro production VM
    # has none (no dedicated image-search key, and the keyless DuckDuckGo image
    # search is rate-limited/blocked from datacenter IPs), so on that infra the
    # feature loaded slowly and left many cards imageless. Rather than ship that,
    # it is disabled until the deployment infrastructure can serve it within SLA.
    # Re-enable per environment with ``ITEM_IMAGES_ENABLED=true`` (e.g. local dev,
    # or a VM once a reliable image-search source is configured). The whole
    # pipeline (quick + complete passes) is gated on this in the orchestrator, so
    # OFF means no image fetch, no vision review and no latency — cards simply
    # render with no hero (images are optional/progressive on web and Android).
    item_images_enabled: bool = False
    # Quick-pass image SLA (seconds): how long the first, user-facing image pass
    # may take before the section streams; slower sources fill in afterwards.
    item_images_quick_budget_s: float = 3.5
    item_images_quick_review_s: float = 1.5
    item_verification_enabled: bool = True
    # Free walking tours: when a provider's description reached us cut off and
    # the tour's own page did not give the rest, one batched model call writes
    # a fuller text from the tour's own record into the separate `about_ai`
    # field (clients label it as "Written by AI"). OPT-IN, OFF BY DEFAULT: a
    # content gate (`walking_tour_about_guard`) catches enumerated invented
    # facts and multi-word proper nouns, but an LLM can still introduce
    # open-ended specifics (a stop, a history claim, a distance) that are not
    # in the record — which would break never-invent-data even behind the "AI"
    # label — so the owner must enable it explicitly once the gate is proven.
    # The PRIMARY fix (full provider text, trimmed only at a complete sentence,
    # with the provider link and the "rest on their page" note) does NOT depend
    # on this flag and is always on.
    walking_tour_about_ai_enabled: bool = False
    # Map tiles for every client map (`map` block of /api/config;
    # services/map_tiles.py, docs/Map-Tiles.md). auto = Esri ArcGIS Static
    # Basemap Tiles (arcgis/navigation, English labels) when MAP_TILE_API_KEY
    # is set, else OpenStreetMap (local-language labels). esri | osm | any
    # other name with MAP_TILE_URL = a custom Leaflet template ({api_key} is
    # filled server-side). The key reaches every browser: use a publishable
    # key restricted to basemap tiles.
    map_tile_provider: str = "auto"
    map_tile_url: str = ""
    map_tile_attribution: str = ""  # "" = the provider's default attribution
    map_tile_subdomains: str = ""  # "abc" or "a,b,c"; only for {s} templates
    map_tile_max_zoom: int = 0  # 0 = provider default (OSM 19, Esri 20)
    map_tile_api_key: str = ""
    map_tile_style: str = "arcgis/navigation"  # Esri style path
    map_tile_size: int = 256  # custom templates: 256 or 512
    map_tile_labels: str = ""  # custom templates: label language, "" = "en"
    # Tripadvisor Terra (Discover) ratings, fetched live on demand only
    # (services/tripadvisor.py, docs/Tripadvisor.md). On only when
    # TRIPADVISOR_ENABLED=true AND a key is set. The budget is a hard cap on
    # billable entities (the first 1,000 per account lifetime are free).
    # Google Travel Impact Model: per-flight CO2e added to flight results
    # (services/travel_impact.py, docs/Travel-Impact-Model.md). On only when
    # TIM_ENABLED=true AND a key is set; TIM_DAILY_CAP flights sent per UTC day.
    tim_enabled: bool = False
    tim_api_key: str = ""
    tim_daily_cap: int = 2000
    tripadvisor_enabled: bool = False
    tripadvisor_api_key: str = ""
    tripadvisor_base_url: str = "https://terra.tripadvisor.com/api"
    tripadvisor_budget_cap: int = 1000
    tripadvisor_page_size: int = 5  # locations per lookup (1-20; each one bills)
    tripadvisor_radius_km: float = 8.0  # around the destination (Terra max 8)
    tripadvisor_logo_url: str = (
        "https://static.tacdn.com/img2/brand_refresh/"
        "Tripadvisor_lockup_horizontal_secondary.svg"
    )
    # Near Me v2 enrichment (services/nearby_places.py, docs/Trip-Planning-Features.md):
    # Google Places Details (New) fills each nearby card's rating, review
    # count, price level, distance, address, opening hours and website for the
    # pills and the "View details" modal. On only when GOOGLE_PLACES_API_KEY is
    # set (features.nearby_places); Maps grounding stays the item source and
    # Places only enriches already-chosen places by place_id. Place data is
    # cached by place_id for a bounded TTL (Maps Platform terms permit caching
    # place content up to 30 days; the grounding answer itself is never cached).
    # The budget is a hard monthly cap on billable Place Details calls (one row
    # per calendar month in api_budget); a cache hit or an unbilled call is
    # refunded, and at the cap enrichment stops while the cards still render.
    google_places_api_key: str = ""
    google_places_base_url: str = "https://places.googleapis.com/v1"
    nearby_places_budget_cap: int = 20000  # billable Place Details calls / month
    nearby_places_cache_ttl_s: int = 21600  # 6 h (well under the 30-day limit)
    nearby_places_max_enrich: int = 24  # most places enriched per request
    nearby_places_reviews_per_item: int = 3  # real review quotes kept per place
    # Voyager crawler read API (services/crawler_client.py, docs/Crawler-Data.md):
    # official facts (FX rates, emergency numbers, embassies, medical lists,
    # advisories, visa rules, public holidays, cached fares) with attribution.
    # On only when CRAWLER_ENABLED=true AND a URL and a token are set; any
    # error, timeout or 5xx means "behave exactly as without it".
    crawler_enabled: bool = False
    crawler_api_url: str = ""  # e.g. https://10.142.0.3:8443
    crawler_api_token: str = ""  # <client_id>.<secret> (crawler-api-token-voyager)
    # The pinned self-signed certificate: PEM text (secret crawler-api-tls-cert
    # via SECRET_MANAGER_SECRETS) or a file path; neither = system CAs
    crawler_ca_pem: str = ""
    crawler_ca_file: str = ""
    crawler_timeout_s: float = 1.5  # per request (connect + read)
    crawler_cache_ttl_s: int = 900  # answers (also empty ones) reused this long
    crawler_breaker_s: int = 60  # fail fast this long after an error
    # Max concurrent LLM calls across all specialist agents — a
    # 12-agent burst with large outputs trips org rate limits and every
    # section fails at once
    agent_max_concurrency: int = 6
    # /search and /chat: ": keepalive" after this many quiet seconds
    sse_keepalive_seconds: float = 15.0
    serper_key: str = (
        ""  # Serper Google Search API key; enables Tier 2 activity URL resolution
    )
    # Plan-from-a-link POI lookups (services/link_import.py): per-place Serper
    # Google-Maps lookup timeout (seconds). A slow or hanging lookup falls back
    # to the place's city centre (approximate) instead of stalling the whole
    # import preview; it writes NO negative cache, so a transient slow call can
    # still succeed on a later import.
    serper_lookup_timeout_s: float = 6.0

    # Plan-from-a-link VIDEO understanding (POST /import/extract/stream, SSE
    # only). ON in prod (owner-enabled 2026-12-30). Safe to run: any video-read
    # failure (Vertex rejects the file_data part, timeout, private/live) falls
    # back to the caption/metadata path, and AI spend stays hard-capped by the
    # GCP budget, so the worst case is today's caption behaviour, never a hard
    # break. Set IMPORT_VIDEO_ENABLED=false to revert to caption-only.
    # clip_seconds caps how much of a long video the model watches; timeout_s
    # bounds the one Gemini video call.
    import_video_enabled: bool = True
    import_video_clip_seconds: int = 300
    import_video_timeout_s: float = 240.0
    # Longest a video import waits for a free slot on the 2-slot video gate
    # before giving up and falling back to the caption path — so a 3rd
    # concurrent video request can never hang for ~2×timeout (~8 min).
    import_video_gate_wait_s: float = 10.0
    # Below this extracted-place confidence, clients auto-untick a place in the
    # import review (never drop it). Published in /api/config features.*.
    import_low_confidence_threshold: float = 0.35
    # Plan-from-a-link TikTok VIDEO download (SSE stream only). OFF by default.
    # When ON *and* import_video_bucket is set *and* the provider is
    # video-capable, a TikTok URL's public video is downloaded (yt-dlp), staged
    # briefly in GCS and read by Gemini — the same understanding as a YouTube
    # link, just from a downloaded file. ANY failure (blocked / rate-limited /
    # too big / timeout / staging) falls back to the oEmbed caption path, so the
    # feature is safe to leave off or flip on. Instagram is intentionally NOT
    # downloaded here: there is no reliable cookieless way to fetch a public
    # reel and an IG app/Graph API cannot return a stranger's video file, so IG
    # keeps the honest screenshot/caption fallback. (Backup approach — logged-in
    # cookies + a residential proxy from a non-datacenter IP — is recorded in
    # the backlog if this proves insufficient.) Cleared by Legal for internal,
    # non-commercial testing with admin-provisioned, Legal-reviewed accounts;
    # re-evaluate before any commercial use. Enable with
    # IMPORT_VIDEO_DOWNLOAD_ENABLED=true + IMPORT_VIDEO_BUCKET=<gcs-bucket>.
    import_video_download_enabled: bool = False
    # GCS bucket that briefly stages a downloaded clip so Vertex reads it by
    # gs:// URI (the object is deleted right after the single read). Empty string
    # disables the download path even when the flag is on.
    import_video_bucket: str = ""
    # Bounds on the single yt-dlp download: wall-clock seconds and max file size
    # (MiB). A video that can't be fetched inside these falls back to caption.
    import_video_download_timeout_s: float = 60.0
    import_video_max_mb: int = 100

    # Product telemetry (POST /api/telemetry): raw events kept in
    # $DATA_DIR/telemetry.db for this many days; TELEMETRY_ENABLED=false makes
    # the endpoint 404 (clients then switch themselves off).
    telemetry_enabled: bool = True
    telemetry_retention_days: int = 90
    # Global disk guard (all callers together): past either cap /api/telemetry
    # still answers 204 but drops the batch. Size = telemetry.db + its WAL;
    # the daily cap counts rows stored per UTC day.
    telemetry_max_db_mb: int = 1024
    telemetry_max_events_per_day: int = 200000
    # Absolute origin handed to clients by GET /api/config (share links); empty =
    # the request's own base URL
    public_base_url: str = ""

    # Rate limits on AI endpoints: max requests per caller (signed-in user, or
    # client IP when anonymous) per rolling window. RATE_LIMIT_ENABLED=false
    # turns them off.
    rate_limit_enabled: bool = True
    rate_limit_window_seconds: int = 600
    rate_limit_search: int = 10  # /search, /search/sync
    rate_limit_chat: int = 30  # /chat
    rate_limit_compare: int = 30  # /compare/destination
    rate_limit_discover: int = 10  # /discover
    rate_limit_light_ai: int = 60  # single-agent routes, /stress-test, /*/filtered
    rate_limit_images: int = 40  # /item-images (photos for cards without one)
    rate_limit_import: int = 20  # /import/extract (plan from a link)
    # /import/extract/stream VIDEO sub-budget, same 10-min window as `import`.
    # Tighter because a video read is far more expensive than a caption read;
    # over it the stream route answers 429 before opening the SSE response.
    rate_limit_import_video: int = 5
    rate_limit_share_public: int = 120  # public share page, JSON and card (per IP)
    rate_limit_share_manage: int = 30  # /shares create, list, revoke (per user)
    rate_limit_play: int = 60  # /play/* (per user)
    rate_limit_telemetry: int = 120  # POST /telemetry (batches, not events)
    rate_limit_tripadvisor: int = 10  # /tripadvisor/attractions (per user)
    rate_limit_carbon: int = 120  # /carbon/trip (pure computation, no AI)
    # Phase 5 (Social + Play), per user: writes, reads, Play, admin moderation
    rate_limit_social_write: int = 30
    rate_limit_social_read: int = 120
    rate_limit_admin: int = 120
    # /auth/login: attempts per client IP; failed attempts per (username, IP),
    # so others can't lock a user out; and a high per-username ceiling across
    # all IPs as a backstop against distributed guessing
    rate_limit_login: int = 10
    rate_limit_login_failures: int = 10
    rate_limit_login_failures_global: int = 200
    # Phase 1 accounts: email-bound buckets and the new auth/account routes
    rate_limit_auth_email: int = 10
    rate_limit_email_address: int = 3
    rate_limit_signup: int = 5
    rate_limit_oauth: int = 30
    rate_limit_refresh: int = 60
    rate_limit_account: int = 30
    rate_limit_health: int = 30  # /health/agents (per IP)
    rate_limit_watch_match: int = 240  # /fare-watches/match, /price-watches/match
    rate_limit_collaborate: int = 20  # plan invitations sent (per user)
    # false = every AI route requires sign-in (production); true keeps the
    # anonymous /search, /discover and single-agent routes (local dev)
    allow_anonymous_ai: bool = True

    # Fare watch: background re-checks of watched fares (needs SERPAPI_KEY).
    # One check = 1 SerpAPI call (exact dates) or up to 7 (±3 nearby dates);
    # cached fares cost nothing. Run one backend worker: see Deployment.md.
    fare_watch_enabled: bool = True
    fare_watch_tick_seconds: int = 300  # how often the scheduler looks for due checks
    fare_watch_interval_hours: float = 12  # between checks of one watch (±10 %)
    fare_watch_daily_call_budget: int = 200  # SerpAPI calls/day (UTC) for watches
    fare_watch_max_active_per_user: int = 10
    # One user's daily share of that budget (all their watches together)
    fare_watch_user_daily_share: float = 0.3

    # Email alerts (optional): sent only when SMTP_HOST is set
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_username: str = ""
    smtp_password: str = ""
    smtp_from: str = ""
    smtp_starttls: bool = True
    # Push alerts to the Android app (optional): path to a Firebase service-account
    # JSON key; empty = push disabled (alerts stay in-app / email only)
    fcm_service_account_file: str = ""
    # ...or, with no key file, Application Default Credentials (the VM's service
    # account; needs FCM send rights). The project comes from FCM_PROJECT_ID,
    # else GOOGLE_CLOUD_PROJECT (the entrypoint sets it from the metadata server)
    fcm_use_adc: bool = False
    fcm_project_id: str = ""
    # Public URL of the frontend, for links in emails
    app_base_url: str = "http://localhost:5174"

    # Seeded admin account (used only on first startup to create the admin user)
    admin_username: str = "admin"
    admin_password: str = ""
    admin_email: str = ""

    # --- Phase 1: accounts, OAuth, daily AI quota, game ---
    signup_mode: Literal["open", "invite"] = "open"
    # Native (password) sign-up is off until the operator opts in: setting
    # SMTP for fare alerts must not open public registration by itself.
    signup_enabled: bool = False
    email_log_links: bool = False  # dev: log verification/reset links
    account_token_ttl_minutes: int = 30
    pending_purge_days: int = 7
    refresh_token_days: int = 60
    refresh_family_max_days: int = 365
    mobile_access_token_minutes: int = 60
    google_client_id: str = ""
    google_client_secret: str = ""
    google_native_client_ids: list[str] = []
    github_client_id: str = ""
    github_client_secret: str = ""
    facebook_app_id: str = ""
    facebook_app_secret: str = ""
    facebook_graph_version: str = "v24.0"
    facebook_email_trusted: bool = False
    apple_services_id: str = ""
    apple_team_id: str = ""
    apple_key_id: str = ""
    apple_private_key: str = ""
    apple_native_client_ids: list[str] = []
    # Development builds only: any app can claim an address like "x://", so the
    # default return goes through this site ("<base>/auth/app", always allowed)
    oauth_mobile_redirects: list[str] = []
    # Daily AI quota per signed-in user (0 = unlimited)
    ai_daily_quota_enabled: bool = True
    ai_daily_quota_search: int = 20
    ai_daily_quota_chat: int = 100
    ai_daily_quota_compare: int = 40
    ai_daily_quota_discover: int = 20
    ai_daily_quota_light_ai: int = 200
    ai_daily_quota_import: int = 20
    # Daily AI use by weight (core/paid_usage.py), 0 = unlimited: per caller,
    # and for the site, from half of which every caller's allowance shrinks
    ai_daily_units_user: int = 3_000_000
    ai_daily_units_site: int = 6_000_000
    # SerpAPI calls per UTC day for searches (watches have their own budget)
    serpapi_daily_call_budget: int = 100
    serpapi_user_daily_calls: int = 25
    game_enabled: bool = True
    journey_ui_enabled: bool = True
    # Workspace v2 (4-tab results UI): groups the result sections into Discover /
    # Itinerary Studio / Logistics & Wallet / Deals & Budget. On by default (set
    # WORKSPACE_V2_ENABLED=false in app.env to force the classic Results UI for
    # everyone); a browser can also override with tp_workspace="1"/"0". Both
    # clients feature-detect it via /api/config features.workspace_v2.
    workspace_v2_enabled: bool = True
    # Price alerts 2.0 (Phase 3): the pipeline, delivery and digest loops
    price_alerts_v2_enabled: bool = True
    alert_digest_hour_local: int = 9
    alert_flush_interval_s: int = 60
    alert_outbox_max_attempts: int = 5
    alert_outbox_lease_s: int = 300
    alert_advice_ttl_hours: int = 24
    offline_pack_enabled: bool = True
    # Notifications 2.0 (Phase 6): category checks, trip pushes, platform routing.
    # The settings routes always exist; off = the Phase 3 behaviour unchanged.
    notifications_v2_enabled: bool = True
    # Weather-change pushes for today's outdoor itinerary slots (Open-Meteo, no key)
    weather_push_enabled: bool = True
    weather_push_interval_hours: int = 3
    weather_push_max_calls_per_hour: int = 300
    apns_team_id: str = ""
    apns_key_id: str = ""
    apns_key_p8: str = ""
    apns_key_file: str = ""
    apns_bundle_id: str = "io.github.rupakc.travelplanner"
    apns_sandbox: bool = False
    # Phase 5: profiles, ideas feed, moderation (SOCIAL_ENABLED) and quizzes,
    # head-to-head, boards, challenges (PLAY_ENABLED, also needs GAME_ENABLED).
    # Off = routes 404 and features.social / features.play are 0.
    # Ideas (the social feed + profiles) is hidden by default until it is
    # production-ready; set SOCIAL_ENABLED=true to bring it back.
    social_enabled: bool = False
    play_enabled: bool = True
    # Sharing 2.0 (Phase 4): /api/shares, card and OG page
    sharing_v2_enabled: bool = True
    # Collaborative plan editing: live sync + presence over SSE
    # (GET /plans/{id}/events, POST /plans/{id}/presence) and group voting
    # (GET/PUT /plans/{id}/votes). Both additive and feature-detected via
    # features.collab_live / features.collab_voting; off ⇒ those routes 404 and
    # editing stays last-write-wins with the optimistic version check intact.
    collab_live_enabled: bool = True
    collab_voting_enabled: bool = True
    # Trip Co-pilot v2 (docs/superpowers/plans/2026-12-25-copilot-overhaul.md):
    # the context digest, scope classifier, tool registry + confirm flow and
    # the typed `chips` / `tool_*` SSE events. On by default; the real gate is
    # per-request capability negotiation (a client that does not send
    # client_capabilities.tools sees today's behaviour byte-for-byte), so a new
    # backend paired with an old SPA is unaffected. Revert = COPILOT_V2_ENABLED
    # =false in app.env → every v2 path is skipped and chat is byte-identical
    # to before. Exposed as features.copilot_v2 in GET /api/config.
    copilot_v2_enabled: bool = True
    ready_window_days: int = 14
    trip_max_expenses: int = 2000
    trip_max_journal: int = 500
    trip_max_places: int = 1000
    trip_snapshot_max_bytes: int = 262144
    game_rules_path: str = ""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


settings = Settings()
