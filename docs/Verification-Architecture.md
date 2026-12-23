# Verification Architecture — the Trip Knowledge Graph

> Status: design / forward-looking. Today the shipped engine is the pure, evidence-only
> section labeller in `backend/app/services/verification.py`, the background multi-verifier
> in `backend/app/services/item_verification.py`, and the per-item "Verified / Official"
> badges (see `docs/Verification-Badges.md`). This page explains how those grow into one
> principled trust engine that pairs our AI agents with formal verification. Every phase in
> the [roadmap](#13-phased-roadmap) ships value on its own; nothing here is a big-bang rewrite.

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
but it can *catch contradictions and nonsense* with certainty, and it never changes its mind
between runs. That is precisely the cure for non-determinism and hallucination.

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
  Checker's *reference truth*: facts it can check other answers against.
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

You asked how to combine many formal methods — first-order logic, temporal logic, Markov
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

The infinite-strength rules are the backbone: a handful of invariants that must never break,
and which need no web source to check.

```
venue is closed on the slot's day            ⇒  impossible       (time + opening hours)
hotel check-in time  ≤  first time the hotel is used in the plan  (ordering)
Σ(cost of selected items) × travellers  ≤  budget                (arithmetic)
visa lead time  ≤  days from today to departure                  (rule)
every must-include place eventually appears in the plan          (structure)
```

## 6. The checkers, in plain language (then by their proper name)

Each checker turns part of the rule-book into a verdict, and — crucially — each explains
itself, so a failure becomes a sentence a traveller understands instead of "AI-generated".

**a. "Is this thing real and in the right place?" — grounding and relevance.**
Every item is matched to a real place in our database. If an activity cannot be matched, or
sits in a different city from the destination, it is flagged. This is the classic
hallucination catch — the right-sounding name in the wrong city. Technically: resolve each
item to a place node, use a **Union-Find** structure to ask "is it in the destination's
region?" in near-constant time, and rank how related an item is to the trip with
**Personalized PageRank** (the algorithm that ranks web pages, pointed at the trip instead).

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
run late?" (NASA schedules Mars-rover days with the same model.)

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
network, and when something cannot hold it returns the smallest set of clashing rules — again,
a ready-made explanation.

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
nudged up or down by its neighbours' trust, so a disproved flight correctly drags down the
day built on it). When only two or three sources have spoken, we use a lighter method built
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
  and spend it where it most reduces doubt per second (a "restless bandit" rule, the
  **Whittle index**). This is the principled answer to spending the web-search budget well.
- **How to repair.** The existing stress-test-and-revise loop becomes a guided search over
  small edits (swap, move, drop a stop) — a **Monte-Carlo Tree Search** whose leaves are
  scored by the trust network (the item **trust posterior**), keeping the plan that clears the
  proven conflicts with the least disruption. The Checker's exact counterexample — the time
  network's clashing loop, or the solver's smallest clashing set — becomes the **"must fix
  this"** constraint the search has to satisfy; the trust posterior is what it maximises. This
  is the long-standing idea of **counterexample-guided repair (CEGAR)**: the plan is *proved*
  better each round, not merely re-prompted.

Where do **Markov chains** fit — your mention of "fields" and chains? Two honest places.
First, the belief-propagation network above is a **Markov random field** (a Markov chain's
graph-shaped cousin): each item's trust depends only on its neighbours in the graph. Second,
the "how late might things run" robustness check is a short Markov process over possible
delays. We use them where they earn their place, not as decoration.

## 9. How this directly cures the two weaknesses

Tying it back to Section 1, concretely:

- **Against non-determinism:** the Checker is a pure function of the plan. Given the same
  plan it returns the same verdicts and the same trust scores, every single time. The
  agents may phrase things differently run to run, but the trust layer the traveller relies
  on is stable and reproducible.
- **Against hallucination:** a hallucinated item almost always breaks *something checkable* —
  it is in the wrong city (grounding fails), it cannot fit the day (the time network fails),
  it breaks a rule (the logic engine fails), or no source confirms it (the web check fails).
  The plan is then repaired before the traveller ever sees it, and whatever cannot be
  confirmed is labelled honestly rather than presented as fact.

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

## 11. The data structures underneath (for implementers)

| Concern | Structure | Why / cost |
|---|---|---|
| The shared picture | property graph, compressed-sparse-row (CSR) adjacency | cache-friendly, cheap to hash |
| "In the destination's region?" | Union-Find (disjoint sets) | near-constant time, O(α(n)) |
| Slot overlap, opening-hours fit | interval tree | O(log n + k), not O(n²) |
| Matching the same place across sources | MinHash + locality-sensitive hashing (LSH) | robust to spelling/accents |
| Scanning for "closed / cancelled" wording | Aho-Corasick automaton | all patterns in one pass, O(n + m + z) |
| Skipping unchanged sub-plans | Merkle-DAG content hashing | re-check only what changed |

## 12. Cost and time budget

