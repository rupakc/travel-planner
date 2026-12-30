# Multimodal Transport — Phase 4a: skip the flights agent when flights are deselected

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** When a traveller deselects flights (`transport_modes` is set and contains only ground modes — no `"flight"`), skip the flights agent entirely and show no flights card, while every flight-dependent flow sees an already-supported "empty flights" state and the default path stays byte-for-byte identical.

**Architecture:** Add one shared predicate `wants_flights(request)`. In the orchestrator (both `run()` and `stream_run()`), when `not wants_flights`: do not construct/launch the flights agent, do not announce `flights`/`pricing_advisor`, do not stream a `flights` section, and seed the internal `results["flights"] = {"results": []}` so all existing `results.get("flights")` consumers (pricing-advisor ≥3 gate, layover prefetch, carbon_daily, trip_cost, stress-test, packing-list) behave exactly as they do for a flightless search today. On the web, exclude `flights`/`pricing_advisor` from the progress denominator when ground-only and hide the fare-calendar/watch-fare affordances (there is no flights card). Feeding real ground data into those flows is Phase 4b.

**Tech Stack:** Python 3.12 / FastAPI (backend), React 18 / Vite (frontend), pytest, vitest.

**Spec:** `docs/superpowers/specs/2026-12-30-multimodal-transport-design.md` (§8 D1 owner-resolution "Skip flights entirely"; Phase 6 "Phase 4").

## Global Constraints

- **Hard zero-regression rule (D1, verbatim):** when `transport_modes` is unset/default OR contains `"flight"`, every flow behaves **byte-for-byte as today** — same agent set, same announced agents, same `flights` section, same section order / `done` / cache key. The ground-only paths activate **only** when flights are deselected.
- **Additive, backward-compatible contracts** (SPA and backend deploy independently): no removed/renamed endpoints, fields or events; an older SPA must keep working against the new backend (it will simply never send a flight-less `transport_modes`, or if it does, it tolerates a missing `flights` section — verify), and an older backend against the new SPA (new SPA must tolerate a `flights` section that still arrives).
- **Never-invent-data:** skipping flights must not fabricate a ground "flight equivalent" in 4a; downstream simply sees empty flights. Real ground data is 4b.
- **No model identifier** in commits/PRs/code. Commit trailer on every commit:
  `Co-Authored-By: Claude Opus 4.8 <noreply@anthropic.com>` / `Claude-Session: https://claude.ai/code/session_013dUbD3oFgua4ha1juqxLW6`.
- Tests: backend `cd backend && python3 -m pytest -q -p no:cacheprovider`; frontend `cd frontend && NODE_OPTIONS=--experimental-require-module npx vitest run <files>`; pinned ruff `check` + `format --check`; eslint `--max-warnings 0`.

## Review Focus

1. **Default path unchanged** — `transport_modes` unset launches flights, announces `flights` + `pricing_advisor`, streams a `flights` section; the agent set, announce list and `done` are identical to today. (Task 2 test: default request → `flights` task created, `flights` + `pricing_advisor` announced, `flights` section emitted.)
2. **Flight-included mix unchanged** — `["flight","train"]` still runs flights (and transport). `wants_flights` must be true for any set containing `"flight"`, and is the correct inverse concept to `_wants_transport` (which is true for a mix). (Task 1 + Task 2 tests.)
3. **Ground-only skips cleanly, no crash** — `["train"]` → no flights agent task, no `flights`/`pricing_advisor` announce, no `flights` section; internal `results["flights"] == {"results": []}`; pricing-advisor never starts (0 < 3); layover prefetch never fires; `carbon_daily`/`trip_cost`/`stress_test` run without raising on the empty flights. (Task 2 tests.)
4. **Sync `run()` parity** — the non-streaming `run()` path applies the same gate and seeds the same empty flights; indices into the parallel gather stay correct when flights is dropped. (Task 2 test.)
5. **Web progress + affordances** — ground-only: the progress denominator excludes `flights`/`pricing_advisor` (bar reaches 100% on `done`), and the fare-calendar / watch-fare buttons do not render (no flights card); default: denominator and buttons unchanged. (Task 3 tests.)

---

## Task 1: `wants_flights(request)` shared predicate

**Files:**
- Modify: `backend/app/schemas/request.py`
- Test: `backend/tests/test_transport_modes_request.py` (exists; add cases)

