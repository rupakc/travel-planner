# Remove the duplicate "Watch price" (QuickWatch) button, and give every "What's On" event a linked source

**Date:** 2026-12-28
**Repos:** `rupakc/travel-planner` (backend + web), `rupakc/travel-planner-android` (Android)
**Status:** approved approach (owner picked "remove eye-pill" + "hybrid event sources"); independently reviewed (builder check); this doc is the final build spec.

**Builder-check corrections folded in (all builder's-call mechanics, no change to what the user sees):**
1. Attached event field is **`source_url`**, *not* `info_url` — because `_item_url("events")` reads `info_url` but **not** `source_url`, so a later re-verification can never treat the found page as the event's own page (no extra fetch, no verification-level regression). Fully resolves the feedback-loop risk.
2. For a URL-less event the `link` verifier cannot pass (it needs the item's own url), so `source_url` is drawn from the **`web_search`** passing verifier only.
3. Reuse the existing **`googleSearchUrl`** helper (`frontend/src/utils/liveResults.js:50`; Android `LiveLinks.googleSearchUrl`) — no new helper.
4. Android non-English strings are **hand-translated in all 7 locales** (self-contained; avoids a web-merges-first cross-repo ordering dependency); the a11y string is hand-translated regardless (it has no web source).

## Intent & why

Two owner-reported problems, both constitution-aligned:

1. **Duplicate watch control.** Every result/plan card renders **two** watch affordances side by side: the newer alerts2 one-tap **QuickWatch** pill (teal border, crossed-eye `EyeOff` icon, label "Watch price") and the classic **bell** watch button (`BellPlus`/`BellRing`, "Watch price" → "Watching · $398"). The eye-pill is visually incompatible and redundant — the bell already does the same job. Remove the eye-pill everywhere; keep the bell.
2. **Events have no source.** "What's On" event cards only show a link when the model emits an optional `url` ("Tickets"); otherwise the card has **no linked source** — a violation of the constitution's "every line-item carries a linked source." Unlike activities (enriched with a found `booking_url`), events get no backend URL enrichment.

## Goals

- Remove the QuickWatch eye-pill from Flights, Hotels, Activities and the My Plan drawer, on **web (desktop + mobile)** and **Android**, keeping the bell as the single watch control.
- Every event in "What's On" shows a linked source — a real page when one exists, a clearly-labelled "Find online" search link otherwise — on web, mobile web, and Android.
- No regression: no surface loses its watch control; latency/SLA unchanged; no fabricated data; works across the independent SPA/backend/Android deploys.

## Non-goals

- Not changing watch *behavior* (triggers, one-tap-create logic, alerts2 pipeline, WatchSuggestions, `alertsApi.quickWatch`).
- Not removing Android's one-time post-save `WatchOfferCard` (separate feature; left intact).
- Not adding a verification badge to events (positive-only badge rules unchanged).
- Not touching the `quickWatch` i18n namespace's `prices.*` keys (used by `TripPricesCard`).

## Anti-goals (failure even if it "works")

- Removing the **bell** instead of the eye-pill.
- Leaving any surface with **no** watch control (the known `PlanViewModal` orphan).
- Showing a **fabricated/guessed/search** URL as if it were a confirmed source.
- Breaking the independent SPA↔backend↔Android deploy (removing/renaming any endpoint, field or semantic).
- Any increase in verification/search latency, or blocking the events section's first paint.

## Constraints

- **Independent deploys:** backend `info_url` must be additive/optional (old SPA ignores it); the web "Find online" fallback must work against the *old* backend (no `info_url`); Android changes independent of both.
- **Never invent data:** `info_url` only from a *passing* verifier (an actually-found http(s) non-search page); the search fallback is labelled "Find online" (a way to find it), never presented as a confirmed source.
- **i18n:** new strings in all 7 web languages (`en es de fr hi zh bn`; `catalog.test.js` enforces parity) and all Android locales (`MissingTranslation` is a lint error).
- **SLA:** backend attach rides the existing verification pass (no new model/network call, does not touch first/pending paint); frontend/Android fallbacks are pure/local.
- **Parity:** update `docs/Feature-Parity.md` (web) and add a `MEMORY.md` line (Android).

## Approaches considered

**Watch button**
- **(A) Remove the QuickWatch eye-pill, keep the bell — CHOSEN.** Matches the owner's decision; the bell is already fully functional on every surface, so this is mostly deletion + fixing one orphan.
- (B) Remove the bell, keep the eye-pill — rejected: owner wants the bell; the eye-pill is the one they find incompatible.
- (C) Merge into one redesigned control — rejected: unnecessary risk; the bell already is the one-tap control (web and Android).

**Event source link**
- **(A) Hybrid: backend attaches the verifier's real found page; frontend/Android fall back to a labelled "Find online" search link — CHOSEN.** Guarantees universal coverage, prefers a real page, never fabricates, zero added latency (rides existing verification), deploy-safe (frontend fallback closes the gap even against the old backend).
- (B) Backend real-page only — rejected: leaves events with no link when the verifier finds nothing or when `ITEM_VERIFICATION_ENABLED` is off.
- (C) Frontend search-link only — rejected: ignores the real pages the verifier already finds; a search link is a weaker source than a real page.

## The design, as decided

### Part A — Remove the QuickWatch eye-pill (web); Android no-op

**Web (`frontend/`), base #358 line numbers:**
- **Delete** `components/alerts2/QuickWatchFor.jsx`, `components/alerts2/QuickWatchButton.jsx`, `components/alerts2/QuickWatchButton.test.jsx`.
- **`pages/ResultsPage.jsx`** — remove import (line 92) and usages at 1064, 1299, 3628, 3673, 3695, 5677.
- **`pages/ChatPage.jsx`** — remove import (line 38) and usages at 840, 857, 874.
- **`components/PlanViewModal.jsx`** — remove import (line 14) and usages at 259, 260, 321, 350. **Orphan fix:** the hotel section (~321) and activity section (~350) have *no* classic bell — add `WatchHotelButton` (hotel) and `WatchActivityButton` (activity, inside the existing `ActivityTripContext.Provider`) so watching survives there. (Fare/trip survive via header bells at 209/210.)
- **Keep:** `services/alertsApi.js` `quickWatch` (used by `WatchSuggestions`), the `quickWatch` i18n namespace + its `prices.*` keys + registration, `WatchSuggestions.jsx/.test.jsx`, `TripPricesCard.jsx`, and the `alert_quick_watch` telemetry registry entry + its backend test fixture.
- **Dead i18n label keys** (`label.*`, `aria.*`, `toast.*`, `error.*` in `quickWatch.json`): **left in place** across all 7 langs — harmless, and leaving them keeps `catalog.test.js` parity with zero risk. (Removing them would mean editing 7 files for no user benefit.)
- **Tests:** rewrite `ResultsPage.quickWatch.test.jsx` and `ChatPage.quickWatch.test.jsx` to drop QuickWatch assertions and keep the "suggestions after save" (`WatchSuggestions`) test; add a test that `PlanViewModal` hotel/activity sections now render the classic bells.

**Android:** **no change.** A single bell `WatchButton` (`feature/results/.../watch/WatchActions.kt`) already is the one-tap control; there is no eye-pill. Parity already met. (The post-save `WatchOfferCard` is a separate one-time offer — left intact.)

### Part B — Every event gets a linked source (hybrid)

**Backend (`backend/app/services/item_verification.py`):** in `_run`, in the non-flight per-item combine loop, immediately after `item["verification"] = ver`, for `section == "events"` only and only when `not _item_url("events", item)` (event has no model url), set `item["source_url"]` to the **`web_search`** verifier's url **only when that verifier's status is `pass`** — guarded http(s)-only and `not is_search_url(...)`. (`link` can't pass here — it needs the item's own url, which is absent in this branch.) `source_url` is deliberately a field `_item_url` does **not** read, so it never feeds back into a later verification (no extra fetch, no level change). Additive, no schema change (events are raw dicts), no new network call, does not touch `mark_pending`/first paint. Reaches the SPA on the existing second (results) re-stream. Test in `backend/tests/test_item_verification.py` (set when `web_search` passed with a real page; **not** set when only AI/snippets matched, nothing passed, or the event already has a url). When `ITEM_VERIFICATION_ENABLED` is off, no `source_url` is attached → the client fallback covers it.

**Web (`frontend/src/pages/ResultsPage.jsx` `EventsSection` + `eventModalContent` + the disruptions cards):** render one source affordance per event, priority:
1. `isHttpUrl(ev.url)` → existing "Tickets" link (unchanged).
2. else `isHttpUrl(ev.source_url)` → a link labelled "More info" opening `ev.source_url`.
3. else → a **"Find online"** link opening a web search for `"<name>" <city>`, built with the existing `googleSearchUrl(query)` from `frontend/src/utils/liveResults.js` (validated by `isHttpUrl`).
Disruptions (`impact: "consider"`) cards also get this (they currently show no link). New i18n keys `results:events.moreInfo` and `results:events.findOnline` in all 7 langs.

**Android (`feature:results` + `core:model`):**
- `core/model` (own `core:` commit): add `@SerialName("source_url") val sourceUrl: String? = null` to `TravelEvent` (`section/Stays.kt`), mirroring `PlaceToSee.infoUrl`. (`raw` already captures it losslessly, but a first-class field gives clean parity access.)
- `feature/results/.../sections/info/EventsParts.kt` `EventCard` + `eventDetail`: real link = `event.url ?: event.sourceUrl` via `BookingLinkButton`; else a "Find online" link via existing `LiveLinks.googleSearchUrl(name + " " + city)` gated by `safeWebUri`. City = existing `destination` value.
- New string `events_find_online` (+ `events_find_online_a11y`) **hand-added** in `values/` (English) and each of `values-es/-de/-fr/-hi/-zh/-bn` `strings_info.xml` (self-contained; no web-sync, no `web.sha` bump, no cross-repo ordering). Never hand-edit generated `strings_web.xml`.
- Tests: `InfoSectionsUiTest.kt` (+ `InfoTestSupport.kt` fixture), `ItemDetailAboutTest.kt`, and a `core/model` decode test for the new field.

## Deploy safety (independent SPA / backend / Android)

- Backend `source_url`: additive → old SPA ignores it; new SPA/Android prefer it.
- Web "Find online" fallback: backend-independent → closes the gap immediately, even before the backend ships `source_url`.
- Android: `url`/`raw` already lossless; the new `sourceUrl` field + fallback are additive. All three ship in any order.

## What's left to the builder

- Exact wording of the "More info" (source_url) and "Find online" labels across languages (keep the search label visibly distinct from a real source, per the hybrid decision). *My call: web `events.moreInfo` = "More info", `events.findOnline` = "Find online"; Android mirrors.*
- Whether Android reads `sourceUrl` as a first-class field vs. `raw`. *My call: add the field (clean parity, matches `PlaceToSee`).*
