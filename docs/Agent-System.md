# Agent System

How agents are defined and executed, what each one does, and how static data and verification wrap around them.

---

## Agent definitions

Each agent's system prompt lives in `.agents/<name>.md` at the repo root: YAML frontmatter with `name` and `description`, followed by the prompt body.

```markdown
---
name: flights
description: Expert flight search specialist — finds available round-trip flights ...
---

You are a flight search specialist...
```

`backend/app/agents/loader.py` reads the file into an `AgentDefinition(name, description, system_prompt)`. The directory comes from `AGENTS_DIR` (default `<repo>/.agents`). Changing an agent's behaviour usually means editing its prompt; the Python class builds the user prompt and post-processes the JSON.

There are 24 definition files:

| `.agents` file | Python class (`backend/app/agents/`) | Used by |
|---|---|---|
| `flights.md` | `flights_agent.py` | search, `/flights`, compare, chat fallback |
| `weather.md` | `weather_agent.py` | search, compare |
| `hotels.md` | `hotels_agent.py` | search, `/hotels`, compare, chat |
| `activities.md` | `activities_agent.py` | search, `/activities`, chat |
| `places.md` | `places_agent.py` | search (`places_to_see`) |
| `walking_tours.md` | `walking_tours_agent.py` | search, `/walking-tours` |
| `walking_tour_about.md` | `walking_tour_about_agent.py` | search, `/walking-tours`: the last-resort `about_ai` for a tour whose provider text is cut off |
| `events.md` | `events_agent.py` | search, `/events`, chat warnings |
| `visa.md` | `visa_agent.py` | search, `/visa`, compare, chat |
| `sim.md` | `sim_agent.py` | search, `/sim`, chat |
| `tips.md` | `tips_agent.py` | search, `/tips`, chat |
| `emergency_card.md` | `emergency_card_agent.py` | search |
| `getting-around.md` | `getting_around_agent.py` | search, `/getting-around`, chat |
| `forex.md` | `forex_agent.py` | search, `/forex` |
| `place_facts.md` | `place_facts_agent.py` | search (`facts`, after the crawler's Phase 0 facts), `/place-facts`; see [Place Facts](Place-Facts.md) |
| `packing_list.md` | `packing_list_agent.py` | search (deferred) |
| `pricing_advisor.md` | `pricing_advisor_agent.py` | search (deferred) |
| `itinerary.md` | `itinerary_agent.py` | search Phase 2, `/itinerary` |
| `stress_test.md` | `stress_test_agent.py` | search (after the itinerary), `/stress-test` |
| `discovery.md` | `discovery_agent.py` | `/discover` |
| `layover.md` | `layover_agent.py` | `/layover` |
| `link_import.md` | `link_import_agent.py` (via `services/link_import.py`) | `/import/extract` |
| `chat.md` | `chat_agent.py` | `/chat` |
| `chat-itinerary.md` | `chat_itinerary_agent.py` | chat comprehensive planning |
| `orchestrator.md` | none | Descriptive only; the orchestrator is the Python `TravelOrchestrator` |

---

## Execution: `BaseAgent`

`backend/app/agents/base_agent.py`:

- **One API call per attempt.** `execute(prompt)` calls `core.llm.generate` with role `agent` (Gemini 3.5 Flash-Lite on Gemini, Claude Haiku 4.5 on Anthropic; see [Architecture](Architecture.md#models)), `max_tokens` 16384, JSON output, the definition's prompt as the system prompt (plus "Return ONLY valid JSON") and the agent's prompt as the single user message (text, or text and image blocks for vision). No tools are passed to the model.
- **Concurrency.** A global semaphore limits concurrent calls to `AGENT_MAX_CONCURRENCY` (default 6), so a burst of agents does not trip the organisation's rate limits. The SDK client also retries 429/5xx 3 times on its own.
- **Retries.** Up to 4 attempts. Rate-limit, overload and connection errors back off `min(2^n, 10)` seconds; other errors back off `2n` seconds.
- **Token cap.** If a response stops at `max_tokens`, the next attempt adds a "be compact" instruction instead of repeating the same request.
- **JSON parsing** (`_parse_json`), three strategies: parse the whole text, extract a fenced code block, then take the outermost `{...}`.
- **Failure.** After the last attempt the agent returns `{"error": "..."}` rather than raising. When the monthly AI spend cap has tripped it returns `{"error": "AI limit reached for this month — try again on the 1st.", "error_code": "ai_limit"}` at once, without retrying.

`ToolAgent` (a `BaseAgent` subclass) adds `enrich(data)`, which the orchestrator runs in the background after the first result has streamed; a changed result is streamed again. Flights (LLM results only), hotels, activities, places, visa, sim, tips, getting around and forex override it to look up real links (DuckDuckGo through `web_tools.py`, at most 4 concurrent searches; Serper as a second tier for activities and places when `SERPER_KEY` is set). Only hotels, activities and places_to_see mark their first yield as verification-pending.

Every specialist subclass overrides `run(request)` to build its user prompt and post-process the result. No agent has its own API plumbing.

---

## The specialists

**Flights.** With `SERPAPI_KEY`, live Google Flights results via SerpAPI (`services/serp_flights.py`), marked `live_fare`; single-city results may carry Google's `price_insights`. Multi-city trips search one leg at a time (see [Multi-City Trips](Multi-City-Trips.md)). Without a key, or for legs SerpAPI cannot serve, the LLM produces estimates.

**Weather.** Open-Meteo forecast when the trip starts within 16 days and the city has coordinates (`utils/geo.py`), otherwise an LLM seasonal estimate. Multi-city trips get a forecast per stay.

**Hotels.** Options across budget tiers (luxury, premium, mid-range, budget); links are searched and checked during enrichment. With a budget the agent is asked only for the tiers that fit it (see "Results within the budget" below).

**Activities.** Activities matched to the traveller's interests. The model itself assigns each activity a relevance `similarity_score`; there is no embedding model in the code base.

**Places to See.** Landmarks and sights. With `SERPER_KEY`, Google Places data from Serper is passed to the model; otherwise the model works alone.

**Free Walking Tours.** `services/walking_tours.py` crawls the public city pages of GuruWalk, FreeTour.com, FreeWalkingTour.com and SANDEMANs NewEurope (free and pay-what-you-wish tours only; cached per provider and city). The LLM only picks and explains tours by candidate id, so every URL comes from the crawl. Each city is topped up to at least `min(4, available)` tours; if the LLM fails, a rating-and-reviews ranking is used. The About text is the provider's own, whole: a listing teaser is completed from the tour's page (`enrich_tour_details`), a text the provider itself cut off ends at its last complete sentence with `about_truncated: true` (`finalize_about`; never an ellipsis of ours), and only then — and only when the **opt-in** `WALKING_TOUR_ABOUT_AI_ENABLED` is on (**off by default**) — may the `walking_tour_about` agent write a fuller text from the tour's own record into the separate `about_ai` field; in the streaming search this runs as the section's background `enrich`, so it never delays first paint (one batched call, 25 s cap). A hard content gate (`walking_tour_about_guard`) refuses any output with numbers/links/prices not in the record, or any word-form invented time, schedule, rating, free/tip claim, language, named guide, meeting point or wrong city/country, plus any multi-word proper-noun phrase (candidate stop/landmark) that is neither in the record nor the record's own city. **The gate covers only these enumerated categories plus the proper-noun check: an LLM can still invent out-of-category specifics (an extra stop, a history or distance claim), which is exactly why the feature ships off by default.** Hyphens are folded to spaces before matching; the gate is cased-script only for the proper-noun check, which clients show under the provider's words with a plain "Written by AI" sentence.

**Events (What's On).** Festivals, concerts and markets during the dates. A `~` on a date marks a typical-season estimate.

**Visa, SIM, Tips, Getting Around, Forex.** Static-backed (see below). Forex runs several DuckDuckGo searches for current rates in parallel and has the model extract them.

**Emergency Card.** Per-city police, ambulance and fire numbers, the traveller's embassy (skipped for home-country cities), hospitals, survival phrases and local laws. The frontend can print it.

**Packing List** (deferred). Starts when activities and weather are both in; a template list is used after 120 s or on error.

**Pricing Advisor** (deferred). Starts once flights have at least 3 results; gives booking-timing advice and the data for the sparkline in the Flights section. Skipped after 120 s or on error.

**Itinerary.** Day-by-day plan with morning, afternoon and evening slots, each with `duration_hours` and `lat`/`lng`, which the frontend uses to derive estimated times. Template fallback after 60 s.

**Stress Test.** Audits the final itinerary against flights, visa and weather: pacing, timings, visa deadlines, weather clashes. Its score and colour are derived from its findings (100 − 20/8/3 per high/medium/low; `services/itinerary_optimization.py`), never the agent's own number. It does no budget arithmetic: the prompt carries the app's cost check (`services/trip_cost.py`, every amount for the whole party), and the rule-based budget check joins the verdict as `budget_check` and an `origin: "engine"` finding (`services/trip_checks.py`). Also callable with an edited itinerary through `POST /api/stress-test` (the "Re-check" button). In a search it is one half of the review loop below.

### The itinerary review loop

`services/itinerary_optimization.py` (`optimize`), run by the orchestrator after the itinerary is written. The goal: no high finding that the plan itself can fix reaches the traveller.

1. **Audit.** The stress-test agent audits the plan; the rule-based checks (`services/trip_checks.py`) are merged in. A plan with no high finding the itinerary can fix ends here: **one model call**, as before.
2. **Classify every high finding** (`actionable`), on the server:
    - a **plan fault** can be removed by changing the day plan (a tour before the flight lands, a museum on its closing day, an outdoor day on a forecast storm day, an overloaded day). The loop must clear it;
    - an **advisory** cannot (a visa that takes longer than the days left, passport validity, a vaccination, a storm season over fixed dates). No revision is spent on it and it is never dropped: it stays in `findings` with `advisory: true`, and the apps show it as a sentence with what to do.

    A rule-based (engine) finding goes by its code (`ENGINE_ACTIONABLE_CODES`, empty today: `over_budget` is never a plan fault, and it is `medium`). An agent finding goes by its category where the category settles it (`visa` is never a plan fault, `pacing` always is) and by the agent's `actionable_in_itinerary` flag otherwise; a missing flag means "plan fault", the careful reading. A finding keeps the class its id first had in a review, so the auditor cannot end the loop by calling a plan fault an advisory in a later round.
3. **Revise and re-audit, round after round.** The itinerary agent gets every plan fault still open (id, problem, day, the auditor's concrete fix) as must-fix constraints, plus the new problems a rejected attempt introduced. The auditor then gets the previous audit's findings: the targeted ones to confirm fixed (`resolved`) or report again under the same id, the others to keep their ids, and it is told to raise a new high finding only for a fault the revision introduced or the last audit plainly missed.
4. **Kept only if no worse.** A revision replaces the plan only when its audit has fewer plan faults, or as many with a score at least as good. Otherwise the plan stays and the next round tries again. An unaudited revision is never shown.
5. **The loop stops** when no plan fault is left (`stop_reason: "clean"`); after `ITINERARY_MAX_REVISIONS` rounds (`cap`, default 5); when two rounds running leave the same plan faults (`no_progress`); when less than 8 s of `ITINERARY_REVIEW_BUDGET_S` is left (`time`, default 300 s); or at once when a call answers with the AI spend cap (`ai_limit`).
6. **Last resort, by rule.** If plan faults survive and the auditor gave a `fix` hint (`{action: "move" | "remove", activity, to_day, to_time_of_day}`), `services/itinerary_fixes.py` makes that one change without a model: it moves the slot to a free part of the named day, swaps it with the slot there when the day is full, or takes it out when the auditor said the activity cannot happen on any day. It never invents anything, never touches a place the traveller required (`from_link`) or travel and hotel logistics, and does nothing when the hint does not name exactly one slot. The result is audited once and kept only if no worse, like any revision.
7. **What is left is said honestly.** A plan fault that survived everything is an open issue: `unresolved: true` in `findings`, `resolved: false` on the verdict. A plan is never reported clean when it is not.

**Cost.** A round is two model calls (one revision, one audit), each behind the global semaphore (`AGENT_MAX_CONCURRENCY`) with its own ceiling (60 s and 90 s). The worst case with the defaults is 1 + 2 × 5 + 1 = 12 calls; a clean plan is 1; a plan with one fixable fault is typically 3. The loop adds no call for an advisory. The search counts once against the `search` rate bucket whatever the number of rounds, and every call is logged as `llm_usage`.

**Score.** `score` and `overall` are derived from the final plan's findings as before (100 − 20/8/3 per high/medium/low). An advisory is a high finding and costs 20 like any other: it is a real risk to the trip, and showing it calmly does not make the trip safer. A fixed fault costs nothing, because it is gone.

**Where it runs.** `POST /api/search` and `/api/search/sync` (so every re-plan: Trip Optimization, Carbon planner, Budget planner, the fare calendar) run the full loop. `POST /api/stress-test` (Re-check) runs the same function with zero revision rounds: the same checks, classes, score and wire shape, but the plan it audits is the traveller's own edit, which we do not rewrite behind their back; a fault found there is an open issue, and Re-plan fixes it. Chat-built itineraries (the chat-itinerary agent) are not audited at all today.

**Discovery.** Powers *Surprise me* (`POST /api/discover`): five destinations with cost range, weather, visa type, flight time and match reasons. The visa type is replaced by the static visa table when it has an entry; otherwise it is shown as unverified. 30 s timeout (504), cached.

**Layover.** A mini-plan for a long connection (`POST /api/layover`, up to 48 h).

**Chat and Chat-Itinerary.** See [Chat Assistant](Chat-Assistant.md).

---

## Results within the budget

`budget_usd` is for the whole party and the whole trip, and every agent is told so in the same words (`services/party.budget_line`). Two things follow from it, both in `services/budget_fit.py`, both pure:

1. **Each listing agent is told the ceiling for its own kind of item, in the item's own unit, worked out by the server** (`limits`): for hotels the highest nightly rate per room such that rate × nights × rooms stays within the budget (rooms: one per two travellers); for activities, places, events and AI-written fares the highest price per person. The hotels prompt then asks for "the budget tiers that fit" instead of all four, and gives an aim below the ceiling: the Budget planner keeps 15 % of the budget for activities (`ACTIVITY_SHARE`, the planner's one fixed share), and flights and food come out of the rest. Every rule ends with "never lower or invent a price to fit". A request without a budget gets none of this: its prompts are byte-identical to before (`test_budget_fit.py`).
2. **The server checks what came back** (`mark_section`, called at the end of each agent's `run`): every item gets `budget_fit` (`within` / `over` / `unknown`) and `budget_fit_cost` from the one money arithmetic (`trip_cost.item_party_cost`). `over` means the item alone costs more than the whole budget. A live fare is never filtered away: "no flight fits your budget" is true information, and an AI-written fare in its place would not be.

When the hotels agent returns priced hotels and not one is within the budget, it is asked **once more** with the ceiling as a hard limit (`HotelsAgent._ask_within_budget`: one attempt, only while at least 60 s of 200 s are left, inside the orchestrator's 240 s ceiling; no repeat when the ceiling is under $10 a night, where no real hotel exists). The answer is merged with the first one and marked the same way; a failed repeat keeps the first answer.

What builds on the lists reads the verdict (`affordable`): the itinerary agent and the template itinerary, chat's "pick the best plan", Compare's typical nightly rate. The search cache key includes the budget, so results judged against one budget are never served for another.

## Static data and fallbacks

`backend/app/agents/static_results.py` holds curated tables:

| Table | Entries | Feeds |
|---|---|---|
| `_VISA_TABLE` | 34 (nationality, destination) pairs | Phase 0 visa, visa verification, discovery and compare visa |
| `_DESTINATION_SCORES` | 49 | Travel Ease grade (`get_confidence_score`), daily cost |
| `_EMERGENCY_NUMBERS` | 40 | Phase 0 emergency card, emergency verification |
| `_CITY_TO_COUNTRY` | 204 | Matching a destination to a table country |
| `_GLOBAL_ESIMS` / `_LOCAL_SIMS` | 4 / 10 countries | Phase 0 SIM |
| `_GLOBAL_PORTABLE_WIFI` / `_LOCAL_PORTABLE_WIFI` / `_STARLINK` | 2 global routers / 1 country / 10 countries | SIM v2 portable WiFi + Starlink |
| `_UNIVERSAL_TIPS` / `_DESTINATION_TIPS` | universal + 6 countries | Phase 0 tips |
| `_GETTING_AROUND_TABLE` | 13 | Phase 0 getting around |
| `_FOREX_TABLE`, `_DEST_CURRENCY`, `_NATIONALITY_TO_CURRENCY` | 6, 52, 37 | Phase 0 forex |

**Six agents are static-backed**: visa, sim, tips, getting_around, forex and emergency_card. Phase 0 sends their static result; Phase 1 replaces it with the AI result; if the AI fails, the error is suppressed and the static data stays. Phase 0 also sends a `confidence` event with the Travel Ease grade.

**SIM v2 — portable WiFi + Starlink (additive).** Alongside the existing `plans` list the `sim` section carries two optional blocks: `portable_wifi` (pocket-WiFi / portable routers — country-specific rentals where a market exists, e.g. Japan's NINJA WiFi, plus global cloud-SIM routers GlocalMe/Solis; each item has `name`, `type`, `provider_location`, a labelled-estimate `price_info`, `coverage`, `device`, `tips`, a `booking_url` filled **only** by real URL enrichment, and a `locations` array of informational place tags) and `starlink` (whether Starlink is usable at the destination — a checkable fact: `available` is `true`/`false`/`null` (never a guessed yes/no), plus `service`, `locations`, `notes`, and a mandatory `as_of` year). `SimAgent` backfills either block from the static seed if the model omits it, coerces a malformed `available` to `null`, and always keeps `as_of`. The `locations` tags render as neutral informational chips on web and Android — **not** trust/verification badges. Additive and independent-deploy safe: older clients ignore the blocks; an older backend omits them.

**Matching a destination to a table country** (`_place_country`) uses whole names only, never substrings. A stated country wins. Otherwise the city map is used, including St/Saint variants and city aliases, and checked against a stated region or ISO code ("Miami, FL", "Perth, WA", "Berlin, DE", "Cartagena, ES" → Spain). A city not in the map falls back to the GeoNames place resolver ("Zermatt" → Switzerland), then to unique region names or codes, then to "City Country" written without a comma.

---

## Source verification

The orchestrator attaches `data.verification` to every non-error section just before yielding it (`attach_verification` in `backend/app/services/verification.py`); the filtered endpoints attach the same final label. The function is pure: it uses only evidence already in the data and never calls the network or an LLM. The object never contains an `error` key, so it cannot trip the cache's error guard.

| Section | Evidence | Rule |
|---|---|---|
| flights | `live_fare` on options mapped from SerpAPI (never trusted from LLM output), plus the item checks | the weakest flight decides; all live → at best partial (one source) unless two websites confirm each route; some or no live fares without item checks → unverified |
| hotels | `link_verified` from enrichment: a search result whose title or path contains the hotel's distinctive name words | every hotel found → partial; otherwise unverified |
| activities, places_to_see, events | item checks: the distinct websites that name the item | the weakest item decides; verified needs two websites for **every** item |
| walking_tours | crawl provenance | partial (the provider's own page is one source) |
| weather | `source: "open-meteo"` | partial; any LLM estimate → unverified |
| visa | the official entry rule (dated record), agreeing official web pages, the static table | record → verified + Official; two websites → verified; one website or the table only → partial; different visa type → conflict |
| emergency_card | the same, per number | the weakest of police, ambulance, fire and general decides; any mismatch → conflict; Official only when the official list supplied every one |
| forex | published reference rates | all from central banks → verified + Official; other publishers → partial; any rate without a source → unverified |
| sim, tips, getting_around | curated tables in Phase 0, AI text in Phase 1 | curated → partial (`basis: reference`); AI text → unverified |
| facts | `origin` of each fact: crawler facts carry their published source, AI facts none | any sourced → partial; none → unverified |
| itinerary, stress test, packing list, pricing advisor | derived from other sections | no label |
| anything else | none | unverified |

Name matching (`services/name_match.py`) drops destination words and generic words ("hotel", "tour", "museum", …) first, so "Berlin City Tour" is not evidence for a "Top Berlin Tours" page. The first, pre-enrichment yield of hotels, activities and places is `pending: true`; the frontend clears a still-pending label when the stream ends. Model-supplied `link_verified` and `link_checked` flags are stripped, and saved plans drop them.

---

## Adding an agent

1. Create `.agents/<name>.md` with `name` and `description` frontmatter and the system prompt.
2. Create `backend/app/agents/<name>_agent.py`: subclass `BaseAgent` (or `ToolAgent` if it needs link enrichment), load the definition, and implement `run(request)`.
3. Wire it into `TravelOrchestrator` (`backend/app/agents/orchestrator.py`) in the right phase, and add a route under `backend/app/api/routes/` if it should be callable alone (add the `light_ai` rate-limit dependency in `main.py`).
4. If the section should be labelled, add a rule to `verify_section` in `services/verification.py`; otherwise it is `unverified`. "Verified" needs two different websites or the authority's own record; `test_no_section_is_verified_on_a_single_source` guards this.
5. Frontend: add the event type to `AGENT_ORDER` / the agent config in `frontend/src/pages/ResultsPage.jsx` and write the section component.
6. Add tests under `backend/tests/` (the agent classes are excluded from coverage, so test the parsing and orchestration paths directly).
