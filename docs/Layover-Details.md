# Layover Details

For every flight that has a layover, the Results page shows a small **Layover
Details** info icon next to the layover pill. Tapping it opens a modal with
honest, source-grounded guidance for that airport: how to switch terminals,
connection-time and transit rules, shopping & dining, lounges, amenities
(including families and rest options), accessibility, and anything else worth
knowing. The modal has **Close** and **Add to Plan**; Add to Plan stores a
compact layover entry in My Plan.

The feature is served by the `layover_details` agent behind
`POST /api/layover/details` and is gated by `LAYOVER_DETAILS_ENABLED`
(`features.layover_details` in `GET /api/config`, default on). Parity: web and
Android build to the same frozen wire contract.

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

## Endpoint

`POST /api/layover/details` — optional auth (like the other single-agent
routes), `light_ai` rate bucket, `locale` honoured, `404 layover_details_disabled`
when the flag is off. The client derives the body from the flight's existing
layover object and sends what it has.

Request:

```json
{
  "airport_code": "ICN",
  "airport_name": "Incheon International",
  "city": "Seoul",
  "country": "South Korea",
  "arrival_terminal": "1",
  "departure_terminal": "2",
  "layover_minutes": 180,
  "airline": "Korean Air",
  "locale": "en"
}
```

Only `airport_code` is required. Response (all fields additive, so an older
client ignores unknowns):

```json
{
  "airport": { "code": "ICN", "name": "...", "city": "...", "country": "..." },
  "layover_minutes": 180,
  "overview": "one honest short paragraph",
  "sections": [
    { "key": "transit_terminals", "title": "Switching terminals",
      "body": "prose guidance", "tips": ["..."], "grounded": true }
  ],
  "sources": [
    { "title": "Incheon Airport — Transit", "url": "https://...",
      "publisher": "airport.kr", "as_of": null }
  ],
  "plan": { "title": "Layover at ICN (3h)", "summary": "...",
            "bullets": ["...", "..."] },
  "disclaimer": "General guidance — confirm specifics with the airport/airline before you travel."
}
```

Section keys render in this order: `transit_terminals`, `regulations`,
`shopping_dining`, `lounges`, `amenities`, `accessibility`, `other`.

On error (including the AI spend cap) the route returns
`{ "error": "...", "error_code": "..." }` like the other agents (spend cap →
`ai_limit`); the client shows an honest "couldn't load details" state.

## My Plan

Add to Plan stores a new selection kind, `selections.layovers`, with
`{ id, airport_code, leg, title, summary, bullets, sources }`, deduplicated by
`airport_code + leg`. It persists through the plans API (the selections column
is lossless JSON — no schema change), and appears in the My Plan drawer, the
plan view, print/export and share like the other selection kinds.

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