**Interfaces:**
- Produces: module-level `def wants_flights(request) -> bool` — `True` when `getattr(request, "transport_modes", None)` is falsy (None/empty) OR contains `"flight"`; `False` only for a non-empty list of ground modes without `"flight"`. Accepts any object with a `transport_modes` attribute.

- [ ] **Step 1: Write failing tests** in `test_transport_modes_request.py`:

```python
from app.schemas.request import wants_flights
def test_wants_flights_default_and_flight_sets():
    assert wants_flights(TravelSearchRequest(**BASE)) is True              # unset
    assert wants_flights(TravelSearchRequest(**BASE, transport_modes=["flight"])) is True
    assert wants_flights(TravelSearchRequest(**BASE, transport_modes=["flight","train"])) is True
def test_wants_flights_ground_only_is_false():
    assert wants_flights(TravelSearchRequest(**BASE, transport_modes=["train"])) is False
    assert wants_flights(TravelSearchRequest(**BASE, transport_modes=["train","bus","car"])) is False
```

- [ ] **Step 2:** Run `python3 -m pytest backend/tests/test_transport_modes_request.py -q`; Expected: FAIL (ImportError / no `wants_flights`).
- [ ] **Step 3:** Implement `wants_flights(request)` near `TRANSPORT_MODES` in `request.py`. The validator already normalises `[]`→`None` and dedupes, so read `transport_modes` directly.
- [ ] **Step 4:** Run the test; Expected: PASS.
- [ ] **Step 5:** Commit (`feat(transport): wants_flights predicate (Phase 4a Task 1)`).

## Task 2: Gate the flights agent in the orchestrator (stream + sync)

**Files:**
- Modify: `backend/app/agents/orchestrator.py`
- Test: `backend/tests/test_transport_orchestrator.py` (exists; add cases), and a new focused test is fine inline there.

**Interfaces:**
- Consumes: `wants_flights` (Task 1); existing `self.flights`, the announce list, `phase1_agents`, the flights stream emit, the pricing-advisor ≥3 gate, the layover prefetch gate, `_with_daily_carbon`.
- Produces: no new public symbol; behavioral gate only.

