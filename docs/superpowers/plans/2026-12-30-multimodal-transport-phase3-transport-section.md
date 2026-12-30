# Multimodal Transport — Phase 3: Transport agent & "How to get there" section Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a new `transport` specialist agent and a "How to get there" Results section that compares intercity ground options (train/bus/car + mixed) per leg — estimate-first (labelled), with a SerpAPI mapping coded but inert without a key — shown only when the traveller selects ground transport modes. Purely additive: the default (flights-only) path is byte-for-byte unchanged.

**Architecture:** A `TransportAgent(ToolAgent, _URLSearchMixin)` loaded from `.agents/transport.md`, wired into the orchestrator **only when `request.transport_modes` contains a non-flight mode**. Phase-0 emits a static seed (nearest stations per mode per leg, from the committed station layer — pure, no network). Phase-1 produces real routes via `services/serp_transit.py` (SerpAPI `google_maps_directions`) when a key is present, else labelled AI estimates — mirroring the flights SerpAPI→AI pattern. Per-leg CO₂e comes from `carbon_factors.json` ground factors. A new `POST /api/transport` route mirrors `/api/getting-around`. Web renders a `TransportSection`; `getting_around` is left untouched (its intercity scope stays this phase to avoid a default-path content regression — narrowing is deferred).

**Tech Stack:** Python 3.12 / FastAPI / Pydantic v2 (backend); React 18 / Vite (web); i18next (7 locales). SerpAPI via httpx (same client pattern as `serp_flights.py`).

**Spec:** `docs/superpowers/specs/2026-12-30-multimodal-transport-design.md` (APPROVED; §5.5, §5.6, §5.7, §6 Phase 3).

## Global Constraints

- **ZERO regressions / ZERO breaking changes.** When `transport_modes` is unset/default (or contains only `flight`), the orchestrator MUST NOT launch the transport agent or emit a `transport` section, and every existing flow — section order, `done` event, search cache key — behaves byte-for-byte as today. The transport path activates ONLY when `transport_modes` contains a ground mode (`train`/`bus`/`car`).
- **Never-invent-data (CONSTITUTION §3).** Estimated durations/prices are labelled estimates (`basis: "estimate"`, copy prefixed `≈`/"estimated"/"typical"); a real SerpAPI option is `basis: "live"`. The model NEVER writes a `booking_url` (strip at source; real links only via enrichment). No "Verified" badge on estimated/derived data.
- **Additive, backward-compatible across independent SPA/backend deploy.** New section type `transport`, new route, new config consumption only. Older SPA ignores a `transport` section it doesn't render; older backend simply never sends one (web gates on `features.multimodal_transport`, already shipped).
- **`getting_around` is NOT narrowed in this phase** (deferred) — avoids stripping intercity info from the default path.
- **D1 flight-suppression / ground-feeding of dependent flows is OUT of scope** (Phase 4). In Phase 3 flights still run and show even when ground modes are also selected; the transport section is purely additive alongside.
- Money semantics via existing rules: AI/estimated fare = per person; a live fare = party total (`live_fare`); label per `utils/fareLabel.js`. The transport section marks every price's `basis` and `per`.
- Rate limit: `/api/transport` uses the `light_ai` bucket.
- Commit trailers on every commit; tests stub the LLM (conftest) and never hit the network.

## Review Focus

