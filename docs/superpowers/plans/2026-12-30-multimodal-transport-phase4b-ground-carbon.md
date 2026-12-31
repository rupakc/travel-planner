# Multimodal Transport — Phase 4b: feed ground transport into carbon

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** On a ground-only trip (flights deselected), show the chosen ground mode's CO₂e in the day-by-day itinerary carbon and the trip carbon total, instead of nothing — using the `transport` section's already-computed per-option `carbon_kg` (a party total), never a fabricated number, and byte-for-byte unchanged whenever flights are present.

**Architecture:** Add a shared "cheapest option per leg" picker. Thread the `transport` section into `carbon_daily.attach_daily_carbon` and read it in `carbon.compute` (both already accept free-form `results`/`selections`). Inject each leg's cheapest-option `carbon_kg` **only when no flight is counted** (empty flight picks / empty flights list), into the existing `transport` bucket (daily) and `ground` category (trip total), marking the covered multi-city moves so the existing default-rail estimate never stacks on top. `carbon_kg` is already a party total — never multiply by travellers; a `None` carbon (e.g. `mixed`) is skipped.

**Tech Stack:** Python 3.12 / FastAPI, pytest.

**Spec:** `docs/superpowers/specs/2026-12-30-multimodal-transport-design.md` (§5.8, Phase 4 "Carbon / budget / My Plan integration"; §8 D1).

## Global Constraints

- **Hard zero-regression:** when any flight is counted (flights present), carbon output is byte-for-byte unchanged. Every injection is gated on "no flight counted". Since the `transport` section is only produced for ground-only trips (Phase 4a), a flight-bearing request never reaches the new code.
- **Never-invent-data:** use only `option["carbon_kg"]` as produced by `transport_carbon` (labelled `carbon_basis: "factor"`, estimates). Skip `None`. Never re-multiply by travellers (already a party total). Never convert currencies.
- **No double counting:** mark each injected multi-city move index as covered so the existing auto-rail intercity estimate (`carbon_daily` lines ~374-381; `carbon.intercity`) does not add a second leg for the same hop.
- **No model identifier** in commits/PRs/code. Commit trailer every commit:
  `Co-Authored-By: Claude Opus 4.8 <noreply@anthropic.com>` / `Claude-Session: https://claude.ai/code/session_013dUbD3oFgua4ha1juqxLW6`.
- Tests: backend `cd backend && python3 -m pytest -q -p no:cacheprovider`; pinned ruff `check` + `format --check`.

## Review Focus

1. **Flights present → unchanged carbon** — any request where a flight is counted produces identical daily buckets and trip categories as today; the transport injection is never reached. (Tasks 2+3 regression tests: flights + transport both present → identical to flights-only.)
2. **Ground-only daily carbon** — a ground-only trip's arrival/travel day shows the cheapest option's `carbon_kg` in the `transport` bucket; the four daily buckets still sum to the day `kg`. (Task 2.)
3. **Ground-only trip total** — the trip CO₂e total includes the ground legs under `ground`, the `flights` category is empty, and the carbon-planner `targets_hint` rail lever still computes. (Task 3.)
4. **No double count (multi-city)** — a multi-city ground move injected from the transport section is not also counted by the default-rail intercity estimate. (Task 3 test with a 2-city trip.)
5. **None / mixed carbon skipped** — an option with `carbon_kg: None` (e.g. `mixed`) contributes nothing and never raises. (Task 1/2 tests.)

---

## Task 1: shared cheapest-option picker

**Files:**
- Modify: `backend/app/services/transport_carbon.py`
- Test: `backend/tests/test_transport_carbon.py`

**Interfaces:**
- Produces: `def cheapest_option(leg: dict) -> dict | None` — returns the leg's option with the smallest usable `price["amount"]` (treat None/≤0 as +inf; first-among-equals; return the first option if none priced), or `None` when the leg has no options.

- [ ] **Step 1:** Write failing tests: a leg with two options (amounts 120, 90) → returns the 90 one; a leg with no priced options → returns the first option; a leg with `options: []` → None.
- [ ] **Step 2:** Run `pytest backend/tests/test_transport_carbon.py -q`; Expected: FAIL (no `cheapest_option`).
- [ ] **Step 3:** Implement `cheapest_option` in `transport_carbon.py`.
- [ ] **Step 4:** Run; Expected: PASS.
- [ ] **Step 5:** Commit (`feat(transport): cheapest_option leg picker (Phase 4b Task 1)`).

## Task 2: daily carbon — ground legs on travel days

