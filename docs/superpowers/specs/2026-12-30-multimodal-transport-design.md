# Multi-Modal Transport (Trains, Buses & Mixed Routes) — Design

**Status:** APPROVED (owner, 2026-12-30) · **Date:** 2026-12-30 · **Owner:** Rupak
**Author process:** superpowers brainstorming → (this doc) → writing-plans

---

## 1. Intent & the "why"

Today the Explore search form is **airport-centric**: origin, destination and
every intermediate stop resolve to IATA airport codes, and the only "how do I
get there" answer the app produces is **flights**. Many real places have no
airport and are reached by **train or bus** (Interlaken, Cinque Terre, Hampi,
Siena, most of intra-Europe and intra-India travel). A best-in-class, world's-
best travel planner (our North Star) must answer *"what's the best way to get
there — fly, train, bus, or a mix?"* the way Rome2Rio does, and must let the
traveller **choose which modes they want**.

This feature makes the Explore form and the trip results **multi-modal**:

1. Every place also maps to its **nearest train station and bus station/stop**,
   not just its nearest airport.
2. The search form gains a **multi-select mode picker** — the traveller can
   choose any combination of **flights, trains, buses, and mixed** routes.
3. Results gain a **"How to get there"** comparison for the main route **and
   each stopover leg**: flight vs train vs bus vs mixed, with duration, price
   (real where we can, labelled estimate otherwise), and CO₂e.

**Who it's for:** every traveller, but it is transformational for travellers in
rail-dense regions (Europe, Japan, India) and for anyone whose destination has
no airport. It raises the app from "flight planner" to "journey planner."

---

## 2. Goals / Non-goals / Anti-goals

### Goals
- G1. Resolve any place to its nearest **airport, train station, and bus
  station/stop** (within sensible distance), reusing the existing
  distance/`nearest_place` machinery.
- G2. A **multi-select transport-mode picker** in the Explore form (known-trip
  mode first; compare/discover later), threaded additively through the request.
- G3. A new **Transport ("How to get there") section** in `/search` results and
  a standalone single-agent route, that compares the selected modes for the main
  route and each stopover leg, and proposes **mixed-mode** routes.
- G4. **Real-first hybrid** data: real transit options from **SerpAPI**
  (`google_maps_directions`, transit mode) when available; otherwise a **clearly
  labelled AI estimate**. Never an unlabelled guess.
- G5. **Honest money & CO₂**: every price labelled live/estimate per the money
  ledger; CO₂e from the existing `carbon_factors.json` rail/coach/bus factors.
- G6. **Absolute parity**: web + Android + iOS, all 7 locales, in the same body
  of work (or explicitly phased with parity tracked).
- G7. Fully **additive & backward-compatible** contract (older SPA/app/backend
  keep working; `/search` without `transport_modes` behaves exactly as today).

### Non-goals (this project)
- NG1. In-app **ticket booking / payment** for trains or buses (we link out, as
  with flights — never collect credentials/payment).
- NG2. **Live seat availability / real-time delays** (GTFS-RT, platform numbers).
- NG3. Replacing the airport-centric flights flow with a unified journey graph
  (Approach ②) — deliberately deferred; this design leaves a clean path to it.
- NG4. Full **GTFS ingestion / OpenTripPlanner** self-hosted routing.

### Anti-goals (would make this a failure even if it "works")
- AG1. **Inventing** a train/bus route, time, or price and presenting it as real.
  (Constitution principle 3.) An estimate that isn't visibly an estimate is a
  defect, not a feature.
- AG2. **Licence contamination**: mixing ODbL data into the dataset without
  attribution / share-alike compliance, or shipping it as if public-domain.
- AG3. **Platform drift**: landing this on web only and leaving Android/iOS
  behind (violates constitution principles 4 & 9).
- AG4. A mode the user **deselected** still driving results, or selecting "train
  only" still leading with flights.

---

## 3. Constraints (project-wide — every task inherits these)

- C1. **Never invent data** (prices/links/facts from a source or labelled
  estimate; booking opens a real `http(s)` URL; no credentials/payment).
- C2. **Tri-platform parity** (web `travel-planner`, Android
  `travel-planner-android`, iOS `travel-planner-ios`) and **7-locale i18n**
  (en es de fr hi zh bn) for every user-visible string. New strings in all 7.
- C3. **Additive, backward-compatible contracts** only. `TravelSearchRequest`
  gains optional fields with today's behaviour as the default; new stream
  section is additive; `/api/config` feature-flags it; older clients ignore it.
- C4. **Independent SPA/backend deploy**: frontend must tolerate an older backend
  (feature-detect the flag / section) and backend must keep serving the older
  SPA (no removed/renamed fields).
