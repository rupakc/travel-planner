# Changelog

Changes since the project started on 2026-05-17. From 2026-08-30 on, every change went through a pull request; dates are merge dates (UTC). A "(#N)" inside a PR title refers to a backlog item, not a PR.

---

## 2026-12-29: Live collaborative plan editing — backend + web (conflict-safe merge, live sync, presence, voting, notifications)

The shared-plan collaboration feature grows from an async, last-write-wins share into a genuinely collaborative, production-ready one — all additive and feature-detected, so an older SPA and this backend keep working together.

**Web.** The plan editor (`PlanViewModal`) gains a live-collaboration strip (`CollabBar`): who is viewing now, a banner when a collaborator saves, and who last edited. Saving a shared plan now sends only the sections you changed with the version you based them on, and silently rebases your edits on a `409` instead of clobbering anyone (`utils/collab.js`, `hooks/useCollab.js`). Group **vote pills** (`VotePills`) sit on each activity, place, event and walking tour so the group can converge. All gated on `features.collab_live` / `collab_voting`, so a new SPA against an older backend falls back to the whole-plan save and shows nothing new.

- **No more silent clobbering.** A plan now carries a monotonic `version`. `PUT /api/plans/{id}` accepts a `sections` patch (a shallow top-level merge, so two people editing different sections never collide) and an optional `base_version`; a stale base writes nothing and answers `409` with the current plan so the client rebases and retries. The legacy whole-`selections` write still works.
- **Attribution.** Every edit records `last_edited_by`/`last_edited_at` and per-section `section_meta` (`{by, at, version}`).
- **Live sync + presence.** `GET /api/plans/{id}/events` streams `hello` → `plan_updated` / `presence` / `votes_updated` over SSE (in-process pub/sub, single worker); `POST /api/plans/{id}/presence` is the editing heartbeat.
- **Group voting.** `GET`/`PUT /api/plans/{id}/votes` — anyone with access up/down-votes items to reach consensus; a vote never changes the plan.
- **Notifications.** An invite pushes (via `notify_center`); a change pings absent collaborators in-app, coalesced and never the editor or anyone watching live.
- **Flags.** `features.collab_live` / `features.collab_voting` (`COLLAB_LIVE_ENABLED` / `COLLAB_VOTING_ENABLED`); off ⇒ the new routes 404 and editing stays byte-compatible. Web and Android clients follow.

---

## 2026-12-27: Near me revamp — pills, rich detail modal, Personalise/Serendipity switches (web + Android parity)

A ground-up redesign of **Near me** so it leads with the most popular and trending places around you, shows real structured facts per card, and lets you tune the list — at full web↔Android parity, with the mobile web matching the Android look and feel.

- **Default = popular & trending.** With no switches on, the Maps-grounded prompt asks for the most popular and currently trending places (`services/nearby_grounded.py`).
- **Two switches.** **Personalise** (leans to your interests, saved plans and taste graph) and **Serendipity** (hidden gems, off-the-beaten-track) are independent — either, both or neither. Flipping one re-runs the search for the same spot with no new location prompt; both on returns a half-and-half mix. The request carries `personalize`/`serendipity` (both default `false`), and each item gets a `bucket` (`popular`/`personalized`/`gem`) so cards can show a "For you" / "Hidden gem" chip.
- **Cards with pills + a rich detail modal.** Each card shows pills for whatever is real — rating ★, review count, price (`$`–`$$$$` or Free), distance from you, open-now — and a **View details** button opening an image-free modal (facts, about, "why go", opening hours, up to three real Google review quotes with attribution, Maps + website links), built to the same shape as Activities / Places-to-see / Layover-details. The old **Sources** block is gone (each card already links to Maps); the "Google Maps" attribution stays.
- **Where the facts come from (hybrid).** Maps grounding chooses the places; when `GOOGLE_PLACES_API_KEY` is set (`features.nearby_places`), `services/nearby_places.py` enriches each place once through the **Google Places Details (New)** API for rating/reviews/price/address/hours/website/open-now. Distance is computed per request from the rounded coordinates. Every field is shown only when real — nothing is invented. Off without the key (byte-identical to before). Hard monthly cap in `api_budget` (`NEARBY_PLACES_BUDGET_CAP`); Place Details **content** cached by `place_id` for `NEARBY_PLACES_CACHE_TTL_S` (6 h) under the Maps terms, while the grounded answer, the coordinates and the distance are never cached or stored.
- **Responsive & adaptive.** A 1/2/3-column grid on web (`sm`/`lg`) and Android (600/900 dp), so the mobile web matches the native layout.
- **Setup.** Enable `places.googleapis.com`, create a key restricted to Places API (New), store it in Secret Manager and grant the VM's service account: [Deployment — Near me enrichment](Deployment-GCP.md#near-me-enrichment-google-places-details). Config: [Near me enrichment settings](Configuration.md#near-me-google-places-details-enrichment-optional).
- **Compatibility.** `personalize`/`serendipity` are optional request fields and every new response field is additive, so an older SPA/app just shows fewer pills and an older backend simply ignores the switches — safe across the independent SPA/backend deploy.

---

## 2026-12-24: Trip pace on the web search form (parity with the mobile app)

The Android search form already offered a **Trip pace** control (relaxed / balanced / packed) and the backend already accepted `TravelSearchRequest.pace`, but the web form had no way to set it. This closes that parity gap and makes pace shape the plan end to end.

- **Web.** A Trip pace chip group (Relaxed / Balanced / Packed) sits with the other optional inputs under the known-destination search form, defaulting to Balanced. It is form-local (not a stored preference, mirroring the mobile app) and its value rides into the search request alongside `serendipity`. Strings in all seven languages (`search:pace.*`). `frontend/src/pages/SearchPage.jsx`, `frontend/src/utils/tripOptions.js` (`PACE_VALUES`, `DEFAULT_PACE`, `normalizePace`).
- **Agents.** Pace now reaches the whole planning workflow, not only the day-by-day itinerary: the search `itinerary` agent keeps reading `request.pace` directly, and `backend/app/agents/trip_context.py` now also gives `chat-itinerary` the same pacing guidance and the volume agents (activities, places, walking tours, events) a "shorter, higher-quality shortlist" (relaxed) or "generous, varied set" (packed) instruction. A balanced (default) pace produces `None` everywhere, so default requests keep byte-identical prompts and cache keys.
- **Compatibility.** `pace` has been an optional backend field for both clients, so an older backend simply ignores it and an older SPA never sends it; nothing is removed or renamed.

