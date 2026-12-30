# Multimodal Transport — Phase 4c: feed the chosen ground mode into budget & My Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** On a ground-only trip (flights deselected), the chosen ground mode's price is counted in the budget ledger (so the Trip Health budget line reads from a real fare instead of "flight unknown"), and a `selections.transport` item counts in the My Plan cost breakdown, the selection count, and the trip-trust summary — honouring the money ledger (per-person vs party, USD-only, estimate vs live) and never inventing a price.

**Architecture:** Add a `transport_fare` reader to the backend ledger and a mirror `transport()` builder to web `tripCost.js`, both from the option's `price` object (`{amount, currency, per, basis}` — NOT `price_usd`). Feed transport into `search_ledger`/`_from_results` (when flights are empty) and `_from_selections`/`_selection_items`. Count a transport selection in `planHelpers` (cost bucket, `countSelections`, list field) and `planTrust`. Gate the results-path injection on "flights empty" so a flight-bearing search is unchanged.

**Tech Stack:** Python 3.12 / FastAPI, React, pytest, vitest.

**Spec:** `docs/superpowers/specs/2026-12-30-multimodal-transport-design.md` (§5.8, Phase 4; §8 D1). Money ledger: CLAUDE.md "Money: one meaning, one arithmetic".

## Global Constraints

- **Money ledger (one meaning, one arithmetic):** a transport option's `price.amount` is in `price.currency`; count it **only when USD** (never convert). `price.per == "party"` → the amount is the whole-party trip total; `price.per == "person"` → multiply by travellers. `price.basis == "estimate"` → ledger basis `agent` (an estimate; totals say "by estimates", never asserts "over"); `price.basis == "live"` → ledger basis `published` (a real but not freshly-re-read price — **never `observed`**, which is reserved for fresh flight fares). A missing/unusable price is **unknown, listed, never counted as $0**.
- **Hard zero-regression:** a flight-bearing or default search/plan never reaches the new code (results-path transport is read only when the flights section is empty; `selections.transport` is new). Existing ledger output is byte-for-byte unchanged.
- **Never-invent-data:** only the option's own `price.amount`; cheapest option per leg (results path), the selected item (plan path); never a fabricated fare.
- **Android-safe shared fixture:** do NOT add transport cases to `backend/tests/fixtures/trip_cost/cases.json` (it also runs on Android `TripCost.kt`, parity "to mirror"). New cases live in `test_trip_cost.py` (backend) and `tripCost.test.js` (web) directly.
- **No model identifier** in commits/PRs/code. Commit trailer every commit:
  `Co-Authored-By: Claude Opus 4.8 <noreply@anthropic.com>` / `Claude-Session: https://claude.ai/code/session_013dUbD3oFgua4ha1juqxLW6`.
- Tests: backend `cd backend && python3 -m pytest -q -p no:cacheprovider`; frontend `cd frontend && NODE_OPTIONS=--experimental-require-module npx vitest run <files>`; pinned ruff; `npx eslint src/ --max-warnings 0`.

## Review Focus

