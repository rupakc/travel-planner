# Gastronomy Section Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: superpowers:executing-plans (inline) with TDD. Steps use checkbox syntax.

**Goal:** Add a new "Gastronomy" section to the Discover tab (restaurants, dining, local food, street food, markets, must-try dishes, Michelin, delivery apps), powered by a new Phase-1 parallel `gastronomy` backend agent, with full web + Android + mobile-web parity.

**Architecture:** New `gastronomy` specialist agent runs in Phase 1 (parallel, 240s ceiling, NOT on the itinerary critical path), streamed as section key `gastronomy`. It reuses the existing shopping/activities plumbing: URL enrichment (Serper), hero images, per-item verification, budget-fit. Web builds `GastronomySection` from `PlacesToSeeSection` + `SimSection` (sub-blocks) + `ItemDetailModal` (Must-Try). Android adds `SectionId.GASTRONOMY` through every exhaustive registry point.

**Tech Stack:** FastAPI/Python (backend), React/Vite/Tailwind (web), Kotlin/Compose/Material3 (Android).

**Spec:** the user's message of 2026-12-28 (13 numbered instructions). This plan is its argument; rulings below resolve ambiguities.

## Global Constraints (from CONSTITUTION.md + CLAUDE.md)

- **Never invent data.** Ratings/reviews/`source` are nulled by the server and filled only by enrichment; the model never writes URLs — the server builds them. Every item/line links a source.
- **Web↔Android parity.** Every client-visible feature is implemented on both; `docs/Feature-Parity.md` updated.
- **No latency regression.** Gastronomy runs in Phase 1 parallel only; nothing downstream depends on it.
- **Independent SPA/backend deploy.** Additive only: new fields optional; old SPA ignores `gastronomy`; new SPA tolerates a backend that omits it.
- **New UI strings in all 7 languages** (en es de fr hi zh bn).
- **Attribution trailers** on every commit/PR (Co-Authored-By + Claude-Session; PR body footer). No model identifier anywhere else.

## Shared item JSON contract (the interface all three surfaces consume)

Section payload streamed as `type: "gastronomy"`:
```
{
  "results": [Eatery, ...],            // restaurants / fine dining / chains / street-food stalls
  "street_food_markets": [Market, ...],
  "must_try_dishes": [Dish, ...],      // must-try local dishes + exotic foods
  "delivery_apps": [DeliveryApp, ...],
  "error": null,
  "verification": {...}                // section-level, server-attached
}
```
- **Eatery:** `name, kind (restaurant|fine_dining|local_chain|international_chain|street_food), cuisine, description, neighbourhood, address, city, dietary (list), calorie_level (high|medium|low), price_tier ($..$$$$) and/or price_note, rating(null→srv), review_count(null→srv), must_try (list), michelin_stars (int|null), world_renowned (bool), hidden_gem (bool), exotic (bool), carbon_level (low|medium|high), highlights (list), why_eat, about, opening_hours, best_time, info_url(null→srv), maps_url(null→srv), reservation_url(null→srv), image(srv), verification(srv)`
- **Market:** `name, description, location/address, city, hours, specialties (list), info_url(srv), maps_url(srv), image(srv)`
- **Dish:** `name, description, where_to_try, dietary, calorie_level, carbon_level, exotic (bool)`
- **DeliveryApp:** `name, description, coverage_note, website_url, ios_url, android_url, info_url` — links from a curated server-side registry; unknown apps get a Google-search `info_url`.

## Rulings (decisions on spec ambiguities)

- **R1 — per-item carbon = qualitative `carbon_level` (low/medium/high), not grams.** Grams cannot be grounded for a restaurant; a labelled qualitative band respects never-invent-data. Cost if wrong: less precise than flights' grams, but honest.
- **R2 — delivery-app links come from a curated server-side registry** (`services/delivery_apps.py`: major apps → official website + iOS/Android store URLs). The agent only *names* apps operating in the destination; the server attaches verified links; unknown apps get a Google-search `info_url`. Mirrors the static-table + server-builds-links conventions. Cost if wrong: a less-known regional app shows a search link instead of a direct store link.
- **R3 — ratings/reviews/source nulled by server, enrichment-filled** (same as shopping/places). Cost if wrong: none; matches repo rule.
- **R4 — Michelin/world-renowned renders as a conditional sub-block, hidden when empty** (spec 4.5).
- **R5 — Android `GASTRONOMY` is a normal (non-optional) Discover section** for web parity (shows a loading skeleton); the `SectionId.CORE.size` / ordering test assertions are updated accordingly.
- **R6 — budget alignment via `budget_fit` ("activity" judge kind); carbon alignment via a prompt bias keyed on `carbon_band`; taste/interests via `taste_context` + `interests`** (all already on the request).
- **R7 — add `POST /api/gastronomy`** (light_ai bucket) for parity/refetch, following `activities.py`.
- **R8 — street-food markets, must-try dishes, delivery apps, Michelin are additive top-level fields** on the payload, rendered as sub-blocks (web: SimSection pattern; Android: GettingAroundBody pattern).

