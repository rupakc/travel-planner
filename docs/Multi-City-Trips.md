# Multi-City Trips

Travel Planner supports full multi-stop journeys — e.g. **New York → Paris → Rome → Barcelona → New York** — with every section of the results page covering every stop, in the exact order you entered them.

## Requesting a multi-city trip

The **"To" city is the final destination**; any added stops are intermediate cities visited **on the way** there. The `destinations` list is the full journey in travel order — stops first, final destination last — and `destination` is that final city:

```json
{
  "origin": "NYC",
  "destination": "Barcelona",
  "destinations": ["Paris", "Rome", "Barcelona"],
  "departure_date": "2026-09-10",
  "return_date": "2026-09-19",
  "destination_nights": [2, 3, null],
  "nationality": "American"
}
```

`destination_nights` is optional and aligned with `destinations`: set exact nights for any stop and leave the rest `null` — unspecified cities (typically the final destination) share the remaining days automatically.

On the Search page, enter your final destination in **To**, then add up to **3 stops** in the order you'll pass through them (4 cities in all); each stop has an optional nights field (1–30).

**Single-city only:** the fare calendar, Google's price insights and Compare mode work only for single-destination trips. `POST /api/flights/fare-calendar` and `POST /api/compare/destination` answer multi-city requests with `422`.

## How days are allocated — `city_stays`

Cities with explicit `destination_nights` get exactly those days; the remaining days are split proportionally across the rest (`TravelSearchRequest.city_stays` in `backend/app/schemas/request.py`). With no nights specified, an *N*-city trip of *D* days uses `round(i × D / N)` boundaries so every date is covered exactly once regardless of how unevenly the division falls:

| City | Start | End (move-on day) | Nights |
|---|---|---|---|
| Paris | Sep 10 | Sep 13 | 3 |
| Rome | Sep 13 | Sep 16 | 3 |
| Barcelona | Sep 16 | Sep 19 | 3 |

Each stay's `end_date` is the day the traveler moves on — it equals the next city's `start_date`, and the last city's end is the return date.

## Flights — one search per leg

`flight_legs` decomposes the journey into one-way legs: origin → city₁ on the departure date, an inter-city hop on each move-on day, and last city → origin on the return date.

The flights pipeline (`backend/app/services/serp_flights.py::search_multi_city`) then:

1. Resolves every endpoint to up to 3 scheduled airport codes with `lookup_city_iata` (local database only; see [Place and Airport Data](Place-and-Airport-Data.md)). A city that is ambiguous, such as "Valencia" without a country, resolves to nothing, and that leg falls back to an AI estimate.
2. Fires **parallel one-way Google Flights searches** (SerpAPI, `type: "2"`) — one per leg, with a 20 s timeout and one retry per leg.
3. Tags every result with `leg_index`, `leg_from`, `leg_to`, `leg_date`, and `city`, keeps the top 5 per leg, and sorts legs into the user's journey order before returning.
4. Any leg SerpAPI cannot serve (timeout, zero results) is **AI-filled** with realistic estimates (`FlightsAgent._ai_fill_legs`, marked `source: "estimate"`), so no leg ever shows an empty row.

If SerpAPI is unavailable entirely, the AI agent produces all legs from a prompt that lists each leg explicitly and demands `leg_index` per result; `FlightsAgent._group_legs` regroups the flat output into ordered legs.

The UI renders one group per leg ("Leg 1 · NYC → Paris · Sep 10") and lets you pick **one flight per leg**, with a running total for the chosen combination.

## Every section covers every stop

Specialist prompts carry a **mandatory coverage** block with per-city quotas so no stop is skipped:

| Section | Per-city quota |
|---|---|
| Places to See | 4–6 (with per-city Serper search context) |
| Walking Tours | each city crawled separately, topped up to ≥ min(4, available) |
| Activities | ≥ 5 |
| Hotels | ≥ 3 |
| What's On (events) | 2–4 |
| Getting Around | intra-city options per city + inter-city hops (train/bus/flight) |

Every result carries a `city` field, rendered as a 📍 city chip on each card so items are easy to attribute at a glance.

