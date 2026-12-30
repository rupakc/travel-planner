# Destination = the city the traveller typed (content), airport/station only for transport — design

**Date:** 2026-12-30
**Status:** approved (owner directive, 2026-12-30) — proceed comprehensively, elephant-goldfish review, E2E, zero regressions.

## Intent & why

A traveller who types a town with no airport of its own — **Hoi An** — currently
sees the mapped **Da Nang (DAD)** in the Search form, and every content section
(places to see, hotels, activities, what's on, gastronomy, shopping, walking
tours, visa, sim, tips, forex, getting-around, place-facts, itinerary) is
searched for **Da Nang**, not Hoi An. That is wrong: the city the traveller
typed is the subject of the trip.

**Target behaviour.** The Search form shows the **typed city** (Hoi An). The
city string, verbatim, is what every **content** section searches, across all
three tab panels (Discovery, Itinerary Studio, Logistics & Wallet). The mapped
nearest **airport / train station / bus stop** is used **only** in the
transport & flights sections.

## What the recon established (the favourable architecture)

The backend already separates the two meanings:

- `TravelSearchRequest.destination` — the display/search string, read by **every
  content and static agent** (`request.destination` / `request.destinations`).
- `TravelSearchRequest.destination_iata` (`exclude=True`) — the resolved IATA
  code(s), read **only** by flights (`serp_flights`, `flight_links`) and derived
  for transport.

So **no content agent needs changing** in principle: they already read
`request.destination`. The defect is that the **typed city never reaches the
backend** as `destination`:

1. **Frontend (primary loss).** `AirportSearch` only offers **airport** rows
   (`/api/airports/search` returns `kind:"airport"` only) and `handleSelect`
   emits `airport.iata_code`. Typing "Hoi An" surfaces the DAD/Da Nang airport
   row; picking it stores `destination="DAD"`. The town is never selectable.
2. **Backend (benign).** `resolve_iata_codes` turns a bare code ("DAD") into the
   display string "Da Nang, Vietnam" and fills `destination_iata="DAD"`. A plain
   typed city ("Hoi An") is left **verbatim** and `destination_iata` is derived
   via `lookup_city_iata` ("Hoi An" → "DAD"). So once the frontend sends the
   city, the backend already does the right thing.

`_autocomplete_places` (behind `search_airports`) already matches the town
("Hoi An" → place row with `name`, `country_code`, `airports=["DAD", …]`,
`lat/lng`) — it just collapses it into airport rows. The town identity is
available; it is simply not surfaced.

## Approaches considered

1. **Change each content agent to re-derive the city from the code.** Rejected:
   touches ~15 agents, fights the existing clean split, and there is no reliable
   code→typed-city map (DAD→"Da Nang", never "Hoi An").
2. **Surface the town as a selectable autocomplete row; emit the city; let the
   backend derive the airport (chosen).** Minimal, matches the real data model
   (a traveller picks a *destination city*, the airport is derived), and needs
   **no content-agent change**. Backward-compatible across the independent
   SPA/backend deploy.
3. **Always send the city, never the code, even for explicit airport picks.**
   Rejected: a user who explicitly picks "JFK" means that airport; re-deriving a
   metro code from "New York" would regress flight specificity. Keep: city row →
   emit city; airport row → emit code (today's behaviour).

**Chosen: ②.**

## The design (how)

### Backend — surface city rows (additive, opt-in)

- Extend the autocomplete to optionally return **`kind:"city"`** rows in addition
  to `kind:"airport"` rows. A city row carries `name` (the town, e.g. "Hoi An"),
  `country`, `country_code`, `admin1`, and `airports` (mapped IATA codes,
  best-first, for the "nearest airport" sublabel and as a hint) — **no
  `iata_code`**.
- Gated by an **opt-in query param** so the independent deploy is safe:
  `GET /api/airports/search?q=…&include=places`. The new SPA sends it; the old
  SPA omits it and receives today's airport-only rows **byte-identically**.
  - Old SPA + new backend → param absent → airport-only (unchanged). ✅
  - New SPA + old backend → param ignored → airport-only → the SPA degrades
    gracefully (town not offered; typed-string submit still works). ✅
- Built from the place rows `_autocomplete_places` already reads (`p.name`,
  `p.country_code`, `p.airports`, `admin1`). Ranked so an exact/prefix town name
  leads. Only places that have a linked airport are surfaced for now (Hoi An
  does); a rail-only town with no linked airport is a later extension (noted).
- `resolve_iata_codes` unchanged: a city string stays verbatim in `destination`;
  `destination_iata` is derived. Confirm a city with no resolvable code yields
  `destination_iata=None` and the flight path's existing None-handling holds.

### Frontend — pick the city

- `AirportSearch` fetches with `include=places`; renders city rows **first**
  (preferred for a destination), each with a "nearest airport: Da Nang (DAD)"
  sublabel. `handleSelect`:
  - **city row** → `emit(cityString)` (e.g. "Hoi An, Vietnam"), display the city.
  - **airport row** → `emit(iata_code)` (unchanged), display as today.
- Feature-detect: if the response has no city rows (old backend), behave exactly
  as today. Applies to origin, destination and multi-city stops (the backend is
  symmetric: `origin`/`origin_iata`, each stop verbatim with codes re-derived for
  flight legs).

### What is explicitly unchanged

- All content/static agents keep reading `request.destination` / `destinations`.
- Flights read `request.*_iata`; transport resolves coords/stations via
  `resolve_place(request.destination)` and codes via `lookup_city_iata`.
- Results header / recent searches / plans: a city string is not an IATA code,
  so `useAirportCities` passes it through unchanged → the typed city shows.

## Risks / zero-regression focus (elephant-goldfish review targets)

1. **Independent deploy** — the `include=places` gate must keep `/airports/search`
   byte-identical without the param (old SPA unaffected); the new SPA must not
   break against an old backend that ignores the param.
2. **Explicit airport pick ("JFK", "DAD")** must still emit the code and resolve
   the specific airport — no metro re-derivation regression.
3. **Origin** stays a departure point; emitting a city for origin must still
   derive `origin_iata` and not change flight specificity for an airport pick.
4. **Multi-city stops** — each stop verbatim as a city; `flight_legs`/SerpAPI must
   still re-resolve each to a code; coverage/`multi_city_context` read cities.
5. **Cache key** — `destination` is in `request_digest`, `*_iata` are not;
   storing "Hoi An" instead of "Da Nang, Vietnam" re-namespaces the cache
   (desirable: Hoi An ≠ Da Nang) — a one-time, harmless reset.
6. **Grounding country filter** (`services/grounding.py`) must still derive the
   right country from `resolve_place("Hoi An")`/`destination_iata` (VN) so items
   aren't wrongly dropped/kept.
7. **Serper places query** must return useful data for an airport-less town
   ("Hoi An"); confirm the Google context is for the town, not the airport.
8. **Content/transport audit** — grep every agent to confirm none reads
   `destination_iata` for content and none of flights/transport relies on the
   display name where it must use a code/coords.

## Parity

Web first (defines the contract). `docs/Feature-Parity.md` updated; Android & iOS
mirror the city-selectable picker and the "content=city / transport=airport"
rule per the frozen cross-platform contract (Android separate repo; iOS needs
explicit owner permission to merge).
