# Travel Planner

> **Project constitution — read first, every time:** [`CONSTITUTION.md`](CONSTITUTION.md) holds the standing principles for all work on this project (North Star, mission, delight/wow factor, self-review for robust & future-proof work, never-invent-data, web↔Android parity, rigour & testing). It takes precedence and applies to every change.

AI-powered travel planning application that uses specialized Claude agents to produce comprehensive trip plans — flights, weather, hotels, activities, places to see, free walking tours, events, visa info, SIM cards, travel tips, emergency card, local transportation, forex, packing list and a day-by-day itinerary. Open source (MIT). Production: one always-free e2-micro VM on GCP (project `voyager-prod-ohzkl`, us-east1): Caddy + the app container, SQLite on the persistent disk; every green merge to `main` deploys (signed images pulled by the VM every minute: app, then the SPA + Caddyfile swapped in without restarting Caddy; only a Caddy runtime change recreates Caddy, after draining SSE streams; only images whose build inputs changed are rebuilt, so a frontend-only merge never restarts the app; merge → live ≈ 4.5–6 min frontend-only, ≈ 5.5–8.5 min with backend changes). The app and the SPA ship independently (separate images, promoted separately; either can go live before the other, or alone), so changes must work in both mixes: frontend changes must tolerate the previous backend (feature-detect new endpoints/fields), and backend changes must keep serving the previous SPA (no removed or renamed endpoints, fields or semantics without a deprecation step: add the new one, ship the SPA that uses it, remove the old one in a later merge). The Cloud Run production was decommissioned on 2026-08-30. Runbook: `docs/Deployment-GCP.md`.

Developer docs live in `docs/` (TitleCase pages, built by mkdocs and synced to the GitHub wiki); `docs_homepage/index.html` is the gh-pages landing page.

## Architecture

### Multi-Agent System

The backend uses a **three-phase orchestrator pattern** (`backend/app/agents/orchestrator.py`):

1. **Phase 0 (instant)** — Static lookup tables yield results for visa, SIM, tips, getting-around and forex, a `confidence` event (Travel Ease grade), and the emergency card, all with `source: 'static'`. Place facts from the crawler (`GET /v1/facts`) stream as a `facts` section with `source: 'crawler'` as soon as the crawler answers (only when it is configured and has facts).
2. **Phase 1 (parallel AI)** — Fourteen specialist agents run **in parallel** (flights, weather, hotels, activities, places-to-see, walking-tours, events, visa, sim, tips, emergency-card, getting-around, forex, place-facts), 240 s ceiling each. As each completes, its result streams to the frontend. Hotels, activities and places_to_see stream again after URL enrichment. Two deferred agents start mid-phase: packing-list (once activities + weather are in) and pricing-advisor (once flights have ≥ 3 results); both give up after 120 s. For the six static-backed agents, error results are suppressed so the static data remains; likewise a place-facts AI error after the crawler's Phase 0 facts is never sent (the agent fills only groups the crawler left empty).
3. **Phase 2** — The itinerary agent synthesises activities + hotels into a day-by-day plan. Starts as soon as both inputs are ready, with a 60-second timeout and template fallback. Once the itinerary is final, an adversarial optimisation loop (`services/itinerary_optimization.py`) runs: the stress-test agent audits the plan (pacing, timings, visa deadlines, weather clashes, carbon), the itinerary agent revises it to fix every high-risk finding (`must_fix`, at most 2 revisions, kept only if no worse: fewer high findings, or as many with a score at least as good), and the stress test re-audits with its prior findings; 150 s total budget, 160 s outer deadline. The stream sends itinerary v1, then the revised itinerary, then the final `stress_test` (`findings` with ids, `mitigated` high-risk items, `iterations`, `revisions`); every itinerary carries per-day `carbon` (`services/carbon_daily.py`, labelled estimates) and `carbon_total_kg`.
   **Background enrichment.** After URL enrichment, hotels/activities/places_to_see/events get a real photo each (`services/item_images.py`), in two passes: `quick_images` (item page og:image, Wikipedia, Wikimedia Commons, cache) with the enriched section, then `complete_images` as one more background task and re-stream (keyless **DuckDuckGo image search** / SerpAPI, every candidate shown to the model for watermark and right item in `image_review.py`, model-widened queries, last a licensed photo of the area marked `depicts`). **Never show a watermarked picture**: stock sites are refused in `image_rules.py` and `frontend/src/utils/stockPhotos.js`; never a model URL, never a placeholder; `strip_model_images` runs after each agent), and flights/activities/places_to_see/events plus visa/emergency_card get independent multi-verifier checks (`services/item_verification.py`, `services/emergency_verification.py`, `item_verifier` agent: link check, web search, AI cross-check, reference tables; `verified` needs two different websites (`site_of`, registered domain) and no contradiction — the AI cross-check and our tables never count). Each section streams first with `pending` ("Checking…"), then once more with the results; kill switches `ITEM_IMAGES_ENABLED`, `ITEM_VERIFICATION_ENABLED`.

Agent definitions live in `.agents/*.md` (28 files) using YAML frontmatter (`name`, `description`) and a markdown body for the system prompt. They are loaded by `backend/app/agents/loader.py`. `BaseAgent.execute()` makes one model call per attempt through `core/llm.py` (agent model, JSON output, `max_tokens` 16384, no tools), behind a global concurrency semaphore (`AGENT_MAX_CONCURRENCY`, default 6), with up to 4 attempts, exponential backoff on rate limits and a compact-retry when output hits the token cap.

Each specialist agent subclass in `backend/app/agents/` overrides `run(request)` to build a user prompt and parse the JSON result. All execution goes through `BaseAgent` — no per-agent API plumbing. `ToolAgent.enrich()` does background link lookups (DuckDuckGo via `ddgs` in `web_tools.py`; Serper as tier 2).

**Models:** every model call goes through `backend/app/core/llm.py` (`generate`, `stream`, `generate_sync`), which picks the provider from `LLM_PROVIDER`. `auto` (the default) picks `gemini` when `GCP_PROJECT` is set, or when no `ANTHROPIC_API_KEY` is configured and Application Default Credentials resolve a project; otherwise `anthropic` — so prod (GCP_PROJECT set) runs Gemini and a local `.env` with only an Anthropic key keeps Claude. The resolved provider is logged at startup and reported by `/health/agents` (`llm_provider`, `llm_provider_reason`).
- `gemini`: Gemini on Vertex AI with Application Default Credentials (no API key; `GCP_PROJECT`, `GCP_LOCATION` default `global`). **Gemini 3.5 Flash-Lite** (`gemini-3.5-flash-lite`, thinking `minimal`, JSON mode) for every specialist agent, packing, pricing advisor, itinerary, stress test, link import, discovery, layover, the chat-itinerary agent and chat routing/extraction; **Gemini 3.8 Flash** (`gemini-3.8-flash`, thinking `low`) only for chat conversational answers (streamed token by token) and narrative.
- `anthropic` (local dev / rollback, needs `ANTHROPIC_API_KEY`): Haiku 4.5 (`claude-haiku-4-5-20251001`) and Sonnet 4.6 (`claude-sonnet-4-6`) in the same two roles.