**Files:**
- Modify: `backend/app/services/carbon_daily.py`, `backend/app/agents/orchestrator.py`
- Test: `backend/tests/test_carbon_daily.py`

**Interfaces:**
- Consumes: `cheapest_option` (Task 1); the transport section shape (`legs[].options[].carbon_kg`); `_picks`, `slots_for`, `starts`, `covered_moves` in `carbon_daily._compute`.
- Produces: `attach_daily_carbon(itinerary, request, flights=None, transport=None)` (additive kwarg, default None = today).

- [ ] **Step 1:** Write failing tests in `test_carbon_daily.py`:
  - single-city ground-only: `attach_daily_carbon(it, TRIP, flights={"results":[]}, transport={"legs":[{"from":"A","to":"B","options":[{"mode":"train","price":{"amount":90},"carbon_kg":12.0}]}]})` → day 0 `transport` bucket includes 12.0; the four buckets still sum to day `kg`.
  - regression: with `flights={"results":[<one flight>]}` AND the same `transport=`, the result equals the flights-only result (transport ignored).
  - `carbon_kg: None` option → no addition, no raise.
- [ ] **Step 2:** Run; Expected: FAIL (unexpected `transport` kwarg / no injection).
- [ ] **Step 3:** Implement: add `transport=None` to `attach_daily_carbon` and thread to `_compute`. In `_compute`, after the flight `_picks` loop, `if not _picks(flights): ` inject per transport leg — cheapest option, skip None carbon, add `opt["carbon_kg"]` to the travel day's `transport` bucket (single-city leg→day 0; multi-city leg i→`starts[i]`, and add i to `covered_moves` before the auto-rail block). Add a `notes` label. In `orchestrator.py`, add a `transport` param to `_with_daily_carbon` and pass `transport=results.get("transport")` at each call site (stream + sync).
- [ ] **Step 4:** Run `test_carbon_daily.py`; then the carbon + orchestrator regression files. Expected: PASS.
- [ ] **Step 5:** Commit (`feat(transport): ground-leg daily carbon when flights deselected (Phase 4b Task 2)`).

## Task 3: trip carbon total — ground legs under `ground`

**Files:**
- Modify: `backend/app/services/carbon.py`
- Test: `backend/tests/test_carbon.py`

**Interfaces:**
- Consumes: `cheapest_option` (Task 1); `compute(req, live=None, *, check_targets=False)`, the `ground` category emitter, the `covered` set, `targets_hint`.

- [ ] **Step 1:** Write failing tests in `test_carbon.py`:
  - results path: `results={"flights":{"results":[]},"transport":{"legs":[{"from":"A","to":"B","options":[{"mode":"train","price":{"amount":90},"carbon_kg":12.0}]}]}}` → total includes 12.0 under `ground`; `flights` category total is 0.
  - selections path: `selections={"transport":[{"from":"A","to":"B","mode":"train","price":{"amount":90},"carbon_kg":12.0}]}` → same.
  - regression: flights present + transport present → identical to flights-only.
  - multi-city no-double-count: a 2-city ground move from transport is counted once (not also by default-rail intercity).
- [ ] **Step 2:** Run; Expected: FAIL.
- [ ] **Step 3:** Implement: in both the selections and results branches read `transport`; when the computed `flights` list is empty, emit one `ground`-category line per leg from the cheapest option's `carbon_kg` (reuse an `intercity`-shaped `kind`/params so the rail-floor lever math at `_targets_hint` still applies), and add those move indices to `covered` before `run.ground(...)`. Skip None carbon. Never ×n.
- [ ] **Step 4:** Run `test_carbon.py` + `test_carbon_targets.py` + `test_carbon_crawler.py`. Expected: PASS.
- [ ] **Step 5:** Commit (`feat(transport): ground-leg trip carbon when flights deselected (Phase 4b Task 3)`).

## Task 4: docs

**Files:** Modify `docs/Feature-Parity.md` (transport row: note ground carbon now feeds daily + trip totals when flights deselected), `docs/Carbon-Footprint.md` (a line on ground intercity legs).

- [ ] Update the docs; commit (`docs(transport): ground carbon integration note (Phase 4b Task 4)`).

---

## Final checks

- Full backend suite green (allow the 2 known container-only `test_share_card` font failures); pinned ruff clean.
- Whole-branch fresh-reviewer elephant+goldfish review; re-grade; Critical/Important → one TDD fix pass; Minors → ledger.
- PR → CI green → merge under owner standing authorization → deploy.
- (Carbon only. Cost/budget ledger + My Plan `selections.transport` counting/trust is Phase 4c.)
