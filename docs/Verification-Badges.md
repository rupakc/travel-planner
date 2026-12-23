# Verification Badges

Results carry trust signals so a traveller can tell what has been independently confirmed from what the model wrote from memory. This page covers the **verified badges** work: the trust model, the four section levels plus the new **Official** authority, the **positive-only per-item** trust chip, the **trip-level trust summary**, and the exact additive data contract that keeps the independent SPA and backend deploys compatible.

Everything here is **additive** and **evidence-only**. Nothing invents data: a badge reflects evidence the backend already attached to a section or item; when there is no positive evidence, the UI shows **less**, never a guess.

## Trust model

- **Evidence only, never invent data.** A chip is derived from verifier evidence (`backend/app/services/verification.py` for sections, `backend/app/services/item_verification.py` for items). The section computation is pure — no network, no LLM calls — and never emits an `error` key.
- **`verified` is earned.** An item reaches `verified` only with **≥ 2 independent passes including at least one non-AI verifier** (link check, web search, reference table) and **no failing verifier**. One pass is `partial`; none is `unverified`; agreeing-but-also-disagreeing evidence is `conflict`.
- **Known limits.** Several sections still reach `verified` on one source, and the AI cross-check judges the same search results as the web search. The list and the planned correction are in [Verification Architecture](Verification-Architecture.md) 4.2.
- **Independent verifiers.** The item verifiers are `link` (the listing's page was reachable), `web_search`, `ai_crosscheck`, `reference` (a reference/static table), and the new `official_source` (an official host, see below). Each contributes a `pass` / `fail` / `info` with a human label, an optional detail and a source URL.
- **Absence is not a negative.** The UI never shows a red or alarming per-item state just because evidence is thin. A calm card with no chip means "nothing to confirm yet", not "bad".

## Section levels and the Official authority

Every non-error section streamed by `/api/search` (and the `/flights|hotels|activities/filtered` routes) carries `data.verification`, computed by `backend/app/services/verification.py`. The level is one of:

| Level | Meaning | Header chip |
|---|---|---|
| `verified` | Independently confirmed (≥ 2 passes incl. one non-AI, no failure; a list section only when **every** item is verified) | "Verified" |
| `partial` | Some confirmation, not enough for `verified` | none |
| `unverified` | No independent confirmation (AI-written) | none |
| `conflict` | Sources disagree | none (visa/emergency keep the inline conflict banner) |

**Positive-only section headers (current rule).** The header chip, rendered by `frontend/src/components/VerificationBadge.jsx`, shows **only** when a section is `verified` or carries the Official authority (below). `partial`, `unverified` ("AI-generated"), `conflict` and the transient `pending` ("Checking…") state show **no header chip at all** — exactly mirroring the per-item chips, so a header stays calm and the absence of a chip never reads as "bad". The `confidence` score (0.0–1.0, 2dp) is still carried on the payload and shown in the popover of a shown chip. This **supersedes** the batch-4 #2 / batch-5 #3 "the header chip shows for every level, unverified included" behaviour; it is a UI gate only — the backend still computes and streams every level, and nothing about the honest `verified` bar changed. The one exception is the safety-critical inline **conflict banner** (`VerificationConflictBanner`) on visa and emergency sections, which still shows so a genuine source disagreement on safety info is never silently hidden.

**New: the Official authority.** When a section's facts come from a government, embassy or tourism-board source — visa and entry rules, emergency numbers, forex — the section verification now also carries an authority marker, and the UI renders a distinct **"Official · as of &lt;date&gt;"** badge in place of the generic "Verified". This is a tier **above** a normal `verified`: it says the fact is backed by an official publisher with a stated "as of" date, not merely cross-checked. The official facts themselves come from the crawler (see [Crawler Data](Crawler-Data.md)); this feature only adds the badge over the evidence already present.

## Positive-only per-item trust chips

Per-item verification chips return to the result cards for **flights, hotels, activities, places to see and events**, rendered by `frontend/src/components/items/ItemVerifiedBadge.jsx`. The chip uses the same visual language as the section badge and opens the same accessible, portalled popover listing every independent verifier (label, pass/fail/note, detail, source). The full verifier breakdown is also available in the item **detail modal**.

The rule that makes cards calm: a card mounts the per-item chip **only when the item has a genuine positive signal**.

**Shown** when the item has any of:

- `verification.status === 'verified'` — independently confirmed;
- `verification.authority === 'official'` — backed by an official source (renders the Official badge);
- `live_fare === true` (flights only) — a live SerpAPI fare, not an estimate;
- `link_verified === true` (hotels / activities / places) — the listing was "found online".

**Suppressed** (no per-item chip at all) for:

- `partial`, `unverified`, `conflict`, and `pending` ("Checking…") items.

**Why suppress the rest.** Most items are `unverified` simply because they are AI-written suggestions, and `partial`/`pending` are transient or thin. Showing a chip for those would put an amber or grey marker on nearly every card and train travellers to ignore it — and, worse, read calm absence as a warning. Suppressing the non-positive states keeps the signal meaningful: a chip means "here is something concrete we confirmed". The section-header chip follows the same positive-only rule (see above), and the per-item detail modal still carries the full verifier breakdown whatever the status.

This intentionally **revises the earlier "Batch 4" decision** that the verification chip lives only in the section header and never per line item. That rule now holds only for the non-positive states; positive signals get a per-item chip again. The `ItemVerifiedBadge` component itself can render any status (it is also reused for emergency-number checks via `numberVerification`); the positive-only gating lives in the **result cards** that decide whether to mount it.

## Trip-level trust summary

A compact rollup appears in the **My Plan drawer** and the **print / export view**, rendered by `frontend/src/components/TripTrustSummary.jsx` and computed entirely client-side by `frontend/src/utils/planTrust.js`:

```js
computePlanTrust(selections, sections) // → { total, confirmed, verified, official,
                                        //     live, foundOnline, estimatedPrices,
                                        //     officialFacts: { visa, emergency, forex } }
```

It tallies the verifiable selected items (flights, hotel, activities, places, events) and reads the verification already attached to them — **no backend call**. A rendered summary reads, for example:

> 9 of 12 selected items independently confirmed · 2 prices are estimates · visa & emergency info from official sources

The helper is pure and defensive: every bucket may be missing or malformed and it never throws. Prices are counted as estimates honestly — hotel and activity prices are always AI estimates, a flight is an estimate unless it has a `live_fare`, and places/events carry no price. `officialFacts` is true for a section (visa / emergency card / forex) whose verification carries `authority === 'official'`.

## Data contract (additive)

All fields below are **new and optional**. Older clients and older backends ignore what they do not know.

**Section verification** (`data.verification`, from `services/verification.py`) gains, when the section is backed by an official source:

```jsonc
{
  "level": "verified",          // existing: verified | partial | unverified | conflict
  "confidence": 0.98,           // existing (batch-4 #2)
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
    { "id": "link",            "label": "Listing reachable", "status": "pass", "detail": "…", "url": "https://…" },
    { "id": "web_search",      "label": "Found online",      "status": "pass", "detail": "…", "url": "https://…" },
    { "id": "official_source", "label": "Official source",   "status": "pass", "detail": "…", "url": "https://…" }
  ]
}
```

The `official_source` verifier id is new. It is emitted when an item's host is an official one, decided by the existing `is_official(host)` in `services/item_verification.py` (the same predicate the section Official tier relies on). Items may also carry the positive flags read by the cards and the trip summary: `live_fare` (flights) and `link_verified` (hotels / activities / places).

## Backward compatibility

The SPA and the backend ship as separate images and either can go live first, so both parts are strictly additive:

- **Older SPA + newer backend.** The SPA ignores `authority` / `as_of` and the `official_source` verifier id, and simply renders the existing `verified` chip and the existing verifier list. No official badge, but nothing breaks.
- **Newer SPA + older backend.** The backend sends no `authority` / `as_of` and no `official_source` id. `ItemVerifiedBadge` treats absent or malformed verification as "render nothing", so cards are byte-identical to before; `computePlanTrust` tolerates missing fields and reports `officialFacts` as false; the trip summary degrades to counting only `verified` / `live_fare` / `link_verified` signals.
- **No per-item chip from thin data.** Because the cards mount the chip only on a positive signal, an older or sparser payload yields fewer chips, never a wrong or alarming one.

## Android parity: TODO

This change is implemented on **web + backend** only. The backend fields are available to every client, but the Android app does not yet render the Official badge, the positive-only per-item chip, or the trip-level trust summary. Parity is **outstanding** and tracked in [Feature Parity](Feature-Parity.md). An older Android client is unaffected by the additive backend fields.

## Files

| Concern | File |
|---|---|
| Section header chip + popover | `frontend/src/components/VerificationBadge.jsx` |
| Positive-only per-item chip | `frontend/src/components/items/ItemVerifiedBadge.jsx` |
| Trip-level trust summary | `frontend/src/components/TripTrustSummary.jsx` |
| Trust rollup (pure) | `frontend/src/utils/planTrust.js` |
| Section verification + Official authority | `backend/app/services/verification.py` |
| Per-item verification + `official_source` / `is_official` | `backend/app/services/item_verification.py` |

See also: [Crawler Data](Crawler-Data.md) (where official facts come from), [Trip Planning Features](Trip-Planning-Features.md), [Feature Parity](Feature-Parity.md).
