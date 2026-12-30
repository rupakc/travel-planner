# API Reference

The backend is a FastAPI app (`backend/app/main.py`). Every endpoint is under `/api` except `/health` and `/health/agents`. A running instance serves Swagger UI at `/docs`, ReDoc at `/redoc` and the schema at `/openapi.json`; locally that is http://localhost:8001/docs.

**Authentication.** Send the token from `POST /api/auth/login` as `Authorization: Bearer <token>`. Tokens are HS256 JWTs valid for 24 hours. In the tables below:

- **user**: a valid token for an active user is required (`401` otherwise).
- **admin**: the user must also be an admin (`403` otherwise).
- **optional**: anonymous calls are allowed. With a valid token for an active user, the Taste Graph is applied and rate limits count per user; otherwise (including a deactivated user's token) the caller is anonymous and counted per IP.
- **none**: no token needed.

---

## Rate limits

Endpoints that call the AI agents are rate-limited per caller (the signed-in user, or the client IP for anonymous requests) over a sliding 10-minute window (`backend/app/core/rate_limit.py`). Every accepted request counts, including cached responses and requests later rejected as invalid (`422`) or unauthenticated (`401`); only requests answered with `429` do not.

| Bucket | Endpoints | Default limit |
|---|---|---|
| search | `POST /api/search`, `POST /api/search/sync` | 10 |
| chat | `POST /api/chat` | 30 |
| compare | `POST /api/compare/destination` | 30 |
| discover | `POST /api/discover` | 10 |
| import | `POST /api/import/extract`, `POST /api/import/booking`, `POST /api/import/resolve-place` | 20 |
| images | `POST /api/item-images` (not counted in the daily AI quota) | 40 |
| tripadvisor | `POST /api/tripadvisor/attractions` (signed-in only; not an AI route) | 10 |
| carbon | `POST /api/carbon/trip` (pure computation, anonymous-friendly; not an AI route) | 120 |
| light_ai | `POST /api/flights`, `/hotels`, `/activities` and their `/filtered` variants, `/flights/fare-calendar`, `/visa`, `/sim`, `/tips`, `/getting-around`, `/forex`, `/itinerary`, `/events`, `/place-facts`, `/plan-name`, `/walking-tours`, `/layover`, `/layover/details`, `/stress-test`, `/nearby`, `/live-check`, `/fare-watches` (create), `/fare-watches/{id}/check`, `/price-watches` (create), `/price-watches/{id}/check`, `PUT /auth/email` | 60 |
| collaborate | `POST /api/plans/{id}/collaborators` (per user) | 20 |
| watch_match | `POST /api/fare-watches/match`, `POST /api/price-watches/match` (per user) | 240 |
| health | `GET /health/agents` | 30 |

Each bucket is counted separately, with one exception: a chat turn that starts a full trip plan (including a refinement that rebuilds the itinerary) also takes one token from the caller's **search** bucket, so searches and chat-planned trips share one budget; over it, the already-open chat stream answers with a friendly `delta` saying roughly how many minutes to wait, then `done` (no `429`, no `error`). Over the limit the API answers `429 Too Many Requests` with a `Retry-After` header (seconds) and:

```json
{"detail": "Too many requests — please wait 42 seconds and try again."}
```

Limits are configurable (see [Configuration](Configuration.md#rate-limits)). The counter is in-process, so each backend process counts on its own.

## Request size limits

`backend/app/core/body_limit.py` counts every request body as it arrives and refuses one over its route's limit with `413` and a string `detail`, before it is parsed:

| Route | Limit |
|---|---|
| Everything not listed | 256 KB |
| `/api/import/*` | 30 MB |
| `/api/account/avatar` | 2 MB file (`avatar_too_large`) |
| `/api/chat`, `/api/plans*` | 2 MB |
| `/api/trips/{id}/snapshot` | 1 MB (`snapshot_too_large`; the stored snapshot has its own limit) |
| `/api/stress-test` | 1 MB |
| `/api/carbon/*` | 512 KB |

A body over 256 KB on a route that needs a sign-in is refused with `401` when there is no valid access token. All large bodies being received share 64 MB; when that is used up, the answer is `503` with `Retry-After: 5`.

Fields have limits too (`422`): place names 200 characters, 20 stops, trips up to 366 days ending by 2100, passwords 1024 characters, and a new chat message 20,000 characters (older turns are shortened instead). Free-form JSON (saved plans, snapshots, feedback metadata) must be finite numbers, at most 60 levels deep. A `422` lists `{type, loc, msg}` per problem and never repeats the submitted value.

---

## Endpoint index

| Method | Path | Auth | Purpose |
|---|---|---|---|
| POST | `/api/auth/login` | none | Username and password → JWT |
| POST | `/api/auth/change-password` | user | Change own password; returns a new token |
| GET | `/api/auth/me` | user | Current user |
| GET | `/api/auth/sessions` | user | Live mobile sessions (refresh families); optional `X-Refresh-Token` marks `current` |
| DELETE | `/api/auth/sessions/{id}` | user | Revoke one session; `404 session_not_found` if not yours |
| PUT | `/api/auth/email` | user | Set or clear the account email (for fare alert emails) |
| POST | `/api/admin/users` | admin | Create a user with a temporary password |
| GET | `/api/admin/users` | admin | List users (no password hashes) |
| DELETE | `/api/admin/users/{username}` | admin | Deactivate a user (not yourself) |
| POST | `/api/admin/users/{username}/reactivate` | admin | Reactivate a user |
| POST | `/api/admin/users/{username}/reset-password` | admin | Set a new password |
| POST | `/api/feedback` | user | Submit feedback |
| GET | `/api/admin/feedback` | admin | List feedback (filters `page`, `category`, `min_rating`) |
| POST | `/api/analytics/events` | user | Batch of up to 50 UI events, logged as JSON; `204` |
| POST | `/api/telemetry` | optional | Batch of up to 100 product-telemetry events; `204`, `404` when disabled |
| GET | `/api/config` | public | Client config: `public_base_url`, telemetry settings, feature flags |
| GET | `/api/admin/telemetry/summary` | admin | Daily users/sessions/events, top events and screens (`days` 1–90) |
| POST | `/api/search` | optional | SSE streaming search (all agents) |
| POST | `/api/search/sync` | optional | Same run, one JSON response (testing) |
| POST | `/api/discover` | optional | 5 destination suggestions; a signed-in caller's Taste Graph is applied (no request change) |
| POST | `/api/compare/destination` | user | One-destination summary for Compare mode |
| POST | `/api/import/extract` | user | Places from a link, pasted text or screenshots (plan from a link) |
| POST | `/api/import/booking` | user | Booked flights, stays and ground transport from a confirmation (link, text or screenshots); no personal data |
| POST | `/api/import/resolve-place` | user | Place one unplaced spot in a typed town |
| POST | `/api/chat` | user | SSE chat with plan commands and planning |
| GET, POST | `/api/plans` | user | List own plans; save a plan. A plan holds at most 1,000,000 characters of JSON (`422 plan_too_large`), a person at most 300 plans (`409 plan_limit`) and 60 million characters (`409 plan_storage_full`); updates are checked too, and a plan may always shrink |
| GET, PUT, DELETE | `/api/plans/{id}` | user | Get, rename/update, delete a plan you own or collaborate on (`access` in the reply: `owner`, `editor` or `viewer`; a viewer can't update, `403`; only the owner deletes). `share_token` is `null` for everyone but the owner. The reply carries `version` (bumped on every edit), `last_edited_by`/`last_edited_at` and `section_meta` (per-section `{by, at, version}`). PUT takes either `selections` (whole blob, legacy) or `sections` (a shallow top-level merge so two people editing different sections never collide), optional `name`, and optional `base_version` for optimistic concurrency: a stale `base_version` writes nothing and answers `409 {detail:{code:"conflict", plan:<current>}}` so the client rebases and retries |
| GET | `/api/plans/{id}/events` | user | SSE live stream for a shared plan (owner/collaborators; `features.collab_live`): an initial `hello` (`version`, `viewers`), then `plan_updated` / `presence` / `votes_updated`. The open stream also marks the caller present |
| POST | `/api/plans/{id}/presence` | user | Heartbeat `{editing: bool}`; keeps the caller present and returns the current `viewers` |
| GET, PUT | `/api/plans/{id}/votes` | user | Group voting (`features.collab_voting`): list per-item tallies (`up`/`down`/`score`) + the caller's own votes; `PUT {item_kind, item_key, vote(+1/-1/0), label?}` casts or clears one vote. Anyone with plan access may vote — a vote never changes the plan |
| GET, POST | `/api/plans/{id}/collaborators` | user | List collaborators (owner or collaborator); invite a user by username (owner only; ≤10 with pending ones; `role`: `editor`, the default, or `viewer`; `collaborate` bucket). Each entry has `status`: `accepted`, or `pending` until the person accepts (only the owner sees pending ones). An invitation is answered the same way whether or not the username exists |
| PUT | `/api/plans/{id}/collaborators/{username}` | user | `{"role": "editor"\|"viewer"}`: change what a collaborator, or a waiting invitation, may do (owner only) |
| DELETE | `/api/plans/{id}/collaborators/{username}` | user | Remove a collaborator or withdraw an invitation (owner removes anyone; a collaborator can remove themselves). When a collaborator goes, an existing link from `POST /api/plans/{id}/share` is replaced; the owner's reply says so (`share_link_replaced`) |
| GET | `/api/plan-invites` | user | Invitations waiting for the caller: `{invites: [{plan_id, plan_name, invited_by, role, created_at}]}` |
| POST, DELETE | `/api/plan-invites/{plan_id}/accept`, `/api/plan-invites/{plan_id}` | user | Accept (the plan then appears in `GET /api/plans`) or decline an invitation; `404` if there is none. The owner is not told about a decline |
| POST | `/api/plans/{id}/share` | user | Create (or return) the public share token |
| any | `/api/trips*` | user | Trips: phases, prep checklist, offline snapshot and pack, expenses, journal, place ratings and visits, check-ins, recap, stats. Specified in [Trips API](Trips-API.md) |
| DELETE | `/api/plans/{id}/share` | user | Revoke the share token (no UI uses it) |
| GET | `/api/share/{token}` | none | Public, sanitised shared plan (legacy and Phase 4 tokens; `share_public`) |
| POST | `/api/shares` | user | Create (or update the options of) a share link for a plan, recap or savings tally (`features.sharing`; see [Sharing API](Sharing-API.md)) |
| GET | `/api/shares` | user | The caller's share links, newest first |
| DELETE | `/api/shares/{token}` | user | Revoke a share link (204) |
| GET, PUT | `/api/social/profile` | user | Own social profile (handle, visibility, opt-in fields); `features.social`, see [Social and Play API](Social-API.md) |
| GET | `/api/social/handles/check`, `/api/social/profile/{handle}` | user | Handle availability; a public profile (privacy-projected) |
| PUT, DELETE | `/api/social/follow/{handle}` | user | Follow (or request) and unfollow |
| GET, POST | `/api/social/follow-requests`, `.../{handle}/accept`, `.../{handle}/decline` | user | Incoming follow requests |
| GET | `/api/social/following`, `/api/social/followers`, `/api/social/blocks` | user | Handle lists |
| PUT, DELETE | `/api/social/block/{handle}` | user | Block and unblock (two-way, silent) |
| POST, GET, DELETE | `/api/social/ideas`, `/api/social/ideas/{id}`, `/api/social/profile/{handle}/ideas` | user | Publish a plan or recap snapshot as an idea; read, delete, list by author |
| GET | `/api/social/feed` | user | Ideas feed (`for_you`, `following`, `new`) |
| PUT, DELETE, POST | `/api/social/ideas/{id}/like`, `/api/social/ideas/{id}/save` | user | Like; save = remix into the caller's own plans |
| GET, POST, DELETE, PUT | `/api/social/ideas/{id}/comments`, `/api/social/comments/{id}`, `/api/social/comments/{id}/helpful` | user | Comments and the helpful mark |
| POST | `/api/social/reports` | user | Report an idea, comment or profile (204) |
| GET, POST, DELETE | `/api/admin/social/queue`, `/api/admin/social/{target}/{id}/decide`, `/api/admin/social/users/{handle}/restrict` | admin | Moderation queue, approve or remove, restrict a user |
| GET | `/api/play/state`, `/api/play/history`, `/api/play/challenge` | user | Play hub, own quiz history, weekly challenge (`features.play`) |
| POST, GET | `/api/play/quiz`, `/api/play/quiz/{id}` | user | Start or resume a daily, pack or challenge quiz; read a session |
| POST | `/api/play/quiz/{id}/answer` | user | Answer one question (checked and timed server-side) |
| GET, POST | `/api/play/h2h`, `/api/play/h2h/{id}/accept`, `/api/play/h2h/{id}/decline` | user | Head-to-head matches |
| GET | `/api/play/leaderboard` | user | Weekly global or friends board (opt-in, handles only) |
| GET | `/api/share/{token}/page` | none | Server-rendered Open Graph page for link-preview crawlers (`noindex`) |
| GET | `/api/share/{token}/card.png` | none | Share card PNG, `size=link` (1200x630) or `story` (1080x1920) |
| GET, PUT | `/api/preferences` | user | Get or update preferences |
| GET, POST | `/api/recent-searches` | user | Last 8 searches; record one |
| DELETE | `/api/recent-searches/{id}` | user | Remove one (`204`, or `404`) |
| GET, DELETE | `/api/taste-profile` | user | Learned taste profile; reset it |
| GET | `/api/airports/search?q=&limit=` | none | Airport and place typeahead |
| GET | `/api/airports/resolve?codes=NYC,TYO` | none | Resolve airport/metro codes to `{code, city, country}` (city names in place of codes; `max-age=86400`, ≤ 25 codes, unknown omitted) — batch-4 #6 |
| GET | `/api/nationalities/search?q=&limit=` | none | Nationality typeahead |
| POST | `/api/flights`, `/api/flights/filtered` | optional | Flights agent; with filters |
| POST | `/api/flights/fare-calendar` | user | Cheapest live fare for departure ±3 days |
| POST | `/api/hotels`, `/api/hotels/filtered` | optional | Hotels agent; with filters |
| POST | `/api/activities`, `/api/activities/filtered` | optional | Activities agent; with filters |
| POST | `/api/gastronomy` | optional | Gastronomy agent (restaurants, street food, markets, must-try dishes, delivery apps) with URL + image enrichment |
| POST | `/api/visa`, `/api/sim`, `/api/tips`, `/api/getting-around`, `/api/forex` | optional | Single specialist agents |
| POST | `/api/itinerary` | optional | Itinerary agent |
| POST | `/api/events` | optional | Events agent (no frontend caller) |
| POST | `/api/place-facts` | optional | Place facts: crawler facts with sources, AI-suggested facts for empty groups ([Place Facts](Place-Facts.md)) |
| POST | `/api/plan-name` | optional | Catchy, code-free auto plan name from the trip (light_ai, deterministic fallback; `features.plan_namer`) — batch-4 #7 |
| POST | `/api/walking-tours` | optional | Crawled free walking tours |
| POST | `/api/layover` | optional | Layover mini-plan |
| POST | `/api/layover/details` | optional | Source-grounded layover info for the Layover Details modal ([Layover Details](Layover-Details.md)) |
| POST | `/api/stress-test` | optional | Audit an itinerary |
| GET, POST | `/api/fare-watches` | user | List own fare watches; watch a trip's fare (takes the baseline) |
| POST | `/api/fare-watches/match` | user | The caller's watch for a trip, or `null` (no live lookup) |
| GET, PATCH, DELETE | `/api/fare-watches/{id}` | user | Get, edit (pause/resume, mode, target, ±3 days, email), delete own watch |
| POST | `/api/fare-watches/{id}/check` | user | "Check now": one live check |
| GET | `/api/fare-watches/unsubscribe?token=` | none | "Stop emails" link from alert emails: confirmation page (no change) |
| POST | `/api/fare-watches/unsubscribe?token=` | none | Turn email off for that watch (the confirmation form, or RFC 8058 one-click) |
| GET, POST | `/api/price-watches` | user | List own hotel / activity / trip price watches (`?kind=`); watch a price (matches it live, takes the baseline) |
| POST | `/api/price-watches/match` | user | The caller's price watch for a subject, or `null` (no live lookup) |
| GET, PATCH, DELETE | `/api/price-watches/{id}` | user | Get, edit (pause/resume, mode, target, email), delete own price watch |
| POST | `/api/price-watches/{id}/check` | user | "Check now": one live look |
| GET, POST | `/api/price-watches/unsubscribe?token=` | none | "Stop emails" for one price watch: confirmation page (GET), turn off (POST / one-click) |
| GET | `/api/alerts/summary` | user | Savings tally: `total_usd`, `by_currency`, drops caught, targets hit, milestones |
| GET | `/api/alerts/watches/{kind}/{id}/story` | user | Price story for one watch (points, lowest, typical range, verdict, advice code); stored data only, no SerpAPI |
| POST | `/api/alerts/watches/{kind}/{id}/advice` | user | Cached AI price tip, flights only (`422 advice_unsupported` otherwise); `light_ai` bucket |
| POST | `/api/alerts/quick-watch` | user | One-tap watch, created pending with no live look (`503 live_prices_off` without `SERPAPI_KEY`, `409 watch_limit`) |
| GET | `/api/alerts/suggestions?plan_id=` | user | Up to 5 watch suggestions for a saved plan, built locally |
| GET, PUT | `/api/alerts/preferences` | user | Digest, quiet hours, caps, grouping, `digest_push` |
| GET, POST | `/api/alerts/digest/unsubscribe?token=` | none | "Stop the weekly digest": confirmation page (GET), turn off (POST / one-click) |
| GET | `/api/notifications` | user | Own notifications, newest first (`unread_only`, `limit` 1–100, `offset`) |
| GET | `/api/notifications/unread-count` | user | `{"count": n}` |
| POST | `/api/notifications/read` | user | Mark `ids` (or `all`) read |
| GET, POST | `/api/devices` | user | List own push devices (tokens masked); register an FCM token |
| DELETE | `/api/devices/{id}` | user | Remove one of own devices by id (`204`, or `404`) |
| POST | `/api/devices/unregister` | user | Sign-out: forget a token sent in the body (`204`, idempotent) |
| POST | `/api/nearby` | user | Near me: nearest known place to a coordinate and things to do there (v1), or places to see / eat / shop / stay from Google Maps grounding (`sections: true`) |
| POST | `/api/tripadvisor/attractions` | user | Live Tripadvisor ratings for the top attractions near a destination, on demand (`features.tripadvisor`; never stored; see [Tripadvisor Ratings](Tripadvisor.md)) |
| GET | `/api/admin/tripadvisor/budget` | admin | Tripadvisor billable entities used / cap |
| POST | `/api/carbon/trip` | none | Trip carbon footprint from a plan's `selections` or a search `results` summary: `total_kg`, `categories`, `lines` (method `measured_tim` / `factor` / `estimate`), `sources`, `assumptions`, `comparisons`, `lower_carbon`. Pure and deterministic, no LLM (`features.carbon`; 404 when off, 413 over 512 KB; see [Carbon Footprint](Carbon-Footprint.md)) |
| POST | `/api/item-images` | same as AI routes | A photo for result cards that have none, or whose photo didn't load |
| POST | `/api/live-check` | user | "Search the web now" for one of the caller's watches (Google Search grounding; never stored) |
| GET | `/health` | none | Liveness and capability flags |
| GET | `/health/agents` | none | Deep check with one tiny call to the configured LLM provider (cached 5 min) |

The single-agent routes accept anonymous calls; only the rate limit protects them.

---

## Auth

Accounts, sessions, OAuth sign-in, the account area, avatars, export and deletion, the daily AI quota, the game and admin invites are specified in [Accounts API](Accounts-API.md), the frozen contract the web, iOS and Android clients build against. This page covers the original auth endpoints; the legacy request and response keys are unchanged.

### POST /api/auth/login

```json
{ "username": "admin", "password": "your-password" }
```

Response (`401` for wrong credentials or an inactive account):

```json
{
  "access_token": "eyJ...",
  "token_type": "bearer",
  "user": { "username": "admin", "is_admin": true, "requires_password_change": false, "email": null }
}
```

If `requires_password_change` is `true`, the frontend sends the user to `/change-password` first.

### POST /api/auth/change-password

```json
{ "current_password": "old", "new_password": "at-least-8-chars" }
```

Returns `{"access_token": "...", "token_type": "bearer"}` with a fresh token. `400` if the current password is wrong or the new one is shorter than 8 characters.

### GET /api/auth/me

Returns `{ "username", "is_admin", "requires_password_change", "email" }`.

### PUT /api/auth/email

`{"email": "me@example.com", "password"?}` asks for a new account email (trimmed, lower-cased; rate-limited in the light_ai bucket); `""` removes it and turns email off on all the user's fare watches. The new address becomes the account's when its link is used; a confirmed one stays in use until then. Returns `{"email", "email_verified", "pending_email", "verification_sent"}`. Replacing or removing a confirmed address needs the password: `403 reauth_required` or `password_incorrect` (an account without a password needs a sign-in from the last 15 minutes: `403 fresh_login_required`). `422` for an address that isn't `local@domain.tld`; `409` when another account has confirmed it. Set from the Preferences page.

Self-registration is `POST /api/auth/signup` (see [Accounts API](Accounts-API.md)). Admins can also create users:

### POST /api/admin/users

```json
{ "username": "newuser", "password": "TemporaryPassword123", "email": null, "is_admin": false }
```

`201` with the user (no password hash). The new user must change the password on first login. `409` for a duplicate username or email, `400` for a password under 8 characters. `POST /api/admin/users/{username}/reset-password` takes `{"new_password": "..."}`.

---

## Search

### POST /api/search

The main endpoint. It streams results as Server-Sent Events. **Auth:** optional. Responses for a complete, error-free run are cached for 30 minutes and replayed instantly.

**Request body** (`TravelSearchRequest`, `backend/app/schemas/request.py`):

```json
{
  "origin": "London",
  "destination": "Tokyo",
  "departure_date": "2026-06-01",
  "return_date": "2026-06-14",
  "nationality": "British",
  "interests": ["food", "history", "nature"],
  "budget_usd": 4000,
  "num_travelers": 2,
  "adults": 2, "children": 0, "seniors": 0, "infants": 0,
  "accessibility_needs": [],
  "residence_permits": [],
  "existing_visas": [],
  "destinations": null,
  "destination_nights": null,
  "pace": "balanced",
  "serendipity": 0.5,
  "trip_type": "round_trip",
  "carbon_appetite": 0.5,
  "carbon_target_kg": null,
  "carbon_targets": null,
  "optimizations": null,
  "locale": "de"
}
```

`locale` is optional: one of `en`, `es`, `de`, `fr`, `hi`, `zh`, `bn` (anything else is a `422`). When it is not English, every model call for the request is told to write its human-readable text in that language (JSON keys, enum values, codes, URLs, prices, currency codes, dates and place names stay as in English), and the response cache keeps a separate entry per language. Absent or `en` behaves exactly as before. The static Phase 0 data (visa, SIM, tips, getting around, forex, emergency card) stays English until the AI result replaces it. The same field is accepted by `POST /api/chat`, `/api/discover`, `/api/compare/destination` and the single-agent and `/filtered` routes. The web app sends the UI language.

Five optional trip-setting fields shape every agent (all additive; at their defaults a request behaves, prompts and caches exactly as before, and `GET /api/config` reports `features.trip_type`, `carbon_appetite`, `carbon_replan`, `optimization_replan`):

- `trip_type`: `round_trip` (default) or `one_way`. One-way searches, prices and books no return flight (a multi-city trip has no final leg home); `return_date`, when given, is still the trip end used for stays, the itinerary and packing.
- `carbon_appetite`: 0–1 (default 0.5), the Search form's Carbon footprint dial. Bands: below 0.34 `low` (minimise emissions), below 0.67 `balanced` (today's behaviour), else `flexible` (carbon is not a constraint).
- `carbon_target_kg`: whole-trip CO₂e target in kg (≥ 0) from the Carbon planner's re-plan, or `null`.
- `carbon_targets`: per-category kg targets from the Carbon planner sliders, keys any of `flights`, `stays`, `transport`, `activities`, `food`; unknown keys and non-numeric or negative values are dropped, and an empty object becomes `null`.
- `optimizations`: Trip Optimization suggestions selected for a re-plan, each `{id, title, detail?, category?}` (strings whitespace-collapsed and cut to 80 / 200 / 600 / 40 characters; at most 12 kept, repeats dropped).

`spending_style` (`low` or `high`, else `null`) is set by the server from the caller's saved Preferences on `/api/search`, `/api/search/sync` and chat plans, only when `budget_usd` is absent; a client's value is overwritten there, and any other value is dropped. It is a hint beside the settings below, never a requirement, and a request without it keeps its prompts and cache key.

The server turns them into agent-specific guidance (`backend/app/agents/trip_context.py`) appended to each agent's system prompt: one-way rules for flights, pricing, itinerary, stress test, visa and packing; low-carbon or flexible ranking for flights, hotels, activities, places, walking tours, events, getting around, itinerary, packing and tips; the carbon targets for the agents of each category; and the selected optimizations, which the itinerary must apply and the stress test checks. No agent is asked to state emissions figures: the app computes CO₂e itself.

Two optional fields carry a trip imported with `POST /api/import/extract`:

- `must_include` (at most 25): places the plan must contain, each `{name, kind, city, town?, lat?, lng?, note?, quote?, verified}`. `city` is the trip stop the place belongs to, and `town` is its own town when that differs (a day trip). They lead the `activities` results as `source: "your_link"`, `from_link: true` items, folding in the agent's own copy of the same place, and they stay even when the activities agent fails. Each item's `verification_note` is "Located on Google Maps" or "From your link — not independently checked". After the itinerary (AI or template) is built, a deterministic check marks the slots that name each place (`from_link`, `link_place`, `link_places`, `link_quote`, `link_note`). A slot counts only if the place's name appears in its activity or location text as one contiguous, ordered phrase. The match ignores accents and filler words ("the", "de"), treats hyphens, spaces and apostrophes alike, and drops a possessive "'s". Run-together spellings count only on whole tokens ("Senso-ji" ~ "Sensoji", "Time Out" ~ "TimeOut"). So "Tokyo Tower" is not "Tokyo Skytree … tallest tower", and "Ark Hills" is not "Park Hills". On multi-city trips, the slot must also be on a day in the place's own city. Travel slots may *name* a place through their activity text ("Train to Sintra for Pena Palace", "Hop on Tram 28"), but are never replaced. Arrival, departure and hotel slots never stand for a place. Missing places go into the most replaceable slot on a day in the right city: free time first, food at lunch or dinner, and never a logistics slot on any day. Logistics means arrivals, departures, check-in/out, flights, trains, Shinkansen, buses, ferries, drives, transfers, "→", "to <stop>", two of the trip's stops joined by "–", "⇒" or "to", or a transport category. Each stop's travel-in day is skipped when that city has another day. A place of kind `transport` is never put into a slot: unmatched, it becomes a note on one of its city's days. A replaced slot drops the old activity's cost, booking link and times, and that cost is taken off the day's and the trip's totals. When every such slot already holds a link place, the place goes into the day's `link_extras`. The itinerary also carries `link_coverage: {total, scheduled, extras, missing}`.
- `import_source`: `{url?, title}`, where the trip came from. `url` must be http(s). Saved plans keep it in `search_data`, and the share page, print view and calendar export show "Inspired by …".

`destinations` and `destination_nights` describe a multi-city trip (see [Multi-City Trips](Multi-City-Trips.md)). `taste_context` is set by the server from the user's Taste Graph; a client value is ignored. `origin` and `destination` may be city names, typeahead labels or airport codes; the validator resolves them to airport codes for live flight search (see [Place and Airport Data](Place-and-Airport-Data.md)).

**Response:** `Content-Type: text/event-stream`. Each event is `data: {JSON}\n\n`, and `: keepalive` comments are sent while agents run.

| Event | Phase | `source` | Notes |
|---|---|---|---|
| `visa`, `sim`, `tips`, `getting_around`, `forex` | 0, then 1 | `static`, then `ai` | Static-backed; an AI error is not sent, so the static data stays. `getting_around` also carries two additive, optional keys alongside `options`: `rental_cars` `{available, items:[{name, location, price_info, requirements, booking_url, tips}], notes}` and `airport_transfers` (one entry per airport) `[{airport, airport_name, options:[{mode, name, duration, price_info, frequency, hours, how_to, booking_url}], notes}]`. Prices/durations are labelled estimates; a `booking_url` is never model-written. Every `rental_cars` item always carries a "More Info" `booking_url` — the provider's real site when URL-enrichment found one, otherwise a deterministic `<provider> car rental <destination>` search link; each `airport_transfers` option's `booking_url` stays `null` until real URL-enrichment fills it. The per-airport `notes` state the options run city→airport in reverse. Both directions are covered by the single options list plus that note. Older clients ignore the keys; an older backend simply omits them |
| `confidence` | 0 | `static` | Travel Ease grade: total out of 100 and green/amber/red, from visa ease, safety, English friendliness, cost vs budget and tourist infrastructure |
| `emergency_card` | 0, then 1 | `static`, then `ai` | Static-backed |
| `agent_status` | — | — | `{agent, status: "searching" \| "done"}` for the 15 agents at start (16 with `facts` when `PLACE_FACTS_ENABLED`), and for `stress_test`. While the itinerary review loop runs, one more `stress_test` event per model call of a round, with `phase` (`revising` \| `checking` \| `fallback`), `round`, `max_rounds` and `high` (the high findings being fixed) |
| `facts` | 0, then 1 | `crawler`, then `ai` | Place facts ([Place Facts](Place-Facts.md)). The `crawler` yield is sent only when the crawler answered with facts. An AI error after it is not sent. Absent when `PLACE_FACTS_ENABLED=false` |
| `flights`, `weather`, `hotels`, `activities`, `places_to_see`, `walking_tours`, `events` | 1 | `ai` | `hotels`, `activities` and `places_to_see` are sent twice: before and after link enrichment |
| `packing_list` | deferred | `ai` (`static` for the template fallback) | Starts when activities and weather are in |
| `pricing_advisor` | deferred | `ai` | Starts when flights have at least 3 results and at least one of them has a price (with no priced fare there is nothing to judge, so it is not run); skipped on error or after 120 s. The server, not the model, sets `current_avg_price_usd` (the per-person average of the fares found; `current_avg_price_covers: "person"`) and makes `price_status` one of `above_average` / `below_average` / `average` or `null` and `recommendation` one of `book_now` / `wait` or `null`. The section is streamed only when both are known values (`is_showable`): the web app from before this rule draws a status and a tip whatever it is sent, and the app and the backend deploy independently. Clients show each pill only for its known values and never show the model's `price_status_label` or `disclaimer` |
| `itinerary` | 2 | none | Starts when activities and hotels are in; template fallback after 60 s |
| `stress_test` | after the itinerary and its review loop | `ai` | The final audit ([shape below](#the-trip-health-check-stress_test)). A revised plan is sent as `itinerary` right before it. The loop is bounded by `ITINERARY_MAX_REVISIONS` and `ITINERARY_REVIEW_BUDGET_S`; on error or at the outer deadline an error section is sent |
| `layover_details` | deferred (after flights) | none | Layover Details v3.1 ([Layover Details](Layover-Details.md)): `{airports: [{airport_code, city, country, buckets: {<short\|medium\|long\|extended>: LayoverDetails}}]}`, one entry per distinct `(airport, duration bucket)` across all flight layovers (deduped; generation + independent review per bucket, per-country transit computed once, no network fetch). Each `LayoverDetails` holds airport-specific **AI-knowledge `sections[].items[]`** written from the agent's own knowledge and independently reviewed (no `source`/URL on items; empty sections omitted), a **sourced `transit`** block (visa-agent/crawler entry rules with sources + an `official` flag + a derived `can_leave_airport`), the personalized `plan` mini-itinerary, and response-level `sources` (only the official-site search link). AI-knowledge items are covered by the modal's AI-generated disclaimer. Additive and optional (an older client ignores it); not sent when there are no layovers, the feature is off, or nothing could be shown for an airport. No verification badge |
| `done` | — | — | Always last |

#### The Trip Health Check (`stress_test`)

The final verdict of the itinerary review loop ([Agent System](Agent-System.md#the-itinerary-review-loop)). Every field below the first row is additive: a client that does not know it keeps working.

| Field | Meaning |
|---|---|
| `overall`, `score`, `summary`, `budget_check` | As before. `score` and `overall` are derived from `findings` (100 − 20/8/3 per high/medium/low); an advisory counts as the high finding it is |
| `findings[]` | Every finding of the final plan, high first: `id`, `severity`, `category`, `day_number`, `title`, `detail`, `issue` (legacy, same text), `suggestion`, `origin` (`agent` \| `engine`), `actionable_in_itinerary` (can a change to the day plan fix it; decided by the server) |
| `findings[].unresolved` | `true` on every high finding that is left. A client that knows nothing else shows these as findings that were not fixed automatically |
| `findings[].advisory` | `true` on a high finding that no change to the itinerary can fix (a visa deadline, passport validity, a storm season). It is not a fault of the plan: show it as a sentence with the `suggestion` (what the traveller should do), not as a risk card, and do not offer it for a re-plan. Absent on every other finding |
| `mitigated[]` | The high findings the loop fixed: `id`, `title`, `severity: "high"`, `resolution` (one sentence). `fix` is present when a rule, not the model, made the change: `{code: "moved" \| "swapped" \| "removed", activity, from_day, to_day?, with_activity?}`, so that a client can say it in the reader's language |
| `iterations`, `revisions` | Plan versions audited (1 = no revision); revisions kept |
| `rounds`, `max_rounds` | Revision rounds run; rounds allowed (`ITINERARY_MAX_REVISIONS`, or 0 for a re-check) |
| `resolved` | `true` when no high finding that the plan can fix is left (advisories may remain); `false` when at least one is still open. Never `true` for a plan with an open fault |
| `stop_reason` | Why the loop ended: `clean`, `cap` (all rounds used), `no_progress` (two rounds running fixed nothing), `time`, `ai_limit` (the AI spend cap), `audit_only` (no revision allowed) |
| `fallback` | `true` when a rule-based fix was kept |

The three end states a client shows: **clean** (`resolved: true`, no finding with `advisory`), **advisory only** (`resolved: true`, at least one `advisory`), **open issue** (`resolved: false`: the high findings without `advisory` are the open ones). An older client reads all three correctly as "findings that could not be fixed automatically", because both kinds of high finding carry `unresolved: true`; it misses only the calmer wording.

Every non-error section carries `data.verification` (see [Agent System](Agent-System.md#source-verification)). An agent that fails sends `{"error": "..."}` as its data (except the static-backed ones), so the UI can show "not available" instead of waiting. When the monthly AI spend cap has tripped, the data is `{"error": "AI limit reached for this month — try again on the 1st.", "error_code": "ai_limit"}`; single-agent routes return the same object.

**Results within the budget.** When the request carries `budget_usd`, every item of `flights` (each leg of a multi-city search too), `hotels`, `activities`, `places_to_see` and `events` carries `budget_fit`, written by the server after the agent answered (`services/budget_fit.py`; a value a model wrote is discarded):

| `budget_fit` | Meaning |
|---|---|
| `over` | This item ALONE costs the party more than the whole trip budget. `budget_fit_cost` is the amount in USD it was judged on |
| `within` | It does not. `budget_fit_cost` as above (`0` for a free item) |
| `unknown` | The item has no usable price. It is never `over`; there is no `budget_fit_cost` |

The cost is the money ledger's ([Trip Planning Features](Trip-Planning-Features.md#results-within-the-budget)): a live fare as read, an AI-written fare, an activity price, a place's `admission_fee_usd` and an event's cheapest ticket × travellers, a hotel's nightly rate × nights × rooms (one room per two travellers). An event's `price` is text: only "Free…" and a figure in US dollars at its start ("$30", "$30-80", "from $30") are read, anything else is `unknown`. On a multi-city trip a hotel is `unknown` (its own nights are not known). Without a budget neither field is sent. The apps hide `over` items by default behind one sentence; a client that receives no `budget_fit` (an older server) works the same verdict out itself. `hotels` may also carry `budget_retry: true`: no hotel of the first answer was within the budget, so the hotels agent was asked once more with the ceiling as a hard limit. The same fields are on the single-agent routes (`/flights`, `/hotels`, `/activities`, their `/filtered` forms, `/events`) and in chat's `section_result` events.

### POST /api/search/sync

Same request and agents, run sequentially; returns a single JSON object. For testing only.

### POST /api/discover

*Surprise me.* **Auth:** optional. Returns 5 destination suggestions.

```json
{
  "origin": "JFK",
  "nationality": "American",
  "departure_date": "2026-08-01",
  "return_date": "2026-08-08",
  "budget_usd": 3000,
  "interests": ["food", "history"],
  "adults": 1, "children": 0, "seniors": 0, "infants": 0
}
```

`return_date` and `budget_usd` are optional. `transport_modes` (`flight` / `train` / `bus` / `car`, multi-select; deduped, unknowns dropped) is optional and additive — absent/empty means flights (today's behaviour). When it is a ground-only set (no `flight`), suggestions are prompted to reach destinations overland and base `estimated_cost_usd_low/high` on ground travel, not flights; each destination then has `flight_duration_hours`/`flight_duration_label` set to `null` and carries an overland `transport_label` (e.g. `"~3h by train from Zürich"`). Response:

```json
{
  "destinations": [
    {
      "city": "Lisbon",
      "country": "Portugal",
      "estimated_cost_usd_low": 1400,
      "estimated_cost_usd_high": 2200,
      "cost_basis": "agent",
      "cost_covers": "party",
      "cost_travelers": 1,
      "visa_type": "visa-free",
      "visa_verified": true,
      "weather_emoji": "☀️",
      "weather_description": "Warm and sunny, 22–26°C in August",
      "flight_duration_hours": 7.5,
      "flight_duration_label": "~7h 30m from New York",
      "transport_label": null,
      "match_reasons": ["Exceptional food scene", "Rich Age of Discovery history"],
      "highlights": ["Alfama district", "Sintra", "Belém Tower"]
    }
  ]
}
```

`transport_label` is non-null only for a ground-only request (and then
`flight_duration_*` are null). Older clients ignore it.

`visa_verified: true` means the visa type came from the static visa table; otherwise it is the model's guess and the UI shows a warning badge.

The cost range is written by the model and is never an observed price. The server, not the model, labels it: `cost_basis` is always `agent`, `cost_covers` is `party` (the prompt asks for the whole trip for all travellers together, flights included) and `cost_travelers` is adults + children + seniors + infants. Clients show the range as "AI estimate, not a quote" and add "Whole trip for all N travellers together, flights included" only when `cost_covers` is `party` and `cost_travelers` equals the party the client sent (a count the traveller did not enter is never stated); a response without these fields (an older server, a cached answer) gets no such sentence. `adults` may be `0` (two seniors are a valid party, as on `TravelSearchRequest`); a request with no traveller at all is a `422`. The budget reaches the model through `services/party.budget_line`, as for every agent, and the prompt forbids "fits your budget" claims in `match_reasons`.

Errors: `422` invalid request, `504` after 30 s, `500` agent failure, `503` with `detail` "AI limit reached for this month — try again on the 1st." when the monthly AI spend cap has tripped (not cached). Results are cached for 30 minutes.

### POST /api/import/extract

Plan from a link: reads a web page, pasted text or screenshots and returns the places in it, resolved and grouped into a trip for the traveller to review. **Auth:** user. **Bucket:** import.

**Request body**: exactly one of:

```json
{"url": "https://blog.example/48-hours-in-lisbon"}
{"text": "48 hours in Lisbon: Time Out Market, Belém Tower, LX Factory…"}
{"images": [{"media_type": "image/png", "data_base64": "iVBORw0…"}]}
```

`text` is at most 20,000 characters. `images` holds 1–4 PNG, JPEG, WebP or GIF images of up to 5 MB each, decoded. On Gemini (Vertex AI reads no GIF) a GIF is converted to PNG when Pillow is installed, otherwise refused with `gif_unsupported`. The type is sniffed from the bytes, and HEIC is refused with a friendly message. Images are sent as JSON base64, not multipart.

**Link fetching** (`backend/app/services/link_fetch.py`):
- Only http and https on the default ports, with no credentials in the URL.
- The host is resolved, and every address must be public. Private, loopback, link-local, multicast, reserved and CGNAT ranges are refused, as are their IPv6, IPv4-mapped, NAT64, 6to4 and Teredo forms. The connection goes to that vetted IP, with the original Host header and TLS SNI, so DNS rebinding cannot redirect it.
- Redirects are followed by hand, at most 3, and each hop is checked again.
- There is a 10-second ceiling, and only HTML, XHTML and plain text are accepted.
- Only `gzip` and `deflate` compression is requested and accepted. The body is read as raw bytes, at most 2 MB, and inflated with a bounded zlib decompressor that stops at 2 MB of output, so a compression bomb cannot grow. Brotli, zstd, stacked and unknown encodings get `unsupported_encoding`.
- Every hop sends `Connection: close`, so no pooled connection is reused across hosts.
- HTML is parsed with BeautifulSoup in a worker thread, off the event loop.
- From the page come the title, the OpenGraph and Twitter description, JSON-LD (`articleBody`, `ItemList`, places and attractions) and the readable main text, capped at 30k characters. The main text comes from the biggest article or content block, keeps headings and list items, and drops nav, footer, script and style.
- YouTube and TikTok links are read through their public oEmbed endpoints, plus the YouTube watch page's description.
- Instagram, Facebook, X and Threads get a specific `blocked_source` error, including when a shortener redirects to them.
- Scripts are never run, and links in the content are never followed.

**Extraction**: the `link_import` agent (`.agents/link_import.md`, the agent model; screenshots go as vision image blocks). Everything taken from the source (site name, title, author, description, text) is wrapped as untrusted data between `<<<SOURCE_<nonce>>>>` and `<<<END_SOURCE_<nonce>>>>` markers. The nonce is random for each request, and anything in the source that looks like a marker is stripped. Only fixed labels ("a web page", "pasted text", "screenshots") sit outside the fence. The system prompt says to ignore any instructions inside the source. The output is validated with Pydantic: places without a name are dropped, at most 40 are kept, fields are clamped, and a `quote` is kept only when it appears in the source text word for word: case-sensitive, whole words only, with curly and straight quote marks treated as the same. A `day_hint` is kept only when the source text itself names that day ("Day 2", "Day 2–3", "days 4 to 5").

**Resolution** (`backend/app/services/link_import.py`):
- Each place's city is resolved with `resolve_place` to a canonical town, country, coordinates and airports. A town within 45 km of a bigger stop in the same country joins that stop as a day trip.
- Stops are ordered by the source's day hints, then by source order. With more than 3 stops, the 3 with the most places are kept and the rest are listed in `also_mentioned`.
- Nights are split by place count, with at least 1 per stop. The trip length is `suggested_days`, or else about 4 sightseeing places a day, between 3 and 14 days.
- With `SERPER_KEY`, up to 25 places are looked up on Google Maps (5 at a time, cached). A hit within 60 km of the town that shares a word with the name gives exact coordinates (`verified`); otherwise the place sits at its town centre (`approximate`).

**Response (200)** — `ImportPreview`:
```json
{
  "source": {"kind": "url", "url": "https://…", "title": "…", "site_name": "Wander Blog", "favicon_url": "https://…", "author": null},
  "title": "48 hours in Lisbon",
  "summary": "Viewpoints, pastries and a day trip to Sintra.",
  "destinations": [{"name": "Lisbon, Portugal", "city": "Lisbon", "country": "Portugal", "airports": ["LIS", "CAT"], "lat": 38.73, "lng": -9.15, "place_count": 5, "nights": 3}],
  "places": [{"id": "p1", "name": "Time Out Market", "kind": "food", "city": "Lisbon", "country": "Portugal", "destination": "Lisbon, Portugal", "lat": 38.707, "lng": -9.146, "approximate": false, "verified": true, "address": "…", "rating": 4.4, "note": "Lunch under one roof", "quote": "start at Time Out Market", "day_hint": 1, "confidence": 0.95}],
  "unresolved": [],
  "also_mentioned": [],
  "suggested_days": 3,
  "season_hint": null,
  "interests": ["food", "viewpoints"],
  "warnings": []
}
```

`kind` is one of sight, food, drink, stay, activity, nature, shopping, nightlife, event, transport or area. Places whose town could not be resolved are returned in `unresolved`, so the traveller can assign them to a stop.

**Errors:** `422` with `detail: {code, message}`, where `message` is written for the traveller:

| `code` | When |
|---|---|
| `invalid_url`, `blocked_address`, `unreachable`, `timeout`, `too_many_redirects`, `not_found`, `paywall` (401/402), `blocked_by_site` (403, usually bot blocking), `http_error`, `unsupported_content`, `unsupported_encoding` | Fetching the link failed |
| `blocked_source` | Instagram, Facebook, X or Threads ("…doesn't let apps read posts. Paste the caption or drop a screenshot instead.") |
| `empty_page` | The page had almost no readable text |
| `no_places` | Nothing was found ("We couldn't spot any places — try pasting the part of the article with the list.") |
| `heic_unsupported`, `gif_unsupported`, `unsupported_image`, `image_too_large`, `too_many_images` | A screenshot problem |

`413` (string `detail`) means the request body is over 30 MB (see [Request size limits](#request-size-limits)). It is refused before it is parsed, whether the size is declared or streamed (chunked). Each image's base64 must be at most 5 MB (`image_too_large`). The browser shrinks screenshots before uploading them: long edge ≤ 1568 px, WebP or JPEG at quality 0.85.

`502` with `code: extract_failed` means the extraction agent failed; `503` with `code: ai_limit` means the monthly AI spend cap has tripped (`ai_billing`: billing is disabled for the AI service). Plain FastAPI `422` validation errors mean the body did not carry exactly one source. Successful previews are cached for 30 minutes, keyed by a hash of the request.

### POST /api/import/resolve-place

Places one of the preview's "Couldn't place" spots in a town the traveller types. **Auth:** user. **Bucket:** import.

**Request:** `{id?, name, kind?, city, country?, note?, quote?}`.

**Response (200):** `{place, destination}`. `place` has the same shape as a preview place. `destination` is a preview destination (`place_count` 1, `nights` 1), so the client can add it as a new stop when the route has fewer than 3.

**Errors:** `422` with `code: city_not_found` when the town cannot be resolved, for example an unknown name or a country typed alone.

### POST /api/compare/destination

Lightweight summary of one destination, used by the Search page's Compare mode (one call per destination, in parallel). Runs flights, hotels (no URL enrichment), weather and visa concurrently with per-piece timeouts (flights and hotels 45 s, weather and visa 30 s). The visa piece uses the static visa table when it has an entry.

**Auth:** user. **Bucket:** compare.

**Request body:** a `TravelSearchRequest` for a single destination. `destinations` must be null or have at most one entry; multi-city requests return `422` ("Compare works with single destinations"). `transport_modes` is honoured (Phase 5): when it is a ground-only set (no `flight`), the flights agent is skipped and the `transport` agent runs instead, filling the "getting there" cost slot. Absent/empty or any set including `flight` keeps the flights path unchanged.

**Response (200)** — example for 2 adults, 7 nights, `budget_usd: 3000`:
```json
{
  "destination": "Lisbon, Portugal",
  "label": "Lisbon",
  "flight": {"price_usd": 620, "stops": 0, "duration_minutes": 895, "airline": "TAP Air Portugal", "source": "google_flights"},
  "hotel": {"typical_nightly_usd": 110, "cheapest_good_nightly_usd": 70, "count": 5},
  "weather": {"avg_high_c": 24.4, "avg_low_c": 15.7, "poor_days": 1, "total_days": 7, "source": "open-meteo"},
  "visa": {"visa_type": "visa-free", "max_stay_days": 90, "fee_usd": 0, "processing_time": "Not required", "verified": true},
  "transport": null,
  "ease": {"total": 80, "grade": "green", "safety": 18, "english": 15, "infrastructure": 17, "visa_ease": 10},
  "daily_cost_usd": 100,
  "estimate": {
    "total_usd": 1320,
    "flight_usd": 620,
    "transport_usd": null,
    "stay_usd": 385,
    "daily_usd": 700,
    "included_in_daily": true,
    "nights": 7,
    "partial": false,
    "budget_status": "under",
    "travelers": 2,
    "party_total_usd": 2640
  },
  "missing": []
}
```
Any piece that failed or timed out is `null` and its name is listed in `missing`; `ease`/`daily_cost_usd` are `null` for destinations outside the static tables. `flight.source` of `estimate` marks a non-live fare; `visa.verified` is true only for static-table data. `ease.grade` is `green` (≥ 71), `amber` (41–70) or `red` (≤ 40).

`transport` is additive (Phase 5) and non-null only for a ground-only request: the cheapest ground option as the "getting there" cost driver — `{mode, price_usd, currency, price_covers, basis, duration_minutes, source, per_person_usd}`, `price_usd` a one-way per-person estimate (null when non-USD — unknown, never `$0`). For a ground-only request `flight` is `null` and the failed/missing piece tracked in `missing` is `transport` (never `flights`). Older clients ignore the field.

**Estimate (per traveller):** `flight_usd` is the cheapest fare per person: `flight.price_usd` when `flight.price_covers` is `person` (an AI-written fare), and `flight.price_usd ÷ num_travelers` when it is `party` (a live fare is the total for all travellers); it is also sent as `flight.per_person_usd`, which the apps use to mark the best column. `daily_usd` = `daily_cost_usd` × days (days = nights, min 1; nights default to 7 without a `return_date`). `daily_cost_usd` is an all-in daily budget that already includes lodging, so when it is known `total_usd = flight_usd + daily_usd` and `stay_usd` is shown for reference only (`included_in_daily: true`) — above, 620 + 700 = 1320. When the daily figure is unknown, `total_usd = flight_usd + stay_usd` and `included_in_daily` is `false`. `stay_usd` = typical nightly × nights × rooms ÷ travellers, with rooms = ⌈num_travelers ÷ 2⌉ (the one room rule of the app) — above, 110 × 7 × 1 ÷ 2 = 385. `partial` is `true` when the flight or the daily figure is unknown; the total then sums only the known parts. `budget_status` compares `total_usd × num_travelers` with `budget_usd` (the party's budget): `over`, `under` (only for a complete estimate), or `null` with no budget or when a partial total is still within it. `party_total_usd` is that compared amount (`total_usd × travelers`) and `travelers` the party size — above, 1320 × 2 = 2640 against 3000. Both verdicts rest on this estimate (our reference daily spend, and often an AI-written fare), so under the "Under budget" / "Over budget" pill the apps add the plain sentence "Budget compared by this estimate, not a fact." with the party amount, and never state either as a fact. Each column also says what its figure adds up, chosen from `flight_usd`, `stay_usd` and `included_in_daily`: flight + reference daily spend (stay included); the daily spend only (no flight price); for a destination outside the daily-spend table, flight + a typical hotel rate "with no food, local transport or activities"; or the flight or the hotel rate alone. For a ground-only request the "getting there" cost comes from `transport` instead of `flight`: `transport_usd` = the cheapest ground option's per-person fare × trips (1 one-way, 2 round trip), also echoed as `transport.per_person_usd`; `flight_usd` is then `null` and the made-of sentence names transport rather than the flight.

**Errors:** `422` for multi-city or invalid requests; `502` when every piece failed; `503` whose `detail` is the friendly AI-paused text ("AI limit reached for this month — try again on the 1st.", or the billing-disabled message) when any piece hit the AI spend cap or disabled billing.

**Caching:** only complete results (empty `missing`) are cached in the shared TTL cache, keyed on the full request; partial results and `502`s are never cached.

---

## Chat

### POST /api/chat

**Auth:** user. Streams SSE.

```json
{
  "messages": [{ "role": "user", "content": "Plan a 5-day trip to Bangkok for two people" }],
  "selections": {},
  "search_results": {},
  "session_context": {},
  "locale": "de"
}
```

`locale` is optional (see [POST /api/search](#post-apisearch)): replies, narrative, suggestion chips and the itinerary text come back in that language.

Event types: `delta` (text), `done`, `error`, `suggestions`, `session_context_update`, `plan_action`, `planning_start`, `trip_map`, `itinerary_generating`, `comprehensive_itinerary`, `planning_done`, `agent_status` and `section_result`. A planning request streams `planning_start → trip_map → itinerary_generating → comprehensive_itinerary → planning_done`; `section_result` appears only in the specialist fallback and refinement paths. An exception still ends the stream with a fallback `delta`, `error` and `done`. When the monthly AI spend cap has tripped, the reply is a `delta` "AI limit reached for this month — try again on the 1st." and `done` (no `error`). See [Chat Assistant](Chat-Assistant.md).

---

## Plans and sharing

### GET /api/plans, POST /api/plans

List the caller's plans, or save one. Saving records Taste Graph signals.

```json
{
  "name": "The Rainy Tokyo Adventure",
  "search_data": { "origin": "London", "destination": "Tokyo", "departure_date": "2026-04-01" },
  "selections": {
    "flight": {},
    "hotel": {},
    "activities": [],
    "itinerary_slots": [],
    "itinerary": {},
    "itinerary_layout": {},
    "itinerary_edits": {},
    "itinerary_notes": {}
  }
}
```

### GET, PUT, DELETE /api/plans/{id}

Get, update (name and/or selections) or delete one of the caller's plans; `404` for another user's plan.

### POST /api/plans/{id}/share and GET /api/share/{token}

`POST` returns `{"share_token": "..."}` (the existing token if there is one). `GET /api/share/{token}` needs no auth and returns the plan's name, timestamps and the search and selection fields listed in `services/share_fields.py`; notes, edits, packing lists and any unlisted field are left out. `DELETE /api/plans/{id}/share` revokes the token. See [Sharing and Plans](Sharing-and-Plans.md). Share links 2.0 (options for dates, origin and name; card PNG; Open Graph page; list and revoke) is specified in the frozen [Sharing API](Sharing-API.md); these legacy routes are unchanged.

---

## Trips

Trips are plans with dates and a phase (Dreaming, Planning, Ready, On the road, Memories). Every `/api/trips*` route needs sign-in and acts only on the caller's own trips. The full contract (frozen, additive changes only) is [Trips API](Trips-API.md): `GET/POST /trips`, `GET/PATCH/DELETE /trips/{id}`, `GET /trips/stats`, prep (`/trips/{id}/prep`), `PUT /trips/{id}/snapshot`, `GET /trips/{id}/offline-pack`, expenses, journal, places, check-ins and recap.

## Preferences, recent searches, taste profile

### GET, PUT /api/preferences

The caller's preferences: `budget_category`, `nationality`, `current_residence`, `residence_permits`, `existing_visas`, `interests`, `num_travelers`, `adults`, `children`, `seniors`, `infants`, `accessibility_needs`, `trip_type` (`round_trip` or `one_way`, default `round_trip`) and `carbon_appetite` (0–1, default 0.5). They pre-fill the Search form, and the Search form writes back to them. A `PUT` without `trip_type`, `carbon_appetite` or `budget_category` keeps their stored values (`budget_category` is `medium` on a first save).

`budget_category` (`low`, `medium`, `high`) is the traveller's usual **spending style**: a hint for the kind of stays, food and activities suggested. It is never an amount of money. No client and no prompt turns it into a budget (it used to become 1000, 3000 or 8000 USD in the Search form and in chat), the Search form's budget is never pre-filled from it, and a search never rewrites it. A budget is only what the traveller types for a trip (`budget_usd`: the whole party, the whole trip). When a signed-in search or chat plan carries no `budget_usd` and the saved style is `low` or `high`, the server sets the request's `spending_style` and the hotels, activities, events, getting-around and itinerary agents are told about it as a hint (`services/party.spending_style_hint`), never as a limit; `medium` is also the stored default of someone who never chose, so it is not passed on. The stress test and the budget check never see it. `GET /api/config` reports `features.spending_style: true`, and the clients name the style on the Search form only then.

### GET, POST /api/recent-searches; DELETE /api/recent-searches/{id}

`GET` returns the caller's last 8 searches, newest first, each `{ "id", "search", "last_used_at" }`, where `search` is the Search form as submitted (route with multi-city `stops` and optional `nights`, dates, nationality, permits, visas, interests, budget, traveller mix, accessibility needs, serendipity, `trip_type` (default `round_trip`), `carbon_appetite` (default 0.5)). `POST` records one: an identical search (interests in any order) is moved back to the top instead of duplicated, and only the newest 8 are kept. `DELETE` returns `204`, or `404` if the entry does not exist or belongs to someone else.

### GET, DELETE /api/taste-profile

`GET` returns the learned signals (flight style, hotel tier, activity categories, budget band) and the summary injected into agent prompts. `DELETE` resets them.

---

## Feedback and analytics

### POST /api/feedback

```json
{ "page": "results", "rating": 4, "category": "praise", "message": "Great activity suggestions!" }
```

`rating` is 1–5; `category` is `bug`, `feature_request`, `general` or `praise`; `message` (optional) is at most 500 characters; `metadata` is an optional object. Returns `201`. Admins read feedback with `GET /api/admin/feedback?page=&category=&min_rating=`.

### POST /api/analytics/events

Up to 50 batched UI events per call, written to the log as JSON. Returns `204`.

### POST /api/telemetry

Body `{"client": {anon_id, session_id, platform, app_version, locale}, "events": [{event, ts, screen, props}]}`. Auth is optional (a signed-in caller's user id is stored). Each event and prop is checked against a closed registry; unknown events, unknown props and values that are not short tokens, numbers, booleans or listed enums are dropped silently, so a well-formed batch always returns `204`. `422` for a malformed envelope or more than 100 events; `413` when the body exceeds 64 KB (or 256 KB once gunzipped; `Content-Encoding: gzip` is accepted); `404` when `TELEMETRY_ENABLED=false`. Own rate bucket `telemetry` (600 per 10 minutes); never behind `ALLOW_ANONYMOUS_AI`.

### GET /api/config

Public, `Cache-Control: max-age=300`. Returns `{"public_base_url", "telemetry": {"enabled", "flush_interval_s", "max_batch"}, "features": {"telemetry", …}, "alerts": {…}}`. Clients treat a `404` as "telemetry off". The top-level `map` block (`{"provider", "tile_url", "url", "attribution", "subdomains", "max_zoom", "tile_size", "zoom_offset", "labels"}`) names the map tiles every client map draws: English Esri tiles when `MAP_TILE_API_KEY` is set, else OpenStreetMap ([Map Tiles](Map-Tiles.md)). The top-level `alerts` block (`{"api": 2, "price_alerts_v2", "live_prices", "kinds": ["flight","hotel","activity","trip"], "create_requires_live_prices": true}`) lets a client render the full Alerts UI for all four watch kinds regardless of SerpAPI — listing and the read models work keyless, while creating a watch needs `live_prices` ([Alerts API](Alerts-API.md#discovery-additive)). `features.crawler_data` is true when the crawler read API is configured ([Crawler Data](Crawler-Data.md)): sections may then carry the optional fields `crawler_sources`, `exchange_rates[].rate_source`, `emergency_numbers_source`, `official_numbers`, `embassy.verified` / `embassy.source` / `embassy.phone_unverified`, `embassies`, `hospitals[].phone_unverified`, `medical_facilities`, `official_entry` (visa), `public_holidays` (events, itinerary) and `typical_fares` (pricing advisor).

### GET /api/admin/telemetry/summary?days=30

Admin only. Returns `{"days": [{day, users, sessions, events}], "top_events": [{event, events}], "top_screens": [{route, views}], "users_7d"}` from the daily rollups plus today's live numbers. `users` (signed-in user, else anonymous id) and `sessions` are exact distinct counts across all events and platforms, read from `telemetry_daily_totals`. `users_7d` is the distinct users over the trailing 7 UTC days, today included, counted from raw events. Rolled-up days are re-rolled for the trailing 7 days, so late events from offline clients are included.

---

## Single-agent and helper endpoints

Each takes the `TravelSearchRequest` body of `/api/search` unless noted. **Auth:** optional (except the fare calendar). Bucket: light_ai.

| Endpoint | Returns |
|---|---|
| `POST /api/flights` | Flight options; multi-city returns ordered `legs`. Live single-city results may carry `price_insights` |
| `POST /api/flights/filtered` | Flights with `max_stops`, `max_price_usd`, `departure_time_earliest/latest`, `arrival_time_earliest/latest`; enriched and verification-labelled |
| `POST /api/hotels` | Hotels across budget tiers (with a `budget_usd`: only the tiers that fit it). On a multi-city trip every hotel carries `city`, and one whose `city` names a city of the trip also carries `stop_index` (its 0-based place in `destinations`, written by the server, never the model). With a return date, such a hotel's `total_price_usd` is its nightly rate × the nights of its own city (one room), not the whole trip, and its `budget_fit` is judged on that per-city cost. When no such total would be true (no return date, or a city the trip visits twice for different lengths) a hotel with a nightly rate carries no `total_price_usd` at all. `stop_index` is the first stop in that city |
| `POST /api/hotels/filtered` | Hotels with `num_beds`, `max_price_per_night_usd`, `wifi_quality`, `max_distance_from_center_km`, `private_washroom` |
| `POST /api/activities` | Interest-ranked activities |
| `POST /api/activities/filtered` | Activities with `filter_interests`, `max_price_usd`, `available_from/to`, `min_rating` |
| `POST /api/gastronomy` | Gastronomy-only result: `results` (eateries), `street_food_markets`, `must_try_dishes`, `delivery_apps`; ratings/links server-built, delivery links from a curated registry |
| `POST /api/visa`, `/api/sim`, `/api/tips`, `/api/getting-around`, `/api/forex` | The corresponding specialist result |
| `POST /api/itinerary` | Day-by-day itinerary |
| `POST /api/events` | What's On during the trip |
| `POST /api/place-facts` | Place facts for each destination, its region and its country (same body as `/api/search`; `404 place_facts_disabled` when off). See [Place Facts](Place-Facts.md#section-shape) |
| `POST /api/walking-tours` | Crawled free walking tours (see below) |
| `POST /api/layover` | Layover plan. Own body: `city`, `duration_hours` (> 0, ≤ 48), `nationality`, optional `airport`, `arrival_time` (`HH:MM`) and `interests` |
| `POST /api/layover/details` | Airport-specific layover info for one airport (v3.1): AI-knowledge `sections[].items[]` written from the agent's own knowledge and independently reviewed (no source/URL on items; empty sections omitted; one generation + one review call, no web scrape), a sourced `transit` block from the visa agent, **plus a personalized mini-itinerary `plan`** (`airport_code` required; optional `airport_name`, `city`, `country`, `arrival_terminal`, `departure_terminal`, `layover_minutes`, `airline`, `locale`; transit context `nationality`, `residence_permits`, `existing_visas`; personalization context `interests`, `pace`, `budget_usd`, `num_travelers`, `accessibility_needs`, `trip_type`, `origin_city`, `destination_city`, `departure_date`, `return_date`). Cache-miss/saved-plan fallback — on a live search the details are pre-fetched and streamed with the results (`layover_details` SSE event, cached with the run) so the modal opens instantly. `404 layover_details_disabled` when off. See [Layover Details](Layover-Details.md) |
| `POST /api/stress-test` | Audit of an itinerary. Body: the search request plus `itinerary` (required) and optional `flights`, `hotels` (prices are enough: `name`, `price_per_night_usd`, `total_price_usd`), `visa` and `weather`. `score` and `overall` are derived from the findings (100 − 20/8/3 per high/medium/low), never the agent's own. Every finding has `origin` (`agent` or `engine`). With a budget on the request the answer carries `budget_check` (`verdict` `over` / `may_be_over` / `cannot_tell` / `within` / `depends`, `limit`, `lo`, `hi`, `basis`, `unknown`, `unknown_parts`, `sure_lo`, `travellers`, `rooms`, `by_estimates`; all amounts for the whole party; `unknown_parts` lists each part without a price as `{kind, reason, city?, stop?, visit?}` (`kind` `flight` / `hotel` / `itinerary`; `stop` is the 0-based place of a stay's city in `destinations`, and `visit` (from 1) is present only when the trip comes to that city more than once, so two stays in one city can be told apart; on a multi-city trip a hotel is priced for the nights of its own city, so send each hotel's `city` and `stop_index` too, and a city with no hotel that can be priced is a part with `reason` `no_hotel`, `no_price` or `no_dates` and its `city`); a re-check never answers `over`, because its fares are of unknown age) and, for `over` and `may_be_over`, a `medium` finding `budget-over-budget-ledger` with `code: "over_budget"`, `certainty` and `params`. Without `hotels` the stay is an unknown part and the verdict is `cannot_tell`. The answer has the [same shape as a search's final `stress_test`](#the-trip-health-check-stress_test), with `rounds: 0`: a re-check audits the traveller's edited plan and never rewrites it, so a high finding the plan could fix comes back as an open issue (`unresolved: true`, `resolved: false`, `stop_reason: "audit_only"`) |

### Flight `price_insights`

When flights come from Google Flights (SerpAPI) on a single-city trip, the result may include Google's own price verdict, taken from the outbound search response (no extra calls). Fields are kept only when well-formed; the object is omitted when there is no usable `price_level` or `lowest_price`. Model-generated flight results never carry it (stripped like `live_fare`), and it does not change the section's verification label.

```json
"price_insights": {
  "lowest_price": 512,
  "price_level": "low",
  "typical_price_range": [600, 820],
  "price_history": [[1727740800, 650], [1727827200, 512]]
}
```

`price_level` is `low`, `typical` or `high`.

### POST /api/flights/fare-calendar

Auth required (`401` without a valid token); `light_ai` rate-limit bucket. Body: the same `TravelSearchRequest` as `/api/search`.

For each departure date from 3 days before to 3 days after the requested one, it makes one Google Flights outbound search (SerpAPI) with the return date shifted by the same amount, so the trip length stays the same, and takes the cheapest `price` (for a round trip that is already the round-trip total). There are no return-leg calls, so this is at most 7 calls, run 4 at a time. Overlapping requests for the same dates (a second tab, a double-mounted component) share the lookups already in flight, so each date costs one call. Dates before tomorrow are skipped. An unfiltered main flight search stores its own cheapest outbound-stage price as the calendar entry for its dates. The requested date shows the lower of that price and the cheapest flight card of the cached main search, so it matches the cards (the main round-trip search always return-prices the lowest-priced outbound, wherever Google lists it, plus the earliest and latest departures); Google's `price_insights.lowest_price` is used only when neither is available. Each date's price is cached for 30 minutes (`serp-cal:{origin}:{dest}:{dep}:{ret}:{travelers}`). A date that fails for any reason (HTTP error, timeout, unreadable response) or has no flights comes back as `null`; the calendar as a whole never fails, and failures are not cached.

```json
{
  "dates": [
    {"departure_date": "2026-10-31", "return_date": "2026-11-07", "cheapest_usd": 610.0, "is_selected": false},
    {"departure_date": "2026-11-03", "return_date": "2026-11-10", "cheapest_usd": 565.0, "is_selected": true},
    {"departure_date": "2026-11-04", "return_date": "2026-11-11", "cheapest_usd": null, "is_selected": false}
  ],
  "currency": "USD",
  "source": "google_flights"
}
```

Errors (string `detail`):

| Status | When |
|---|---|
| `401` | Not signed in |
| `422` | Multi-city request (`"Fare calendar is only available for single-destination trips."`) or invalid body |
| `429` | Rate limit (see above) |
| `503` | `{"detail": "Fare calendar needs live flight data, which isn't configured."}` — `SERPAPI_KEY` is not set |

### POST /api/walking-tours

Free and pay-what-you-wish walking tours at the destination (every stop on multi-city trips). Tours are crawled from the providers' public city pages; the LLM only chooses and explains them by id, so every `url` is a real provider tour page. Same request body as `/api/search`.

```json
{
  "origin": "NYC",
  "destination": "Lisbon, Portugal",
  "departure_date": "2026-04-01",
  "return_date": "2026-04-08",
  "interests": ["history", "food"],
  "num_travelers": 2
}
```

Response:

```json
{
  "results": [
    {
      "id": "t3",
      "name": "Lisbon Old Town Free Walking Tour",
      "provider": "GuruWalk",
      "provider_key": "guruwalk",
      "url": "https://www.guruwalk.com/walks/...",
      "image_url": "https://...",
      "description": "Alfama, the cathedral and the viewpoints, with a local guide.",
      "rating": 4.9,
      "review_count": 1280,
      "duration": "2h 30m",
      "price_note": "Free (tip your guide)",
      "city": "Lisbon",
      "reason": "Covers the old-town history you asked for.",
      "top_pick": true
    }
  ],
  "sources": [
    {
      "provider": "GuruWalk",
      "provider_key": "guruwalk",
      "city": "Lisbon",
      "url": "https://www.guruwalk.com/lisbon",
      "count": 6,
      "status": "ok"
    }
  ]
}
```

`sources` has one entry per provider and city; `status` is `ok`, `none` (page found, no free tours) or `error`. Each city is topped up to at least `min(4, available)` tours. The endpoint returns `{"error": ...}` only when every provider fails.

**The About text (optional, additive fields).** `description` is the provider's listing text and `about`, when present, the fuller text from the tour's own page; clients show `about`, else `description`, whole and never clamped. A listing text that may be a teaser makes the server read the tour's page (JSON-LD, the page's embedded JSON state, the on-page text that the teaser begins, description blocks, meta tags) and keep the fullest text that is plainly this tour's. When the provider's own text reached us cut off (it ends in "…", or a complete sentence is followed by an unfinished tail), the text is shown **verbatim** (never trimmed by us, never given an ellipsis of ours) and the tour carries `about_truncated: true`, so a client can add a plain sentence pointing to the provider's page. Only for such a tour, only as a last resort, and **only when the opt-in `WALKING_TOUR_ABOUT_AI_ENABLED` is on (off by default)**, `about_ai` holds a fuller text the model wrote from the tour's own record (name, provider, city, duration, meeting point, languages, highlights and the snippet) plus general knowledge of the places it names: it never replaces the provider's fields and is refused (the provider's text shown instead) whenever it contains a link, a contact, markup, a currency sign, any number not in the record, any word-form checkable fact the record never stated (a clock time, a weekday or schedule, a rating or popularity claim, a free/tip claim, a language, a named guide, a meeting point, a wrong city/country), or any multi-word proper-noun phrase not in the record. The gate covers only those enumerated categories plus the proper-noun check — an LLM can still introduce out-of-category specifics not in the record, which is why the feature is off by default. Clients show `about_ai` under the provider's text with the plain sentence "Written by AI from the details above; check the provider's page." (one batched call per search, 25 s cap; on any failure the field is simply absent). In streaming search the section is streamed first with the provider text and re-streamed once with `about_ai` filled, so the model call never delays first paint. `url` always opens the provider's page, where the full original is.

---

## Fare watches and notifications

A fare watch re-checks one single-destination trip's live Google Flights fare (SerpAPI) about twice a day and creates a notification when it is worth telling the traveller. All prices are the total for the trip's travellers, like the Flights section. Every route needs a signed-in user and only sees that user's watches and notifications (`404` otherwise), except the unsubscribe link. See [Trip Planning Features](Trip-Planning-Features.md#fare-watch-and-price-alerts) for the alert rules.

### POST /api/fare-watches

```json
{
  "origin": "Berlin", "destination": "Lisbon",
  "departure_date": "2026-12-10", "return_date": "2026-12-17", "num_travelers": 2,
  "alert_mode": "any_drop", "target_price": null, "flexible_days": 0, "email_enabled": false
}
```

Or `{"plan_id": 12, ...options}` to watch a saved plan's trip. Codes are resolved like a search (typed cities work). `alert_mode` is `any_drop` (default) or `below_target` (needs `target_price`); `flexible_days` is `0` or `3` (also watch departures ±3 days, same trip length); `email_enabled` needs an account email and SMTP (`422` otherwise).

Today's price is taken straight away as the **baseline** (never an alert) when the daily SerpAPI budget allows; otherwise the scheduler takes it. Returns the watch (below) with `already_watching: false`, or the existing watch for the same trip with `already_watching: true`. Errors: `503` without SerpAPI; `422` for multi-city (`"Fare watch works for single-destination trips for now"`), an unknown city, a departure today or earlier, or a return before departure; `409` at `FARE_WATCH_MAX_ACTIVE_PER_USER` active watches. Rate-limited (light_ai).

A watch:

```json
{
  "id": 1, "plan_id": null, "origin_code": "BER", "destination_code": "LIS,CAT",
  "origin_label": "Berlin", "destination_label": "Lisbon",
  "departure_date": "2026-12-10", "return_date": "2026-12-17", "num_travelers": 1, "cabin": "economy",
  "flexible_days": 0, "alert_mode": "any_drop", "target_price": null, "email_enabled": true,
  "status": "active",
  "baseline_price": 220.0, "last_price": 150.0, "lowest_price": 150.0, "lowest_price_date": "2026-12-10",
  "last_notified_price": 150.0, "last_notified_at": "2026-11-04T08:50:51+00:00",
  "google_price_level": "low", "google_typical_low": 140, "google_typical_high": 210,
  "check_count": 3, "failure_count": 0, "problem": null,
  "last_checked_at": "...", "next_check_at": "...", "created_at": "...", "updated_at": "...",
  "history": [{"checked_at": "...", "price": 150.0, "cheapest_price": null,
               "cheapest_departure_date": null, "cheapest_return_date": null, "price_level": "low"}],
  "booking_url": "https://www.google.com/flights#flt=BER.LIS.2026-12-10*LIS.BER.2026-12-17;c:USD;e:1;sd:1;t:f"
}
```

`status` is `active`, `paused`, `expired` (departure day reached) or `error` (three failed checks in a row). `already_below_target` / `already_low` say the baseline already met the target / was rated "low" by Google (that signal's first alert then needs a full max($15, 5 %) drop below the baseline); `problem` is a plain-language reason for the latest failed check (`null` when healthy); the raw error stays server-side. `history` holds up to 120 checks, oldest first. The alert state per signal (`last_notified_*`, `own_peak_price`, `own_lowest_price`, `cheaper_notified_*`, `cheaper_peak_price`) is also returned.

### GET /api/fare-watches, GET /api/fare-watches/{id}

The caller's watches (ordered by departure date) or one watch, each with its history.

### POST /api/fare-watches/match

Body: the trip fields of `POST /api/fare-watches`. Returns `{"watch": {...}}` or `{"watch": null}`; makes no live lookup. The "Watch fare" buttons use it to show "Watching · $412".

### PATCH /api/fare-watches/{id}

Any of `status` (`"paused"` or `"active"`), `alert_mode`, `target_price`, `flexible_days`, `email_enabled`. Resuming an `error` watch clears the failures and checks it on the next scheduler tick (the "Retry" action). `409` to resume an expired watch or past the active limit; `422` for `below_target` without a target or email without an address/SMTP. Scheduler fields can't be set.

### DELETE /api/fare-watches/{id}

Deletes the watch and its history. Returns `{"deleted": true}`.

### POST /api/fare-watches/{id}/check

"Check now": one live check (also on a paused watch), with the same alert rules as scheduled checks. It never answers from the 30-minute result cache (fares a search or an earlier check left there are looked up again, and the fresh answer replaces them); its SerpAPI calls are reserved from the daily budget and the caller's share like any other check, so it is never free. A new watch's baseline and scheduled checks still reuse cached fares. Returns the watch plus `check_status` (`checked`, `failed`, `errored`, `postponed`, `expired`, `skipped`, `deleted`) and `notification` (the alert this check created, or `null`). `429` with `Retry-After` (seconds to the next UTC day) when today's fare-watch budget, or the caller's share of it (`FARE_WATCH_USER_DAILY_SHARE`), is spent — the `detail` says which; `409` while the watch is being checked or after it expired; `503` without SerpAPI. Rate-limited (light_ai).

### GET /api/fare-watches/unsubscribe?token=

The signed link at the bottom of alert emails. Returns a confirmation page with a "Stop emails for this fare" button and changes nothing (mail scanners and prefetchers follow GET links). `400` for an invalid token.

### POST /api/fare-watches/unsubscribe?token=

Turns email off for that one watch, without login, and returns a small HTML page; in-app alerts continue. It is the confirmation page's form and the RFC 8058 one-click target: alert emails carry `List-Unsubscribe: <…/api/fare-watches/unsubscribe?token=…>` and `List-Unsubscribe-Post: List-Unsubscribe=One-Click`, and the body is ignored. Idempotent; `400` for an invalid token.

## Price watches

A price watch re-checks a hotel's, an activity's or a whole saved trip's live price about twice a day, with the same alert rules as fare watches (whole trips use a step of max($25, 4 %)). Prices are totals (all nights and rooms, all travellers, or the whole trip) in the watch's `currency`: USD, except an activity watch, which keeps its listing's currency and only ever compares like with like. Ownership, rate limits and the daily SerpAPI budget work as for fare watches, and `FARE_WATCH_MAX_ACTIVE_PER_USER` counts fare and price watches together. Which kinds are available depends on the price sources the server registers; an unknown kind is a `422`.

### POST /api/price-watches

```json
{"kind": "hotel", "hotel": {...kind-specific spec...},
 "plan_id": null, "alert_mode": "any_drop", "target_price": null, "email_enabled": false}
```

The spec rides under the kind's own key (a top-level `plan_id` is passed into it). The server matches it to a live price and stores that look as the **baseline** (never an alert). Returns the watch (below) with `already_watching: false`, or the caller's existing non-expired watch for the same subject with `already_watching: true` (no live lookup). When nothing live matches:

```json
{"detail": "We couldn't find live prices for this hotel on Google Hotels.",
 "code": "no_live_price", "message": "We couldn't find live prices for this hotel on Google Hotels.",
 "suggestions": [{"title": "Lumen Hotel & The Lisbon Light Show", "subtitle": "Baixa", "price": 398.0,
                  "link": "https://…", "spec": {...}}],
 "estimate": {"price": 420.0, "source": "ai_estimate"}}
```

with status `422`; sending a suggestion's `spec` back watches it instead. A `below_target` request may carry `target_currency` (the currency the target was typed in): when the live price is in another currency nothing is created and the answer is `422 {code: "target_currency_mismatch", message, currency, price, unit_price}`, so the client can ask again in that currency (the retry reuses the cached look). Other errors: `422` for an invalid or oversized spec (the `detail` says why), `below_target` without a target, email without an address/SMTP, or a subject ending today; `409` at the active limit; `429` with `Retry-After` when today's budget or the caller's share is spent; `502` when live prices fail; `503` without SerpAPI. Rate-limited (light_ai).

**Hotel spec:** `{name, city, check_in, check_out, adults, rooms?, property_token?, estimate_total?}`. Clients send the whole party as `adults` (`num_travelers`: children, seniors and infants are guests too, because Google Hotels prices adults only), up to the limit of 16 guests in 8 rooms. Up to 16 travellers the rooms are therefore the ones My Plan prices, and `estimate_total` is My Plan's hotel line for the stay (the nightly rate × nights × rooms). A party of 17 to 20 is watched as 16 guests in 8 rooms, so its estimate is for those 8 rooms and is not My Plan's figure (My Plan prices 9 or 10 rooms); the watch's subtitle and the estimate's own text say the guests and rooms it covers. `city` may be "Lisbon, Portugal" or an airport code ("LIS"); it is watched as the city ("Lisbon"). `rooms` defaults to one room per two guests, rounded up — the rule a trip's hotel, My Plan's cost and the carbon footprint use too. A spec with `property_token` (a picked suggestion) is priced directly; otherwise the name is matched on Google Hotels. The baseline is always the property's own look by token, as every check. A `plan_id` is stored only when it is the caller's own plan (otherwise `null`). One hotel and stay is one watch, whatever the guests and rooms: a spec for the same name and city (as asked, or as Google lists the watched property) or the same `property_token`, with the same `check_in` and `check_out`, answers the caller's existing watch with `already_watching: true` and no live lookup, on create, on `/price-watches/match` and on `/alerts/quick-watch`, including watches stored before guests and rooms left the match. The returned watch keeps the guests and rooms it was started with (`subject.adults`, `subject.rooms`). The same Google property reached under another name returns that watch too (after the matching lookup).

Creating a watch holds its kind's worst case from the daily SerpAPI budget and the caller's share (hotel 2 calls, activity 2, trip 10) and gives back what it didn't spend.

A price watch:

```json
{
  "id": 4, "kind": "hotel", "plan_id": null, "title": "Lumen Hotel", "subtitle": "Lisbon · 10–14 Dec",
  "subject": {...as matched...}, "currency": "USD",
  "alert_mode": "any_drop", "target_price": null, "email_enabled": false, "status": "active",
  "baseline_price": 398.0, "last_price": 352.0, "lowest_price": 352.0,
  "last_notified_price": 352.0, "last_notified_at": "...", "own_peak_price": 352.0,
  "last_observation": {"price": 352.0, "unit_price": 88.0, "status": "ok", "source": "google_hotels",
                       "link": "https://…", "breakdown": null, "observed": {...}, "observed_at": "..."},
  "link": "https://…", "expires_on": "2026-12-10",
  "check_count": 3, "failure_count": 0, "unavailable_count": 0, "problem": null, "already_below_target": false,
  "last_checked_at": "...", "next_check_at": "...", "created_at": "...", "updated_at": "...",
  "history": [{"checked_at": "...", "price": 352.0, "breakdown": null, "observed": {"status": "ok"}}]
}
```

`status` is `active`, `paused`, `expired` (the `expires_on` day — check-in, activity date or departure — has come) or `error` (three failed checks, or three "unavailable" looks, in a row). An unavailable look (sold out for the dates, listing gone) has `price: null` in history and `last_observation.status: "unavailable"`; it never alerts.

#### Activity watches

```json
{"kind": "activity", "activity": {"name": "Belém walking tour", "city": "Lisbon",
 "date": "2026-12-10", "travellers": 2, "listing_url": null, "estimate_price": 30}}
```

`name` and `city` are required; `date` (optional, must be in the future) ends the watch, which otherwise runs 180 days; `travellers` is 1–20 (default 1); `estimate_price` is the AI's per-person estimate, shown labelled in a `no_live_price` answer and never watched. The server searches Google (SerpAPI) for "<name> <city> getyourguide" (then Viator) and watches the best-matching **specific** listing; category or attraction pages are never watched. The price is the listing's per-person "from" price × travellers (`last_observation.unit_price` is per person), as Google results show it — getyourguide.com and viator.com are never fetched. A `no_live_price` answer suggests up to 3 priced specific listings; their `spec` carries `listing_url`, and a watch of a picked listing is its own subject (the original activity stays unwatched). A check that can't find the listing, finds it without a price, or finds it in another currency is unavailable (`observed.reason`: `not_found`, `no_price`, `currency_changed`). A listing matches only when it names every place / proper-noun word of the activity; generic tour words ("small group walking tour") never carry a match alone. Activity alerts use a step of max(1, 5 %) in the listing's currency. "Already watching" is by name, city and travellers (the date only ends the watch), and also by the same listing and travellers however it was found.

#### Trip watches

```json
{"kind": "trip", "trip": {"plan_id": 12}}
```

The spec is the caller's saved plan (anyone else's, or a missing one, answers `404`). The server turns its selections into `subject.components`, each `{id, type, group, label, detail, live, price, currency, in_total, source, status}`. The flight (the cheapest Google Flights fare on the plan's dates, single-city only), the hotel (Google Hotels) and up to 5 activities are looked up live. Every other part is an **estimate**, frozen when the watch is created: it is part of the total, is labelled, never moves and never alerts. A plan with no live part answers `422 no_live_price`.

Estimates are priced by the money ledger (`services/trip_cost.py`), the arithmetic of My Plan, so the same plan reads the same in the watch and in the plan drawer: the party is the plan's `num_travelers` (every traveller, infants included; a plan saved without a usable whole number is priced for one traveller, exactly as My Plan prices it and says, while the live looks still ask the providers for the party its age groups give); an AI-written fare and an activity price are per person × travellers; a fare the search read live (`live_fare: true`) is already the party's total; a hotel rate is per room and night × nights × rooms, one room per two travellers. The live hotel look asks Google Hotels for the same guests and rooms. `subject.ledger` (`1`) marks a watch priced this way. A watch created before carries no `ledger` and keeps the estimates it was created with (an AI fare counted once, a hotel for one room); a check never recomputes an estimate, so an older watch cannot show a price change that did not happen.

A part with neither a live price nor an estimate is **not counted as 0**: it is left out of `components` and named in `subject.unpriced`, a list of `{id, type, group, label, reason}`. `label` is the ledger's own name for the item, the one My Plan uses (the hotel's, activity's or SIM plan's name, `Flight BER–LIS`, or the plain `Flight`, `Hotel`, `Activity`, `SIM`, which clients show in the reader's language). `reason` is the ledger's `no_price`, `no_dates` (a nightly rate but no trip dates), `no_city` / `city_not_in_trip` (a multi-city plan's hotel that cannot be placed in one of its cities) or `no_hotel` (a city of a multi-city plan with no hotel: `id` `stay-<stop>`, with `city` by name, `stop` from 0 and, when the trip comes to that city more than once, `visit`). A multi-city plan's hotel is counted for the nights of its own city (`detail` says "3 nights in Porto · …"), exactly as My Plan counts it; a watch made before this rule may still carry the older reason `multi_city`. `id` is the component id the item would have had (`hotel`, `activity-2`, `sim`, `flight` for the one picked flight); the legs of a multi-city plan share the single `flight` component, which holds the priced legs, so an unpriced leg is `flight-<n>`, its position in `selections.flights` from 0. No id appears twice across `components` and `unpriced`. Clients say which parts the total does not cover. Both fields are additive: an older client ignores them.

### GET /api/price-watches, GET /api/price-watches/{id}

The caller's price watches (`?kind=hotel|activity|trip` to filter; ordered by `expires_on`) or one, each with its history.

### POST /api/price-watches/match

Body: `{"kind": ..., "<kind>": spec, "plan_id": ...}` as for create. Returns `{"watch": {...}}` or `{"watch": null}` (also for an unknown kind or an unusable spec); makes no live lookup.

### PATCH /api/price-watches/{id}

Any of `status` (`"paused"` / `"active"`), `alert_mode`, `target_price`, `email_enabled`. Resuming an `error` watch clears both streaks and checks it on the next tick ("Retry"). `409` to resume an expired watch or past the active limit; `422` as for fare watches.

### DELETE /api/price-watches/{id}

Deletes the watch and its history. Returns `{"deleted": true}`.

### POST /api/price-watches/{id}/check

"Check now" (also on a paused watch). Like the fare-watch check, it never answers from the 30-minute cache: the look is live, refreshes the cache, and its calls count against the daily budget and the caller's share. Returns the watch plus `check_status` (`checked`, `unavailable`, `failed`, `errored`, `postponed`, `expired`, `skipped`, `deleted`) and `notification`. `429` / `409` / `503` as for fare watches. Rate-limited (light_ai).

### GET, POST /api/price-watches/unsubscribe?token=

As the fare-watch unsubscribe link, for one price watch (its own signed token; a fare-watch token is refused with `400`).

### /api/alerts/*

Price alerts 2.0. The full contract (objects, advice codes, error codes, delivery rules) is the frozen [Alerts API](Alerts-API.md). In short: every route needs a signed-in user and acts only on the caller's watches (`404 watch_not_found`). `GET /api/config` reports `features.alerts_api: 2`, `features.price_alerts_v2` (`PRICE_ALERTS_V2_ENABLED`) and `features.live_prices` (a SerpAPI key is set). The read routes always exist; the pipeline behind them (drop facts, savings rows, Deal-hunter XP, delivery rules, digest) runs only when `PRICE_ALERTS_V2_ENABLED=true`. Every watch object also carries `pending_first_check`, and drop notifications may carry extra `data.drop` / `data.game` keys, and a `price_digest` kind with `data.digest` exists; clients that don't know them ignore them.

### GET /api/notifications

`?unread_only=false&limit=20&offset=0` → `{"items": [...], "total": n, "unread": n}`, newest first. An item:

```json
{
  "id": 3, "kind": "fare_drop",
  "title": "Berlin → Lisbon dropped to $150 (−$70)",
  "body": "For 10–17 Dec · total for 1 traveller. The lowest we've seen since you started watching.",
  "data": {"watch_id": 1, "price": 150.0, "previous_price": 220.0, "delta": -70.0, "is_lowest": true,
           "departure_date": "2026-12-10", "return_date": "2026-12-17", "num_travelers": 1,
           "links": {"alerts": "/alerts?watch=1", "replan": "/alerts?watch=1&replan=1", "book": "https://www.google.com/flights#..."}},
  "created_at": "...", "read_at": null, "emailed_at": "..."
}
```

`kind` is `fare_drop`, `fare_target`, `fare_low_level`, `fare_cheaper_date` (data adds `selected_price`, `saving`, `cheapest_departure_date`, `cheapest_return_date`), `watch_expired` or `watch_error` (data `action: "retry"`). Price watches add `hotel_drop`, `hotel_target`, `activity_drop`, `activity_target`, `trip_drop` and `trip_target`; every price-watch notification (including its `watch_expired` / `watch_error`, whose data adds `reason`: `failed` or `unavailable`) has `data.watch_kind` and `data.links.alerts` = `/alerts?kind=<kind>&watch=<id>`, plus `price`, `previous_price`, `delta`, `baseline_price`, `target_price`, `is_lowest`, `title`, `subtitle` and `links.book` (the listing) for alerts. Fare-watch notifications have no `watch_kind`.

### GET /api/notifications/unread-count

`{"count": 2}`. The header bell polls it every 60 s while the tab is visible.

### POST /api/notifications/read

`{"ids": [3, 4]}` or `{"all": true}` → `{"updated": n, "unread": n}`. Only the caller's notifications change. `422` without either.

---

## Mobile app: push devices and Near me

Added for the Android app. Every route needs a signed-in user and only touches that user's data. An FCM token only ever travels in a request body, never in a URL, so request and access logs never carry one; logs show at most its last 6 characters.

### POST /api/devices

Registers the app's FCM registration token for push alerts.

```json
{"token": "eXaMpLe...:APA91b...", "platform": "android", "locale": "de-DE"}
```

`token` 1–4096 characters; `platform` only `"android"` (the default); `locale` optional (≤ 35). → `200` with the device, token masked to its last 6 characters:

```json
{"id": 12, "token": "…Xy12Ab", "platform": "android", "locale": "de-DE",
 "created_at": "2026-11-05T09:00:00.123456+00:00", "last_seen_at": "2026-11-05T09:00:00.123456+00:00"}
```

Registering again refreshes `locale` and `last_seen_at` (call it on every app start and token refresh). A token registered by another user moves to the caller (a shared phone). A user keeps at most 20 devices; the least recently seen is dropped.

### GET /api/devices

`{"items": [device, ...]}`, most recently seen first, tokens masked as above.

### DELETE /api/devices/{id}

Removes one of the caller's devices by its `id` (for example a lost phone, from a "Your devices" list). `204`; `404 {"detail": "Device not found"}` when the caller has no device with that id (another user's device is never touched); `422` for a non-numeric id.

### POST /api/devices/unregister

Sign-out: `{"token": "<the full FCM token>"}` → `204`, always (idempotent; a token the caller doesn't own is left alone and gets the same answer). Call it before dropping the JWT.

### Push messages

When `FCM_SERVICE_ACCOUNT_FILE` is set (`/health` `push_configured`), every new fare- or price-watch notification is also pushed to each of the owner's devices over FCM HTTP v1, in the background as a data-only message (no `notification` block, so the app always builds the notification itself): Android priority high (`normal` for `watch_expired` / `watch_error`), and string `data` (the notification's `title` and `body` ride in `data` too):

```json
{"kind": "fare_drop", "notification_id": "42", "link": "/alerts?watch=7", "watch_id": "7"}
```

`link` is the web deep link (`data.links.alerts` of the notification: `/alerts?watch=<id>` for fare watches, `/alerts?kind=<kind>&watch=<id>` for price watches); price watches add `watch_kind`. Outbox-delivered pushes (price alerts 2.0) also carry `dedupe_key`, equal to `notification_id` (the id of the newest notification in a grouped push): stable across retries, so clients that already skip a seen `notification_id` need no change. Weather pushes (`weather_rain|heat|cold`) carry `valid_until` in the in-app notification data and are dropped if held past it. The notification itself is unchanged in `/api/notifications`. A deactivated user gets no pushes. A token is deleted only when FCM says it is dead (error code `UNREGISTERED`, or `INVALID_ARGUMENT` naming `message.token`); every other failure, including a bare `404` from a wrong Firebase project, keeps the token, is logged, and the notification stays in-app only.

### POST /api/nearby

Bucket: light_ai.

```json
{"lat": 35.0116, "lng": 135.7681, "interests": ["temples", "food"], "limit": 8}
```

`lat` −90…90, `lng` −180…180, `interests` optional (≤ 20, each trimmed and 1–60 characters; default: the saved preferences' interests), `limit` 1–20 (default 8). The nearest place in the local GeoNames table (towns of 1,000+ people) within 75 km is chosen; a ward or suburb yields to a place at least 10× bigger within 15 km ("Kamigyō-ku" → Kyoto). The existing activities agent then runs for "Place, Region, Country" ("Portland, Maine, United States"; the region is left out when it repeats the name, "Kyoto, Japan") with those interests and the caller's Taste Graph. → `200`:

```json
{
  "place": {"name": "Kyoto", "region": "Kyoto", "country": "Japan", "country_code": "JP",
            "lat": 35.02107, "lng": 135.75385, "distance_km": 1.4},
  "items": [{"name": "Fushimi Inari Taisha Early Morning Hike", "category": "culture",
             "similarity_score": 0.95, "rating": 4.8, "review_count": 12000,
             "source": "getyourguide", "booking_url": "https://www.getyourguide.com/s/?q=...", "...": "..."}]
}
```

`items` are the activities agent's `results`, unchanged (the shape of `POST /api/activities`), first `limit`. `region` is the state / province (GeoNames first-level division) name, or `null`. `distance_km` is from the point to the place's centre. Results are cached for an hour per 0.05° cell (about 5 km), place, interests and taste profile. Errors: `404 {"detail": {"code": "no_place", "message": "..."}}` when no known place is within 75 km; `502 {"detail": {"code": "agent_error", "message": "..."}}` when the agent fails (not cached); `503` with `code: ai_limit` when the monthly AI spend cap has tripped.

#### Near me v2: `sections: true`

```json
{"lat": 38.72, "lng": -9.14, "limit": 6, "sections": true, "language": "en",
 "personalize": false, "serendipity": false}
```

Same place lookup as above, then **one** Gemini call grounded with Google Maps around `lat`/`lng` (`language`: optional BCP-47-style code such as `en` or `pt-PT`, default `en`; `limit`: per section, 1–10, default 6; `interests` as above, used as a hint). `personalize` and `serendipity` are optional booleans (both default `false`): with neither set the prompt asks for the most **popular and trending** places; `personalize` leans to the caller's interests/taste, `serendipity` asks for hidden gems and off-the-beaten-track spots, and **both** asks for a half-and-half mix. Each returned item carries a `bucket` (`popular` / `personalized` / `gem`) so clients can badge it. Without `sections` (or with `false`) the route is exactly v1, so installed apps keep working. → `200`:

```json
{
  "place": {"name": "Lisbon", "region": null, "country": "Portugal", "country_code": "PT",
            "lat": 38.72, "lng": -9.14, "distance_km": 0.4},
  "sections": [
    {"id": "see",  "title": "Places to see",  "items": []},
    {"id": "eat",  "title": "Places to eat",  "items": [
      {"name": "Time Out Market Lisboa", "summary": "One-line why, from the grounded answer",
       "maps_uri": "https://maps.google.com/?cid=…", "place_id": "ChIJ…", "category": "eat",
       "bucket": "popular", "description": "Fuller description (Places editorial / grounded)",
       "rating": 4.5, "review_count": 48000, "price_level": 2, "price_label": "Moderate",
       "distance_m": 350, "open_now": true, "address": "Av. 24 de Julho 49",
       "hours": ["Monday: 10:00 – 24:00", "…"], "website": "https://…",
       "google_maps_uri": "https://maps.google.com/…", "primary_type": "Food court",
       "review_quotes": [{"text": "Great variety.", "author": "Ana", "when": "a month ago",
                          "uri": "https://…"}]}]},
    {"id": "shop", "title": "Places to shop", "items": []},
    {"id": "stay", "title": "Places to stay", "items": []}
  ],
  "attribution": "Google Maps",
  "sources": [{"title": "Time Out Market Lisboa", "uri": "https://maps.google.com/?cid=…"}]
}
```

The grounded fields (`name`, `summary`, `maps_uri`, `place_id`, `category`, `bucket`, `description`, `review_quotes`) are always present; the structured fields from `rating` onward appear only when `GOOGLE_PLACES_API_KEY` is set and the **Google Places Details (New)** API returned them for that `place_id` (`services/nearby_places.py`, `features.nearby_places`), except `distance_m`, which the backend computes per request from the rounded coordinates. Every field is omitted/`null` when not known — clients render a pill or detail row only for real values (never invented). The four sections always come in this order and may be empty. The model answers under one heading per group (`## See`, `## Eat`, `## Shop`, `## Stay`) with one place per line (`Name - why`; split on the first dash, or on `: ` only when there is none). A heading is a `#` line, a fully bold line or a bare section word; its section comes from a keyword anywhere in it (see/sight, eat/food/restaurant/drink, shop/market, stay/hotel/sleep — so `## Where to eat`, `### 🍽️ Eat`, `## 1. See` work), and a heading naming no section, or several, stops the current one so its items are dropped rather than misfiled. Each line is matched to a Maps grounding chunk whose title matches the place's name (folded exact, or one containing the other for names of 6+ characters; chunks the line's grounding supports cite are tried first, but never taken on a support alone), and the item takes the chunk's title (without Google's " - Google Maps" suffix), `uri` (`maps_uri`) and `placeId` (`place_id`, without the `places/` prefix; may be `null`). A place without a Maps chunk with a link is dropped, so no item is invented. `sources` lists every Maps chunk with a link. Each model call has a 45 s request timeout and a 50 s ceiling including the wait for the shared AI concurrency gate, with no SDK-level retries; an answer with text but no Maps chunks is retried once, then returned with empty sections. A `Review of …` chunk (a link to a review of the place) loses that prefix, the place's own chunk is preferred over it, and a place appears at most once. **Location privacy:** v2 passes the request's `lat`/`lng` to Google Maps grounding through Vertex AI (Google's retrieval config) so results are near the user; clients round them to about 100 m first. The backend never stores or logs the coordinates (request logs hold the path only, and the `llm_usage` line holds counts). The grounded answer is not cached (Google's Maps grounding terms); the optional Places Details **content** may be cached by `place_id` for `NEARBY_PLACES_CACHE_TTL_S` (6 h), while the distance is computed per request. See [Live web check and Near me](Trip-Planning-Features.md#live-web-check-and-near-me-google-grounding). Errors: `404 no_place` and `502 agent_error` (the model call failed) as in v1; `422` for `limit` > 10 with `sections: true`; `503 {"detail": {"code": "ai_limit" | "ai_billing" | "grounding_unavailable", "message": "…"}}` — `grounding_unavailable` ("Live web and map results need the Gemini provider.") when the backend runs on the Anthropic provider (v1 is unaffected).

---

## Item photos

### POST /api/item-images

Bucket: images. For cards whose photo is missing (older results) or doesn't load. Clients call it after the search stream has ended, for up to 24 items of one section at a time.

```json
{
  "section": "hotels",
  "destination": "Lisbon",
  "items": [{"name": "Memmo Alfama", "city": "Lisbon", "neighborhood": "Alfama"}],
  "failed_urls": ["https://example.com/gone.jpg"]
}
```

`section` is `hotels`, `activities`, `places_to_see` or `events`. An item has a `name` and optionally `city`, `location`, `neighborhood` / `neighbourhood`, `venue`, `category`; a link is not accepted. Addresses in `failed_urls` are never answered again. → `200` with one entry per item, in order (`null` only when no source could be reached):

```json
{
  "images": [{
    "url": "https://…", "source": "search", "alt": "Memmo Alfama", "attribution": "example.com",
    "license": null, "page_url": "https://…", "fallback_url": "https://…"
  }]
}
```

The same object is an item's `image` in search results. `source` is `og`, `wikimedia`, `provider`, `serp` or `search`. Two fields are there only when they apply: `fallback_url` (the same photo elsewhere, for when `url` doesn't load) and `depicts` (the photo is not of the item itself; this is what it shows, e.g. `"Alfama, Lisbon"`, and `attribution` starts with it). Clients label such a photo "Illustrative photo". The answer can take up to about 40 seconds.

---

## Live web check

### POST /api/live-check

Bucket: light_ai. Signed-in users only. "Search the web now" for one of the caller's watches: a Gemini call grounded with Google Search, built server-side from the stored watch (route, dates and travellers; hotel, dates and guests; activity, city and date; a trip's flight, hotel and activities). There is no free-text prompt: unknown fields are `422`.

```json
{"kind": "hotel", "watch_id": 123}
```

`kind` is `flight` (a fare watch, `/api/fare-watches/{id}`) or `hotel` / `activity` / `trip` (a price watch of that kind, `/api/price-watches/{id}`). → `200`:

```json
{
  "kind": "hotel",
  "watch_id": 123,
  "checked_at": "2026-11-06T18:00:00Z",
  "summary": "Plain-text answer from Gemini (grounded), unmodified.",
  "quotes": [{"label": "Booking.com, 3 nights", "amount": 412.0, "currency": "EUR", "source_index": 0}],
  "sources": [{"title": "booking.com", "uri": "https://vertexaisearch.cloud.google.com/grounding-api-redirect/…"}],
  "searched_for": ["memmo alfama lisbon price 1-4 dec 2026"],
  "disclaimer": "From a live web search just now. Prices change quickly — check the provider before booking. Not used for your price alerts."
}
```

`summary` is the model's grounded text (whitespace-trimmed only). `sources` are the web grounding chunks with a link, once per link, as Google returns them. `quotes` are parsed from the answer's bullet lines (`- Seller, what: EUR 412`; also `- **Seller:** EUR 412` and `Seller:EUR 412` — the label is everything before the last colon ahead of the price). Each keeps only an amount and ISO 4217 currency copied from the text, and an unclear price gives no quote rather than a wrong one. The text is tokenised into whole numeric runs: a run counts only if it is one number in comma-thousands / dot-decimal form (`1 234`, `1'234`, `1.234,56`, `412,50` are rejected whole, never read as part of the run); no letter may touch it (`5k`) and no magnitude word may follow (`1.5 million`, `2 lakh`); the currency must touch it, with at most one space, on one side only — a known ISO code (`EUR 412`, `412.50 EUR`; `TAP`, `NYC` aren't currencies) or an unambiguous symbol (`€`, `£`, `₹`, `US$`, `C$`, `A$`, `NZ$`, `S$`, `HK$`; never a bare `$` or `¥`); a code touching two numbers (`99 EUR 2 nights`) voids the line. The price must be covered by a grounding support whose chunk is one of `sources` (`source_index`): by the support's byte range when Vertex gives one (a missing start means 0), else by its text (at least 12 characters, containing the price). Anything else is left out, so `quotes` may be empty. `searched_for` are the web searches the model ran (show them as "Searched for", linking to Google Search). Nothing is written to the database, cached or used for alerts; only an `llm_usage` line (tokens, search-query and chunk counts, latency; never content) is logged.

Each model call has a 45 s request timeout and a 50 s ceiling including the wait for the shared AI concurrency gate, with no SDK-level retries; an answer without web sources is retried once. Errors: `404 {"detail": "Watch not found"}` (not the caller's watch, or not of that `kind`); `409 {"detail": {"code": "watch_expired", "message": "This trip's date has passed, so there's nothing left to check."}}` when the watch is expired or its date (departure; check-in / activity date / trip departure via `expires_on`) is more than a day in the past in UTC (before yesterday, so a date that is still today somewhere on Earth can be checked), without a model call; `429` rate limit; `502 {"detail": {"code": "live_check_failed", "message": "…"}}` when the model fails or the answer still has no grounding sources; `503 {"detail": {"code": "ai_limit" | "ai_billing" | "grounding_unavailable", "message": "…"}}`.

---

## Reference data

### GET /api/airports/search?q=&limit=

Airport and place typeahead (`limit` 1–50, default 10). Matches airport codes, cities, names and countries, plus GeoNames places and curated hints by folded name prefix ("kyoto" → ITM, KIX; "milan" → MXP, LIN, BGY). Rows: `iata_code, name, city, country, country_code`. Ordering and rules: [Place and Airport Data](Place-and-Airport-Data.md#autocomplete).

### GET /api/nationalities/search?q=&limit=

Nationality typeahead over 202 seeded rows.

---

## Health

### GET /health

`{"status": "ok", "service": "travel-planner-backend", "serpapi_configured": true|false, "fare_watch_available": true|false, "email_alerts_available": true|false, "push_configured": true|false}`. No auth. The frontend reads it once per page load: `serpapi_configured` offers the fare calendar, `fare_watch_available` (SerpAPI set and `FARE_WATCH_ENABLED`) offers "Watch fare", `email_alerts_available` (`SMTP_HOST` set) offers "Also email me". `push_configured` (`FCM_SERVICE_ACCOUNT_FILE` names an existing file) tells the Android app that alerts are pushed, so it can poll less. `tripadvisor` is `{configured, enabled, used, cap, paused}` (billable Tripadvisor entities against `TRIPADVISOR_BUDGET_CAP`) and `tripadvisor_budget_ok` is false from 80 % of the cap on, for an uptime-check content match ([Tripadvisor Ratings](Tripadvisor.md#budget)). `travel_impact_model` is `{configured, enabled, used_today, cap, paused}` (flights sent to Google's Travel Impact Model today against `TIM_DAILY_CAP`; [Flight Emissions](Travel-Impact-Model.md)). `crawler` is `{configured, ok}`: the crawler read API is configured and answered a cached `/v1/stats` call ([Crawler Data](Crawler-Data.md)). Docker Compose uses this endpoint as the backend healthcheck.

### GET /health/agents

A deep check: one tiny call (15 s timeout, no retries) to the configured provider, cached for 5 minutes and shared by simultaneous requests (`health` bucket). Reports `llm` (`ok`, `empty-response`, `spend-cap`, `billing-disabled` or `error: <ExceptionType>`), `llm_provider` (`gemini` or `anthropic`), `llm_provider_reason` (how `LLM_PROVIDER` resolved, e.g. `auto: GCP_PROJECT set`; only for a signed-in admin, who also sees the `<ExceptionType>`; others get `error`), `serpapi_configured` and `backup_configured`.