1. **Default path unchanged** — a search with `transport_modes` unset (or `["flight"]` only) launches no transport agent, emits no `transport` section, and leaves section order + `done` + cache key identical to today. (Task 5 test: stream a default request, assert no `transport` type ever emitted and the agent set is exactly today's.)
2. **Gating on ground modes** — `["flight","train"]` launches transport (covers train, not flight); `["flight"]` does not; `["car"]` does. (Task 5 test: parametrized over mode sets.)
3. **SerpAPI inert without key + AI fallback** — no `serpapi_key` → `serp_transit.search` never called / returns `[]`, agent falls to labelled AI estimates; a stubbed SerpAPI hit yields `basis:"live"`; a SerpAPI error falls back without raising. (Task 2 tests.)
4. **No model-written booking URLs / unlabelled prices** — every option returned has `booking_url: null` pre-enrichment and a `price.basis` in {`estimate`,`live`}; estimates carry the `≈`/"estimated" copy. (Task 1 + Task 2 tests.)
5. **Static seed never network/crash on unseeded or airport-less input** — `get_static_transport` returns a well-formed seed (or empty legs) for a place with no nearby station, never raises, no network. (Task 3 test.)

---

## Task 1: `TransportAgent` + `.agents/transport.md` (AI-estimate core)

**Files:**
- Create: `.agents/transport.md` (frontmatter `name: transport`, `description:`; body = system prompt: compare intercity ground options per leg, strict JSON, labelled estimates, never write booking URLs).
- Create: `backend/app/agents/transport_agent.py`
- Test: `backend/tests/test_transport.py`

**Interfaces:**
- Produces: `class TransportAgent(ToolAgent, _URLSearchMixin)` with `async def run(self, request: TravelSearchRequest) -> dict`. Result dict (additive contract the web section consumes):
  ```
  {
    "modes": ["train","bus","car"],              # ground modes covered (from request, minus flight)
    "legs": [ { "from": str, "to": str,
                "options": [ { "mode": "train|bus|car|mixed", "summary": str,
                               "duration": str, "duration_minutes": int|None, "transfers": int,
                               "segments": [ {mode, from, to, operator, duration} ],  # mixed/multi-leg
                               "operators": [str],
                               "price": {"amount": num|None, "currency": str, "basis": "estimate|live", "per": "person|party"},
                               "carbon_kg": num|None, "carbon_basis": "factor|estimate|None",
                               "booking_url": None, "source": "estimate|live|static" } ],
                "access_points": {} } ],          # filled by Task 3 seed; {} here
    "notes": str, "source": "ai"
  }
  ```
- `run` builds a prompt from `request.destination`, `request.origin`, stops (`request.destinations`), `request.traveler_context`, `budget_line(request)`, and the ground modes (`[m for m in (request.transport_modes or []) if m != "flight"]`); calls `self.execute(prompt, **locale_kw(request))`; then `_strip_booking_urls(data)` (set every option `booking_url=None`) and `_label_estimates(data)` (ensure each `price.basis` defaults to `"estimate"`, `source` default `"estimate"`). Returns `data`.
- `_enrich_urls(self, data)` override: for each leg option, deterministic/real "More info" link by operator name + leg (mirror getting_around's `_search_url`), never trusting a model URL.

- [ ] **Step 1: Write failing tests** in `test_transport.py`:
  - `test_run_covers_requested_ground_modes`: stub `execute` (via conftest LLM stub returning a canned JSON) ; assert `data["modes"] == ["train","bus"]` for `transport_modes=["flight","train","bus"]` (flight dropped).
  - `test_every_option_has_null_booking_url_pre_enrichment`: assert all options' `booking_url is None`.
  - `test_prices_are_labelled`: every option `price["basis"] in {"estimate","live"}`.
  - `test_agent_markdown_loads`: `load_agent_definition(AGENTS_DIR, "transport")` returns a definition with non-empty prompt.
- [ ] **Step 2: Run tests, verify they fail** — `cd backend && python3 -m pytest tests/test_transport.py -q` → fail (module/agent missing).
- [ ] **Step 3: Implement** `.agents/transport.md` + `TransportAgent` per the interface above.
- [ ] **Step 4: Run tests, verify pass.**
- [ ] **Step 5: Commit** (`feat(transport): TransportAgent + .agents/transport.md (Phase 3 Task 1)`).

## Task 2: `services/serp_transit.py` + live-first/AI-fallback in `TransportAgent`

**Files:**
- Create: `backend/app/services/serp_transit.py`
- Modify: `backend/app/agents/transport_agent.py` (`_run`/`run` live-first branch)
- Modify: `backend/app/main.py` (register client close in lifespan, beside `_close_serp_client`)
- Test: `backend/tests/test_serp_transit.py`, additions to `test_transport.py`

**Interfaces:**
- Consumes: `settings.serpapi_key` (read by the agent, not the service — mirror `serp_flights`).
- Produces: `async def search(api_key: str, request: TravelSearchRequest, modes: list[str]) -> list[dict]` using `engine=google_maps_directions`, `travel_mode=3` (transit) / `6` (driving for car), one call per leg; maps response → option dicts with `basis:"live"`, `source:"live"`; returns `[]` on no coverage; raises `SerpAPIError` (reuse the class from `serp_flights`) on HTTP/timeout/quota. `_get_client()`/`close_client()` module-globals like `serp_flights`.
- Agent branch (mirror `flights_agent._run` lines ~214-227): `if settings.serpapi_key: try: live = await serp_transit.search(...); if live: merge into legs (basis live) except SerpAPIError: log + fall through`; always also produce AI estimates for legs/modes SerpAPI didn't cover.

- [ ] **Step 1: Write failing tests**:
  - `test_no_key_uses_ai_estimates` (monkeypatch `settings.serpapi_key=""`): `serp_transit.search` not called; all options `basis=="estimate"`.
  - `test_serpapi_hit_marks_live` (stub `serp_transit.search` → one live option): that leg's option has `basis=="live"`, `source=="live"`.
  - `test_serpapi_error_falls_back` (stub raises `SerpAPIError`): no raise; estimates returned.
  - `serp_transit` unit: `test_search_returns_empty_without_coverage`, `test_map_sets_live_basis` (stub `_call`).
- [ ] **Step 2: Run, verify fail.**
- [ ] **Step 3: Implement** `serp_transit.py` + the agent branch + lifespan close.
- [ ] **Step 4: Run, verify pass.**
- [ ] **Step 5: Commit** (`feat(transport): serp_transit SerpAPI mapping + live-first/AI fallback (Phase 3 Task 2)`).

## Task 3: Phase-0 static seed `get_static_transport` (nearest stations per mode per leg)

**Files:**
- Modify: `backend/app/agents/static_results.py` (add `get_static_transport(request) -> dict`)
- Uses: `backend/app/db/places_db.py` `nearest_stations(lat,lng,kind,...)` (Phase 1) + `resolve_place` for leg coordinates.
- Test: `backend/tests/test_transport_static.py`

**Interfaces:**
- Produces: `def get_static_transport(request: TravelSearchRequest) -> dict` → same top-level shape as Task 1 with `source:"static"`, `options: []` per leg, and `access_points` populated: for each requested ground mode, `train`→`nearest_stations(kind="rail")`, `bus`→`kind="bus"`, `car`→`[]` (driving needs no station). Pure: resolves each leg's endpoints via local place data, calls indexed `nearest_stations`; **no network, never raises** (empty access_points when a place has no nearby station or DB unseeded).
- Leg list = consecutive pairs over `[origin, *stops, destination]` (single leg origin→destination when no stops).

- [ ] **Step 1: Write failing tests**:
  - `test_seed_has_access_points_for_rail` (seeded test DB, London→Paris, modes train): `legs[0]["access_points"]["train"]` non-empty, each entry has name/distance_km.
  - `test_seed_airportless_or_unseeded_never_raises`: a place with no station → `access_points` present but possibly empty; no exception; `source=="static"`.
  - `test_seed_no_network`: patch any http client to raise; still returns (proves no network).
- [ ] **Step 2: Run, verify fail.**
- [ ] **Step 3: Implement** `get_static_transport`.
- [ ] **Step 4: Run, verify pass.**
- [ ] **Step 5: Commit** (`feat(transport): Phase-0 static transport seed from station layer (Phase 3 Task 3)`).

## Task 4: Per-leg CO₂e for ground options

**Files:**
- Create: `backend/app/services/transport_carbon.py` (pure helper) OR extend `services/carbon.py` with a pure `option_carbon_kg(...)`.
- Uses: `backend/app/data/carbon_factors.json` `ground` keys: `rail_national`, `rail_international`, `bus_local`, `coach`, `car_average`, `ferry_foot`, `metro`, `light_rail_tram`, `taxi_vehicle`.
- Modify: `transport_agent.py` to set each option's `carbon_kg`/`carbon_basis` when a leg distance is derivable (great-circle from resolved endpoints) — labelled `carbon_basis:"factor"`; `None` when distance unknown.
- Test: `backend/tests/test_transport_carbon.py`

**Interfaces:**
- Produces: `def option_carbon_kg(mode: str, distance_km: float, travelers: int) -> tuple[float|None, str|None]` mapping mode→factor key (`train`→`rail_national`/`rail_international` by domestic vs international, `bus`→`coach` intercity, `car`→`car_average` vehicle basis), returns `(kg, "factor")` or `(None, None)` for unknown.

- [ ] **Step 1: Write failing tests**: `test_train_carbon_uses_rail_factor` (known distance → expected kg within tolerance, basis "factor"); `test_car_is_vehicle_basis_not_multiplied_by_pax`; `test_unknown_mode_returns_none`.
- [ ] **Step 2: Run, verify fail.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run, verify pass.**
- [ ] **Step 5: Commit** (`feat(transport): per-leg CO2e from DESNZ ground factors (Phase 3 Task 4)`).

## Task 5: Orchestrator wiring + ground-mode gating (the zero-regression task)

**Files:**
- Modify: `backend/app/agents/orchestrator.py` (`__init__`, `run`, `stream_run`)
- Test: `backend/tests/test_transport_orchestration.py`

**Interfaces:**
- Consumes: Task 1 `TransportAgent.run`, Task 3 `get_static_transport`.
- A single gate helper (module-level, pure): `def _ground_modes(request) -> list[str]: return [m for m in (request.transport_modes or []) if m != "flight"]`. Transport launches **iff `_ground_modes(request)` is non-empty**.
- `__init__`: `self.transport = TransportAgent(agents_dir)`.
- `run()`: conditionally append `self.transport.run(request)` to the phase-1 gather and unpack to `out["transport"]` ONLY when `_ground_modes` non-empty.
- `stream_run()`: when `_ground_modes` non-empty — emit the Phase-0 static seed (`get_static_transport`, `source:"static"`), add `"transport"` to the announce list and `phase1_agents`, add `"transport"` to `_STATIC_BACKED` (retain seed on AI error) and `_ENRICH_PENDING`. When empty — change nothing.

- [ ] **Step 1: Write failing tests** (use the existing stream-test harness in `test_section_resilience.py` as reference):
  - `test_default_request_emits_no_transport_section`: stream a request with `transport_modes=None`; assert no event with `type=="transport"`, and the set of agent `type`s emitted equals the pre-transport baseline.
  - `test_flight_only_emits_no_transport`: `transport_modes=["flight"]` → no transport section.
  - `test_ground_mode_emits_transport_static_then_ai`: `transport_modes=["flight","train"]` → a `transport` event with `source:"static"` then one with `source:"ai"`.
  - `test_car_mode_launches_transport`: `["car"]` → transport emitted.
- [ ] **Step 2: Run, verify fail.**
- [ ] **Step 3: Implement** the gated wiring.
- [ ] **Step 4: Run, verify pass**, then run `test_section_resilience.py` + `test_search*` to confirm default path untouched.
- [ ] **Step 5: Commit** (`feat(transport): orchestrator wiring gated on ground modes (Phase 3 Task 5)`).

## Task 6: `POST /api/transport` route

**Files:**
- Create: `backend/app/api/routes/transport.py` (mirror `getting_around.py`)
- Modify: `backend/app/main.py` (import + `include_router(..., dependencies=_limited("light_ai"))`)
- Modify: `backend/tests/test_rate_limit.py`, `test_spending_style.py`, `test_trip_context.py` (add `/api/transport` to their route lists/maps)
- Test: `backend/tests/test_transport_route.py`

**Interfaces:**
- `@router.post("/transport")` `async def get_transport(request: TravelSearchRequest)` → `clear_client_style(request)`; `TransportAgent(agents_dir=settings.agents_dir).run(request)`.

- [ ] **Step 1: Write failing test**: `test_transport_route_returns_sections` (stubbed LLM) → 200, body has `legs`; `test_transport_route_rate_limited_light_ai` (assert mapping).
- [ ] **Step 2: Run, verify fail.**
- [ ] **Step 3: Implement** route + registration + route-list test updates.
- [ ] **Step 4: Run, verify pass** (incl. the three updated route-list tests).
- [ ] **Step 5: Commit** (`feat(transport): POST /api/transport single-agent route (Phase 3 Task 6)`).

## Task 7: Web `TransportSection` + results wiring + My Plan selection

**Files:**
- Create: `frontend/src/components/TransportSection.jsx`
- Modify: `frontend/src/pages/ResultsPage.jsx` — `AGENT_ORDER` (+`'transport'`), `AGENT_META` (`transport: { icon: TrainFront, color: ... }`), `LOADING_AGENTS`, `renderers` map (`transport: () => <TransportSection .../>`), `handleSelect` (`transport` branch + remove), initial/reset `selections` (`transport: []`), gate the render on `featureOn(pageConfig, 'multimodal_transport')`.
- Test: `frontend/src/components/TransportSection.test.jsx`, `frontend/src/pages/ResultsPage.transport.test.jsx`

**Interfaces:**
- `TransportSection({ data, selections, onSelect })` renders `data.legs`, each leg's `options` as cards: mode icon, summary, duration, transfers, a price chip (`live` vs `estimate` label via the existing fare-label convention), CO₂ line, operators, and the Phase-0 `access_points` (nearest stations) when present. "Add to plan" → `onSelect('transport', {leg, option})`. Estimated prices show the `≈`/"estimated" label; no "Verified" badge.
- Gating: the section only mounts when `featureOn(pageConfig,'multimodal_transport')` AND a `transport` section arrived.

- [ ] **Step 1: Write failing tests**:
  - `TransportSection.test.jsx`: renders legs/options, shows an estimate chip for `basis:"estimate"` and a live chip for `basis:"live"`, renders access points, toggles selection via `onSelect`.
  - `ResultsPage.transport.test.jsx`: a streamed `transport` section renders when the flag is on; absent when the flag is off.
- [ ] **Step 2: Run, verify fail** — `cd frontend && NODE_OPTIONS=--experimental-require-module npx vitest run src/components/TransportSection.test.jsx src/pages/ResultsPage.transport.test.jsx`.
- [ ] **Step 3: Implement** component + wiring.
- [ ] **Step 4: Run, verify pass**; then full `npm test` + `npx eslint src/ --max-warnings 0`.
- [ ] **Step 5: Commit** (`feat(transport): web TransportSection + results wiring (Phase 3 Task 7)`).

## Task 8: i18n (7 locales) for the transport section

**Files:**
- Modify: `frontend/src/i18n/locales/{en,es,de,fr,hi,zh,bn}/results.json` (or the namespace `ResultsPage`/`TransportSection` uses — confirm from how `getting_around` strings are keyed).
- Test: `frontend/src/i18n/catalog.test.js` (must stay green — it enforces key parity across all 7).

**Interfaces:** keys for the section title ("How to get there"), per-mode labels (reuse `search:transport.*` where possible), "estimated"/"live" chips, "transfers", "nearest station", "add to plan".

- [ ] **Step 1:** Add the keys to all 7 locales (round-trip JSON preserving format, as in Phase 2).
- [ ] **Step 2: Run** `catalog.test.js` + the component tests → green (no missing-key failures).
- [ ] **Step 3: Commit** (`feat(transport): 7-locale strings for the transport section (Phase 3 Task 8)`).

## Task 9: Feature-Parity doc

**Files:** Modify `docs/Feature-Parity.md` (Search/Results section): add a "How to get there (transport section)" row — Web ✅, Android ⏳ to mirror, iOS ⏳ Phase 7; note estimate-first hybrid, gated on `features.multimodal_transport`, shown when ground modes selected.

- [ ] **Step 1:** Add the row. **Step 2: Commit** (`docs(transport): parity row for the transport section (Phase 3 Task 9)`).

---

## Final (after Task 9)

Run the full backend suite (`cd backend && python3 -m pytest -q`) and full frontend suite + eslint + pinned-ruff (0.15.13) on changed backend files. Then the standing **elephant 🐘 + goldfish 🐠** whole-branch review (both Opus) against this plan's Review Focus. Re-grade by effect; Critical/Important → one TDD fix pass; Minors → ledger. Then PR → CI green → merge to main (deploys). Android parity follows under standing authorization in its repo; iOS implementation follows but merge needs explicit owner permission.

## Notes / rulings carried from design & setup
- **SerpAPI transit spike (design §6 entry gate) not run here** — no key + serpapi.com not in this environment's allowlist. Per the design's own conclusion (estimates may dominate), the estimate path is the tested primary and the SerpAPI mapping is coded like `serp_flights` but inert without a key. Flag to owner: validate the `google_maps_directions` transit mapping against a real key in staging before relying on live transit.
- **`getting_around` narrowing deferred** (would regress the default path's intercity info). Transport section is additive; brief overlap when both show is acceptable, resolved in a later phase.
- **D1 flight-suppression + ground-feeding of dependent flows deferred to Phase 4** (where the carbon/budget/My-Plan integration it depends on is built). Phase 3: flights still run/show alongside the transport section.
