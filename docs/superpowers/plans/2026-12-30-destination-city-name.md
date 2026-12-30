# Destination city-name-as-is — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: superpowers:executing-plans (inline TDD). Steps use `- [ ]`.

**Goal:** The traveller's typed destination **city** is what every content section searches; the mapped airport/station is used only in transport & flights, and the Search form shows the city.

**Architecture:** Leverage the existing `TravelSearchRequest.destination` (city, read by all content agents) vs `destination_iata` (codes, read by flights/transport) split. Surface selectable **city rows** in the autocomplete (opt-in param, backward-compatible), and have the picker emit the city string; the backend already derives the airport.

**Tech Stack:** FastAPI + SQLite (`search_airports`/`_autocomplete_places`), React (`AirportSearch`).

**Spec:** `docs/superpowers/specs/2026-12-30-destination-city-name-design.md`

## Global Constraints
- Zero regression; additive, backward-compatible across the independent SPA/backend deploy.
- `/api/airports/search` **byte-identical** without the new `include=places` param.
- Never invent data: a city row's airports come from the place's real linked codes.
- New UI strings in all 7 locales. Commit trailers per session rules.

## Review Focus
- `include=places` absent → `/airports/search` unchanged (old SPA safe). Test in Task 1.
- Explicit airport pick still emits the code (no metro re-derivation). Test in Task 3.
- A city destination keeps `destination` verbatim and derives `destination_iata`. Test in Task 2.
- Multi-city stop as a city still re-resolves to a code for flight legs. Test in Task 2.
- A content-agent prompt built from a city destination searches the city, not the airport. Test in Task 2.

---

### Task 1: Backend — selectable city rows in the autocomplete

**Files:** Modify `backend/app/db/database.py` (`search_airports`, helper off `_autocomplete_places`), `backend/app/api/routes/airports.py`; Test `backend/tests/test_airport_search.py` (+ `backend/tests/test_airports_resolve.py` sibling for the route if cleaner).

**Interfaces:**
- Produces: `search_airports(query, limit=10, include_places=False) -> list[dict]`. With `include_places=True` the list also contains `{"kind":"city","name","country","country_code","admin1","airports":[...]}` rows (no `iata_code`), city rows ranked ahead of their own airport rows for an exact/prefix town match. Default `False` → identical output to today.
- Route: `GET /api/airports/search?q=&limit=&include=places` passes `include_places=("places" in include)`.

- [ ] **Step 1 (RED):** `test_search_airports_surfaces_the_typed_town_as_a_city_row` — `search_airports("Hoi An", include_places=True)` contains a row with `kind=="city"`, `name` matching /Hoi An/i, `country_code=="VN"`, `"DAD" in airports`, and no `iata_code`.
- [ ] **Step 2 (RED):** `test_search_airports_unchanged_without_include_places` — `search_airports("Hoi An")` has only `kind=="airport"` rows (no `kind=="city"`), equal to the pre-change output (characterize current rows).
- [ ] **Step 3 (RED, route):** `test_airport_search_include_places_param` — `GET /api/airports/search?q=Hoi%20An&include=places` returns a city row; without the param, none.
- [ ] **Step 4:** Run the three → fail (no city rows / unknown kwarg).
- [ ] **Step 5 (GREEN):** Add a `_autocomplete_city_rows(conn, folded)` helper (or extend `_autocomplete_places` to also return the matched place records) building city rows from `p.name/country/country_code/admin1/airports`; wire `include_places` into `search_airports` (append ranked city rows) and the route. Keep the default path untouched.
- [ ] **Step 6:** Run Task-1 tests → pass; run `test_airport_search.py test_airports_resolve.py` → green.
- [ ] **Step 7:** ruff format+check; commit.

### Task 2: Backend — lock the content=city / transport=code split

**Files:** Test-only unless a gap is found: `backend/tests/test_request_limits.py` (or a new `test_destination_city.py`), reusing search-route/agent-prompt harnesses.

**Interfaces:** Consumes Task 1 nothing; characterizes `resolve_iata_codes` + agent prompts.

- [ ] **Step 1 (RED/characterize):** `test_typed_city_destination_is_preserved_and_airport_derived` — `TravelSearchRequest(origin="NYC", destination="Hoi An, Vietnam", …)` → `request.destination == "Hoi An, Vietnam"` and `request.destination_iata == "DAD"`.
- [ ] **Step 2 (RED):** `test_content_agent_prompt_uses_the_typed_city` — build the hotels agent user prompt for that request; assert it contains "Hoi An" and NOT "Da Nang". (Use the agent's prompt-builder directly; no network.)
- [ ] **Step 3 (RED):** `test_flight_path_uses_the_derived_airport_code` — the flights booking-link/serp path for that request uses "DAD" (via `destination_iata`), not the city string.
- [ ] **Step 4 (RED):** `test_multi_city_stop_city_resolves_to_code_for_legs` — a stop given as a city string still yields its IATA via the flight-leg resolver.
- [ ] **Step 5:** Run → any failure is a real gap; fix minimally in `request.py`/the offending agent (expected: all pass already → these become regression guards). Run the full targeted set.
- [ ] **Step 6:** ruff; commit (tests, + any fix).

### Task 3: Frontend — pick the city, show the city

**Files:** Modify `frontend/src/components/ui/AirportSearch.jsx`, `frontend/src/services/api.js` (search call adds `include=places`), locale strings if any new label; Test `frontend/src/components/ui/AirportSearch.test.jsx` (+ a SearchPage integration assertion if one exists).

**Interfaces:** Consumes Task 1's city rows.

- [ ] **Step 1 (RED):** `emits the city string when a city row is picked` — mock search returning a `kind:"city"` Hoi An row; selecting it calls `onChange` with the city string (e.g. "Hoi An, Vietnam") and shows the city in the field.
- [ ] **Step 2 (RED):** `still emits the IATA code when an airport row is picked` — selecting a `kind:"airport"` row emits the code (unchanged).
- [ ] **Step 3 (RED):** `degrades gracefully when the backend returns no city rows` — airport-only response behaves exactly as today.
- [ ] **Step 4:** Run → fail.
- [ ] **Step 5 (GREEN):** `api.js` adds `include=places`; `AirportSearch` renders city rows first with a "nearest airport" sublabel; `handleSelect` branches on `row.kind`. All new strings in 7 locales.
- [ ] **Step 6:** Run Task-3 tests + `AirportSearch.test.jsx` + any SearchPage test → green; eslint; i18n `catalog.test.js` green.
- [ ] **Step 7:** commit.

### Task 4: Docs & parity

**Files:** `docs/Feature-Parity.md`, `docs/superpowers/specs/...` already written.

- [ ] Update Feature-Parity with the "destination = typed city for content; airport/station for transport" row (web ✅, Android/iOS ⏳ to mirror). Commit.

---

## Final review
Fresh Opus whole-branch reviewer against the Review Focus; then E2E via the
`verify`/`run` skill (search "Hoi An": content sections name Hoi An;
transport/flights name Da Nang/DAD); fix Critical/Important by TDD; merge.
