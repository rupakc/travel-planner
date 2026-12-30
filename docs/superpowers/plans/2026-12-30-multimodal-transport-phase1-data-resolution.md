# Multi-Modal Transport — Phase 1: Station Data & Resolution Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Give the backend an open, committed **station layer** (rail + bus) and a **blazingly-fast, server-side "nearest station per mode"** resolver, with **zero user-visible change and zero regressions** — the foundation every later phase builds on.

**Architecture:** Extend the existing offline place-data generator to emit a new `stations.csv.gz` from GeoNames `allCountries` (`RSTN`/`BUSTN`), seed it into two new SQLite tables mirroring `places`/`place_names`, and add a `nearest_stations()` resolver reusing the existing bounding-box + great-circle machinery. Autocomplete gains only an additive `kind:"airport"` field; **no station rows enter any existing response in Phase 1.**

**Tech Stack:** Python 3.12, FastAPI, SQLite, pytest. Offline generator = stdlib only.

**Spec:** `docs/superpowers/specs/2026-12-30-multimodal-transport-design.md` (APPROVED 2026-12-30). This plan implements its Phase 1 (§6) and the data-layer design (§5.1–5.3).

## Global Constraints

- **Never invent data** (CONSTITUTION §3): station rows come only from GeoNames; attribution preserved (CC BY 4.0).
- **Zero regressions / zero breaking changes** (owner, D1): with `transport_modes` unset and no new client, every existing endpoint returns byte-compatible results. The only change to an existing response is an **additive** `kind` field.
- **Blazingly fast** (owner, D2): resolution is local SQLite only (no network), bounding-box pre-filter + `(lat,lng)` index, same pattern as `nearest_place`.
- **Committed data budget:** total `backend/app/db/data/` must stay **≤ 10 MB** (raised from 9 MB during execution: the five pre-existing files already sum to ~8.02 MB, so a ≤ 9 MB total is infeasible once the ≤ 1.5 MB station layer lands; actual snapshot is ~9.5 MB and stays lean — owner-acked deviation); `stations.csv.gz` gets a **≤ 1.5 MB** sub-budget (enforced by a test). Stations are filtered to those within reach of a populated place and carry minimal columns.
- **Generator determinism:** byte-identical output for identical inputs (sorted rows, gzip mtime 0), stdlib only, runs under `python3 -I`.
- **Place data is generated** (CONSTITUTION): never hand-edit `data/*`; only the generator writes `stations.csv.gz`. README attribution updated.
- **Licence:** GeoNames CC BY 4.0 only in Phase 1 (owner D3: GeoNames-first). No ODbL data in this phase.

## Review Focus

Inputs/failure modes the tests below must exercise deliberately (most-likely-to-bite first):

1. **Unseeded / old DB** — a DB seeded before `stations` exists must gain the tables + rows on reseed (loader-format bump), and `nearest_stations` on a missing table must return `[]`, never raise. *(Task 2, Task 3)*
2. **Antimeridian / polar bounding box** — `nearest_stations` near ±180° lng or high latitude must wrap correctly (mirror `nearest_place`). *(Task 3)*
3. **A place with no station in range** (remote town) → `nearest_stations` returns `[]`, and callers treat "no station" as honest absence, never a guess. *(Task 3)*
4. **Size blow-up** — a naïve global station dump exceeds budget; the generator's reach-filter + column minimisation must keep `stations.csv.gz` ≤ 1.5 MB. *(Task 1)*
5. **Existing autocomplete unchanged** — `/api/airports/search` returns the same airports in the same order as before, only with an added `kind:"airport"`; no station row appears. *(Task 4)*

---

### Task 1: Generate `stations.csv.gz` (offline generator)

**Files:**
- Modify: `backend/scripts/build_place_data.py`
- Modify: `backend/app/db/data/README.md` (new file row + attribution + regenerate note)
- Create (committed artifact): `backend/app/db/data/stations.csv.gz`
- Test: `backend/tests/test_build_place_data.py` (add station cases)

**Interfaces:**
- Produces: committed `stations.csv.gz` with columns
  `station_id, source, kind, name, ascii, country_code, admin1, lat, lng`
  where `kind ∈ {"rail","bus"}`, `source="geonames"`, `station_id` = GeoNames geonameid.
- Consumes: the existing `stream_all_countries` pass and `GeoIndex` of populated places.

