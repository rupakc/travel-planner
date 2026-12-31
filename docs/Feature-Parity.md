# Feature Parity

Which user-facing features each Voyager client has. The web column comes from this repository; the Android column from the [Android app's README](https://github.com/rupakc/travel-planner-android#features) (status "every feature module is merged and integrated on `main`") as of 2026-11-13 (Phases 1 to 5 merged on `main`, plus the final-audit parity fixes); iOS does not exist yet. Phase numbers are from the [design spec](superpowers/specs/2026-11-10-voyager-reimagined-design.md) (section 11). Update this page in the same change that adds a client feature.

Legend: ✅ shipped · ⏳ Phase N planned · — not offered · ? not stated in the Android README, so not confirmed.

## Account and settings

| Feature | Web | Android | iOS |
|---|---|---|---|
| Sign in with username and password, change password | ✅ | ✅ | ⏳ Phase 7 |
| Create an account, verify email, reset password | ✅ | ✅ password strength meter (same rules as web); a verify link for another account asks before switching, as on the web; the app has no sign-up cookie, so confirming a sign-up always asks for the password (web only in another browser than the one that signed up); both ask for it before a confirmed email is changed or a sign-in method is connected | ⏳ Phase 7 |
| Sessions list and revoke one (`GET/DELETE /auth/sessions`) | ✅ (Account → Security; hidden on an older backend) | ✅ | ⏳ Phase 7 |
| Sessions: signing out ends the session on the server and deletes the person's data on the device; sign out everywhere; refresh tokens on mobile | ✅ all open tabs follow | ✅ | ⏳ Phase 7 |
| Account area: profile, avatar, settings, linked sign-in methods | ✅ | ✅ including linking Google, GitHub and Facebook | ⏳ Phase 7 |
| Export my data and delete my account | ✅ | ✅ | ⏳ Phase 7 |
| Daily AI allowance and verified-email requirement | ✅ | ✅ an `email_unverified` refusal raises a banner with a send-link action | ⏳ Phase 7 |
| XP, badges, levels and streaks (can be hidden) | ✅ | ✅ |
| Hide community (`hide_community`: hides Ideas, profile and social surfaces) | ✅ | ✅ Ideas entry, profile, publish launcher and social notification switch | ⏳ Phase 7 |
| Social sign-in buttons (Apple, Google, Facebook, GitHub) | ✅ buttons always shown; sign-in works once the provider credentials are set, "coming soon" until then | ✅ same four buttons including Apple, "coming soon" note until the provider is configured; system browser + PKCE | ⏳ Phase 7 |
| Admin: users and feedback | ✅ | — (README lists traveller-facing flows only) | ⏳ Phase 7 |
| Admin: Analytics tab (telemetry summary) | ✅ | — | ⏳ Phase 7 |
| Preferences, two-way bound to the search form; Taste Graph | ✅ | ? (Settings and per-feature visibility are device-local per the README) | ⏳ Phase 7 |
| Light and dark theme (see [Theming](Theming.md)) | ✅ | ✅ | ⏳ Phase 7 |
| Languages (see [Internationalization](Internationalization.md)) | ✅ en, es, de, fr, hi, zh, bn | ✅ en, es, de, fr, hi, zh, bn (hi, zh, bn awaiting native-speaker review) | ⏳ Phase 7 |
| Telemetry and consent prompt (see [Telemetry](Telemetry.md)) | ✅ | ✅ every tap, toggle, change and submit reported through shared UI wrappers (tid and route only) and a region-gated consent prompt (EU/EEA/UK/CH by device time zone, reopenable from the sign-in screen's "Privacy choices" link) | ⏳ Phase 7 |
| Feedback widget | ✅ | ? | ⏳ Phase 7 |
| Onboarding | ✅ coach-mark tour; welcome and notifications copy shared with Android | ✅ traveller-type onboarding; same copy as web in all 7 languages, no first-run feature picker (feature toggles stay in Settings → Features, the Settings retake keeps the picker) | ⏳ Phase 7 |

## Search

| Feature | Web | Android | iOS |
|---|---|---|---|
| Known destination search | ✅ | ✅ | ⏳ Phase 7 |
| Destination is the typed **city**, not its airport: the picker surfaces selectable city/town rows (`GET /api/airports/search?include=places`, `kind="city"` with a nearest-airport hint) so an airport-less town (Hoi An) is pickable; the city, verbatim, is what every content section searches (places, hotels, activities, events, gastronomy, shopping, visa, sim, tips, forex, getting-around, place-facts, itinerary) across all three tab panels, while the mapped nearest airport/station is used only in flights & transport (`destination` = city for content, `destination_iata` = code for flights; opt-in param keeps the old SPA unchanged) | ✅ city-selectable picker + city-first search | ✅ city-selectable picker + city-first search | ⏳ to mirror |
| Surprise me (discover) | ✅ uses the signed-in user's Taste Graph | ✅ | ⏳ Phase 7 |
| Compare 2-3 destinations | ✅ | ✅ | ⏳ Phase 7 |
| Plan from a link, text or screenshots | ✅ | ✅ | ⏳ Phase 7 |
| Import a booking (parse a confirmation → flights/stays/transport, then plan a trip around it; `POST /api/import/booking`) | ✅ | ⏳ to mirror | ⏳ Phase 7 |
| Multi-city trips | ✅ | ? | ⏳ Phase 7 |
| Traveller panel and accessibility needs | ✅ | ? | ⏳ Phase 7 |
| Recent searches | ✅ | ? | ⏳ Phase 7 |
| Round trip / One way (`trip_type`; one way searches no return flight, the second date becomes the optional "Trip ends"; reaches every agent) | ✅ Search, Results search panel, Compare, Preferences | ✅ | ⏳ Phase 7 |
| Carbon footprint dial (`carbon_appetite` 0–1, low-carbon / balanced / flexible; shapes flights, stays, getting around, activities and the itinerary) | ✅ Search, Results search panel, Preferences | ✅ | ⏳ Phase 7 |
| Trip pace (`pace` relaxed / balanced / packed; optional, form-local; shapes the itinerary, chat planning and how long a shortlist the activity/places/tours/events agents offer) | ✅ Search form | ✅ Search form | ⏳ Phase 7 |
| Transport modes (`transport_modes` flight / train / bus / car, multi-select; `features.multimodal_transport`; empty = flights-only as today. Phase 2 records the choice and shows a mode icon per result `kind` in the origin/destination dropdown; routing/comparison across modes and feeding ground transport to dependent agents when flights are deselected arrive in later phases) | ✅ Search form (picker + dropdown icons) | ⏳ to mirror | ⏳ Phase 7 |
| Transport modes in Compare & Discover (Phase 5): the picker also appears in the Compare and Surprise-me forms, threading `transport_modes`. **Compare** — a ground-only column skips the flights agent and runs the `transport` agent for the "getting there" cost; `summarize_destination` adds an additive `transport` cost-driver (cheapest ground option, one-way per person × round-trip) that feeds the trip-cost estimate, and `CompareTable` shows a "Cheapest transport / person" row. **Discover** — ground-only suggestions are prompted to reach destinations overland and price ground travel (not flights), nulling `flight_duration_*` and returning an overland `transport_label` (route icon on the card). Purely additive and USD-only by the money ledger; a default (flights) compare/discover is byte-for-byte unchanged | ✅ Compare + Discover forms & cost row | ⏳ to mirror | ⏳ Phase 7 |

## Results

| Feature | Web | Android | iOS |
|---|---|---|---|
| Streamed results, section by section | ✅ | ✅ | ⏳ Phase 7 |
| Verification chip and popover per section | ✅ | ✅ | ⏳ Phase 7 |
| Estimates labelled as such | ✅ | ✅ | ⏳ Phase 7 |
| Individual sections (flights, weather, hotels, activities, places, walking tours, events, visa, SIM, tips, emergency card, getting around, forex, packing list, pricing advice) | ✅ | ? | ⏳ Phase 7 |
| Shopping Avenue (Discover tab): a parallel `shopping` specialist recommending markets/shops (spots) and things to buy (items) aligned to taste; two card kinds with price-note estimates, local-impact pill, Google Maps + learn-more links, Add-to-Plan and a detailed View-details modal; prices/ratings never fabricated (server builds links, nulls AI ratings) | ✅ Results Discover tab | ✅ Discover tab (feature/results) | ⏳ Phase 7 |
| Gastronomy (Discover tab): a parallel `gastronomy` specialist recommending restaurants, local/international chains, street food, food markets, must-try local dishes, exotic foods and (conditionally) Michelin/world-renowned tables, aligned to taste, dietary needs, budget and carbon preference; cards carry cuisine/dietary/calorie-band/carbon-band/price/rating pills, a Must-Try dish list, Add-to-Plan and a detailed View-details modal; a food-delivery-apps sub-block links official download/install pages. Prices/ratings never fabricated (server nulls AI ratings, builds Maps/learn-more/reservation searches); per-item carbon is a labelled qualitative band; delivery-app links come from a curated server registry with a web-search fallback | ✅ Results Discover tab | ✅ Discover tab (feature/results) | ⏳ Phase 7 |
| How to get there (transport section, Discover tab): a parallel `transport` specialist for intercity train/bus/car/mixed routes when ground modes are selected (`transport_modes`), gated on `features.multimodal_transport`. Estimate-first hybrid — clearly labelled AI estimates, with live SerpAPI routes overlaid when a key is configured; a Phase-0 station skeleton shows nearest stations instantly. Cards carry mode icon, summary and a full pill row (duration, Direct/N-transfers, a live-vs-estimate price chip honouring `per` and the real currency, labelled per-leg CO₂e), operators and nearest-station access points; Add-to-Plan (`selections.transport`). Each option also opens a **View details** modal — the same shared `ItemDetailModal` reused by every other section (facts: mode/duration/transfers/price/carbon, operator chips, a per-mode nearest-station line, and Add-to-Plan toggling the identical selection key) — and carries a **source link**: the real `booking_url` labelled "View route", else a clearly-labelled "Find routes online" web search (never presented as an authoritative source). Display-only and byte-identical to before for an absent/empty section. Purely additive and shown only when a ground mode is selected — a default (flights-only) search is byte-for-byte unchanged; no "Verified" chip (estimates). `POST /api/transport` single-agent route. When flights are **deselected** (only ground modes chosen), the costly flights agent is skipped (an empty `flights` result is substituted so the wire contract is unchanged for older SPAs), the new SPA hides the empty flights card in favour of the transport card, and the chosen ground mode's own CO₂e now feeds the **day-by-day itinerary carbon** and the **trip carbon total** (the cheapest option per leg, a party-total estimate, under the itinerary's `transport` bucket / the trip card's `ground` category; `services/carbon_daily.py` + `services/carbon.py`, Phase 4b). Its **price** now feeds the budget ledger too (Phase 4c): a ground-only search's budget line reads the cheapest option's fare instead of a flight "unknown", and a `selections.transport` item counts in the My Plan cost breakdown, the selection count and the trip-trust summary — by the money ledger (per-person vs party, USD-only, estimate vs live), never a fabricated price. `trip_cost.py` + web `tripCost.js`/`planHelpers.js`/`planTrust.js`. The **View details** modal was later made comprehensive: a **step-by-step Route** built from each option's `segments[]` (one line per hop — mode · from → to · operator · duration, blanks dropped, self-suppressing when absent) and a **"Good to know"** caveats section from the leg `notes`; and every card **and** the modal carry a **Google Maps directions link** ("Open in Maps") — a deterministic `maps/dir/?api=1` deep link (car → driving, else transit; origin/destination = leg endpoints falling back to the first/last segment; intermediate segment stops as waypoints), omitted whenever an endpoint is unknown so no card ever shows a broken link. Still display-only, never-invent-data, and `segments` read tolerantly so a malformed value never drops an option. `web googleMapsDirectionsUrl` ↔ Android `LiveLinks.googleMapsDirectionsUrl` | ✅ Results Discover tab (+ Route steps, Good to know, Open in Maps) | ✅ (Route steps, Good to know, Open in Maps) | ⏳ Phase 7 |
| SIM v2: portable WiFi / pocket routers + Starlink availability, with informational location tags (`as_of` on Starlink) | ✅ | ⏳ | ⏳ Phase 7 |
| Travel Insurance (Logistics &amp; Wallet tab): a parallel `insurance` specialist recommending destination-specific travel-insurance plans ranked best-match-first to the itinerary, destination and taste; cards carry provider, plan-type pill, price estimate, deductible, coverage highlights, family/senior-cover badges, rating + review count (only when present), Add-to-Plan, cited Sources + Contact rows and a detailed View-details modal (coverage breakdown, inclusions/exclusions, booking/info links). Prices/ratings never fabricated; http-only links; the card is hidden entirely when the backend sends no `insurance` event | ✅ Results Logistics &amp; Wallet tab | ✅ Results Logistics &amp; Wallet tab | ⏳ Phase 7 |
| Day-by-day itinerary, drag and drop, stress-test Re-check | ✅ | ? | ⏳ Phase 7 |
| Best-value package (total for the whole party) | ✅ | ✅ | ⏳ Phase 7 |
| Budget planner (the budget and every share are for the whole party) | ✅ | ✅ | ⏳ Phase 7 |
| Fare calendar and price insights | ✅ | ? | ⏳ Phase 7 |
| Trip Remix | ✅ | ? | ⏳ Phase 7 |
| Trip map | ✅ | ? | ⏳ Phase 7 |
| Flight Book links open the real route + dates search (Google Flights / airline / OTA deep links, one-way aware) | ✅ | ✅ | ⏳ Phase 7 |
| Honest labels: Verified needs two different websites (AI checks and our own tables never count) or the authority's own dated record; saved trips are re-judged by the same rule; no confidence number — replaces batch-4 #2 ([Verification Badges](Verification-Badges.md)) | ✅ | ✅ | ⏳ Phase 7 |
| Section-header verification chip is positive-only: shown for `verified` or `official`, hidden for partial, unverified, conflict and pending (web #301) — supersedes batch-5 #3 | ✅ | ✅ | ⏳ Phase 7 |
| Positive-only per-item trust chip on result cards (flights, hotels, activities, places, events): shown **only** for a genuine positive signal (`verified`, flight `live_fare`, or `link_verified`), suppressed for partial/unverified/conflict/pending; full verifier breakdown in the item detail modal — revises batch-4 #2's "section-header only" rule for positive signals ([Verification Badges](Verification-Badges.md)) | ✅ | ✅ | ⏳ Phase 7 |
| Official source tier: visa, emergency numbers and forex backed by an official publisher render an "Official · as of &lt;date&gt;" badge instead of a generic "Verified" (additive `authority`/`as_of` on section verification; sections only, never items; forex only for central-bank rates) | ✅ | ✅ | ⏳ Phase 7 |
| Trip-level trust summary in the My Plan drawer and print/export view (client-side `computePlanTrust`, e.g. "9 of 12 selected items independently confirmed · 2 prices are estimates · visa & emergency info from official sources"; no backend change) | ✅ | ✅ | ⏳ Phase 7 |
| A photo on every hotel, activity, place and event card: the item's own page, licensed Wikimedia, or a web image search whose results the AI model checks (right item, no watermark); otherwise a photo of the area labelled "Illustrative photo". Stock-library pictures are never shown, a photo that doesn't load is replaced (`fallback_url`, `POST /api/item-images`), and there is no generated art or placeholder; the detail modal is image-free. **Gated by `features.item_images` (default off on the free production VM, which has no budget-viable image source within SLA): when off the backend attaches no photo and clients show no hero — identical on every client.** Web reads the flag to skip asking `/item-images` when off (no shimmer); Android still renders no hero either way (its on-demand-ask gate is a Phase-7 follow-up) | ✅ | ✅ | ⏳ Phase 7 |
| Every What's On event — and every "Plan around these" disruption — links a source: the model's ticket `url` (Tickets), else a verifier-found `source_url` (More info), else a labelled "Find online" web search built from the event name + city (constitution: every line-item links a source; backend attaches `source_url` only from a passing `web_search` check, and clients feature-detect it so it also works against the previous backend) | ✅ card, disruption row and detail modal | ✅ card, disruption row and detail sheet | ⏳ Phase 7 |
| Itinerary **Swap** / **Why here?** pills answer about the existing itinerary (full plan/profile/taste context) via `intent: "itinerary_qa"`, never a re-plan — batch-5 #4 | ✅ | ✅ | ⏳ Phase 7 |
| Add the whole itinerary, or any single day, to My Plan (deduped by slot, with Undo), like the best-value package — batch-4 #3 | ✅ | ✅ per-day + add-all (re-add idempotent, no Undo snackbar) | ⏳ Phase 7 |
| Every Re-plan (Carbon planner, Budget planner, Trip Optimization) carries all staged Itinerary-Studio edits into one request — batch-4 #4 | ✅ | ✅ | ⏳ Phase 7 |
| Open collapsible sections end with a footer (Back to top + Collapse) across all tab panels — batch-4 #5 | ✅ | ✅ Compact + Workspace layouts | ⏳ Phase 7 |
| City names shown in place of airport codes in the results header and plan name (`GET /api/airports/resolve`) — batch-4 #6 | ✅ | ✅ batch resolve with per-code fallback | ⏳ Phase 7 |
| Catchy, code-free auto plan name (`POST /api/plan-name`, LLM with a city-based local fallback; a user-typed name wins) — batch-4 #7 | ✅ | ✅ | ⏳ Phase 7 |
| Full About text for walking tours (provider page) and richer What's On details | ✅ | ✅ | ⏳ Phase 7 |
| Full-width daily weather rows | ✅ | ✅ | ⏳ Phase 7 |
| Carbon planner (per-category sliders + total, Re-plan with carbon targets) | ✅ | ✅ | ⏳ Phase 7 |
| Estimated daily carbon on each itinerary day card | ✅ | ✅ | ⏳ Phase 7 |
| Trip Optimization: high-risk findings mitigated automatically (iterative stress test), medium/low multi-select + Re-plan | ✅ | ✅ | ⏳ Phase 7 |
| Map tiles with English labels and a Google-Maps-like look (`/api/config` `map`, OSM fallback) | ✅ trip, chat, recap, import maps | ✅ Itinerary Studio map | ⏳ Phase 7 |
| Workspace v2 (4-tab results: Discover / Itinerary Studio / Logistics & Wallet / Deals & Budget) — tabs, Itinerary Studio split-screen timeline+map, "Book this trip" deep-links, traffic-light wallet summary + progressive disclosure, On-Trip "Right Now" card | ✅ **default on** (`features.workspace_v2`; `WORKSPACE_V2_ENABLED=false` forces classic Results) | ⏳ to mirror | ⏳ Phase 7 |
| Workspace co-pilot drawer (docked, context-aware chat over the live results; reuses `/api/chat` + `chatWorker`, passes current results+selections as context; quick-action prompts; "open in full chat" hand-off) | ✅ (Workspace v2 only) | ⏳ to mirror | ⏳ Phase 7 |

## My Plan and sharing

| Feature | Web | Android | iOS |
|---|---|---|---|
| Select items into My Plan, save and load plans | ✅ | ✅ | ⏳ Phase 7 |
| Share link | ✅ | ✅ | ⏳ Phase 7 |
| Group collaboration: invite users to co-edit a saved plan (`/api/plans/{id}/collaborators`, editor or viewer role, ≤10); the invited person accepts or declines (`/api/plan-invites`) | ✅ invite/list/leave in the plan modal; invitations on Trips and in the My Plan drawer | ✅ invite/list/leave on the plan, the owner chooses the role; invitations on Trips | ⏳ Phase 7 |
| Live collaborative editing: conflict-safe section merge + optimistic `version`, live sync and presence over SSE (`/api/plans/{id}/events`, `/presence`), per-section attribution, group voting (`/api/plans/{id}/votes`), and invite/change notifications (`features.collab_live` / `collab_voting`) | ✅ live presence bar, rebase-on-conflict save, "updated by" banner, vote pills in the plan editor | ⏳ API ready | ⏳ Phase 7 |
| Public share viewer | ✅ | ✅ deep link, plus paste-a-link; recap, savings, quiz and status kinds | ✅ universal link plus paste-a-link; plan, recap, savings and unknown-kind views |
| Share links 2.0: choose what is revealed (dates, origin, name), share card (link and story sizes), list and revoke links | ✅ | ✅ share sheet with the card PNG, My shares with revoke ([Sharing API](Sharing-API.md)) | ✅ share sheet with reveal options and the card PNG, My shares with revoke |
| Share a trip recap or savings card as a link | ✅ | ✅ | ✅ savings and plan entries; ⏳ recap entry not yet (no Recap screen on iOS) |
| Link previews (Open Graph page and card.png for crawlers) | ✅ server-side, all clients | ✅ same links | ✅ same links |
| Export to calendar (.ics) and print/PDF | ✅ | ✅ | ⏳ Phase 7 |
| Cost breakdown (party totals; items without a price are listed, never $0; "by estimates") | ✅ | ✅ | ⏳ Phase 7 |
| Fare label says what the price covers ("total for 2 travellers" for a live fare, else "per person") | ✅ | ✅ | ⏳ Phase 7 |
| Carbon target verdict after a re-plan (met / missed / smallest change) | ✅ | ✅ | ⏳ Phase 7 |
| Rule-based budget check sentence in Trip Optimization; derived Trip Health score | ✅ | ✅ | ⏳ Phase 7 |

## Trips and the journey

| Feature | Web | Android | iOS |
|---|---|---|---|
| Trips hub, trip phases and next-up card | ✅ | ✅ | ⏳ 7 |
| Edit every plan item from the trip Overview (flights, hotels, activities, SIM, walking tours, full itinerary, …) — remove/restore selections, persisted via `PUT /api/plans/{id}` — batch-4 #8 | ✅ | ✅ | ⏳ 7 |
| Prep checklist and trip-ready meter | ✅ | ✅ | ⏳ 7 |
| Offline pack (emergency card, currency, phrases, plan) | ✅ queued offline writes show a "rejected" state when the server refuses them (for example a per-trip cap) | ✅ | ⏳ 7 |
| Today view and daily check-in | ✅ | ✅ | ⏳ 7 |
| Expenses with currency converter | ✅ | ✅ | ⏳ 7 |
| Journal and place ratings and visits | ✅ | ✅ | ⏳ 7 |
| Recap, passport stamps and countries visited | ✅ (web also draws a scratch map: visited countries filled on a world map, lazy chunk) | ✅ (offline drawn scratch map from a bundled Natural Earth asset, passport stamp animation on a new country) | ⏳ 7 |
| Explore, Play and You tabs | ✅ | ✅ | ⏳ 7 |

## Social and Play

| Feature | Web | Android | iOS |
|---|---|---|---|
| Social profile (handle, privacy, opt-in fields) | ✅ | ✅ | ✅ handle, privacy, opt-in fields; ⏳ no avatars, home country cannot be cleared |
| Follows, follow requests and blocks | ✅ | ⏳ 8 | ✅ follows, requests, blocks, lists |
| Ideas feed, publish from a plan or recap, like, save (remix) | ✅ | ✅ | ✅ feed, publish, like, save; ⏳ forget-save UI not yet |
| Comments and helpful marks | ✅ | ⏳ 8 | ✅ comments and helpful marks, community-rules gate |
| Reports and admin moderation queue | ✅ | ⏳ 8 (reports) | ✅ reports (ideas, comments, profiles); — no moderation queue (admin is web) |
| Daily quiz and topic packs | ✅ | ✅ | ✅ Play hub, quiz screens, packs |
| Head-to-head challenges | ✅ | ⏳ 8 | ✅ typed-handle opponent picker only |
| Weekly leaderboards (global, friends) | ✅ | ✅ | ✅ global and friends |
| Weekly "Know before you go" challenge | ✅ | ⏳ 8 | ✅ start and card |
| Quiz and trip-status share cards | ✅ | ✅ | ✅ share entries for quiz scores and trip status |
| Social and quiz notifications (daily quiz reminder, likes and comments on your ideas, head-to-head) | ✅ | ✅ | ⏳ local daily quiz reminder gate only; push inert until APNs (owner-blocked) |

Both are behind `SOCIAL_ENABLED` / `PLAY_ENABLED` (`features.social`, `features.play`). Contract: [Social and Play API](Social-API.md).

## Chat

| Feature | Web | Android | iOS |
|---|---|---|---|
| Streaming chat with plan commands and planning | ✅ | ✅ | ⏳ Phase 7 |
| Trip Co-pilot v2: context digest (page/results/plan/itinerary-aware), feature how-to guidance, prompt-injection/scope guardrail, server-side tool registry with HMAC confirm flow, typed question+action chips (`features.copilot_v2`, additive `page_context`/`client_capabilities`/`action` on `/api/chat`) | ✅ (drawer + full chat) | ⏳ to mirror (same frozen contract) | ⏳ Phase 7 |

## Alerts and nearby

| Feature | Web | Android | iOS |
|---|---|---|---|
| Fare watch and price watches (hotel, activity, trip) | ✅ | ✅ | ✅ watches list, editor, cards |
| Notification inbox and unread bell | ✅ | ✅ | ✅ inbox and unread badge |
| Alert e-mail | ✅ localised to the account language (server-side `data.i18n`) | ? | ⏳ Phase 7 |
| Push notifications | — (a toast, or a native notification while the tab is open) | ✅ FCM, per-category channels (inert until configured) | ⏳ registration, routing and payload handling built; inert until the owner provides an APNs key |
| Price story (chart, lowest, typical range, verdict) | ✅ (behind `PRICE_ALERTS_V2_ENABLED`) | ✅ (needs `features.alerts_api` / `price_alerts_v2`) | ✅ chart, range, verdict, AI timing tip (flights) |
| Drop moment, savings tally and Deal-hunter XP | ✅ (same flag; savings card follows the light/dark theme, drop-moment badge) | ✅ ("caught a drop", never "saved"); Deal-hunter progress track, Trips-hub bucket ring and confetti on drops and badges (reduced motion and `hide_game` respected) | ✅ savings header, drop-moment card, "caught a drop" wording; ⏳ Deal-hunter progress track not stated |
| One-tap watch and suggestions | ✅ post-save Suggestions (same flag; needs `SERPAPI_KEY`); the duplicate one-tap "Watch price" pill was removed from cards and both plan drawers — the Watching bell (WatchFare/Hotel/Activity/TripButton) is the single watch control | ✅ (needs `live_prices`; Results cards only so far) | ⏳ data layer, quick-watch and Suggestions sheet built; the sheet has no entry point yet, no alerts-tab create path |
| Weekly digest, quiet hours, caps and grouping (preferences) | ✅ (same flag; digest text localised) | ✅ | ✅ digest row, quiet hours, caps, grouping, paused banner |
| Local trip reminders | — | ✅ | ✅ device-local time |
| Notification settings (categories, quiet hours, daily cap) | ✅ (Account → Notifications; shown when `features.notifications_api`) | ✅ (Settings → Notifications) | ✅ categories, quiet hours, daily cap, permission status card |
| Localized notification text catalog (`/notifications/catalog`) | — (server-side) | ✅ (used for on-device "near you" text) | ✅ used for near-you text |
| Trip-phase pushes (T-30, T-7, T-1, morning brief) | — | ✅ taps open the trip Today tab; the morning-brief switch now also turns the local trip switch on | ⏳ local trip reminders only; remote push inert until APNs |
| "Search the web now" on a watch | ✅ | ✅ | ✅ live-check sheet |
| Near me (see/eat/shop/stay from Google Maps grounding, `sections: true`) | ✅ | ✅ (a background geofence arrival notification is not built, by ruling) | ✅ v1 nearest place and activities; ⏳ personalized near-you text and the device switch UI unconfirmed; near-you notifier built |
| Near me cards: pills (rating, reviews, price, distance, open-now) + "View details" rich modal (facts, about, hours, review quotes, links), image-free; responsive grid | ✅ (`utils/nearbyDetail.js`, `ItemDetailModal`; grid 1/2/3-up) | ✅ (`NearbyDetail.kt`, Material 3 bottom sheet; grid at 600/900 dp) | ⏳ not built (still v1) |
| Near me **Personalise** / **Serendipity** switches (both off = most popular & trending; independent; both on = half-and-half mix) | ✅ | ✅ | ⏳ not built |
| Near me pill/modal data from Google Places Details (New) enrichment (`GOOGLE_PLACES_API_KEY`, `features.nearby_places`; place_id-cached content, per-request distance, never invented) | ✅ (server-driven; shown only when real) | ✅ (server-driven; shown only when real) | ⏳ not built |
| Official crawler data with sources: published FX rates, official emergency numbers, embassies and medical lists, entry rules and travel advice, public holidays, typical cached fares (`features.crawler_data`, off by default; [Crawler Data](Crawler-Data.md)) | ✅ source chips and official blocks in Forex, Emergency card, Visa, Events, Itinerary and the pricing banner | — (replaced values in existing fields show; source chips not yet) | — (same) |
| Flight CO₂e estimates (Google Travel Impact Model; `emissions` on flight results when `TIM_ENABLED`; [Flight Emissions](Travel-Impact-Model.md)) | ✅ chip on each flight with class breakdown and attribution | ✅ chip on each flight (android #133) | ✅ chip with VoiceOver credit (ios #83) |
| Trip carbon footprint (`POST /api/carbon/trip`, `features.carbon`; [Carbon Footprint](Carbon-Footprint.md)) | ✅ card on Results and in the My Plan drawer (Results and Chat): breakdown bar, diet choice, train hint, "How we calculate" with sources; crawler factors and grid intensity with their source lines when `crawler_sources` is present | ✅ card on Results and My Plan (android #133) | ✅ card on Results and My Plan (ios #83) |
| Place facts: historical, fun, popular, unbelievable and little-known facts per destination, region and country; crawler facts with sources, AI-suggested facts labelled (`facts` section, `POST /api/place-facts`, `features.place_facts`; [Place Facts](Place-Facts.md)) | ✅ own card after Tips: place chips, group tabs, source line per fact, AI label; selectable into My Plan (drawer, plan view, print) | ✅ card on Results and My Plan (android #135) | ✅ card on Results and My Plan (ios #84) |
| Tripadvisor ratings on demand (`features.tripadvisor`, off by default; [Tripadvisor Ratings](Tripadvisor.md)) | — results card removed (never shipped on mobile; backend endpoint + admin budget panel retained) | — | — |
| Weather-change push (Open-Meteo, outdoor slots today, `WEATHER_PUSH_ENABLED` default on, `weather` category switch) | ✅ (notification list shows the Open-Meteo credit) | ✅ (push, `weather` switch, credit) | ⏳ Phase 7 |

## Known gaps

- Android: background geofence arrival notification (not built, by ruling), (weather push, Deal-hunter track, bucket ring, passport stamp and drawn scratch map are now built.)
- Android: one-tap watch on a saved plan or chat (when live prices and Alerts v2 are on), a dismissible watch offer right after a plan is saved, and Recap "Where next" (AI picks from `/api/discover`, on tap, seeded by the Taste Graph server-side) shipped in #121.
- Android: follows, comments, head-to-head and the weekly challenge remain Phase 8.