| Step | Method | Cost | Typical time |
|---|---|---|---|
| Grounding | Union-Find | near-constant | < 1 ms |
| Slot / hours overlap | interval tree | O(n log n) | < 1 ms |
| Trip rules | Datalog fixpoint | polynomial | few ms |
| Time feasibility | Bellman-Ford network | O(V·E) | few ms |
| Tightest schedule | Floyd-Warshall | O(V³), few slots | few ms |
| Structure | finite-trace automaton | O(trace length × machine size) | ms |
| Relevance | Personalized PageRank | O(iterations × edges) | ms |
| Leftover arithmetic | z3 solver | polynomial fragment | tens–hundreds ms |
| Combining verdicts | belief propagation | O(iterations × factors) | tens ms |

Every step before the general solver is a few milliseconds, so the checker almost always
finishes inside the existing verification budget; the solver runs only on the leftover.

## 13. Phased roadmap

| Phase | Deliverable | Needs | Ships value alone? |
|---|---|---|---|
| 1 | Time-feasibility engine (`services/consistency.py`, Bellman-Ford, pure, tested); feed verdicts into the confidence score and the stress-test "must fix" loop | — | yes — the sharpest catch, no network |
| 2 | Build the Trip Knowledge Graph + grounding + relevance (reuse the place database) | 1 | yes — kills "right name, wrong city" |
| 3 | Trip-rule engine (visa lead time, accessibility, child-age, event window) + structure checks | 2 | yes — explainable rule checks |
| 4 | Replace the hand-tuned confidence with the weighted rule-book (Markov Logic / belief network); light evidence-fusion fast path | 1–3 | yes — honest, calibrated score |
| 5 | Smart control: budget-aware "what to verify next" (Whittle index); guided plan repair (Monte-Carlo Tree Search / CEGAR) | 4 | yes — principled budget + repair |
| 6 | Learn the soft-rule strengths and calibrate the final score (isotonic regression) from telemetry, re-weighting unreliable verifiers over time | 4–5 | yes — self-improving |

Build **Phase 1 first**: it is self-contained, needs no new dependency or network, produces
the most convincing "here is the exact conflict" signal, and plugs straight into the existing
adversarial loop.

## 14. A worked example

Plan: Tokyo, Day 1 — 16:40 teamLab Planets (closes 17:00 some days), then 17:30 a temple the
agent mislabelled as Tokyo but which is actually in Kyoto; the inbound flight lands 15:50.

1. **Grounding:** the temple resolves to a place outside Tokyo's region → flagged as
   "wrong city".
2. **Time network:** land 15:50 + 90-minute transfer means earliest arrival 17:20, after the
   17:00 close → the checker returns that exact clash. The 17:30 Kyoto stop is unreachable from
   Tokyo → a second clash.
3. **Structure:** a must-see place can no longer be fit → flagged.
4. **Combining:** the two hard clashes refute Day 1's schedule; the wrong-city temple's trust
   drops; teamLab stays trusted as a *place* (the web confirms it) but its *scheduling* is
   refuted.
5. **Repair:** the smallest fix that clears both clashes — drop the Kyoto temple, move teamLab
   to a day it opens late — is handed to the itinerary agent.
6. **What the traveller sees:** "Moved teamLab Planets to Day 2 and removed a Kyoto site from a
   Tokyo day — on Day 1 you'd have arrived after it closed."

## 15. Glossary (plain meaning first)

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
- **Whittle index** — the restless-bandit priority that picks which claim gets the next web
  check, to buy the most trust per second.
- **Monte-Carlo Tree Search / CEGAR** — the guided plan-repair search, driven to satisfy the
  Checker's exact counterexample ("counterexample-guided repair").
- **Isotonic regression** — the monotone calibration that turns the raw score into a true
  probability from observed outcomes.
- **Personalized PageRank** — a relevance ranking over the graph.
- **Union-Find** — a structure that answers "are these in the same group?" fast.

## 16. References

* Richardson & Domingos, *Markov Logic Networks*, Machine Learning, 2006.
* Dechter, Meiri & Pearl, *Temporal Constraint Networks*, Artificial Intelligence, 1991.
* Morris, *Dynamic Controllability of Temporal Networks with Uncertainty*, 2014.
* De Giacomo & Vardi, *Linear Temporal Logic on Finite Traces*, IJCAI 2013.
* Shafer, *A Mathematical Theory of Evidence*, 1976; Yager, *combination rules*, 1987.
* Whittle, *Restless bandits*, Journal of Applied Probability, 1988.
* de Moura & Bjørner, *Z3: An Efficient SMT Solver*, TACAS 2008.

## See also

* [Verification Badges](Verification-Badges.md) — the per-item "Verified / Official" chips shipped today.
* [Architecture](Architecture.md) — the three-phase orchestrator this plugs into.
* [Agent System](Agent-System.md) — the agent fleet whose output is verified.
* [Carbon Footprint](Carbon-Footprint.md) — a sibling pure, deterministic engine.
