# Layover Details

For every flight that has a layover, the Results page shows a small **Layover
Details** info icon and a **View Layover Details** label next to the layover
pill. Either opens a modal with airport-specific, source-linked guidance for
that airport: the transit/entry rules, how to switch terminals, shopping &
dining, lounges, amenities, accessibility and good-to-know facts — **plus a
personalized mini-itinerary** (`plan`) tuned to the layover's length and the
traveller's taste. The modal has **Close** and **Add to Plan**; Add to Plan
stores a compact layover entry in My Plan.

The feature is served by the `layover_details` agent (which writes the section
content from its own knowledge), an independent `layover_reviewer` agent (which
validates and prunes it), and the real `visa` agent (for the sourced transit
layer). It is gated by `LAYOVER_DETAILS_ENABLED` (`features.layover_details` in
`GET /api/config`, default on). Parity: web and Android build to the same frozen
wire contract.

## v3.1: airport-specific content from the agent's own knowledge, independently reviewed, no web scrape

The modal used to be slow (an on-demand live web scrape of the airport's pages)
and still read generic. v3.1 drops the scrape: the `layover_details` agent
writes each section's items **from its own internal knowledge** of the specific
airport — comprehensive, airport-specific and engaging — and a **separate,
independent `layover_reviewer` agent** validates and prunes that content before
it is shown. The footer's "AI-generated, may contain mistakes" disclaimer covers
this unsourced AI content.

Per airport this is **one generation call + one review call and NO network
fetch**, so the on-demand endpoint resolves in a couple of seconds instead of a
minute.

There are two cleanly-separated layers, and they are never mixed:

- **AI-knowledge sections** (`sections[].items[]`) — written by the agent from
  its own knowledge, validated by the reviewer. They are honest AI content:
  **no source link and no "Official"/"Verified" marker** (never a URL on an
  item). A section with no surviving item is **omitted** (hide-empty).
- **Sourced transit layer** (`transit`) — the real visa agent + the crawler's
  official entry rules, each rule carrying its own source and an `official`
  flag. This is real, so it keeps its sources and its textual "Official" marker
  (unchanged from v3).

There is **no generic guidance** anywhere: the phrases "general guidance" and
"general plan" appear nowhere in the backend, the response, the clients or any
locale.

### Pre-fetched during search (SLA < 2s on open)

So the modal opens **instantly** rather than firing a network call on open, the
details are **pre-computed during the search** and streamed with the results
(cached with the 30-min complete-run search cache). Once flights are known, the
orchestrator (`backend/app/agents/orchestrator.py`) collects every distinct
`(airport_code, duration bucket)` layover across **all** flights — outbound,
return and every multi-city leg — de-dupes them and computes each once in the
background (bounded concurrency, `LAYOVER_PREFETCH_*` settings). The generation
+ review pair runs per `(airport, bucket)`; the sourced transit layer is deduped
by a per-run cache:

- **Transit rules are per country** (the visa agent runs once per layover
  country and is reused across that country's airports/buckets).

There is **no network fetch** on the section path — the content comes from the
agent's own knowledge — so the pre-fetch is fast and never blocks the stream.

Then it streams a new SSE event on `/api/search`:

```jsonc
{"type":"layover_details","data":{"airports":[
  {"airport_code":"CDG","city":"Paris","country":"France",
   "buckets":{
     "medium": <LayoverDetails>,
     "long":   <LayoverDetails>
   }}
]}}
```

Only buckets actually present in the results are included, and an airport for
which nothing could be sourced (no section item and no transit rule) is simply
not streamed. The event is additive (an older SPA ignores it; an older backend
never sends it) and never blocks the flights stream; the enrichment never
raises, so a failure just means the modal falls back to the on-demand endpoint.

### Duration buckets

A layover's plan depends on its length. Boundaries are half-open hours:

| bucket | hours | realistic |
|---|---|---|
| `short` | `[0, 3)` | airside only — security + one thing |
| `medium` | `[3, 6)` | airside: a lounge + a meal + a sight inside |
| `long` | `[6, 12)` | maybe exit if transit rules + time allow |
| `extended` | `[12, ∞)` | exit / city dash / airport hotel if rules allow |

The client picks the bucket from each layover's own `duration_hours`
(`services/layover_details.py` `bucket_for_hours`/`bucket_for_minutes`). Each
`(airport, bucket)` is computed once even when many flights share it
(`collect_layover_targets`).

## The response (v3.1)

```jsonc
{
  "airport": {"code":"CDG","name":"...","city":"Paris","country":"France"},
  "layover_minutes": 240,
  "sections": [                     // AI-knowledge, independently reviewed; empty sections omitted
    {
      "key": "shopping_dining",     // terminal_transfer | shopping_dining |
                                    // lounges | amenities | accessibility | good_to_know
      "title": "Shopping & dining",
      "items": [
        {"name":"Ladurée","location":"Terminal 2E, Hall L (after security)",
         "detail":"Macaron patisserie & café","hours":"06:00–21:30","cost":"€€"}
                                    // NO `source` on AI items; location/detail/hours/cost optional
      ]
    }
  ],
  "transit": {                      // SOURCED — from the visa agent + crawler official entry
    "nationality":"American",
    "can_leave_airport": true,      // derived from the rules + duration; OMITTED when undeterminable
    "rules": [ {"text":"Visa-free airside transit; Schengen entry visa-free up to 90 days","source":0} ],
    "sources": [ {"title","url","publisher","as_of","official": true} ]   // indexed by rules[].source
  },
  "plan": {                         // airport-specific mini-itinerary (no "general plan" wording)
    "title":"Layover at CDG (4h)",  // v1 superset — ALWAYS populated (stored entry)
    "summary":"...", "bullets":["..."],
    "headline":"Your 4-hour layover at Paris",
    "duration_bucket":"medium",
    "personalized_for":["food"],
    "steps":[ {"title":"...","detail":"...","tie":"lounges"} ]
  },
  "sources": [ {"title","url","publisher","as_of","official_search": true} ]  // ONLY the official-site search link
}
```

### The honesty rules (constitution-critical)

Airports change, and a wrong specific erodes trust. The owner has explicitly
authorized AI-knowledge content here, mitigated by the footer disclaimer **and**
an independent review. We keep the spirit of "never fake Verified":

- **AI-knowledge items are plainly AI-generated and carry no source.** The
  `layover_details` agent writes `sections[].items[]` from its own knowledge of
  the specific airport; it omits any field it is not sure of and never invents a
  specific dressed as certain. Items carry **no `source` and no URL** (any
  source/URL the model emits is simply not copied through) and **no
  "Official"/"Verified" marker** — the footer disclaimer covers them.
- **Independent review.** A **separate** `layover_reviewer` model call validates
  and prunes the generated sections: it drops items implausible for this
  airport, internally contradictory or clearly wrong, may correct an
  inconsistency, and **can never add a new specific** (the fold matches reviewed
  items back to generated ones by name). If the reviewer flags the airport as
  unreliable, no AI section is shown. The review is bounded (one call) and never
  raises; a reviewer outage falls back to the unreviewed generation so good
  content is never blanked.
- **Hide empty sections.** A section with no surviving item is omitted; an
  airport with no AI section and no transit rule streams no entry at all (the
  client then shows its neutral empty/cache-miss state).
- **Transit rules come from the visa agent + the crawler** and stay genuinely
  **sourced** (unchanged from v3). For each layover we run the real `visa` agent
  for the airport's **country** and the traveller's nationality / residence
  permits / existing visas (deduped per country), and surface the requirement +
  the crawler's `official_entry` rules/advisories/cross-check as `transit.rules`,
  each with its own source (indexing `transit.sources`) and an `official` flag.
  `can_leave_airport` is **derived** from the entry rule and the duration
  (`short` is airside-only; visa-free / visa-on-arrival → true at ≥ 3h;
  visa-required → false; otherwise omitted). Nothing is invented.
- **Response-level `sources`** holds **only** the honest **"Find the official
  website for …"** web-search link so the user can verify — it backs no item and
  never claims to *be* the official page. (The transit layer's own sources live
  in `transit.sources`.)
- **Volatile details (hours/cost)** are shown only when the agent is sure of
  them, carried as `hours`/`cost`; never guessed.
- **The airport record is local.** Code → name/city/country comes from the
  committed airports table, so the modal degrades honestly with no network.

There is **no trust/verification badge** anywhere in this feature; the visa
`official` marker is a small textual label, not a chip.

### The two layers

- **AI-knowledge factual layer** — the `sections[].items[]`, written from the
  agent's knowledge and independently reviewed (disclaimer-covered, unsourced).
- **Sourced transit layer** — the `transit` block (real visa/crawler sources).
- **Personalized planning layer** — the additive `plan` mini-itinerary — which
  **selects, orders and phrases** among the items and the traveller's
  taste/interests/duration. `personalized_for` is a **true echo** (only
  interests the traveller actually gave survive the server filter). The v1
  fields `plan.title`/`summary`/`bullets` are **always populated** so the stored
  My Plan entry stays byte-identical across versions.

## Endpoint

`POST /api/layover/details` — optional auth (like the other single-agent
routes), `light_ai` rate bucket, `locale` honoured, `404 layover_details_disabled`
when the flag is off. The **cache-miss / saved-plan fallback**: on a search the
modal reads the pre-fetched `layover_details` for its `(airport, bucket)` and
never calls this. The client derives the body from the flight's existing layover
object and sends what it has, plus any personalization and transit context it
holds.

Request (only `airport_code` required; everything else optional/additive):

```json
{
  "airport_code": "CDG",
  "airport_name": "Paris–Charles de Gaulle",
  "city": "Paris",
  "country": "France",
  "arrival_terminal": "2E",
  "departure_terminal": "2F",
  "layover_minutes": 240,
  "airline": "Air France",
  "locale": "en",
  "nationality": "American",
  "residence_permits": [],
  "existing_visas": [],
  "interests": ["food", "architecture"],
  "pace": "balanced",
  "budget_usd": 3000,
  "num_travelers": 2,
  "accessibility_needs": [],
  "trip_type": "round_trip",
  "origin_city": "New York",
  "destination_city": "Tokyo",
  "departure_date": "2027-05-01",
  "return_date": "2027-05-10"
}
```

When a `nationality` is sent, the fallback runs the visa agent for the airport's
country so the `transit` block still appears on a cache miss. `taste_context` is
always set server-side from the signed-in user's Taste Graph (never trusted from
the client). The response is the v3.1 shape above (one generation call + one
review call, no network fetch, so a cache miss resolves in a couple of seconds);
when nothing could be shown for the airport the response has an empty `sections`
list (plus `transit` if any, the `plan` and the official-site search link). On
error (including the AI spend cap) the route returns `{ "error": "...",
"error_code": "..." }` like the other agents (spend cap → `ai_limit`); the
client shows an honest "couldn't load details" state.

## My Plan

Add to Plan stores a selection kind, `selections.layovers`, with the canonical
cross-platform shape `{ airport_code, leg_key, title, summary, bullets,
sources }` (no `id`; `leg_key` = `<out|ret>|<origin>-<destination>`),
deduplicated by `airport_code + leg_key`. It is built from the v1
`plan.title`/`summary`/`bullets` + the response `sources` → `{title, url,
publisher, as_of}` (now the single official-site search link), so the stored
entry is **byte-identical** across web/Android. The `plan` display fields, the
`transit` block and the
`sections[].items[]` are **not** stored (re-derived when the modal re-opens). It
persists through the plans API (the selections column is lossless JSON — no
schema change) and appears in the drawer, plan view, print/export and share like
the other selection kinds.

## Settings

| setting | default | meaning |
|---|---|---|
| `LAYOVER_DETAILS_ENABLED` | `true` | the whole feature (endpoint + pre-fetch) |
| `LAYOVER_PREFETCH_CONCURRENCY` | `2` | max concurrent `(airport, bucket)` computes |
| `LAYOVER_PREFETCH_MAX_TARGETS` | `4` | cap on distinct `(airport, bucket)` computed per search |
| `LAYOVER_PREFETCH_GRACE_S` | `6` | how long the stream waits for the best-effort pre-fetch after the search is done |
| `LAYOVER_PREFETCH_TIMEOUT_S` | `150` | overall pre-fetch deadline before the stream gives up (client then falls back to on-demand) |

## Agents

- Generation definition: `.agents/layover_details.md` (system prompt — writes
  airport-specific items from the agent's own knowledge, no generic filler, no
  source/URL).
- Reviewer definition: `.agents/layover_reviewer.md` (system prompt — a separate,
  independent validator that prunes implausible/contradictory/wrong items and
  never adds a new specific).
- Classes: `backend/app/agents/layover_details_agent.py` — `LayoverDetailsAgent`
  (generation + assembly) and `LayoverReviewerAgent` (the review call), both on
  the `BaseAgent` path (JSON output via `core/llm`, `llm_usage`, concurrency,
  retries, spend-cap handling, locale, 16k max tokens); `LayoverDetailsAgent`
  also runs the real `VisaAgent` for the transit layer.
- Prompt building, airport resolution, the visa→transit mapping, the review fold
  and the honesty finalizer: `backend/app/services/layover_details.py`.
  `build_prompt`/`build_review_prompt` build the two prompts; `clean_sections`
  normalizes the generation and `apply_review` folds the reviewer's verdict (it
  can only prune/correct, never add); `build_transit_base`/`map_visa_to_transit`
  turn the visa
  result into the `transit` block; `finalize` assembles the response and
  enforces the hide-empty guarantee above.