## Tasks

### Task 1 (backend): `gastronomy` agent + definition + server link/registry helpers
Files: CREATE `.agents/gastronomy.md`, `backend/app/agents/gastronomy_agent.py`, `backend/app/services/delivery_apps.py`; Test `backend/tests/test_gastronomy_agent.py`, `backend/tests/test_delivery_apps.py`.
TDD: agent nulls AI ratings/URLs; builds maps_url/info_url; delivery registry attaches known links + google fallback; enrich no-op without Serper.

### Task 2 (backend): orchestrator + services wiring
Files: MODIFY `orchestrator.py` (import, `__init__`, `_ENRICH_PENDING`, `_ITEM_VERIFY_SECTIONS`, phase1 announce list, `phase1_agents`, sync `run()` gather+unpack+out), `item_images.py` (IMAGE_SECTIONS + _URL_FIELDS), `item_verification.py` (SECTIONS + _item_url), `verification.py` (verify_section listings branch), `budget_fit.py` (SECTIONS + rule), `schemas/travel.py` (response field).
TDD: a wiring test asserts orchestrator instantiates/streams gastronomy; verify_section("gastronomy") returns a level with estimate wording.

### Task 3 (backend): `POST /api/gastronomy` route
Files: CREATE `backend/app/api/routes/gastronomy.py`; MODIFY `main.py` (import + include_router light_ai), `routes/item_images.py` (Literal adds gastronomy).
TDD: route returns results + verification; rate-limit bucket wired.

### Task 4 (web): GastronomySection + modal + sub-blocks
Files: MODIFY `frontend/src/pages/ResultsPage.jsx` (AGENT_CONFIG+Utensils import, AGENT_ORDER, WORKSPACE_GROUPS.discover, LOADING_AGENTS, initial statuses, renderSectionCard, new `GastronomySection`, `gastronomyModalContent`, handleSelect/handleRemoveSelection, My-Plan drawer block), `components/ItemDetailModal.jsx` (restaurant kind icon).
TDD: `ResultsPage.gastronomy.test.jsx` — cards render pills (cuisine/dietary/calorie/carbon/price/rating), +Add, View Details, Must-Try bullets in modal, conditional Michelin block, delivery-apps links.

### Task 5 (web): selections + i18n + plan helpers
Files: MODIFY `frontend/src/utils/planHelpers.js` (EMPTY_SELECTIONS, PLAN_LIST_FIELDS, countSelections), 7× `frontend/src/i18n/locales/<lang>/results.json`.
TDD: `planHelpers.test.js` counts gastronomy; `catalog.test.js` parity stays green.

### Task 6 (android): models + decoder + SectionId
Files: CREATE `core/model/.../section/Gastronomy.kt`; MODIFY `SectionId.kt`, `SectionDecoder.kt`; Test CREATE `core/model/.../section/GastronomyDecodeTest.kt`.

### Task 7 (android): UI section + registry/when points + strings + plan
Files: CREATE `feature/results/.../sections/GastronomySection.kt`; MODIFY the full exhaustive-`when` checklist (SectionScaffold titleRes, ItemHero category, ItemVerificationBadge kind, SectionAccent, ResultsSection, SectionRegistry loadingMessages+SectionContent, WorkspaceTab.Discover, ResultsTextFilter, ResultsStateBuilder.encode, PlanItem+PlanSelectionRules+PlanSelections); 7× locales (core/ui section_gastronomy + feature/results detail_*/gastronomy_*); update tests asserting SectionId.CORE.size / entries / ordering.
Test: mirror `InfoSectionsUiTest`, `ItemDetailAboutTest`, update `ResultsWorkspaceTest`/`ResultsViewModelTest`.

### Task 8: docs
Files: MODIFY `docs/Feature-Parity.md` (new Gastronomy rows, web ✅ android ✅ iOS ⏳), `docs/API-Reference.md` (POST /api/gastronomy), `MEMORY.md` (android).

## Review Focus (inputs the tests must exercise)
- Empty/missing gastronomy payload → section shows graceful empty state, no crash (old-backend tolerance).
- Michelin block hidden when no michelin items; delivery_apps empty → block hidden.
- Item with only AI rating → server nulls it, no fake rating pill.
- Multi-city: items ordered by city.
- Mobile width: one-column grid, pills wrap, modal is bottom-sheet.
- Android: section hidden-until-data vs loading parity; no non-exhaustive `when`.