## What the stays cost

A hotel on a multi-city trip is for one city, so the money ledger (`backend/app/services/trip_cost.py`, web `utils/tripCost.js`, Android `TripCost.kt`; shared cases in `backend/tests/fixtures/trip_cost/cases.json`) prices it for **the nights of its own city only**: nightly rate × that city's nights from `city_stays` × rooms (one room per two travellers). It is never multiplied by the whole trip.

- **Which city a hotel is in.** By its `city` when that names one of `destinations` (first part of the name, case and accents ignored: "rome, italy" is "Rome, Italy"). The apps keep stops as airport codes, which a city name cannot be matched to, so two more things help, in this order: the cities the app has already looked up for those codes (passed to the ledger as `stop_names`; the ledger itself never looks anything up), and the `stop_index` the hotels agent's results carry (0-based, written by the server after the model answers; a hotel in none of the trip's cities gets none). The second covers plans saved before `stop_index` existed.
- **The total on a hotel card.** With a return date the agent is told each city's nights, and the server sets a placed hotel's `total_price_usd` to its nightly rate × its own city's nights. When no total would be true of "the stay" (no return date, so nobody knows the nights; or a city visited twice for different lengths) the total is removed and the card shows the nightly rate alone. Without a return date the prompt states no stays and asks for no total.
- **A city visited twice** (Rome → Florence → Rome, or two airports of one city). In a search a hotel there is an option for each of those stays, each priced for its own nights, so the budget can still be judged. In My Plan the one picked hotel is one stay, the first; the later visit is a stay of its own with no hotel. Lines and missing stays of such a city carry `visit` (1, 2, …) and are worded with their stop ("stay in Rome, stop 3 of the trip").
- **Whole numbers.** Travellers, rooms, nights asked per city and `stop_index` count when they are whole numbers, however written (2 and 2.0 are the same in JSON, and a browser cannot tell them apart); 2.5, "2" and `true` do not. Nights too many for the trip are not dropped: as on the server, none of the asked nights is then honoured.
- **A search** (the Trip Health Check's budget check) gets one stay line per city, from the cheapest to the dearest hotel there. A city with no hotel that can be priced is an unknown part (`no_hotel`, `no_price` or `no_dates`), named in the sentence ("…because this part of the trip has no price: the stay in Rome").
- **My Plan** holds one hotel. It is priced for its own city, and every other city is listed as "stay in Rome (no hotel picked)": an item without a price, never counted as $0. The budget line therefore reads "cannot tell" until every city's stay has a price. Picking one hotel per city is not possible yet.
- **A hotel that cannot be placed** (no `city`, or a city that is not on the trip) has no price, with reason `no_city` or `city_not_in_trip`; the other stays are then not guessed.
- **Without a return date** the split of the trip is not known, so a nightly rate cannot be multiplied (`no_dates`).
- The split rounds a half to the even number, like Python's `round` on the server: 5 nights over two cities is 2 + 3. The web and Android mirrors (`allocateDays`) do the same.

## Journey order is guaranteed, twice

LLM output order is not trusted:

- **Backend** — flight legs are sorted by `leg_index`; weather days are sorted by *(stay order, date)*.
- **Frontend** — `orderSectionByCity` (`frontend/src/utils/orderSectionByCity.js`) stable-sorts every city-tagged section list by the index of its city in your entered stop order, the moment results arrive.

The itinerary agent is instructed to visit cities **in exactly the order requested** — it never reorders your route.

## Weather per stay

`WeatherAgent` forecasts each city only for the dates you are actually there:

- Trips starting within 16 days use the **Open-Meteo** forecast per stay (free, no key needed).
- Further-out trips fall back to one LLM climate-estimate call covering all stays. The parser tolerates the model nesting output per city (`_flatten_days`), assigns each day's city **authoritatively from the stay date ranges**, dedupes hand-over dates, and sorts by stop order.

The UI groups day cards under a 📍 header per city, in journey order.

## Visas across countries

For multi-country routes the visa agent evaluates entry requirements for **every country** on the itinerary against your nationality, residence permits, and existing visas — not just the first stop.
