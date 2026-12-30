# Argonaut — The Companion at Every Phase

**A roadmap for being by the traveller's side before, during, and after the trip — with a consumer "Travel Buddy" track and a customer-pulled SMB/Enterprise "Argonaut for Teams" track.**

> Status: **living roadmap (v3).** Measured against `CONSTITUTION.md` (North Star: the world's best travel planner *and* travel-journey app; user-first; delight; never-invent-data; web↔Android parity; rigour). This is a direction-setting document, not a committed implementation; each item still goes through brainstorming → design → plan → build → verify before it ships.
>
> v1 → v2 was hardened by three independent fresh-eyes reviews (product-strategy, technical-feasibility-against-the-code, constitution/honesty/UX). v2 → v3 incorporated two owner directions: **infrastructure is not a constraint** (a dedicated GCP platform is planned — see §0/§8), and **crisis/SOS handling must go beyond notification to full trip remediation** (see §5C "Crisis companion"). **§13 "What the review changed"** records the corrections, including two overclaims that were walked back.

---

## 0. Why this document exists

Argonaut is already an excellent *planner*. The gap — and the whole industry's gap — is the **planner → companion handoff**: the moment the traveller lands, most apps go quiet, exactly when stress and need peak (a delay, a closure, a flood, "now what?"). Our constitution promises to be by the user's side at **all** phases. Today we keep that promise strongly for Discovery and Planning, weakly for During-trip, and partly for Post-trip.

Two tracks, one engine:

- **Track A — "Travel Buddy"** (consumer): a live, honest, offline-first companion for the trip itself. **This is the hero and the priority.**
- **Track B — "Argonaut for Teams"** (SMB + enterprise): duty-of-care, traveller safety, expense-on-the-go, manager visibility, Scope-3 carbon.

**On "co-equal".** The two tracks are co-equal in *product ambition* and share one engine (Track B is largely Track A's data + roles + visibility + reporting). They are **not co-equal in sequencing.** Track B's real cost is non-feature work invisible to a feature roadmap — multi-tenancy, SSO/SCIM, admin, audit, DPAs, works-council sign-off, SLAs, a security posture, a sales motion. On a small team that work silently starves the consumer hero. So Track B is **customer-pulled**: we ship the *consumer-facing* primitives that also serve business travellers (SOS/crisis remediation, expenses + export, itinerary-derived status, group mode), and we build org/admin/compliance packaging **once a paying design partner is committing**. Co-equal vision; consumer-first build.

**Infrastructure is explicitly not a constraint on this roadmap.** The app runs today on a single always-free GCP VM, but a **dedicated, scaled-out GCP platform for the whole app is planned**. So scale, multi-tenancy, status/crisis polling, and admin-dashboard load are **not** gating factors or preconditions anywhere below. Where v2 treated infra as a Track-B precondition, v3 removes it: the only real Track-B preconditions are a paying partner and the privacy/legal spec (§5E). **Removing the infra limit does not relax the privacy, battery, and app-store-policy limits on location — continuous/background location still does not happen (§3.7, §9); those limits were never about infra capacity.** We also keep the standing budget disciplines (the hard LLM/API spend cap, kill switches, graceful degradation) as honesty/cost guardrails — with one carve-out: **crisis monitoring must never fail _silently_ under them** (§9).

---

## 1. Where we are today (honest inventory)

> ⚠️ Re-audit this section against the live services immediately before any build — a roadmap that mis-states the baseline mis-sizes the work. The notes below were verified against the code during review, but flag states move.

### Strong, live
- **Phases**: `dreaming → planning → ready → on_the_road → memories` from dates (`services/trip_phase.py`), with day-index.
- **Trips hub + Today view**: day heading, **daily check-in + streak + passport stamp**, **next-up card** (`NextUpCard`, clock re-reads every 60s), today's slots with **Directions** deep links + **"Went here"**, **"Near me"** (a navigation button, not an inline tile).
- **Offline pack** (a genuine moat): emergency numbers, embassy, phrases, address card, currency rate, itinerary — in IndexedDB; pure snapshot build (`services/offline_pack.py`). Competitors mostly ship a PDF.
- **`/nearby` v2**: live Google-Maps-grounded see/eat/shop/stay with ratings/open-now.
- **Expenses / Journal / Place ratings / Recap** (offline-queued via outbox); recap with scratch map, countries/continents, spend-vs-budget, "where next".
- **Alert pipeline**: fare/price watches, quiet hours, per-kind caps, grouped pushes, savings tally.
- **Carbon** engine (labelled estimates); **FCM + APNs** push.
- **Crawler official data**: FCDO medical list + travel advisories, official entry rules, embassy, emergency numbers (`services/crawler_facts.py`) — a real, sourced foundation for crisis features.

### Built but thin or invisible
- **A fuller push suite than you might remember**, all behind `notifications_v2_enabled` and **push-only (Android/iOS)**: pre-trip **T-30 visa, T-7 packing, T-1 check-in**, the **morning brief** (once per trip-day, 8–11am destination-local), and **weather-change** pushes (rain/heat/cold for outdoor slots within 3h). **The web client has no push at all**, so a web traveller gets nothing proactive. Pushes also silently skip without a valid account timezone / stored weather snapshot.
- **Today view shows no weather and nothing live** — weather lives only in a push and the stored snapshot.
- **On-device "near you" arrival** text exists in the catalog but the server never sends it; no geofencing.
- A **co-pilot** surface exists (Swap / "Why here?" pills, `intent: itinerary_qa`) — a seed for in-trip chat.

### Absent (the during-trip whitespace)
- **No live flight status** (delay / gate / boarding / baggage / "time to leave"). `live-check` only re-prices an existing watch. `baggage_sources.py` is a curated map of airline homepage links for the packing list — **not** live status.
- **No crisis/disruption remediation or itinerary re-cascade** from "now" mid-trip.
- **No traffic/ETA source** of any kind.
- No live transit beyond Maps deep links; no in-trip chat *mode*; no real-time **spend-vs-budget pulse**; no **receipt capture**; no **travel-document wallet**; no **real SOS** beyond the static card; no **consumer group mode**; no **photos** in journal/places/recap; **no SMB/enterprise capability at all**; and no offline **base map**.

---

## 2. The market, compressed

### Table stakes
One consolidated timeline · real-time flight status (delay/gate/baggage) · offline itinerary + passes + maps · check-in & "time to leave" nudges · in-trip support/messaging · local maps + nearby discovery.

### The delight bar
- **Flighty** (iOS-only): predictive delay alerts *with the reason*, "we told you before the airline," "where's my plane" (25h inbound-aircraft tracking), baggage-carousel number, lock-screen Live Activities. Most-loved in-trip experience in the market — **and it does not exist on Android.**
- **Mindtrip**: "magic camera" landmark ID (now commoditised by Google Lens / on-device Gemini — see §13).
- **GuideGeek** (Matador): lives in WhatsApp/Messenger/Instagram, zero install, any language, in-the-moment Q&A; monetised via DMO white-label.
- **Airline/airport apps**: live bag tracking + AirTag, Virtual Gate, Wallet boarding pass.

### Business travel (duty-of-care incumbents — a defended segment, not an open field)
**Concur (Locate), Navan, Spotnana, TravelPerk, Amex GBT/Egencia** all ship: "where are my travellers" maps, **incident-proximity** alerts (geo-targeted), 24/7 *human* support SLAs, **disruption rebooking**, expense-on-the-go, **Scope 3 / ISO 14083** carbon, approver dashboards. "No *AI-native* competitor" is true but irrelevant to buyers — they procure coverage, support SLAs, and integrations. Our honest, narrow wins for a **self-serve SMB** tier: honest labelled-estimate carbon, price, and no-TMC-complexity. We do not win enterprise on "AI-native".

### The decisive UX finding
GBTA/Spotnana: **89% want automated disruption rebooking; only ~57% are comfortable with it happening autonomously.** The winning pattern is **"AI prepares the fix, the human taps to confirm"** — exactly our never-invent-data home. **This applies doubly to a crisis:** in an emergency we must act fast *and* keep the human in control and deferring to official authorities (§9).

### Market gaps worth owning
1. **Companion for a trip we didn't plan** (most trips are booked across airline/OTA sites).
2. A **single, honest, phase-aware "today"** fusing flight + stay + activities + weather + money + local.
3. **Real offline-first depth** (a usable offline map + full pack, not a PDF).
4. **Honest, source-cited live info** — the market is full of unverified alerts and dark-pattern disruption upsells (Hopper's **$35M FTC settlement**, July 2026).
5. **Android parity for best-in-class flight tracking.**
6. **End-to-end crisis remediation for consumers** — business tools do duty-of-care; *nobody* gives an individual traveller a one-tap "get me to safety and remake my plan." **This is our signature opening.**
7. **Post-trip** is near-abandoned across the market.

---

## 3. Design principles for the companion layer

1. **Phase-aware, not feature-dumping.** Surface only what matters *now*.
2. **AI prepares, human confirms.** Never silently rebook, re-plan, or spend. One clear tap, with the reasoning and the diff shown. In a crisis, the same rule holds — speed comes from a ready-to-confirm plan, not from acting without consent.
3. **Three honesty tiers on every live datum — enforced, not aspirational.** **Observed** (real source + timestamp) · **Predicted** (labelled estimate, never stated as fact) · **Unavailable** ("we can't confirm this live right now" — never a guessed gate, delay, carousel, price, ETA, safe-route, or link). No live-fact tile ships without a real source behind its observed state.
4. **Offline-first, specified per feature.** A genuinely-critical layer — **SOS/crisis numbers, embassy, emergency itinerary, documents, phrases, currency** — is **fully offline and tested**. Live heroes are online-only and **say so**, with a visible connectivity state and an honest "last updated" stamp. The service worker never intercepts `/api`, so "degrade to the pack" is explicit IndexedDB reads per feature.
5. **Capability tiering instead of a false parity promise (owner-signed interpretation of §9).** Some hero features rely on sensors/OS surfaces with **no web equivalent** (camera, lock-screen live status, background/geofenced location; web push is iOS-only via an installed PWA). We define, **per feature in `docs/Feature-Parity.md`**, a **core experience** genuinely at parity across web + Android, plus **platform-enhanced layers** that degrade honestly. (Terminology: iOS has *Live Activities*; Android gets *ongoing/foreground notifications*.)
6. **Notification discipline with a hard ceiling.** A **single daily trip-digest budget** per trip-day with a hard ceiling and user-chosen channels; **Live "Today" is the pull surface** so most lives in-app. **Narrow safety exception:** only a **high-severity, high-proximity, authority-backed** event may bypass the budget and quiet hours (an evacuation order for your area). Lower-severity or distant events (a minor advisory, an M4.5 quake 200 km away) use the normal in-app/digest path — blasting those trains users to ignore the one that matters. Even bypassing alerts are geo-scoped and de-duplicated, and are **mirrored in-app so a user who muted push still sees them**.
7. **Privacy, battery, data frugality.** Location is opt-in, coarse where possible, off by default, revocable, roaming-aware; prefer **itinerary-derived** location over GPS. Never send user PII to outside services. (Crisis live-location share is an explicit, time-boxed, auto-expiring exception the user triggers.) **Crisis is the one place itinerary-derived location is not enough:** a high-severity official advisory is never suppressed because the itinerary says the user is elsewhere (they may be off-plan or diverted) — widen the radius, and prefer actual location when crisis consent is given.
8. **Honest i18n.** Every new UI string ships in all 7 locales (ship gate). Machine-translation features are labelled as such.
9. **Accessibility is a ship gate, not a persona.** Every new live surface meets WCAG 2.1 AA + screen-reader + dynamic-type. Accessibility *data* is shown only where sourced, labelled, "unknown" otherwise — never invented. **In a crisis, accessibility is load-bearing** (step-free evacuation matters most to those who need it).

---

## 4. Personas (what each needs *on the ground*, and whether the plan serves them)

**Consumer**
- **Maya, solo explorer (28).** Safety + serendipity + local tips, offline-capable. → SOS/crisis remediation, serendipity gap-filler, offline pack, honest live info.
- **The Patels, family of four.** "Leave by 1:20," kid-friendly nearby, one shared budget, **"where is everyone,"** and — if an earthquake hits — one plan that moves the whole family to safety. → Served **only with consumer group mode + crisis remediation**.
- **Jordan & Sam, couple.** Shared live plan, **split expenses**, a photo recap. → Group mode + photo journal.
- **Ravi, self-booked business traveller (SMB).** Flight status before the airline, "time to leave," **snap-a-receipt** expense capture, Wallet boarding pass. → Flight companion + receipt capture; the consumer seed of Track B.
- **Lena, long-haul budget backpacker.** Offline everything, money discipline, menu/phrase translation, low-data. → Offline map + pack + offline translator; honestly *not* the online-only heroes.
- **Dani, accessibility-focused traveller.** → Sourced-or-"unknown" accessibility info + the WCAG ship gate + accessible crisis guidance. ("Reliable step-free routing" as a *guarantee* is cut — no data source.)

**Business (customer-pulled)**
- **Priya, SMB owner (12 staff).** Light-touch "are they ok?", spend visibility, clean expense export. → Self-serve tier.
- **Marcus, enterprise travel manager.** Duty-of-care, incident-proximity, **crisis remediation + roster**, compliance, auditor-ready Scope 3. → Enterprise tier, gated on the privacy/legal spec (§5E) and a paying partner.

---

## 5. Feature catalogue (the full option space, by phase)

Each feature: **what · why it delights · what we build on · honesty/parity note.** Flagships ⭐. Track-B items **[Teams]**.

### 5A. Discovery — keep the lead
- Live "is it a good time?" context (season, events, holidays/closures) from crawler `public_holidays` + events agent — labelled, sourced.
- Watch-to-plan: discovered destination → fare/price watch in one tap.

### 5B. Planning — companion-ready plans
- **Inbound itinerary ingestion** ⭐ (**candidate flagship**): forward confirmations to a `trips@` address or parse a connected inbox → build a trip Argonaut **didn't plan**. Turns the During layer (and crisis remediation) on for far more users; natural SMB wedge. Reuses the link-import agent. Honesty: parsed facts labelled; never fabricate a missing detail. Privacy: inbox access scoped, revocable, PII server-side only as needed.
- **"Companion-ready" plan check**: every slot has address/coords + an offline fallback + emergency info before the trip.
- **Document wallet (device-only)**: boarding passes, confirmations, passport/visa, insurance. **Decision: device-only + hand-off to OS Wallet/Files — these do NOT enter the server snapshot.** "Local-first + server snapshot" is a contradiction and a breach honeypot; even with scaled infra, passport scans stay off our servers unless a real envelope-encryption + retention + incident model is explicitly designed and approved first.

### 5C. During the trip — the hero track

**Crisis companion & SOS remediation** ⭐⭐ — **the signature safety bet; goes beyond notification to remediation.** The hard rule throughout: **Argonaut never labels anything "safe" and never decides what is safe** — it surfaces official instructions and offers *options to consider*, always "verify with authorities." We have no live source of ground truth for what is safe in an unfolding disaster, and inventing one is the most dangerous data of all.
- **Detect & alert (honestly sourced, and only online).** Fuse (a) **official travel advisories** (crawler already provides FCDO + official entry/advisory data; extend with other national advisories) and (b) **disaster/hazard feeds** (earthquake/flood/wildfire/severe-weather/health; open feeds such as GDACS/USGS/weather-warning services, sourced + attributed) with the traveller's location, and push a **geo-scoped** alert with severity and the **official instruction surfaced verbatim** ("authorities advise evacuate / shelter in place") — never our paraphrase presented as fact. Only high-severity, high-proximity, authority-backed events bypass quiet hours (§3.6). **Honest limit (ship-gate copy):** detection and the alert itself are **online-only** — if the device is offline, Argonaut *cannot* detect or warn of a crisis; it can only show the pre-stored card when the user opens it. The product must say this plainly so no one relies on it as an always-watching net.
- **Remediate the remaining trip (one tap, human-confirmed) — gated on the official instruction.** "Help me now" produces a **remediation plan as options to consider, never imperatives**, and **branches on what authorities say**:
  - *Shelter-in-place / do-not-travel* → the plan is **shelter + comms + the official source + embassy/emergency contacts only.** It does **not** offer "move your hotel / route out" — doing so would oppose the order.
  - *Evacuate / free to move* → options: **accommodation outside the advisory's stated affected area** (as of a timestamp, "verify it's outside the zone with authorities"), **directions out via the user's maps app** ("we can't confirm road conditions — follow official routes"), **embassy/consulate + local emergency + nearest medical**, notify trusted contacts (and [Teams] manager), surface the traveller's own insurance/assistance details, and **re-cascade the rest of the itinerary** (cancel/reschedule what's affected).
  - Every option shown as a diff with reasoning; the user confirms. **Rebook where real inventory/a partner exists; otherwise advise with the free/official path first** — and say which is which.
- **Source-cited crisis follow-through** (buildable honestly, high value): surface the **visa/overstay/re-entry impact** of a disrupted trip from the crawler's official entry data (a lost week can cause an overstay) — a sourced fact, not advice. *Scoped gaps to design later:* money-stranded (frozen cards, ATM access, embassy repatriation loan), comms-blackout fallback, and dependents/unaccompanied-minor/medical-needs cases (consumer group mode covers only "is everyone safe").
- **Triggered by the user too.** A manual **SOS**: one-tap emergency call (correct local number), **share live location to a trusted contact** (explicit, time-boxed, auto-expiring — never continuous, with **delivery confirmation** so an unconfirmed/expired share is never shown as active), **"I'm safe"** check-in (also delivery-confirmed), embassy quick-dial, nearest hospital.
- **Offline-first & tested.** Destination emergency/embassy numbers, visa dates, and the critical card are **resolved and stored at pack-build so the SOS card works with no signal**; a live lookup is never the SOS primary. Live detection/remediation are online-only and labelled as such. The engine's crisis path has a **lower-latency, options-first mode** (not the ~300 s optimisation loop) and degrades to the pre-stored card offline.
- **Never fail silently under the spend cap.** Crisis-feed polling + crisis-path calls are **carved out of the spend-cap/kill-switch fail-fast**; if they genuinely can't be carved out, the app must **visibly tell the user "crisis monitoring is currently unavailable"** rather than go dark unannounced (§9).
- **Honesty/liability (see §9).** Always defer to and surface **official authorities**; never contradict them; never invent a route or an "all clear." A permanent, explicit disclaimer: *"Argonaut is not an emergency service — follow local authorities and call local emergency services directly."* Because actively directing a person in an emergency can create a **duty of care**, consumer crisis remediation carries a **named legal/safety review as a ship gate** (co-gating with the data-feed spike, §7), keeps every suggestion non-imperative, and retains a record of what was shown for incident review.
- **i18n honesty.** Official instructions are shown **in their original language + source link**; any translation is labelled machine-generated with "verify with authorities." Crisis content **cannot be guaranteed across all 7 locales** (feeds are English/national-language) — say so rather than imply it.
- Builds on: crawler official data (advisories, embassy, entry/visa dates), `/nearby`, hotels/getting-around/flights agents, the itinerary re-plan engine (see disruption bet), `trip_checkins`, the offline pack, the alert-delivery pipeline. New: the advisory/disaster feeds, the geo-scoped crisis trigger, the instruction-branched options-first remediation mode, the confirm/diff UI, delivery-confirmed shares.

**Disruption advice (v1) & rescue (vision)** ⭐⭐ — the everyday sibling of crisis remediation. When a flight slips / an activity closes / weather clashes, re-sequence **what the user controls** forward from *now* (lock elapsed days, anchor to current city/time), show the diff + reasoning, user confirms. Reuses the audit→revise loop (`itinerary_optimization.optimize`) but adds: forward-only partial re-plan, new trigger inputs (`current_day`/`location`/`now`/`disruption` — none exist today), a diff/confirm UI, and the lower-latency mode shared with crisis remediation. **v1 is *advice*; true *rescue* (actual rebooking) needs real inventory + a data/rebooking partner** — flagged, not implied. (Reuse is ~40–50% of the engine, not the 80% an earlier draft claimed — §13.)

**Live "Today"** ⭐ — the living home screen of the trip and the notification **pull surface**. Fuses today's weather *now* + next-up slot + **"time to leave"** + open-now + a **budget pulse** + any active alert. Builds on `TodayView`/`NextUpCard`/`/nearby`/`carbon_daily`/expenses. New (honest sizing): a today-aggregation surface (**no backend today endpoint exists**), a client-facing weather read, and a **traffic/ETA source that does not exist yet** (and can't be Google grounding — §13). Budget pulse is small.

**Flight & journey status companion** ⭐ — live delay/gate/boarding/**baggage**/"time to leave" + connection risk; Android **ongoing notification** (not a "Live Activity"). **Closes the Android gap Flighty leaves open.** Honesty tiers enforced. **Hard dependency: a paid aviation data feed** — de-risked in Phase 0 (§7).

**Ask Argonaut — in-trip mode** ⭐ — context-aware chat that knows your itinerary, location, today, preferences, offline pack. **Honesty rule:** real-time questions ("is it open now / is my train cancelled / is it delayed / is it safe here") are **forced to live grounding** (`/nearby`, live-check, advisories) or an explicit "I can't confirm this live right now" — **never** answered from stale model knowledge. Builds on existing chat + `intent` routing + co-pilot.

**Spend pulse & receipt capture** ⭐ (shared with [Teams]) — real-time expenses vs. daily/trip budget, currency-aware; **snap a receipt → on-device multimodal OCR → categorised** expense (reuses the Vertex seam; no new vendor). OCR'd amounts are **user-confirmed**, labelled observed vs. estimated; the one-meaning money rules hold.

**Consumer group / companion mode** ⭐ — shared live trip among trip members: opt-in group check-in and (opt-in, coarse, time-boxed) **"where is everyone,"** shared running budget + **split-expense settle-up**, and **group crisis status** ("is everyone safe?"). Serves the Patels and Jordan & Sam; the **honest bridge primitive into Teams** (same data, no surveillance framing).

**Offline base map / area pack** ⭐ — a usable downloadable map for the destination area (offline-first currently has no map behind it). Where offline-first becomes a moat; also the canvas on which to show the embassy, the advisory's stated affected area, and an offline route *to the user's maps app* in a crisis (we draw the map; we never assert a route is safe). Own spike (tile/licence approach).

**In-trip connectivity / eSIM** — "running low on roaming data → one-tap eSIM top-up." Reuses plan-time SIM data; honesty-friendly; **affiliate-monetizable**. (Connectivity also matters for crisis reachability.)

**Serendipity & gap-filler** — "free afternoon" / "it's raining" → 3 options near you now, re-planned on confirm.

**Offline menu/sign translator** — camera menu/sign translation extending the offline phrase pack. **Labelled machine translation**, with an explicit **"do not rely on this for allergies/medical/legal"** warning. (The kept, honest slice of the old "Magic Lens"; landmark ID is cut — §13.)

**Evening digest** — "today you walked X, saw Y, spent Z; tomorrow starts with…" within the daily budget.

**Transit companion** — offline transit map + live getting-around where a real source exists; ticket/fare info.

**Photo journal & memory capture** ⭐ — photos on journal entries, places, check-ins. Feeds the recap. Device-first; user owns.

**Close the web-push gap** (enabler, honestly a full build) — VAPID + a web-push sender (new dep) + a subscription store (endpoint + keys) + SW `push`/`notificationclick` handlers + subscribe UX + settings. Not a routing add; on the critical path for parity and for **web users getting crisis alerts at all**.

### 5D. Post-trip — win the abandoned phase
- **Auto-recap "trip wrapped"** ⭐ — cinematic shareable summary (route, stats, photos, spend, carbon, countries).
- **Expense reconciliation & export** (shared with [Teams]) — tidy spend, CSV/PDF. (The LTV lever — don't let "wrapped" out-prioritise it.)
- **"On this day" / relive + re-book** — resurface memories; one-tap "plan a trip like this again." (The retention lever — §10.)
- **Smart review prompts** — nudge ratings for places actually visited (`visited_at` known).

### 5E. Track B — "Argonaut for Teams" (customer-pulled) **[Teams]**
Built on the consumer primitives above + roles/visibility/reporting. **Preconditions before any B-code:** (a) a paying design partner; (b) the **privacy/legal spec** below. *(Infra is not a precondition — the dedicated GCP platform covers scale, tenancy, residency; §0.)*

- **Duty-of-care + crisis dashboard** ⭐⭐ — manager view of who's where and trip status, and in an incident a **live roster**: who is in the affected area, who has checked in safe, who has a remediated plan. **Default to itinerary-derived location (no GPS).** Live GPS is per-incident, time-boxed, auto-expiring — never continuous.
- **Privacy/legal gate (blocks B-1 code):** per-trip opt-in; the traveller sees **exactly** what the manager sees; hard off-duty/off-hours invisibility; data minimisation + short retention; a named legal basis + DPA + works-council sign-off; **regional gating that disables tracking where law forbids it.** Duty-of-care is for the traveller's safety, not surveillance — designed and messaged that way.
- **Incident-proximity alerts + crisis remediation with manager visibility** ⭐ — the consumer crisis flow, scoped to a team, with an approver and policy context. Needs the same advisory/disaster feeds (safety-critical correctness; cannot be built on Google grounding — §13).
- **Check-in-safe / "I'm OK"** ⭐ — traveller taps safe after an incident; manager sees a roster. Extends consumer SOS + `trip_checkins`.
- **Expense-on-the-go + export** ⭐ — receipt OCR, categories, per-trip budgets, CSV/GL export; virtual-card linking later.
- **Policy & compliance nudges**; approver dashboards.
- **Scope 3 / ISO 14083-aligned carbon export** ⭐ — auditor-ready emissions for CSRD-reporting SMBs; explicit about method and uncertainty.
- **Team coordination** — shared itinerary for an offsite/conference, group check-in, group spend.
- **Packaging** — SMB self-serve first (light duty-of-care + expense + visibility, low price); Enterprise later (SSO/SCIM, admin, compliance exports, SLA).

---

## 6. Signature "wow" moments (design these as showcases, not bullets)

"It works" is the floor (§1). Craft the emotional peaks — the reveal, the copy, the motion:

1. **"Authorities say evacuate — here are your options."** A flood/strike/quake hits; the official instruction appears verbatim, and one tap lays out options to consider — accommodation outside the stated zone, your embassy contact, directions via your maps app, and a re-cascaded rest-of-trip — each "verify with authorities," each confirmable by you. Honest, not heroic: the relief is that someone laid out the moves while deferring to the people who actually know. The moment no consumer app owns. (When the order is *shelter in place*, the same tap gives shelter guidance + comms + the official source — never "leave.")
2. **"We told you before the airline did."** The gate-change/delay push that beats the airline's own app — ours to own on Android.
3. **"I fixed your whole day."** The everyday disruption-advice reveal: a cancelled train, one tap re-sequences the rest of the day.
4. **"I'm safe → family notified."** The one-tap relief moment.
5. **The cinematic "trip wrapped."** The post-trip memory that gets shared.

---

## 7. Phased roadmap (sequenced, dependency-aware)

Sizing is relative effort, not calendar. Every phase ships web + Android together (capability-tiering §3.5), keeps CI green, and stays additive + feature-detected via `/api/config` so the independent SPA/backend deploy is safe.

### Phase 0 — Foundations, de-risking & "make what we have visible"
- **Flight-data-feed go/no-go spike** (gates the flight flagships): licence terms, storage/scheduled-use rights, cost vs. the spend cap, coverage.
- **Crisis-data-feed spike**: advisory + disaster/hazard sources (coverage, latency, licence/attribution, cost) — gates crisis *detection*. (Crisis *remediation* reuses owned agents + the re-plan engine, so it is less vendor-bound.)
- **Traffic/ETA source decision** (a real directions/traffic API; Google grounding is barred from scheduled use).
- **Web Push** build (enabler) + surface the existing morning-brief/weather on the **web Today**.
- **Live weather row + budget pulse** on Today.
- **Evening digest** + the **single daily notification budget** ceiling (with the safety-alert bypass).

### Phase 1 — The Live Trip core (incl. the safety floor)
- **Crisis companion & SOS remediation — detection + SOS + offline safety floor** ⭐⭐ (remediation re-plan lands with Phase 2's engine work; the alert + SOS + offline card ship here).
- **Live "Today"** full fusion ⭐.
- **Flight & journey status companion** ⭐ (if Phase-0 feed is a "go").
- **Receipt capture (OCR)** → Spend pulse.
- **Inbound itinerary ingestion** ⭐ (strong candidate to pull earlier for reach).

### Phase 2 — Intelligence, assistance & remediation
- **Disruption advice v1** ⭐⭐ and the **shared re-plan engine** that also powers **crisis remediation** ⭐⭐ (forward-only, safety-first mode, human-confirmed).
- **Ask Argonaut in-trip mode** ⭐ (live-grounding honesty rule).
- **Consumer group / companion mode** ⭐ (incl. group crisis status).
- **Serendipity gap-filler**; **offline menu/sign translator**.

### Phase 3 — Memory, offline depth & the post-trip win
- **Photo journal / memory capture**; **Auto-recap "trip wrapped"** ⭐; **expense reconciliation & export**; **"on this day" / re-book**; **smart review prompts**.
- **Offline base map / area pack** ⭐ (also the offline crisis-map canvas — embassy, affected area, route to the maps app; can move earlier if offline is prioritised).
- **In-trip eSIM**.

### Track B — customer-pulled (starts when a paying partner + privacy spec exist)
- **B-1:** Duty-of-care + crisis dashboard ⭐⭐ (itinerary-derived) + check-in-safe roster.
- **B-2:** Incident-proximity + crisis remediation with manager visibility ⭐; disruption advice with approver.
- **B-3:** Expense-on-the-go + GL/CSV export; policy nudges; approver dashboards.
- **B-4:** Scope 3 / ISO 14083 export ⭐; SMB self-serve + Enterprise packaging.

### Dependency spine
Crisis/advisory feeds (Phase 0) → crisis detection → crisis remediation (on the Phase-2 re-plan engine). Flight feed (Phase 0 go/no-go) → status companion → disruption advice. Traffic source (Phase 0) → "time to leave". Web push (Phase 0) → everything proactive on web (incl. crisis alerts). Consumer SOS + group mode → duty-of-care/crisis dashboard → incident-proximity. Receipt OCR → expense-on-the-go. Carbon engine → Scope 3 export.

---

## 8. How it fits the existing architecture (with the review's corrections)

- **Alert *delivery* reuses cleanly** (`notifications_db`, `push.notify`, quiet-hours/caps in `alert_delivery`, a one-line category add in `notify_settings`) — plus a **safety-alert class that bypasses caps/quiet-hours**. But the **watch/scheduler is price-semantic** (`fare_watch.FareCheck`, `alert_schedule` keys off price + SerpAPI budget) — **flight-status and crisis/incident monitoring are event-driven, non-price** and need a **parallel source + scheduler + trigger path**, not a new `PriceSource`.
- **Crisis remediation + disruption advice reuse the audit→revise loop** (`itinerary_optimization.optimize`) but add forward-only partial re-plan, new `current_*`/`disruption` request inputs, a diff/confirm UI, and a **lower-latency safety-first mode** (the current loop's ~300 s budget is the wrong shape for an emergency). ~40–50% reuse, not 80%.
- **Crisis detection** adds advisory + disaster/hazard feeds (new sourced inputs, each with licence/attribution, a kill switch, cache, graceful degradation — like the crawler/SerpAPI integrations) and a geo-scoped trigger that, for high-severity events, **prefers the traveller's actual location (with crisis consent) and widens the radius** rather than trusting itinerary-derived position (which under-detects when the user is off-plan or diverted).
- **Live "Today"** needs a new aggregation surface (**no today endpoint exists**) + a weather read + the new traffic source.
- **Web Push** is a full transport build on both halves (VAPID, sender dep, subscription store, SW handlers, UX) — not a routing add.
- **Offline**: extend `offline_pack.build_pack` cheaply for data (incl. the crisis card); **documents/photos need a new binary-storage design** (device-first per §5B); live features read IndexedDB explicitly.
- **New live vendors** (flight status, traffic/ETA, advisory/disaster feeds) each need a licence/terms check (esp. storage/scheduled-use), cost under the **spend cap**, a kill switch, and honest degradation. **Google Maps/Search grounding is contractually barred from scheduled/stored use**, so it cannot back scheduled "time to leave", incident alerts, or crisis monitoring.
- **Infrastructure scale is not a design factor here** (§0): the dedicated GCP platform covers tenancy, a location store with retention, status/crisis polling, and admin load. (The limiter on *continuous/background* location remains privacy + battery + app-store policy, not infra capacity — §3.7/§9 — so it still does not happen.) **Track B is still a second product plane** (org/membership/role tables, an org-scoped authz dimension over ownership-keyed endpoints, the location store, manager read-models, admin, SSO/SCIM, billing) — that complexity is real engineering and GTM work, just **not an infra bottleneck**.

---

## 9. Risks, ethics & honesty guardrails

- **Never invent live or safety data** (three tiers, §3.3). A wrong gate/delay/ETA is bad; a wrong **safe route or "all clear" is dangerous**. Crisis guidance is **surfaced from official authorities verbatim and attributed**; Argonaut never contradicts authorities, never declares an area safe, and never invents an evacuation route. Where we don't know, we say so and point to the official source.
- **Crisis remediation is help, not authority — and is gated on the official instruction.** When authorities say *shelter in place / do not travel*, the remediation offers shelter + comms + the official source only; it **never** offers "move / route out" (that would oppose the order). "Move" options appear only when the instruction permits movement. Every suggestion is a non-imperative, **confirmable option** with the free/official path (embassy, official evacuation guidance, airline rebooking) surfaced first. Because directing a person in an emergency can create a **duty of care**, consumer crisis remediation has a **named legal/safety review ship gate** and retains a record of what was shown for incident review. Permanent, prominent disclaimer: *"Argonaut is not an emergency service — follow local authorities and call local emergency services directly."*
- **Reliability + the honest offline limit are ship gates.** The offline safety floor (numbers, embassy, visa dates, pre-stored card) must pass no-signal tests every release — **and the product must state plainly that detection/alerting cannot fire offline** (it is online-only), so no one treats it as an always-watching net.
- **Crisis monitoring never fails silently.** Crisis-feed polling + crisis-path calls are carved out of the spend-cap/kill-switch fail-fast; if they cannot be, the app shows "crisis monitoring is currently unavailable" rather than going dark unannounced.
- **Disruption/crisis-moment ethics — a mechanism, not a slogan.** In any "AI prepares, human confirms" diff: rank options by **user benefit only** (never commission-ordered), disclose any affiliate inline, **always surface the free/official path** and a "do nothing" option, and **ban countdown timers / fake-scarcity copy** — most of all during a crisis, where exploitation is worst.
- **Location.** Opt-in, coarse, off by default, revocable, roaming-aware; prefer itinerary-derived. Crisis live-location share is explicit, time-boxed, auto-expiring. **[Teams]** adds the §5E legal gate (DPA, works-council, regional disablement). Background location also triggers **app-store review gates** — a real shipping cost, budgeted.
- **AI hallucination in-trip** — real-time/safety questions forced to live grounding or official sources; translator carries allergen/medical/legal warnings and a confidence/"AI guess" label.
- **Notification fatigue vs. safety** — a hard daily budget for everyday nudges; **safety/crisis alerts bypass it but are geo-scoped and de-duplicated** so they never become spam. Opt-out of *non-safety* categories is a release-blocking health metric; safety alerts are not silently defeated by a global mute (surfaced in-app even if push is off).
- **Document/photo sensitivity** — device-first; nothing sensitive in the server snapshot without a real, approved security model.
- **WhatsApp/SMS** (if ever built) — reactive-first; proactive only within opt-in + policy windows/templates; provider cost + PII-egress reviewed before commit. (A crisis SMS fallback for no-data situations is attractive but carries the same constraints — scope deliberately.)
- **Scope/sequencing** — Track B behind a paying partner + privacy spec; don't become a TMC. (Infra is not the limiter; focus and compliance are.)

---

## 10. Success metrics (with teeth)

- **Safety (ship-blocking gates):** crisis/SOS offline-path reliability (must pass no-signal tests every release); **crisis-alert accuracy vs. the official source** — false alarms and mis-scoped alerts (wrong severity/proximity bypassing quiet hours) are a bounded, release-blocking failure; **does-not-contradict-authority** on every remediation. Speed (time-from-incident-to-options-offered) is tracked but **strictly subordinate to correctness** — a fast wrong plan is worse than "here is the official source."
- **Honesty (ship-blocking gates):** live-tile **accuracy / correction rate**; **non-safety** notification opt-out rate (target); per-session notification volume.
- **North-star:** **repeat-trip / re-plan rate** and retention — During-trip is a cost centre unless it drives people back.
- **During-trip engagement:** % of `on_the_road` trips with a daily open; disruption-advice + crisis-remediation confirmations; "time to leave" taps; SOS/"I'm safe" usage; in-trip chat sessions.
- **Parity:** web vs. Android core-experience + usage parity (platform-enhanced layers tracked separately, honestly).
- **Post-trip:** reconciliation adoption (LTV) alongside "trip wrapped" shares (virality); review-prompt conversion.
- **[Teams]:** seats; duty-of-care coverage (% travellers trackable **and** opted-in); check-in-safe response rate; crisis-roster completeness; expense-export adoption; Scope 3 reports generated.

---

## 11. The handful of bets, if we could only do a few

Consumer track alone, done sharply, beats the market:
1. **Crisis companion & SOS remediation** — the signature safety bet no consumer app owns (and the heart of the duty-of-care story for Teams).
2. **Live "Today" + Web Push** — the trip's home screen from owned data; pays down the parity-critical web gap.
3. **Flight & journey status on Android** — real, loved, differentiated because Flighty is iOS-only.
4. **Ask Argonaut in-trip + the honesty/source-labelling layer** — the universal surface and the moat.

(With a strong case to add **inbound itinerary ingestion** for reach.)

---

## 12. Open questions for the owner

1. **Crisis-data feeds** — approve a Phase-0 spike on advisory + disaster/hazard sources (national advisories, GDACS/USGS/weather-warning-class), accepting licence/attribution and a small recurring cost? Crisis detection depends on them; remediation reuses owned agents.
2. **Flight-data feed** — approve a Phase-0 vendor spike (Cirium/FlightAware/AeroDataBox-class)? Two flagships depend on it.
3. **Disruption vs. rescue** — comfortable shipping **advice/remediation** (re-sequence + rebook where inventory exists, advise otherwise) and deferring guaranteed rebooking until a data/rebooking partner exists?
4. **Track B gating** — agree Track B is **customer-pulled** (no org/admin/compliance build until a paying design partner + the privacy spec)? (Infra is no longer a gate per your direction.)
5. **Documents & photos** — accept **device-only + OS-Wallet handoff** (no passports/photos in the server snapshot) for now?
6. **Reach lever** — pull **inbound itinerary ingestion** early?
7. **First body of work** — commit **Phase 0 + the safety floor + the three/four bets** as the first implementation, keep the rest as approved vision?

---

## 13. What the review changed (Elephant-Goldfish record)

Three independent fresh-eyes reviews (product-strategy, technical-feasibility-against-the-code, constitution/honesty/UX) reshaped v1 → v2; two owner directions reshaped v2 → v3.

**v1 → v2 (independent critique):**
- **Walked back two overclaims.** (a) "~80% of the disruption engine exists" → **~40–50%**; the reusable part is the *loop*, not the mid-trip forward-only re-plan, triggers, diff/confirm UI, or latency shape → bet re-scoped to "advice", with "rescue" partner-gated. (b) "Web push is a routing add" / "new watch kinds slot into the pipeline" → both **full builds** (the pipeline is price-semantic; the SW has no push support).
- **Surfaced hidden vendor risk** (flight status, traffic/ETA, risk feeds all new paid feeds; Google grounding barred from scheduled use) → **Phase-0 go/no-go spikes** gate the flagships.
- **Fixed a false parity promise** → **capability-tiering doctrine**, owner-signed, per-feature. Corrected "Android Live Activity" (iOS-only).
- **Hardened honesty** (observed/predicted/unavailable tiers; real-time chat forced to live grounding; translator allergen warnings; disruption-upsell guardrail made testable).
- **De-risked the business track** (co-equal as vision, consumer-first build; privacy/legal gate explicit; "open flank" framing dropped).
- **Resolved two liabilities** (passport/photo → device-only; SOS → offline-first, pre-stored, tested, disclaimer).
- **De-decorated personas** (added consumer group mode; cut "step-free routing" guarantee; accessibility as a ship gate).
- **Added three missing bets** (inbound ingestion, offline base map, in-trip eSIM) and **cut/deferred** Magic landmark-Lens (kept the offline translator), the WhatsApp/SMS bridge, and DMO white-label.
- **Gave metrics teeth** and **named the signature wow moments**.

**v2 → v3 (owner directions):**
- **Infrastructure removed as a constraint/precondition everywhere.** A dedicated GCP platform is planned; scale, tenancy, a location store, status/crisis polling, and admin load are no longer gating factors. Track B's only preconditions are now a paying partner + the privacy/legal spec. (The privacy/battery/app-store limits on *continuous/background* location stay — they were never about infra.) Kept the standing budget/kill-switch disciplines (honesty/cost, not infra).
- **Crisis/SOS elevated from "notify" to "notify + remediate the whole trip."** New flagship **Crisis companion & SOS remediation** (§5C): sourced detection (advisories + disaster/hazard feeds, geo-scoped), one-tap human-confirmed remediation of the remaining plan (accommodation outside the stated zone, embassy, re-cascade), offline safety floor, and strict defer-to-authorities honesty/liability guardrails (§9). Woven into the wow moments (§6), phasing (§7), architecture (§8), metrics (§10), the Teams dashboard (§5E), and the "few bets" (§11).

**v3 — focused safety/honesty review (a fourth fresh-eyes pass on the crisis addition, before commit):**
- **Banned the word "safe" as a label.** We never call an accommodation, route, or area "safe" — we show "outside the advisory's stated affected area, as of <time>, verify with authorities" and draw routes into the user's maps app ("we can't confirm road conditions"). Inventing a safe-route is the most dangerous data of all.
- **Gated remediation on the official instruction.** *Shelter-in-place / do-not-travel* → shelter + comms + official source only; never "move / route out."
- **Made the offline limit explicit (ship-gate copy).** Detection/alerting is **online-only**; offline, the app can only show the pre-stored card — stated plainly so it's never mistaken for an always-watching net.
- **Bounded the quiet-hours bypass.** Only high-severity + high-proximity + authority-backed events bypass; everything else uses the normal path; mis-scoped alerts are a release-blocking failure.
- **Added a consumer duty-of-care ship gate** (named legal/safety review; non-imperative options; retained record) — not just a Teams concern.
- **Carved crisis monitoring out of the spend-cap fail-fast** (never go dark silently; otherwise show "crisis monitoring unavailable").
- **Crisis geo-scoping prefers actual location** and widens the radius (itinerary-only under-detects when off-plan/diverted).
- **i18n honesty for crisis** (official text in original language + source; machine-translation labelled; not guaranteed in all 7 locales), **delivery-confirmed** location-share and "I'm safe," latency subordinated to correctness, and a **visa-overstay/re-entry** element added from the crawler's official entry data (money-stranded, comms-blackout, dependents noted as scoped gaps). Fixed the lingering infra phrasing so "no infra limit" never reads as "continuous location is fine."

---

*Appendices available on request: A — competitive source notes; B — detailed architecture mapping with file references; C — the full per-feature parity-tiering table for `docs/Feature-Parity.md`; D — crisis-data source shortlist with licences.*
