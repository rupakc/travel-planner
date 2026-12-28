# Watch-button removal + event linked-sources — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Remove the duplicate alerts2 one-tap "Watch price" (QuickWatch) eye-pill (keep the bell) across Flights/Hotels/Activities/My Plan on web; give every "What's On" event a linked source on web + Android.

**Architecture:** Web deletes the QuickWatch components and their usages, fixing one orphaned surface in `PlanViewModal`. Backend attaches a verifier-found `source_url` to url-less events during the existing verification pass (no new network). All clients prefer a real page (`url` → `source_url`) and otherwise show a labelled "Find online" web-search link. Android already has a single bell (no removal) and gains the event fallback + a `source_url` model field.

**Tech Stack:** FastAPI/Python 3.12 + pytest (backend); React 18/Vite + vitest + i18next (web); Kotlin/Compose + Robolectric (Android).

**Spec:** `docs/superpowers/specs/2026-12-28-watch-button-and-event-sources-design.md` (read it; it carries the rationale, the deploy-safety argument, and the builder-check corrections).

## Global Constraints

- Never invent data: `source_url` only from a **passing `web_search`** verifier (http(s), `not is_search_url`); the "Find online" link is a labelled search, never presented as a confirmed source.
- Independent deploys: backend `source_url` is additive/optional (old SPA ignores it); the web "Find online" fallback must work against the old backend (no `source_url`); Android additive. No endpoint/field/semantic removed or renamed.
- No latency / SLA regression: backend attach rides the existing verification pass, adds no model/network call, never touches `mark_pending`/first paint; client fallbacks are pure/local.
- `source_url` (not `info_url`): `_item_url("events")` must **not** read it (it reads `url`,`info_url`), so it never feeds back into re-verification.
- i18n: new web keys in all 7 langs (`en es de fr hi zh bn`; `catalog.test.js` enforces parity). Android `events_find_online` (+ `_a11y`) hand-added in `values/` + `values-es/-de/-fr/-hi/-zh/-bn` `strings_info.xml`; never hand-edit generated `strings_web.xml`.
- Keep: `services/alertsApi.js` `quickWatch` (WatchSuggestions uses it), the `quickWatch` i18n namespace `prices.*` keys + registration, `alert_quick_watch` telemetry registry entry + its backend test fixture.
- Commit messages end with the session attribution lines; no model identifier anywhere in repo artifacts except those lines.

## Review Focus

- **Event already has a model `url`** → backend must NOT set `source_url` (guard `not _item_url`), and the web/Android card must show the real "Tickets"/real link, never the search fallback. → Task 1 test (url present ⇒ no source_url); Task 3 test (ev.url ⇒ Tickets); Task 6 test.
- **`web_search` did not pass / verification OFF** → no `source_url` → every client still shows a working "Find online" link (never an empty/`#`/`undefined` href). → Task 1 test (no pass ⇒ no key); Task 3 test (no url, no source_url ⇒ Find online href is a valid https search URL); Task 6 test.
- **`PlanViewModal` after QuickWatch removal** → hotel and activity sections still render a watch control (the orphan fix). → Task 2 test (PlanViewModal renders `alerts.watch-hotel` + `alerts.watch-activity`).
- **Disruption events (`impact: "consider"`)** also get a source link (they had none). → Task 3 test asserts a link on a disruption card.
- **i18n parity** — new keys exist in all 7 web locales and Android locales. → `catalog.test.js` (web, existing gate); Android `lintLocalDebug` MissingTranslation (existing gate); Task 3/Task 6 add the keys.

---

## Task 1: Backend — attach `source_url` to url-less events (repo: travel-planner)

**Files:**
- Modify: `backend/app/services/item_verification.py` (`_run`, the non-flight per-item combine loop, right after `item["verification"] = ver`, ~line 1073)
- Test: `backend/tests/test_item_verification.py`

**Interfaces:**
- Produces: event item dicts may carry an additive `source_url: str` (http(s), non-search) when the event had no `url`/`info_url` and `web_search` passed.

- [ ] **Step 1 — failing tests** in `test_item_verification.py` (reuse the `Stub`/`_run` harness):
  - `test_url_less_event_gets_source_url_from_web_search_pass`: event with no `url`; stub so `web_search` passes with a reputable found page `https://host.example/e` (two distinct sites → verified) → asserts `item["source_url"] == "https://host.example/e"`.
  - `test_event_with_model_url_keeps_no_source_url`: event WITH `url` → asserts `"source_url" not in item` (guard holds; existing `url` wins).
  - `test_event_without_web_search_pass_gets_no_source_url`: event, no url, web_search did not pass (AI/snippets only) → asserts `"source_url" not in item`.
  - `test_source_url_is_never_a_search_url`: web_search "pass" url is a google search URL → asserts `"source_url" not in item`.