- [ ] **Step 1: Write the failing test** `test_stations_within_reach_and_budget` in `backend/tests/test_build_place_data.py`: run the generator on the test fixture inputs; assert `stations.csv.gz` exists, every row's `kind` ∈ {rail,bus}, every station is within `STATION_REACH_KM` of some populated place in the fixture, columns match the header above, and the gzipped size is ≤ the test fixture's proportional budget.
- [ ] **Step 2: Run it, verify it fails** — `cd backend && python3 -m pytest tests/test_build_place_data.py::test_stations_within_reach_and_budget -v` → FAIL (no station output yet).
- [ ] **Step 3: Implement** — add `STATION_CODES = frozenset({"RSTN","BUSTN"})` and `STATION_REACH_KM = 30.0`; include `STATION_CODES` in the `wanted` set in `stream_all_countries`; collect station rows (id, kind from code, name, ascii, cc, admin1, lat, lng); after places are indexed, **drop any station farther than `STATION_REACH_KM` from the nearest populated place** (reuse `GeoIndex`); sort deterministically; write `stations.csv.gz` via `_write_gzip`. `RSTN`→`rail`, `BUSTN`→`bus`.
- [ ] **Step 4: Run it, verify it passes** — same command → PASS.
- [ ] **Step 5: Regenerate the real artifact** against the committed snapshot inputs; confirm `stations.csv.gz` ≤ 1.5 MB and total `data/` ≤ 10 MB (print sizes). Update `README.md` (file row, the GeoNames attribution already covers it — add `stations.csv.gz` to the modified-data list and the `_DATA_FILES`/regenerate section) and the conflict-report totals line.
- [ ] **Step 6: Commit** — `git add backend/scripts/build_place_data.py backend/app/db/data/stations.csv.gz backend/app/db/data/README.md backend/tests/test_build_place_data.py && git commit`.

### Task 2: `stations` + `station_names` tables & seeding

**Files:**
- Modify: `backend/app/db/database.py` (DDL in `create_tables`)
- Modify: `backend/app/db/seed_airports.py` (load `stations.csv.gz`; bump loader format)
- Test: `backend/tests/test_seed_stations.py` (new)

**Interfaces:**
- Consumes: `stations.csv.gz` (Task 1).
- Produces: tables `stations(station_id PK, source, kind, name, ascii, country_code, admin1, lat, lng)` and `station_names(name_folded, station_id, tier)` with indexes `idx_stations_lat_lng ON stations(lat,lng)` and `idx_station_names_folded ON station_names(name_folded)`; `PLACE_TABLES` and `_DATA_FILES` include stations; `_LOADER_FORMAT` bumped to `place-data-loader:6`.

- [ ] **Step 1: Write the failing test** `test_stations_seeded_and_reseed_on_version_bump` in `backend/tests/test_seed_stations.py`: seed a temp DB from a small fixture; assert `stations` row count > 0, `station_names` has folded tier-0 rows, the `(lat,lng)` index exists; then simulate an older DB (drop `stations`) and reseed → tables return.
- [ ] **Step 2: Run it, verify it fails** — `cd backend && python3 -m pytest tests/test_seed_stations.py -v` → FAIL.
- [ ] **Step 3: Implement** — add the two `CREATE TABLE IF NOT EXISTS` + indexes to `create_tables`; add a `_seed_stations(conn)` loader in `seed_airports.py` (stream `stations.csv.gz`, upsert by `station_id`, fold `name`+`ascii` into `station_names` tier 0); add `"stations.csv.gz"` to `_DATA_FILES`, `("stations","station_names")` to `PLACE_TABLES`, bump `_LOADER_FORMAT` to `place-data-loader:6`.
- [ ] **Step 4: Run it, verify it passes** → PASS.
- [ ] **Step 5: Full suite** — `cd backend && python3 -m pytest -q` (no regression in seeding/backup tests; `PLACE_TABLES` change must not break `vm_backup`/`backup` exclusion lists — check those tests).
- [ ] **Step 6: Commit** — stage the three files by path; commit.

### Task 3: `nearest_stations()` resolver

**Files:**
- Modify: `backend/app/db/places_db.py`
- Test: `backend/tests/test_nearest_stations.py` (new)

