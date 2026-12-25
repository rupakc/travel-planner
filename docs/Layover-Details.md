# Layover Details

For every flight that has a layover, the Results page shows a small **Layover
Details** info icon next to the layover pill. Tapping it opens a modal with
honest, source-grounded guidance for that airport: how to switch terminals,
connection-time and transit rules, shopping & dining, lounges, amenities
(including families and rest options), accessibility, and anything else worth
knowing — **plus a personalized mini-itinerary** (`plan`) tuned to the layover's
length and the traveller's taste. The modal has **Close** and **Add to Plan**;
Add to Plan stores a compact layover entry in My Plan.

The feature is served by the `layover_details` agent and is gated by
`LAYOVER_DETAILS_ENABLED` (`features.layover_details` in `GET /api/config`,
default on). Parity: web and Android build to the same frozen wire contract.

## v2: pre-fetched during search (SLA < 2s on open)

So the modal opens **instantly** rather than firing a network call on open, the
details are **pre-computed during the search** and streamed with the results
(cached with the 30-min complete-run search cache). Once flights are known, the
orchestrator (`backend/app/agents/orchestrator.py`) collects every distinct
`(airport_code, duration bucket)` layover across **all** flights — outbound,
return and every multi-city leg — de-dupes them, computes each once in the
background (bounded concurrency, `LAYOVER_PREFETCH_*` settings), and streams a
new SSE event on `/api/search`:

```jsonc
{"type":"layover_details","data":{"airports":[
  {"airport_code":"ICN","city":"Seoul","country":"South Korea",
   "buckets":{
     "medium": <LayoverDetails>,
     "long":   <LayoverDetails>
   }}
]}}
```

Only buckets actually present in the results are included. The event is additive
(an older SPA ignores it; an older backend never sends it) and never blocks the
flights stream; the enrichment never raises, so a failure just means the modal
falls back to the on-demand endpoint. If there are no flights or no layovers,
nothing is streamed.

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

The on-demand `POST /api/layover/details` stays as the **cache-miss / saved-plan
fallback**. It now also accepts the optional personalization/context fields and
returns the same enriched object (with `plan`).

## The honesty rules (constitution-critical)