---

## 2026-12-24: ready for an own domain

- After a move to another domain, the old name sends browsers to the new one and keeps working for installed apps (`voyager-old-site-host`).
- The [domain runbook](Deployment-GCP.md#moving-to-a-custom-domain) covers the registrar, DNS and certificate records, the VM, sign-in providers and the Android app.

---

## 2026-12-24: production limits and backups

- **Traffic.** Each day may use a share of the free 200 GiB a month. Heavy traffic closes the site until midnight Pacific time at most, not for the rest of the month, and costs nothing. Unusual traffic sends an email long before that.
- **Containers.** Both run with a read-only file system and a process limit, and can't reach other machines on the private network except the crawler API. CI starts the real images this way.
- **Backups.** Deleted backups can be restored for 7 days. Reads and writes of the secrets and the bucket are logged.
- **Runbook.** How to replace every secret, step by step.
- The owner applies these on the VM and in the project ([rollout](Deployment-GCP.md#rollout-of-the-daily-share-the-container-limits-and-the-audit-logs-once)).

---

## 2026-12-24: signing in to the Android app returns through the site

- Social sign-in in the app ends at `/auth/app` on the site, never at an address that another app could claim. Android opens it in the Voyager app directly; otherwise the page asks first.
- `/.well-known/assetlinks.json` tells Android which app belongs to the site, so shared trips and emailed links can open in the app too.
- When the app signs in on a phone the account wasn't used on before, its confirmed address gets an email. This needs email sending to be set up.

Reference: [Accounts API](Accounts-API.md#3-oauth-with-the-system-browser).

---

## 2026-12-24: self-hosting needs its own secrets

- `docker compose up` no longer has a built-in signing key or admin password: set `JWT_SECRET_KEY` and `ADMIN_PASSWORD` in `.env`. The app doesn't start with an empty, short or example value.
- Its ports are reachable from your own computer only; `BIND_ADDRESS` opens them.
- **If you ran an older checkout:** set your own key and change the admin's password in the app.

Reference: [Setup and Installation](Setup-and-Installation.md#option-c-docker-compose), [Configuration](Configuration.md#production-container-entrypoint).

---

## 2026-12-24: signing out on the web is complete

- Signing out ends the session on the server too, not only in the browser.
- All open tabs follow: signing out, or switching account, in one tab does the same in the others.
- Signing out deletes everything the browser kept about the person (chat, packing ticks, quiz answers, queued expenses, offline trips). Language, theme and consent stay. After a session expires the data waits for the same person and is deleted when somebody else signs in.
- A confirmation link for another account asks before it switches.

Reference: [Accounts API](Accounts-API.md).

---

## 2026-12-24: daily limits by use, and room for saved plans

- AI use is also limited by its size per person and day, not only by the number of requests. When the whole site is busy, everybody's allowance shrinks, so the heaviest users stop first.
- Searches have a daily budget of paid flight lookups, with a share per person; half of it is kept for fares. Chat answers that look up flights count as a search.
- Deleting an account and signing up again doesn't reset the day's usage.
- Saved plans have a size limit and a maximum number per person, and the app says which one was reached.
- The health check reports a nearly full disk.

Reference: [Configuration](Configuration.md#daily-ai-quota-and-game), [API Reference](API-Reference.md).

---

## 2026-12-24: what a shared plan shows, and view-only collaborators

- Public links show a fixed list of fields. Notes, itinerary edits, packing lists and quotes from imported links are never part of one, also for links made earlier.
- A plan can be shared to view only. The owner picks "Can edit" or "Can view" when inviting and can change it later.
- Only the owner sees the plan's public link. Removing a collaborator replaces it, and the app says so.

Reference: [API Reference](API-Reference.md), [Sharing API](Sharing-API.md).

---

## 2026-12-24: one meaning for the budget, and honest totals

Six faults found while writing the [verification design](Verification-Architecture.md) are fixed. No badge was added: everything new is a plain sentence.

- **The budget is for the whole party, everywhere.** The Budget planner and the chat planner read it as "per person" while the search and its agents read it as a total. Now every screen and every agent prompt says the same, with a per-person figure shown beside it. Travel Ease and Compare divide by the travellers too.
- **A flight price says what it covers.** A live fare is the total for all travellers; an AI-written fare is per person. Cards used to call both "per person", and My Plan added them as if they were the same. Cards now say "total for 2 travellers" or "per person", and every total counts each fare in its own unit.
- **A missing price is never $0.** My Plan's cost lists the items that have no price ("1 item has no price and is not counted: …"), and the budget line says "cannot tell yet" instead of "under budget". Totals that rest on AI-written prices say "by estimates".
- **One room rule.** My Plan, the carbon footprint, Compare and the hotel and trip price watches all assume one room per two travellers, and the cost breakdown says so. (Three different rules were in use. Watches made earlier keep the rooms they were created with.) A hotel is nightly rate × nights × rooms; seven nights are no longer assumed when the dates are unknown.
- **Re-plans are checked.** After a Carbon planner re-plan the footprint card says whether the target was met, by how much it was missed, and the smallest change that would reach it (`target_check` from `POST /api/carbon/trip`). The Trip Health Check carries a rule-based budget check (`budget_check`, and an `over_budget` finding when even the cheapest options exceed the budget), worked out by arithmetic on the server and never by an agent.
- **The Trip Health score is derived.** It is always 100 minus 20, 8 and 3 for each high, medium and low finding. The reviewing agent's own number is ignored, so the same findings always give the same score, and a revision is kept or dropped for reasons that can be repeated. The agent no longer does budget arithmetic: it is given the app's own cost check, with every amount for the whole party.
- A shared plan shows "~$X planned" only when every item could be priced (a share that hides its dates cannot price the hotel), and its flight total is for the whole party. Compare marks the best flight per person.
- The live-fare price filter is per person, as its label says (Google prices the whole party, so the limit is multiplied by the travellers).
- When the itinerary could not be written and the app falls back to its template, the template's fixed slot costs are not counted as the trip's cost (the itinerary carries `price_basis: "placeholder"`), and a footprint from a search whose flight search failed never reads "target met".

Switch: `TRIP_LEDGERS_ENABLED` (on by default) turns off the budget check and the carbon target check. Reference: [Verification Architecture](Verification-Architecture.md#195-step-1b-the-money-and-carbon-ledgers), [Carbon Footprint](Carbon-Footprint.md), [API Reference](API-Reference.md), [Configuration](Configuration.md).

---

## 2026-12-24: confirming an email address, and the password before sensitive changes

- A new email address becomes the account's when its link is used. Until then the old one stays in use, and nobody else is kept from signing up with it.
- Opening a confirmation link in another browser than the one that signed up asks for the account's password.
- Changing or removing a confirmed address and connecting another sign-in method ask for the password. The old address gets an email with a link that undoes the change for 7 days.
- The last three links sent to an address keep working until one is used. Changing the password cancels reset links.

Reference: [Accounts API](Accounts-API.md#whose-address-it-is).

---

## 2026-12-24: community review and link checks

- An idea that was held, hidden or removed keeps that status when it is deleted and published again. New posts are held for review for 30 days after one was hidden or removed.
- Place names, destinations and interests in a published idea are screened like its title and caption.
- An activity, place or event with a different link is checked again instead of reusing the earlier result, and a site no longer counts as a known source because another item links to it.

Reference: [Social API](Social-API.md).

---

## 2026-12-24: locked Python packages

- The backend and its tests install exact package versions, each checked against its hash. Updates come through a pull request, with releases at least a week old, instead of arriving with the weekly rebuild.
- A daily job reports known vulnerabilities in the locked packages.

Reference: [Testing and CI](Testing-and-CI.md#python-packages).

---

## 2026-12-24: docs site built in a read-only job

- The docs site is built with locked packages in a read-only job and published by a separate one. Pull requests that touch the docs build them.
- No app behaviour changes.

Reference: [Testing and CI](Testing-and-CI.md#docsyml).

---

## 2026-12-24: a photo on every card, never a watermarked one

- Every hotel, activity, place and event card gets a photo. A quick pass (the item's page, Wikipedia, Wikimedia Commons) shows with the section; a second one searches the web for the rest, looks at each candidate with the AI model, and widens the search (local names, venues, main sights) when the obvious one finds nothing.
- When no photo of the item exists, the card shows a photo of its area, labelled "Illustrative photo" with what it shows. A hotel never gets another hotel's photo.
- Stock-library pictures are never used, also not from saved plans: they are refused by site and caption, and every page or search photo is checked for a watermark.
- A photo that doesn't load is replaced, first by the search engine's copy and then by another photo (`POST /api/item-images`). Filtered hotel and activity results have photos too.
- Names in any script and names made of common words are matched; found photos are kept across deploys.

Reference: [Configuration](Configuration.md), [API Reference](API-Reference.md#post-apiitem-images).

---

## 2026-12-24: request limits and plan invitations

- Being invited to co-edit a plan now asks first: the invitation shows on Trips and in the My Plan drawer, and the plan is shared once it is accepted. Existing collaborators keep their access.
- Every request has a size limit that fits its route, and text fields, trip lengths and lists have sensible maximums.
- Saved plans, snapshots and feedback only store values that can be read back; one damaged row no longer affects the rest of a list or an export.
- Airport codes are looked up in local data only.
- Screenshots are checked in a worker thread, and changing a password is rate limited.

Reference: [API Reference](API-Reference.md#request-size-limits), [Configuration](Configuration.md).

---

## 2026-12-24: verification design, three ledgers (docs only)

- [Verification Architecture](Verification-Architecture.md) now covers money and carbon beside time, lists every signal the Budget planner, Carbon footprint and Trip Optimization already produce, and adds a ready-to-build step 1b.
- No app behaviour changes. `backend/scripts/verification_prototypes.py` reproduces the prototype figures the page quotes.

---

## 2026-12-23: honest verification labels

- "Verified" now needs two different websites, or the responsible authority's own dated record ("Official"). AI checks and our own reference tables never count.
- SIM, tips, getting around, hotels, walking tours, weather, place facts and live fares no longer say "Verified": each rests on one source or on AI text.
- Saved trips are re-judged by the same rule. No badge was added, and the confidence number is gone.
- My Plan and the printed plan count only truly verified items, and name official visa and emergency info only when both are official.
- Visa and emergency facts keep "Official" after the background checks finish.

Reference: [Verification Badges](Verification-Badges.md).

---

## 2026-12-23: verified badges (positive-only per-item chips, Official tier, trip trust summary)

Reference: [Verification Badges](Verification-Badges.md). Everything is additive and backward-compatible across the independent SPA/backend deploy; web + backend only, **Android parity pending** (tracked in [Feature Parity](Feature-Parity.md)).

- **Positive-only per-item trust chips.** Per-item verification chips return to result cards (flights, hotels, activities, places, events) via `frontend/src/components/items/ItemVerifiedBadge.jsx`, but a card shows one **only** for a genuine positive signal — a `verified` status, an `official` source, a flight `live_fare`, or `link_verified` ("found online"). `partial`, `unverified`, `conflict` and `pending` items show no per-item chip, so cards stay calm and absence never reads as "bad". The full verifier breakdown is also in the item detail modal. This revises the earlier Batch-4 decision that the chip lived only in the section header, never per line item — that now holds for the non-positive states only; the section-header chip is unchanged.
- **Official source tier.** Government / embassy / tourism-board-backed facts (visa, emergency numbers, forex) render a distinct "Official · as of &lt;date&gt;" badge instead of a generic "Verified". `backend/app/services/verification.py` adds additive `authority: "official"` + `as_of` to a section's verification, and `backend/app/services/item_verification.py` emits an `official_source` verifier id on items (via the existing `is_official(host)`).
- **Trip-level trust summary.** A compact rollup in the My Plan drawer and the print/export view (`frontend/src/components/TripTrustSummary.jsx`), computed client-side by `frontend/src/utils/planTrust.js` (`computePlanTrust(selections, sections)`) — e.g. "9 of 12 selected items independently confirmed · 2 prices are estimates · visa & emergency info from official sources". No backend change; it reads the verification already on selected items.
- **Compatibility.** The new `authority`/`as_of` fields and the `official_source` verifier id are optional: an older SPA just shows "Verified", and an older backend sends no `authority` and the chip is unchanged.

## Unreleased: price alerts 2.0

Contract: [Alerts API](Alerts-API.md). Settings: [Configuration](Configuration.md#price-alerts-20). Everything is additive and gated by `PRICE_ALERTS_V2_ENABLED` (default `true` since the switch-on merge; set `false` in `app.env` to revert).

- **Backend.** New `/api/alerts/*` routes (summary, story, flight advice, quick-watch, suggestions, preferences, digest unsubscribe), five tables (`alert_prefs`, `alert_savings`, `alert_outbox`, `alert_digests`, `alert_advice`), `pending_first_check` on every watch, and `data.drop`, `data.game` and the `price_digest` kind on notifications. With the flag on, one seam in each watch service's `_notify` records savings (observed drops only, USD and other currencies kept apart, estimates never count), awards Deal-hunter XP, and applies the delivery rules to push and email: instant mode, per-kind daily caps, quiet hours in the account timezone, grouped pushes. An opt-in weekly digest goes in-app and by email (push only with `digest_push`). The scheduler orders first looks of one-tap watches and adapts intervals.
- **Honest without a key.** Without `SERPAPI_KEY` stories, savings, digest and suggestions work from stored data, prices say "checked N days ago", and one-tap watch answers `503 live_prices_off`.
- **Web.** Price story and chart, drop moment, savings tally and share card, Deal-hunter track, one-tap watch on Results, Chat and Trip, suggestions on saving a plan, and alert preferences, in all seven languages.
- **Settings.** `PRICE_ALERTS_V2_ENABLED`, `ALERT_DIGEST_HOUR_LOCAL`, `ALERT_FLUSH_INTERVAL_S`, `ALERT_ADVICE_TTL_HOURS`.

## Unreleased: the trip journey, trips API and offline pack

Contract: [Trips API](Trips-API.md). Runbook: [Deployment on GCP](Deployment-GCP.md#offline-pack-and-the-journey-flag).

- **Trips.** A plan with dates is a trip with a phase (Dreaming, Planning, Ready, On the road, Memories) derived from its dates, with an override. New `/api/trips*` routers (`trips`, `trip_prep`, `trip_money`, `trip_journal`, `trip_offline`, `trip_today`, `trip_recap`) and seven tables (`trip_expenses`, `trip_journal`, `trip_ratings`, `trip_prep`, `trip_snapshots`, `trip_checkins`, `user_countries`), all additive.
- **Web journey (on by default; `JOURNEY_UI_ENABLED=false` turns it off).** Trips hub, trip screen (overview, prep checklist, offline pack, Today with check-in, expenses with a currency converter, journal and place ratings, recap with passport stamps), plus Explore, Play and You tabs. Teal-700 is the primary colour.
- **Journey UI on by default.** `JOURNEY_UI_ENABLED` now defaults to `true`, so the Trips hub, trip screen and Explore, Play and You tabs are visible to everyone. Setting `JOURNEY_UI_ENABLED=false` in `app.env` and restarting the app turns it off, with no rebuild.
- **Offline pack.** Saving a pack registers `/sw.js` (app shell), keeps the trip snapshot in IndexedDB and queues expenses and journal writes while offline. `OFFLINE_PACK_ENABLED=false` removes it from every client on its next load. Packs are cleared on sign-out.
- **Settings.** `JOURNEY_UI_ENABLED`, `OFFLINE_PACK_ENABLED`, `READY_WINDOW_DAYS`, `TRIP_MAX_EXPENSES`, `TRIP_MAX_JOURNAL`, `TRIP_MAX_PLACES`, `TRIP_SNAPSHOT_MAX_BYTES`.
- **Languages.** New namespaces in all seven languages; English is bundled per route.

## Unreleased: faster deploys (per-image build alongside CI, skip unchanged images)

Runbook: [Deployment on GCP](Deployment-GCP.md#6-day-to-day-deploys-and-rollback); workflows: [Testing and CI](Testing-and-CI.md#deployyml).

- **Build in parallel with CI; sign and promote only after it passes, per image.** `deploy.yml`'s single `publish` job is now `build-app` / `build-caddy` (alongside `ci`, no `id-token`: build, push `sha-<commit>`, Trivy-scan) and `promote-app` / `promote-caddy` (plain `needs: [ci, build-<image>]`; `deploy/ci/promote-image.sh`: HEAD check, cosign sign, verify as the VM will, move `prod`). Every signed image has passed CI and was `main`'s HEAD when signed, and one image's failure never blocks the other.
- **Unchanged images aren't rebuilt.** `deploy/ci/image-inputs-id.sh` hashes everything a build can read: the Dockerfile, `.dockerignore`, the files its `COPY`s take (derived from the Dockerfile) and the base images pinned by digest (`PYTHON_BASE`; `CADDY_BASE` and the SPA builder's `NODE_BASE`). Images carry it as `io.voyager.app-inputs` / `io.voyager.caddy-inputs`. When `prod` already has the id, nothing is built and `prod` stays, so a frontend-only merge no longer restarts the app (open chats survive) and a backend-only merge leaves the SPA alone. Anything it can't account for exactly builds: foreign `--from`, context mounts (any case of `type=bind`), a `FROM` that is neither an earlier stage, a pinned build arg nor a digest-pinned image, and unusual `.dockerignore` re-includes. `!**/NAME` re-includes files and whole directories named NAME.
- **Weekly refresh and daily prod scan.** pip's version ranges resolve at build time and aren't in the id, so the Deploy workflow also runs every Monday (and by hand, `force`) and rebuilds both images without cache. The new digests also end holds on the VM. Images record their last refresh (`io.voyager.fresh-at`), and any run refreshes an image whose `prod` copy is over 8 days old, so a scheduled run dropped from the queue or disabled by GitHub (after 60 days without repository activity; `gh workflow enable`) doesn't stop refreshes. `prod-scan.yml` scans both `prod` images daily and fails visibly.
- **Compatibility in both directions.** The images ship independently, so backend changes must keep serving the previous SPA (no removed or renamed endpoints, fields or semantics without a deprecation step), just as frontend changes already had to tolerate the previous backend.
- **The images that ship are scanned.** One Trivy policy (`deploy/ci/trivy-scan.sh`: 0.70.0, checksum-pinned, fixed CRITICAL fails, `.trivyignore`) replaces CI's `build-and-scan`, which scanned the undeployed nginx image. It runs in the deploy build jobs before signing, in PR CI's `image-builds` (app and Caddy, path-filtered) and daily on `prod`.
- **Caddy 2.11** (`caddy:2.11-alpine`, was 2.10). The 2.10 base carries fixed CRITICAL CVEs (CVE-2025-44005, CVE-2025-68121, CVE-2026-30836, CVE-2026-31789, CVE-2026-33186) that would fail the new gate. The runtime id changes, so the rollout recreates Caddy once, after draining open streams.
- **CI.** `image-builds` builds and scans only the images a change touches (plus the nginx image `docker compose up` uses, build only), and is skipped when `deploy.yml` calls CI. The deploy-kit tests run in their own parallel job, `test-deploy-kit`.
- **Timing (estimated from recent job times).** Workflow ≈ 3.5–4.5 min (was 6–8). Merge → live ≈ 4.5–6 min for frontend-only merges, ≈ 5.5–8.5 min with backend changes (was 7–9, measured 8 min 53 s).

## Unreleased: everything auto-deploys within minutes (no Caddy window)

Design: `docs/superpowers/specs/2026-11-06-auto-deploy-edge.md`. Runbook: [Deployment on GCP](Deployment-GCP.md#6-day-to-day-deploys-and-rollback).

- **SPA and Caddyfile without a Caddy restart.** `deploy.sh` copies `/srv` and the Caddyfile out of each signed Caddy image into `/var/lib/voyager/edge/releases/<digest>`. It refuses symlinks, missing assets and oversize releases, then switches `current`/`prev1`/`prev2` symlinks. Caddy mounts the directory read-only and serves `/assets/*` from the last three releases. A changed Caddyfile is validated in a throwaway container and hot-reloaded through the admin API, so open SSE streams survive. Failures switch back, hold the digest and send an email.
- **Caddy runtime changes are automatic.** New image label `io.voyager.caddy-runtime` (`deploy/gcp/caddy-runtime-id.sh`: pinned base digest plus the Dockerfile's runtime lines). Only a change there recreates Caddy: it drains open streams (new app endpoint `GET /internal/streams`, up to 90 s), then checks health and rolls back on failure. A changed `compose.yaml` for Caddy is drained the same way.
- **Faster pickup.** `voyager-deploy.timer` runs every 60 s. A no-change run is one cached GHCR token plus two `HEAD`s, with back-off on `429`, failed signature checks retried after 10 min, and refused downgrades remembered. Merge to live is about 7–9 min.
- `--rollback-edge` and `--rollback-caddy` join `--rollback`. `--window` is a no-op alias, and the weekly window now only reboots when an upgrade requires it.
- App restarts drain open streams too, for up to 90 s (not when rolling back an unhealthy app).
- Failure handling (after review):
  - Every deploy step runs with `set -e` really active, and every pull, compose, copy and write is checked.
  - Health only counts once the container runs the intended image ID, and an unreadable build label is refused.
  - Only content/validation failures, unhealthy apps and unhealthy Caddy runtimes (by runtime id, `held-runtimes`) are held; infrastructure failures retry after 5 min. A held runtime never gets recreated onto; its images ship content only.
  - Emails and repeated errors are rate-limited (1 an hour), and a broken edge directory never blocks app deploys or rollbacks.
  - A no-change run is one `docker ps`; converge runs only on config changes or stopped services.
  - Old images are removed by digest (current + previous kept). Caddy health needs no certificate on a fresh VM, but a wrong HTTPS answer always fails, and so does no answer when HTTPS worked before the change. An SPA served wrongly after its switch is held, and a compose failure that repeats twice holds the digest.
- `caddy.Dockerfile`: runtime layers come before the SPA layer (the VM pulls only the SPA on frontend changes), and `/edge/current` falls back to the image's own content. Missing assets are now an uncached 404 instead of being cached for a year.

## Unreleased: live web check and Near me v2 (Google grounding)

Design: `docs/superpowers/specs/2026-11-06-live-check-and-near-me-v2.md`.

- **`llm.generate_grounded()`**: one Gemini call with Google Search or Google Maps grounding (text output, agent model), returning the text, grounding chunks, supports and the searches run. Same timeout, spend-cap/billing handling and `llm_usage` log (plus `search_queries` and `grounding_chunks` counts). On the Anthropic provider it raises `grounding_unavailable`.
- **`POST /api/live-check`** ("Search the web now"): a Search-grounded look at one of the caller's watches. Returns the answer, its sources, "Searched for" queries and quotes backed by a source. Never stored or cached, and never used for alerts. Sign-in, light_ai bucket.
- **Near me v2**: `POST /api/nearby` with `sections: true` returns places to see / eat / shop / stay from one Maps-grounded call. Each item has its Google Maps link and place id, and nothing is cached. v1 is unchanged.
- Both answer within 45 s per call and retry once when Google returns an answer with no grounding sources. Live check answers `409 watch_expired` for an expired watch or one whose date is before yesterday (UTC). Quotes need a source covering the price and an unambiguous ISO amount; prices are tokenised so an unclear number is dropped, never misread. Grounded calls share the agents' concurrency gate.
- **Web: Near me page** (`/nearby`, new header tab): asks for the browser's location after a short explainer, then shows places to see, eat, shop and stay from Google Maps grounding (`POST /api/nearby` with `sections: true`), each with an "Open in Google Maps" link, plus Google Maps attribution and sources. Clear copy for denied / unavailable / timed-out location and for 404 / 429 / 502 / 503 errors. Results are kept in component state only.
- **Web: Search the web now** on every active fare, hotel, activity and trip watch card (`POST /api/live-check`): one live, Google Search–grounded answer shown under the card with its quotes, sources, "Searched for" links and disclaimer. Dismissible, never stored, and never used for the watch's price, history or alerts.
- Docs: the Google terms these features follow (only for the requesting user, no storage, Search Suggestions) in [Trip Planning Features](Trip-Planning-Features.md#live-web-check-and-near-me-google-grounding).

## Unreleased: production on one e2-micro VM (GCP)

Deployment kit for the approved lean GCP design (`docs/superpowers/specs/2026-11-06-gcp-lean-deploy-design.md`): one always-free e2-micro VM in us-east1, Caddy + the app, SQLite on the persistent disk, about $4/month for hosting. Runbook: [Deployment on GCP](Deployment-GCP.md).

- **Operator password tool:** `python -m app.set_password USERNAME` (reset, reactivate) or `--create --admin`; reads the password twice with getpass, never from arguments (runbook §5a).
- **Backend production mode:**
  - `BACKUP_MODE=vm`: disk authoritative, restore only if the DB is missing (stray WAL/SHM removed), mount-guard marker, no merge, user-table export to tmpfs uploaded on hash change every 5 min plus a clean-shutdown flush, `backup_ok` in `/health`.
  - `python -m app.entrypoint`: Secret Manager secrets into memory, refuses an empty `JWT_SECRET_KEY`, uvicorn with `--timeout-graceful-shutdown 5` and proxy headers only from the compose network.
  - `login` rate-limit bucket plus a per-username failure lock, and `ALLOW_ANONYMOUS_AI=false` for production.
  - FCM push through the VM's service account (`FCM_USE_ADC`).
  - 15 s SSE keepalives, and agent tasks cancelled when a search or chat client disconnects.
- **Image:** runs through the entrypoint; the unused `claude-agent-sdk` and `python-dotenv` are gone.
- **`deploy/gcp/`:**
  - compose (memory limits, log rotation, health checks), Caddyfile and a Caddy image with the SPA baked in;
  - a tiered egress governor in `DOCKER-USER`: per IP ≈ 4 Mbit/s and 3 GiB/day, a warning at 150 GiB, ports closed at 200 GiB, the billing month in Pacific time;
  - a signed-digest pull deployer with automatic rollback;
  - first-boot provisioning for Debian 13 (Docker, zram, unattended-upgrades, a weekly Berlin-night window) and systemd units.
- **`infrastructure/gcp/`:**
  - an idempotent `bootstrap.sh` with `--dry-run`; it detects the existing INR budgets and Gemini spend cap by name;
  - `migrate_old_prod.py`: strips the 886 MB 2026-08-30 export to its 17 users and their plans, preferences, taste signals and feedback.
- **CI/CD:** `deploy.yml` runs on every push to `main`. After all of CI it builds, pushes to GHCR, signs with cosign keyless and moves `prod`; the VM verifies and pulls. The Cloud Run Terraform, its scripts and the old workflow were removed.

## Unreleased: Gemini on Vertex AI

- **Gemini replaces Claude in production.** Every model call now goes through one provider seam, `backend/app/core/llm.py`. `LLM_PROVIDER=auto` (default) picks Gemini when `GCP_PROJECT` is set (or, with no Anthropic key, when ADC resolves a project) and Claude otherwise, so an existing local `.env` with only `ANTHROPIC_API_KEY` keeps working; the choice is logged at startup and shown by `/health/agents` (`llm_provider`, `llm_provider_reason`). Gemini Gemini on Vertex AI with Application Default Credentials (no API key; `GCP_PROJECT`, `GCP_LOCATION` default `global`): **Gemini 3.5 Flash-Lite** (`gemini-3.5-flash-lite`, thinking `minimal`, JSON mode) for every specialist agent, packing, pricing advisor, itinerary, stress test, link import, discovery, layover, chat itinerary and chat routing/extraction; **Gemini 3.8 Flash** (`gemini-3.8-flash`, thinking `low`) for chat answers, streamed token by token, and the planning narrative. `LLM_PROVIDER=anthropic` forces Claude (Haiku 4.5 / Sonnet 4.6) for local development and rollback. Agent prompts are unchanged. New settings: `LLM_PROVIDER`, `GCP_PROJECT`, `GCP_LOCATION`, `GEMINI_MODEL_AGENT`, `GEMINI_MODEL_CHAT`, `GEMINI_THINKING_AGENT`, `GEMINI_THINKING_CHAT` (see [Configuration](Configuration.md#llm)).
- **Monthly AI spend cap.** When the Vertex AI spend-cap budget trips, users see "AI limit reached for this month — try again on the 1st." in search sections (`error_code: "ai_limit"`, one banner on the Results page), as a chat reply, and as `503` from `/api/discover`, `/api/import/extract` and `/api/nearby`, instead of failures; further calls are skipped for 5 minutes. `/health/agents` reports `llm_provider` and `llm: "spend-cap"`.
- **Hardening.** Gemini requests time out after 120 s; the blocking IATA lookup fallback after 8 s, without retries. Abandoned chat streams are closed (usage still logged, `aborted=True`), clients are closed on shutdown, aiohttp network errors back off like other capacity errors, and a thinking level the Gemini model rejects stops startup with a clear error. Disabled billing (`BILLING_DISABLED`) gets its own message (`error_code: "ai_billing"`) instead of the spend-cap text; the cap is recognised from the error message and reasons, not help links. Compare mode shows the AI-paused text (`503`). On Gemini, GIF screenshots in Plan from a link are converted to PNG when Pillow is installed, otherwise refused with `422 gif_unsupported`; the copy now suggests PNG, JPEG or WebP.
- **Token usage per call.** Every model call logs an `llm_usage` line (label, model, input/output/thinking tokens, latency; never content).
- **LLM eval harness.** `backend/scripts/llm_eval.py` runs six saved searches on a chosen provider/model and compares two runs per section (validity, item counts, required fields, verification levels, cost) in a Markdown report. Manual only, never in CI.
- Dependencies: `google-genai` 2.34.0 added; the unused `claude-agent-sdk` and `python-dotenv` removed (pydantic-settings still brings python-dotenv for `.env`). Docker Compose passes `LLM_PROVIDER`, `GCP_PROJECT` and `GCP_LOCATION`.

## Unreleased: fixes from the Android end-to-end run

- **Check now is live.** `POST /api/fare-watches/{id}/check` and `POST /api/price-watches/{id}/check` no longer answer from the 30-minute result cache, so pressing Check now can show a new price; the fresh answer refreshes the cache. Their SerpAPI calls are reserved from the daily budget and the owner's share as before (a Check now right after a search is no longer free). Scheduled checks and a new watch's baseline still reuse cached prices (`core/cache.fresh_reads`).
- **Fare alerts name cities.** A fare watch whose labels are bare airport codes (as the Android app saves them, "JFK" → "LIS") now reads "New York → Lisbon" in alert titles, emails and pushes, using the local airport data; an unknown code stays as it is.
- **Chat plan commands know the items.** The plan-command model now sees a compact, bounded line per flight, hotel and activity (name, price, rating…, with a ref) instead of only counts, so "add the cheapest hotel" works; the server fills the full result item in from the ref.
- **Hotel alert numbers agree.** A Google nightly rate on another taxes basis than the stay's total (e.g. $73.60 a night before taxes next to $294 for 3 nights with taxes) is replaced by the total's per-night share, and hotel drop/target alerts (in-app, email and push) now read "That's the total for 3 nights, 2 guests ($98 a night) on Google Hotels, taxes and fees included.", as on the Alerts page.

## Unreleased: backend for the Android app

- Push alerts: `POST /api/devices`, `GET /api/devices`, `DELETE /api/devices/{id}` and `POST /api/devices/unregister` (sign-out) manage the app's FCM tokens (table `devices`, at most 20 per user, tokens shown masked and never in URLs). With `FCM_SERVICE_ACCOUNT_FILE` set, every new fare- or price-watch notification is also pushed to the owner's devices over FCM HTTP v1 in the background as data-only messages (data `title`, `body`, `kind`, `notification_id`, `link`; the app builds the notification itself), only tokens FCM reports as dead are pruned, and failures never affect the alert. `/health` reports `push_configured`. `google-auth` is now a direct dependency.
- Near me: `POST /api/nearby {lat, lng, interests?, limit?}` returns the nearest known place with its region (local GeoNames data, up to 75 km) and the activities agent's things to do there, cached an hour per ~5 km cell; `404 no_place` when nothing is near. light_ai bucket.

## 2026-11-05: price watch for hotels, activities and whole trips

- Watch a hotel's stay price, an activity's per-person price or a whole saved trip's total, next to the flight fare watch. *Watch price* on hotel and activity cards, in My Plan and in chat; *Watch whole trip* on saved plans. The Alerts page gets tabs per kind and a card per kind (trip cards show a per-part breakdown).
- Honest prices: every part is observed (a live Google Hotels, Google Flights or Google result) or a labelled estimate. Estimates are frozen and never alert, a watch with no live part can't be created, activity prices come from Google results for GetYourGuide / Viator listings (those sites are never scraped) in the listing's currency, and a trip's flight is the cheapest fare on your dates.
- Alert steps: fares and hotels max($15, 5 %), activities max(1 unit, 5 %), trips max($25, 4 %) on the total, with the same anti-spam rules as fares. One scheduler loop, one daily SerpAPI budget and one active-watch limit for all kinds.
- `/api/price-watches` (CRUD, match, check, unsubscribe; `422 no_live_price` with suggestions, `422 target_currency_mismatch`), tables `price_watches` and `price_watch_history`, a `PriceSource` registry, notification kinds `hotel_*`, `activity_*`, `trip_*`, and kind-aware alert emails. See [Trip Planning Features](Trip-Planning-Features.md#price-watch-hotels-activities-and-trips).

## Unreleased: plan a trip from a link or screenshot

- New Search mode, **From a link ✨**. Paste a travel blog, YouTube or TikTok link, a caption or a message, or drop up to 4 screenshots. The places come back on a map for review (tick, rename, move between stops, place the unplaced, set nights), then a normal search plans the trip around them.
- `POST /api/import/extract`, with SSRF-safe link fetching (public addresses only on every redirect hop, pinned IP, 10 s and 2 MB limits), YouTube and TikTok oEmbed, friendly errors for Instagram, Facebook, X and Threads, and a hardened `link_import` extraction agent. Rate bucket `import`, default 20 (`RATE_LIMIT_IMPORT`).
- `TravelSearchRequest.must_include` and `import_source`. Imported places lead Activities and are always scheduled in the itinerary by a deterministic post-check (`from_link` slots, `link_extras`, `link_coverage`). Results show a coverage banner and "From your link" tags; the share page, print and calendar export credit the source.
- Chat replies to a pasted trip link with a "Plan a trip from this link" button that opens the import flow.
- Hardening:
  - bounded gzip/deflate decompression (other encodings refused), with parsing off the event loop;
  - nonce-fenced prompts;
  - a strict, city-aware scheduling match and a logistics guard on every day;
  - screenshots shrunk in the browser, with 32 MB nginx and 30 MB backend body limits;
  - `POST /api/import/resolve-place` to place spots by town;
  - deep links that survive the login redirect.

## Unreleased: documentation and housekeeping

- **Fare watch and price alerts** (branch `feat/price-alerts`): watch a single-destination trip's live fare from the Flights header, the fare calendar, My Plan or a saved plan; a background scheduler re-checks it about twice a day within a daily SerpAPI budget and notifies on a meaningful drop, a target price, a new Google-rated low or a cheaper date ±3 days, never on the baseline, never for a rise, never for small drifts (repeats need a further max($15, 5 %) drop unless the price rebounded) and at most once a day; each user gets at most 30 % of the daily SerpAPI budget. New `/alerts` page, header bell with toasts and optional browser notifications, optional SMTP email with a one-click stop link, and an email field on Preferences. New tables `fare_watches`, `fare_watch_history`, `fare_watch_quota`, `notifications`; new settings `FARE_WATCH_*`, `SMTP_*`, `APP_BASE_URL`. See [Trip Planning Features](Trip-Planning-Features.md#fare-watch-and-price-alerts).
- Developer docs consolidated into one set of pages (this site and the GitHub wiki share them), with new pages for trip-planning features, place and airport data, testing and CI, and this changelog.
- Added an MIT `LICENSE` file.
- App footer credits the place data: "Place data © GeoNames (CC BY 4.0) · Airport data: OurAirports".
- `docker-compose.yml` now builds the backend from the repo root, so `docker compose up --build` works.
- `get_optional_user` treats a deactivated user's token as anonymous.
- Removed the unused `knowledge_planner.py` and the unused `tools` / `max_turns` agent frontmatter fields.
- Place resolution (GeoNames `allCountries`, CC BY 4.0): countries resolve by their native and other-language names ("Deutschland", "Brasil", "Nippon", "Suomi"; KSA, PRC, ROK and ROC, and names that are also a town's, as qualifiers only); a suburb no longer beats a namesake with its own named airport ("Peoria" → PIA, "Pontevedra" → Spain); 31,995 notable islands, parks, glaciers, caves, mountains, regions, sites and famous districts resolve to their airports ("Kakadu" → DRW, "Grand Teton" → JAC, "Ealing" → LHR); district names many cities share give no answer ("Centar", "Chinatown"). See [Place and Airport Data](Place-and-Airport-Data.md).

---

## Pull requests

### Place and airport data

| PR | Merged | Title |
|---|---|---|
| #19 | 2026-10-30 | feat(places): comprehensive airport & place data (OurAirports + GeoNames) |
| #18 | 2026-10-29 | fix(places): states narrow airports, accents/aliases, fare calendar matches cards |
| #17 | 2026-10-29 | fix(places): typed cities get airport codes; ISO country codes in lookups |

Typed places now resolve to airports through committed OurAirports and GeoNames data with a versioned seed, curated hints and a golden test set. See [Place and Airport Data](Place-and-Airport-Data.md).

### Itinerary

| PR | Merged | Title |
|---|---|---|
| #16 | 2026-10-29 | feat(plan): picked itinerary slots keep their scheduled times |
| #14 | 2026-10-29 | Timed itinerary (#18) |
| #11 | 2026-10-29 | Itinerary polish: accessibility + re-check edited plan |
| #8 | 2026-10-29 | Drag-and-drop itinerary editing (#12) |

### Flights, budget and comparison

| PR | Merged | Title |
|---|---|---|
| #15 | 2026-10-29 | Fare calendar (#9) |
| #13 | 2026-10-29 | Budget planner (#16) |
| #9 | 2026-10-29 | Side-by-side trip comparison (#1) |
| #7 | 2026-10-29 | Best-value package card on Results page (#26) |

### Trust and hardening

| PR | Merged | Title |
|---|---|---|
| #12 | 2026-10-29 | Backend hardening: exact reference lookups + rate limiting |
| #10 | 2026-10-29 | Source verification labels on Results (#28) |
| #4 | 2026-10-28 | fix(ci): unblock security audit — replace python-jose with PyJWT, bump npm deps |

### Results, plans and onboarding

| PR | Merged | Title |
|---|---|---|
| #6 | 2026-10-28 | feat: Free Walking Tours section (new crawler + specialist agent) |
| #5 | 2026-10-28 | feat: first-run onboarding tour on the Search page |
| #3 | 2026-10-28 | feat: export a plan to calendar (.ics) and print/PDF |
| #2 | 2026-10-28 | feat: recent searches and plan cost breakdown |

### Operations

| PR | Merged | Title |
|---|---|---|
| #1 | 2026-08-30 | chore: decommission GCP deploy pipeline |

Production on Cloud Run was shut down and the GCP project deleted; `deploy.yml` became manual-only. See [Deployment](Deployment.md).

---

## Before pull requests (2026-05-17 to 2026-07-05)

About 100 commits went straight to `main`. Highlights, from the git history:

- **2026-05-17 to 05-21: first version and production.** The initial commit brought the multi-agent planner: FastAPI backend, three-phase orchestrator with static-first visa, SIM, tips and transport, SSE streaming through a Web Worker, React frontend, JWT login with admin-created accounts, saved plans and preferences. The same days set up GCP Cloud Run deployment with Terraform and GitHub Actions, CI with ruff, bandit, pip-audit and Trivy, the docs site with its custom homepage, deterministic activity-link resolution (Serper as a second tier) in place of model-invented URLs, and a chat agent with session memory and routing.
- **2026-05-21 to 05-31: more agents and views.** Places to See (Serper data plus Claude). The weather section with traveller profiles and accessibility needs. Chat itinerary overhaul (multi-city route ordering, specialist routing). Destination discovery (*Surprise me*), the Travel Ease confidence score, the emergency card, the packing list, the flight price advisor and the Timeline view. A large batch of extra agents added on 05-30 was reverted the next day.
- **2026-07-04 to 07-05: multi-city, personalization and resilience.** Trip Remix presets; the itinerary stress test (health check); the Taste Graph; the layover optimizer; multi-city routing (up to 4 cities); the What's On events layer; public share links with a full-page PNG trip card; a more natural chat that answers from knowledge, with specialists only as a fallback. Fixes for API bursts and oversized multi-city outputs (global concurrency cap, compact retry), retries for severed SSE streams, responsive database operations under load, and backups that no longer lose WAL-only rows.
