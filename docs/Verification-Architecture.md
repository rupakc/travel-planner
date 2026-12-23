# Verification Architecture — the Trip Knowledge Graph

> Status: design / forward-looking. Today the shipped engine is the pure, evidence-only
> section labeller in `backend/app/services/verification.py`, the background multi-verifier
> in `backend/app/services/item_verification.py`, and the per-item "Verified / Official"
> badges (see `docs/Verification-Badges.md`). This page explains how those grow into one
> principled trust engine that pairs our AI agents with formal verification. Every phase in
> the [roadmap](#14-phased-roadmap) ships value on its own; nothing here is a big-bang rewrite.

## 1. Why this exists: the two weaknesses of an all-agent app

The whole app is built on a fleet of AI agents. Fourteen specialist agents run on every
search (flights, weather, hotels, activities, places to see, walking tours, events, visa,
SIM, tips, emergency card, getting around, currency, place facts), plus the itinerary agent,
the stress-test agent, the packing and pricing agents, and the chat agents. They are superb
at the hard part — reading a messy request, reasoning about what a traveller wants, and
writing a sensible plan in seconds.

But every large language model has the same two weaknesses, and we inherit them fleet-wide:

1. **Non-determinism.** Ask the same question twice and you can get two different answers.
   The same search can produce a slightly different hotel list, a different opening time, a
   different order of days. Good for creativity; bad for a number a traveller is about to
   trust.
2. **Hallucination.** A model will state a wrong fact with total confidence — a museum that
   closed years ago, a temple placed in the wrong city, a price that was never real, a visa
   rule that does not apply. Nothing in the model itself flags this; the sentence reads just
   as fluently as a true one.

We already push back on both: `BaseAgent.execute` retries up to four times, forces strict
JSON, has three JSON-recovery strategies, and the itinerary goes through an adversarial
"stress-test then revise" loop. Prices, links and official facts are kept honest by rules
that refuse to invent data. This document is the next step: a single, deterministic
**verifier** that sits underneath the whole agent fleet and checks its work the same way,
every time.

## 2. The core principle: separate the Guesser from the Checker

> **Let the agents guess. Let a separate, deterministic system check.**

This is the oldest trick in reliable computing: the part that is creative and fallible (the
agents) is kept apart from the part that is rigorous and repeatable (the checker). It has a
formal name — a **neuro-symbolic** design, "neuro" for the neural-network agents and
"symbolic" for the logic-and-math checker — but the idea is simple:

- The **agents** are the *Guesser*. They produce a rich, human-feeling plan. They are allowed
  to be imperfect, because they are never the last word.
- The **verifier** is the *Checker*. Given the same plan, it always reaches the same verdict.
  It can prove that two parts of a plan contradict each other, that an activity sits in the
  wrong city, or that a day's schedule is physically impossible — and it can say exactly why.
- A **repair loop** is the *Fixer*. When the Checker finds a problem, it hands the exact
  conflict back to the agents as a precise instruction to fix, and the plan is checked again.

The Checker can never *invent* truth — only an outside source can confirm a hotel is real —
but it can catch contradictions reliably, given trustworthy facts, and it gives the same verdict
for the same evidence. That limits both weaknesses; section 9 says how far.

Everything the Checker reasons about lives in one shared picture of the trip, the **Trip
Knowledge Graph**.

## 3. The shared picture: the Trip Knowledge Graph

Before any checking happens, we assemble one structured picture of the whole trip — the
**Trip Knowledge Graph** (TKG). "Graph" here just means dots joined by lines: the dots are
the things in the trip, the lines are how they relate.

- **Dots (things):** the traveller, the destination, each city and neighbourhood, each hotel,
  flight, activity, place to see, event, and each day and time-slot of the itinerary.
- **Lines (relationships):** "this activity is located in that city", "this slot comes before
  that one", "this hotel costs this much", "this place is reachable from that one in 20
  minutes", "this fact was confirmed by that source".

The graph is not new data — it reuses what the app already holds: the place database
(`places`, `features`, `admin1`, with GeoNames identifiers), the itinerary's day-and-slot
layout, and the trip request (budget, travellers, dates, nationality, interests). Building
this picture first is what lets every checker below reason about the plan as a whole instead
of one isolated sentence at a time.

## 4. How the Checker plugs into the real agent pipeline

The app runs agents in three phases (`backend/app/agents/orchestrator.py`). The verifier
attaches to each without changing how the agents work:

- **Phase 0 — instant static answers.** Curated tables already give trustworthy starting
  answers for visa, SIM, tips, getting-around, currency and the emergency card. These are the
  Checker's *reference facts*: curated and useful for comparison, but able to go out of date.
  They only vouch for text that actually comes from them. The SIM, tips and getting-around
  agents write fresh text in Phase 1 without seeing these tables (see section 16).
- **Phase 1 — fourteen specialists in parallel.** As each agent returns, its section is
  checked and streamed with a trust verdict. Today that verdict comes from evidence already in
  hand (a live fare flag, a confirmed link, an official source). The new engine adds the
  deterministic checks below, still with no new network call in the hot path.
- **Phase 2 — the itinerary and the adversarial loop.** The itinerary agent builds the
  day-by-day plan; then the stress-test agent audits it and the itinerary agent revises, at
  most twice, keeping a revision only if it is strictly better. **This loop is already a
  Guesser-and-Fixer loop** — we simply give the stress-test step a formal Checker so its
  findings become exact and provable instead of heuristic.

So nothing is torn out. The verifier rides along the existing phases and turns the existing
adversarial loop into a rigorous one. And because sections arrive over the stream one at a
time, the checker is **incremental**: when a late section lands (hotels after activities, say),
only the affected part of the time network is re-solved — an incremental Bellman-Ford pass —
never the whole plan from scratch, so the checker is online with the stream instead of
blocking it.

## 5. The one idea that unifies all the checking methods

This design draws on many formal methods — first-order logic, temporal logic, Markov
chains and random fields, probabilistic graphical models, automata, theorem proving. They
look like a zoo. One observation tames them:

> **A hard rule is just a soft rule whose weight is infinite.**

Picture every rule about a good trip as a statement with a *strength* — one continuous dial
that runs from a law of reality down to a faint hint:

```
strength = ∞  (infinite)   a law of reality     a venue cannot be visited while it is closed
strength ≈ 8.0 (high)      a near-certain rule  a flight that lands after the first activity is wrong
strength ≈ 2.0 (medium)    a soft preference    an activity far from the day's other stops is likely misplaced
strength ≈ 0.4 (low)       a gentle hint        one good web result slightly supports that a place is real
```

The finite numbers are illustrations, not measurements. Real strengths must be learned from
outcomes (phase 6).

Write all of them in one place, each with a strength, and you get a single **weighted
first-order rule-book over the Trip Knowledge Graph**. The infinite-strength rules are plain
logic, checked by fast, exact tools (the time network, the rule engine, the automaton, the
solver). The finite-strength rules are checked by probability. The two stop being rival
techniques: the exact solvers are simply **the fast path for the infinite-strength fragment**
and probability handles the rest — **they compose instead of competing.**

This is exactly what a **Markov Logic Network** is: first-order logic rules plus strengths,
which together describe a **probabilistic graphical model** (a network of linked likelihoods).
Read that way, each item's **confidence is its marginal probability** of being trustworthy in
the rule-book, and its **explanation is the set of highest-strength rules it violates** — a
precise "why", never a bare "AI-generated".

The infinite-strength rules are the backbone:

```
venue is closed on the slot's day  ⇒  the visit is impossible             (time + opening hours)
hotel check-in time  ≤  first time the hotel is used in the plan          (ordering)
Σ(price × number of units needed)  ≤  budget                              (arithmetic)
visa processing time  ≤  days from today to departure                     (rule)
every must-include place eventually appears in the plan                   (structure)
```

Three cautions make this safe to build:

- **Not all of these are laws of reality.** A closed door is. A budget and a must-include list
  are the traveller's wishes: breaking one means "ask", not "impossible".
- **Units matter.** A hotel is priced per room and per night, a ticket per person, a taxi per
  ride. Multiplying every price by the number of travellers would be wrong.
- **The rules need no network, but their facts do.** A proof built on an invented opening time
  is an invented proof. Section 11.1 deals with this.

If two infinite-strength rules contradict each other, no possible plan satisfies the rule-book
and the probabilities are undefined. So the exact checks always run first, conflicts are
repaired or reported, and only then are the finite-strength rules weighed.

## 6. The checkers, in plain language (then by their proper name)

Each checker turns part of the rule-book into a verdict, and — crucially — each explains
itself, so a failure becomes a sentence a traveller understands instead of "AI-generated".

**a. "Is this thing real and in the right place?" — grounding and relevance.**
Every city is matched to our place database, and every venue's position is compared with the
city it is meant to be in. A temple 370 km from the day's other stops is flagged: the
right-sounding name in the wrong city. Two limits are important. Our database holds towns,
islands, parks and mountains, not museums, hotels or restaurants, so venues need an outside
source such as Wikidata. And today's slot coordinates are written by the agent, so they cannot
be used to check the agent. The method is a simple parent lookup (city → region → country) plus
distance. **Personalized PageRank** can later rank how related an item is to the trip.

**b. "Does the day physically work?" — time and travel.**
A day has a shape in time: you land, you transfer, a place is open only certain hours, one
stop follows another with travel time in between. Write each of these as a simple
"A must be at least N minutes before B" rule and the whole day becomes a small network of
time constraints. A fast classic algorithm (**Bellman-Ford**, which finds negative cycles in
a graph) decides whether the day is possible at all, and if not, it hands back the exact
loop of rules that clash — "you arrive 17:40, the museum shuts 17:00". The proper name is a
**Simple Temporal Network**; adding the fact that flights and opening times can slip within
bounds makes it a **Simple Temporal Network with Uncertainty**, and checking it survives the
worst case is called **dynamic controllability** — i.e. "does this plan still work if things
run late?" (NASA's MAPGEN tool
used constraint-based planning and temporal reasoning to help build the Mars rovers' daily plans.)

**c. "Do the trip's rules hold?" — logical rules.**
Some truths are plain if-then rules: a visa needs so many days' lead time before departure; a
child-only activity does not suit this traveller; an event's date must fall inside the trip.
These are checked by a tiny rule engine (**Datalog**, a decades-old, provably terminating
logic language) that also produces the chain of reasoning behind each verdict, for free.

**d. "Is the overall plan well-formed?" — structure.**
A finished plan has a shape: a "ready" trip must have a flight; no two activities may overlap;
every must-see place must actually appear. These "always / never / eventually" rules over the
sequence of days are **temporal logic over a finite trace**, which converts into a simple
**state machine** (a **deterministic finite automaton**) that reads the plan day by day and
rejects it at the exact step something breaks.

**e. "The catch-all prover." — satisfiability modulo theories.**
Anything left over — awkward budget arithmetic with per-traveller scaling and conditional
discounts, mixed number-and-yes/no constraints — goes to a general mathematical solver
(**z3**, an **SMT solver**: "satisfiability modulo theories"). It runs offline, needs no
network, and when something cannot hold it returns a set of clashing rules. That set is not
guaranteed to be the smallest, so we shrink it before showing it (section 11.7). The solver is a
native library, and its memory use must be measured first: the app container is capped at 550 MB.

**f. Real-time existence checks — the web.**
None of the above can confirm a hotel *exists*; only the outside world can. We already do this
with keyless **DuckDuckGo** search as the primary verifier (paid search only as a fallback),
cross-checked by links and reference tables. The formal checkers handle consistency; the web
checker handles existence. They are complementary, never a substitute for each other.

## 7. Combining the verdicts into one honest score

We now have several opinions about each item: is it real, does it fit the day, does it obey
the rules, did the web confirm it. These must become one number the traveller sees.

Simple averaging is wrong, because it blurs two very different situations: "we have no
evidence yet" and "our sources disagree". So we combine the verdicts on a shared network of
likelihoods (a **factor graph**, solved by **belief propagation** — each item's trust is
nudged up or down by its neighbours' trust, so a disproved flight drags down the day built on
it). On graphs with loops this is an approximation that may not settle, so it needs a step limit
and a fallback. When only two or three sources have spoken, we use a lighter method built
for exactly the "unknown versus conflicting" distinction (**Dempster-Shafer** evidence
theory, with a conflict-aware combination rule such as Yager's or Dubois-Prade's, not naïve
Dempster — which misbehaves when sources sharply disagree).

The output keeps the same shape the app already shows — a confidence from 0 to 1 and a short
label — but it becomes a real, explainable likelihood instead of a hand-tuned fraction, and it
distinguishes "not yet checked", "confirmed", "estimated" and "sources disagree".

## 8. Deciding what to check, and how to fix it — the smart control layer

Two decisions are not about *what is true* but about *what to do next*. Both are naturally
framed as a **Markov Decision Process** — the mathematics of choosing actions, under
uncertainty and a budget, to get the best expected outcome:

- **What to verify next.** We have seconds and a limited web-search budget but dozens of
  claims. Instead of checking round-robin, treat each claim as competing for the next check
  and spend it where it most reduces doubt per second. An unchecked claim does not change while
  it waits, so the simple greedy rule in section 11.8 fits one search. The **Whittle index**, for
  "restless" problems where things change while you look away, fits a different job: deciding
  which *saved* trips to re-check over weeks, as opening hours and prices drift.
- **How to repair.** The stress-test-and-revise loop becomes a search over small edits (swap,
  move, drop a stop). The Checker's exact counterexample becomes the **"must fix this"**
  constraint, and among plans that satisfy it the search prefers the highest trust and the least
  disruption. The proper name is **counterexample-guided synthesis**. (Its better-known cousin
  CEGAR refines a *model* of a system; here we refine the *plan*.) **Monte-Carlo Tree Search** is
  one way to explore edits, but a day has only a handful of stops, so the route solver in section
  11.5 comes first and tree search is kept for cases it cannot handle.

Where do **Markov chains** fit? Two places.
First, the belief-propagation network above is a **Markov random field** (a Markov chain's
graph-shaped cousin): each item's trust depends only on its neighbours in the graph. Second,
the "how late might things run" robustness check is a short Markov process over possible
delays. We use them where they earn their place, not as decoration.

## 9. How this directly cures the two weaknesses

Tying it back to Section 1, concretely:

- **Against non-determinism:** given the same plan *and the same saved evidence*, the Checker
  returns the same verdict. Two things would break that promise: web results that change between
  runs, and a cut-off measured in seconds. So evidence is saved with each verdict, limits are
  counted in steps, and any random search uses a fixed seed.
- **Against hallucination:** many invented items break something checkable: wrong city,
  impossible day, broken rule, no source. **Not all do.** An invented restaurant on the right
  street, at a sensible hour and price, passes every logic check. Only outside evidence catches
  it, so an item without evidence is labelled unconfirmed however well it fits.

## 10. Self-critical review: what this does *not* do, and the risks

This matters as much as the design, so it is stated plainly:

- **Consistency is not truth.** The formal checkers can prove a plan is *self-consistent and
  rule-abiding*; they cannot prove a hotel *exists* or a price is *current*. Only an external
  source can. The engine must never promote a merely-consistent claim to "Verified" — that
  would be a confident lie, the very thing we are fighting. Consistency can *refute* or
  *support*, never *confirm existence*.
- **Garbage rules, garbage verdicts.** The soft-rule strengths must be learned from real
  outcomes or set conservatively; a badly chosen strength quietly biases trust. Until we have
  learned them from telemetry, we keep soft rules few and modest and let the hard,
  infinite-strength rules dominate.
- **It can be slow if we are careless.** The general solver and the belief network are the
  only steps that can blow the time budget. They stay behind an anytime cut-off (return the
  best answer so far when the clock runs out) and the existing `ITEM_VERIFICATION_ENABLED`
  kill switch. The cheap checks (grounding, time network, rules) run first and almost always
  finish.
- **False confidence is worse than no badge.** A wrong "Verified" is more damaging than an
  honest "not checked". When the checkers and the web disagree, we show "sources disagree",
  not a number that hides the doubt.
- **It adds real complexity.** This is why the roadmap is strictly incremental: each phase is
  useful alone, and we do not build the probabilistic fusion before there are several real
  signals worth fusing.
- **The agents are still essential.** None of this replaces the reasoning agents; it disciplines
  them. The creativity, taste and language that make a plan feel human come from the fleet.
  The Checker only makes that output trustworthy.

## 11. Eight foundational algorithms worth building on

These were chosen by one test: does it close a hole in the design above, in a way a traveller
would feel? None was invented here; each comes from published research. What would be distinctive
is combining them in one live travel product. Pairing a language model with a solver for travel
is itself established: researchers at MIT and the MIT-IBM Watson AI Lab reported a 93.9 % success
rate on the TravelPlanner benchmark this way (Hao et al., 2025).

### 11.1 Proofs that remember where their facts came from

*Provenance semirings.* Every fact carries a tag: official source, web page, estimate, or
"the agent said so". When the Checker combines facts, it combines the tags too. A conclusion is
then only as strong as its weakest necessary fact.

- **What the traveller sees:** "Closed on Mondays, according to the museum's own site", or
  "This may clash, but the opening time is only an estimate".
- **Why it comes first:** without it, an exact solver turns a hallucinated fact into a confident
  proof. The same tags also show which verdicts to redo when one fact changes.

### 11.2 Counting independent witnesses, not echoes

*Copy detection in truth discovery.* Ten travel blogs repeating one mistake are one witness.
The method looks for shared errors and near-identical wording, then discounts sources that
appear to copy each other.

- **Why it matters here:** our rule asks for two passing checks, one of them not the AI. An AI
  that learned from the same page the search returns is not a second witness.
- **Limit:** the full statistical method needs many sources with overlapping claims. Start with
  same owner, same text, same upstream listing.

### 11.3 Using the agents' inconsistency as a lie detector

*Semantic entropy.* Ask a model the same factual question several times. If the *meaning* of the
answers scatters, it is probably making the answer up. This turns our first weakness,
non-determinism, into a detector for the second. Our answers are structured data, so comparing
meaning is often just comparing fields.

- **Limit:** it finds *arbitrary* errors only. A model that is wrong the same way every time looks
  certain. Agreement is never evidence for "Verified"; disagreement is a reason to check. Each
  question costs several calls, so use it only for claims that matter and lack a source.

### 11.4 A badge with a measured error rate

*Conformal risk control.* Take a set of past claims whose truth we know. Choose the badge
threshold so that the expected share of items that are *badged and wrong* stays below a chosen
limit, such as 5 %. The guarantee needs no assumption about how the score was made.

- **What the traveller gets:** a badge we can back with a number, published openly.
- **Limits:** the known claims must resemble the new ones, so it is redone when agents or sources
  change. A 5 % limit needs at least 19 known claims even with no errors among them, and hundreds
  to be useful. The limit covers all items, not only badged ones, so the error rate among badges
  must be reported beside it.

### 11.5 Agents choose the places, a solver builds the day

*The team orienteering problem with time windows.* This is the standard mathematical form of
trip design: each place has a value, a visit length and opening times; each day has limited
hours; find the routes that collect the most value. *Iterated local search* finds good answers
quickly by repeatedly inserting stops and shaking the plan.

- **How the work splits:** the agent supplies taste (what is worth seeing, how much, and why);
  the solver supplies order and timing. Overlaps and impossible transfers then cannot occur,
  given correct inputs, instead of being caught afterwards.
- **Limits:** good, not provably best, routes. And the most efficient day is not the nicest one,
  so pace, meals and rest must be part of the value.

### 11.6 Breathing room: how late can you run?

*Slack in a time network.* The network that proves a day possible also gives the spare minutes
at every stop.

- **What the traveller sees:** "This day survives a 35-minute delay. The tight spot is the
  ferry." On the road: "Leave by 14:10 to keep everything".
- **Limit:** it is only as good as the travel times, which are estimates today and must be
  labelled so.

### 11.7 The smallest changes that would fix it

*Minimal conflicts and minimal corrections.* When wishes clash, find the smallest groups that
cannot hold together, and the smallest changes that free them. Then let the traveller choose.

- **What the traveller sees:** "These three wishes don't fit together. Drop the day trip, add
  $140, or start at 8:00?"
- **Why it matters:** a budget or a must-see is the traveller's to give up, not ours. The number
  of possible fixes can explode, so show at most three.

### 11.8 Spending each check where it matters most

*Adaptive greedy selection.* Make the check with the best expected value per second, look at the
result, choose again. When each extra check helps less than the last ("adaptive submodularity"),
this simple rule is provably close to the best possible plan.

- **Weigh by harm, not only doubt:** a wrong visa rule can ruin a trip; a wrong café cannot.
  Visa, emergency and medical facts go first.
- **Limit:** the guarantee holds only if that diminishing-returns property does, which we would
  have to show for our scoring.

### Considered and set aside

| Idea | Why not now |
|---|---|
| Union-Find to test "same region" | Wrong tool: Tokyo and Kyoto are both joined to Japan, so they land in one group. A parent lookup plus distance is correct. |
| Whittle index inside one search | Claims do not change while they wait. Kept for re-checking saved trips. |
| Monte-Carlo Tree Search first | Days are small; the route solver is simpler and faster to trust. |
| Full Markov Logic from the start | Needs learned strengths, and we have no outcome data yet. |

## 12. The data structures underneath (for implementers)

| Concern | Structure | Why / cost |
|---|---|---|
| The shared picture | property graph, compressed-sparse-row (CSR) adjacency | cache-friendly, cheap to hash |
| "In the destination's region?" | parent lookup + distance | constant time |
| Merging duplicates of one place | Union-Find (disjoint sets) | near-constant time, O(α(n)) |
| Slot overlap, opening-hours fit | interval tree | O(log n + k), not O(n²) |
| Matching the same place across sources | MinHash + locality-sensitive hashing (LSH) | robust to spelling/accents |
| Scanning for "closed / cancelled" wording | Aho-Corasick automaton | all patterns in one pass, O(n + m + z) |
| Skipping unchanged sub-plans | Merkle-DAG content hashing | re-check only what changed |

These pay off at scale. One trip has tens of items and a few stops a day, so version one should
use plain lists and dictionaries, and add a structure from this table only when a measurement
shows the need.

## 13. Cost and time budget

The times below are expectations for one trip, **not measurements**. Each phase must record real
timings on the production machine before it ships.

| Step | Method | Cost | Typical time |
|---|---|---|---|
| Grounding | parent lookup + distance | constant per item | < 1 ms |
| Slot / hours overlap | interval tree | O(n log n) | < 1 ms |
| Trip rules | Datalog fixpoint | polynomial | few ms |
| Time feasibility | Bellman-Ford network | O(V·E) | few ms |
| Tightest schedule | Floyd-Warshall | O(V³), few slots | few ms |
| Structure | finite-trace automaton | O(trace length × machine size) | ms |
| Relevance | Personalized PageRank | O(iterations × edges) | ms |
| Leftover arithmetic | z3 solver | can be exponential; needs a limit | tens–hundreds ms |
| Combining verdicts | belief propagation | O(iterations × factors) | tens ms |

If these hold, every step before the general solver is a few milliseconds and the solver runs
only on the leftover.

## 14. Phased roadmap

| Phase | Deliverable | Needs | What the traveller gains |
|---|---|---|---|
| 0 | **Trusted facts.** Opening hours, venue positions and visit lengths, each tagged with its source (11.1); badge wording that matches the evidence (section 16) | — | honest labels |
| 1 | **Time engine** (`services/consistency.py`): arrival, overlaps, travel time and breathing room (11.6), feeding the stress-test "must fix" loop; opening hours wherever phase 0 has them | parts of 0 | impossible days caught, with the reason |
| 2 | Trip Knowledge Graph, wrong-city check, independent-witness counting (11.2) | 0 | no more "right name, wrong city" |
| 3 | Trip rules and structure checks; smallest fixes (11.7) | 1–2 | a clear choice when wishes clash |
| 4 | Route solver (11.5) proposing days beside the agent's, compared before it replaces anything | 1–2 | better-paced days |
| 5 | Harm-weighted checking (11.8); disagreement sampling (11.3) | 2 | the riskiest facts checked first |
| 6 | Outcome collection, then the measured badge (11.4), learned strengths and the weighted rule-book; score calibrated by isotonic regression, unreliable verifiers down-weighted | real outcomes | a badge with a published error rate |

**Phase 0 comes first.** The app stores no opening hours today, and slots are only "morning",
"afternoon" or "evening" with positions written by the agent. The time engine can start on flight
arrivals, overlaps and rough travel times, but its results stay labelled as estimates until the
facts behind them have sources.

**Phase 6 needs outcomes we do not collect.** Telemetry records clicks, not whether a place was
open. The smallest honest start is one optional question after a visit: "Was it open and as
described?"

Every phase ships to web and Android together, behind a switch, and is judged by one question:
did fewer travellers meet a wrong fact?

## 15. A worked example

The venues and times here are invented for illustration.

Plan: Tokyo, Day 1. The flight lands at 15:50. Then "Harbour Museum" at 16:40 (closes 17:00), and
at 17:30 a temple the agent placed in Tokyo but which is in Kyoto.

1. **Facts and their sources:** the closing time comes from the museum's own site. The 90-minute
   airport transfer is an estimate, and stays tagged as one.
2. **Place check:** the temple's independently sourced position is far outside Tokyo → "wrong city".
3. **Time network:** 15:50 + 90 minutes = 17:20, after the 17:00 close. The museum cannot fit. The
   verdict inherits the "estimate" tag from the transfer time.
4. **Combining:** the museum stays confirmed as a *place*; its *time slot* is refuted.
5. **Repair:** the smallest change that clears both problems is to move the museum to Day 2 and
   drop the temple. If the temple was a must-see, the traveller is asked instead.
6. **What the traveller sees:** "We moved Harbour Museum to Day 2: with a transfer of about 90
   minutes you'd arrive after it closes at 17:00. We also removed a temple that is in Kyoto, not
   Tokyo."

## 16. Known gaps in the shipped product

- **SIM, tips and getting-around can show "Verified" on text the AI wrote.** Since PR #295 these
  sections keep the label "Verified — from our curated reference data" after the AI version
  replaces the curated one. Those agents do not receive the curated tables, so the label is not
  supported by evidence. The same applies to currency when no published rate is present. The
  constitution forbids this; it should be corrected before anything else here is built.
- **"Two independent checks" may not be independent** (11.2).
- **No opening hours, sourced venue positions or outcome data** (phases 0 and 6).

## 17. Glossary (plain meaning first)

- **Neuro-symbolic** — pairing neural-network agents (the guesser) with a logic-and-math
  checker (the verifier).
- **Trip Knowledge Graph** — one structured picture of the trip: things joined by their
  relationships.
- **Grounding** — matching a plan item to a real, known place.
- **Simple Temporal Network** — a day written as "A must be N minutes before B" rules; checked
  for whether it is possible at all.
- **Datalog** — a small, always-terminating logic language for if-then rules.
- **Finite-trace temporal logic / automaton** — "always / never / eventually" rules over the
  sequence of days, checked by a simple state machine.
- **SMT solver (z3)** — a general offline math/logic prover that also explains what clashes.
- **Markov Logic Network** — rules plus strengths; the "hard rule = infinite-strength soft
  rule" idea.
- **Probabilistic graphical model / factor graph / Markov random field** — a network of linked
  likelihoods whose answers are our trust scores.
- **Belief propagation** — how trust flows between linked items in that network.
- **Dempster-Shafer theory** — a way to combine few sources that keeps "unknown" separate from
  "conflicting".
- **Marginal probability** — an item's likelihood of being trustworthy in the rule-book; the
  0–1 confidence the app shows.
- **Markov Decision Process** — the math of choosing the next action under uncertainty and a
  budget (used for "what to check next" and "how to repair").
- **Whittle index** — a priority rule for things that change while unwatched; here, saved trips
  that may need re-checking.
- **Counterexample-guided synthesis** — repairing a plan by forcing each new version to avoid the
  exact conflict found in the last one.
- **Monte-Carlo Tree Search** — exploring many possible edits by sampling the promising ones.
- **Provenance** — the record of where a fact came from, carried through every conclusion.
- **Conformal risk control** — choosing a threshold from known cases so errors stay under a limit.
- **Semantic entropy** — how much a model's answers differ in meaning when asked repeatedly.
- **Orienteering problem** — choosing and ordering stops to collect the most value in limited time.
- **Isotonic regression** — the monotone calibration that turns the raw score into a true
  probability from observed outcomes.
- **Personalized PageRank** — a relevance ranking over the graph.
- **Union-Find** — a structure that answers "are these in the same group?" fast.

## 18. References

* Richardson & Domingos, *Markov Logic Networks*, Machine Learning, 2006.
* Dechter, Meiri & Pearl, *Temporal Constraint Networks*, Artificial Intelligence, 1991.
* Morris, *Dynamic Controllability of Temporal Networks with Uncertainty*, 2014.
* De Giacomo & Vardi, *Linear Temporal Logic on Finite Traces*, IJCAI 2013.
* Shafer, *A Mathematical Theory of Evidence*, 1976; Yager, *combination rules*, 1987.
* Whittle, *Restless bandits*, Journal of Applied Probability, 1988.
* de Moura & Bjørner, *Z3: An Efficient SMT Solver*, TACAS 2008.
* Hao, Chen, Zhang & Fan, *Large Language Models Can Solve Real-World Planning Rigorously with Formal Verification Tools*, NAACL 2025.
* Green, Karvounarakis & Tannen, *Provenance Semirings*, PODS 2007.
* Dong, Berti-Équille & Srivastava, *Integrating Conflicting Data: The Role of Source Dependence*, VLDB 2009.
* Farquhar, Kossen, Kuhn & Gal, *Detecting hallucinations in large language models using semantic entropy*, Nature, 2024.
* Angelopoulos et al., *Conformal Risk Control*, 2022.
* Vansteenwegen et al., *Iterated local search for the team orienteering problem with time windows*, 2009.
* Golovin & Krause, *Adaptive Submodularity*, Journal of Artificial Intelligence Research, 2011.
* Reiter, *A Theory of Diagnosis from First Principles*, Artificial Intelligence, 1987.
* Bresina et al., *Activity Planning for the Mars Exploration Rovers*, 2005.

## See also

* [Verification Badges](Verification-Badges.md) — the per-item "Verified / Official" chips shipped today.
* [Architecture](Architecture.md) — the three-phase orchestrator this plugs into.
* [Agent System](Agent-System.md) — the agent fleet whose output is verified.
* [Carbon Footprint](Carbon-Footprint.md) — a sibling pure, deterministic engine.