Airports change, and a wrong specific ("the train runs every 5 minutes", "Lounge
X is in Terminal 2") erodes trust. So:

- **Specifics need a real retrieved source.** The agent writes general, broadly
  true guidance per category; it states an airport-specific checkable fact only
  when that fact appears in retrieved reference data.
- **Sources are never invented.** The `sources` list the modal shows is
  assembled by the server from real retrieval only (web-search results that
  pass a reputability/relevance filter; the crawler where it is configured). Any
  URL the model emits is discarded. An honest **"Find the official website for
  …"** web-search link is always added so the user can verify — it never claims
  to *be* the official page.
- **The `grounded` flag is trustworthy.** A section is marked `grounded: true`
  only when the model relied on reference data **and** the server actually
  retrieved at least one real source; with no retrieval every section is forced
  to `grounded: false` and shown as general guidance. There is **no trust badge**
  — a `grounded: false` section simply carries a plain "General guidance — see
  sources" note.
- **Transit visa / entry rules** are never asserted unsourced; they are framed
  as "rules vary by nationality — confirm with the airport's official site and
  your airline."
- **The airport record is local.** Code → name/city/country comes from the
  committed airports table, so the modal is useful and honest even with no
  network. Specifics are never invented from the record.

When retrieval is unavailable (offline, or a crawler/web search that is not
configured) the modal degrades to general guidance plus the official-site search
link — never a guess.

### The two layers (the plan is suggestion, not fact)

The content is split into two honestly-labelled layers:

- **Grounded factual layer** — `overview` + the seven `sections` — bound by the
  rules above. Facts come only from real retrieval; unsourced categories are
  general guidance.
- **Personalized planning layer** — the additive `plan` mini-itinerary — which
  **selects, orders and phrases** among the grounded facts and the traveller's
  taste/interests/duration. It is planning/suggestion, like the `itinerary`
  agent, and introduces **no new facts**: it never invents a venue, price or
  opening hour, and never asserts anything as verified.
  - `can_leave_airport` is **derived** from the *grounded* transit/connection
    facts and the duration: `null` when those rules are ungrounded/unknown, and
    `false` for a `short` layover (realistically airside-only) whatever the
    rules say.
  - `personalized_for` is a **true echo** — only interests the traveller
    actually gave survive the server filter, so it never over-claims.
  - `grounded` (plan-level) is `true` only when the plan rests on grounded
    sections; otherwise it is honest, duration/taste-shaped general guidance.

There is still **no trust/verification badge** anywhere in this feature — new
information is plain text.

## Endpoint

`POST /api/layover/details` — optional auth (like the other single-agent
routes), `light_ai` rate bucket, `locale` honoured, `404 layover_details_disabled`
when the flag is off. The **cache-miss / saved-plan fallback**: on a search the
modal reads the pre-fetched `layover_details` for its `(airport, bucket)` and
never calls this. The client derives the body from the flight's existing layover
object and sends what it has, plus any personalization context it holds.

Request:

```json
{
  "airport_code": "ICN",
  "airport_name": "Incheon International",
  "city": "Seoul",
  "country": "South Korea",
  "arrival_terminal": "1",
  "departure_terminal": "2",
  "layover_minutes": 240,
  "airline": "Korean Air",
  "locale": "en",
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

Only `airport_code` is required; the personalization fields are optional and
only tailor the `plan`. `taste_context` is always set server-side from the
signed-in user's Taste Graph (never trusted from the client). Response (all
fields additive, so an older client ignores unknowns):

```json
{
  "airport": { "code": "ICN", "name": "...", "city": "...", "country": "..." },
  "layover_minutes": 240,
  "overview": "one honest short paragraph",
  "sections": [
    { "key": "transit_terminals", "title": "Switching terminals",
      "body": "prose guidance", "tips": ["..."], "grounded": true }
  ],
  "sources": [
    { "title": "Incheon Airport — Transit", "url": "https://...",
      "publisher": "airport.kr", "as_of": null }
  ],
  "plan": {
    "title": "Layover at ICN (4h)",
    "summary": "...",
    "bullets": ["...", "..."],
    "headline": "Your 4-hour layover at Seoul",
    "duration_bucket": "medium",
    "can_leave_airport": true,
    "leave_airport_note": "grounded line, or an honest confirm-officially caveat",
    "steps": [
      { "title": "Freshen up in a lounge", "detail": "...", "tie": "lounges" }
    ],
    "personalized_for": ["food", "architecture"],
    "grounded": true
  },
  "disclaimer": "General guidance — confirm specifics with the airport/airline before you travel."
}
```

Section keys render in this order: `transit_terminals`, `regulations`,
`shopping_dining`, `lounges`, `amenities`, `accessibility`, `other`. Each
`plan.steps[].tie` is one of those keys (the grounded section it draws on) or
`null` for a generic reminder. The v1 `plan.title`/`summary`/`bullets` are kept
so the stored My Plan entry is byte-identical across versions.

On error (including the AI spend cap) the route returns
`{ "error": "...", "error_code": "..." }` like the other agents (spend cap →
`ai_limit`); the client shows an honest "couldn't load details" state.

## My Plan

Add to Plan stores a selection kind, `selections.layovers`, with the canonical
cross-platform shape `{ airport_code, leg_key, title, summary, bullets,
sources }` (no `id`; `leg_key` = `<out|ret>|<origin>-<destination>`),
deduplicated by `airport_code + leg_key`. It persists through the plans API (the
selections column is lossless JSON — no schema change), and appears in the My
Plan drawer, the plan view, print/export and share like the other selection
kinds. The v2 `plan` fields are **not** stored (the plan is re-derived when the
modal re-opens), so the stored entry stays byte-identical to v1.

## Settings

| setting | default | meaning |
|---|---|---|
| `LAYOVER_DETAILS_ENABLED` | `true` | the whole feature (endpoint + pre-fetch) |
| `LAYOVER_PREFETCH_CONCURRENCY` | `3` | max concurrent `(airport, bucket)` computes |
| `LAYOVER_PREFETCH_MAX_TARGETS` | `12` | cap on distinct `(airport, bucket)` computed per search |
| `LAYOVER_PREFETCH_TIMEOUT_S` | `150` | overall pre-fetch deadline before the stream gives up (client then falls back to on-demand) |

## Agent and retrieval

- Definition: `.agents/layover_details.md` (system prompt + grounding rules).
- Class: `backend/app/agents/layover_details_agent.py` — a sibling of the
  layover excursion optimizer (`layover_agent.py`), on the same `BaseAgent`
  path (JSON output via `core/llm`, `llm_usage`, concurrency, retries, spend-cap
  handling, locale, 16k max tokens).
- Retrieval, airport resolution and the honesty finalizer:
  `backend/app/services/layover_details.py`. `gather_sources` runs a small batch
  of keyless web searches (the same reachability as link enrichment) and never
  raises; `finalize` enforces the source/grounded guarantees above.