Every call logs an `llm_usage` line (label, model, input/output/thinking tokens, latency; never content). AI spend is hard-capped by a GCP spend-cap budget: a 403/429 that names billing/budget becomes `LLMError(spend_cap=True)`, later calls fail fast for 5 min, sections get `{"error": "AI limit reached for this month — try again on the 1st.", "error_code": "ai_limit"}`, chat sends that text as a `delta`, and `/discover`, `/compare/destination`, `/import/extract` and `/nearby` answer `503`; `BILLING_DISABLED` gets its own message (`ai_billing`). Gemini calls time out at 120 s (`generate_sync`: 8 s, no retries); a thinking level the model rejects fails startup. `generate_grounded` (Gemini only; Anthropic → `grounding_unavailable`, 503 on its routes) runs one text-output call with Google Search or Maps grounding and returns text + grounding chunks/supports/queries; used only by `/live-check` and Near me v2, whose results Google's terms keep to the requesting user (no storage, cache or scheduled use — watches/alerts stay on SerpAPI). Vertex reads no GIF: link import converts GIF→PNG with Pillow, else `422 gif_unsupported`. `backend/scripts/llm_eval.py` (manual, never CI) runs the six saved searches in `backend/tests/fixtures/llm_eval/` on a provider/model and compares two runs into a Markdown report.

### SSE Streaming

The search endpoint (`POST /api/search`) returns a `text/event-stream` response. Each SSE event is `data: {JSON}\n\n` (plus `agent_status` events, keepalive comments, and a final `done`). Complete error-free runs are cached 30 min. The frontend parses the stream via a **Web Worker** (`sseWorker.js`) to keep SSE parsing off the main thread. Results are rendered section-by-section as they arrive.

The chat endpoint (`POST /api/chat`) streams similarly via `chatWorker.js`. Chat is **knowledge-first**: topic questions are answered from the model's own knowledge; specialists run only if the model fails to answer. A planning request streams `planning_start → trip_map → itinerary_generating → comprehensive_itinerary → planning_done` (chat-itinerary agent). `section_result` events appear only in the specialist fallback and refinement paths. An optional `intent` field routes an inline co-pilot action: `intent: "itinerary_qa"` (the timeline **Swap** / **Why here?** pills) answers about the itinerary already in `search_results` — plus the user's plan, preferences and taste — in one knowledge call, never a re-plan (the word "itinerary" in the prompt would otherwise trip the planning patterns). A natural-language itinerary question is also caught when an itinerary is in context (`_is_itinerary_question`).

Every non-error section streamed by `/api/search` (and `/flights|hotels|activities/filtered`) carries `data.verification` (`level`: verified / partial / unverified / conflict, plus `label`, `summary`, `checks`, `pending`), computed by `backend/app/services/verification.py` from existing evidence only (pure: no network or LLM calls, never an `error` key). The frontend renders it as a chip + popover in the section header (`VerificationBadge.jsx`); chat does not use it. Derived sections (itinerary, packing_list, pricing_advisor, stress_test) carry no chip (`verify_section` returns None); "Verified" needs two different outside websites or the authority's own dated record (`authority: "official"`); one source (live fare, Open-Meteo, a provider page, a cited fact) or our own table is `partial` with `basis: source|reference`, AI text is `unverified`, and a section is as strong as its weakest key fact. `rules: 2` marks the current rule set (clients ignore older verdicts, so saved results cannot show a false badge); `confidence` is always `null`. Never add a badge for anything below Verified/Official. `test_no_section_is_verified_on_a_single_source` guards this. Next steps (Trip Knowledge Graph): `docs/Verification-Architecture.md`.

### Static Fallback Pattern

Six agents are backed by static lookup tables in `static_results.py` (visa, SIM, tips, getting-around, forex, emergency card) and follow a **static-first, AI-enhanced** pattern:
- Phase 0 sends instant static data with `source: 'static'` → frontend shows it as "Enhancing…"
- Phase 1 sends AI-enhanced data with `source: 'ai'` → frontend replaces static data, status becomes "Done"
- If the AI agent **fails** (returns `{"error": ...}`), the error is suppressed and the static data is retained. Both backend and frontend enforce this.

### Backend — Python / FastAPI

- **Framework**: FastAPI with uvicorn (Python 3.12)
- **Validation**: Pydantic v2 models in `backend/app/schemas/` (`request.py`: `TravelSearchRequest` resolves origin/destination to airport codes)
- **Config**: pydantic-settings with `.env` support (`backend/app/core/config.py`); every setting has a default
- **Auth**: JWT (HS256, PyJWT, 24 h web; claims `uid` + `tv` token version, a missing `tv` = 0) + bcrypt. Self-registration (`api/routes/signup.py`: sign-up → pending account → single-use verify-email link, password reset; off until `SIGNUP_ENABLED=true` and email delivery are both set; `SIGNUP_MODE=open|invite`, invites via `admin_invites.py`; an untrusted provider email is held in the verify token until its link is redeemed, and reset mail goes only to a verified address or a pending sign-up) and admin-created users (`admin.py`, count as verified for AI). `sessions.py`: revocable sessions, mobile refresh tokens (rotation, 30 s grace, family revoke), logout-all. OAuth (`oauth.py`, `services/oauth/`: Apple, Google, GitHub, Facebook; PKCE + state, config-gated per provider, auto-link only to a verified account from a trusted provider email, Facebook untrusted by default). Account area (`account.py`, `avatars.py` → `$DATA_DIR/avatars`, `account_data.py` export/delete, settings, onboarding). Unverified accounts cannot use AI; a per-user daily AI quota (`quota.py`, `AI_DAILY_QUOTA_*`) sits on top of the 10-minute windows. Game engine (`app/game/`, `rules.json`, `GET /api/game/me|catalog`): server-side idempotent XP/badge/streak awards, `hide_game` setting. Contract for web/iOS/Android: `docs/Accounts-API.md` (frozen, additive only). `/search`, `/discover` and single-agent routes accept anonymous calls via `get_optional_user` (inactive users count as anonymous)
- **Persistence**: one SQLite file, `$DATA_DIR/airports.db`, holding all 51 tables (airports, places, place_names, features, feature_names, admin1, meta, nationalities, users, plans, preferences, recent_searches, feedback, taste_signals, notifications, devices, fare_watches, fare_watch_history, fare_watch_quota, fare_watch_user_quota, price_watches, price_watch_history, telemetry_daily, telemetry_daily_totals, telemetry_rollups, plus the Phase 1 account tables of `db/accounts_schema.py`: account_tokens, refresh_tokens, user_identities, oauth_tickets, invite_codes, user_settings, user_onboarding, ai_usage_daily, xp_ledger, user_badges, user_streaks; the 7 Phase 2 trip tables of `db/trips_schema.py`: trip_expenses, trip_journal, trip_ratings, trip_prep, trip_snapshots, trip_checkins, user_countries; the 5 Phase 3 alert tables of `db/alerts_db.py`: alert_prefs, alert_savings, alert_outbox, alert_digests, alert_advice; plus `db/api_budget_db.py`: api_budget (paid-API hard caps) and tripadvisor_location_ids (Tripadvisor location IDs only)); raw product-telemetry events are the one exception, `telemetry_events` in a separate `$DATA_DIR/telemetry.db` (WAL, pruned after `TELEMETRY_RETENTION_DAYS` = 90, never backed up; the daily rollup tables above are). Optional GCS backup (`BACKUP_BUCKET`): `BACKUP_MODE=vm` in production (disk authoritative, restore only if the DB is missing and `DATA_DIR/.voyager-data-disk` exists, no merge, user tables uploaded when their hash changes every 5 min + at shutdown, `backup_ok` in `/health`; `db/vm_backup.py`); default `cloudrun` mode is the legacy restore-every-start + 60 s merge (`db/backup.py`)
- **Place data**: OurAirports + GeoNames files committed in `backend/app/db/data/`, versioned seed at startup; `lookup_city_iata` / `resolve_place` resolve typed places to airports locally; country names in any language (`countries.csv` `names`), suburbs yield to namesakes with their own airport (`places.satellite`), and notable islands/parks/mountains resolve via `features.csv.gz`
- **Caching**: in-memory cachetools TTLCache (TTL 30 min, max 500 entries)
- **Rate limits**: in-process sliding window (`core/rate_limit.py`)
- **Telemetry**: `POST /api/telemetry` (anonymous-friendly, own `telemetry` bucket, 204; 404 when `TELEMETRY_ENABLED=false` or `telemetry.db` could not be opened at startup; a global disk guard drops batches, still 204, past `TELEMETRY_MAX_DB_MB` = 1024 (file + WAL) or `TELEMETRY_MAX_EVENTS_PER_DAY` = 200000 per UTC day) validates every event against the closed registry `telemetry/registry.py` (unknown events/props dropped; props are tokens, numbers, booleans or enums, so no free text), appends to `telemetry.db` (`db/telemetry_db.py`); an hourly lifespan task (`telemetry/maintenance.py`) rolls up UTC days and prunes. `GET /api/config` hands clients `public_base_url`, telemetry settings and feature flags; `GET /api/admin/telemetry/summary?days=` feeds the admin Analytics tab (`users_7d` included). Docs: `docs/Telemetry.md` (event table, a registry test requires every event be listed there), `docs/Privacy.md`.
- **UI language**: AI-calling requests accept `locale` (`en es de fr hi zh bn`, default English); `BaseAgent.execute(locale=)` appends a language instruction to the system prompt and the search cache keys per language (`core/cache.request_digest`; English keys unchanged). Static Phase 0 tables stay English.
- **Logging**: stdlib logging, JSON unless `LOG_FORMAT` is set to something other than `json`