**Interfaces:**
- Produces: `nearest_stations(lat: float, lng: float, kind: str | None = None, max_km: float = STATION_MAX_KM, limit: int = 3) -> list[dict]` returning `[{station_id, kind, name, country, country_code, lat, lng, distance_km}]` nearest-first; `kind=None` = any; reuses `_km` + the antimeridian-safe bounding box from `nearest_place`. Missing table → `[]`.
- Consumes: the `stations` table (Task 2).

- [ ] **Step 1: Write the failing tests** in `backend/tests/test_nearest_stations.py`: (a) returns the nearest rail station to a known point within `max_km`, nearest-first; (b) `kind="bus"` filters to bus; (c) a point with no station in range → `[]`; (d) a point near +180° lng wraps and still finds a station across the antimeridian; (e) an unseeded DB (no table) → `[]`, no raise.
- [ ] **Step 2: Run them, verify they fail** — `cd backend && python3 -m pytest tests/test_nearest_stations.py -v` → FAIL (function undefined).
- [ ] **Step 3: Implement** `nearest_stations(...)` in `places_db.py` modelled on `nearest_place` (same `dlat`/`dlng`/antimeridian SQL, `(lat,lng)` index, great-circle sort, `sqlite3.Error → []`). Add `STATION_MAX_KM = 50.0`.
- [ ] **Step 4: Run them, verify they pass** → PASS.
- [ ] **Step 5: Micro-benchmark** (in the test, assert a resolution completes well under a generous bound, e.g. < 50 ms on the fixture) to lock the "blazingly fast" requirement against accidental full-table scans.
- [ ] **Step 6: Commit** — stage `places_db.py` + the test; commit.

### Task 4: Additive `kind` on airport autocomplete (non-regressive)

**Files:**
- Modify: `backend/app/db/database.py` (`search_airports` adds `"kind":"airport"` to each row)
- Modify: `backend/app/api/routes/airports.py` (docstring note only)
- Test: `backend/tests/test_airport_search.py` (extend; create if absent)

**Interfaces:**
- Produces: every `/api/airports/search` row gains `kind:"airport"`. **No station rows added in Phase 1.** Response otherwise identical (same rows, same order).

- [ ] **Step 1: Write the failing test** `test_airport_search_rows_carry_kind_airport`: a known query (e.g. "Tokyo") returns the same leading IATA codes as before **and** every row has `kind == "airport"`; assert no row lacks `iata_code` (no stations leaked).
- [ ] **Step 2: Run it, verify it fails** — `cd backend && python3 -m pytest tests/test_airport_search.py -v` → FAIL (no `kind`).
- [ ] **Step 3: Implement** — add `"kind": "airport"` in the final row dict of `search_airports` (the `keys` projection). Nothing else changes.
- [ ] **Step 4: Run it, verify it passes** → PASS.
- [ ] **Step 5: Regression check** — run the existing airport-search/resolve tests to confirm identical rows/order (only the new key added).
- [ ] **Step 6: Commit** — stage by path; commit.

---

## Final verification (whole-phase, before PR)

- [ ] `cd backend && python3 -m pytest -q` — full suite green.
- [ ] `ruff check backend/` — clean.
- [ ] `du -sh backend/app/db/data && ls -la backend/app/db/data/stations.csv.gz` — total ≤ 10 MB, stations ≤ 1.5 MB.
- [ ] Manual smoke: seed a fresh DB, call `nearest_stations()` for Interlaken (no airport) → returns its rail station; `/api/airports/search?q=tokyo` → airports only, each with `kind:"airport"`.
- [ ] **Elephant 🐘 + Goldfish 🐠 whole-branch review** (fresh reviewer) per the spec's standing gate, then PR → merge (auto-deploys; backend-only, no SPA change).

## Self-review notes (author)
- Spec coverage: implements §5.1 (stations table), §5.2 (`nearest_stations`), §5.3 (additive `kind`), Phase 1 of §6. No UI, no request field, no new section — those are Phase 2+.
- Non-regression: the only existing-response change is an additive `kind`; `PLACE_TABLES` addition must be reflected in backup-exclusion tests (called out in Task 2 Step 5).
- Deferred to later phases: `transport_modes` field, station rows in autocomplete + frontend icons (Phase 2); transport agent/section + SerpAPI (Phase 3); carbon/budget/My Plan (Phase 4); ODbL tiers (Phase 5).
- ODbL legal housekeeping (owner D3, in parallel): tracked separately; not in this backend code phase.