1. **Flights present → ledger byte-for-byte unchanged** — any request with a flight section that has results, or a plan with a `flight`/`flights` selection, produces the identical ledger as today; transport is never read. (Task 1 regression test.)
2. **Per-person vs party & currency** — a `per:"person"` transport price is ×travellers; a `per:"party"` price is as-is; a non-USD price is **unknown**, never converted. (Tasks 1 + 3.)
3. **Estimate vs live basis** — `estimate`→`agent` (can't assert "over budget"), `live`→`published` (never `observed`). (Tasks 1 + 3.)
4. **Ground-only budget line** — a ground-only search's budget verdict uses the cheapest transport option's fare instead of recording a `no_results` flight miss. (Task 1.)
5. **My Plan count/cost/trust** — a `selections.transport` item adds to `countSelections`, shows as its own cost part, and counts in `computePlanTrust` (live price → live, estimate → estimated). (Tasks 3–5.)

---

## Task 1: backend transport ledger

**Files:** Modify `backend/app/services/trip_cost.py`; Test `backend/tests/test_trip_cost.py`.

**Interfaces:**
- Consumes: `cheapest_option` (`services/transport_carbon.py`, Phase 4b); `_Ledger` (`self.n`, `self.young`, `self.fares_fresh`, `line`, `miss`, `assume`), `Q`/`Quantity`, `_positive`, `_cents`, `_dicts`, `_text`.
- Produces: `_Ledger.transport_fare(opt: dict) -> Quantity | None`; `_Ledger.transport(opt: dict)` (emit a line/miss); transport handled in `_from_results`, `_selection_items`/`_add_item`, `item_party_cost`; `"transport"` in `_KNOWN_KEYS`; `search_ledger` passes `results["transport"]`.

- [ ] **Step 1:** Write failing tests in `test_trip_cost.py`:
  - `transport_fare`: party estimate `{price:{amount:200,currency:"USD",per:"party",basis:"estimate"}}` → a `USD/trip`, `agent` quantity of 200.00; person estimate `per:"person"` with `num_travelers:2` → party total 400.00; `basis:"live"` → basis `published` (not `observed`); non-USD currency → None; missing amount → None.
  - results path: `search_ledger(req, {"flights":{"results":[]}, "transport":{"legs":[{"from":"A","to":"B","options":[{price:{amount:120,...party,estimate},...},{price:{amount:90,...party,estimate}}]}]}}, None)` → a `transport` line of 90.00 (cheapest), and **no** `flight … no_results` unknown.
  - selections path: `compute({"search":..., "selections":{"transport":[{from,to,price:{amount:90,party,estimate}}]}})` → a `transport` line 90.00.
  - regression: a request with a real flights result AND a transport section → identical lines/unknown/total to the same request without transport (transport not read).
- [ ] **Step 2:** Run `pytest tests/test_trip_cost.py -q`; Expected: FAIL.
- [ ] **Step 3:** Implement. `transport_fare` reads `opt["price"]`: `amount=_positive(price["amount"])` (None→None); `currency != "USD"`→None; `per=="party"`→`Q.exact(_cents(amount),"USD/trip",basis)`, else (`"person"`) → `Q.per_trip(Q.exact(_cents(amount),"USD/person","agent"), travellers=self.n)` with the `children_full_price` assume on the per-person branch; `basis` map estimate→`agent`, live→`published`, else `agent`. `transport(opt)` → `line("transport", f"{from}–{to} by {mode}", q, ...)` or `miss("transport", label, "no_price")`. In `_from_results`: after the flights branch, when the flights section produced only an empty result (no results / error) **and** `results.get("transport")` has legs, for each leg pick `cheapest_option` → `transport_fare`/line (replacing the single `Flight … no_results` miss). In `_selection_items`: `for o in _dicts(sel.get("transport")): yield "transport", o`; in `_add_item`: `kind=="transport"`→`led.transport(item)`. Add `"transport"` to `_KNOWN_KEYS`. In `item_party_cost`: `elif kind=="transport": q = led.transport_fare(item)`. In `search_ledger`: add `res["transport"] = results.get("transport")`.
- [ ] **Step 4:** Run `pytest tests/test_trip_cost.py -q`; Expected: PASS. Then `tests/test_carbon.py tests/test_search_routes.py` for regression.
- [ ] **Step 5:** Commit (`feat(transport): count the chosen ground fare in the budget ledger (Phase 4c Task 1)`).

## Task 2: web tripCost.js transport builder

**Files:** Modify `frontend/src/utils/tripCost.js`; Test `frontend/src/utils/tripCost.test.js`.

**Interfaces:**
- Consumes: `toCents`, `usd`, `line`, `dicts`, `assume`, `n`, the `unknown` mechanism, `KNOWN_KEYS`.
- Produces: a `transport(opt)` builder mirroring Task 1; `'transport'` in `KNOWN_KEYS`; `dicts(sel.transport).forEach(transport)` in the selections block. (tripCost.js has no results branch, so only the plan path is mirrored.)

- [ ] **Step 1:** Write failing tests in `tripCost.test.js`: a `selections.transport` party-estimate item → a `transport` line of the amount, basis `agent`; a `per:'person'` item ×2 travellers → doubled; a non-USD item → not counted (unknown); basis `live` → `published`.
- [ ] **Step 2:** Run vitest on the file; Expected: FAIL.
- [ ] **Step 3:** Implement `transport(opt)` in `tripCost.js` (currency-guard, per/party, basis map), add `'transport'` to `KNOWN_KEYS`, and `dicts(sel.transport).forEach(transport)` in the `if (sel)` block.
- [ ] **Step 4:** Run vitest; Expected: PASS.
- [ ] **Step 5:** Commit (`feat(transport): web trip-cost counts a ground selection (Phase 4c Task 2)`).

## Task 3: web planHelpers — cost bucket, count, list field

**Files:** Modify `frontend/src/utils/planHelpers.js`; Test `frontend/src/utils/planHelpers.test.js`.

**Interfaces:** Consumes Task 2's `transport` line kind. Produces: `PART_OF.transport='transport'`, `PART_LABEL.transport='Transport'`; `countSelections` includes `selections?.transport?.length`; `EMPTY_SELECTIONS.transport=[]`; `'transport'` in `PLAN_LIST_FIELDS`; a `PLAN_ID_KEY.transport` composite (`from|to|mode`).

- [ ] **Step 1:** Failing tests: `countSelections` with a transport item counts it; `planCostDetail`/`computePlanCost` with a `selections.transport` item yields a `Transport` cost part.
- [ ] **Step 2:** Run vitest; Expected: FAIL.
- [ ] **Step 3:** Implement the five additions above.
- [ ] **Step 4:** Run vitest; Expected: PASS.
- [ ] **Step 5:** Commit (`feat(transport): My Plan counts & prices a ground selection (Phase 4c Task 3)`).

## Task 4: web planTrust — count a transport selection

**Files:** Modify `frontend/src/utils/planTrust.js`; Test `frontend/src/utils/planTrust.test.js`.

**Interfaces:** Produces: `computePlanTrust` adds `asItems(selections?.transport)` to the counted items — a transport item has no `verification`/`link_verified` (so `confirmed`/`foundOnline` unaffected); `price.basis==='live'` → `live += 1`, `price.basis==='estimate'` → `estimatedPrices += 1`; counts toward `total`.

- [ ] **Step 1:** Failing tests: a transport item with `price.basis:'live'` → `live` +1 and `total` includes it; `price.basis:'estimate'` → `estimatedPrices` +1; neither increments `confirmed`.
- [ ] **Step 2:** Run vitest; Expected: FAIL.
- [ ] **Step 3:** Implement in `computePlanTrust`.
- [ ] **Step 4:** Run vitest; Expected: PASS.
- [ ] **Step 5:** Commit (`feat(transport): trip-trust summary counts a ground selection (Phase 4c Task 4)`).

## Task 5: docs

**Files:** Modify `docs/Feature-Parity.md` (transport row: budget + My Plan cost/trust now count the ground selection).

- [ ] Update the doc; commit (`docs(transport): ground cost/My-Plan integration note (Phase 4c Task 5)`).

---

## Final checks

- Full backend suite green (allow the 2 known container-only `test_share_card` font failures); pinned ruff clean; full frontend suite green; eslint clean.
- Whole-branch fresh-reviewer review; re-grade; Critical/Important → one TDD fix pass; Minors → ledger.
- PR → CI green → merge under owner standing authorization → deploy.
- (Phase 4 complete after this. Phase 5 = trainline-eu/OSM enrichment + compare/discover mode; Android/iOS parity separate.)