### Frontend — React / Vite

- **Framework**: React 18 with React Router 7 (`react-router-dom` 7.18)
- **Build**: Vite 6 (dev server port 5174, proxies `/api` and `/health` → `http://localhost:8001`)
- **Styling**: Tailwind CSS 3.4
- **Maps**: Leaflet + react-leaflet
- **State**: React context for auth/preferences (`AuthContext.jsx`) and search results (`SearchDataContext.jsx`), local state for selections
- **Streaming**: Web Workers for SSE parsing (`sseWorker.js`, `chatWorker.js`)
- **Pages**: `SearchPage` → `ResultsPage`, `ChatPage`, `PreferencesPage`, `AdminPage` (Users, Feedback, Analytics tabs), `LoginPage`, `ChangePasswordPage`, `SharePage` (public)
- **Theme**: light default, dark via Tailwind `darkMode: 'class'` (`html.dark`). Colours come from `frontend/design/tokens.json` → `npm run tokens` → generated `src/theme/tokens.css` (CSS variables, never hand-edited); `src/theme/ThemeContext.jsx` (`system|light|dark`, `localStorage tp_theme`); `public/theme-init.js` sets the class before first paint (external because CSP is `script-src 'self'`). Docs: `docs/Theming.md`.
- **i18n**: i18next + react-i18next, 7 languages (en es de fr hi zh bn); catalogues `src/i18n/locales/<lang>/<ns>.json` (55 namespaces; en bundled, others lazy chunks), plurals `_one/_other`, keys `ns:area.thing`, language in `localStorage tp_lang`, `src/i18n/format.js` (`fmtNumber/fmtCurrency/fmtDate/fmtRelative`); `src/i18n/catalog.test.js` fails on any missing key, bad plural form, or placeholder/tag mismatch. New UI strings go in all 7 languages. Docs: `docs/Internationalization.md`.
- **Telemetry SDK**: `src/telemetry/` (`client.js` queue/batching, `consent.js`, `autocapture.js`, `perf.js`, `routes.js`); never blocks the UI, switches itself off for the session on any non-OK response, a network error or `enabled:false` from `/api/config`; routes are templates; EU/EEA/UK/CH timezones are opted out until the user answers `ConsentPrompt` (`tp_consent`), Preferences has the switch, and the footer's "Privacy choices" (`data-tid="privacy.choices"`, every page incl. /login and /share) reopens the prompt for anyone; the legacy `utils/analytics.js` `track()` is gated by the same `telemetryAllowed()`. Interactive elements carry `data-tid` (the element name in telemetry, never its text). Social sign-in buttons (`components/auth/`) show "coming soon" until `GET /api/auth/providers` exists (Phase 1).
- **Parity**: `docs/Feature-Parity.md` lists each feature per client (web / Android / iOS); update it with any client-visible feature.
- **My Plan**: Drawer widget on both ResultsPage and ChatPage for selecting flights, hotels, activities, places, free walking tours, events, SIM plans, tips, transport options, packing items and itinerary slots. Plans are persisted to the backend.

## Project Layout

