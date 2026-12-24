# Verification Architecture — the Trip Knowledge Graph

> **Status: step 0a (honest labels) and most of step 1b (the money and carbon ledgers) are built; the rest is a
> design.** Section 19.5 has a record of what was built on 2026-12-24 and where it differs from the plan. What ships today is the
> section labeller (`backend/app/services/verification.py`), the background item checks
> (`backend/app/services/item_verification.py`) and the [badges](Verification-Badges.md) on web and Android.
> Sections 4.1, 4.3 and the "Signal" and "Gap" columns of 4.4 describe the app as it is; 4.2 describes faults
> already fixed; 19.3 records what step 0a built. Everything else is a proposal, built in the order given in the
> [roadmap](#15-roadmap). Parts of steps 1 and 1b were tried in throwaway prototypes, noted where used
> (`backend/scripts/verification_prototypes.py`); none of that code is in the product. Last full review: 2026-12-24.

**In one minute.** AI agents write the trip. A separate checker, which uses rules instead of AI, tests it. Does
each place exist? Is it in the right city? Does the day fit? Do the money and the carbon add up? Are the
traveller's wishes met? Every fact and every number remembers where it came from. A problem is either repaired
and checked again, or put to the traveller as a choice. Nothing is called "Verified" without outside evidence,
and no total is called exact when part of it is an estimate.

**Reading guide.** For everyone: sections 1–5, the worked example in 14, the roadmap in 15 and the open
decisions in 17. Section 4.4 lists the signals the app already produces for budget, carbon and Trip
Optimization. Sections 6–12 explain the methods in plain words, then name them; 13 gives expected running
times. Section 16 holds the building decisions. Section 18 gives every method in exact form. Section 19 is the
work plan, written so that a person or an AI agent can build from it; where it differs from 16, section 19
decides. The glossary is section 20 and the references are section 21. The app's own pipeline has *phases*;
this roadmap has *steps*.

## 1. Why: two weaknesses of AI agents

Every full search uses a fleet of agents. Up to fourteen specialists run at the same time
(flights, weather, hotels, activities, places to see, walking tours, events, visa, SIM, tips,
emergency card, getting around, currency and, when enabled, place facts). Others follow or
support them: itinerary, stress test, packing, pricing, travel ease and the item verifier. Chat
has its own agents. They are good at the hard part: understanding what a traveller wants.

They share two weaknesses:

1. **Their answers vary** (non-determinism). The same question can give a different hotel list or
   order of days.
2. **They state wrong facts confidently** (hallucination): a museum that has closed, a temple in
   the wrong city, a price that never existed.

The app already limits both. Each agent gets up to four attempts and must return strict JSON. In
full searches the itinerary is audited by a stress-test agent and revised. Links and many facts
come from sources instead of the model. What is missing is one checker that tests the whole trip
the same way every time.

## 2. The principle: the Guesser, the Checker and the Fixer

> **Let the agents guess. Let a separate system check. Repair, then check again.**

- **The Guesser** is the fleet of agents. It supplies taste, language and ideas, and may be wrong.
- **The Checker** uses rules and arithmetic. The same plan with the same saved evidence always
  gives the same verdict, and the verdict says why.
- **The Fixer** changes the plan and sends it back to the Checker. In steps 1–3 the Fixer is the
  itinerary agent, told exactly what to fix. From step 4 a route solver can also propose fixes.

This pairing is called a **neuro-symbolic** design: neural networks plus symbolic logic. Researchers who study
planning with language models reach the same split and call it an *LLM-Modulo* framework: the model proposes,
and outside checkers accept or reject [58].

**When a problem cannot be fixed.** The app allows two revisions per search, and this design keeps
that limit. A conflict that survives stays visible as an open warning; it is never hidden.

**When the traveller is asked.** The Fixer may reorder, retime or drop stops the agents chose; the
traveller is told what changed and why. It must ask before dropping something the traveller asked for, going over the
money budget or a carbon target, or changing trip dates.

## 3. The one picture everything uses: the Trip Knowledge Graph

The **Trip Knowledge Graph** is a set of things joined by their relationships.

- **Things:** the traveller, cities, neighbourhoods, flights, hotels, activities, places, events,
  days and time slots.
- **Relationships:** located in, scheduled at, comes before, reachable in, needs a visa, costs, emits,
  confirmed by.
- **On every fact:** its source, the date it was read and how it was obtained.

Much of it already exists: the place tables (`places`, `features`, `admin1`), the itinerary, the trip request,
the prices on every result and the carbon calculator's lines. Two parts are new: opening hours, and positions
for venues that our tables lack.

Step 1 needs only times and stops, so it uses a small time-only version. Step 1b adds money and carbon, which
need no new outside data. The full graph arrives in step 2.

### 3.1 Three ledgers on one graph

A trip spends three things: **time, money and carbon**. Each relationship in the graph can carry all three.
Getting from the hotel to a museum takes minutes, costs a fare and emits some CO₂e. A museum visit takes an
hour and costs a ticket. So the Checker keeps three ledgers over the same graph.

| Ledger | Unit | Where the numbers come from today | Strongest basis | Weakest basis |
|---|---|---|---|---|
| Time | minutes | Flight times, slot parts of the day, travel estimates (step 1) | a live flight; sourced opening hours | a position the agent wrote |
| Money | US dollars | `price_usd` on flights, activities and SIM plans; `price_per_night_usd` and `total_price_usd` on hotels; the itinerary's slot costs; fare and price watches | a live fare; a watched price | a price an agent wrote |
| Carbon | kg CO₂e (all greenhouse gases, counted as CO₂) | `POST /api/carbon/trip` and the itinerary's daily footprint | a published figure for that flight (code `measured_tim`) | an assumed quantity (`estimate`) |

Every number in a ledger is a **guarded quantity**: a value, or a low and a high value; a unit; and a *basis*
that says how it was obtained. Guarded quantities add up by three rules (11.9, F19):

1. **Units must match.** Dollars per person are never added to dollars per trip. Kilograms worked out on
   different bases may share a total only when the total names each basis (F19).
2. **A total is as strong as its weakest part.** One AI-written price makes the whole total an estimate.
3. **A missing number is missing.** It is listed, never counted as zero.

The carbon ledger already works much like this: every line of the carbon answer has a `method`, a `source` and
its assumptions, and no agent output is ever used as an emission figure. The kilograms come only from
`services/carbon.py`. It is the model for the money ledger, with two gaps of its own (4.4). The time check
uses slightly different words for the same idea; a table in F19 lines them up.

### 3.2 Two dates on every fact

A fact has two dates. **Valid for** says when it is true: a fare for these travel dates, opening hours from May
to September. **Read on** says when we looked. A fare read last week for next month's flight is a different fact
from one read today. Keeping both dates is a standard database practice, called *bitemporal* [73]. It works
as long as we save each reading when we take it and never change it afterwards. The
venue fact store keeps both for hours, positions and closures (`read_on`, `expires_on`, and the dates inside the
value). Prices already keep both in the watch history (F22); they are not copied into the fact store.

### 3.3 Shape rules

Before any check runs, the graph is tested against a short list of **shape rules**, an idea borrowed from a web
standard for describing what a graph must contain [74]. They turn "never invent data" into a test:

- every fact has a source tag;
- every price has a currency, a unit (per person, per room and night, per trip) and a basis;
- every emission has a method and a source;
- every sum equals its parts. A total written by an agent is recomputed, never trusted (the web standard does not cover this
  one, so we write it ourselves);
- no number is negative, and no date lies outside what its kind allows.

A part of the graph that breaks a shape rule is reported as badly formed (`malformed`) and left out of the checks that need
it. It is never repaired with a guess.

### 3.4 The graph also helps the agents

The graph is not only for checking. Facts with a source can be handed to an agent before it writes, wrapped as
untrusted reference data, as the crawler's facts are today. An agent that is given the museum's sourced hours
has less to guess. The rule stays the same: the agent may use a fact, and only the Checker may vouch for it.

## 4. What happens today, and its known faults

### 4.1 The pipeline

| Pipeline phase | What happens | Where the Checker fits |
|---|---|---|
| 0: instant | Curated tables answer for visa, SIM, tips, getting around, currency and emergency | They are reference facts, able to go out of date. They vouch only for text that comes from them |
| 1: agents together | Each section is labelled and streamed; some are re-sent after background checks | Per-item checks, on evidence already fetched |
| 2: itinerary | The itinerary agent writes the days, the stress-test agent audits, up to two revisions follow | The time engine joins the audit |

A revision is kept only if it is no worse: fewer serious findings, or the same number with a score
at least as good. Only full searches (`/api/search` and its non-streaming twin) use this loop. Chat
plans do not, so they are outside this roadmap for now (open decision 4 in section 17).

### 4.2 Label faults, corrected by step 0a

> **Fixed on web, Android and the backend on 2026-12-23.** The table is kept because it explains the rules in section 5.

These mattered more than any new algorithm. They broke the constitution's "never invent data" rule or
weakened what "Verified" means.

| Section | What earned "Verified" before | Why that was too much |
|---|---|---|
| SIM, tips, getting around | Always, even after AI text replaces the curated text (since PR #295) | The agents never see the curated tables, so nothing supports the label |
| Currency | Same, when no published rate is attached | Same |
| Hotels | Every searched hotel's name was found in a search result | One signal, and it says nothing about price or availability |
| Walking tours | A provider page was read and there are listings | One signal for the whole list |
| Visa, emergency card | One curated table agrees; or, after the background checks, that table plus one web page | Our own table is not an outside source, and for visa it covers the visa type only |
| Weather, place facts, live fares | One direct source: the weather service, a cited page or the live fare | The source is good, but "Verified" suggests two |
| Activities, places, events, flights | Two passing checks, one of them not the AI | The AI check judges **the same search results** the search check used. One web page can produce both passes |
| My Plan summary | Counts any live fare or any name found online as "independently confirmed" | Repeats the hotel fault across the whole trip |

There was also a fault in the other direction: visa and emergency facts from an official source could
lose their "Official" badge once the background checks finished, because the marker was not passed on.

### 4.3 Facts the app does and does not have

| Fact | Today |
|---|---|
| Opening hours | None stored |
| Venue positions | Written by the itinerary agent, so they cannot be used to check it. The place tables hold towns, parks, islands and some monuments and historic sites, but not museums, restaurants or hotels |
| Slot times | "Morning", "afternoon" or "evening" plus a duration. The web and Android apps estimate clock times from these |
| Flight arrival | A local clock time. Live results lose the arrival *date*; AI results mark it as "+1" |
| Travel times | Estimated from straight-line distance. The server and the web app use different assumptions |
| Closures | Public holidays when the crawler is on; permanent closures when search and the AI check agree |
| Visa processing time | Free text, already turned into days for trip preparation |
| Rooms needed | Not asked. Three rules are in use: the carbon calculator assumes one room per two travellers and says so; hotel and trip price watches price one room per four guests (`hotel_prices.rooms_for`); Compare uses one per two adults and seniors. The cost helpers count one hotel price |
| Prices | Live fares are observed (`live_fare`) and are already the total for all travellers: the live search asks for `adults = num_travelers`. An AI-written fare is per person. Hotel, activity and SIM prices and the itinerary's slot costs are written by agents. Fare and price watches store observed prices over time, for watched trips only |
| What the budget covers | Not settled. The request field ("Total trip budget"), the flight, hotel and stress-test prompts ("$X total") and Compare (`services/compare.py`) treat `budget_usd` as the total for the party. The Budget planner (labelled "per person") and the chat itinerary prompt ("$X/person") treat it as per person (open decision 6) |
| Emissions | Never written by agents. Each line is a published figure for that flight, a published factor times a quantity, or a labelled estimate. The quantity is sometimes agent-written: the itinerary's coordinates, or the route of an AI-written flight |
| Real outcomes | Visits, stars and notes per place, but not "was it open and as described?". Trip expenses (`trip_expenses`) record what was really spent |

### 4.4 Signals the app already produces: budget, carbon and Trip Optimization

Three features already compute much of what a Checker needs. This section lists every part of each, what it
tells us, how far it can be trusted and what is missing. "Gap" means a fault or a missing link found while
reading the code on 2026-12-24.

**Budget.** Web: `utils/budgetPlanner.js`, `utils/bestValuePackage.js`, `utils/planHelpers.js`. Android:
`BudgetPlanner.kt`, `BestValuePackage.kt`, `PlanCost.kt`.

| Part | Signal | Use in the Checker | Gap |
|---|---|---|---|
| Budget on the request (`budget_usd`) | The traveller's money wish | A wish in the rule-book (6.1) | Different parts of the app read it as a total or as per person (4.3) |
| Budget planner shares (Flights, Stay, Activities, Everything else) | A wish per category, the same shape as the carbon targets. Defaults: the cheapest fare, the median nightly rate × nights, and 15 % for activities | Per-category wishes | The shares stay in the browser. A re-plan sends only the new total, so no agent ever sees the split. The 15 % is our own default |
| "Fits" and "over" sets; over-budget cards are dimmed and tagged, and "Show only what fits" hides them | Already has three answers: fits, over, or unknown when a price is missing | The model for the money ledger | Most prices it judges are AI-written, and the screen does not say so |
| Activity picks within the share | Best relevance first, then cheapest; an item that does not fit is skipped | Choosing the best set within a limit, a classic problem with an exact answer (F20) | Taking the best-looking item first can miss a better set |
| "Find cheaper hotels" | A repair with a real effect: a filtered hotel search | A lever: one change with a measured effect (11.11) | None |
| Best-value package | Rule-based picks of a flight, hotel, activities, walking tours, places and a SIM, with reasons (within 15 % of the cheapest fare, fewest stops, 90 minutes saved; hotel review 7 or more) | Picks, and the reasons shown | It does not read verification. It only avoids flights marked as estimates when others exist. Its total uses the plan-cost arithmetic of the next row |
| Plan cost and cost breakdown | Flights + hotel + activities + SIM for My Plan | The money ledger of a plan | A missing price counts as 0 without a note. An AI-written fare is per person and is counted once, while a live fare is already the party's total, so the two are not the same unit, and the drawer says "Flight prices are per person". Rooms are not considered. Local transport has no numeric fare |
| Itinerary costs (`estimated_cost_usd`, daily and total, per person) | AI-written estimates, with AI-written sums. The traveller can edit a slot's cost | Ledger lines with the weakest basis; a traveller's own figure is taken as given | The sums are not recomputed |
| Live fares, fare calendar, Google's typical range | Observed prices; a published range | Observed lines; the range is a sourced low and high | Only when live prices are configured |
| Fare and price watch history | Observed prices over time. Watches already mark every price "observed" or "estimate", freeze estimates and never alert on them | Price evidence over time (F22). Step 1b's five trust words grew out of these two | Used for alerts only, and only for watched trips |
| Trip price watch | One total for a saved plan's flight, hotel and activities, each part marked Live or Estimate | A third cost calculator, with its own rules (the cheapest fare on the dates, one room per four) | Its total can differ from My Plan's for the same trip |
| Price alerts (savings tally, price story, AI tip) | "Caught a drop of $X" counts observed drops only | Observed evidence | The AI tip is an opinion |
| "Search the web now" (`/api/live-check`) | Prices with sources, for the asking traveller only | May be shown, never stored (10.1) | None |
| Compare and "Surprise me" | A cost estimate; an AI-written "rough cost range" | None | An AI-written range is exactly what 11.10 rules out |
| Budget from Preferences (low, medium, high as $1,000, $3,000, $8,000) | A budget the traveller never typed | A hint, not a wish | Today it reaches the agents as if typed |
| Pricing advisor | An AI-written price curve "from training data"; the crawler's typical fares when on | The curve is an opinion, never evidence. Typical fares are reference data | The small price chart looks like real price history |
| Stress-test `budget` findings | The reviewing agent compares the stated budget with the itinerary's own estimate | A lead for the money ledger to confirm (11.13) | The agent is given a total budget and a per-person estimate and must do the arithmetic itself. It is also told the first fare is per person, which is wrong for a live fare |
| Trip Remix "Half the budget" and "Make it luxe" | A re-plan with a new money wish | A contract to check afterwards (11.12) | Nothing checks the new plan against it |

**Carbon.** Backend: `services/carbon.py`, `carbon_daily.py`, `carbon_live.py`. Web: `CarbonFootprint.jsx`,
`CarbonPlanner.jsx`, `utils/carbonPlanner.js`. Android: `CarbonPlanner.kt`, `CarbonFootprintCard.kt`.

| Part | Signal | Use in the Checker | Gap |
|---|---|---|---|
| Trip footprint lines | Each line has `kg`, `method` (`measured_tim`, `factor`, `estimate`), `source`, `params`; assumptions have codes | It **is** the carbon ledger | The arithmetic is the model. Two gaps: a `factor` line can rest on an agent-written quantity (the itinerary's coordinates, the route of an AI-written flight), and parts with no factor, such as helicopter flights and airport transfers, are left out without changing the total's wording |
| Flight figures | Google's Travel Impact Model when present, else the UK government's (DESNZ) distance factors | Two published methods | The two count different things: our carbon page notes that the first leaves out the non-CO₂ effects of flying at altitude and the second includes them [80]. One total can mix the two |
| Newer factors and grid intensity from the crawler | `crawler_source` with a date on every line that used one | Sourced facts with two dates (3.2) | The 70 kWh per room-night is our own assumption, and is labelled |
| Lower-carbon hint | A train instead of a short flight, with both figures | A lever with a measured saving | Timetables are not checked. The time ledger must test it before it is offered as a fix |
| `targets_hint` | For each category: the current figure, each lever on its own, and the floor, the lowest figure the levers can reach (for food, the best single diet) | Levers with measured effects, and proof of what cannot be reached | Savings inside one category do not add up, and the screen does not say which levers reach a target. Lever names are English only |
| Carbon planner | Sliders that become `carbon_target_kg`, `carbon_targets` and `carbon_appetite` | Wishes, per category and in total | **Nothing checks that the re-plan met them.** The targets reach agents only as prompt text. The stress-test agent is given the targets but not the plan's measured footprint, and must still judge an overshoot |
| Carbon dial (`carbon_appetite`: low, balanced, flexible) | A preference | A hint with a strength (6.1) | None |
| Daily footprint on the itinerary | `carbon` per day and `carbon_total_kg`, labelled estimates, meals not included | A per-day ledger that lines up with the day's stops | It differs from the trip figure by design (no meals), which must be explained, not flagged |
| Comparisons (car km, share of a yearly budget) | Derived from the total | Carry the total's basis | None |
| Diet, cabin and rooms | Diet is chosen by the traveller. Cabin and rooms are always assumed today: the endpoint accepts them, and no client sends them | Assumptions, shown with their codes | The search request has no diet, so only the carbon endpoint knows it |
| From target to dial (`suggested_appetite` = 1 − cut ÷ 0.45) | How a target reaches the agents today: as a stronger or weaker preference | A hint | The mapping is our own, and says so |
| Built-in assumptions | Local travel as 40 % metro, 40 % bus, 20 % taxi; 10 km a day without coordinates; fixed distances for boat trips, day trips and drives; children count as adults; a yearly budget of 2 t per person | Assumptions with codes | All are ours and are labelled; none has a published source |
| The factor table (`carbon_factors.json`, `factors_version`) | Generated from published files, refreshed yearly, pinned by tests | The versioned source of every factor | None |
| Licences | The Travel Impact Model figures are share-alike (CC BY-SA 4.0) | A term to respect when facts are stored (10.1) | The graph must not merge share-alike figures into other data |

**Trip Optimization** (the Trip Health Check). Backend: `.agents/stress_test.md`, `agents/stress_test_agent.py`,
`services/itinerary_optimization.py`. Web: `components/results/TripOptimization.jsx`. Android:
`TripOptimization.kt`, `StressRecheck.kt`.

| Part | Signal | Use in the Checker | Gap |
|---|---|---|---|
| Findings (id, severity, category, day, suggestion) | An AI reviewer's judgements | Leads: things to look into. Each goes to the check that can confirm it (11.13) | The agent is told to apply "well-known real-world facts", such as usual museum closing days. An unsourced fact can therefore trigger a revision |
| Categories | `pacing`, `timing`, `visa`, `weather`, `budget`, `logistics`, and `carbon` when carbon targets or the low-carbon dial are set | Each maps to a ledger or a rule | `carbon` is sent but is missing from the agent's own list and from the web and Android icon tables |
| Score (0–100) and overall colour | A number the agent chooses, by a rule of thumb | None as evidence | It is hand-made, like the confidence number that step 0a removed, and it decides which revision is kept. The code can already derive it from the findings (the function `_derived_score`) but does so only when the agent sends none (open decision 7) |
| Repair loop | At most two revisions; a revision is kept only if no worse; `mitigated`, `unresolved` | The repair loop of F8 | The time engine joins it in step 1 |
| `resolved` | The agent says which findings the revision fixed | The engine decides for its own findings | An agent's word is the only proof today |
| Selected optimizations (`optimizations`, at most 12) | The traveller's chosen fixes, sent with a re-plan | Contracts (11.12) | The stress-test agent is asked whether they were honoured. An agent judging an agent is not a check |
| "Re-check my edited plan" | The same audit on the traveller's edited plan | The same checks, on the edited plan | None |
| One re-plan request for all changes | Carbon targets, budget, optimizations and trip type travel together | One contract for the whole request | None |
| Travel estimates given to the agent | Straight-line times between stops, described as lower bounds | The engine uses the web's schedule rules (package 1-2). The agent's prompt keeps its own lower bounds, so the two can differ | Server, web and Android estimate differently today |
| "Tight schedule" note on the itinerary | A second timing warning, worked out in the app (a day that starts over 45 minutes late or runs past 23:00) | Must agree with the engine | It can contradict an engine finding (package 1-5) |
| "Your plan changed since this check" | A verdict is marked stale when the plan changes | The same rule for engine findings | None |
| Swap and "Why here?" answers | An agent's reasons about the plan | None | Nothing checks them |
| Chat plans | No Trip Optimization at all | Open decision 4 | Chat plans are not audited |

**What this adds up to.** The carbon ledger is the strongest, because no agent writes its figures. The money
ledger is the weakest, because most prices are agent-written. Trip Optimization is today a second Guesser
reviewing the first. Step 1b (section 15) turns these signals into checks.

**Who closes each gap.**

| Gap | Closed by |
|---|---|
| What the budget covers; rooms | Open decisions 6 and 3, then package 1b-5 |
| Missing price counted as 0; per-person and party prices mixed; sums not recomputed | Package 1b-2 on the server; 1b-5 on the screens |
| Re-plans never checked; no figure for an overshoot | Packages 1b-3 and 1b-4 |
| Score chosen by the agent | Open decision 7, then package 1b-4 |
| Reviewer findings with no proof | Package 1b-4 records; open decision 10 decides what follows |
| Budget shares never sent | Open decision 8, then step 3 (`over_share`) |
| Better activity picks | Step 3 (F20) |
| Best-value package ignores verification | Step 2 |
| The price chart that looks like history; AI-written cost ranges; "fits" on AI-written prices | Not owned yet. These are honest-wording faults of the step 0a kind and need a small package of their own (open decision 12) |
| Mixed flight bases; parts left out of the carbon total | Package 1b-3 names both beside the verdict; open decision 9 |
| Preferences budget treated as typed | Step 3 |
| Three cost calculators | Package 1b-5 for My Plan, which also adds one sentence beside the trip price watch's total saying how it is worked out |
| "Tight schedule" note | Package 1-5 |
| Not owned yet | The agent's own budget arithmetic and its per-person fare line; `carbon` missing from the agent's category list; the train lever's timetable; no diet on the search request. Each needs a line in a later plan |

## 5. What each label means

This table is the single definition. Every other section follows it.

| Label | Requires | Level sent to the apps |
|---|---|---|
| **Sources disagree** | Outside sources conflict, or the text shown contradicts an outside source or our own curated table. Both sides are shown | `conflict` |
| **Official** | Read from the responsible authority's own record, with the date it was read. A search result that merely points to a government page is one outside source, not Official | `verified` + `authority: official` |
| **Verified** | Two independent outside sources agree | `verified` |
| **From a named source** | Read directly from the service or business that provides it: a live fare, the weather service, a tour's own page, a cited fact. For activities, places and events, the item's own page counts only as one website, because the AI may have supplied the link | `partial` + `basis: source` |
| **Partly verified** | One other outside source agrees | `partial` |
| **Reference** | The key fact comes from, or matches, our curated tables, which may be out of date | `partial` + `basis: reference` |
| **Estimate** | Calculated from stated assumptions, such as a travel time | `unverified` (no `basis` is sent; in step 1b the word *estimate* belongs to numbers, F19) |
| **Not confirmed** | No outside source found, not checked yet, or impossible to check. The details say which | `unverified` |

If several fit, the highest row wins, with one exception: when an ordinary source or our own table contradicts an
official one, the official fact is shown with a note about the difference. Our curated tables are not
an outside source, so they never count toward "Verified". They can still raise a warning.

**One label, one key fact.** Sections and items mix sourced facts with AI-written text, so each label speaks
only for its *key fact*:

| Section or item | Key fact |
|---|---|
| Visa | The type of entry permission needed |
| Emergency card | The police, ambulance and fire numbers |
| Hotel, activity, place, event, walking tour | That it exists, under that name |
| Flight | The fare if it is live, otherwise the flight itself |
| Weather, currency | The forecast; the exchange rate |
| Place facts | The cited facts. With none, Not confirmed |
| SIM, tips, getting around | The text itself |

A section takes the weakest label among its key facts, except that any conflict shows as **Sources
disagree**. The details list what the label does *not* cover, for example "Prices and tips here are
AI-written".

**What the traveller sees.** Section headers and cards show a chip only for good news: **Verified** or
**Official** in a header; on a card also a live fare or a listing found online. This is today's rule on web and
Android, and step 0a kept it. The other labels are **not badges and are not shown as such**: the owner decided on
2026-12-23 that no badge is added for them. They live in the data, and the reasons can be read in the item details.
**Sources disagree** on a visa or an emergency number always keeps its visible
warning.

Two rules hold everywhere:

- **Existence and fit are separate.** "Is it real?" and "does it fit the day?" are different
  questions with different answers. Fitting well never makes something more real.
- **AI agreement is not a source.** It can lower trust or prompt a check. It never counts toward
  any label.

A problem of fit is not a label. It is a **finding** with a reason: "clashes" when sourced facts
prove it, "may clash" when an estimate is involved.

Screens used to show a confidence number beside some labels. It was a hand-made score, not a
probability, so step 0a removed it. A measured number may return in step 6b, if the owner agrees (open
decision 5).

**As built.** The apps receive `basis` only as `source` or `reference`, on `partial`. The `estimate` basis
arrives with the ledgers in step 1b, where it describes numbers, not labels.

## 6. One rule-book with a strength dial

Many methods can check a plan: logic, time networks, automata, probability. One idea joins them:

> **A hard rule is a soft rule whose strength is infinite.**

```
strength = ∞    a law               a venue cannot be visited while it is closed
strength ≈ 8.0  a near-certain rule two stops with the same name and address are the same place
strength ≈ 2.0  a preference        stops on one day should be near each other
strength ≈ 0.4  a gentle hint       one more reputable page slightly supports a place being real
```

The finite numbers are illustrations; real ones must be learned in step 6b. Together the rules form a
**weighted first-order rule-book** over the graph. Exact tools handle the infinite-strength rules,
probability handles the rest, and so **they compose instead of competing**. This is the idea behind a
**Markov Logic Network**: logical rules with strengths, which together define a **probabilistic
graphical model**. In that model:

- an item's **confidence is its marginal probability**: its chance of being right, given the rules
  and evidence. There are two for every item, "is it real?" and "does it fit?", and rules about fit
  never feed the first;
- its **explanation is the strongest rules it breaks**. This is a readable summary, not the whole
  calculation, because an item can also score low simply for lack of support.

The basic form handles yes/no statements only. Minutes and money are worked out by exact tools
first, and only their yes/no results enter the network.

### 6.1 Laws, wishes and hints

| Class | Rules | If broken |
|---|---|---|
| **Laws** (infinite) | A venue is open for the whole visit · a stop starts after the previous one ends, plus travel · nothing starts before arrival, or runs into the time needed to reach the departing flight · a hotel is not used before check-in · the visa can be ready before departure | A proven or high-severity break must be fixed; a less certain one is shown as a warning (16.3). A visa that cannot be ready goes straight to the traveller, because moving stops cannot fix it |
| **Laws** of arithmetic (infinite) | Units match · a total equals its parts · a missing number is not zero (3.1, 3.3) | The part is `malformed` and is not used |
| **Wishes** (hard until the traveller releases them) | Total cost ≤ a budget the traveller typed · each Budget planner share · total footprint ≤ `carbon_target_kg` · each category of `carbon_targets` · every selected optimization is applied · every must-include place appears · trip dates | Ask the traveller, with priced choices (11.11). Whether a budget or carbon finding may still start a revision by itself, as today, is open decision 11 |
| **Hints** (finite) | Nearby stops together · a sensible pace · the carbon dial · extra supporting evidence | Lower score |

Details that would otherwise cause false alarms:

- **Cost** is Σ(price × units needed) in one currency. A hotel is priced per room and night, a
  ticket per person. Taxi fares have no numeric price today and are listed as not included. Itinerary costs are
  per person. What the budget covers must be settled
  first (open decision 6). The number of rooms must be asked for or shown as an assumption.
- **A wish about money has five answers** (F19): over, may be over, cannot tell (a price is missing), within,
  or depends on your picks. Only "over" and "within" are definite. A carbon target has three: met, missed by
  an amount, or cannot tell.
- **Visa time** counts working days and leaves room for an appointment. The existing
  `trip_prep.visa_lead_days` already does the first part and should be reused.
- **Hotel check-in** covers using the room. Leaving bags early is fine.
- **A must-include place** counts as present only when it has a slot. Today, places that do not fit
  become a note on the day; those must be reported.

If laws contradict each other, no plan can satisfy them and the probabilities have no meaning. So
laws are always checked first, then wishes, then hints.

## 7. The checks

Each check answers one question and explains itself.

**a. Is it in the right place?** (*grounding*) Match each city to the place tables, get each
venue's position from an outside source, and measure the distance to that day's city. Far from every
city on the route means "wrong city". The limit starts at 100 km and is tuned on test trips; stops
marked as day trips are compared with their own destination. A Kyoto temple in a Tokyo day is about
360 km out. With only the agent's own position, the answer is "cannot check". Later, **Personalized
PageRank**, a way to rank things by their links, can score how relevant an item is to the trip.

**b. Does the day fit?** (*Simple Temporal Network*) Write the day as rules such as "B starts at
least 30 minutes after A ends", measured from local midnight of that day. The
**Bellman-Ford** algorithm [56] says whether all rules can hold together. If not, it returns a loop of
rules that clash, which becomes the explanation. Step 1 can use a simpler exact form, one walk through the day (F2). **Floyd-Warshall** [57] then gives the earliest and
latest time for every stop.

This method checks *one* order of stops with *one* opening period per visit. It cannot express "A
before B, or B before A", or "open 10–13 or 15–18". A day has few stops, so we try the few possible
combinations; larger choices go to the route solver (11.5) or check e.

NASA's MAPGEN tool used constraint-based planning and temporal reasoning to help build daily plans
for the Mars rovers [55].

**c. Do the trip's rules hold?** (*Datalog*) If-then rules, such as "an event must fall inside the
trip" or "this activity has a minimum age". Basic Datalog always finishes. Dates and ages are
compared before the rules run, and each result records the facts it used.

**d. Is the plan complete and in order?** (*temporal logic over finite traces, run as an
automaton*) Reads the trip slot by slot. A "never" rule, such as "no two stops overlap", fails at
the exact slot. An "eventually" rule, such as "every must-see appears", can fail only at the end.
The trip's stages (dreaming, planning, ready, on the road, memories) can be checked the same way:
for example, a trip marked "ready" that needs a flight should have one.

**e. Anything left over** (*an SMT solver, z3*) Conditional prices and mixed yes/no and number
rules. It works offline and returns a set of clashing rules, which we then trim (11.7). It is a
native library, and the app's container is limited to 550 MB, so its memory use must be measured
first. It may never be needed.

**f. Is it real?** (*outside evidence*) Only the outside world can say. The app searches with
DuckDuckGo first and a paid search only if that fails, checks links, and compares visa and emergency
facts with reference tables. Hotels have only the name search today.

**g. Does the money add up?** (*guarded sums*, F19) Add the plan's prices line by line: an AI-written fare ×
travellers, a live fare as read, nightly rate × nights × rooms, ticket × travellers. Each line keeps its unit and
basis. Compare the total with the budget and give one of five verdicts: over, may be over, cannot tell, within
(with "by estimates" when a price is AI-written), or depends on your picks.

**h. Does the carbon add up?** (*the carbon ledger*) The calculator already gives every line with its method.
The check compares each category and the total with the traveller's targets, says by how much a target is
missed, and names the smallest set of levers that would reach it (11.11).

**i. Was the re-plan honoured?** (*contracts*, F21) Every re-plan carries wishes: a budget, carbon targets,
selected fixes. After the new plan arrives, each wish is tested against it (11.12).

**j. Is the reviewer's finding real?** (*propose and confirm*, F8) A finding from the stress-test agent is a
lead. It is passed to the check that can confirm it. A confirmed finding carries proof. For the others, the
record says whether a check looked and found nothing, or could not look (11.13).

**When things run late.** Start with spare time (11.6). A later version can allow ranges, such as
"the transfer takes 60–120 minutes" (*a Simple Temporal Network with Uncertainty*). It then asks
whether you could still succeed by adjusting as delays happen; that is **dynamic controllability**.
An unknown opening time is different: it is a missing fact, not a delay.

## 8. Combining the evidence

"Not checked" and "sources disagree" must never blur into one middling number, so version one does
not average anything. It applies the label table in section 5: remove copies (11.2), count
independent sources, and look for disagreement.

Later steps can do more:

- **Belief propagation** on the graph (step 6b) lets a problem spread: if a flight is wrong, the day
  built on it is in doubt. The network is a **Markov random field**, meaning each item depends
  directly only on its neighbours. With loops the answer is approximate, so it needs a step limit and
  a fallback. It may change only the "fit" score, up or down, never "is it real?".
- **Dempster-Shafer theory** also keeps "unknown" apart from "conflict". It gives ranges, not
  probabilities, so it is an alternative to belief propagation, not something to switch to midway. If
  tested, use a rule that copes with conflict (Yager's or Dubois-Prade's) and combine all sources
  together, not in pairs, because pairing them in a different order changes the result.

## 9. Choosing the next check and the next repair

Both are decisions made under uncertainty with a limited budget. The general framework is a **Markov
Decision Process**; since the truth is hidden, strictly a *partially observable* one. We use simple
rules inspired by it.

- **What to check next, within one search:** the check with the best expected value per second,
  weighted by harm (11.8).
- **What to re-check over weeks, for saved trips:** facts drift while nobody looks. The **Whittle
  index** is made for such "restless" problems.
- **How to repair:** the exact clash becomes a "must fix" rule for the next version. This is
  **counterexample-guided synthesis**: each new version must avoid the exact problem found in the last. A
  better-known relative, CEGAR, does the same for models of programs. **Monte-Carlo Tree Search**, which explores promising edits by sampling, is
  kept in reserve for cases the route solver cannot handle. Among plans that pass, prefer the best
  supported items and the least change.
- **What to offer the traveller:** every possible fix is a *lever* with its effect in minutes, dollars and
  kilograms (11.11). Offer the smallest set that works, never a long list.

**Markov chains**, which model step-by-step chance, have one optional use: estimating how likely
delays are once we have real delay data.

## 10. How far this goes, and its limits

- **Varying answers.** Agents will still vary. The Checker will not, given the same plan and saved
  evidence. To keep that true, limits are counted in steps, sources are combined in a fixed order and
  any random search uses a fixed seed. If a clock limit is hit, the result is "not checked", never a
  half-finished verdict.
- **Invented facts.** Many break a check: wrong city, impossible day, no source. **Not all do.** An
  invented restaurant on the right street, at a sensible hour and price, passes every logic check.
  Only outside evidence catches it, so without evidence it stays "Not confirmed".
- **Consistency is not truth.** A plan can fit perfectly and be wrong.
- **Bad facts give bad proofs.** A proof built on an invented opening time is an invented proof
  (11.1).
- **False alarms cost trust too.** A checker that cries wolf will be ignored. Every step has a
  false-alarm limit (section 15).
- **Complexity is a cost.** If a simpler method scores as well on the test set, it wins.
- **The agents stay essential.** The Checker removes errors. It does not add delight.

### 10.1 Safety, privacy and failure

- **Web text is data, never instructions.** Pull out typed values, such as a time or a date, and
  reject anything else. A page is "official" because of its web address, not because it says so.
- **Respect source terms.** Tripadvisor content and Google-grounded results may not be stored, so
  they cannot be saved evidence. Share-alike figures, such as the Travel Impact Model's, are never merged into
  other data. Every new source needs a licence check first.
- **Keep little.** Saved evidence holds facts and links, not traveller details, and expires. Answers
  about visits are optional and are deleted with the account.
- **Fail quietly and honestly.** If a check crashes or times out, the plan still appears and the item
  says "not checked".
- **High-risk facts** (visa, emergency, medical) always link to the responsible authority, whatever
  the label says.

## 11. Foundational algorithms

Each closes a gap a traveller would feel. 11.1–11.8 come straight from published research. 11.9–11.13 are our
own constructions, assembled from published parts for this app and kept simple on purpose. 11.9 and 11.11 were
tried in small prototypes, with the results given; 11.10, 11.12 and 11.13 are rules, not algorithms, and have
not been tried. 11.14–11.17 extend published methods and need data before they can be judged.

Pairing a language model with a solver for travel is already established. On the TravelPlanner benchmark
[59], where language models alone rarely produce a plan that meets every requirement, one model-plus-solver
system reported a 93.9 % success rate [54]. Such systems check *constraints*, against a closed database. What
this design adds is checking *the facts underneath* (is the price observed? is the venue real?) and doing it
in a live product, for time, money and carbon together. The tourist-trip literature has studied the scheduling
side for many years [61].

### 11.1 Facts that remember their source

*Provenance.* Every fact carries its source, and every conclusion keeps the list of facts it used. A
line of reasoning is only as strong as its weakest fact. If several lines reach the same conclusion,
the strongest one is used. (This is about conclusions we work out. Whether a fact is "Verified" still
follows section 5.)

- **Traveller sees:** "Closed on Mondays, according to the museum's own site."
- **Bonus:** when one fact changes, the list shows which conclusions to redo.

### 11.2 Counting witnesses, not echoes

*Copy detection.* Ten blogs repeating one mistake are one witness. Start simply: the same website,
owner or near-identical text counts once. The full statistical method needs many overlapping
sources.

- **Fixed a real fault in step 0a:** the same website now counts once (see "Activities, places, events,
  flights" in 4.2). Owners and near-identical text follow in step 2.

### 11.3 Inconsistency as a lie detector

*Semantic entropy.* Ask the same factual question several times. If the *meaning* of the answers
changes, the model is probably guessing. This turns the first weakness into a detector for the
second.

- **Limits:** a model that is wrong the same way every time looks certain, so agreement proves
  nothing. It costs extra AI calls, so use it only for important facts that lack a source.

### 11.4 A badge with a measured error rate

*Conformal risk control.* Using past items whose truth we know, set the bar for "Verified" so that
the expected share of items that are *badged and wrong* stays under a chosen limit, such as 5 %.

- **Traveller gets:** a badge backed by a published number.
- **Limits:**
    - The number is an average, not a promise about one item or one trip.
    - The known items must resemble new ones. Volunteered answers may not, so check a random sample
      too.
    - A 5 % limit needs at least 19 known items even with no errors, and hundreds to be useful. Items
      from one trip are related, so count trips, not items.
    - The scoring must be fixed on separate data first.
    - The limit is a share of all items. We must also publish how often a badged item is wrong, which is
      the figure travellers care about.
    - The label table still applies: no outside sources, no badge, whatever the score.

### 11.5 Agents choose, a solver schedules

*The team orienteering problem with time windows.* Each place has a value, a visit length and opening
times, and each day has limited hours. Find the days worth the most. *Iterated local search* does
this quickly: insert stops, shake the plan, repeat.

- **How work is split:** agents decide what is worth seeing and why; the solver decides order and
  timing. With correct inputs, overlaps and impossible transfers cannot occur.
- **Limits:** the result is good, not provably best. The most efficient day is not the nicest, so
  meals, rest and pace are part of the value.

### 11.6 Breathing room

*Slack.* The time network also shows how late each stop can start before something breaks.

- **Traveller sees:** "You can leave the market up to 35 minutes late. The tight spot is the ferry."
- **Limits:** spare time is shared. Using it at one stop reduces it at the next, so amounts never add
  up. It is only as good as the travel estimates.

### 11.7 Small sets of choices

*Minimal conflicts and minimal corrections.* Find a clash with nothing unnecessary in it, and changes
where every part is needed. That is not always the smallest or cheapest change. Finding the cheapest,
or an amount such as "$140 more", is a separate calculation.

- **Traveller sees:** "These three wishes don't fit together. Drop the day trip, add $140, or start
  at 8:00?" At most three choices, because the number of combinations can explode.

### 11.8 Checking what could hurt most

*Adaptive greedy selection.* Do the check with the best expected value per second, look at the result,
choose again. A wrong visa rule can ruin a trip and a wrong café cannot, so visa, emergency and medical
facts come first.

- **Limits:** when checks never hurt and each extra check helps a little less than the one before, this rule
  is proven to get, on average, at least about 63 % of the value of the best possible order. With a strict time limit that proof does not fully apply, so also compare
  with the single best check. We treat it as a good rule of thumb.

### 11.9 Guarded sums for money and carbon

*Guarded quantities.* A plain number hides three things: its unit, how sure we are, and whether anything is
missing. A guarded quantity carries all three, so mistakes that plain arithmetic allows become impossible.

```
quantity = low, high, unit, basis          missing items are listed beside the total
add      : units must match; lows add, highs add; the weaker basis wins
compare  : with a limit → over | may be over | cannot tell | within | depends on picks      (F19)
```

- **Traveller sees:** "At least $2,480 of your $3,000, by estimates: the flight is a live fare, the hotel and
  activity prices are not. Two activities have no price, so we cannot yet say whether the trip fits."
- **Fixes real faults:** a missing price counted as zero, a per-person fare added to a party total, a sum
  written by an agent and never recomputed (4.4).
- **Why it is sound:** if every true value lies inside its range, the true total lies inside the total's range.
  This follows from adding inequalities; a random test of 20,000 totals guards the implementation.
- **Limits:** it proves nothing about whether a price is true. It only stops the arithmetic from hiding doubt.

### 11.10 Honest ranges

A range is shown only when the world supplies one. There are three such cases today:

| Kind of spread | Where it comes from | Example | Enters a sum? |
|---|---|---|---|
| **Choice** | The traveller has not picked yet | "Stay: $840–$2,100, depending on the hotel" | Yes |
| **Method** | Two published methods count different things for the same item | A flight's footprint by the Travel Impact Model and by the DESNZ factors | No. Shown as two named figures, never as an average (open decision 9) |
| **Published** | The source itself gives a typical range | Google's typical fare range for the route | No. It is shown beside a price; it does not bound this trip's fare |

An agent-written price has no range. It is a single figure with the weakest basis, and no margin is invented
around it. This keeps "never invent data" true for uncertainty as well as for facts. A fourth kind, a range
seen in a price's own history, is a research option (11.15).

### 11.11 Levers: every fix priced three ways

*Smallest sufficient change.* A **lever** is one change with its measured effect on each ledger: minutes,
dollars, kilograms. The carbon calculator already produces levers (`targets_hint`). The Budget planner's "Find
cheaper hotels" is one. Every repair of the time engine is one too.

When a wish is missed, the Checker searches the levers for the **fewest changes that are enough**, and among
those the **gentlest**: the one that overshoots the target least.

- **Traveller sees:** "To reach 420 kg, one change is enough: eating vegan for the week (−61 kg). Taking the
  train instead of the flight would save far more (−300 kg) but is a bigger change."
- **Real numbers.** London to Paris and back (LHR–CDG), two travellers, seven nights, one hotel, nothing else
  picked, from the calculator on 2026-12-24: 476.4 kg in total. The levers were the train (−299.8), three diets
  (pescatarian −26.3, vegetarian −40.1, vegan −61.1), public transport (−7.3) and walking or cycling (−9.5).
- **Why search, not greed:** taking the biggest saving first often cuts more than needed: in 2,514 of 3,000
  random cases in a prototype. It does find the fewest changes when a category's options replace each other,
  as diets do, but not always when they can be combined. Trying every combination is exact and takes a fraction of a
  millisecond for the levers the calculator gives today.
- **Limits:** savings inside one category do not add up (economy and non-stop together save less than their
  sum), so a category offers each lever alone or its floor, as the calculator reports them. A lever
  says what *could* work. The train lever does not know the timetable.

### 11.12 A contract for every re-plan

*Contracts.* A re-plan is a promise: "the same trip, but under 420 kg", "…under $2,500", "…with these three
fixes". Today the promise is sent to the agents as text and nobody checks the result. A **contract** writes each
promise as a test on the new plan:

| Promise | Test on the new plan | Possible answers |
|---|---|---|
| Carbon target, total or per category | Run the carbon calculator on the new plan, with the diet the traveller has chosen | met · missed by *x* kg · cannot tell |
| Money budget | Add the money ledger | over · may be over · cannot tell · within · depends on picks |
| A selected fix that the engine reported | Run the engine again and look for any finding about the same stop | honoured · not honoured · removed · cannot tell |
| A selected fix that only the reviewing agent reported | No test | still reported under the same id: not honoured · otherwise cannot tell |
| Any re-plan that sends the old footprint | The new figure should not be higher than the old one | not higher · higher |

- **Traveller sees:** "Re-planned. Carbon: 431 kg, 11 kg over your 420 kg target, by estimates. Budget: within,
  by estimates. 2 of 3 fixes confirmed; the late arrival on day 1 is still there."
- **Limits:** one re-plan can carry several wishes. Halving the budget can raise the footprint, so a rise is
  reported with the other changes named, not as a broken promise. A carbon verdict covers only the parts the
  calculator can measure, and says which are left out.
- **Why it matters:** without it, a re-plan that changes nothing looks the same as one that worked.

### 11.13 The reviewer proposes, the Checker confirms

*Propose and confirm.* The stress-test agent is good at noticing what might go wrong and poor at proving it.
So each of its findings is treated as a **lead** and sent to the check that owns the subject:

| Finding category | Looked into by |
|---|---|
| `timing` | The time engine (step 1) |
| `budget` | The money ledger (step 1b) |
| `carbon` | Not in step 1b: the carbon check runs in `/api/carbon/trip`, outside the audit |
| `visa` | The visa time rule (step 3) |
| `weather`, `pacing`, `logistics` | Nothing yet: they stay exactly as they are today |

Each lead ends in one of three states: **confirmed** (the check found the same problem, and its finding carries
proof), **not found** (the check looked and found nothing) or **not checked** (the check could not look).

In step 1b this is only *recorded*, and measured on the test set: how often was the agent right when the check
found nothing? Nothing changes on screen, and every finding keeps its power to start a revision. The reason is
caution. The engine's travel times are lower bounds, so a real clash can pass it. Whether a "not found" lead
should later lose its power, or be marked for the traveller, is open decision 10.

- **In time** this can remove the case where an agent's memory of "museums close on Mondays" rewrites a
  correct day.
- **Limits:** until step 0b supplies opening hours, the engine cannot look at closing days at all.

### 11.14 The best day, proven, and three plans instead of one

*Exact search for one day; a small set of good trade-offs for the trip.* We assume a single day rarely has more
than ten candidate stops; this must be measured on the saved searches. For that size the best order can be
found **exactly**. The core method is a classic from 1962 [63]; we added opening hours, optional stops and a
rule that prefers finishing early. A prototype matched a try-every-order search on 600 random days, and took
about 16 ms for ten stops and 99 ms for twelve without any shortcuts. Which stops go on which day stays a job for the faster, inexact search of 11.5.

With three ledgers there is no single best trip. A plan is **dominated** when another is at least as good in
enjoyment, money and carbon, and better in one. The plans that no other dominates are called the *Pareto set*.
The traveller is offered at most three plans, none dominated by another of the three, under plain headings:
the fullest, the cheapest, the lowest-carbon. A heading is not a tag; any tag needs the owner's yes.

- **Limits:** "best" means best for the scores and travel times given. It does not apply when a rule says two
  stops must be close in time, or when a cost depends on the order (F17). The three plans come from an
  inexact search, so they are good trade-offs, not proven members of the Pareto set. Three plans cost three
  searches, so this waits for step 4 and a measured time budget.

### 11.15 Prices that remember their history

*Evidence over time.* Fare and price watches already store what a price was on each day it was checked. That
history can say something no single reading can: "this fare is low compared with its own earlier readings".
With enough readings, we can give a range and say how often the next price should fall inside it, for example
nine times in ten. A method made for prices that drift keeps that promise true on average as they move [75].
A budget can also be tested against the case where a few prices rise to the top of their observed ranges [76].

- **Limits:** only watched trips have a history, and one watch has far too few readings for the drift method,
  which needs thousands (F22). No history, no range (11.10). This is a research option.

### 11.16 Checking AI text claim by claim

*Claim-level checking.* Tips, SIM advice and getting-around text are paragraphs, and step 0a gives them no
label because a paragraph cannot be confirmed as a whole. It can be split into single claims ("the airport
train runs every 15 minutes"), each checked against outside sources [77]. A recent method then removes the
least supported claims until, 95 times in 100, nothing false is left [78].

- **Traveller gets:** fewer, firmer tips, each with its source.
- **Limits:** it needs outside sources for each claim and known cases to set the bar, so it belongs to step 6b.

### 11.17 A badge that is watched continuously

*Confidence sequences.* Step 6b promises an error rate for "Verified". A promise checked once a month can be
broken for weeks. A confidence sequence is a running range for the true error rate that stays valid however
often it is looked at [79]. When the range rises above the promised rate, the number is withdrawn until the
bar is set again. Whether a number is shown at all is open decision 5.

### 11.18 Considered and set aside

| Idea | Why |
|---|---|
| Union-Find to test "same region" | Tokyo and Kyoto are both joined to Japan, so they land in one group. Use distance and the place's parent region |
| Whittle index inside one search | Unchecked claims do not change while they wait. Kept for saved trips |
| Monte-Carlo Tree Search first | A day is small. The route solver is simpler |
| Full Markov Logic from the start | Needs learned strengths, so it waits for outcome data |
| A margin of error around AI-written prices | It would be an invented number (11.10) |
| Averaging the two flight footprints | They measure different things. How the two are shown is open decision 9 |
| One combined "trip score" across time, money and carbon | It hides the trade-off the traveller should make. Show the three ledgers, and at most three plans (11.14) |
| A score chosen by the reviewing agent | It varies from run to run. Derive it from the findings (open decision 7) |

## 12. Data structures, for when size demands them

One trip has tens of items and a few stops a day. **Version one uses plain lists and dictionaries.** Add
one of these only when a measurement shows the need.

| Need | Structure | Cost |
|---|---|---|
| Store the graph compactly | Compressed sparse row (CSR) lists | one entry per thing and per relationship |
| Merge duplicates of one place | Union-Find | almost constant per merge, O(α(n)) |
| Find overlapping times | Interval tree | O(log n + k) per question |
| Match names across sources | MinHash with locality-sensitive hashing (LSH) | avoids comparing every pair |
| Find "closed" or "cancelled" in text | Aho-Corasick automaton | one pass, O(n + m + z) |
| Re-check only what changed | Merkle-DAG (linked content fingerprints) | proportional to the change |

After a revision, every changed day is re-solved, and the trip-wide rules are checked again. An *incremental Bellman-Ford* could go
further, but whole days are small enough to redo.

## 13. Time budget

**Expectations, except where a row says "measured" or "prototype".** Each step must record real timings on the
production machine. "V" is
the number of times in a day, "E" the number of rules between them.

| Work | Method | Growth | Expected |
|---|---|---|---|
| Right place | distance | per item | under 1 ms |
| Day fits | forward pass; Bellman-Ford as cross-check in tests | one step per stop | under 1 ms |
| Spare time | backward pass; Floyd-Warshall for general networks | one step per stop; V³ | under 1 ms |
| Trip rules, completeness | Datalog, automaton | moderate; one pass over the slots | a few ms |
| Independent sources | text comparison | pairs of sources | a few ms |
| Money ledger | guarded sums | per line | under 1 ms |
| Carbon ledger | the existing calculator | per line | measured: under 1 ms on the development machine |
| Smallest sufficient levers | try every combination | options per category, multiplied; at most 7,776 | prototype: about 0.2 ms for today's levers, about 6 ms at the cap |
| Best order of one day | exact search over sets of stops | 2ⁿ·n²; stop at 12 stops | prototype, nothing pruned: about 16 ms at 10 stops, 99 ms at 12 |
| Whole time engine, per search | step 1 | per day | under 20 ms (the limit in package 1-5) |
| Ledgers, per search | step 1b | per line | under 5 ms (the limit in step 1b) |
| Small sets of choices | conflict search | can explode; stop at three | capped |
| Route solver | iterated local search | fixed number of rounds | capped |
| Leftovers | z3 | can explode; step limit | capped |
| Combining (step 6b) | belief propagation | rounds × links | capped |
| Outside evidence | web search | per query, rate-limited | seconds, in the background |
| Repeated questions | AI calls | per question | seconds, rarely used |

## 14. A worked example

*Venues and times are invented. The example assumes steps 0a to 3 are built, including 1b.*

Tokyo, day 1. A flight with a live fare lands at 15:50 local time. The agent planned "Harbour Museum" for the afternoon
and a temple for the evening; after the arrival slot, the app shows these as about 16:40 and 18:30. The traveller asked for
neither.

1. **Facts.** The museum closes at 17:00 (its own site) and a visit takes an hour (*estimate*). The temple's
   position comes from an outside source. Getting out of the airport and into town takes about 90 minutes
   (*estimate*: 30 for immigration and bags, 60 for the transfer).
2. **Is it real?** Two independent sources name the museum, so it is **Verified**. The same is true of
   the temple.
3. **Right place?** The temple is in Kyoto, about 360 km away: **wrong city**, high severity.
4. **Does it fit?** The earliest arrival is 15:50 + 90 minutes = 17:20. To finish by 17:00, a one-hour visit
   must start by 16:00. That misses by 80 minutes, so severity is high. The transfer and visit length are
   estimates, so the wording is "**may clash**".
5. **Repair.** The itinerary agent is told both problems. It moves the museum to day 2 and drops the
   temple.
6. **Check again.** Both changed days and the trip-wide rules are tested: the museum is open on day 2, and
   the stops around it still fit. If they did not, this repair would be rejected.
7. **Traveller sees:** "We moved Harbour Museum to day 2. With a transfer of about 90 minutes you would
   probably arrive after it closes at 17:00. We also removed a temple that is in Kyoto, not Tokyo."

Had the traveller asked for the temple, point 5 above would offer choices instead: add a day in Kyoto, or leave
it out.

**The same trip in money and carbon** (step 1b; figures invented, two travellers, six nights, budget $3,000 for
both).

8. **Money.** The fare is live: $1,640 for both travellers (*observed*; a live fare is already the party's
   total). The hotel is $140 a night for six nights in one room, $840 (*agent-written*; one room is an
   *assumption*). Activities come to $310 for both (*agent-written*), and one has no price. Known so far:
   $2,790, and the weakest basis is "agent-written".
9. **Verdict.** One price is missing, so the verdict is "cannot tell": "At least $2,790 of your $3,000, by
   estimates; one activity has no price." Without the unpriced activity it would be "within your budget, by
   estimates". Had the live fare alone been $3,200, the verdict would be "over, by the fare read today",
   because an observed price alone exceeds the budget.
10. **Carbon.** The traveller had set a target of 1,900 kg. The calculator gives 2,050 kg: flights 1,700
    (*a published figure for that flight*), stay 150 (*published factor*), food 180 and local travel 20
    (*estimates*).
11. **Levers.** 150 kg must go. The calculator offers three: a vegetarian week (−70), the metro instead of
    taxis (−15) and a non-stop flight (−210). One change is enough, and only one: "Flying non-stop would bring
    you to about 1,840 kg. Without changing the flight the target cannot be reached: the other two changes
    together save 85 kg."
12. **After the re-plan.** The contract is tested: the new plan has a non-stop flight and comes to 1,840 kg.
    "Carbon target met, by estimates. Budget: at least $2,880 of $3,000, by estimates; one activity still has
    no price. The fare is $90 higher for the two of you."

## 15. Roadmap

| Step | What is built | Needs | Traveller gains |
|---|---|---|---|
| **0a** (built) | **Correct today's labels** (4.2) to match section 5 | nothing | honest badges |
| **0b** | **Sourced facts:** opening hours and venue positions, each with its source | a chosen, licensed source | hours they can trust |
| **1** | **Time engine:** arrival and departure, overlaps, estimated travel, spare time | flight dates (part of this step). Opening hours and sourced positions join when 0b is ready | days that cannot work are caught; anything resting on estimates says "may clash" |
| **1b** (mostly built, see 19.5) | **Money and carbon ledgers:** guarded sums, budget and carbon-target checks, smallest sufficient levers, a contract check after every re-plan, a record of which reviewer findings a check confirmed | No outside data. Only its last two packages need the join built in step 1 (package 1-4) | totals that say what they rest on; a re-plan that reports whether it worked |
| **2** | Full Trip Knowledge Graph with the three ledgers and shape rules, wrong-city check, wider copy detection | 0b | no more "right name, wrong city" |
| **3** | Trip rules (visa time, hotel check-in, event dates, must-includes, budget shares), completeness, small sets of priced choices, exact activity picks, a Preferences budget treated as a hint; z3 only if needed | 1, 1b, 2 | a clear choice when wishes clash |
| **4** | Route solver, proposing days beside the agent's; exact order within a day; money and carbon limits; up to three plans; the best-value package prefers verified items | 1, 1b, 2 | better-paced days, and a real choice between fullest, cheapest and lowest-carbon |
| **5** | Harm-first checking, repeated questions, re-checking saved trips | 2 | the riskiest facts checked first |
| **6a** | **Collect outcomes:** one optional question after a visit, "Was it open and as described?" Can start any time | nothing | their feedback improves the app |
| **6b** | Learned strengths; scores adjusted so that a higher score really is right more often; doubt passed between linked items; a measured error rate for "Verified", watched continuously; claim-by-claim checking of AI text | 2, enough outcomes from 6a, and a randomly chosen sample checked by hand | a published error rate for "Verified"; tips with sources |

Delay ranges, Markov chains for delays, Personalized PageRank, Dempster-Shafer, Monte-Carlo Tree
Search, price ranges from watch history and rules that can be partly true (F9) are research options. They join only if they beat the simpler method on the test set.

**How each step is judged.** Before step 1, build a test set: the six saved search requests in
`backend/tests/fixtures/llm_eval/`, each run once and its full result recorded (package 1-0), plus trips with
errors planted on purpose. For every step
from 1 onward, report:

- planted errors caught: at least 90 %;
- false alarms: at most 5 % of correct days flagged;
- share of items it could check at all;
- added time and memory on the production machine.

The 90 % and 5 % limits are starting targets to confirm with real data. For step 1 there is a third: of the
engine findings a person reads, at most 10 % are wrong. **Small samples prove little.** A limit counts as met
only when we can be 95 % sure of it, by a standard statistical test (the Clopper-Pearson bound). With no errors
at all, that takes 29 cases for a 10 % limit and 59 for a 5 % limit. Count trips, not days, when days of one
trip are related. The test set is therefore a package of its own (1-0 in 19.4).

Step 0a was judged by a table test: every row of 4.2 must produce its section 5 label. Step 0b is judged by
coverage and a hand-checked sample. Step 1b is judged on planted errors of its own. They are: a plan over its
budget; a sum that does not match its parts; a per-person price added to a party total; a missing price; a
re-plan that misses its carbon target; and a re-plan that changes nothing. Once 6a has answers, add the
question that matters most: are fewer travellers meeting a wrong fact?

Public benchmarks such as TravelPlanner [59] and ChinaTravel [60] test whether a plan meets typed and
commonsense constraints, and whether its entries come from the benchmark's own closed database. They do not
test whether a fact is true in the world, so they add to our planted-error set and do not replace it.

**How each step ships.** On web and Android together. Step 0b and steps 1, 1b and 2–6 each have their own switch, and with it off
the output is identical to today's, apart from the extra `arrival_date` on flights. Step 0a corrects a fault, so it has no switch. The existing `ITEM_VERIFICATION_ENABLED` switch covers only the
background item, visa and emergency checks, so it must not be reused.

## 16. Building steps 0a, 0b, 1 and 1b

### 16.1 Step 0a: honest labels (built)

Built on 2026-12-23 on the backend, web and Android. The rule that was built: "Verified" needs two different
outside websites or the authority's own dated record; our own tables and AI agreement never count; a section is
as strong as its weakest key fact. Section 19.3 records what was built and what it taught us.
[Verification Badges](Verification-Badges.md) describes the result.

### 16.2 Step 0b: sourced facts

One record per fact:

```
subject     what it is about (a place identifier, never only a name)
kind        opening_hours | position | visit_length | closure
value       typed; opening hours are dated periods that may cross midnight
source      official | provider | reference | web | estimate | agent
url, read_on, expires_on
```

**Decide first:** which source provides hours and positions. Wikidata and OpenStreetMap are candidates;
check licence, coverage, storage rules and rate limits. **Unknown is a valid value** and is never filled
with a guess. Itinerary slots hold free text, so matching a slot to a place needs its own rule: the matching rule
in F12, or no match. Fetch in the background and store until expiry, so searches never wait.
Set a coverage target once the source is known.

### 16.3 Step 1: the time engine

A new pure module, `services/consistency.py`:

```
check(itinerary, flight, request, facts, places) -> { findings, unchecked, slack }
finding    id, severity, category, day_number, title, detail, suggestion, certainty, facts_used
certainty  "clashes" | "may_clash"
           also: code and params, so that clients can translate the message (19.2)
unchecked  which stops could not be checked, and why
slack      spare minutes per stop
```

The finding fields are those the stress test already uses, plus `certainty` and `facts_used`.

- **Where it joins:** around the stress-test step of `orchestrator._optimize_plan`, and in the
  `/stress-test` route behind the Re-check button, so both give the same answer.
- **Outside the agent's timeout.** Today a slow or failed stress-test call returns only an error, and
  anything computed inside it is lost. Run the engine first, separately. If the agent then fails, return the
  engine's findings as a normal verdict. If the agent fails during a re-check, keep the earlier plan, as
  today. If the engine fails, everything works as today.
- **Merging:** engine findings keep stable ids, and the engine decides whether its own are fixed. Work
  that out separately and join it to the result of `resolved_highs`. Do not write into the agent's `resolved`
  list: when the agent sent none, creating one switches off today's fallback. Ids must be short slugs (at
  most 60 characters), because `normalize_findings` rewrites others. If both report one problem, keep the engine's. Then recompute
  `score` and `overall`, so a "green" result can never sit beside a serious finding.
- **Severity.** *Shortfall* is how much later a stop would start than the latest start that works. Severity
  and certainty are defined once, in the table "Trust and severity" of package 1-3 (19.4).

The part of the day (morning, afternoon, evening) is the plan's own claim, not an assumption. Only exact clock
times are assumed.

- **Arrival and departure days.** The itinerary agent is not told the flight times today and must fill three
  slots on every day. The engine would therefore raise an alarm on many ordinary trips. So this step also
  gives the agent the flight times and allows fewer slots on those days, and the engine skips slots that
  *are* the arrival, transfer, check-in, check-out, departure or free time. A new optional slot field, `kind`, says which they are. If a slot's kind is unknown, flight
  limits are not applied to it, so older plans stay quiet. The first
  draft never waits for flights, so the search is not slower; a revision always has them.
- **One set of assumptions.** `services/routing.py` (server), `utils/schedule.js` (web) and the Android
  scheduler already estimate times. Agree one shared set of start times, speeds and buffers, and test the new
  server module, the web and Android against the same examples (package 1-2), or the warning will contradict
  the times on screen. `routing.py` stays as it is and only feeds the agent's prompt.

**Time rules:**

- Use local date and time at each place. For flights, keep the local arrival *date* as well as the
  time; live results drop it today.
  For differences across places, use named time zones, not fixed offsets.
- Opening periods may cross midnight. Respect last entry when known.
- A public holiday is a reason to check, not proof of closure.
- Add time for immigration and bags to the transfer, shown as an estimate.
- Until the traveller picks a flight, use the first result, as the stress test does, and say so. Flights
  written by the AI count as `agent` facts: "may clash" and medium at most.
- Travel time may use the agent's positions until 0b is ready: "may clash" and medium at most.
- If a flight time, opening hours or a needed time zone is missing, that rule is skipped and noted in `unchecked`.
  A missing position is also noted; 20 minutes of travel is assumed, at medium severity at most.

**Tests to write:** an ordinary mid-afternoon arrival that must stay quiet, overnight and "+1" arrivals, crossing the date line, clock changes, missing
coordinates, the fallback itinerary, several cities, late-night slots, a must-include place, each failure
case, switch off, and the shared scheduling examples.

### 16.4 Step 1b: the money and carbon ledgers

Four decisions shape this step.

- **Carbon is checked where carbon is computed.** `POST /api/carbon/trip` already receives the traveller's diet,
  and both apps already call it after every re-plan. (The endpoint also accepts `cabin`, `rooms` and
  `target_kg`, which no client sends today, so cabin is economy and rooms are one per two travellers.) So the
  target check is an additive part of that answer (`target_check`), not a second calculator. Web and Android
  then show the same verdict without any shared client code.
- **Money gets a calculator shaped like the carbon one.** A new pure module, `services/trip_cost.py`, takes the
  same input as `carbon.compute` (the search fields plus either My Plan's selections or a results summary) and
  returns lines with a unit and a basis, a list of missing prices, and its assumptions. The Budget planner
  keeps running in the browser, as today. The two client cost helpers are later tested against the same
  example file, so the drawer and the Checker never show different totals.
- **Nothing a traveller relies on changes without the owner's word.** Findings keep their severity and their
  power to start a revision, as today. Step 1b adds a record beside them (11.13). Whether a "not found" lead
  loses its power (open decision 10), and whether budget and carbon findings should go to the traveller
  instead of starting a revision (open decision 11), are decided later, with the measurements of this step.
- **No new badge.** What this step shows are sentences beside a total or under the Carbon planner's sliders.
  It adds no chip or tag to any card, header or finding.

Owner decisions are needed before money verdicts appear on screen: what the budget covers (open decision 6)
and how many rooms (open decision 3). Until then the ledger is built and tested, and its verdicts are not
shown.

## 17. Open decisions

1. Which source provides opening hours and positions? *Blocks step 0b.*
2. ~~For AI-written SIM, tips and getting-around text: "Not confirmed" or no chip at all?~~ **Settled on
   2026-12-23: no chip, and no new badge of any kind.**
3. **Settled on 2026-12-24 (the owner delegated the decision):** one room per two travellers everywhere, shown
   as an assumption; asking the traveller for the rooms remains open. ~~Should the traveller be asked for the number of rooms? And which default applies until then?~~ Three rules
   exist today: one room per two travellers (carbon), one per four guests (price watches), one per two adults
   and seniors (Compare). They must become one. *Suggested: ask; until then one per two, shown as an
   assumption.*
4. Should chat plans get the time engine after step 1?
5. Should a measured error rate for "Verified" be shown at all in step 6b, and where? Any change to a chip
   needs the owner's yes; the default is a sentence in the details, not on the chip. If yes, which rate is
   promised?
6. **Settled on 2026-12-24 (delegated): the whole party**, with a per-person figure shown beside it. ~~What does the budget cover: the whole party or one person?~~ The request field, the flight, hotel and
   stress-test prompts and Compare say the whole party. The Budget planner and the chat itinerary prompt
   say per person. *Suggested: the whole party, with a per-person figure shown beside it.* Money verdicts are
   not shown until this is settled.
7. **Settled on 2026-12-24 (delegated): yes, always derived.** ~~Should the Trip Health score always be derived from the findings, instead of chosen by the agent?~~
   *Suggested: yes. The same findings then always give the same score, and a revision is kept or dropped for
   reasons that can be repeated.*
8. Should the Budget planner's shares travel with a re-plan, as the carbon targets do? Today only the total
   does.
9. Which flight footprint is shown when both exist: the published figure for that flight, or the distance
   factor? They count different things (F19). Today the published figure wins and the other is not shown.
10. When a rule-based check looks and does not find what the reviewing agent reported, should that finding
    lose its power to start a revision, and should the traveller be told? *Until decided: no change. Step 1b
    records the cases and measures how often the agent was right.*
11. Should a budget or carbon finding still start a revision by itself, as today, or go to the traveller as a
    choice with priced levers? *Until decided: as today.*
12. Three screens present AI-written figures in a way that can be read as measured: the pricing advisor's
    price chart, the "rough cost range" of Surprise me, and "fits your budget" on AI-written prices. Should a
    small package of plain sentences correct them, as step 0a did for badges, on web and Android? No badge
    would be added.

## 18. Formal methods in detail

This section gives the exact form of every method named above. Sections 1–17 say *why* and *when*; if
the two ever differ, section 16 decides what is built.

**How to read an entry.** *Model*: what is written down. *Method*: how it is solved. *Guarantee*: what is
certain, and what it costs. *Here*: its use in Voyager. *Limits*: when not to trust it. Numbers in square
brackets point to section 21. Every threshold in this section is our own starting value, to be tuned on the
test set, unless a reference is given.

| | Method | Question it answers | Step |
|---|---|---|---|
| F1 | Three-valued verdicts and certificates | Can someone else check this answer? | 1 |
| F2 | Simple Temporal Network | Does the day fit? | 1; 4 (preferences) |
| F3 | Uncertain and either-or times | Does it survive delays? | 1 (either-or); later (delays) |
| F4 | Datalog with provenance | Do the trip's rules hold, and why? | 3 |
| F5 | Finite-trace temporal logic and runtime monitors | Is the trip complete and in order? | 3 |
| F6 | SAT, SMT and optimisation | Do mixed rules have any answer? | 3, if needed |
| F7 | Minimal conflicts and minimal corrections | What is the smallest story to tell? | 3 |
| F8 | Counterexample-guided repair | How do we fix it without repeating the error? | 1, 1b |
| F9 | First-order logic and Markov Logic | How do laws and hints combine? | 6b |
| F10 | Probabilistic graphical models and belief propagation | How does doubt spread? | 6b |
| F11 | Dempster-Shafer theory | How do "unknown" and "conflict" stay apart? | optional |
| F12 | Matching an item to a real place | Is this the right place? | 0b, 2 |
| F13 | Copy detection | Are these sources independent? | 0a, 2 |
| F14 | Semantic entropy | Is the model guessing? | 5 |
| F15 | Calibration and conformal risk control | Can "Verified" promise an error rate? | 6b |
| F16 | Decision processes and priority rules | What do we check next? | 5 |
| F17 | Orienteering with time windows | Which stops, in which order? | 4 |
| F18 | Checking the Checker | Can we trust our own code? | 1 onward |
| F19 | Guarded quantities | Does the sum say what it rests on? | 1b |
| F20 | Budgeted choice | Which picks, or which changes, fit a limit? | 1b (levers), 3 (picks), 4 (trade-offs) |
| F21 | Re-plan contracts | Did the new plan do what was asked? | 1b |
| F22 | Price evidence over time | Is this price low, and will the budget hold? | research |
| F23 | Claim-level checking of AI text | Which sentences can be kept? | 6b |

### F1. Three-valued verdicts and certificates

**Model.** Every check returns one of three values, never a bare true or false:

```
holds      the rule was tested on enough facts and is satisfied
violated   the rule was tested and is broken; a certificate says how
unknown    a needed fact is missing, or a step limit was reached
```

`unknown and holds = unknown`; `unknown and violated = violated`.

**Method.** A *certificate* is a small piece of evidence that is easier to check than to find: for a broken
day, the chain of rules and the minutes; for a wrong city, two positions and a distance. A separate,
simpler function re-checks each certificate before it is shown. This is the idea of a **certifying
algorithm** [1], related to **proof-carrying code** [2].

**Guarantee.** A finding whose certificate passes is correct *for the facts given*, even if the search that
found it has a bug. A missing finding has no such protection: "nothing found" is not a proof.

**Here.** `facts_used` in every finding. **Limits.** It proves nothing about whether the facts are true.

### F2. Simple Temporal Network

**Model** [3]. Time points `t0, t1, …`, with `t0` = midnight at the start of the day. Every rule limits one
difference:

```
t_v − t_u ≤ w          drawn as an arrow u → v with weight w
"B at least 30 after A"   t_B − t_A ≥ 30   ⇒   arrow B → A, weight −30
"A before 17:00"          t_A − t0 ≤ 1020  ⇒   arrow t0 → A, weight 1020
```

**Method 1: Bellman-Ford** (the general test).

```
d[v] = 0 for every v;  via[v] = none
repeat (number of points) times:
    for each arrow (u, v, w):
        if d[u] + w < d[v]:  d[v] = d[u] + w;  via[v] = this arrow;  last = v
    if nothing changed in this round:  return "fits"
step back along via[] from `last`, (number of points) times, to land on the loop
follow via[] until a point repeats;  return that loop of rules
```

**Guarantee.** All rules can hold together **exactly when no loop has a negative total**. The loop is the
explanation, and minus its total is the number of minutes that the rules on it miss by. It is *one* clash, not
necessarily the worst. Cost O(V·E).

**Method 2: forward pass** (enough for step 1). With one fixed order, where the only upper limits are
clock-time deadlines, the earliest time for every stop comes from one walk through the day:

```
earliest_start[i] = max( window_open[i], earliest_end[i−1] + travel[i] )
earliest_end[i]   = earliest_start[i] + visit[i]
shortfall         = earliest time − its deadline      (> 0 means a clash)
```

**Guarantee.** For this shape it gives the same verdict as Bellman-Ford, finds the worst shortfall of every
deadline, and costs O(n). *Checked with a prototype on 2026-12-23 (not kept): no disagreement on 20,000 random days, and Bellman-Ford
itself matched exhaustive search on 4,000 small networks.* Bellman-Ford becomes necessary when a rule
limits the gap *between* two stops from above, such as "no more than two hours between lunch and the tour".

**Slack.** Walk backwards for the latest times: `latest_end[i] = min(end_deadline[i], latest_start[i+1] −
travel[i+1])`, `latest_start[i] = min(start_deadline[i], latest_end[i] − visit[i])`. Slack is latest minus
earliest. In a general network, **Floyd-Warshall** gives the same from all shortest paths, O(V³): the latest
time of `i` is `dist(t0, i)` and the earliest is `−dist(i, t0)`.

**Worked numbers.** Landing 950 (15:50), transfer 90, visit 60, closing 1020 (17:00). The loop totals
`1020 − 60 − (950 + 90) = −80`: 80 minutes short, as in section 14.

**Incremental version.** After one rule changes, only affected times need updating [4]. Not needed for
days this small.

**Preferences on times** [67]. A rule can carry a preference curve as well as a limit: "lunch any time from
12:00 to 14:30, best at 13:00". Finding the timetable whose *least satisfied* preference is as high as possible
stays efficient when every curve is *semi-convex*: it never dips and rises again, though flat stretches are
fine. With other aims, such as the highest total, the problem is hard in general. The least-satisfied aim
ignores every preference but the worst, so ties need a second rule. This is the right home for pace and meal
times, which are hints, not laws. It belongs to step 4.

**Limits.** One order and one window per stop. Unknown facts must be left out and reported, not guessed.

### F3. Uncertain and either-or times

**Uncertain times.** A *Simple Temporal Network with Uncertainty* [5, 6] splits links in two: those we choose
(when to leave) and those nature chooses inside a known range (the transfer takes 60–120 minutes). Three
strengths of "it works":

| Property | Meaning |
|---|---|
| Strongly controllable | One fixed timetable works whatever happens |
| Dynamically controllable | You can always succeed by reacting to what has happened so far |
| Weakly controllable | For every set of delays some timetable works, but you may need to know the delays in advance |

Dynamic is the useful one for travellers. It can be tested in O(n³) [7].

**Either-or times.** "Open 10–13 or 15–18", or "A before B or B before A", is a *disjunctive* problem and
hard in general. With at most a few windows per stop, try each combination and keep the one with the
smallest worst shortfall. Cap it at 64 combinations; beyond that, return `unknown`.

**Allen's interval relations** [8] (before, meets, overlaps, during, …) name the thirteen ways two periods can
relate. They are a good vocabulary for messages, but carry no minutes, so they are not the engine.

**Limits.** Real delay ranges are needed. Without them, use slack.

### F4. Datalog with provenance

**Model** [9]. Facts and if-then rules, with no arithmetic inside the recursion:

```
outside_trip(E)      :- event(E), on(E, D), trip(S, T), before(D, S).
outside_trip(E)      :- event(E), on(E, D), trip(S, T), before(T, D).
too_young(P, A)      :- booked(P, A), min_age(A, M), age(P, Y), less(Y, M).
in_region(X, R)      :- located_in(X, R).
in_region(X, R)      :- located_in(X, Q), in_region(Q, R).
```

`before` and `less` are worked out first and supplied as facts.

**Method: semi-naive evaluation.** Apply the rules, but each round only join with facts that were *new* last
round; stop when nothing new appears.

**Guarantee.** It always finishes with one unique smallest answer, in time polynomial in the number of
facts. "Not" is allowed only when the rules can be put in layers, so nothing depends on its own absence.

**Provenance** [10]. Give each fact a tag. Tags combine with `⊗` along one derivation and `⊕` across
alternatives. Choosing the operators chooses the question:

| Question | ⊗ | ⊕ |
|---|---|---|
| Which facts were used? | union of the sets | keep each set as an alternative |
| How strong is the conclusion? | weakest (min) | strongest (max) |

Trust order for the second row, weakest first: `agent < estimate < reference < web < provider < official`.
**Never** add tags up as if they were probabilities.

**Alternatives.** *Answer set programming* [11] adds choices and preferences. It is stronger and harder to
explain, and nothing here needs it yet.

**Here.** About ten rules in plain Python functions; a Datalog library is not needed for that many.

### F5. Finite-trace temporal logic and runtime monitors

**Model** [12, 13]. The trip is a finite list of moments, each with some true statements. Formulas say what
must hold along it: `G a` (always), `F a` (eventually), `X a` (there is a next moment, and `a` holds then),
`a U b` (`a` holds until `b`, and `b` does happen).

| Rule | Formula |
|---|---|
| No overlapping stops | `G ¬overlap` |
| Every must-include place appears | `F visited(p)` for each `p` |
| Never use the room before check-in | `¬room U checkin`, or `G ¬room` if there is no check-in |
| Leaving a city means travelling | `G (city_changes → travel)`, where `city_changes` and `travel` describe the same slot |

**Method.** Turn each formula into a small automaton, a machine that reads one moment at a time. For our few
patterns, write the machines by hand:

```
never(a):       state ok;  on a → failed for good
eventually(a):  state waiting;  on a → done for good;  at the end, waiting = failed
not_before(a, b): state waiting;  on b → done for good;  else on a → failed for good;
                  at the end, waiting = holds
```

**Guarantee.** One pass, constant memory per rule. For *any* formula the automaton exists, but it can be
doubly exponential in the formula's length, another reason to keep to small patterns.

**Runtime verification** [14, 15] uses the same machines while the trip is happening. Partway through, the
verdict has three values: true for good, false for good, or not decided yet. This suits a trip on the road.

**Classical model checking** [16, 17] proves such formulas for *every* behaviour of a system. We check one
plan, which is far cheaper. F18 uses the stronger form on our own repair loop.

### F6. SAT, SMT and optimisation

**Model.** Yes/no choices joined with arithmetic: "if the pass is bought, museum tickets cost 0; the total
is at most the budget". *Satisfiability modulo theories* asks whether any choice makes everything true.

**Method.** A SAT solver proposes yes/no choices; a theory solver, such as F2 for times, accepts them or
returns the reason they fail; the reason becomes a new rule and the search continues [18]. The rules of F2 are
one such theory, *difference logic* [4].

**Here.** z3 [19], used from Python, only if a rule cannot be written in F2, F4 or F5. Rules for its use:

- give every rule a name and ask for the *unsatisfiable core*: a set of named rules that cannot hold together
  (it may not be minimal, so apply F7);
- use whole cents and whole minutes, never decimals;
- limit it by its own step counter (`rlimit`), not by the clock, so the same input gives the same answer;
- treat `unknown` as `unknown`.

**Optimisation** [20] adds "break the cheapest wishes": hard rules must hold, each wish has a cost, minimise
the total cost broken (*MaxSMT*).

**Guarantee.** For yes/no choices with whole-number linear arithmetic, an answer is always reached in
principle, with exponential worst case.

### F7. Minimal conflicts and minimal corrections

**Model** [21, 22]. For a set of rules that cannot all hold:

- a **minimal conflict** cannot hold together, but removing any one rule makes the rest possible;
- a **minimal correction** is a set of rules whose removal makes the rest possible, with none removed
  needlessly.

Every correction must hit every conflict. This is *hitting-set duality*, and it gives a way to find both.

**Method: shrink by deletion**, for up to about 20 rules:

```
core = all rules
for each rule r, in a fixed order, least important first:
    if (core without r) still cannot hold:  core = core without r
return core
```

This takes one test per rule. **QuickXplain** [23] uses divide and conquer and needs fewer tests when the
conflict is small compared with the list. It also returns the *preferred* conflict for a given order.

**Corrections.** Try removing one wish, then two, then three. Keep the sets that work and contain no smaller
working set. Stop at three choices. Laws are never offered for removal.

**Guarantee.** Minimal means nothing is unnecessary. It does **not** mean smallest or cheapest.

### F8. Counterexample-guided repair

**Model** [24, 25]. Two parts take turns. The *proposer* suggests a plan; the *verifier* accepts it or
returns a counterexample.

```
rules = {};  plan = agents' draft
repeat at most twice:
    findings = verify(plan)
    if no high finding:  stop
    rules = rules ∪ findings
    candidate = proposer(plan, rules)
    keep the candidate only if verify(candidate) is no worse
```

**Guarantee.** In the classical setting, a finite set of candidates and a proposer that obeys every rule, the
loop ends with a correct answer or a proof that none exists. **We have neither.** An AI proposer may ignore a
rule. So our guarantees are different: the loop ends after two rounds, and by our acceptance test the plan
is never worse than the draft.

**Here.** `itinerary_optimization.optimize`; the engine is a second verifier beside the stress-test agent.

**Propose and confirm.** In the terms of LLM-Modulo frameworks [58], the stress-test agent is at most a soft
critic and the engine is a hard critic. Treating the soft critic's findings as leads for the hard one is our
own rule. For each finding in a category that a rule-based check owns:

| Engine result for that day or ledger | Recorded on the agent's finding |
|---|---|
| The engine reports a problem on the same day, or in the same ledger | `confirmed`: the engine's finding carries the proof. For timing, an agent's duplicate of no higher severity is dropped (package 1-4); otherwise both are kept |
| The engine checked and found nothing | `not_found` |
| The engine could not check (see `unchecked`), or did not run | `not_checked` |

In step 1b the record changes nothing else: every finding keeps its severity. "Not found" is not "refuted":
the engine's travel times are lower bounds, so a real clash can pass it. What should follow from `not_found`
is open decision 10.

### F9. First-order logic and Markov Logic

**Model** [26]. First-order rules, each with a strength `w`. Fill in the variables with the trip's own things
(*grounding*) to get yes/no statements. The chance of a complete picture `x` is

```
P(x) = (1/Z) · exp( Σ w_i · n_i(x) )       n_i(x) = how many filled-in copies of rule i are true in x
```

As a strength grows without limit, pictures that break the rule get chance 0, provided some picture satisfies
all the laws. That is the exact sense of "a hard rule is a soft rule with infinite strength".

A strength is a log-odds. Alone, a rule "this is real" with strength 0.4 gives 60 %, 2.0 gives 88 % and 8.0
gives 99.97 %. In a network, rules interact, so a strength cannot be read as that item's probability.

**Method.**

| Task | Meaning | Tool |
|---|---|---|
| Most likely picture | Break the least total strength | weighted MaxSAT |
| Marginal | Chance of one statement | exact if small; else MC-SAT sampling [27], which copes with laws |
| Learn strengths | Fit to known outcomes | maximise likelihood, holding back data |

**Guarantee.** Exact marginals are #P-hard: no efficient exact method is expected in general. Sampling is
approximate, so fix the seed and the number of samples.

**Soft logic with degrees** [68]. Basic Markov Logic knows only true and false. *Probabilistic Soft Logic* lets
a statement be partly true, a value from 0 to 1, and measures how far a rule is from being satisfied. "Over
budget by $40" and "over by $900" then differ, as they should. Its great advantage is that finding the most
likely picture becomes a convex problem over those degrees, solved to optimality by standard methods, where
Markov Logic's is hard. The degrees are not probabilities, and a dollar amount must first be scaled to 0–1 by a
rule that has to be chosen and stated. It is the natural form for the wishes about numbers in 6.1, and a
research option for step 6b.

**Here.** One trip, few items: filled-in statements stay in the hundreds. Up to 20 connected unknowns can be
summed exactly. **Limits.** Learned strengths need outcomes (step 6a). Independent evidence must be
independent: apply F13 first.

### F10. Probabilistic graphical models and belief propagation

**Model** [28, 29]. Statements are circles, rules are boxes joined to the statements they mention: a *factor
graph*. A **Markov random field** shows only which statements are directly linked, not the separate rules: each
statement depends directly only on its neighbours.

**Method: sum-product.** Repeat, in a fixed order:

```
statement x → box f :   product of messages into x from its other boxes
box f → statement x :   sum, over the other statements of f, of f × their messages
belief(x)           :   product of all messages into x, scaled to total 1
```

**Guarantee.** Exact when the graph has no loops. With loops it may give a good estimate, a poor one, or
never settle. Rules: at most 50 rounds, half-way damping, stop when no message moves by more than 0.001; if it
does not settle, publish no number.

**Here.** Beliefs about "does it fit?" only. "Is it real?" is never raised by a neighbour (section 5).

**Markov chains** model step-by-step chance, `P(next | now)`. With real delay data, one could estimate how
likely a late arrival is. A chain is not an uncertainty network: F3 uses ranges and needs no probabilities.

### F11. Dempster-Shafer theory

**Model** [30]. Evidence puts weight on *sets* of answers. Weight on the whole set means "don't know".

```
belief(A)       = weight on sets inside A          what the evidence proves
plausibility(A) = weight on sets that touch A      what the evidence allows
```

**Method.** To combine two sources, multiply weights pairwise. Pairs that contradict add up to the conflict
`K`. The rules differ only in what they do with `K`:

| Rule | Conflict goes to | Order matters? |
|---|---|---|
| Dempster | nowhere: the rest is scaled up by 1/(1−K) | no |
| Yager [31] | "don't know" | yes |
| Dubois-Prade [32] | "one of these two" | yes |

**Example.** Source 1: real 0.8, don't know 0.2. Source 2: not real 0.6, don't know 0.4. `K = 0.48`.
Dempster: real 0.62, not real 0.23, don't know 0.15. Yager: real 0.32, not real 0.12, don't know 0.56. With
only two possible answers, Dubois-Prade equals Yager. Dempster hides a large conflict; Yager shows it.

**Limits.** Dempster's rule assumes independent sources. Beliefs are not probabilities, so never mix them
into F9 or F10. Section 5 still decides the label: any conflict between outside sources
shows **Sources disagree**. If `K` is above 0.3, also publish no number.

### F12. Matching an item to a real place

**Method.** Cheap tests first:

```
1. simplify both names (case, accents, "the", "museum of")   existing name_match and fold_place
2. candidates: every sourced venue in the same country, at any distance
3. keep those whose distinctive words match and whose kinds are compatible;
   if the item has a sourced position, also require distance ≤ 2 km (never use the agent's own position)
4. one left → match;  several → the only one within 100 km of the day's city, if exactly one;  else unknown
```

Do not require the venue to be near the day's city in step 2: that would hide exactly the wrong-city mistakes we
want to find. Distance to the city is judged afterwards.

Distance is the great-circle (haversine) formula already in `services/routing.py`, good to about 0.5 %.

**For larger tables.** *MinHash* [33] gives each name a short signature; two signatures agree in one position
with probability equal to the overlap of the two sets of word pieces. *Locality-sensitive hashing* compares
only names whose signatures share a band: with `b` bands of `r` rows, a pair with overlap `s` is compared with
probability `1 − (1 − s^r)^b`. *Union-Find* [34] then merges confirmed duplicates, at almost constant cost.
Merging is transitive, so a single wrong match can join two places: merge only on confirmed matches.

**Relevance.** *Personalized PageRank* [35] ranks things by a random walk that keeps returning to the trip:
`p = α·e + (1 − α)·Mᵀp`, repeated until it settles, with `α` about 0.15 and `M` holding the chances of moving
along each link. A thing with no outgoing links sends all its weight back to `e`. It measures connection, not truth.

### F13. Copy detection

**Model** [36]. Two sources that share the *same false* value are far more likely to be copying than two that
share the same true value, because there are many ways to be wrong and one to be right. The full method
estimates truth and copying together, over many shared items.

**Method for a few sources.**

```
site_of(host) = the registered domain                 19.3
same witness if   same site
              or  same owner, from a small hand-kept list
              or  overlap of 5-word pieces of the two texts ≥ 0.6
witnesses = number of groups after merging
```

The 0.6 is a starting point to be tuned on hand-labelled pairs.

**Limits.** Paraphrased copies are missed. When unsure, count fewer witnesses.

### F14. Semantic entropy

**Model** [37]. Ask the same question `n` times, group answers with the same *meaning*, and measure the spread:

```
entropy = − Σ (group size / n) · ln(group size / n)
```

**Example.** Five answers in groups of 3, 1 and 1 give 0.95. Five identical answers give 0. The most that five
can give is ln 5 = 1.61.

**Method.** For typed facts (a time, a date, a price) "same meaning" is equality after parsing, with no extra
AI call. For free text, two answers match when each implies the other.

**Here.** `n = 5`, only for high-harm facts with no source. High spread triggers an outside check. Low spread
changes nothing: a model can be wrong the same way every time.

### F15. Calibration and conformal risk control

**Isotonic regression** [38] turns scores into probabilities, assuming only that a higher score should not
mean a lower chance. *Pool adjacent violators*: sort by score, start with each item's outcome (1 right, 0
wrong), and whenever a group's average is below the group before it, merge the two. It overfits small samples;
use it only with roughly a thousand outcomes or more.

**Conformal risk control** [39]. Fix the scoring on separate data. For each known case `i` and bar `λ`, set
`loss_i(λ) = 1` if the item was badged (score above `λ`) and wrong, else 0. Raising the bar never increases
the loss. Choose

```
λ* = the lowest bar with   ( Σ loss_i(λ) + 1 ) / (n + 1)  ≤  α
```

**Guarantee.** For a new case exchangeable with the known ones, the expected loss is at most `α`. With zero
errors and `α = 0.05`, `1/(n+1) ≤ 0.05` needs `n ≥ 19`. If no bar qualifies, give no badge.

**Trips, not items.** Items of one trip are related. Make the trip the unit: its loss is the share of its items
that were badged and wrong, which still lies between 0 and 1 and still never rises with the bar.

**Limits.** Section 11.4 lists them. The promise breaks if travellers, sources or models change, so redo it
after any model change and at least monthly.

**Watching the promise** [79]. A *confidence sequence* is a running range for the true error rate that stays
valid at every moment, however often it is inspected; an ordinary confidence interval is valid for one look
only. Rule: withdraw the published number when the lower end of the range passes the promised rate. A simple,
conservative substitute until a library is chosen: inspect only at checkpoints fixed in advance (for example,
twelve a year), and divide the allowed chance of a false alarm equally among them. Both methods need a
randomly chosen, hand-checked sample, and both follow the average since the bar was set, so a recent change
shows slowly.

### F16. Decision processes and priority rules

**Model** [40]. A *Markov Decision Process* has states, actions, chances of moving between states, and
rewards. When the truth is hidden, as here, the state is a *belief* and the process is *partially observable*
[41]. Solving either exactly is too costly, so use priority rules.

**Within one search: adaptive greedy** [42].

```
value(check) = harm if wrong × chance the check changes the label
repeat until the budget is used:  run the check with the highest value ÷ seconds;  update
```

*Guarantee.* If checks never reduce value and each is worth less as others finish (*adaptive submodularity*),
then with a limit on the *number* of equal-cost checks, the expected value is at least `1 − 1/e ≈ 63 %` of the
best possible policy. Two checks useful only together break this condition.

**Saved trips over weeks: Whittle index** [43]. Each fact drifts whether or not it is checked. Its index is the
smallest payment for *not* checking that makes both choices equal. Check the facts with the highest index. The
index must exist (*indexability*), and the rule is near-best only under further conditions and at scale. For a
start use `harm × (1 − e^(−rate × days since read))`, an approximation, not the Whittle index. Until outcomes
exist, `harm` is a class, not a number (visa, emergency and medical first; then flights; then the rest), and
`rate` is one divided by the fact's expiry in days (19.6).

**Monte-Carlo Tree Search** [44] grows a tree of edits, choosing the branch with the highest
`average + c·√(ln N / n)`: `N` visits to the parent, `n` to the branch. It approaches the best choice with
unlimited samples. Held in reserve for repairs that F17 cannot handle.

### F17. Orienteering with time windows

**Model** [45]. Each place has a score, a visit length and a window. Each day is a route from and to the
hotel, with a time limit. Visit each place at most once. Maximise the total score. Exact solving is NP-hard.

**Method: iterated local search** [46]. For each stop keep `wait` (time before opening) and `max_shift` (how far
it can slip):

```
max_shift[i] = min( latest_start[i] − start[i],  wait[i+1] + max_shift[i+1] )

to insert j between i and k:
    shift = travel(i,j) + wait[j] + visit[j] + travel(j,k) − travel(i,k)
    allowed if  j starts within its window  and  shift ≤ wait[k] + max_shift[k]
    prefer the largest  score[j]² ÷ shift           (a shift of 0 or less is free: insert first)

repeat a fixed number of rounds:
    insert until nothing fits;  remember the best plan
    remove a few consecutive stops from each day;  close the gaps
```

`max_shift` makes each insertion test O(1). It is the slack of F2, computed backwards.

**Here.** Score = the agent's relevance × the traveller's taste, plus fixed blocks for meals and rest.
Must-include places are placed first and never removed. Fixed seed, 200 rounds.

**Guarantee.** Every plan it returns respects windows and travel times *as given*. No promise of being best.

**Exact order for one day** [63]. For up to 12 candidate stops, search over *sets* of stops:

```
best[(S, j)] = the earliest time stop j can be finished, having visited exactly the set S, ending at j
start:   best[({j}, j)]      = max(day_start + travel(hotel, j), open[j]) + visit[j]        if ≤ close[j]
extend:  best[(S ∪ {k}, k)]  = min over j in S of  max(best[(S, j)] + travel(j, k), open[k]) + visit[k]
                                                                                           if ≤ close[k]
answer:  the reachable S with the highest total score whose return to the hotel is in time
```

The answer line in full: some `j` in `S` has `best[(S, j)] + travel(j, hotel) ≤ day_end`.

*Guarantee.* It finds the best set and order when (a) travel times, visit times and scores do not depend on
the hour; (b) waiting is unlimited, so no rule limits a gap from above; (c) no limit depends on the order of the
stops; and (d) each stop has one window, or the earliest window that still works is used in place of `open`
and `close`. Then finishing a stop earlier is never a disadvantage, and keeping only the earliest finish loses
nothing. If a rule such as "no more than two hours between lunch and the tour" is present, or a money or
carbon limit depends on the legs travelled, the day goes to the iterated local search. Cost O(2ⁿ·n²).
*Prototype: the same score as trying every order on 600 random days of up to six stops; about 16 ms for ten
stops and 99 ms for twelve with nothing pruned (`backend/scripts/verification_prototypes.py`).* Above 12 stops,
use the iterated local search. The search over sets is Held and Karp's [63]; the windows, the optional stops
and the "earliest finish" value are our adaptation.

**More than one limit** [62]. Money and carbon join as extra limits on each route or on the whole trip. The
insertion test gains two lines, which count the legs as the time test does:

```
spent   + price[j] + fare(i,j) + fare(j,k) − fare(i,k)  ≤  money limit
emitted + kg[j]    + kg(i,j)   + kg(j,k)   − kg(i,k)    ≤  carbon limit
```

Where a leg has no figure, its term is unknown and the insertion is marked "cannot tell"; it is not treated as
free. The figures are guarded quantities (F19): an insertion that fits only "by estimates" is allowed and is
marked. In [62] the extra limits belong to the stops; adding the legs is ours.

**Three plans, not one** [71]. To offer trade-offs, solve three times: for the highest score, for the lowest
cost with the score held above a floor, and for the lowest footprint with the same floor. Remove any plan that
another dominates (F20); of plans equal on all three counts keep one. What remains is a set of plans none of
which beats another. Because the searches are inexact, they are good trade-offs, not proven members of the
Pareto set.

### F18. Checking the Checker

A checker with a bug is worse than none, because people trust it.

| Method | What we do |
|---|---|
| **Two implementations** | Forward pass and Bellman-Ford must agree on thousands of random days |
| **Property-based testing** [47] | Generate random days and test laws, not examples. No new library: `random.Random(seed)` is enough |
| **Metamorphic testing** [48] | Change the input in a way with a known effect: landing later never reduces a shortfall; moving the day by a week changes nothing; adding an unknown fact never creates a clash |
| **Exhaustive exploration** | The repair loop has few states (round, high findings, each part working or failed). Visit them all and check: it ends within two rounds, never keeps a worse plan, never hides an unfixed finding. This is explicit-state *model checking* [16] in a few dozen lines |
| **Mutation check** | Break each rule on purpose; at least one test must fail |

**Theorem provers** (Lean, Isabelle, Rocq) could prove the time engine correct for every input. For about 200
lines, two implementations plus random tests give most of the value at a small part of the cost.

### F19. Guarded quantities

**Model.** A quantity is `q = (lo, hi, unit, basis)` with `0 ≤ lo ≤ hi`. Amounts are whole numbers: cents for
money, tenths of a kilogram for carbon. Decimal fractions would make "exactly at the limit" unreliable.

```
unit    one of a closed list:  USD/trip  USD/person  USD/room-night  USD/room-stay  kg/trip
basis   weakest first:  agent < estimate < factor < published < observed
          agent      written by an AI agent
          estimate   worked out from an assumed quantity          (carbon method "estimate")
          factor     a published factor × a known quantity        (carbon method "factor")
          published  the publisher's own figure for this very item (carbon method "measured_tim");
                     also a figure the traveller typed, and a live fare read more than a day ago
          observed   a live price read for these dates, in this search or within the last 24 hours,
                     for a party of adults
```

**How the trust words map.** The app has grown several sets of words. They stay as they are on the wire. This
table is the one order behind them.

| Guarded quantity (F19) | Carbon `method` | Price watches | Time engine trust (19.4) | Fact source (F4, 19.6) |
|---|---|---|---|---|
| `observed` | — | observed | `sourced` (a live flight) | `official` |
| `published` | `measured_tim` | — | `sourced` | `provider` |
| `factor` | `factor` | — | — | — |
| `estimate` | `estimate` | estimate | `estimate` | `web`, `reference`, `estimate` |
| `agent` | — | — | `agent` | `agent` |
| (the plan's own part of the day) | — | — | `plan` | — |

The `basis` of a label (section 5: `source`, `reference`) is a different field with a different job: it says
what a *label* rests on. The itinerary's daily carbon also has a free-text field called `basis`. Neither is
this scale.

**Method.**

```
a + b        requires a.unit = b.unit, else an error;  = (a.lo + b.lo, a.hi + b.hi, unit, the weaker basis)
count × a    the unit changes by a closed table:
             USD/person × travellers → USD/trip      USD/room-night × nights × rooms → USD/trip
             USD/room-stay × rooms → USD/trip
             a count the traveller gave (travellers) is exact; a count we assumed (rooms by default)
             lowers the basis to `estimate` at most, and the assumption is listed
total(xs)    the sum of the known lines, and the number of unknown ones, never added as 0
compare(total, unknown, limit, sure_lo)      first match wins
    sure_lo > limit      over            sure_lo = the sum of the lows of the observed lines alone
    total.lo > limit     may be over
    unknown > 0          cannot tell
    total.hi ≤ limit     within          add "by estimates" when total.basis is weaker than published
    otherwise            depends on picks
```

Only *choice* ranges enter a sum (11.10), so when `lo ≤ limit < hi` the answer does depend on a pick.

**Guarantees.**

1. *Sound.* If each true value lies in its range, the true total lies in the total's range. Every other line
   is at least 0, so when the observed lines alone exceed the limit, the trip does. This follows from adding
   inequalities.
2. *Unit-safe.* Two different units can never be added. This is the idea of units-of-measure type systems [65],
   enforced here at run time by the closed table.
3. *No hidden zero.* With an unknown line the verdict is never "within" or "depends on picks". It is "cannot
   tell", unless the known lines alone already put the plan over ("over") or possibly over ("may be over").
   One stated exception: itinerary slots without a cost are counted, not listed as unknown lines (19.5), and
   the wording then says "N stops have no cost".
4. *Trust only falls.* Neither adding a line nor multiplying by a count can strengthen a basis.

"Over" is certain only for the moment the fare was read. The wording says so: "over, by the fare read today".

**Why the ranges do not blow up.** Interval arithmetic [64] is known to give ranges that are far too wide when
one uncertain value appears twice in a formula. Here each line enters one sum once, so every range is as tight
as its inputs when the lines vary independently. Where picks are linked (a pass that makes tickets free), the
range is still sound but wider than necessary.

**Relation to the rest.** Taking the weaker basis is the min–max provenance of F4 [10]. Costs with "take the
smaller" and "+" form the weighted semiring ⟨ℝ⁺ ∪ {∞}, min, +, ∞, 0⟩ of soft-constraint theory [66], in which a
law is a cost of ∞. The price watches' two words, "observed" and "estimate", are this scale's ancestor.
*Prototype: 0 wrong verdicts in 20,000 random totals (`backend/scripts/verification_prototypes.py`); this
guards the code, since guarantee 1 is a theorem.*

**Carbon bases.** The two flight figures count different things. Our carbon page records that the Travel Impact
Model figure leaves out the non-CO₂ effects of flying at altitude, and that the DESNZ factors we use include an
uplift for them [80]; the two also differ in the data they start from (one flight against a fleet average), and
may differ in what they count of fuel production. So a line records which figure it has, and a total that mixes
them says so. Food factors per kilogram of product come from one published study [82]; the daily baskets are
our own assumption, so food lines are estimates. ISO 14083 [81] is the international method for transport
emissions; naming the method on every line lets them be mapped to it later.

**Limits.** It proves nothing about whether an input is true. A range must come from the world (11.10). The
time engine does not use this type; the table above shows how its words correspond.

### F20. Budgeted choice

**Picking within a limit** is the *knapsack problem* [69]: items with a price and a value, one limit, the
highest total value. With whole dollars it is solved exactly by

```
best[0..B] = 0
for each priced item (p, v):   for b from B down to p:   best[b] = max(best[b], best[b − p] + v)
```

in `n × B` steps. Prices are rounded up to the dollar, so a chosen set never exceeds the share. Free items are
always taken; items without a price are not judged, as today. The recurrence is the standard textbook one; [69]
is the source of the problem and of the greedy bound.

**Why not greed.** The Budget planner takes the most relevant activity first and skips any that no longer fits.
With a share of $100 and activities of relevance 0.9 at $90, 0.8 at $50 and 0.8 at $50, greed takes the first
and nothing else fits (value 0.9). The
best set is the other two (value 1.6). "Value = relevance" is itself a rough model, so the exact set replaces
the greedy one only when its value is higher, and the traveller can always override it.

**Choosing levers** is a covering variant of the *multiple-choice knapsack problem* [70]: one option from each
category, a total saving that must reach the need.

```
options(category) = no change
                  | each lever on its own                                  counts as 1 change
                  | the floor: current − floor, only when that saves more
                    than the category's best single lever by over 0.1 kg   counts as the levers that make it
choose one option per category with  Σ saving ≥ need,
    minimising (number of changes, Σ saving)                fewest changes, then least overshoot
if none exists:  the target cannot be reached → say so, and give the floor
```

When a category's levers are alternatives (the three diets), its floor equals its best lever, so no separate
floor option arises. At most five categories are read, and at most four levers in each (the largest savings).

*Guarantee.* Every combination is tried, so the answer is exact for the options given: at most 6⁵ = 7,776
combinations. *Prototype (`backend/scripts/verification_prototypes.py`): about 0.2 ms per case for categories
of up to four alternative levers, and about 6 ms at the cap. On 3,000 random cases of that kind, taking the
largest saving first used the same number of changes every time and cut more than needed in 2,514. When
levers within a category combine, largest-first is no longer reliable, which is why the search is used: with
category A offering 10, 9 and 9 (25 together), B offering 8 and C offering 8, a need of 27 takes four changes
(all of A and one 8), and the largest single levers (10 + 8 + 8 = 26) fall short.*

**Listing trade-offs.** A plan is *dominated* when another is at least as good on every ledger and better on at
least one. Removing dominated plans from a list of `n` takes `n²` comparisons. To *find* such plans, the
*ε-constraint method* [71] optimises one ledger while the others are held under a limit, then moves the limit.

**Limits.** Exact answers to rough models are still rough. The value of an activity is an agent's score.

### F21. Re-plan contracts

**Model.** A contract is a pair: what was asked (fields of the re-plan request) and a test on the result, in
the sense of a postcondition in software design [72]. Carbon tests return a three-valued verdict (F1); a fix
test adds a fourth state, "removed"; the budget test returns the five verdicts of F19.

```
carbon_total      new.total_kg ≤ target_kg + 0.5               the clients send the total as a whole number
carbon_category   new.kg[c] ≤ targets[c] + 0.05                figures are rounded to 0.1 kg
budget            compare(total, unknown, limit, sure_lo)      F19
not_higher        new.total_kg ≤ old.total_kg + 0.05           whenever the old figure was sent
fix(id)           the first match, in this order:
                  not honoured  a finding with that id is still present
                  unknown       the fix is not the engine's, or the engine did not run
                  not honoured  some engine finding still names that stop, under any code
                  removed       the stop is no longer in the plan
                  unknown       the engine could not check the stop's day (`unchecked`)
                  honoured      otherwise: the engine checked the stop and has no finding about it
```

`not_higher` is a *metamorphic relation* [48]: we may not know the right footprint, but asking for less should
not give more. Testing such relations while the system runs is *runtime verification* [14]. It is a check on
one run of a planner that varies, not a law: when the same re-plan also changes the budget, the trip type or
selected fixes, a rise is reported with those changes named.

**Guarantee.** Each verdict is as certain as the ledger behind it: a carbon verdict carries the weakest method
among the lines it used, and names what the calculator left out. `fix(id)` is as certain as the engine's check
of the new plan. An absent finding alone proves nothing (F1), which is why "honoured" also needs the engine to
have looked.

**Limits.** A fix that only the reviewing agent reported has no test: if its id is still present it is not
honoured, and otherwise its state is `unknown`. Meeting a contract says nothing about whether the new plan is
a nice trip.

### F22. Price evidence over time

**Model.** Each reading is a fact with two dates (3.2): a price, the travel dates it is valid for, and the day
it was read. The readings of one watch form a series.

**A typical range.** With `n` earlier readings that are exchangeable with the next one, and no ties, the chance
that the next falls between the lowest and the highest seen is `(n − 1) / (n + 1)`: 90 % needs 19 readings.

**When prices drift,** readings are not exchangeable. *Adaptive conformal inference* [75] replaces the
lowest-to-highest range by a range between two quantiles of the earlier readings, whose miss level `α_t` is
adjusted after each reading: `α_{t+1} = α_t + γ·(α − miss_t)`, where `α` is the target share of misses and
`miss_t` is 1 when the reading fell outside. The long-run share of misses then tends to `α` for any series,
within `(max(α₁, 1 − α₁) + γ) / (γ·T)` after `T` readings. That bound is only useful after thousands of
readings, far more than one watch has. So this would need readings pooled across watches, and it promises an
average over time, not any single range.

**Will the budget hold?** *Budgeted robustness* [76] asks for a plan that stays within budget even if any `Γ`
of its prices rise to the top of their ranges. `Γ = 0` trusts every price; `Γ` = all of them is the worst case.
For a plain sum no solver is needed: add the `Γ` largest gaps between a price's latest reading and the top of
its range, and compare.

**Limits.** Only watched trips have readings, and a new watch has one. Without readings there is no range
(11.10). This is a research option, to be tried on the watch history before anything is shown.

### F23. Claim-level checking of AI text

**Model** [77]. Split a paragraph into *atomic claims*, each stating one fact. Check each against outside
sources. The share of supported claims is the paragraph's factual precision.

**Method** [78]. Give each claim a score (for example, the number of independent sources that support it,
F13). On known cases, find the lowest bar such that, with probability at least `1 − α`, a paragraph keeps no
false claim when every claim under the bar is removed. Then apply that bar to new paragraphs.

**Guarantee.** For a new paragraph exchangeable with the known ones, what remains is free of errors, as judged
by the same kind of reference used for the known cases, with probability at least `1 − α`. That holds on
average over paragraphs, not for each one, and needs at least `1/α − 1` known cases. The cost is shorter
text: with weak evidence, little remains.

**Here.** The only route by which tips, SIM advice and getting-around text could be shown with sources. Each
kept claim shows its source. It earns no badge. **Limits.** Splitting is itself done by a model and can go wrong; the known cases must
be labelled by people; and it needs the source search of step 5. It belongs to step 6b.

### Other formal methods considered

| Method | What it does | Why not now |
|---|---|---|
| Timed automata [49] | Proves timing properties of systems with clocks and choices | One fixed plan needs only F2 |
| Automated planning (PDDL) | Builds plans from actions and goals | Taste and language stay with the agents; F17 handles the timing |
| Abstract interpretation [50] | Proves facts about programs by safe approximation | It analyses code, not trips. Linters already do some of this |
| TLA+ [51] | Specifies and explores concurrent systems | Worth using if checks start running across several servers |
| Event calculus | Reasons about what changes over time | F4 and F5 cover today's rules |
| Petri nets | Models concurrent steps and resources | No shared-resource problem yet |

### Data structures

| Structure | Operation it makes cheap | Note |
|---|---|---|
| Compressed sparse row | Listing a node's neighbours | Three arrays; poor at inserting, so build once per trip |
| Interval tree | "What overlaps 14:00–15:00?", O(log n + k) | For a day, sorting is enough |
| Aho-Corasick [52] | Finding many phrases in one pass | A hit such as "closed" is a lead, not proof: "closed on Mondays" is not "closed" |
| Merkle DAG [53] | "What changed?" | Fingerprint = SHA-256 of the sorted content plus the children's fingerprints |

## 19. Implementation specification

**Goal.** Build steps 1 and 1b exactly, step 0b once its source is chosen, and give steps 2–6 firm interfaces.
Step 0a is built; 19.3 is its record.
**Shape.** Pure Python checks inside the existing backend, additive JSON, web and Android together.

**For an implementing agent.** Read [`CONSTITUTION.md`](https://github.com/rupakc/travel-planner/blob/main/CONSTITUTION.md),
sections 5, 6.1 and 16, then only your work package. Do packages in order within a step. For each: write the
named tests, watch them fail, implement, run the commands in 19.8, commit. Use a skill for executing plans if
you have one. If the code no longer matches a name given here, trust the code, then correct this page in the
same pull request. Line numbers are avoided on purpose.

**Readiness.**

| Step | State |
|---|---|
| 0a | Built on 2026-12-23. See "As built" in 19.3 |
| 1 | Ready. The rules in 1-3 were built and tested in a prototype on 2026-12-23. Until 0b supplies opening hours, serious findings come mainly from live flights |
| 1b | Packages 1b-1 to 1b-3 are ready and need neither a decision nor step 1. Package 1b-4 needs package 1-4; its budget finding waits for open decisions 3 and 6 and its score rule for open decision 7. Package 1b-5 shows the carbon check at once, and money totals only after open decisions 3 and 6 |
| 0b | Blocked on open decision 1. Package 0b-1 produces the evidence for it |
| 2–6 | First interfaces are in 19.7. They are incomplete for step 5 (re-checking saved trips, source search) and step 6b (belief propagation, the watched error rate, claim checking). Write a detailed plan before starting each. Open decision 5 blocks 6b, 8 blocks `over_share`, 4 decides chat |

### 19.1 Rules for every package

- **Additive only.** The app and the web page ship separately. Never remove or rename a field. New clients must
  accept an old backend, and old clients a new backend.
- **No invented data.** Missing means `unknown`. No default opening hours, positions or prices.
- **Pure checkers.** No network, model call, clock or database inside a check. Pass in what it needs.
- **A failed check never breaks a search.** Catch at the join point, log `trip_checker_failed` with the
  exception type only, and continue as if the switch were off.
- **No traveller text in logs or telemetry.** Rule codes and counts only.
- **Seven languages** for new wording: en, es, de, fr, hi, zh, bn, on web and Android.
- **No new runtime dependency** in steps 0a–2.
- **Web and Android together**, with `docs/Feature-Parity.md` updated.
- **No new badge.** A badge is a chip or tag that vouches for an item, a section or a finding. None is added.
  Sentences inside a finding, beside a total or under a control are allowed. Anything that looks like a tag
  needs the owner's yes first.
- **Constants are assumptions.** Every constant in this section (minutes, speeds, distances, expiry days,
  tolerances) is our own. Each has a name in code, appears in `facts_used` or `assumptions` when it decided a
  result, and is tuned only against the test set.

### 19.2 Fields on the wire

```jsonc
// section: data.verification. An item's item.verification has only status, passed, total and verifiers
// (and basis on a live flight); it has no rules, confidence, authority or as_of.
{
  "level": "partial",          // unchanged names: verified | partial | unverified | conflict
  "basis": "source",           // built in 0a, optional, on "partial" only: source | reference
  "authority": "official",     // existing, optional
  "as_of": "2026-12-20",       // existing, optional
  "confidence": null,          // key kept, always null: both current clients then hide the number
  "rules": 2                   // built in 0a: the rule set that judged it; clients ignore verdicts without it
}
// one entry of item.verification.verifiers
{ "id": "web_search", "status": "pass", "sites": ["example.org", "example.jp"] }   // sites: built in 0a

// one finding of stress_test.findings made by the engine
{
  "id": "timing-closes-too-early-harbour-museum",
  "severity": "high", "category": "timing", "day_number": 1,
  "title": "…", "detail": "…", "issue": "…", "suggestion": "…",      // English, as fallback
  "origin": "engine",                                              // NEW
  "certainty": "may_clash",                                        // NEW: clashes | may_clash
  "code": "closes_too_early",                                      // NEW: for translation
  "params": {"stop": "Harbour Museum", "earliest": "18:20", "limit": "17:00", "minutes": 80},   // NEW
  "facts_used": ["flight:live", "hours:official", "transfer:estimate", "visit:estimate"]         // NEW
}
// beside findings, all NEW: "unchecked": [{"day_number", "stop", "reason", "count"?}],  "slack": [{"day_number", "stop", "minutes"}]


// step 1b, all NEW and optional
// stress_test:             "requested": [{"id": "timing-lands-too-late-tour", "state": "honoured"}]
//                                        state: honoured | not_honoured | removed | unknown
// a finding by the agent:  "origin": "agent", "engine_check": "confirmed" | "not_found" | "not_checked"   (timing and budget only)
// a finding by a ledger:   "origin": "engine", "category": "budget", "code": "over_budget", "certainty": "may_clash",
//                          "params": {"total": 3120, "limit": 3000, "over": 120, "basis": "agent", "unknown": 1}
// POST /api/carbon/trip    request:  "targets": {"flights": 900, "food": 120}, "previous_total_kg": 476.4
//                          answer:   "target_check": { … }            see package 1b-3
```

An older client ignores the new fields and shows `level` and the English text.

### 19.3 Step 0a: honest labels (as built, 2026-12-23)

Web pull request #306, Android pull request #162. The code and [Verification Badges](Verification-Badges.md) are
the reference. This record keeps what later steps need.

**What was built.**

| Where | Rule |
|---|---|
| `item_verification.py` | `site_of(host)` gives the registered domain. Passing `link` and `web_search` checks carry `sites`. An item is `verified` when those sites number two or more and nothing contradicts it. The AI cross-check never counts. A live fare is `partial` with `basis: source` |
| `emergency_verification.py`, `crawler_facts.py` | An `official_source` pass needs a dated record from the authority. `emergency_numbers_source.fields` lists the numbers the official list supplied, so an AI-written number cannot inherit "Official" |
| `verification.py` | A section takes the weakest of its key facts; any conflict wins. One source or our own table gives `partial` with `basis`. AI text gives `unverified`. Every verdict carries `rules: 2` and `confidence: null` |
| Web `utils/evidence.js`; Android `ItemVerification.isVerified`, `Verification.isVerified` | Clients re-judge saved items from their stored checks, and ignore section verdicts without `rules >= 2`. Items never show "Official" |
| Web `utils/planTrust.js`; Android `PlanTrust.kt` | "Independently confirmed" counts verified items only. The official sentence needs both visa and emergency to be official |

**What was left out on purpose.** No new badge or label appears on screen (open decision 2). `not_covered`,
`labelKey` and wording for `basis` were not built.

**Tests that guard it.** `test_no_section_is_verified_on_a_single_source` (backend), `evidence.test.js` (web),
`ItemVerificationModelTest` (Android).

**Lessons for the next steps.**

- **Saved data outlives the rules that made it.** A stored "verified" from the old rules would have shown a
  false badge for as long as the trip was kept. Every later step must version its verdicts, as `rules` does, and
  let clients ignore older ones.
- **Check the claim, not the flag.** Clients now look at the evidence behind a status. The ledgers of step 1b
  follow the same idea: a total is shown with what it rests on.
- **Reading the code found more than the plan listed.** Two false statements were not in section 4.2: a
  verified flight whose estimated price was called live, and a summary that claimed official visa and
  emergency facts when only the exchange rate was official. Each step should begin by reading every sentence
  the screens can show.
- **Expect fewer badges.** That was the point, and nobody should "fix" it later.

### 19.4 Step 1: the time engine

#### 1-0. The test set

**Files.** `backend/tests/fixtures/trip_checker/`.

**Build.** At least 60 clean trips (the six saved searches plus recorded or hand-written ones) and at least 30
trips with one planted error each, covering every code of package 1-3. Each file states what is planted. Step
1b adds at least 30 more, covering the six kinds of error listed in section 15. **Done when** a second person
has checked ten of each kind.

#### 1-1. Flight dates and kinds of slot

**Files.** `backend/app/services/serp_flights.py`, `agents/itinerary_agent.py`, `agents/orchestrator.py`,
`core/config.py`; `test_itinerary_timing_prompt.py`, the SerpAPI mapping tests.

**Build.**

1. Add the setting `trip_checker_enabled: bool = False` (`TRIP_CHECKER_ENABLED`). Everything below that changes a
   prompt happens only when it is on. The wording goes in the user prompt, not in `.agents/itinerary.md`, which has no
   switch.
2. `_map_leg` adds `arrival_date` (always, whatever the switch: an extra field that no prompt reads while it is off): the first ten characters of the arrival time when it has a date, else `None`.
3. `flight_moment(leg: dict, end: str, live: bool) -> tuple[date, int] | None` in the new `services/consistency.py`;
   `end` is `"departure"` or `"arrival"`; the result is a local date and minutes past midnight. `live` means
   `flight["live_fare"] is True`; do not trust the `source` text, which the model may copy. The caller sets the trust.
   - Accept `HH:MM` and `HH:MM+N`. For arrivals: use `arrival_date`; else departure date plus `N`; else, for a flight
     that is not live, the same day; else `None`. A live flight without a date is never guessed.
4. New optional slot field `kind`, one of `arrival | transfer | checkin | checkout | departure | meal | free |
   activity`. Ask for it in the prompt. Unknown or missing means `None`. Add `kind` to
   the fields kept by `_compact_previous`, or a revision loses it.
5. `ItineraryAgent.run(..., flights: dict | None = None)`. When a flight is known, add its landing and take-off
   times to the prompt, and replace "exactly 3 time slots" for the first and last day with "only the slots that fit
   before or after the flight".
6. **Speed (this settles how flight times reach the agent).** The first draft never waits for flights: pass
   `results.get("flights")`, which may be empty. The *revision* always receives them.

7. **Clients.** Days with one or two slots, and slots that are a transfer or a check-in, reach every screen
   that shows an itinerary. Web: `ItinerarySection.jsx`, `TimelineView.jsx`, `utils/itineraryLayout.js`,
   `utils/itineraryPlan.js`, `utils/planExport.js`. Android: `core:domain` `itinerary/` and `core:ui`
   `ItineraryDayCard`. Tests on both: a day with one slot; a slot of kind `transfer`; an unknown `kind`;
   `PlanIcsParityTest` golden files unchanged for plans without `kind`.

**Tests.** `"23:40"` with `arrival_date` next day; `"06:10+1"`; date-line trip arriving the day *before* it left;
live flight without a date → `None`; with the switch on, the prompt contains the landing time when given; **with it off, the
prompt is byte-identical to today**; an unknown `kind` is ignored.

#### 1-2. One set of time assumptions

**Files.** Create `backend/app/services/day_time.py` and `backend/tests/fixtures/day_time/cases.json`; test in
`backend/tests/test_day_time.py`, `frontend/src/utils/schedule.parity.test.js` and an Android
`ItineraryScheduleParityTest`.

**Build.** Port `utils/schedule.js`, which Android already mirrors:

```
order: morning, afternoon, evening; other slots follow the one before them
clock starts 09:00 / 13:30 / 18:30       default visit 180 / 180 / 150 minutes, other 120
                                         kind "meal" without a duration: 60   (new, all platforms)
a second slot in the same part of the day has no clock start of its own; it follows the one before
visit length accepted between 0.25 and 12 hours
street distance = straight line × 1.3    walk if ≤ 1.5 km at 4.5 km/h, else 20 km/h + 10 minutes
round travel up to 5 minutes, at least 5  unknown travel: 20 minutes
round halves up: floor(x + 0.5), because Python's round() differs from JavaScript's
```

```python
def travel_minutes(a: tuple[float, float], b: tuple[float, float]) -> int
def visit_minutes(slot: dict) -> int
def slot_order(day: dict) -> list[int]
def schedule_day(day: dict) -> list[tuple[int, int] | None]   # start and end minutes, in slot_order;
                                                              # None = left untimed, e.g. a leading "late night"
```

Leave `services/routing.py` as it is: it only feeds the agent's prompt, where its lower bounds are described as such.

**Tests.** At least 12 shared cases: ordinary day, no coordinates, duplicate part of day, "late night", past
midnight, invalid length, 1.5 km boundary, empty day. All three platforms must give identical minutes.
Android is a separate repository: copy the fixture there and compare its checksum in the test.

#### 1-3. The engine

**Files.** `backend/app/services/consistency.py`; `backend/tests/test_consistency.py`; the planted-error set of
section 15 in `backend/tests/fixtures/trip_checker/`.

**Interface.**

```python
@dataclass(frozen=True)
class CheckResult:
    findings: list[dict]
    unchecked: list[dict]
    slack: list[dict]

def check(itinerary, flight, request, facts: dict, places: dict) -> CheckResult
def day_inputs(itinerary, flight, request, facts, places) -> tuple[list[dict], list[dict]]
        # one entry per day: every stop's limits, visit, travel, deadlines and opening periods; and `unchecked`
def bellman_ford(n: int, arrows: list[tuple[int, int, int]]) -> list[int] | None     # indexes of one loop
def verify_certificate(finding: dict, day: dict) -> bool      # recomputes earliest, limit and minutes on its own
```

- `flight`: the first flight result, as the stress test uses. Clients do not send which flight was chosen; an optional
  request field may add that later.
- `facts`: `{(place_id, kind): fact}`, empty until 0b. A slot's optional `place_id` links it to its facts; without
  one, its hours are unknown. Hours use the shape in 0b-2, day 0 = Monday.
- `places`: `{"airports": {code: (lat, lng, country)}, "cities": {name: (lat, lng)}}`, looked up by the caller
  (`carbon.airport`, `places_db.resolve_place`), so the engine stays pure.

**Method, per day.** Minutes count from that day's local midnight. A landing the evening before is negative; one the
next day is 1440 or more.

1. Leave out slots whose `kind` is `arrival, transfer, checkin, checkout, departure` or `free`.
2. Build each remaining stop's limits:

   | Limit | Value | Trust |
   |---|---|---|
   | Earliest start by part of day | morning 07:00, afternoon 12:00, evening 17:00; other 00:00 | plan |
   | Latest start by part of day | morning 12:00, afternoon 18:00, evening 24:00; other none | plan |
   | After landing: every stop, every day | landing + 30 + transfer | the flight's, plus estimate |
   | Before take-off: end of every stop, every day | take-off − transfer − 120, or − 90 inside one country | the flight's, plus estimate |
   | Visit length | `visit_minutes`; a sourced length wins | estimate, or sourced |
   | Travel | `travel_minutes` from sourced positions | estimate |
   | Travel, position missing or the agent's own | the same, or 20 minutes when missing | agent |
   | Opening and closing | from `facts` only | sourced |

   - The flight's trust is `sourced` when live, else `agent`.
   - A **second slot in the same part of the day** has no part-of-day limits.
   - A slot with **`kind = None` gets no flight limits**: it might itself be the transfer. On days up to the landing or
     from the take-off on, note `unknown_slot_kind`.
   - `transfer` = straight line from airport to city centre at 60 km/h, rounded up to 5 minutes, at least 15. It is
     meant to be short, so that a finding is rarely a false alarm. Unknown airport or city → no flight limits.
     Unknown airport country → treat as abroad.
3. A venue with known hours but **no period on that date** gives `closed_that_day` and takes no part in the pass.
4. Run the forward pass (F2), remembering which limits decided each earliest time (the *chain*).
5. A stop that misses any deadline gets **one** finding, for its largest shortfall. **Then leave it out** and carry on
   from the stop before it, so that later stops are not blamed for an earlier mistake.
6. Several opening periods: try each combination, at most 64 a day (F3), and keep the one with the smallest worst
   shortfall.
7. Slack comes from the backward pass, and only on days where no deadline has any shortfall, including ones too small
   to report.

**Trust and severity.** Take the weakest trust among the limits on the chain and the broken deadline:

| Weakest | `certainty` | `severity` |
|---|---|---|
| `sourced` or `plan` | clashes | high |
| `estimate` | may clash | high if the shortfall is over 30, else medium; under 10 minutes, no finding |
| `agent` | may clash | medium; under 10 minutes, no finding |

`opens_too_late` is always medium: the venue is fine and only the part of the day is off. The engine never
emits `low`. On the wire, "may clash" is `may_clash`.

Opening hours count as `sourced` only when their fact source is `official` or `provider`. Hours from `web` or
`reference` count as `estimate`: one unverified page must not produce the word "clashes".

**Codes and English text.** Where two forms are given, the first is for "may clash", the second for "clashes".

| `code` | When | Title | Suggestion |
|---|---|---|---|
| `lands_too_late` | part of day missed; chain starts at the landing | "{stop} is planned before you can get there" | "Move {stop} to a later part of the day or to another day." |
| `misses_departure` | take-off | "{stop} may run into / runs into your flight" | "End {stop} by {limit}, or move it to an earlier day." |
| `closed_that_day` | no opening period that date | "{stop} is closed on this day" | "Move {stop} to a day when it is open." |
| `closes_too_early` | closing time or last entry | "{stop} may close / closes before your visit ends" | "Move {stop} earlier or to another day." |
| `opens_too_late` | part of day missed; only its own opening time decides | "{stop} opens after the {part}" | "Move {stop} to a later part of the day." |
| `day_too_full` | part of day missed, otherwise | "Day {day} may be / is too full for {stop}" | "Move or shorten a stop on day {day}." |

- `detail`: "The earliest you could {start or finish} is {about} {earliest}; it needs to be by {limit}." Say "about"
  only when an estimate is involved.
- `closed_that_day` has no times: `detail` is "{stop} has no opening hours on {date}." and `params` is `{stop, date}`.
  Its certificate re-checks the date against the opening periods, and the test changes the date.
- `params` also carries `earliest_day_offset` and `limit_day_offset` (whole days). When not 0, the text adds "the next
  day". A landing after midnight reads wrongly without it.
- `id = slugify(f"timing-{code}-{stop}")`, using `itinerary_optimization.slugify` (60 characters at most). When the
  name has no Latin letters, use the CRC-32 of its UTF-8 bytes, as eight lowercase hex digits. The id has no day number
  on purpose, so a stop that moves and still fails is not counted as fixed. When one stop appears twice in a
  trip, add `-2`, `-3` in day order. A finding counts as fixed only when no engine finding of any code names
  the same stop (`params.stop`) in the new audit.
- `facts_used` values: `part_of_day`, `flight:live`, `flight:agent`, `transfer:estimate`, `visit:estimate`,
  `visit:<source>`, `travel:estimate`, `travel:agent`, `travel:unknown`, `hours:<source>`.

**`unchecked` reasons** (codes, translated by clients): `no_flight_time`, `no_position`, `no_opening_hours`,
`unknown_slot_kind`, `several_cities_flight`, `too_many_windows`, `no_time_zone`. Report `no_opening_hours` once per trip, with
`day_number: null`, `stop: null` and `count`, the number of stops without hours. For a
one-way trip, do not report a missing return flight. When flights come as separate legs (`leg_index` is set), step 1
applies no flight limits and reports `several_cities_flight`.

**Tests.**

| Test | Input | Expect |
|---|---|---|
| `test_worked_example` | live landing 15:50, transfer 60, afternoon museum of 60 minutes, sourced closing 17:00 | one finding: `closes_too_early`, 80, high, may clash; earliest 18:20 |
| `test_ordinary_afternoon_arrival_is_quiet` | landing 14:00, slots `transfer`, `checkin`, evening `meal` | no findings |
| `test_morning_tour_after_afternoon_landing` | live landing 15:50, morning `activity` | `lands_too_late`, high |
| `test_same_with_ai_flight` | same, AI flight | medium |
| `test_untyped_slot_on_arrival_day` | `kind` missing | no finding, `unknown_slot_kind` |
| `test_template_itinerary_overnight` | untyped template, lands 06:10 next day | no findings |
| `test_early_departure_is_high` | live take-off 10:00 abroad, morning museum | `misses_departure`, high |
| `test_no_facts_no_flight` | plain day | no findings, `unchecked` filled |
| `test_two_periods` | landing 13:30; open 10–13 and 15–18 | no finding |
| `test_closed_that_day` | hours for Monday only, visit on Tuesday | `closed_that_day`, high, clashes; no slack |
| `test_opens_too_late` | opens 18:30, planned for the afternoon | `opens_too_late`, medium |
| `test_second_morning_stop_is_quiet` | museum 10–12, then a second "morning" market | no finding |
| `test_lunch_without_duration_is_quiet` | `meal`, no duration, restaurant 11:30–14:30 | no finding |
| `test_forward_equals_bellman_ford` | 5,000 random days, seed 11, **without** step 5's leaving-out | same verdict; with every deadline relaxed by the largest shortfall the network fits, and by one minute less it does not |
| `test_later_landing_never_helps` | random days, landing + 1…300, without leaving-out | largest shortfall never falls |
| `test_no_negative_slack` | random days | every value ≥ 0 |
| `test_certificates` | all of the above | `verify_certificate` true; false after changing the minutes |
| `test_never_raises` | missing days, text for numbers, null slots | returns, no exception |

*Prototype result, 2026-12-23 (not kept): a reviewer built this package from the text alone. After the corrections above, all its
tests passed, a day took about 0.07 ms on the development machine, and 34 everyday trips gave no serious false alarm. Known small one: an
evening show with no duration can be 10 minutes over its default length; a sourced visit length fixes it.*

#### 1-4. Join it to the repair loop

**Files.** `backend/app/services/itinerary_optimization.py`, `agents/orchestrator.py`, `api/routes/stress_test.py`,
`core/config.py`, `api/routes/client_config.py`; `test_itinerary_optimization.py`, `test_stress_test.py`;
`docs/Configuration.md`.

**Build.**

1. Report `features.trip_checker` in `/api/config` (update the exact dictionary in `test_client_config.py`).
2. `optimize(..., check: Callable[[dict], CheckResult] | None = None)`. With `None`, output is byte-identical to today.
3. `merge_verdict(agent: dict | None, engine: CheckResult) -> dict`:
   - no engine findings → the agent's verdict unchanged, plus `unchecked` and `slack`;
   - otherwise engine findings first, then the agent's. An agent finding whose severity is higher than the
     matching engine finding's is always kept, so no revision is lost. Otherwise leave out an agent finding with the same id, or in category
     `timing` on the same day that names the same stop;
   - `score = min(agent score, _derived_score(all findings))`; `overall` = the worse of the agent's and
     `_derived_overall(all findings)`, with green < amber < red.
4. In the loop:

```
engine = safe_check(plan);  agent = run_stress(plan, None)
agent failed:  engine has findings → return finalize(engine-only verdict, iterations 1, revisions 0)
               engine has none     → today's error, unchanged
audit = merge_verdict(agent, engine)
each round:
    highs     = high findings of audit                        (both kinds go to run_revision)
    new_plan  = run_revision(plan, highs)
    new_agent = run_stress(new_plan, only the agent's highs, or None)
    new_agent failed → keep the old plan, stop                (as today)
    new_audit = merge_verdict(new_agent, safe_check(new_plan))
    keep only if is_better(new_audit, audit)
    fixed = resolved_highs(agent highs, new_agent, new_plan)
            ∪ engine highs whose stop (`params.stop`) no engine finding of the new audit names, under any code
```

   `safe_check` catches everything and returns an empty result with `ran = False`. `CheckResult` gains
   `ran: bool`, so that "the engine found nothing" is never confused with "the engine did not run".
5. `finalize` keeps the new fields. An engine-only verdict has `summary: "Checked by rules only."` and
   `summary_code: "rules_only"`.
6. `/stress-test` uses the same `safe_check` and `merge_verdict`, so Re-check agrees with search.
7. `run_revision` passes `flights`.

**Tests.** Every existing test passes untouched with the switch off. New: agent times out and the engine finds one
high → verdict with that finding, no error; engine raises → today's output; engine-fixed finding appears in
`mitigated`; a stop that moves but still fails is *not* in `mitigated`; agent score 95 with one engine high → 80 and
not green; duplicate is shown once; `closes_too_early` becomes `day_too_full` for the same stop → not in
`mitigated`; **exhaustive loop test**: every combination of {agent ok, fails} × {engine
finds 0, 1, 2 highs, raises} × {revision better, equal, worse, invalid} over two rounds satisfies: at most two
revisions, the kept plan is never worse, every remaining high is `unresolved`.

#### 1-5. Show it on web and Android

**Files.** `frontend/src/components/results/TripOptimization.jsx` and `results.json` in seven languages; the
Android stress-test model (`Itinerary.kt`), its results card and strings.

**Build.** For `origin: engine`, translate `code` with `params`; for an unknown code use the English text.
Translate `summary_code` and the `unchecked` reason codes too, in seven languages, on web and Android. Show
`certainty` in words inside the finding's sentence, never as a chip and never by colour alone. Below the findings, one quiet line: "Not checked: opening hours (3
stops)". Show spare time only for the tightest stop of a day, and only under 45 minutes. Re-plan buttons work as for
other findings. The itinerary's own "Tight schedule" note uses the same shared time rules (package 1-2), so it
cannot contradict a finding. A client older than this step shows engine findings by their English `title` and
`detail`. **Tests:** each code in two languages, unknown code, a payload without the new fields.

**Step 1 is done when** the tests pass; the planted-error set of section 15 meets both limits there; on the six saved searches every engine finding has been read by a person and
fewer than 1 in 10 is wrong by the bound in section 15 (at least 29 findings, so add saved searches
until there are enough); added time per search is measured on the production machine and under 20 ms; then the
switch is turned on.

### 19.5 Step 1b: the money and carbon ledgers

**As built on 2026-12-24.** Packages 1b-1, 1b-2 and 1b-3 are built as written below, with these differences.
The owner asked for the faults of section 4.4 to be fixed at once and delegated open decisions 3, 6 and 7.

- The switch `TRIP_LEDGERS_ENABLED` is **on** by default. It gates `target_check` and the budget check. The
  derived score and the party-total arithmetic on the screens are corrections of faults and have no switch.
- A plain decimal written as text ("45") counts as a price, because Android reads such values as numbers and
  all three platforms must agree. Other text does not.
- In search mode a flight or hotel section that is missing, failed or empty is an unknown part
  (`no_results`), so that a trip is never called "within" on flights alone.
- Package 1b-4 is built without the time engine, which does not exist yet: `normalize_verdict` derives the
  score and marks every agent finding `origin: "agent"`; `merge_engine` adds the ledger's `over_budget` finding
  and `budget_check`; `optimize(check=…)` runs it for every plan version; `/stress-test` does the same
  (`services/trip_checks.py`). **Not built:** `engine_check` (the record of leads) and `requested` (the state
  of each requested fix). Both need the time engine.
- The reviewing agent is no longer asked whether the trip is over budget. Its prompt carries the ledger as a
  "Cost check" with every amount for the whole party, and the wrong "per person" line for live fares is gone.
- Package 1b-5: the carbon verdict, the budget sentence in Trip Optimization, the party-total plan cost, the
  Budget planner and the fare labels are on web and Android. `previous_total_kg` is accepted by the server
  but not sent by the apps yet. The trip price watch keeps its own calculator; its rooms now follow the same
  rule.
- Also fixed, beyond the packages: every agent prompt states the budget the same way
  (`services/party.budget_line`); Travel Ease and Compare divide by the travellers; the live-fare price
  filter is per person.
- After an independent review of the first build: an itinerary with no priced stop (or the template
  fallback, whose slot costs are placeholders) is an unknown part, so a trip is never "within" on flights and
  a hotel alone; a re-check treats its fares as of unknown age (`fares_fresh` false), so only a fresh search
  can say `over`; the carbon total is `cannot_tell`, and `not_higher` null, when the flights or the stay are
  left out; a verdict without a findings list is an error, not a score of 100; `budget_check` carries
  `sure_lo`; the agent's prompt says whether the app reports an overrun itself or whether the agent may (the
  checks are off, or a part has no price); the apps stopped passing the carbon answer's `suggested_appetite`
  to a re-plan, because it now describes the previous target.
- After a third independent review, of the fixes above: the server's own template itinerary (written when
  the itinerary agent times out or fails) is marked `price_basis: "placeholder"` and is not counted, because
  it never carried `source: "template"`; a search footprint with no flight counted can never read "target
  met" (a search, unlike a plan, had no `flights_none` assumption); the re-check's prompt is built with
  `fares_fresh` false like its budget check; a shared plan shows a flights total only when every leg has a
  price; the web ledger got the backend's caps (1,000 travellers or rooms), its year rule and its "a budget
  under one cent is no budget" rule, with four more shared cases (41 in all). Android (PR #165) was built
  against the same cases.
- Still open from section 4.4: the trip price watch keeps its own arithmetic (AI fares are not multiplied
  by the travellers there) and can differ from My Plan's total; a multi-city plan's single hotel has no price in the ledger (`multi_city`);
  the Preferences budget is still treated as typed; the pricing chart, "rough cost range" and "fits your
  budget" wording (open decision 12).

One switch for the whole step: `trip_ledgers_enabled` (`TRIP_LEDGERS_ENABLED`), reported as
`features.trip_ledgers` (update the exact dictionary in `test_client_config.py`). With it off, every output is
identical to step 1's. With it on and `TRIP_CHECKER_ENABLED` off, packages 1b-1 to 1b-3 work and package 1b-4
does nothing.

#### 1b-1. Guarded quantities

**Files.** Create `backend/app/services/quantity.py` and `backend/tests/test_quantity.py`.

**Interface** (F19). Amounts are integers: cents, or tenths of a kilogram.

```python
BASES = ("agent", "estimate", "factor", "published", "observed")          # weakest first
UNITS = ("USD/trip", "USD/person", "USD/room-night", "USD/room-stay", "kg/trip")

class UnitError(ValueError): ...

@dataclass(frozen=True)
class Quantity:
    lo: int
    hi: int
    unit: str
    basis: str

def exact(value: int, unit: str, basis: str) -> Quantity                 # lo == hi
def weaker(a: str, b: str) -> str
def add(a: Quantity, b: Quantity) -> Quantity                            # UnitError when units differ
def per_trip(q: Quantity, *, travellers: int = 1, nights: int = 1, rooms: int = 1,
             assumed: bool = False) -> Quantity
def total(lines: list[Quantity | None]) -> tuple[Quantity | None, int]   # sum of the known; how many unknown
def sure_low(lines: list[Quantity | None]) -> int                        # sum of lo over "observed" lines
def compare(q: Quantity | None, unknown: int, limit: int, sure_lo: int = 0) -> str
```

- The constructor raises `UnitError` for a unit outside `UNITS`, and `ValueError` for a basis outside `BASES`,
  a value that is not an `int` (a `bool` is not accepted), a negative value, or `lo > hi`.
- `per_trip` accepts `USD/person` (× travellers), `USD/room-night` (× nights × rooms), `USD/room-stay`
  (× rooms) and `USD/trip` (unchanged). Any other unit raises `UnitError`. Every count is checked for every
  unit: one that is not an `int` of 1 or more (a `bool` is not accepted) raises `ValueError`. With
  `assumed=True` the result's basis is at most `estimate`, except for `USD/trip`, where nothing is multiplied.
- `sure_low` and `total` raise `UnitError` when the known lines differ in unit.
- `compare` requires `limit`, `unknown` and `sure_lo` to be `int`s of 0 or more, else `ValueError`; keeping
  `sure_lo ≤ q.lo` is the caller's duty. It returns the first match:
  `sure_lo > limit` → `"over"`; `q` exists and `q.lo > limit` → `"may_be_over"`; `unknown > 0` or `q is None`
  → `"cannot_tell"`; `q.hi <= limit` → `"within"`; else `"depends"`.

**Tests.**

| Test | Expect |
|---|---|
| `test_units_never_mix` | `USD/person` + `USD/trip` raises `UnitError` |
| `test_weaker_basis_wins` | `observed` + `agent` → `agent` |
| `test_per_trip` | $140 per room-night, 6 nights, 2 rooms → $1,680 per trip |
| `test_assumed_count_lowers_basis` | an `observed` nightly rate × assumed rooms → `estimate` |
| `test_unknown_is_not_zero` | `[q, None]` → `(q, 1)`; `compare` gives `cannot_tell` when `q.hi` is under the limit |
| `test_over_needs_observed` | observed lines alone above the limit → `over`; the same amounts as `agent` → `may_be_over` |
| `test_may_be_over_beats_unknown` | low end above the limit with one unknown line → `may_be_over`, not `cannot_tell` |
| `test_depends` | `lo ≤ limit < hi` → `depends` |
| `test_bad_values` | a float, a bool, a negative, `lo > hi`, an unknown unit or basis each raise |
| `test_sound_on_random_totals` | 5,000 random sets, seed 7, with a true value drawn inside each range and a hidden true value of 0 or more for each unknown line: `over` and `may_be_over` only when the low end is above the limit; `over` and `within` never contradicted by the true total |

#### 1b-2. The money ledger

**Files.** Create `backend/app/services/trip_cost.py`, `backend/tests/test_trip_cost.py` and
`backend/tests/fixtures/trip_cost/cases.json`.

**Before building.** Read one live flight result for two travellers and confirm that its `price_usd` is the
total for both. The code says so (`serp_flights.py` asks for `adults = num_travelers` and stores the price
unchanged; `fare_watch.py`: "prices are totals for all travellers"), and the rules below depend on it.

**Interface.** `compute(req: dict) -> dict`, pure. It never raises on bad data.

```jsonc
// My Plan mode                                         // search mode
{"search": {"departure_date": "2027-04-01",             {"search": { … },
            "return_date": "2027-04-07",                 "results": {
            "num_travelers": 2, "budget_usd": 3000,        "flights":   {"results": [ … ]}  or  {"legs": [{"results": [ … ]}]},
            "destinations": null},                         "hotels":    {"results": [ … ]},
 "selections": {"flight": { … }, "flights": [ … ],         "itinerary": {"days": [{"slots": [{"estimated_cost_usd": 30}]}]}},
                "hotel": { … }, "activities": [ … ],     "rooms": null, "budget_covers": "party"}
                "sim": { … }},
 "rooms": null, "budget_covers": "party"}
```

Exactly one of `selections` and `results` must be an object; with both or neither the answer has `total: null`
and empty lists. Two more optional inputs: `fares_fresh: bool` (default false; the search sets it true, My Plan
only when the fare was read less than 24 hours ago) and `children: int`, `infants: int` inside `search`.
Dollars become cents by rounding half up. Dates are `YYYY-MM-DD`.

**What counts as a price.** An activity price is *known* when it is a finite number from 0 to 1,000,000,000 (0
is free). A flight, hotel or SIM price is known only when it is above 0: the live search stores 0 when it has
no price. Text (also a number written as text), a `bool`, a negative number or anything larger is unknown, with
reason `no_price`. An itinerary slot's cost follows the activity rule.

**Travellers and nights.** `n` is `num_travelers` when it is an `int` of 1 or more, else 1 with the assumption
`travellers_default`. Nights are the
whole days from `departure_date` to `return_date`, at least 1; for a one-way trip `return_date` is the trip's
end. Missing dates, or a return before the departure, mean "no dates".

**Lines.**

| Line | Amount | Basis |
|---|---|---|
| Flight: `selections.flight` and each of `selections.flights`; both are counted, as the carbon calculator does | `live_fare is True`: `price_usd` as read, `USD/trip`. Otherwise `price_usd` × `n` | A live fare is `observed` when `fares_fresh` is true and the party has no children or infants; otherwise `published` (with the assumption `live_fare_all_adults` when that is the reason: the live search prices everyone as an adult). Not live: `agent` |
| Hotel: `selections.hotel` | The nightly rate × nights × rooms when the rate is known and there are dates. Otherwise `total_price_usd` (`USD/room-stay`) × rooms when it is known. Otherwise unknown: `no_dates` if a nightly rate exists, else `no_price` | `agent` |
| Activity: each of `selections.activities` | `price_usd` × `n`; 0 is free | `agent` |
| SIM: `selections.sim` (an object) | `price_usd`, once | `agent` |
| Search mode, flights | Per leg, from the cheapest to the dearest known fare, each read as above. A leg with no fares adds nothing; a leg with fares but none known is unknown (`no_price`) | the weakest basis among all the leg's known fares; `agent` if any fare of the leg has no known price |
| Search mode, hotels | From the cheapest to the dearest hotel that can be priced, as above. A list with hotels but none priceable is unknown | `agent` |
| Search mode, itinerary | Σ of every slot's `estimated_cost_usd` × `n`, **recomputed from the slots** | `agent` |

- **Rooms** are `req["rooms"]` when it is an `int` of 1 or more, else one per two travellers, rounded up, with
  the assumption `rooms_default` (the carbon calculator's code and wording). Which default is right is open
  decision 3.
- **Multi-city** (`destinations` has two or more entries): when a hotel is selected (My Plan) or the hotel
  list is not empty (search), the hotel line is unknown, with reason `multi_city`, until hotels can be picked
  per city.
- The clients' default of seven nights is not used.
- **`sure_lo`** is `sure_low(lines)`: the sum of `lo` over the lines whose basis is `observed`. By the basis
  rule above, a search-mode leg counts only when every one of its fares is a fresh live fare with a known
  price; then its cheapest fare is a true lower bound. A leg with a fare that has no known price also adds one
  `unknown` entry (`unpriced_option`).
- An itinerary slot without a cost is skipped and counted in the line's `params.unpriced_slots`. It adds no
  `unknown` entry, or almost every plan would be "cannot tell"; the wording then says "N stops have no cost".
  An itinerary with no priced slot gives no line. Day sums are compared per person.
- **Recomputed sums.** When `total_price_usd` differs from nightly × nights by more than $1, add the note
  `sum_mismatch` with `what: "hotel_total"`; when a day's `daily_estimated_cost_usd` or the itinerary's
  `total_estimated_cost_usd` differs from the sum of its slots by more than $1, with `what: "itinerary_day"`
  (and `day_number`) or `"itinerary_total"`. Use the recomputed figure. The $1 is a rounding allowance.
- `not_included` is `["meals", "local_transport"]` in My Plan mode and `["local_transport"]` in search mode,
  where the note `activities_in_itinerary` says that the itinerary's estimate covers activities and meals.
  Other selections have no rule yet. When any other key of `selections` holds a non-empty list whose items
  carry a numeric `price_usd` or `estimated_cost_usd`, that key is added to `not_included`.
- **Assumptions**: `budget_covers_default` when `budget_covers` was not sent or is null; `rooms_default` when a
  hotel line used it; `travellers_default`; `live_fare_all_adults`; and `children_full_price` when `children`
  or `infants` is 1 or more and an AI-written price was multiplied by `n`.

**Answer.** Amounts are in dollars, converted from cents.

```jsonc
{
  "total":  {"lo": 2790.0, "hi": 2790.0, "unit": "USD/trip", "basis": "agent"},   // null when nothing is known
  "sure_lo": 1640.0,
  "lines":  [{"kind": "flight", "label": "Flight JFK–HND", "lo": 1640.0, "hi": 1640.0, "basis": "observed",
              "params": {"party_total": 1640.0, "travellers": 2}}],
  "unknown": [{"kind": "activity", "label": "Tea ceremony", "reason": "no_price"}],
  "notes":   [{"code": "sum_mismatch", "params": {"what": "hotel_total", "stated": 900.0, "recomputed": 840.0}}],
  "assumptions": [{"code": "rooms_default", "text": "1 room(s): one per two travellers.", "params": {"rooms": 1}}],
  "not_included": ["meals", "local_transport"],
  "budget": {"limit": 3000.0, "covers": "party", "verdict": "cannot_tell", "by_estimates": true}   // null without a budget
}
```

- `budget` is null when `budget_usd` is not a number above 0. With `budget_covers: "person"` the limit is
  `budget_usd × n`; any other value means `"party"`.
- `by_estimates` is true when the total's basis is weaker than `published` and the verdict is not `over`.
- A flight's label is "Flight " plus `outbound.origin`, an en dash and `outbound.destination` when both are
  text, else "Flight". Other labels are the item's `name`, else "Hotel", "Activity" or "SIM". `params` hold the figures the amount was made from: `per_person` or
  `party_total` and `travellers`; `nightly`, `nights`, `rooms`; `each` and `travellers`. Labels are English
  fallbacks; clients translate from `kind`, `code` and `params`.

**Tests.** The worked example of section 14: total 2,790, `sure_lo` 1,640, one unknown → `cannot_tell`, by
estimates; the same plan without the unpriced activity → `within`, by estimates. A live fare of $3,200 (the
party's total) against $3,000 → `over`; the same fare not live, $1,600 per person → `may_be_over`. A live fare
with `price_usd: 0` → unknown. One-way trip → nights from `return_date`. Multi-city with one fare per leg →
both fares counted, hotel unknown (`multi_city`). A hotel with only `total_price_usd` and no dates → known. No
dates and a nightly rate → unknown. An activity priced 0 is free and known. Text where a number should be →
unknown, no exception. Search mode gives a range and `depends`; a leg with one live and one AI fare adds
nothing to `sure_lo`. The three `sum_mismatch` cases. An empty plan → `total: null`, `cannot_tell`. Both
`flight` and `flights` present → both counted. A live fare with `fares_fresh` false, or with one child in
the party → `published`, and never `over`.

#### 1b-3. The carbon target check

**Files.** `backend/app/services/carbon.py`, `backend/app/api/routes/carbon.py`; `backend/tests/test_carbon.py`;
`docs/Carbon-Footprint.md`.

**Build.**

1. `CarbonTripRequest` gains `targets: dict[str, float] | None` (keys `flights`, `stays`, `transport`,
   `activities`, `food`, the keys of `carbon_targets`; unknown keys and negative values are dropped) and
   `previous_total_kg: float | None`.
2. `compute(req, live=None, *, check_targets=False)`. The route passes
   `check_targets=settings.trip_ledgers_enabled`, so `compute` stays pure and reads no settings.
3. `smallest_levers(hint: dict, need_kg: float) -> list[dict] | None` (F20), pure. Work in tenths of a kilogram
   (`round(x × 10)`). It reads the first five categories of `targets_hint` (the calculator has exactly five)
   and, in each, the four levers with the largest `saving_kg`; levers that save nothing are ignored. The
   options of a category are, in this order: no change; each lever on its own, largest saving first (one
   change each); and the floor. The floor saves `current_kg − floor_kg`. It is offered only when that exceeds
   the best single lever by more than 0.1 kg, and only for these categories, counted as the levers that
   make it:

   | Category `key` | Levers that make the floor |
   |---|---|
   | `flights` | every flight lever present |
   | `ground` | `walk_cycle` and `intercity_rail`, when present |
   | `stays` | every stay lever present |
   | `food`, `activities` | no floor option: the best single lever is the floor |

   Try every combination. Keep those whose savings reach the need. Return the one with the fewest changes,
   then the smallest total saving, then the smallest list of category positions, then of option positions.
   The need is the verdict's `over_kg`; it counts as zero when `round(need × 10) < 1`. Return `[]` for a zero
   need and `None` when no combination is enough. "Present" in the table means among the levers read; a floor
   with no such lever is not offered. Each entry is
   `{"category": <the category's key>, "code", "label", "saving_kg", "params"}`. A floor entry has
   `"code": "all"`, `"label"`: its levers' labels joined by " + ", `"params": {}`, and
   `"levers": [{"code", "params"}]`.
4. When `check_targets` is true and `target_kg`, `targets` or `previous_total_kg` was sent, the answer gains
   `target_check`. It reads `total_kg`, `categories[]` (`key`, `kg`, `included`) and `lines[]` (`category`,
   `method`) of the answer, and `targets_hint`.

```jsonc
"target_check": {
  "total":      {"target_kg": 420.0, "actual_kg": 476.4, "over_kg": 56.4, "state": "missed", "met": false},   // null without target_kg
  "categories": [{"key": "food", "target_key": "food", "target_kg": 60.0, "actual_kg": 101.2, "over_kg": 41.2,
                  "state": "missed", "met": false}],          // in the calculator's order
  "not_higher": true,                    // null without previous_total_kg; actual ≤ previous + 0.05
  "weakest_method": "estimate",          // over the lines of the categories that have a target, or all lines
                                         // for a total target: estimate < factor < measured_tim; null without lines
  "flight_methods": ["factor"],          // the distinct methods of the flight lines, sorted by name; two = a mixed total
  "left_out":   [],                      // the answer's assumption codes that are among LEFT_OUT_CODES
  "floor_kg":   106.0,                   // targets_hint.floor_kg
  "reachable":  true,
  "levers":     [{"category": "food", "code": "diet", "label": "Eat vegan", "saving_kg": 61.1, "params": {"diet": "vegan"}}]
}
```

   - `LEFT_OUT_CODES = ("flights_none", "stays_none", "flight_unknown_airport", "intercity_unknown",
     "activities_unmodelled")`.
   - `state` is `cannot_tell` when the answer has no lines, or, for a category, when its `included` is false;
     else `met` or `missed`. `met` is the boolean `state == "met"`. `over_kg` is 0.0 unless missed.
   - A category is met when `actual_kg ≤ target_kg + 0.05`. The total is met when
     `actual_kg ≤ target_kg + 0.5`: the clients send the total as a whole number of kilograms.
   - `levers` answers the total target when it is missed. When the total is met or absent and a category is
     missed, `levers` holds, for each missed category, its own smallest sufficient option. When nothing is
     missed, `levers` is `[]`.
   - `reachable` is false, and `levers` is null, when the total or any missed category has no sufficient option.
   - Without any of the three inputs, or with `check_targets` false, the answer is byte-identical to today's,
     so the golden tests stay untouched.

**Tests.** Hand-worked cases first: one lever is preferred to two; the gentlest sufficient diet is chosen;
flights with levers 10, 9 and 9 and a floor saving of 25, plus two other categories with one lever of 8 each,
need 27 → the flights floor plus the earlier lever of 8; a food category whose floor differs from its best diet
by rounding only → no floor option; a target under the floor → `reachable: false`, `levers: null`; a target
already met → `levers: []`. Then `smallest_levers` against a separately written try-everything reference on
2,000 random hints (seed 3). A category whose target is met while the total is not; a reachable total with an
unreachable category → `reachable: false`; `state` in all three values; `not_higher` true, false and null;
unknown target keys ignored; no inputs → no `target_check` key; `check_targets` false → no key.

#### 1b-4. Join: the budget finding, the record of leads, the score

**Files.** `backend/app/services/itinerary_optimization.py`, `agents/orchestrator.py`,
`api/routes/stress_test.py`, `schemas/request.py`, `core/config.py`, `api/routes/client_config.py`; their
tests; `docs/Configuration.md`.

**Build.** All of this happens only when both switches are on. It lowers no severity, drops no finding and
changes no finding's power to start a revision (open decisions 10 and 11). Which revision is kept can change
only through the score: part 4, and an `over_budget` finding that appears in a new audit.

1. **Plumbing.** `optimize` gains `request=None` and passes it on. `/stress-test` returns the agent's verdict
   without calling `finalize`, so the rules below live in `merge_verdict` (score, leads) and in one new
   function, `requested_states(request, audit, engine, itinerary) -> list[dict]`, called from both `finalize`
   and the route. `StressTestRequest` gains optional `hotels: dict | None`; web `buildStressTestPayload` and
   Android `StressRecheck.kt` send it. Without hotels a re-check returns no budget finding. `CheckResult` gains
   `ledger_verdict: str | None = None` (None means not called, or failed). The orchestrator and the route build
   `check` as a closure over the request and the results, since `safe_check(plan)` sees neither.
2. **The budget finding** (after open decisions 3 and 6). `ledger_findings(request, results, itinerary) ->
   tuple[list[dict], str | None]` in `trip_cost.py` runs `compute` in search mode with the request's budget and
   `fares_fresh=True`, and returns the verdict with at most one finding:

   | Verdict | Finding |
   |---|---|
   | `over` | `over_budget`, `medium`, `certainty: "clashes"` |
   | `may_be_over` | `over_budget`, `medium`, `certainty: "may_clash"` |
   | anything else | none |

   `ledger_findings` is built with the rest and always returns the verdict, so that budget leads can be
   recorded and measured; until open decisions 3 and 6 are settled it returns no finding. `id` is
   `budget-over-budget-ledger`, `category` is `budget`, `origin` is `engine`. The same-id rule of package 1-4
   applies to `timing` findings only. `params` are `total` (the low
   end), `limit`, `over`, `basis` and `unknown`. English text: "The trip may cost / costs more than your budget";
   "Even the cheapest options come to about {total}; your budget is {limit}." `safe_check` (package 1-4) calls
   it inside its own `try`. The finding is added beside the agent's own budget findings; none of them is
   dropped or changed.
3. **The record of leads** (F8). `merge_verdict` first deletes `origin`, `engine_check`, `certainty`, `code`,
   `params` and `facts_used` from every agent finding, so that an agent cannot pose as the engine. Then each
   agent finding gets `origin: "agent"`, and, when its `category` is `timing` or `budget`, `engine_check`:

   | Category | `confirmed` | `not_checked` | `not_found` |
   |---|---|---|---|
   | `timing` | the engine has a finding for the same `day_number` | `engine.ran` is false; or the finding has no integer `day_number`; or `unchecked` has an entry for that day or for the whole trip (`day_number: null`) | otherwise |
   | `budget` | the ledger's verdict is `over` or `may_be_over` | the ledger was not called or failed, or its verdict is `cannot_tell` or `depends` | the verdict is `within` |

   The first matching column wins, read left to right: `confirmed`, then `not_checked`, then `not_found`.
   `carbon` leads get no `engine_check` in this step. Until step 0b, `no_opening_hours` is reported for the
   whole trip, so a timing lead is `confirmed` when the engine has a finding on its day and `not_checked`
   otherwise; none is `not_found`.
4. **The score** (after open decision 7). In `merge_verdict`, so that every audit in the loop carries it:
   `score = _derived_score(findings)` and `overall = _derived_overall(findings)`, in place of the agent's own.
   Both functions exist today and expect normalised findings: the score is 100 minus 20 for each high, 8 for
   each medium and 3 for each low finding, not below 0; the colour is red with two or more highs, amber with
   one high or two or more mediums, else green. `is_better` is unchanged and then compares derived scores.
   This replaces the `min(…)` rule of package 1-4. The route's score also feeds stored trip-prep progress and
   one game award; say so in the pull request.
5. **Requested fixes.** The request's `TripOptimization` item gains two optional fields, `origin` and `stop`,
   which the clients copy from the finding (`origin`, `params.stop`). They are hints: a false one can only make
   a state read `honoured` for the traveller who sent it. `requested` has one entry, `{"id", "state"}`, for
   each item returned by `selected_optimizations(request)`. That function is not changed, so prompts stay
   byte-identical; `requested_states` reads `origin` and `stop` from `request.optimizations`, matched by id. Two stop names are the same when they are equal
   after trimming and lower-casing. The first matching row wins:

   | State | When |
   |---|---|
   | `not_honoured` | a finding with that id is present in the new audit |
   | `unknown` | the item's `origin` is not `engine` or it has no `stop`; or `engine.ran` is false |
   | `not_honoured` | some engine finding's `params.stop` is the same stop |
   | `removed` | no slot of the new itinerary has that stop as its `activity` |
   | `unknown` | `unchecked` has an entry with the `day_number` of the stop's day (whole-trip entries do not count here) |
   | `honoured` | otherwise |

**Tests.** Over budget by live fares → one `medium` engine finding beside the agent's, and the agent's `high`
budget finding still `high`. An agent finding that carries `origin: "engine"` loses it. `engine_check` in
every cell of the table; with the engine failed → `not_checked`. The score is the same for the same findings
whatever the agent sent, in every round of the loop. `requested` shows each row of its table, including a stop
that moved and still fails under another code → `not_honoured`, and the engine failed → `unknown`. A re-check
without hotels → no budget finding. Each switch off → byte-identical output. The exhaustive loop test of
package 1-4 still passes.

#### 1b-5. Show it on web and Android

**Files.** Web: `utils/carbon.js`, `components/CarbonFootprint.jsx`, `components/CarbonPlanner.jsx`,
`utils/carbonPlanner.js`, `pages/ResultsPage.jsx` (keep the last `total_kg` and diet across `runReplan`),
`components/results/TripOptimization.jsx` (`optimizationsPatch` copies `origin` and `params.stop`),
`utils/replan.js` (`cleanOptimizations` keeps them), `utils/stressTestPayload.js`, `utils/planHelpers.js`,
`components/CostBreakdown.jsx`, seven languages. Android: `CarbonRequests.kt`, `Carbon.kt`, `CarbonTargets.kt`,
`CarbonPlanner.kt`, `CarbonPlannerCard.kt`, `CarbonFootprintCard.kt`, `Itinerary.kt`
(`StressTestData.requested`), `ReplanPatch.kt`, `StressRecheck.kt`, `HealthCheckParts.kt` (the icon table),
`TripOptimization.kt`, `PlanCost.kt` and the My Plan cost view, strings. `docs/Feature-Parity.md` shows "?" for
Android on the Budget planner, best-value package and cost breakdown although the code exists; correct those
rows too.

**Build.**

1. **Carbon planner.** After a re-plan, every carbon request sends `target_kg` (the request's
   `carbon_target_kg`), `targets` (its `carbon_targets`), and `previous_total_kg` when the diet is unchanged.
   No client sends `target_kg` today; sending it also returns `suggested_appetite`, which is ignored here.
   Show the result in one sentence under the sliders: "Target met, by estimates", or "11 kg over your target",
   then the levers by name. Lever names are English `label`s from the backend today, so this package adds one
   string per lever code (`economy_cabin`, `nonstop`, `rail`, `share_rooms`, `public_transport`, `walk_cycle`,
   `intercity_rail`, `diet` with the diet's name, `skip_motorised`, `all`) in seven languages on web and
   Android. When `reachable` is false: "This target cannot be reached with the options we can measure." When
   `left_out` is not empty: "Some parts of the trip are not counted." When `flight_methods` has two entries:
   "The flights are measured in two different ways."
2. **Trip Optimization.** Show `requested` as sentences: "1 of 3 fixes confirmed. Still open: … Could not be
   checked: … No longer in the plan: …". Add the missing `carbon` category to the existing category icons on
   web and Android; an icon names a category and vouches for nothing. `engine_check` is not shown (open
   decision 10).
3. **Plan cost** (after open decisions 3 and 6). Bring `computePlanCostBreakdown` and Android's `PlanCost.kt`
   into line with package 1b-2, tested against a copy of `trip_cost/cases.json`, as the day-time fixture is
   shared in package 1-2. Show "by estimates" and "2 items have no price" beside the total, and one sentence
   beside the trip price watch's total saying how that total is worked out. This reverses the clients'
   present order (they use `total_price_usd` first), multiplies AI-written fares and activities by the
   travellers, and drops the seven-night default, so every My Plan total and budget status changes. The
   existing `planHelpers` and `PlanCost` tests must be rewritten and listed in the pull request. Keep the old
   arithmetic while `features.trip_ledgers` is off.

**Tests.** Each `target_check` state in two languages; a carbon answer without `target_check`; `requested`
empty and with every state; an older client with the new fields; the shared cost cases on all three platforms.

**Step 1b is done when** the tests pass; the planted errors of section 15 meet both limits; on the recorded
searches every `over_budget` finding has been read by a person; a re-plan from the Carbon planner shows whether
it met its target on web and Android; the share of `not_found` budget leads in which the agent was right has
been measured and written into this page (no timing lead can be `not_found` until step 0b); and the added time
per search is measured on the production machine and under 5 ms.

### 19.6 Step 0b: sourced facts

**0b-1. Choose the source (do this first; no product code).** Take 100 venues from the six saved searches. For each
candidate source record: found (matched by F12), has position, has hours, hours correct against the venue's own
site, licence, may it be stored, rate limit, cost. Write the table into this page.

*Suggested bar, to confirm with the owner:* hours for at least 40 % of venues, at least 95 % of those correct, and a
licence that allows storing with attribution. If none passes, ship positions only and leave hours `unknown`.

**0b-2. Fact store.** `backend/app/db/facts_db.py`, `services/fact_store.py`:

```sql
CREATE TABLE IF NOT EXISTS venue_facts (
    place_id    TEXT NOT NULL,           -- "<source>:<id>", never only a name
    kind        TEXT NOT NULL,           -- opening_hours | position | visit_length | closure
    value_json  TEXT NOT NULL,
    source      TEXT NOT NULL,           -- official | provider | reference | web
    source_name TEXT NOT NULL,
    url         TEXT,
    licence     TEXT NOT NULL,
    read_on     TEXT NOT NULL,
    expires_on  TEXT NOT NULL,
    PRIMARY KEY (place_id, kind, source_name)
);
```

- `value_json` is validated on write **and** read. Hours: `[{"days": [0-6], "open": minutes, "close": minutes,
  "last_entry": minutes|null, "from": date|null, "to": date|null}]`; `close` may exceed 1440.
- `estimate` and `agent` values are never stored here.
- Expiry: hours 30 days, positions 365, closures 7. Expired means `unknown`, not "probably still true".
- `services/place_match.py`: `match(item, candidates) -> str | None` (F12) returns the `place_id` and sets it on the
  slot, so the engine can find its facts. Step 2 reuses it.
- Two sources differ → both are kept and the check returns `unknown`. Nothing new is shown for it: opening
  hours carry no badge.
- Fetch after a search, in the background, within a daily limit. A search only reads.
- Switch `VENUE_FACTS_ENABLED`, off by default. Add the table to the documented list and to the backup rules.

**Tests.** Round trip, expiry, rejected malformed hours, disagreement, past-midnight hours, attribution present, no
network call during a search.

### 19.7 Steps 2–6: interfaces

Names and shapes to build toward. Write a full plan, in the style of 19.4, before each.

| Step | Module | Interface | First tests |
|---|---|---|---|
| 2 | `services/trip_graph.py` | `build(request, results, itinerary, facts) -> TripGraph` with `nodes: dict[id, Node]`, `edges: list[Edge(src, kind, dst, fact)]`; read-only | same input → same graph; nothing without a source tag |
| 2 | `services/place_check.py` | `check_places(graph) -> CheckResult`, code `wrong_city`, params `stop, city, km`; needs a sourced position; 100 km; day trips use their own destination | Kyoto temple in Tokyo → 360 km; Nikko day trip quiet; no position → unchecked |
| 2 | `services/witnesses.py` | `witnesses(sources: list[Source]) -> list[list[Source]]` (F13) | syndicated text counts once |
| 2 | `services/trip_graph.py` | `shape_errors(graph) -> list[dict]` (section 3.3), run before any check | a price without a unit, an emission without a method and a total that differs from its parts are each reported |
| 3 | `services/trip_rules.py` | `check_rules(graph) -> CheckResult`; codes `outside_dates, room_before_checkin, too_young, over_share, visa_too_late, missing_must_include, bad_order` (`over_budget` is built in step 1b) | one passing, one failing and one unknown case per code |
| 3 | `services/choices.py` | `minimal_conflict(rules, holds) -> list`, `corrections(rules, holds, limit=3) -> list[list]` (F7) | compared with brute force on up to 10 rules; laws never offered |
| 4 | `services/route_solver.py` | `solve(stops, days, travel, seed, rounds=200, limits=None) -> Plan` (F17); `best_day(stops, travel, start, end) -> Plan` for up to 12 stops; `trade_offs(plans) -> list[Plan]` | every plan passes the step 1 engine; same seed → same plan; must-includes kept; `best_day` equals trying every order on days of up to six stops; no returned plan is dominated |
| 5 | `services/check_order.py` | `next_check(claims, seconds_left) -> Claim or None` (F16) | visa before café; never more seconds than are left |
| 5 | `services/answer_spread.py` | `entropy(groups: list[int]) -> float` (F14) | `[3,1,1]` → 0.950; `[5]` → 0 |
| 6a | `db/outcomes_db.py` | item id, label shown, scores used, outcome, how known (`volunteered` or `sampled`), consent; deleted with the account | deletion; export |
| 6b | `services/calibration.py` | `fit_isotonic(scores, outcomes)`, `risk_bar(losses, alpha) -> float or None` (F15) | 18 perfect cases at 5 % → `None`; 19 → a bar |

**Two special cases.** `visa_too_late` must not use `trip_prep.visa_lead_days` when the processing time is
unknown, because that function then returns a default: report `unknown`. It goes to the traveller and never triggers
a revision. `over_share` (a Budget planner share is exceeded) needs the shares to be sent with the request (open
decision 8).

### 19.8 Commands and definition of done

```bash
# from the travel-planner folder
(cd backend && env -u DATA_DIR DATA_DIR=$(mktemp -d) python3 -m pytest -q)
ruff check backend/ && ruff format --check backend/
(cd frontend && npm test && npx eslint src/ --max-warnings 0 && npm run build)
(cd ../travel-planner-android && ./gradlew spotlessCheck detekt lintLocalDebug testLocalDebugUnitTest \
    assembleLocalDebug assembleProdRelease :build-logic:convention:test)
mkdocs build --strict
```

A package is done when:

- [ ] its named tests exist, failed first and now pass, and the whole suite passes;
- [ ] tests changed on purpose are listed in the pull request, each with a reason;
- [ ] old backend with new client, and new backend with old client, were both tried;
- [ ] web and Android show the same words, in seven languages, at phone width;
- [ ] `docs/Feature-Parity.md`, `docs/Verification-Badges.md`, `docs/Configuration.md` and this page are updated;
- [ ] a reviewer who has not seen the work has tried to break it.

**Turning it off.** Steps 1, 1b and later: set the step's switch to `false`. Step 0a has no switch: revert the pull request.

### 19.9 Inputs most likely to cause trouble

| Input | Expected behaviour | Package |
|---|---|---|
| Landing after midnight, plan starts the day before | Typed stops on the day before are flagged; slots of unknown kind are only noted as unchecked | 1-3 |
| Itinerary written in Hindi or Chinese | `kind` drives the logic, never the text; ids use a CRC-32 when a name has no Latin letters | 1-3 |
| Traveller moved or renamed stops, then pressed Re-check | The edited plan is checked, not the original | 1-4 |
| Template itinerary after a timeout (no `kind`, no positions) | No high findings | 1-3 |
| Older Android app with the new backend | Shows its old words, no number, no crash | 0a |
| A price written as text ("about $40"), or negative | The line is unknown; nothing is counted as 0 | 1b-2 |
| A free activity (`price_usd: 0`) | Known and free; it is not "missing" | 1b-2 |
| Children and infants in the party | AI-written fares and tickets are counted at the full price for everyone, and the assumption `children_full_price` says so; a live fare is already the party's total | 1b-2 |
| A budget of 0 or none | No budget verdict | 1b-2 |
| A carbon target below the floor | `reachable: false`; no levers are suggested | 1b-3 |
| A diet changed between the old and the new carbon request | `not_higher` compares like with like only when the diet is the same; otherwise the client sends no `previous_total_kg` | 1b-5 |
| A re-plan that returns the same plan | `not_higher` is true, the target is "not met", and the traveller is told so | 1b-3 |
| A live fare stored as 0 | Unknown, not free | 1b-2 |
| A multi-city trip with one picked hotel | The hotel line is unknown (`multi_city`); it is not multiplied by the whole trip's nights | 1b-2 |
| An agent finding that claims `origin: "engine"` | The claim is deleted before merging | 1b-4 |
| The engine fails during a re-plan | Every `requested` state is `unknown`; nothing reads as honoured | 1b-4 |
| A client older than step 1 with the checker on | Shows engine findings by their English `title` and `detail`; ignores `certainty`, `unchecked`, `slack`, `requested` | 1-5, 1b-5 |

## 20. Glossary

- **Adaptive greedy selection** — repeatedly making the most useful next check.
- **Aho-Corasick, interval tree, MinHash, locality-sensitive hashing, compressed sparse row, Merkle-DAG** —
  ways to store or search large data quickly (section 12). O(…) says how the work grows with size.
- **Automaton** — a simple machine that reads a sequence step by step and accepts or rejects it.
- **Basis** — what a label or a number rests on. For labels: a named source or a reference table. For numbers:
  agent-written, estimate, factor, published or observed (F19).
- **Belief propagation** — passing doubt or support between linked items.
- **Bellman-Ford, Floyd-Warshall** — classic methods that test and tighten a network of time rules.
- **Bitemporal** — keeping two dates for a fact: when it is true, and when we read it (3.2).
- **Certainty** — on a finding: "clashes" when sourced facts prove it, "may clash" when an estimate is involved.
- **Certificate** — a small piece of evidence that lets anyone re-check a verdict (F1).
- **CO₂e** — carbon dioxide equivalent: all greenhouse gases counted as the amount of CO₂ that would warm the
  planet as much.
- **Confidence sequence** — a running range for a rate that stays valid however often it is checked (F15).
- **Conformal risk control** — setting a bar from known cases so errors stay under a limit on average.
- **Contract** — a promise made by a re-plan, written as a test on the new plan (F21).
- **Copy detection** — spotting sources that repeat each other.
- **Counterexample-guided synthesis** — each new version must avoid the exact problem found in the last.
- **Datalog** — a small language for if-then rules.
- **Dempster-Shafer theory** — combining evidence while keeping "unknown" apart from "conflict".
- **DESNZ** — the UK Department for Energy Security and Net Zero, which publishes the emission factors the
  calculator uses.
- **Dominated plan, Pareto set** — a plan that another matches or beats on every count and beats on at least
  one; the plans left when those are removed (F20).
- **Dynamic controllability** — whether a plan can still succeed by adjusting as delays happen.
- **Engine** — the rule-based checks of steps 1 and 1b, as opposed to the reviewing agent.
- **Exchangeable** — drawn in the same way, so that order does not matter (F15).
- **Finding** — one problem a check or the reviewing agent reports, with a reason and a suggested fix.
- **First-order rule** — a rule about all things of a kind, such as "every museum visit".
- **Floor** — the lowest footprint a category can reach with the changes the calculator can measure.
- **Forward pass** — one walk through a day, working out the earliest time for each stop (F2).
- **Grounding** — matching an item to a real, known place.
- **Guarded quantity** — a number with a range, a unit and a basis, which cannot be added to a different unit
  (F19).
- **Guesser, Checker, Fixer** — the agents that write the plan; the rule-based system that tests it; whatever repairs it (section 2).
- **Hitting set** — a set that takes at least one member from every conflict (F7).
- **Isotonic regression** — adjusting scores so that higher ones really are right more often (step 6b).
- **Iterated local search** — improving a plan by small changes and occasional shakes.
- **Key fact** — the one fact a label speaks for (section 5).
- **Knapsack problem** — choosing items of the highest total value within a limit (F20).
- **Law, wish, hint** — a rule that can never be broken; a rule the traveller set and may release; a preference
  that only changes a score (6.1).
- **Lead** — a finding from the reviewing agent, before a rule-based check has looked at it (11.13).
- **Ledger** — the running account of one of the three things a trip spends: time, money, carbon (3.1).
- **Lever** — one change to a trip, with its measured effect in minutes, dollars and kilograms (11.11).
- **LLM-Modulo** — a design in which a language model proposes and outside checkers accept or reject (section 2).
- **Marginal probability** — the chance one item is right, given everything else.
- **Markov chain** — a model of step-by-step chance.
- **Markov Decision Process** — a framework for choosing actions under uncertainty.
- **Markov Logic Network** — logical rules with strengths.
- **MaxSAT, MaxSMT** — breaking the cheapest set of wishes while keeping every law (F6, F9).
- **Metamorphic, property-based testing** — testing general laws on many generated inputs (F18).
- **Minimal conflict, minimal correction** — a clash or a fix with nothing unnecessary in it.
- **Model checking** — exploring every state of a system to prove a rule (F5, F18).
- **Monte-Carlo Tree Search** — exploring many options by sampling the promising ones.
- **Neuro-symbolic** — combining neural networks with logic.
- **Orienteering problem** — choosing and ordering stops to gain the most in limited time.
- **Personalized PageRank** — ranking things by how closely they link to a starting point.
- **Planted error** — a mistake put into a test trip on purpose, to see whether a check finds it (section 15).
- **Probabilistic graphical model, Markov random field** — a network of linked likelihoods.
- **Probabilistic Soft Logic** — rules with strengths whose statements can be partly true (F9).
- **Provenance** — the record of where a fact came from.
- **Re-plan, revision** — a re-plan is a new search the traveller asks for; a revision is a rewrite the app
  makes by itself during a search.
- **Reviewing agent** — the stress-test agent behind the Trip Health Check, also called Trip Optimization.
- **Semantic entropy** — how much repeated answers differ in meaning.
- **Shape rule** — a test that every fact of a kind has the fields it must have (3.3).
- **Shortfall** — how many minutes a stop misses a deadline by.
- **Simple Temporal Network** — a set of "at least" and "at most" rules between times.
- **Slack** — spare time before something breaks.
- **SMT solver (z3)** — a general tool for mixed logic and arithmetic.
- **Temporal logic over finite traces** — "always", "never" and "eventually" rules about a sequence that
  ends.
- **Travel Impact Model** — Google's published per-flight emission figures.
- **Trip Knowledge Graph** — the trip as things joined by relationships.
- **Trust** (of a finding) — the time engine's own scale for how sure a limit is; F19 maps it to the basis of numbers.
- **Union-Find** — a quick way to merge groups.
- **Whittle index** — a priority rule for things that change while nobody looks.
- **Witness** — an independent source; copies of one source count as one witness (11.2).

## 21. References

1. McConnell, Mehlhorn, Näher & Schweitzer, *Certifying Algorithms*, Computer Science Review 5(2), 2011
2. Necula, *Proof-Carrying Code*, POPL 1997
3. Dechter, Meiri & Pearl, *Temporal Constraint Networks*, Artificial Intelligence 49, 1991
4. Cotton & Maler, *Fast and Flexible Difference Constraint Propagation for DPLL(T)*, SAT 2006
5. Vidal & Fargier, *Handling Contingency in Temporal Constraint Networks: From Consistency to Controllabilities*, Journal of Experimental and Theoretical Artificial Intelligence 11(1), 1999
6. Morris, Muscettola & Vidal, *Dynamic Control of Plans with Temporal Uncertainty*, IJCAI 2001
7. Morris, *Dynamic Controllability and Dispatchability Relationships*, CPAIOR 2014
8. Allen, *Maintaining Knowledge about Temporal Intervals*, Communications of the ACM 26(11), 1983
9. Ceri, Gottlob & Tanca, *What You Always Wanted to Know About Datalog (And Never Dared to Ask)*, IEEE Transactions on Knowledge and Data Engineering 1(1), 1989
10. Green, Karvounarakis & Tannen, *Provenance Semirings*, PODS 2007
11. Gelfond & Lifschitz, *The Stable Model Semantics for Logic Programming*, ICLP/SLP 1988
12. Pnueli, *The Temporal Logic of Programs*, FOCS 1977
13. De Giacomo & Vardi, *Linear Temporal Logic and Linear Dynamic Logic on Finite Traces*, IJCAI 2013
14. Leucker & Schallhart, *A Brief Account of Runtime Verification*, Journal of Logic and Algebraic Programming 78(5), 2009
15. Bauer, Leucker & Schallhart, *Runtime Verification for LTL and TLTL*, ACM Transactions on Software Engineering and Methodology 20(4), 2011
16. Clarke & Emerson, *Design and Synthesis of Synchronization Skeletons Using Branching Time Temporal Logic*, Logic of Programs 1981
17. Clarke, Grumberg & Peled, *Model Checking*, MIT Press, 1999
18. Nieuwenhuis, Oliveras & Tinelli, *Solving SAT and SAT Modulo Theories: From an Abstract Davis–Putnam–Logemann–Loveland Procedure to DPLL(T)*, Journal of the ACM 53(6), 2006
19. de Moura & Bjørner, *Z3: An Efficient SMT Solver*, TACAS 2008
20. Bjørner, Phan & Fleckenstein, *νZ – An Optimizing SMT Solver*, TACAS 2015
21. Reiter, *A Theory of Diagnosis from First Principles*, Artificial Intelligence 32(1), 1987
22. Liffiton & Sakallah, *Algorithms for Computing Minimal Unsatisfiable Subsets of Constraints*, Journal of Automated Reasoning 40(1), 2008
23. Junker, *QuickXplain: Preferred Explanations and Relaxations for Over-Constrained Problems*, AAAI 2004
24. Solar-Lezama, Tancau, Bodík, Seshia & Saraswat, *Combinatorial Sketching for Finite Programs*, ASPLOS 2006
25. Clarke, Grumberg, Jha, Lu & Veith, *Counterexample-Guided Abstraction Refinement for Symbolic Model Checking*, Journal of the ACM 50(5), 2003
26. Richardson & Domingos, *Markov Logic Networks*, Machine Learning 62, 2006
27. Poon & Domingos, *Sound and Efficient Inference with Probabilistic and Deterministic Dependencies*, AAAI 2006
28. Pearl, *Probabilistic Reasoning in Intelligent Systems*, Morgan Kaufmann, 1988
29. Kschischang, Frey & Loeliger, *Factor Graphs and the Sum-Product Algorithm*, IEEE Transactions on Information Theory 47(2), 2001
30. Shafer, *A Mathematical Theory of Evidence*, Princeton University Press, 1976
31. Yager, *On the Dempster-Shafer Framework and New Combination Rules*, Information Sciences 41, 1987
32. Dubois & Prade, *Representation and Combination of Uncertainty with Belief Functions and Possibility Measures*, Computational Intelligence 4(3), 1988
33. Broder, *On the Resemblance and Containment of Documents*, Compression and Complexity of Sequences 1997
34. Tarjan, *Efficiency of a Good But Not Linear Set Union Algorithm*, Journal of the ACM 22(2), 1975
35. Haveliwala, *Topic-Sensitive PageRank*, WWW 2002
36. Dong, Berti-Équille & Srivastava, *Integrating Conflicting Data: The Role of Source Dependence*, VLDB 2009
37. Farquhar, Kossen, Kuhn & Gal, *Detecting Hallucinations in Large Language Models Using Semantic Entropy*, Nature 630, 2024
38. Zadrozny & Elkan, *Transforming Classifier Scores into Accurate Multiclass Probability Estimates*, KDD 2002
39. Angelopoulos, Bates, Fisch, Lei & Schuster, *Conformal Risk Control*, ICLR 2024
40. Puterman, *Markov Decision Processes: Discrete Stochastic Dynamic Programming*, Wiley, 1994
41. Kaelbling, Littman & Cassandra, *Planning and Acting in Partially Observable Stochastic Domains*, Artificial Intelligence 101, 1998
42. Golovin & Krause, *Adaptive Submodularity: Theory and Applications in Active Learning and Stochastic Optimization*, Journal of Artificial Intelligence Research 42, 2011
43. Whittle, *Restless Bandits: Activity Allocation in a Changing World*, Journal of Applied Probability 25(A), 1988
44. Kocsis & Szepesvári, *Bandit Based Monte-Carlo Planning*, ECML 2006
45. Vansteenwegen, Souffriau & Van Oudheusden, *The Orienteering Problem: A Survey*, European Journal of Operational Research 209(1), 2011
46. Vansteenwegen, Souffriau, Vanden Berghe & Van Oudheusden, *Iterated Local Search for the Team Orienteering Problem with Time Windows*, Computers & Operations Research 36(12), 2009
47. Claessen & Hughes, *QuickCheck: A Lightweight Tool for Random Testing of Haskell Programs*, ICFP 2000
48. Chen, Cheung & Yiu, *Metamorphic Testing: A New Approach for Generating Next Test Cases*, HKUST technical report CS98-01, 1998
49. Alur & Dill, *A Theory of Timed Automata*, Theoretical Computer Science 126(2), 1994
50. Cousot & Cousot, *Abstract Interpretation: A Unified Lattice Model for Static Analysis of Programs by Construction or Approximation of Fixpoints*, POPL 1977
51. Lamport, *Specifying Systems: The TLA+ Language and Tools*, Addison-Wesley, 2002
52. Aho & Corasick, *Efficient String Matching: An Aid to Bibliographic Search*, Communications of the ACM 18(6), 1975
53. Merkle, *A Digital Signature Based on a Conventional Encryption Function*, CRYPTO 1987
54. Hao, Chen, Zhang & Fan, *Large Language Models Can Solve Real-World Planning Rigorously with Formal Verification Tools*, NAACL 2025 (section 11)
55. Bresina, Jónsson, Morris & Rajan, *Activity Planning for the Mars Exploration Rovers*, ICAPS 2005 (section 7b)
56. Bellman, *On a Routing Problem*, Quarterly of Applied Mathematics 16, 1958 (F2)
57. Floyd, *Algorithm 97: Shortest Path*, Communications of the ACM 5(6), 1962 (F2)
58. Kambhampati, Valmeekam, Guan, Verma, Stechly, Bhambri, Saldyt & Murthy, *Position: LLMs Can't Plan, But Can Help Planning in LLM-Modulo Frameworks*, ICML 2024 (PMLR 235)
59. Xie, Zhang, Chen, Zhu, Lou, Tian, Xiao & Su, *TravelPlanner: A Benchmark for Real-World Planning with Language Agents*, ICML 2024
60. Shao, Zhang, Yang, Chen and others, *ChinaTravel: An Open-Ended Travel Planning Benchmark with Compositional Constraint Validation for Language Agents*, ICLR 2026
61. Gavalas, Konstantopoulos, Mastakas & Pantziou, *A Survey on Algorithmic Approaches for Solving Tourist Trip Design Problems*, Journal of Heuristics 20(3), 2014
62. Souffriau, Vansteenwegen, Vanden Berghe & Van Oudheusden, *The Multiconstraint Team Orienteering Problem with Multiple Time Windows*, Transportation Science 47(1), 2013
63. Held & Karp, *A Dynamic Programming Approach to Sequencing Problems*, Journal of the Society for Industrial and Applied Mathematics 10(1), 1962
64. Moore, *Interval Analysis*, Prentice-Hall, 1966
65. Kennedy, *Relational Parametricity and Units of Measure*, POPL 1997
66. Bistarelli, Montanari & Rossi, *Semiring-Based Constraint Satisfaction and Optimization*, Journal of the ACM 44(2), 1997
67. Khatib, Morris, Morris & Rossi, *Temporal Constraint Reasoning With Preferences*, IJCAI 2001
68. Bach, Broecheler, Huang & Getoor, *Hinge-Loss Markov Random Fields and Probabilistic Soft Logic*, Journal of Machine Learning Research 18(109), 2017
69. Dantzig, *Discrete-Variable Extremum Problems*, Operations Research 5(2), 1957
70. Sinha & Zoltners, *The Multiple-Choice Knapsack Problem*, Operations Research 27(3), 1979
71. Haimes, Lasdon & Wismer, *On a Bicriterion Formulation of the Problems of Integrated System Identification and System Optimization*, IEEE Transactions on Systems, Man, and Cybernetics 1(3), 1971
72. Meyer, *Applying "Design by Contract"*, IEEE Computer 25(10), 1992
73. Jensen & Snodgrass, *Temporal Data Management*, IEEE Transactions on Knowledge and Data Engineering 11(1), 1999
74. Knublauch & Kontokostas (editors), *Shapes Constraint Language (SHACL)*, W3C Recommendation, 2017
75. Gibbs & Candès, *Adaptive Conformal Inference Under Distribution Shift*, NeurIPS 2021
76. Bertsimas & Sim, *The Price of Robustness*, Operations Research 52(1), 2004
77. Min, Krishna, Lyu, Lewis, Yih, Koh, Iyyer, Zettlemoyer & Hajishirzi, *FActScore: Fine-grained Atomic Evaluation of Factual Precision in Long Form Text Generation*, EMNLP 2023
78. Mohri & Hashimoto, *Language Models with Conformal Factuality Guarantees*, ICML 2024 (PMLR 235)
79. Howard, Ramdas, McAuliffe & Sekhon, *Time-Uniform, Nonparametric, Nonasymptotic Confidence Sequences*, Annals of Statistics 49(2), 2021
80. Lee and others, *The Contribution of Global Aviation to Anthropogenic Climate Forcing for 2000 to 2018*, Atmospheric Environment 244, 2021
81. ISO 14083:2023, *Greenhouse gases — Quantification and reporting of greenhouse gas emissions arising from transport chain operations*
82. Poore & Nemecek, *Reducing Food's Environmental Impacts Through Producers and Consumers*, Science 360(6392), 2018

## See also

- [Verification Badges](Verification-Badges.md): the badges shipped today
- [Carbon Footprint](Carbon-Footprint.md): the calculator that is the carbon ledger
- [Trip Planning Features](Trip-Planning-Features.md): the Budget planner, best-value package and Trip Health Check
- [Architecture](Architecture.md): the pipeline this plugs into
- [Agent System](Agent-System.md): the agents being checked