- [ ] **Step 2 — run, verify FAIL**: `…/venv/bin/python -m pytest backend/tests/test_item_verification.py -k source_url -v` → FAIL.
- [ ] **Step 3 — implement**: after `item["verification"] = ver`, add (events only):
  ```python
  if section == "events" and u is not None and not _item_url("events", item):
      web = u.verifiers.get("web_search") or {}
      cand = web.get("url") if web.get("status") == "pass" else None
      if isinstance(cand, str) and cand.startswith(("http://", "https://")) and not is_search_url(cand):
          item["source_url"] = cand
  ```
- [ ] **Step 4 — run, verify PASS** (the `-k source_url` set) and the full file: `… -m pytest backend/tests/test_item_verification.py -q`.
- [ ] **Step 5 — commit** (`git add -- backend/app/services/item_verification.py backend/tests/test_item_verification.py`).

## Task 2: Web — remove the QuickWatch eye-pill + fix the PlanViewModal orphan (repo: travel-planner)

**Files:**
- Delete: `frontend/src/components/alerts2/QuickWatchFor.jsx`, `frontend/src/components/alerts2/QuickWatchButton.jsx`, `frontend/src/components/alerts2/QuickWatchButton.test.jsx`
- Modify: `frontend/src/pages/ResultsPage.jsx` (import 92; usages 1064, 1299, 3628, 3673, 3695, 5677), `frontend/src/pages/ChatPage.jsx` (import 38; usages 840, 857, 874), `frontend/src/components/PlanViewModal.jsx` (import 14; usages 259, 260, 321, 350 + orphan fix)
- Test: `frontend/src/pages/ResultsPage.quickWatch.test.jsx`, `frontend/src/pages/ChatPage.quickWatch.test.jsx`, `frontend/src/components/PlanViewModal.test.jsx` (new or existing)

**Interfaces:**
- Consumes: classic bells `WatchHotelButton`, `WatchActivityButton` (from `../components/alerts/…` / `./alerts/…`), already imported in ResultsPage/ChatPage; **added** to PlanViewModal.
- Produces: no QuickWatch usage remains; every surface keeps a classic bell.

- [ ] **Step 1 — failing test**: in `PlanViewModal.test.jsx`, render a modal with a plan that has a selected hotel + activity (live-prices caps on, signed in) → assert `getByTestId('alerts.watch-hotel')` and `alerts.watch-activity` present, and `queryByTestId('quick-watch')` is null. Update `ResultsPage.quickWatch.test.jsx` / `ChatPage.quickWatch.test.jsx`: drop the QuickWatch-spec assertions; keep the "suggestions after save" (`WatchSuggestions`) assertions; add that `quick-watch` is absent and the classic bell present on the relevant surfaces.
- [ ] **Step 2 — run, verify FAIL** (PlanViewModal has no hotel/activity bell yet): `… vitest run src/components/PlanViewModal.test.jsx`.
- [ ] **Step 3 — implement**: delete the three alerts2 files; remove each QuickWatch import+usage listed above; in `PlanViewModal.jsx` import `WatchHotelButton` + `WatchActivityButton` and render `WatchHotelButton` in the hotel section (~321, `searchData={sd}` is in scope) and `WatchActivityButton` in the activity section (~350, **inside** the existing `ActivityTripContext.Provider`). Leave `alertsApi.quickWatch`, the `quickWatch` namespace, and the telemetry registry entry untouched.
- [ ] **Step 4 — run, verify PASS**: the three test files + `npx eslint src/ --max-warnings 0` (no unused imports).
- [ ] **Step 5 — commit**.

## Task 3: Web — linked source on every event (repo: travel-planner)

**Files:**
- Modify: `frontend/src/pages/ResultsPage.jsx` (`EventsSection` highlight cards ~1621–1630, the disruptions cards ~1635+, and `eventModalContent`), reusing `googleSearchUrl` from `frontend/src/utils/liveResults.js`
- Modify: `frontend/src/i18n/locales/{en,es,de,fr,hi,zh,bn}/results.json` (new keys `events.moreInfo`, `events.findOnline`)
- Test: `frontend/src/pages/ResultsPage.itemCards.test.jsx` (or the events-focused test)

**Interfaces:**
- Consumes: `isHttpUrl` (ResultsPage:304), `googleSearchUrl(query)` (liveResults.js:50), event fields `url`, `source_url`, `name`, `city`.
- Produces: a single source affordance per event card + detail modal.