```
.agents/                28 agent definitions (name + description frontmatter, prompt body):
                        flights, weather, hotels, activities, places, walking_tours, events,
                        visa, sim, tips, emergency_card, getting-around, forex, place_facts,
                        packing_list, pricing_advisor, itinerary, stress_test, discovery,
                        layover, link_import, booking_import, chat, chat-itinerary, travel_ease,
                        item_verifier, plan_namer, orchestrator (descriptive only)
.github/workflows/      ci.yml (also reusable; PRs/branches: build-only image checks, path-filtered),
                        docs.yml, prod-scan.yml (daily Trivy of both :prod images), deploy.yml (push to
                        main + weekly no-cache refresh, also forced by any run when prod's io.voyager.fresh-at is >8 days old: `ci` ∥ `build-app` / `build-caddy` [skip if `prod`'s
                        io.voyager.{app,caddy}-inputs = deploy/ci/image-inputs-id.sh, else build → GHCR
                        → Trivy] → `promote-app` / `promote-caddy`, each only if ci + its build passed:
                        deploy/ci/promote-image.sh = HEAD check → cosign sign + verify → move `prod`;
                        no VM/GCP access)

deploy/gcp/             VM kit: compose.yaml (app + caddy), Caddyfile, caddy.Dockerfile (SPA + Caddyfile
                        inside; label io.voyager.caddy-runtime from caddy-runtime-id.sh),
                        app.env.example,
                        host/ (first-boot.sh, deploy.sh signed-digest deployer: app + edge releases in
                        /var/lib/voyager/edge (current/prev1/prev2 symlinks, admin-API reload, drain +
                        recreate on runtime change, rollback), governor.py egress governor, window.sh
                        weekly reboot window, systemd units), tests/ (test_deploy.py + fakes)
deploy/ci/              deploy workflow scripts (not shipped to the VM): image-inputs-id.sh (build-inputs
                        hash), build-decision.sh, promote-image.sh, trivy-scan.sh (the one Trivy
                        policy); tests/

backend/
  Dockerfile            build from the repo root (copies backend/ and .agents/)
  requirements.txt      locked runtime deps, requirements-dev.txt for tests/lint: generated from the .in
                        files by deploy/ci/lock-python.sh, never edited by hand
  scripts/build_place_data.py   offline place-data generator
  scripts/llm_eval.py           offline LLM provider/model eval (run + compare)
  scripts/verification_prototypes.py   manual prototypes quoted by docs/Verification-Architecture.md (never CI)
  tests/                pytest suite + data/golden_places.csv
  app/
    main.py             FastAPI app, lifespan (restore → seed → tables → admin → backup loop), routers, /health
    agents/             loader, base_agent, orchestrator, chat_agent, chat_itinerary_agent,
                        *_agent.py specialists, static_results.py, web_tools.py
    api/routes/         one router per domain (56): search, chat, compare, discover, flights,
                        hotels, activities, visa, sim, tips, getting_around, forex, itinerary,
                        events, walking_tours, layover, stress_test, plans, preferences,
                        recent_searches, taste, airports, nationalities, auth, admin,
                        feedback, analytics, link_import, fare_watches, price_watches,
                        notifications, devices, nearby, live_check, telemetry, client_config,
                        signup, sessions, oauth, account, avatars, account_data, quota,
                        game, admin_invites, social, social_ideas, admin_social, play, trips, trip_prep, trip_money, trip_journal,
                        trip_offline, trip_today, trip_recap, tripadvisor, carbon, place_facts, plan_name
    game/               engine, rules, hooks, rules.json (XP rules, badges, levels, streaks)
                        quiz/ (bank.json, pure engine); social + play (Phase 5): db/social_db,
                        social_ideas_db, quiz_db, play_db; services/social_profile, moderation,
                        idea_snapshot, feed_rank, leaderboard, challenge
    telemetry/          registry (closed event schema), maintenance (hourly rollup + prune)
    core/               config, llm (provider seam), auth, cache, rate_limit, logging_config, places (fold_place, hints)
    db/                 database (schema, lookup_city_iata, search_airports), places_db,
                        seed_airports, seed_nationalities, airport_regions, backup,
                        users_db, plans_db, preferences_db, recent_searches_db, feedback_db, taste_db,
                        fare_watch_db, price_watch_db, notifications_db, devices_db, telemetry_db
      data/             committed place data, hints.json, README (sources/licences)
    middleware/         analytics (request logging), request_id
    schemas/            request.py, travel.py
    services/           serp_flights, serper_places, activity/places URL resolvers,
                        walking_tours (crawler), compare, verification, name_match,
                        fare_watch, price_watch, price_rules, hotel_prices, activity_prices,
                        alert_email, push (FCM), account_email, avatar, account_maintenance
      oauth/            provider protocol + apple, google, github, facebook, JWKS, secrets_box
      price_sources/    one price-watch source per kind: hotel, activity, trip
    utils/geo.py        city coordinates

frontend/src/
  App.jsx, main.jsx     routing, auth guards, always-mounted tabs, attribution footer
  pages/                Search, Results, Chat, Preferences, Admin, Login, ChangePassword, Share
  components/           BestValuePackage, BudgetPlanner, CompareTable, CostBreakdown,
                        FareCalendarStrip, FeedbackWidget, ItinerarySection, OnboardingTour,
                        PlanExport, PlanViewModal, RecentSearches, TimelineView, TripMap,
                        VerificationBadge, WalkingToursSection, ConsentPrompt
    admin/              TelemetrySummary (Analytics tab)
    auth/               SocialSignInButtons
    ui/                 AirportSearch, NationalitySearch, NavBar, TagInput, TravelerPanel, AttributionFooter,
                        LanguagePicker, ThemeToggle
  context/              AuthContext, SearchDataContext (+ AlertsContext)
  i18n/                 index (i18next set-up), format, languages, locales/<lang>/<ns>.json
  telemetry/            client, consent, autocapture, perf, routes
  theme/                ThemeContext, themeStorage, tokens.css (generated)
  hooks/                useFirstRunTour
  journey/              paths, tripTabs (journey routing)
  offline/              registerSW, packStore (IndexedDB), outbox, useOfflinePack, useOnline
  components/trips/     trips hub and trip-screen pieces (prep, offline pack, today, expenses, journal, recap)
  (pages)               TripsPage, TripPage, PlayPage, YouPage (journey)
  ../public/sw.js       offline service worker (app shell only; never touches /api)
  services/api.js       axios client + streamSearch and API helpers
  utils/                pure helpers (bestValuePackage, budgetPlanner, compare, fareCalendar,
                        itineraryLayout, schedule, planExport, planPrint, planHelpers, remix, …)
  workers/              sseWorker, chatWorker
frontend/design/tokens.json   colour tokens (source of truth); frontend/public/theme-init.js anti-flash

infrastructure/gcp/     bootstrap.sh (idempotent gcloud, --dry-run, --update-host),
                        migrate_old_prod.py (old-prod export → user tables), tests/
docs/                   mkdocs sources (canonical TitleCase pages; lowercase files are stubs)
docs_homepage/          gh-pages landing page
```

## Running Locally

```bash
# Both servers (from project root)
./start.sh            # Starts backend (8001) + frontend (5174)
./stop.sh             # Stops both

# Backend only (from backend/)
pip install -r requirements.txt
uvicorn app.main:app --port 8001 --reload

# Frontend only (from frontend/)
npm install
npm run dev

# Containers (from project root): frontend on 8080, backend on 8001
docker compose up --build
```

LLM locally: with `LLM_PROVIDER=auto` (default) a `backend/.env` holding only `ANTHROPIC_API_KEY` keeps using Claude. For Gemini, run `gcloud auth application-default login` and set `GCP_PROJECT` (e.g. `voyager-prod-ohzkl`).