- C5. **Network**: the real routing path uses **SerpAPI** (`serpapi.com`,
  already allowlisted — no new host). Station data is **built offline** and
  committed (no runtime host). No GCP/VM access from this environment.
- C6. **Paid-API discipline**: reuse the SerpAPI pattern — shared client, 1-hour
  cache, graceful fallback on error/no-key, kill switch, and a **budget guard**
  consistent with the existing paid-API caps.
- C7. **Google licensing**: do **not** use Google Routes/Directions API directly
  (its terms forbid showing results beside our non-Google Leaflet/OSM map and
  bar storing steps). SerpAPI is our sanctioned Google-data pattern already.
- C8. **Place data is generated** — never hand-edit `backend/app/db/data/*`;
  extend `backend/scripts/build_place_data.py` (and keep attributions in
  `data/README.md`).
- C9. **Static-first / AI-enhanced** and **verification labels** patterns reused;
  derived/estimated sections carry no "Verified" badge.

---

## 4. Approaches considered

**① Additive Transport section + mode multi-select (CHOSEN).** Leave the flight
flow untouched. Add a new intercity transport agent + section and a mode picker;
stations/stops enrich resolution + autocomplete; carbon/budget consume the new
section. Phased, additive, parity-friendly; evolvable into ②.

**② Unified modal journey engine.** Generalize `flight_legs` into a modal graph;
flights become one mode among several feeding one journey into
itinerary/budget/carbon. Best long-term end-state, but a deep, high-risk refactor
across the request model, flights agent, orchestrator, My Plan, budget ledger,
carbon — on three platforms at once. **Rejected for v1** (risk/size); this design
keeps the door open to it.

**③ Mapping + mode filter only.** Stations/stops + a mode multi-select that only
filters which sections show; defer routing. **Rejected alone** (under-delivers),
but its mapping + filter behaviour is **folded into ①**.

**Chosen:** ① as the frame, with ③'s mapping + mode-filter inside it, SerpAPI
transit as the real source, and a tiered GeoNames-first station data layer.
(Owner decision, 2026-12-30.)

### Data-source sub-decision (owner: "take the best of all three")
A **tiered, provenance-tagged station layer**:
- **Tier A — GeoNames `RSTN`/`BUSTN` (CC-BY)**: universal global base. Same
  licence we already ship; drops into the existing offline pipeline. Good global
  rail; thin bus.
- **Tier B — trainline-eu/stations (ODbL)**: enrich **European rail** —
  better coverage + **UIC** codes (ties a station to carriers). ODbL
  share-alike handled (below).
- **Tier C — OSM / OpenRailwayMap (ODbL)**: fill gaps (bus stations, non-EU rail)
  where Tiers A/B are thin. Heaviest; added where coverage demands.