- [ ] **Step 1 — failing tests**: in the events test — (a) event with `url` → renders "Tickets" link to that url, no "Find online"; (b) event with no `url` but `source_url` → renders "More info" link to `source_url`; (c) event with neither → renders "Find online" link whose href is `googleSearchUrl` output (starts `https://www.google.com/search?q=`); (d) a disruption (`impact:"consider"`) event with no url → renders a "Find online" link.
- [ ] **Step 2 — run, verify FAIL**.
- [ ] **Step 3 — implement**: a small local helper `eventSource(ev)` → `{href, labelKey}`: `ev.url`→`detail.tickets`; else `ev.source_url`→`events.moreInfo`; else `googleSearchUrl('"'+ev.name+'" '+(ev.city||destination||''))`→`events.findOnline`. Render it in the highlight card link row, the disruptions card, and `eventModalContent`. Add `events.moreInfo` = "More info" / `events.findOnline` = "Find online" to en, then translate into es/de/fr/hi/zh/bn.
- [ ] **Step 4 — run, verify PASS**: events test + `src/i18n/catalog.test.js` (parity) + eslint.
- [ ] **Step 5 — commit**.

## Task 4: Web — parity doc (repo: travel-planner)

**Files:** Modify `docs/Feature-Parity.md`.
- [ ] **Step 1**: add/adjust the "What's On source link" row (web ✓, Android ✓) and note the single watch control. **Step 2**: `mkdocs build --strict` if docs CI runs it; else visual check. **Step 3**: commit.

## Task 5: Android — `sourceUrl` field on `TravelEvent` (repo: travel-planner-android, own `core:` commit)

**Files:**
- Modify: `core/model/src/main/kotlin/.../section/Stays.kt` (`TravelEvent`)
- Test: `core/model/src/test/.../section/…DecodeTest.kt` (pattern of existing decode tests)

**Interfaces:**
- Produces: `TravelEvent.sourceUrl: String?` (`@SerialName("source_url")`), additive; `raw` still lossless.

- [ ] **Step 1 — failing test**: decode an events JSON payload with `"source_url":"https://host/e"` → `event.sourceUrl == "https://host/e"`; a payload without it → `sourceUrl == null`.
- [ ] **Step 2 — run, verify FAIL**: `./gradlew :core:model:testLocalDebugUnitTest --tests '*…Event*'`.
- [ ] **Step 3 — implement**: add `@SerialName("source_url") val sourceUrl: String? = null` to `TravelEvent`, mirroring `PlaceToSee.infoUrl`; keep `RawBacked` intact.
- [ ] **Step 4 — run, verify PASS**.
- [ ] **Step 5 — commit** titled `core: add source_url to TravelEvent`.

## Task 6: Android — event source link fallback + strings (repo: travel-planner-android)

**Files:**
- Modify: `feature/results/.../sections/info/EventsParts.kt` (`EventCard` link row + `eventDetail` bookingUrl)
- Modify: `feature/results/src/main/res/values/strings_info.xml` + `values-es/-de/-fr/-hi/-zh/-bn/strings_info.xml` (add `events_find_online`, `events_find_online_a11y`)
- Test: `feature/results/src/test/.../sections/info/InfoSectionsUiTest.kt` (+ `InfoTestSupport.kt` fixture), `feature/results/src/test/.../ui/ItemDetailAboutTest.kt`

**Interfaces:**
- Consumes: `LiveLinks.googleSearchUrl` + `safeWebUri` (core:domain), `TravelEvent.url`/`sourceUrl`, existing `BookingLinkButton`.

- [ ] **Step 1 — failing test** (Robolectric/Compose): event with no `url`/`sourceUrl` → the card shows a "Find online" link (new string) that opens a `googleSearchUrl`; event with `url` → opens the real url; event with only `sourceUrl` → opens it.
- [ ] **Step 2 — run, verify FAIL**: `./gradlew :feature:results:testLocalDebugUnitTest --tests '*InfoSections*'`.
- [ ] **Step 3 — implement**: in `EventCard`/`eventDetail`, `val real = safeWebUri(event.url) ?: safeWebUri(event.sourceUrl)`; if `real != null` → `BookingLinkButton(real, …)`; else render a link with label `events_find_online` opening `googleSearchUrl(event.name + " " + (destination ?: ""))`. Add English + hand-translated strings in all 7 locale `strings_info.xml` (not `strings_web.xml`).
- [ ] **Step 4 — run, verify PASS**: the test + `./gradlew :feature:results:lintLocalDebug` (MissingTranslation).
- [ ] **Step 5 — commit**.

## Task 7: Android — decision log + parity (repo: travel-planner-android)

**Files:** `MEMORY.md` (one line: client-side "Find online" fallback for events + `source_url` field), `docs/` parity page if present.
- [ ] Add the line; commit.

---

## Execution

Repo A (Tasks 1–4) and repo B (Tasks 5–7) are independent and ship as two PRs. Within repo A, Tasks 2 and 3 share `ResultsPage.jsx` → sequential. Android (repo B) runs in parallel in its own worktree. Each repo's branch gets a fresh-eyes whole-branch review (elephant-goldfish) before its PR and merge.
