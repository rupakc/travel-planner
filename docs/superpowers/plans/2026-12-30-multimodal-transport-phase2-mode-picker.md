# Multi-Modal Transport — Phase 2: Mode Picker & Request Plumbing Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Let travellers choose which transport modes (flight / train / bus / car) a trip should consider, plumbed additively end-to-end, with the choice persisted and feature-flagged — *without* any change to today's results (flights still answer; routing is Phase 3).

**Architecture:** Additive `transport_modes` field on `TravelSearchRequest` (validator dedups/clamps/drops unknowns; None/empty = today's flights-only behaviour). A `features.multimodal_transport` (+ `live_transit`) flag on `/api/config`. A web `TransportModePicker` (multi-select chips) in the Explore known-trip form, wired to `form.transport_modes` and saved to preferences; `AirportSearch` dropdown shows a per-`kind` icon. All strings in 7 locales. **No orchestrator/agent behaviour change in Phase 2** — the field is accepted and carried, but flights still answer; D1's flight-suppression + ground-mode feeding and the transport section land in Phase 3 (which provides the section that fills the gap). This keeps Phase 2 strictly non-regressive and matches design §6 ("flights still answer").

**Tech Stack:** Python/FastAPI + Pydantic v2 (backend); React 18 + Vite + Tailwind + i18next (web).

**Spec:** docs/superpowers/specs/2026-12-30-multimodal-transport-design.md (APPROVED). §5.4 (schema), §5.6 (API), §5.7 (UI), §6 (Phase 2 scope), owner resolutions D1–D3.

## Global Constraints

- **Never invent data** (CONSTITUTION §3): the picker records a preference only; no fabricated routes/prices (routing is Phase 3).
- **Zero regressions / zero breaking changes** (owner D1): with `transport_modes` unset/None/empty, every endpoint, prompt, cache key and the SPA behave byte-for-byte as today. The field is additive; no removed/renamed fields; independent SPA/backend deploy safe (older SPA ignores the new field; older backend ignores a sent `transport_modes`).
- **Modes:** exactly `flight`, `train`, `bus`, `car` (`Literal`), order-insensitive, deduped, unknowns dropped (same posture as `Tags`/`optimizations`). "mixed" is never a stored mode.
- **i18n:** every new UI string in all 7 locales (en es de fr hi zh bn); `src/i18n/catalog.test.js` must pass (no missing key / bad plural / placeholder mismatch).
- **Parity:** web lands here; Android (`travel-planner-android`) and iOS (`travel-planner-ios`) are separate repos — update `docs/Feature-Parity.md` marking their Phase-2 status as pending, to be delivered in their repos (iOS merge needs explicit owner permission).
- **Tests:** `cd backend && python3 -m pytest -q` green (ruff clean); `cd frontend && npm test` green (eslint --max-warnings 0).

## Review Focus

- **Unknown / malformed `transport_modes`** (`["train","plane",123,"train",null]`, a string instead of a list, `[]`) → validator keeps only valid modes, dedups, empty→None; never a 500. (Task 1)
- **Default request unchanged** — a request with no `transport_modes` produces byte-identical agent prompts and the same search-cache key as before the field existed. (Task 1)
- **Config backward-compat** — an older SPA ignores the new `features.multimodal_transport`/`live_transit` keys; `/api/config` still returns its existing keys unchanged. (Task 2)
- **Picker ↔ form ↔ preferences round-trip** — selecting modes updates `form.transport_modes`, submits them, and pre-fills from saved preferences on reload; deselecting everything is treated as default (flights). (Task 3)
- **Dropdown with no `kind`** (older backend response lacking `kind`) — `AirportSearch` renders exactly as today (airport icon / no icon), never crashes. (Task 3)

---

### Task 1: Backend — `transport_modes` schema field + validator

**Files:**
- Modify: `backend/app/schemas/request.py` (add field + validator to `TravelSearchRequest`)
- Test: `backend/tests/test_transport_modes_request.py` (create)

**Interfaces:**
- Produces: `TravelSearchRequest.transport_modes: list[Literal["flight","train","bus","car"]] | None` (None when unset or all-invalid/empty). Consumed by Task 2's config only indirectly; the orchestrator does NOT branch on it in Phase 2.

- [ ] **Step 1: Write failing tests** in `test_transport_modes_request.py`:
  - `test_defaults_to_none_when_unset`: `TravelSearchRequest(**base).transport_modes is None`.
  - `test_valid_modes_kept_and_deduped`: input `["train","flight","train"]` → `["train","flight"]` (order preserved, deduped).
  - `test_unknown_and_malformed_values_dropped`: `["train","plane",123,None,"bus"]` → `["train","bus"]`.
  - `test_empty_list_becomes_none`: `[]` → `None`.
  - `test_non_list_raises`: `transport_modes="train"` → `ValidationError`.
  (Use a minimal valid `base` dict like other request tests; import `TravelSearchRequest`.)
- [ ] **Step 2: Run, verify they fail** — `cd backend && python3 -m pytest tests/test_transport_modes_request.py -q` → FAIL (no field).
- [ ] **Step 3: Implement** — add after `optimizations` (mirror its validator pattern):
  ```python
  transport_modes: list[Literal["flight", "train", "bus", "car"]] | None = Field(
      None, description="Transport modes to consider (flight/train/bus/car); "
      "None/empty = flights (today's behaviour). Deduped; unknowns dropped.",
  )
  ```
  plus a `@field_validator("transport_modes", mode="before")` that: returns None if None; raises `ValueError` if not a list; keeps only the four known strings, in first-seen order, deduped; returns `clean or None`. (Define a module constant `TRANSPORT_MODES = ("flight","train","bus","car")`.)
- [ ] **Step 4: Run, verify pass** → PASS.
- [ ] **Step 5: Confirm cache-key neutrality** — add `test_default_request_cache_key_unchanged`: `core.cache.request_digest` (or the digest helper search uses) yields the same key for a request built with vs. without the `transport_modes` kwarg omitted (i.e. None doesn't enter the key). If the digest already serialises only set/non-None fields, assert that; otherwise ensure None is excluded. Run → PASS.
- [ ] **Step 6: Commit** — `git add backend/app/schemas/request.py backend/tests/test_transport_modes_request.py && git commit`.

### Task 2: Backend — `/api/config` feature flags

**Files:**
- Modify: `backend/app/core/config.py` (add `multimodal_transport_enabled: bool = True`)
- Modify: `backend/app/api/routes/client_config.py` (two keys in `features`)
- Test: `backend/tests/test_client_config.py` (extend; create if absent)

**Interfaces:**
- Produces: `/api/config` `features.multimodal_transport` (1/0 from `settings.multimodal_transport_enabled`) and `features.live_transit` (`bool(settings.serpapi_key)`). Consumed by Task 3 (web feature-detect).

- [ ] **Step 1: Write failing test** — `test_config_exposes_multimodal_flags`: GET `/api/config` → `features.multimodal_transport == 1` (default) and `features.live_transit` is a bool, and all pre-existing feature keys still present (assert a few: `journey`, `carbon`, `live_prices`).
- [ ] **Step 2: Run, verify fail** → FAIL (keys absent).
- [ ] **Step 3: Implement** — add `multimodal_transport_enabled: bool = Field(True, ...)` to settings; add to the `features` dict: `"multimodal_transport": 1 if settings.multimodal_transport_enabled else 0,` and `"live_transit": bool(settings.serpapi_key),`.
- [ ] **Step 4: Run, verify pass** → PASS.
- [ ] **Step 5: Commit** — `git add -- backend/app/core/config.py backend/app/api/routes/client_config.py backend/tests/test_client_config.py && git commit`.

### Task 3: Web — `TransportModePicker`, form wiring, dropdown `kind` icon

**Files:**
- Create: `frontend/src/components/ui/TransportModePicker.jsx`
- Modify: the Explore known-trip form (where `interests`/`pace` live — likely `frontend/src/pages/SearchPage.jsx` or a form component it renders; locate by `pace` / `trip_type` usage) to render the picker, bind `form.transport_modes`, submit it, and pre-fill from preferences.
- Modify: `frontend/src/components/ui/AirportSearch.jsx` (per-`kind` icon in the dropdown; feature-detect `kind`, default to airport).
- Modify: `frontend/src/services/api.js` only if the search payload is assembled there (include `transport_modes` when non-empty).
- Test: `frontend/src/components/ui/TransportModePicker.test.jsx` (create) + extend AirportSearch test if present.

**Interfaces:**
- Consumes: Task 1 field (payload), Task 2 `features.multimodal_transport` (render gate).
- Produces: `form.transport_modes: string[]` in the Explore form state.

- [ ] **Step 1: Write failing component test** — `TransportModePicker.test.jsx`: renders 4 chips (Flights/Trains/Buses/Car) from an `onChange`/`value` contract; clicking toggles selection; `value=["train"]` shows Trains selected; calling with all deselected emits `[]`. Gate: when `features.multimodal_transport` is falsy the component renders nothing (or the parent doesn't mount it — assert via a prop).
- [ ] **Step 2: Run, verify fail** — `cd frontend && npm test -- TransportModePicker` → FAIL.
- [ ] **Step 3: Implement** the component (controlled: `value: string[]`, `onChange(next)`, `disabled`/hidden when feature off), using existing chip styling (follow `TagInput`/interests chips) and `data-tid` per chip (`transport.mode.flight` etc., never the visible text). Icons via `lucide-react` (Plane/TrainFront/Bus/Car).
- [ ] **Step 4: Wire into the Explore form** — add `transport_modes` to the form state + submit payload (only when non-empty), pre-fill from saved preferences, and (if the form two-way-binds to Preferences like `interests`) persist on submit. Gate rendering on `features.multimodal_transport`.
- [ ] **Step 5: Dropdown icon** — in `AirportSearch.jsx`, show a small leading icon chosen by `row.kind` (`airport` → plane; default when `kind` missing = today's rendering). Add/extend a test asserting a row without `kind` renders unchanged.
- [ ] **Step 6: Run tests + lint** — `cd frontend && npm test` green; `npx eslint src/ --max-warnings 0` clean.
- [ ] **Step 7: Commit** — `git add frontend/src/components frontend/src/pages frontend/src/services && git commit`.

### Task 4: Web — 7-locale strings

**Files:**
- Modify: `frontend/src/i18n/locales/<lang>/<ns>.json` for all 7 langs (the namespace the Explore form uses — locate the interests/pace keys' ns).
- Test: `frontend/src/i18n/catalog.test.js` (must pass).

**Interfaces:** Consumes Task 3's `t()` keys.

- [ ] **Step 1** Add the picker's keys (label + 4 mode names + any hint) to the `en` namespace first; reference them from Task 3's component via `t('ns:transport.…')`.
- [ ] **Step 2** Run `npm test -- catalog` → FAIL (missing keys in other 6 langs).
- [ ] **Step 3** Add the same keys to es/de/fr/hi/zh/bn with correct translations (plurals `_one/_other` if any count strings; keep placeholders/tags identical across langs).
- [ ] **Step 4** Run `npm test -- catalog` → PASS; full `npm test` green.
- [ ] **Step 5: Commit** — `git add frontend/src/i18n && git commit`.

### Task 5: Parity doc

**Files:** Modify `docs/Feature-Parity.md`.

- [ ] Add a "Transport mode picker" row: Web ✅ (this phase), Android ⏳ pending, iOS ⏳ pending (separate repos). Commit.

---

## Final verification (before the review package)

- [ ] `cd backend && python3 -m pytest -q` — green (bar the 2 known, pre-existing `test_share_card` font-coverage failures, which are container-only).
- [ ] `ruff check backend/ deploy/ infrastructure/gcp/` **and** `ruff format --check backend/ deploy/ infrastructure/gcp/` with the **CI-pinned ruff** (`ruff==0.15.13` from `backend/requirements-dev.txt`) — clean (local newer ruff differs; CI uses the pin).
- [ ] `cd frontend && npm test` green; `npx eslint src/ --max-warnings 0` clean.
- [ ] Manual reasoning check: a search with no picker interaction sends no `transport_modes` (or None) → identical behaviour to today.
- [ ] **Elephant 🐘 + Goldfish 🐠 whole-branch review** (fresh reviewers), then PR → CI green → merge to `main` (auto-deploys).
