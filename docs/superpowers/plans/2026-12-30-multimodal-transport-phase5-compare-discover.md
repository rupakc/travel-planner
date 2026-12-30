# Multi-Modal Transport — Phase 5 (part A): compare / discover mode support

**Status:** in progress · **Date:** 2026-12-30 · Spec:
`docs/superpowers/specs/2026-12-30-multimodal-transport-design.md` (Phase 5, §8 D1).

Scope: make `POST /api/compare/destination` and `POST /api/discover` honour
`transport_modes`, consistently with `/search`. **Out of scope** (this branch):
Tier B/C station data (trainline-eu / OSM) — needs ODbL effort + OSM extract
hosts that are not in this environment's network allowlist.

Hard rules (constitution / design): zero regressions when `transport_modes` is
unset/default (byte-identical prompts, cache keys, responses); additive fields
only (independent SPA/backend deploy); money ledger (a transport `price` is
`{amount, currency, per, basis}`, estimate basis, never observed; a missing
price is unknown and listed, never $0); never invent data; TDD.

## Tasks (each: failing test first → implement → green)

1. **Compare summary helper honours ground transport.**
   `services/compare.py`: `summarize_destination(..., transport=None)` gains an
   additive `transport` summary (cheapest ground option for the single
   origin→destination leg, via `transport_carbon.cheapest_option`), and
   `_estimate` uses the ground cost as the "getting there" cost when flights are
   deselected (`flight is None`). Round trip = there + back (×2); one-way ×1.
   USD only (no currency guessing). Default call (no transport) → identical
   output. *Test:* `test_compare.py` — transport cost driver + byte-identical
   default (characterization).

2. **Compare route runs the TransportAgent when flights are deselected.**
   `api/routes/compare.py`: when `not wants_flights(request)`, skip the flights
   agent and run `TransportAgent` instead; feed the result to
   `summarize_destination(transport=...)`. Spend-cap/partial/502 logic covers
   the active "getting there" piece. Default → flights path unchanged.
   *Test:* route test with a ground-only payload; default path untouched.

3. **Discover threads `transport_modes`.**
   `schemas/request.py`: `DiscoveryRequest` gains the additive `transport_modes`
   field (same validator/posture as `TravelSearchRequest`; digest already
   excludes it when `None`). `agents/discovery_agent.py`: when ground-only, the
   prompt tells the model to suggest overland-reachable destinations, base the
   cost estimate on ground travel (not flights), null `flight_duration_*`, and
   fill an additive `transport_label`. Default (flights) → prompt/cache
   unchanged (characterization test).

4. **Frontend parity (web).** Add `TransportModePicker` to compare + discover
   forms; thread `transport_modes`. `CompareTable` renders the transport cost
   driver row; discover card renders `transport_label`. New i18n strings in all
   7 locales.

5. **Docs:** `docs/Feature-Parity.md`, `docs/API-Reference.md` (web ✅ /
   Android ⏳ / iOS ⏳).

## Verification
- `cd backend && python3 -m pytest -q -p no:cacheprovider` (full suite; the two
  container-only font failures in `test_share_card.py` are pre-existing).
- Pinned ruff venv: `ruff format` + `ruff check`.
- `cd frontend && npm test`; `npx eslint src/ --max-warnings 0`; i18n catalog.
