# Verification Badges

Results carry trust signals so a traveller can tell what has been independently confirmed from what the model wrote from memory. This page covers the **verified badges** work: the trust model, the four section levels plus the new **Official** authority, the **positive-only per-item** trust chip, the **trip-level trust summary**, and the exact additive data contract that keeps the independent SPA and backend deploys compatible.

Everything here is **additive** and **evidence-only**. Nothing invents data: a badge reflects evidence the backend already attached to a section or item; when there is no positive evidence, the UI shows **less**, never a guess.

## Trust model

- **Evidence only, never invent data.** A chip is derived from verifier evidence (`backend/app/services/verification.py` for sections, `backend/app/services/item_verification.py` for items). The section computation is pure — no network, no LLM calls — and never emits an `error` key.
- **`verified` is earned.** It needs **two different outside websites** that agree, or the responsible authority's own dated record (**Official**). Websites are counted by registered domain, so two pages of one site count once. A source that contradicts it makes it `conflict`.
- **What never counts.** The AI cross-check (it reads the same search results) and our own reference table (it can be out of date). They can lower trust or raise a warning, never raise it.
- **One source is not two.** A live fare, a weather service, a tour's own page or a cited fact is good evidence, but it is one source, so the section is `partial`.
- **Independent verifiers.** The checks are `link` (the listing's page was reachable), `web_search`, `ai_crosscheck`, `reference` (our table) and, for visa and emergency facts only, `official_source` (the authority's own record). Each is a `pass` / `fail` / `info` with a human label, an optional detail and source URL, and the `sites` it found.
- **Absence is not a negative.** The UI never shows a red or alarming per-item state just because evidence is thin. A calm card with no chip means "nothing to confirm yet", not "bad".

## Section levels and the Official authority

Every non-error section streamed by `/api/search` (and the `/flights|hotels|activities/filtered` routes) carries `data.verification`, computed by `backend/app/services/verification.py`. The level is one of:

| Level | Meaning | Header chip |
|---|---|---|
| `verified` | Two different websites agree on the key fact, or it is the authority's own record. A list section only when **every** item is verified | "Verified" or "Official" |
| `partial` | One source. `basis` says `source` (read from the provider itself) or `reference` (our table) | none |
| `unverified` | No independent confirmation (AI-written) | none |
| `conflict` | Sources disagree | none (visa/emergency keep the inline conflict banner) |

**Positive-only section headers (current rule).** The header chip, rendered by `frontend/src/components/VerificationBadge.jsx`, shows **only** when a section is `verified` or carries the Official authority (below). `partial`, `unverified`, `conflict` and the transient `pending` ("Checking…") state show **no header chip at all** — exactly mirroring the per-item chips, so a header stays calm and the absence of a chip never reads as "bad". The old `confidence` number is gone: the key is always `null` and clients never print it. A verdict also needs `rules: 2` or higher; results saved under the older, looser rules show no chip. This **supersedes** the batch-4 #2 / batch-5 #3 "the header chip shows for every level, unverified included" behaviour; it is a UI gate only — the backend still computes and streams every level, and nothing about the honest `verified` bar changed. The one exception is the safety-critical inline **conflict banner** (`VerificationConflictBanner`) on visa and emergency sections, which still shows so a genuine source disagreement on safety info is never silently hidden.

**The Official authority.** When a section's key fact was read from the responsible authority's own dated record — entry rules, emergency numbers, a central bank's exchange rate — the section verification now also carries an authority marker, and the UI renders a distinct **"Official · as of &lt;date&gt;"** badge in place of the generic "Verified". This is a tier **above** a normal `verified`: it says the fact was read from the authority itself on a stated date. A number the official list did not supply never inherits it, and every key number must be official for the section to be. The official facts themselves come from the crawler (see [Crawler Data](Crawler-Data.md)); this feature only adds the badge over the evidence already present.

## Positive-only per-item trust chips

Per-item verification chips return to the result cards for **flights, hotels, activities, places to see and events**, rendered by `frontend/src/components/items/ItemVerifiedBadge.jsx`. The chip uses the same visual language as the section badge and opens the same accessible, portalled popover listing every independent verifier (label, pass/fail/note, detail, source). The full verifier breakdown is also available in the item **detail modal**.

The rule that makes cards calm: a card mounts the per-item chip **only when the item has a genuine positive signal**.

**Shown** when the item has any of:

- **Verified** — `isItemVerified` (`utils/evidence.js`): the backend says `verified` **and** the stored checks name two different websites, so trips saved under the old rules are re-judged;
- `live_fare === true` (flights only) — a live SerpAPI fare, not an estimate;
- `link_verified === true` (hotels / activities / places) — the listing was "found online", unless a source contradicts it.

Items never show Official: a page on a government host is one website.

**Suppressed** (no per-item chip at all) for:

- `partial`, `unverified`, `conflict`, and `pending` ("Checking…") items.