Tests: `cd backend && python3 -m pytest -q` (model clients are stubbed in `conftest.py`; tests never reach Vertex or Anthropic); deploy kit: `python3 -m pytest -q deploy/gcp/tests infrastructure/gcp/tests`, `shellcheck -x deploy/gcp/*.sh deploy/gcp/host/*.sh deploy/gcp/tests/*.sh infrastructure/gcp/*.sh` (CI's ubuntu-latest has shellcheck 0.9; check with `docker run --rm -v "$PWD:/mnt" -w /mnt koalaman/shellcheck:v0.9.0 -x …`), deploy tests need Linux (`deploy/gcp/tests/host_checks.sh` in `debian:trixie`); `cd frontend && npm test` (on Node 20.18 prefix `NODE_OPTIONS=--experimental-require-module`). Lint: `ruff check backend/`, `cd frontend && npx eslint src/ --max-warnings 0`. Docs: `mkdocs build --strict`.

## Key Conventions

- **Agent definitions are config, not code.** Edit `.agents/*.md` to change agent behavior (system prompts). The Python agent classes handle prompting, execution and JSON parsing.
- **All agents return JSON.** Every specialist agent outputs a structured JSON object — no prose, no markdown. The `BaseAgent._parse_json()` method has three fallback strategies for extraction.
- **Parallel-first execution.** Independent agents always run concurrently via `asyncio.gather` / `asyncio.create_task`. Only the itinerary (and the stress test after it) depends on prior results.
- **Static-first, AI-enhanced.** Visa, SIM, tips, getting-around, forex and emergency-card have curated static lookup tables that provide instant results. If the AI fails, static data is retained.
- **Two-way preference binding.** Changes on the Search form sync back to Preferences on submit; saved Preferences pre-fill the Search form on load.
- **My Plan selections.** Users can select individual items into a plan drawer, or add the whole rule-based best-value package from the Results page in one click (with Undo). Selections are saved/loaded via the plans API. Moved/removed itinerary activities persist as an overlay in `selections.itinerary_layout` (keyed by original slot, fingerprinted to the itinerary), with edits/notes in `itinerary_edits` / `itinerary_notes`; display, export and share follow it. Itinerary times are derived (`utils/schedule.js`), never stored, except that picked slots keep their scheduled times. Both ResultsPage and ChatPage support the full plan workflow, including the cost breakdown and calendar (.ics) / print-PDF export.
- **Trips and the journey (Phase 2).** `/api/trips*` (frozen contract: `docs/Trips-API.md`, additive changes only; own trips only, others' answer `404 trip_not_found`). A trip is a `plans` row with dates; its phase (dreaming, planning, ready, on_the_road, memories) is derived from the dates unless overridden. Prep checklist (auto/N-A items), offline snapshot (`PUT /trips/{id}/snapshot`, at most `TRIP_SNAPSHOT_MAX_BYTES`) + `GET /trips/{id}/offline-pack`, expenses and journal (idempotent by `client_id`, per-trip caps), place ratings/visits (`visited_at` is a never-cleared first-visit marker; clients use `visited`), daily check-ins, and a recap with countries/continents visited, all feeding the game. The web UI is behind `JOURNEY_UI_ENABLED` (off by default; `features.journey` in `/api/config`); the offline pack is `/sw.js` + IndexedDB (cleared on sign-out) and `OFFLINE_PACK_ENABLED=false` removes it from every client on next load. Settings: `READY_WINDOW_DAYS`, `TRIP_MAX_EXPENSES/JOURNAL/PLACES`, `TRIP_SNAPSHOT_MAX_BYTES`.
- **Trip comparison.** The Search page's third mode, "Compare", takes 2–3 destinations plus shared trip fields and calls `POST /api/compare/destination` once per destination in parallel (per-column loading/error + Retry); results render in `CompareTable` and "Plan this trip" runs the compared request as a normal full search. Pure helpers live in `frontend/src/utils/compare.js`.
- **Plan from a link.** The Search page's "From a link ✨" mode sends a URL, pasted text or 1–4 screenshots to `POST /api/import/extract` (SSRF-safe fetch in `services/link_fetch.py`, `link_import` agent, place resolution and grouping in `services/link_import.py`, `import` rate bucket, default 20). The reviewed places go into a normal search as `must_include` plus `import_source`: they lead Activities, and `services/must_include.py` makes sure every one is scheduled in the itinerary (`from_link` slots, `link_extras`, `link_coverage`).
- **Fare watch & alerts.** `/api/fare-watches` + `/api/notifications`; a lifespan scheduler (`services/fare_watch.py`, only with `SERPAPI_KEY`) re-checks leased watches within a daily SerpAPI budget, and the pure `evaluate()` holds the trigger + anti-spam rules (one alert per check; separate own-dates / nearby-dates references; repeats need a further max($15, 5 %) drop unless re-armed by a rebound; never on the baseline; 24 h cap); optional SMTP email (`services/alert_email.py`); optional FCM push to the Android app's registered devices (`services/push.py`, fire-and-forget from each watch service's `_notify`, only with `FCM_SERVICE_ACCOUNT_FILE`); UI in `components/alerts/`, `pages/AlertsPage.jsx`, `context/AlertsContext.jsx`.
- **Price watch (hotels, activities, trips).** `/api/price-watches` on the same scheduler, SerpAPI budget and active limit as fare watch; each kind is a `PriceSource` in `services/price_sources/` (`hotel`, `activity`, `trip`, registered via `SOURCE_MODULES`), shared own-price rules in `services/price_rules.py` (steps: fares/hotels max($15, 5 %), activities max(1 unit, 5 %), trips max($25, 4 %)). Honesty: prices are observed or labelled estimates; estimates are frozen and never alert; no live part → `422 no_live_price`; activity prices come from Google results for GetYourGuide/Viator listings, never scraped, in the listing's currency; a trip's flight is the cheapest fare on the dates.
- **Social and Play (Phase 5).** Frozen contract `docs/Social-API.md` (additive only). `SOCIAL_ENABLED` (`/api/social/*`: handle-only profiles, follows, blocks, ideas feed, comments, reports, admin moderation; keyword filter, no AI) and `PLAY_ENABLED` (`/api/play/*`: server-timed daily quiz and packs from a committed bank, head-to-head, weekly leaderboards, weekly challenge; also needs `GAME_ENABLED`, no AI); both default on, `features.social` / `features.play`; hide_game users get 403 on Play.
- **Price alerts 2.0 (Phase 3).** Additive over fare/price watch: `services/alert_pipeline.py` is the one seam in each `_notify`, and it runs only when `PRICE_ALERTS_V2_ENABLED=true` (`settings.price_alerts_v2_enabled`, default `true`, revert with `false` in `app.env`; off = legacy behaviour byte for byte). On: drop facts go into `data.drop`, `alert_savings` records the observed drop ("caught a drop of $X", never "you saved"; USD in `total_usd`, other currencies in `by_currency`, estimates never count or award), Deal-hunter XP/badges come from `game/alert_hooks.py` (`game/rules.json`), and push/email go through `services/alert_delivery.py` (quiet hours in the account timezone, per-kind daily caps, `instant=targets_only`, grouped pushes via the `alert_outbox` loop every `ALERT_FLUSH_INTERVAL_S`; the in-app row is always written). Opt-in weekly `price_digest` (`services/alert_digest.py`: in-app + email, push only with `digest_push`, once per ISO week via `alert_digests`, at `ALERT_DIGEST_HOUR_LOCAL`). Read models need no SerpAPI: story (`services/alert_story.py`, advice codes + params), savings, suggestions, cached AI advice (flights only, `ALERT_ADVICE_TTL_HOURS`). `POST /api/alerts/quick-watch` creates a pending watch (`pending_first_check`, no live look; `503 live_prices_off` without a key), and the scheduler (`services/alert_schedule.py`) orders first looks and adapts intervals. Contract: `docs/Alerts-API.md` (frozen). `/config` reports `features.alerts_api`, `price_alerts_v2`, `live_prices`; the UI (`components/alerts2/`) shows when `price_alerts_v2` is true, or for one browser via `localStorage.tp_alerts2="1"` when `alerts_api === 2`.
- **Share links 2.0 (Phase 4).** `/api/shares` (create idempotent per user+kind+plan, list, revoke; kinds `plan`, `recap`, `savings`; table `shares`), behind `SHARING_V2_ENABLED` (`features.sharing`). Privacy by default: `services/share_public.py` whitelists, hides dates/origin/name unless the options say so, scrubs date-like keys and ISO strings from selections, and OG/card show at most month+year. `GET /api/share/{token}` serves legacy plan tokens unchanged plus new tokens; `/page` (OG/Twitter HTML, `noindex`) and `/card.png?size=link|story` (Pillow, `services/share_card.py`, TTL cache cleared on revoke) are public; Caddy sends crawler User-Agents on `/share/<token>` to `/page` and falls back to the SPA on 4xx/5xx. Buckets `share_public` / `share_manage`; set `PUBLIC_BASE_URL` for absolute OG URLs. No XP, no view counting. Contract: `docs/Sharing-API.md` (frozen).
- **Crawler data (official facts).** `services/crawler_client.py` (async httpx to the crawler VM's private `/v1` read API, bearer `CRAWLER_API_TOKEN`, pinned self-signed cert `CRAWLER_CA_PEM`/`CRAWLER_CA_FILE`, 1.5 s timeout, 15 min cache, 60 s circuit breaker, never raises) + `services/crawler_facts.py` (fetch, map, attribute, apply). Off unless `CRAWLER_ENABLED` + URL + token (`features.crawler_data`, `/health` `crawler`); off or down = byte-identical to before. Forex rates (ECB/BoC/Frankfurter) replace the model's numbers; emergency card gets official numbers, the traveller's embassy (`embassy`) and the FCDO medical list (`medical_facilities`), and when the crawler answered without an office/list the model's embassy and hospital phones are removed (`phone_unverified`): never a guessed number as fact; visa gets `official_entry` (rules, advisories; Wikipedia `visa_reference` only as a labelled cross-check); events + itinerary `public_holidays`; pricing advisor `typical_fares` ("not a live price"); trip carbon footprint (`services/carbon_live.py`): a DESNZ set newer than `carbon_factors.json` replaces matching rows, grid intensity (`/v1/carbon/grid`) prices stays in countries without a hotel factor (`crawler_source` per line, `crawler_sources`). Every fact carries a source (name, link, as-of, licence, attribution); share-alike or conflicting facts are never merged or sent to a model; facts given to a model are wrapped as untrusted reference data. UI: `components/OfficialData.jsx`. Docs: `docs/Crawler-Data.md`.
- **Tripadvisor ratings (Terra).** `POST /api/tripadvisor/attractions` (auth, `tripadvisor` bucket 10, `TRIPADVISOR_ENABLED` + `TRIPADVISOR_API_KEY`, `features.tripadvisor`): on-demand only (a button in its own card after Places to see), never from background jobs, search, chat or tests. Terms: store only location IDs (`tripadvisor_location_ids`), never content (no cache, plan, share, offline pack, telemetry, logs); logo + link back on every name/review count; shown as returned, in Tripadvisor's order, never merged into our lists/ranking/verification/package/itinerary; `no-store` + `noindex`; never to any LLM. Hard budget in `api_budget` (reserve max billable units in BEGIN IMMEDIATE, refund unbilled; `TRIPADVISOR_BUDGET_CAP` 1000, paused at the cap; WARN `tripadvisor_budget` + admin email at 80 % and the cap; `/health` `tripadvisor` + `tripadvisor_budget_ok`). Docs: `docs/Tripadvisor.md`.
- **Place facts.** `facts` section on Results + `POST /api/place-facts` (light_ai), `PLACE_FACTS_ENABLED` (default on) → `features.place_facts`. Places come from our place data (`resolve_place`: city GeoNames id, admin1 region, country; multi-city: each city, a shared country once); `crawler_client.place_facts` reads `/v1/facts` by `geonames_id` and `country` (1 h cache); `services/place_facts.py` maps each fact with its `citation` (source, link, as-of, licence, attribution), `origin`/`source` `crawler`, `lang` + optional `value_lang`; only `text_origin` `templated`/`rewritten` is shown (any other origin dropped); Factbook/Wikidata country near-duplicates (same quantity) keep the Wikidata one unless the figures differ; only `llm_ok`, open-licence, non-conflict facts reach the `place_facts` agent, as untrusted reference data. The agent fills only empty groups (historical, fun, popular, unbelievable, little_known; the crawler writes no `fun` facts, so that group is always AI), each fact `origin: 'ai'`, `verified: false`, `citation: null`, any model URL/source dropped; AI fails → crawler facts stay. UI `components/PlaceFactsSection.jsx` (after Tips, hidden without the section; selectable into My Plan as `selections.place_facts`). Docs: `docs/Place-Facts.md`.
- **Trip carbon footprint.** `POST /api/carbon/trip` (`services/carbon.py`): pure, deterministic, no LLM/network; factors only from the generated `app/data/carbon_factors.json` (`scripts/build_carbon_factors.py` from DESNZ 2026 + OWID food; each value has source/year/unit; never hand-edit); flights prefer TIM `emissions` (per leg, connecting legs summed per segment), else DESNZ great-circle × band/cabin with RF; every line is `measured_tim`/`factor`/`estimate`; own `carbon` bucket (120), 512 KB cap, `CARBON_FOOTPRINT_ENABLED` → `features.carbon`. The response's `targets_hint` (current and floor kg per category, levers) feeds the client Carbon planner sliders; an optional `target_kg` returns `suggested_appetite`, and a re-plan sends `carbon_target_kg` + `carbon_targets` with `carbon_appetite = min(suggested, current)` (never loosens the user's dial). Daily itinerary carbon: `services/carbon_daily.py`. Docs: `docs/Carbon-Footprint.md`.
- **Flight booking links & one-way.** The model never writes booking URLs; `services/flight_links.py` builds verified deep links (`booking_links` = Google Flights, Skyscanner, Kayak — Google first — plus `booking_url`; `airline_url` kept separate) from the request's resolved IATA codes and dates, for the live and AI paths and every multi-city leg. A live SerpAPI result keeps its own URL; a model URL is replaced, and a link is built only when the inputs are usable (never a guess). One-way (`trip_type == "one_way"`, via `serp_flights.flight_return_date`) sends SerpAPI `type=2` and no return date, prompts the model for a one-way price, and watches only the outbound fare; the trip end still sizes stays and the itinerary.
- **Map tiles.** `GET /api/config` always carries a `map` block (`services/map_tiles.py`, built from settings, never raises, OSM fallback on any misconfig): `tile_url`/`url`, `subdomains` (array), `attribution`, `labels`, `max_zoom`, `tile_size`, `zoom_offset`. With `MAP_TILE_API_KEY` set it serves Esri `arcgis/navigation` with English labels (512 px → clients honour `tile_size`/`zoom_offset`); without a key it is OpenStreetMap (`labels: "local"`), identical to before. Clients draw it via `utils/mapTiles.js` (`isSafeTileUrl` rejects any non-`{s/z/x/y/r}` placeholder) / Android `MapTileTemplate`. Docs: `docs/Map-Tiles.md`.
- **Budget planner is client-side.** The Results page budget planner (`utils/budgetPlanner.js`) splits the budget into per-person shares and checks already-loaded results; only "Find cheaper hotels" calls the API (the existing hotel filter).
- **Batch 4 (hero images, verification, city names, re-plan, section footers).** (1) Hero images come only from real sources (`services/item_images.py`); no model URLs, no generated art and **no placeholder**; the detail modal is image-free. (2) The verified/unverified chip lives **only** in a section header/accordion title (never per line item or per emergency number); (the `confidence` score added here was removed by the honest-labels rule: always `null`); `item_verification.py` widened (`MAX_UNITS` 48, `CONCURRENCY` 6) to verify more items. (3) The itinerary can be added to My Plan whole or by day, deduped by slot key with Undo (`utils/itineraryPlan.js`, like the best-value package). (4) Every Re-plan button (Carbon planner, Budget planner, Trip Optimization) aggregates **all** staged Itinerary-Studio edits into one request (`ResultsPage` `pendingReplanRef`/`recordReplan`→`runReplan`; `utils/replan.js` keys `carbon_target_kg,carbon_targets,carbon_appetite,optimizations,trip_type` + budget), so no change is lost. (5) Open collapsible sections end with a `SectionFooter` (Back to top + Collapse). (6) City names, not IATA codes, show in the Results header and everywhere, via `hooks/useAirportCities.js` → `GET /api/airports/resolve` (Android `PlaceNameLookup` falls back to `/airports/search`). (7) The auto plan name is catchy and code-free: `POST /api/plan-name` (`plan_namer` agent, light_ai) with a deterministic local fallback (`utils/planHelpers.js` web, `core:domain generatePlanName` Android), both built from the **city** name; a user-typed name always wins. Parity: all seven are implemented on web and Android.
- **Batch 5 (image coverage, visible verification, itinerary Q&A).** (1) Image coverage root cause: hotels/activities/events rarely have a crawlable own page (search-link `booking_url`s) or a Wikipedia article, and the old `search` step needed a `SERPAPI_KEY` prod lacks — so most items had no image. Fix: `services/item_images.py` `search` now tries **DuckDuckGo images** (`ddgs.images`, keyless, same reachability as the link-enrichment text search) first, then SerpAPI; a hit is kept when the host is reputable/the listing's own OR the result title names the item (`name_matches`). (2) ~~The section-header verification chip now shows for **every** level, unverified included, with the confidence appended~~ — **superseded by the positive-only header rule below**; web `VerificationBadge` + Android `VerificationChip`/`verificationChipLabel`. (3) The itinerary **Swap** / **Why here?** pills send `intent: "itinerary_qa"` (web `CoPilotProvider`→`coPilotStream`; Android `CoPilotAsker`→`CoPilotViewModel`→`ChatRequest.intent`) so the co-pilot answers about the existing itinerary with full plan/profile/taste context instead of re-planning (`chat_agent._itinerary_qa`). Parity: all three on web and Android.
- **Verified badges (positive-only per-item, Official tier, trip trust summary).** Three additive parts, all evidence-only (never invent data). (1) **Positive-only per-item trust chips** return to result cards (flights, hotels, activities, places, events) via `components/items/ItemVerifiedBadge.jsx` — same visual language and portalled popover as the section `components/VerificationBadge.jsx`, with the full verifier breakdown also in the item detail modal — but a card mounts the chip **only** when the item carries a genuine positive signal: a `verified` status backed by two websites in its checks (`utils/evidence.js` / `ItemVerification.isVerified`), a flight `live_fare`, or `link_verified` ("found online"). `partial`, `unverified`, `conflict` and `pending` items show **no** per-item chip, so cards stay calm and absence never reads as "bad". (2) **Official source tier:** facts read from the authority's own dated record (entry rules, emergency numbers, central-bank rates; sections only, never items) render a distinct "Official · as of <date>" badge instead of a generic "Verified". `services/verification.py` adds **additive** `authority: "official"` + `as_of` on a section's `verification`. (3) **Trip-level trust summary:** a compact rollup in the My Plan drawer and the print/export view (`components/TripTrustSummary.jsx`), computed client-side by `utils/planTrust.js` (`computePlanTrust(selections, sections)`), e.g. "9 of 12 selected items independently confirmed · 2 prices are estimates · visa & emergency info from official sources"; "confirmed" counts verified items only, and the official sentence needs both visa and emergency to be official. **Backward-compatible across the independent SPA/backend deploy:** the new `authority`/`as_of` fields are optional, so an older SPA just shows "Verified" and an older backend sends no `authority` and the chip is unchanged. This **supersedes Batch-4 item (2)'s "section-header only, never per line item" rule for positive signals** — positive signals now also show a per-item chip; partial/unverified/conflict still show no per-item chip. (4) **Positive-only section headers** (supersedes batch-5 #3): the section-header chip also shows **only** for `verified` or `official`; `partial`, `unverified`, `conflict` and `pending` show **no header chip** (the inline conflict *banner* on visa/emergency stays, as a safety warning). A list section is `verified` only when every item is — an honest, strict bar we never loosen, so most list headers stay blank and official logistics show "Official". Reference: `docs/Verification-Badges.md`.
- **Budget tiers are explicit.** Hotels must cover luxury, premium, mid-range, and budget options. Activities get a model-assigned relevance score 0.0–1.0 (no embedding model).
- **Place data is generated.** Don't hand-edit `backend/app/db/data/*.csv*`; regenerate with `backend/scripts/build_place_data.py`. `hints.json` is hand-curated. GeoNames data is CC BY 4.0 — keep the attribution ("Contains data from GeoNames (geonames.org), CC BY 4.0").

## API

All endpoints are under `/api` (Swagger UI at `/docs`). Full list: `docs/API-Reference.md`.

| Endpoint | Description |
|---|---|
| `POST /api/search` | SSE streaming search — runs all agents (optional auth) |
| `POST /api/search/sync` | Non-streaming search (testing) |
| `POST /api/discover` | "Surprise me" — 5 destination suggestions |
| `POST /api/compare/destination` | One-destination summary (cost, flight, hotel, weather, visa, ease) for Compare mode |
| `POST /api/chat` | SSE streaming chat with plan commands and planning |
| `POST /api/flights`, `/hotels`, `/activities` (+ `/filtered`) | Single agents, with filters |
| `POST /api/flights/fare-calendar` | Cheapest live fare for departure ±3 days (same trip length); auth, single-city, needs `SERPAPI_KEY` (503 otherwise) |
| `POST /api/visa`, `/sim`, `/tips`, `/getting-around`, `/forex`, `/itinerary`, `/events`, `/walking-tours` | Single specialist agents |
| `POST /api/place-facts` | Place facts for each destination, its region and its country: crawler facts with sources, AI-suggested facts (no source) for empty groups (optional auth, light_ai; `404 place_facts_disabled` when off) |
| `POST /api/layover`, `POST /api/stress-test` | Layover mini-plan; itinerary audit (Re-check) |
| `POST /api/auth/login`, `POST /api/auth/change-password`, `GET /api/auth/me` | Auth; sign-up, verify, reset, OAuth, sessions, account, game: `docs/Accounts-API.md` |
| `/api/admin/users*`, `GET /api/admin/feedback` | Admin: create/deactivate/reactivate/reset users; feedback |
| `POST /api/feedback`, `POST /api/analytics/events` | Feedback widget; batched UI events |
| `GET/PUT /api/preferences`, `GET/DELETE /api/taste-profile` | Preferences; Taste Graph |
| `GET/POST /api/recent-searches`, `DELETE /api/recent-searches/{id}` | Last 8 searches per user |
| `GET/POST /api/plans`, `GET/PUT/DELETE /api/plans/{id}` | Saved plans |
| `POST/DELETE /api/plans/{id}/share`, `GET /api/share/{token}` | Share links (public read) |
| `GET /api/airports/search`, `GET /api/nationalities/search` | Typeaheads |
| `GET /api/airports/resolve?codes=NYC,TYO` | Batch-4 #6: resolve airport/metro codes to `{code, city, country}` (city names shown in place of codes across clients; public, `max-age=86400`, ≤ 25 codes, unknown codes omitted) |
| `POST /api/plan-name` | Batch-4 #7: a catchy, engaging auto plan name with NO airport codes from the trip (city-resolved destinations, interests, dates), light_ai with a deterministic local fallback; `features.plan_namer` |
| `GET/POST /api/devices`, `DELETE /api/devices/{id}`, `POST /api/devices/unregister` | Android push devices (FCM tokens: masked in lists, only ever in bodies; auth) |
| `POST /api/nearby` | Near me: nearest known place to `lat`/`lng` + activities there (auth, light_ai, cached 1 h per ~5 km cell); `sections: true` → v2: see/eat/shop/stay from one Google-Maps-grounded Gemini call, items only from Maps chunks, `attribution`, `sources`, never cached |
| `POST /api/tripadvisor/attractions`, `GET /api/admin/tripadvisor/budget` | Live Tripadvisor ratings on demand (never stored; see `docs/Tripadvisor.md`); admin budget used/cap |
| `POST /api/carbon/trip` | Trip CO₂e from plan `selections` or a search `results` summary: total, categories, per-line method, sources, assumptions, comparisons, train hint (anonymous, `carbon` bucket; no LLM) |
| `POST /api/live-check` | "Search the web now" for one of the caller's watches (`kind` flight/hotel/activity/trip + `watch_id`, 404 if not theirs): prompt built from the stored watch, Google Search grounding, `summary`/`quotes`/`sources`/`searched_for`; never stored or cached (auth, light_ai; 502 `live_check_failed`) |
| `POST/GET /api/shares`, `DELETE /api/shares/{token}`, `GET /api/share/{token}/page`, `GET /api/share/{token}/card.png` | Share links 2.0: manage (auth, `share_manage`), crawler page and card image (public, `share_public`); see `docs/Sharing-API.md` |
| `GET /api/alerts/summary`, `GET /api/alerts/watches/{kind}/{id}/story`, `POST .../advice`, `GET /api/alerts/suggestions` | Savings tally, price story, cached AI tip (flights, `light_ai`), watch suggestions for a saved plan (auth; no SerpAPI; see `docs/Alerts-API.md`) |
| `POST /api/alerts/quick-watch` | One-tap pending watch (`503 live_prices_off` without `SERPAPI_KEY`, `409 watch_limit`; auth) |
| `GET/PUT /api/alerts/preferences`, `GET/POST /api/alerts/digest/unsubscribe` | Digest, quiet hours, caps, grouping; digest stop-emails page (public, token) |
| `POST /api/telemetry` | Batch (≤ 100) of product-telemetry events from any client; gzip accepted, 64 KB cap; closed registry, always 204 for a well-formed batch; 404 when disabled; own `telemetry` bucket (60 / 10 min), dropped past the global disk guard (still 204), never behind `ALLOW_ANONYMOUS_AI` |
| `GET /api/config` | Public client config: `public_base_url`, `telemetry {enabled, flush_interval_s, max_batch}`, `features`; `Cache-Control: max-age=300` |
| `GET /api/admin/telemetry/summary` | Admin: daily users/sessions/events, top events and screens, `users_7d` (`days` 1–90) |
| `/api/social/*`, `/api/play/*`, `/api/admin/social/*` | Social and Play (Phase 5, flags `SOCIAL_ENABLED` / `PLAY_ENABLED`): `docs/Social-API.md` |
| `GET /health`, `GET /health/agents` | Health (reports `serpapi_configured`, `push_configured`, `crawler`); deep LLM check on the configured provider (`llm`, `llm_provider`) |

**Rate limits.** Every AI-calling endpoint is rate-limited per signed-in user (or per client IP when anonymous) in an in-process sliding window (`backend/app/core/rate_limit.py`, wired as router dependencies in `main.py`). Account buckets per 10 min: login 10, auth_email 10, email_address 3, signup 5, oauth 30, refresh 60, account 30. AI defaults per 10 minutes: search 10 (`/search`, `/search/sync`), chat 30, compare 30, discover 10, light_ai 60 (every single-agent route, `/*/filtered`, `/flights/fare-calendar`, `/stress-test`, `/layover`, `/nearby`, `/live-check`). Over the limit → `429` with `Retry-After` and a string `detail` the frontend shows as-is. Chat-triggered full plans also count against the search bucket (`ChatAgent._full_plan_refusal` calls `try_consume` before any full plan — at the top of `_run_comprehensive_planning`, or up front for refinements that rebuild the itinerary; over it, a friendly in-stream message instead of a 429). `/telemetry` has its own `telemetry` bucket (`RATE_LIMIT_TELEMETRY`, 120), and `/carbon/trip` its own `carbon` bucket (`RATE_LIMIT_CARBON`, 120; no AI, anonymous allowed). `/auth/login` has its own `login` bucket (10 per IP) plus a per-username failure lock (20). `ALLOW_ANONYMOUS_AI=false` (production) makes every AI router require sign-in. Settings: `RATE_LIMIT_*` (see docs/Configuration.md); tests run with `RATE_LIMIT_ENABLED=false`.

**Production runtime.** The image runs `python -m app.entrypoint`: optional Secret Manager secrets (`SECRET_MANAGER_SECRETS`) into the process env only, refuses an empty `JWT_SECRET_KEY`, execs uvicorn (1 worker, `--timeout-graceful-shutdown 5`, proxy headers only from `FORWARDED_ALLOW_IPS`, never `*`). `/search` and `/chat` stream through `core/sse.guarded_stream` (15 s keepalives; every task the stream started is cancelled when the client disconnects). Push can use ADC (`FCM_USE_ADC`). `GET /internal/streams` (`{"active_streams": n}`, 404 when forwarded, not routed by Caddy) lets the VM's deployer drain before recreating Caddy.

### TravelSearchRequest

```json
{
  "origin": "NYC",
  "destination": "Tokyo",
  "departure_date": "2026-04-01",
  "return_date": "2026-04-08",
  "interests": ["food", "history", "adventure"],
  "nationality": "American",
  "residence_permits": [],
  "existing_visas": [],
  "budget_usd": 3000,
  "num_travelers": 2
}
```

Optional: `adults`/`children`/`seniors`/`infants`, `accessibility_needs`, `destinations` + `destination_nights` (multi-city), `pace`, `serendipity`, `trip_type` (`round_trip`|`one_way`; one-way = no return flight, `return_date` stays the trip end), `carbon_appetite` (0–1 dial, bands low/balanced/flexible), `carbon_target_kg` + `carbon_targets` (Carbon planner re-plan), `optimizations` (selected Trip Optimization suggestions, ≤ 12). The trip fields reach every agent via `agents/trip_context.py` (`locale_kw` → `BaseAgent.execute(trip_context=)`, appended to the system prompt; default values = unchanged prompts and cache keys). `taste_context` is set server-side.

## Dependencies

**Backend**: fastapi, uvicorn, pydantic, pydantic-settings, httpx, google-genai (Gemini on Vertex AI, pinned 2.34.0), anthropic (fallback provider), PyJWT, bcrypt, cachetools, pyyaml, ddgs, beautifulsoup4, google-cloud-storage, google-auth (FCM signing)

**Frontend**: react, react-dom, react-router-dom 7, i18next 26.5.11, react-i18next 17.1.9, leaflet, react-leaflet, axios, lucide-react, @tanstack/react-query (provider only), tailwindcss 3.4, vite 6, vitest (date-fns and clsx are listed but unused)