Each station row records a **`source`** (`geonames` | `trainline` | `osm`) and
each ODbL-derived layer is generated by a **committed build script** and credited
in `data/README.md`. **ODbL compliance (corrected per builder-check #5):** repo
openness + a published generator is **not** sufficient — ODbL's share-alike
attaches to the *derived database itself*, which must be offered under
**ODbL/DbCL**, not the repo's MIT licence. So any trainline-eu/OSM-derived data
artifact (e.g. a separate `stations_odbl.csv.gz`) must be **dual-licensed
ODbL/DbCL with an explicit NOTICE/attribution file**, kept distinct from the
CC-BY GeoNames base, to avoid the licence-contamination anti-goal (AG2). Whether
we take on these ODbL obligations at all, or ship **GeoNames CC-BY only**, is an
owner decision (§8). Tier precedence on conflict/dedup: a station present in multiple tiers
keeps GeoNames identity + coordinates where present, enriched with UIC from
trainline where it matches by proximity/name. (Dedup rule specified in the plan.)

---

## 5. The design (decided "how")

### 5.1 Data layer — a new `stations` table (mirrors `airports`/`features`)

- New tables `stations` (`id, source, kind, name, city, country_code, admin1,
  lat, lng, uic, osm_id, ...`) and `station_names` (folded name → station id,
  tier), mirroring `places`/`place_names` and `features`/`feature_names`.
  `kind ∈ {rail, bus}`.
- Generated **offline** by extending `backend/scripts/build_place_data.py`
  (new `build_stations.py` helper + committed `data/stations.csv.gz`), from:
  GeoNames `RSTN`/`BUSTN`, trainline-eu (EU rail + UIC), optional OSM extract.
  Attributions added to `data/README.md`.
- Seeded at startup like airports/places (`seed_*`), warmed like the airport-name
  index. Indexed on `(lat,lng)` and folded name.

### 5.2 Resolution — "nearest access point per mode"

- New `nearest_stations(place_or_point, kind, max_km) -> [Station]` in
  `places_db.py`, reusing `_km` / bounding-box logic (as `nearest_place`).
- A place resolves (as today) to airports **and** now to nearest rail/bus
  stations. A place **without** an airport still resolves for ground modes.
- `TravelSearchRequest` gains computed access points per leg (airport codes
  unchanged for flights; station refs for rail/bus), used to build the transport
  agent's prompt and (for SerpAPI) the origin/destination for the directions
  query (city/coords, not IATA).

### 5.3 Autocomplete — stations in the dropdown

- `search_airports` generalized (or a sibling `search_places`) to also return
  station rows, each tagged `kind` (`airport`/`rail`/`bus`) so the UI shows an
  icon. Airports still lead for air-served cities; stations appear for places
  without airports or when relevant. `/api/airports/search` response gains an
  additive `kind` field (older clients ignore it). Endpoint kept, superset
  behaviour.

### 5.4 Request schema (additive)

- `transport_modes: list[Literal["flight","train","bus","car"]] | None` on
  `TravelSearchRequest` (None/empty = today's behaviour = flights). **Car/driving
  is a first-class mode** (owner, 2026-12-30): it rides the same SerpAPI
  directions `travel_mode` and `carbon_factors.json` `car_average`/`car_seats`
  factors, and feeds the dependent workflows when flights are off. "Mixed" is
  not a stored mode — it's the agent combining ≥2 selected modes. Validator
  dedups/clamps; unknown values dropped (same posture as other tag fields).
- Reaches agents via the existing `agents/trip_context.py` mechanism so default
  values keep prompts & cache keys unchanged.

### 5.5 New Transport agent + section (static-first / real-first / AI-enhanced)

> **Boundary vs the existing `getting_around` agent (resolves builder-check #2).**
> `.agents/getting-around.md` today carries both `intra_city` and `inter_city`
> scope. To avoid two overlapping/contradicting sections, the new **Transport
> ("How to get there")** section owns **intercity journeys** (origin →
> destination and between every stop), and `getting_around` is **narrowed to
> on-the-ground local transport at the destination** (metro, taxi, ride-hail,
> how to get around *within* a city) — its `inter_city` scope is removed and its
> prompt/section/My-Plan updated accordingly, on all three platforms. This is the
> Rome2Rio-vs-"once you're there" split users expect.

- New `.agents/transport.md` (config-only system prompt) + `TransportAgent`
  (subclass of `ToolAgent`), loaded by `loader.py`, wired into the orchestrator
  exactly like `getting_around`.
- **Phase 0 (instant, open data):** from the station layer, emit a `transport`
  section seed: nearest access points per selected mode for the main route +
  each stopover leg, with `source: 'static'` ("Enhancing…"), so the user sees
  the honest "how you'd get there" skeleton immediately.
- **Phase 1 (real-first):** `services/serp_transit.py` calls SerpAPI
  `google_maps_directions` (`travel_mode=3`, `prefer=` the selected modes) per
  leg; maps real options (legs, duration, transfers, operators, `live_*` price
  where present) → the section, `source: 'ai'`/live. On no key / no coverage /
  error, **AI fallback** produces **labelled-estimate** routes (durations,
  indicative prices) — mirroring the flights SerpAPI→AI pattern. Mixed-mode
  routes (e.g. train + bus) are expressed as multi-leg options.
- Per-leg **CO₂e** from `carbon_factors.json` (`rail_national`/`rail_international`
  /`bus_local`/`coach`/`ferry_foot`), feeding the existing carbon card + the
  "train hint".
- **Verification/labels:** section follows the honest-label rules (estimates
  labelled; no "Verified" badge on estimated/derived data; a real SerpAPI option
  may show the usual evidence).

### 5.6 API surface (additive)

- `/api/search` stream gains a `transport` section (type `transport`), streamed
  like `getting_around` (static → enhanced re-yield).
- New `POST /api/transport` single-agent route (light_ai bucket), mirroring
  `/api/getting-around`, for the Results-page panel / re-fetch and mobile.
- `GET /api/config` `features.multimodal_transport` (+ `features.live_transit`
  when SerpAPI key present), for feature-detection.
- `GET /api/airports/search` response: additive `kind`. Optionally
  `GET /api/stations/search` if cleaner; decided in the plan.

### 5.7 UI — the multi-select mode picker + "How to get there"

- **Web:** a `TransportModePicker` (multi-select chips: Flights / Trains / Buses,
  "mixed" implied when ≥2) in the Explore known-trip form (and later
  compare/discover), wired into `form.transport_modes`; `AirportSearch`
  dropdown shows a mode icon per `kind`; a `TransportSection` on Results renders
  the per-leg comparison (flight/train/bus/mixed) with duration, price
  (live/estimate chip), CO₂, and deep links; deselecting flights suppresses the
  flights section and leads with transport. My Plan can select a transport
  option per leg (phase 2). All strings in 7 locales.
- **Android & iOS:** mirror the picker, the dropdown icons, and the section,
  per the frozen cross-platform contract and `docs/Feature-Parity.md`.

### 5.8 Carbon / Budget / My Plan integration (phased)

- Carbon: ground-mode legs feed `services/carbon_*` (factors already present);
  the "train hint" becomes actionable ("take the train, save X kg").
- Budget/money ledger: a chosen transport option's price enters `trip_cost.py`
  with correct per-party/per-person semantics and live/estimate basis.
- My Plan: a transport option per leg becomes a selectable plan item (parity).

---

## 6. Phasing (each phase ships working, tested, parity-complete)

- **Phase 1 — Data & resolution (backend):** stations table + offline generator
  (Tier A GeoNames first; B/C added), `nearest_stations`, autocomplete `kind`.
  *Shippable:* non-airport places resolve to stations; dropdown shows them.
- **Phase 2 — Mode picker + request plumbing:** `transport_modes` additive field;
  web + Android + iOS pickers; `/api/config` flag. *Shippable:* users choose
  modes (no routing yet; flights still answer).
- **Phase 3 — Transport agent + section (hybrid):** `.agents/transport.md`,
  `TransportAgent`, `serp_transit.py` (SerpAPI→AI fallback), Phase-0 static seed,
  orchestrator wiring, `/api/transport`, web + mobile section. *Shippable:* the
  full "How to get there" comparison incl. mixed routes.
  - **Entry gate — SerpAPI transit spike (resolves builder-check #4).** Before
    committing the SerpAPI mapping as the primary source, spike
    `google_maps_directions` (`travel_mode=3`) with a **real key** on
    representative intercity pairs (e.g. Zürich→Interlaken, Paris→Lyon,
    Delhi→Agra, Rome→Florence) to confirm it returns usable rail/bus itineraries
    **and** whether it ever carries fares. Google Maps transit is known to be
    weak/empty for some intercity journeys and rarely returns ticket prices, so
    the realistic expectation is that **labelled AI estimates carry much of the
    load** — which the hybrid posture (G4) already permits. The spike's result
    tunes how much to invest in the SerpAPI path vs. the estimate path, and the
    honesty copy ("estimated" dominates where live data is absent). Never an
    unlabelled guess (AG1).
- **Phase 4 — Carbon / budget / My Plan integration + stopover coverage polish.**
- **Phase 5 — trainline-eu + OSM enrichment** (Tiers B/C) and compare/discover
  mode support.

(Each phase is a candidate PR; later phases can be re-scoped once Phase 1–3 land.)

### Review model (standing, per owner) — elephant-goldfish
Every phase branch gets a **fresh-eyes whole-branch review** before its PR/merge,
run as **two passes**:
- **🐘 Elephant (full-context):** does it fit the architecture, honour the
  constitution (never-invent-data, tri-platform parity, additive/backward-compat
  contracts), and fix the *whole class* of the problem (robust, future-proof)?
- **🐠 Goldfish (zero-context fresh eyes):** read each change cold — would someone
  with no memory of why it was written understand it, spot a hidden assumption,
  a missing guard, a diff that doesn't explain itself?
Both passes, on every phase, web + Android + iOS, before merge.

---

## 7. What's left to the builder (plan will pin these)

- Exact `stations`/`station_names` schema, dedup/precedence rules across tiers,
  and the offline generator's source URLs + licence notes.
- `nearest_stations` thresholds (max km per mode; when a place "has no station").
- SerpAPI `google_maps_directions` request/response mapping for transit legs
  (field names, operator/price extraction, how origin/dest are expressed).
- The AI fallback prompt + JSON schema for estimated routes (+ estimate labels).
- Budget guard parameters for the new SerpAPI usage.
- UI component specifics, icons, and the 7-locale keys.
- Android/iOS contract additions (kept frozen/additive).

---

## 8. Open decisions for the owner

Raised in one round after the elephant (builder-check) + goldfish review. The
builder-check's other findings (#2 getting_around boundary, #4 SerpAPI spike
gate) were settled in §5.5 / §6.

- **D1 — Flights-deselected = a genuinely flightless trip? (builder-check #1)**
  When the traveller deselects flights (e.g. "train only" to a no-airport place),
  flights weave through pricing_advisor (needs ≥3 flights), `carbon_daily`,
  layover details, fare calendar, stress-test, My Plan, budget ledger, and the
  itinerary's hardcoded "Arrive/Departure flight" slots. **Recommendation:** the
  flights agent is **skipped** and those flows gain "no-flights" paths (the
  honest, AG4-correct behaviour — bigger, but the headline no-airport case
  works). Alternative: keep flights always computed, just hidden when deselected
  (smaller, but a deselected mode still drives results — violates AG4's spirit).
- **D2 — City-level selection, or pin a specific station? (builder-check #3)**
  **Recommendation (v1):** the traveller selects the **city**; the backend
  resolves nearest stations server-side (works today — `resolve_place` already
  returns coordinates for airport-less places; no new client field, no change to
  the IATA-code-based `AirportSearch` value model). Station-level pinning ("depart
  Zürich HB") becomes a later enhancement (new origin/destination value model +
  contract). Alternative: station-level pinning in v1 (richer control, but
  reworks the request contract + autocomplete now).
- **D3 — ODbL posture for Tiers B/C (builder-check #5).** Take on ODbL/DbCL
  dual-licensing of the derived station artifact to gain trainline-eu (EU rail +
  UIC) and OSM coverage (Phase 5) — or stay **GeoNames CC-BY only** and drop the
  ODbL tiers (simpler, cleaner licence story, thinner EU-rail/bus coverage)?
  **Recommendation:** proceed GeoNames-first for Phases 1–4; decide B/C at Phase 5
  once we see coverage gaps. (Not a Phase 1–3 blocker.)

### Owner resolutions (2026-12-30) — APPROVED, design is final
- **D1 → Skip flights entirely** when deselected. The flight-dependent flows
  (pricing advisor, per-day carbon, layover, fare calendar, stress-test, My Plan,
  budget ledger, itinerary arrival/departure slots) are fed the chosen **ground
  mode(s)** — train/bus/**car (driving)** — instead. **Hard rule: zero
  regressions, zero breaking changes** — when `transport_modes` is unset/default,
  every one of these flows behaves byte-for-byte as today; the ground-fed paths
  activate only when flights are deselected.
- **D2 → City-level, server-side resolution.** Must be **efficient, optimal,
  accurate and blazingly fast**: indexed SQLite lookups over the committed
  offline station layer + bounding-box pre-filter (as `nearest_place`), cached;
  no network on the resolution path.
- **D3 → GeoNames-first (CC-BY) for Phases 1–4**, and **start the ODbL legal
  housekeeping in parallel now** (dual-license the derived artifact ODbL/DbCL +
  NOTICE, attribution plumbing) so the richer **trainline-eu/OSM** tiers can be
  incorporated at **Phase 5** without a late scramble.
- **Execution mandate:** incremental commits + merges (each green PR
  auto-deploys to prod); drive the full feature to production; per-phase
  elephant-goldfish review before each merge; tri-platform parity throughout.
  _Note: the standing merge authorization covers `travel-planner` and
  `travel-planner-android`; **iOS merges need explicit owner permission** and
  will be surfaced at that point._

---

## 9. Calls I made (for review)
- SerpAPI (not Google Routes API) as the real transit source — Google's terms
  forbid use beside our non-Google map (C7).
- GeoNames-first tiered data (Tier A default), ODbL tiers isolated + attributed
  (and, per builder-check #5, dual-licensed ODbL/DbCL when adopted).
- "Mixed" is an agent behaviour, not a stored mode.
- `transport_modes` empty/None = today's flights-only behaviour (backward compat).
- Deliver in phases (above); full unified journey engine (②) deferred.
- **Transport section owns intercity; `getting_around` narrowed to destination-
  local transport** (builder-check #2) — removes the overlap.
- **Phase 3 opens with a SerpAPI-transit spike** on a real key; estimates may
  dominate and that's acceptable under the labelled-estimate rule (builder-check
  #4).

## 10. Review log
- **🐘 Elephant pass** (fresh-context builder-check subagent, 2026-12-30): 5
  findings — #2/#4 settled in-doc, #1/#3/#5 raised as owner decisions D1–D3.
- **🐠 Goldfish pass** (zero-context fresh read): confirmed the main stand-alone
  gap was the city-vs-station inconsistency (now D2); no further blocking issues.
  Per-phase elephant-goldfish whole-branch reviews (web + Android + iOS) remain
  the merge gate (§6).