**Why suppress the rest.** Most items are `unverified` simply because they are AI-written suggestions, and `partial`/`pending` are transient or thin. Showing a chip for those would put an amber or grey marker on nearly every card and train travellers to ignore it — and, worse, read calm absence as a warning. Suppressing the non-positive states keeps the signal meaningful: a chip means "here is something concrete we confirmed". The section-header chip follows the same positive-only rule (see above), and the per-item detail modal still carries the full verifier breakdown whatever the status.

This intentionally **revises the earlier "Batch 4" decision** that the verification chip lives only in the section header and never per line item. That rule now holds only for the non-positive states; positive signals get a per-item chip again. The positive-only gate is inside `ItemVerifiedBadge` itself.

## Trip-level trust summary

A compact rollup appears in the **My Plan drawer** and the **print / export view**, rendered by `frontend/src/components/TripTrustSummary.jsx` and computed entirely client-side by `frontend/src/utils/planTrust.js`:

```js
computePlanTrust(selections, sections) // → { total, confirmed, live, foundOnline, estimatedPrices,
                                        //     officialFacts: { visa, emergency, forex } }
```

It tallies the verifiable selected items (flights, hotel, activities, places, events) and reads the verification already attached to them — **no backend call**. A rendered summary reads, for example:

> 9 of 12 selected items independently confirmed · 2 prices are estimates · visa & emergency info from official sources

"Independently confirmed" counts **Verified items only**; a live fare and a name found online are one source each. The visa and emergency sentence appears only when **both** are official.

The helper is pure and defensive: every bucket may be missing or malformed and it never throws. Prices are counted as estimates honestly — hotel and activity prices are always AI estimates, a flight is an estimate unless it has a `live_fare`, and places/events carry no price. `officialFacts` is true for a section (visa / emergency card / forex) whose verification carries `authority === 'official'`.

## Data contract (additive)

All fields below are **new and optional**. Older clients and older backends ignore what they do not know.

**Section verification** (`data.verification`, from `services/verification.py`) gains, when the section is backed by an official source:

```jsonc
{
  "level": "verified",          // existing: verified | partial | unverified | conflict
  "confidence": null,           // key kept for older clients, always null
  "rules": 2,                   // the rule set that judged it; missing on older results
  "basis": "source",            // only with "partial": source | reference
  "authority": "official",      // NEW — present only for official-backed sections
  "as_of": "2026-11-30",        // NEW — the official source's "as of" date
  "label": "…", "summary": "…", "checks": [ … ], "pending": false
}
```

**Per-item verification** (`item.verification`, from `services/item_verification.py`):

```jsonc
{
  "status": "verified",         // verified | partial | unverified | conflict
  "passed": 2,
  "total": 3,
  "pending": false,
  "verifiers": [
    { "id": "link",            "label": "Listing reachable", "status": "pass", "detail": "…", "url": "https://…", "sites": ["example.jp"] },
    { "id": "web_search",      "label": "Found online",      "status": "pass", "detail": "…", "url": "https://…", "sites": ["example.org"] }
  ]
}
```

`sites` holds registered domains; the item is `verified` when all passing `link` and `web_search` checks together name at least two. Items may also carry the positive flags read by the cards and the trip summary: `live_fare` (flights) and `link_verified` (hotels / activities / places).

## Backward compatibility

The SPA and the backend ship as separate images and either can go live first, so both parts are strictly additive:

- **Older SPA + newer backend.** The SPA ignores the new fields and simply renders the existing `verified` chip and the existing verifier list. No official badge, but nothing breaks.
- **Newer SPA + older backend.** The backend sends no `rules`, so section headers show no chip until the new backend is live; items are judged from their stored checks. `ItemVerifiedBadge` treats absent or malformed verification as "render nothing", so cards are byte-identical to before; `computePlanTrust` tolerates missing fields and reports `officialFacts` as false; nothing is claimed that the data does not show.
- **No per-item chip from thin data.** Because the cards mount the chip only on a positive signal, an older or sparser payload yields fewer chips, never a wrong or alarming one.

## Android parity

Implemented on web, backend and Android: the Official badge, the positive-only section and item chips, and the trip-level trust summary. An older Android client is unaffected by the additive backend fields.

## Files

| Concern | File |
|---|---|
| Section header chip + popover | `frontend/src/components/VerificationBadge.jsx` |
| Positive-only per-item chip | `frontend/src/components/items/ItemVerifiedBadge.jsx` |
| Trip-level trust summary | `frontend/src/components/TripTrustSummary.jsx` |
| Trust rollup (pure) | `frontend/src/utils/planTrust.js` |
| Section verification + Official authority | `backend/app/services/verification.py` |
| Client-side evidence rule (web) | `frontend/src/utils/evidence.js` |
| Client-side evidence rule (Android) | `core/model/.../section/ItemVerification.kt`, `Verification.kt` |
| Visa and emergency evidence | `backend/app/services/emergency_verification.py` |
| Per-item verification, `site_of` | `backend/app/services/item_verification.py` |

See also: [Crawler Data](Crawler-Data.md) (where official facts come from), [Trip Planning Features](Trip-Planning-Features.md), [Feature Parity](Feature-Parity.md).