- [ ] **Step 1: Write failing tests.** Use the existing harness pattern (construct the orchestrator with real agents but stub each agent's `execute`/`run` via the conftest LLM stubs, or assert on the streamed event list as the existing transport-orchestrator tests do). Assertions:
  - `test_ground_only_skips_flights_stream`: run `stream_run` for `transport_modes=["train"]`; collect event `type`s → **no** `agent_status` with `agent="flights"`, **no** `agent="pricing_advisor"`, **no** event `type="flights"`; a `type="transport"` static seed is present.
  - `test_flight_included_streams_flights`: `transport_modes=["flight","train"]` → a `flights` `agent_status` and a `flights` section ARE present (and transport too).
  - `test_default_streams_flights`: `transport_modes` unset → `flights` + `pricing_advisor` announced, `flights` section present (byte-for-byte today).
  - `test_sync_run_ground_only_empty_flights`: `run(request)` with `["train"]` → `out` has no `flights` key OR `out["flights"] == {"results": []}` (pick one and pin it — recommend **omit** `flights` from `out` when ground-only, mirroring how `transport` is only present when wanted; assert `"flights" not in out`), and `out["transport"]` present; no exception.
- [ ] **Step 2:** Run `python3 -m pytest backend/tests/test_transport_orchestrator.py -q`; Expected: FAIL on the new cases.
- [ ] **Step 3: Implement the gate.** In `stream_run()`: compute `wants_flights_ = wants_flights(request)` next to `wants_transport`. Then:
  - Announce list: make `"flights"` and `"pricing_advisor"` conditional — build the base list without them and prepend/insert them only `if wants_flights_` (keep today's order when present: `flights` first, `pricing_advisor` last of the AI block).
  - `phase1_agents`: add `"flights": self.flights` only `if wants_flights_`.
  - When `not wants_flights_`: seed `results["flights"] = {"results": []}` **before** the fan-out loop reads it, so `results.get("flights")` consumers see an empty flights search; do **not** emit a `flights` section and do **not** enqueue it.
  - The pricing-advisor ≥3 gate and layover prefetch already key off `results["flights"]`/the queue `name == "flights"`; with no flights task and an empty seed they never fire — no extra guard needed, but confirm the pricing-advisor **fallback** start (the no-≥3 path) is also gated: wrap its start in `if wants_flights_` so a ground-only trip never starts pricing-advisor.
  - `_with_daily_carbon(..., results.get('flights'))`: with the empty seed this is `{"results": []}` (not None) — confirm `carbon_daily.attach_daily_carbon` handles empty results without raising (it does today for a flightless search; if it can receive None elsewhere, the seed removes that risk here).
  In `run()` (sync): gate the flights entry out of the `asyncio.gather` when `not wants_flights_` and set `flights = {"results": []}`; keep index-safe access (gather a dict of named coros, or branch the unpacking). Omit `flights` from `out` when ground-only (`if wants_flights_: out["flights"] = flights`).
- [ ] **Step 4:** Run the test file; Expected: PASS. Then run the whole transport + orchestrator + carbon-daily + trip-cost + stress-test test files to catch regressions.
- [ ] **Step 5:** Commit (`feat(transport): skip flights agent when ground-only (Phase 4a Task 2)`).

## Task 3: Web — tolerate an absent flights section (progress + affordances)

**Files:**
- Create: `frontend/src/utils/transportModes.js` (tiny helper)
- Modify: `frontend/src/pages/ResultsPage.jsx`
- Test: `frontend/src/utils/transportModes.test.js` (new); extend `frontend/src/pages/ResultsPage.transport.test.jsx`

**Interfaces:**
- Produces: `export function wantsFlights(transportModes)` — mirror of the backend predicate: `true` when `transportModes` is null/undefined/empty or includes `'flight'`; `false` for a non-empty ground-only array.

- [ ] **Step 1: Write failing tests.**
  - `transportModes.test.js`: `wantsFlights(null) === true`, `wantsFlights(['flight']) === true`, `wantsFlights(['flight','train']) === true`, `wantsFlights(['train']) === false`, `wantsFlights(['train','bus']) === false`.
  - `ResultsPage.transport.test.jsx`: render ResultsPage with `searchData.transport_modes=['train']` and a results set with no `flights` section; assert (a) the progress/summary does not stall — the completed-count denominator excludes `flights` and `pricing_advisor` (assert via a computed value or that the "done" state renders); (b) no element with the fare-calendar `data-tid` renders. (Use the project's existing ResultsPage test scaffold; keep assertions DOM-level.)
- [ ] **Step 2:** Run the two files; Expected: FAIL (`wantsFlights` missing / flights still counted).
- [ ] **Step 3: Implement.** Add `wantsFlights`. In ResultsPage: derive `const flightsWanted = wantsFlights(searchData?.transport_modes)`. Where `AGENT_ORDER.length` (or the expected-agent set) is the progress denominator, subtract `flights` and `pricing_advisor` when `!flightsWanted` (compute an `expectedAgents` array once). Guard the fare-calendar and watch-fare render paths with `flightsWanted` (they live on the flights card, which won't render without a flights section — belt-and-suspenders). Leave `selections.flights` handling as-is (already optional-chained).
- [ ] **Step 4:** Run the two files; Expected: PASS. Then run the ResultsPage + workspace + TransportSection regression set and eslint the changed files.
- [ ] **Step 5:** Commit (`feat(transport): web tolerates absent flights when ground-only (Phase 4a Task 3)`).

## Task 4: Docs — parity + API note

**Files:**
- Modify: `docs/Feature-Parity.md`, `docs/API-Reference.md` (or the `/search` row note)

- [ ] **Step 1:** Update the transport parity row (and/or add a short note) to state that selecting only ground modes skips the flights agent and shows no flights card (Web ✅; Android ⏳; iOS ⏳). Note under `/search` that `transport_modes` without `"flight"` omits the `flights` section.
- [ ] **Step 2:** `mkdocs build --strict` is not required locally, but keep the table well-formed. Commit (`docs(transport): flights-skipped-when-ground-only note (Phase 4a Task 4)`).

---

## Final checks

- Full backend suite green (allow the 2 known container-only `test_share_card` font failures that pass in CI); pinned ruff clean; full frontend suite green; eslint clean.
- Whole-branch elephant+goldfish review by a fresh reviewer on the most capable model; re-grade; Critical/Important → one TDD fix pass; Minors → ledger.
- PR → CI green → merge under the owner standing authorization → deploy.
