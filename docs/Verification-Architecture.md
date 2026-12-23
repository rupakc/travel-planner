# Verification Architecture — the Trip Knowledge Graph

> Status: design / forward-looking. This page describes the target architecture for the
> "Verified" feature. The shipped engine today is the pure, evidence-only section
> labeller in `backend/app/services/verification.py` plus the background multi-verifier
> in `backend/app/services/item_verification.py`. This document explains how those grow
> into a single, principled trust engine. Each phase in the [roadmap](#13-phased-roadmap)
> ships value on its own; nothing here is a big-bang rewrite.

## 1. The problem, stated precisely

A travel plan is a set of **claims** the model made — "this hotel exists and costs $120",
"teamLab Planets opens at 09:00", "this temple is in Tokyo", "you can do both at 14:00".
A traveller is about to spend money and time on those claims. The verification feature has
to answer, per claim, a question with two independent halves:

1. **Existence / truth** — does this thing exist in the world as described? (An external
   question — only evidence from outside the model can answer it.)
2. **Consistency / relevance** — does this claim fit the rest of the plan and the
   traveller? (An internal question — pure logic over the plan answers it, no network.)

Today's engine mostly attacks (1), with heuristics for (2) scattered in the stress-test
agent. The two are scored with ad-hoc clamped fractions, and "no evidence" and
"conflicting evidence" collapse to the same number. This document unifies both halves on
one substrate and replaces the fraction with a calibrated posterior that carries its own
explanation.

## 2. The one idea everything hangs on

> **A hard constraint is just a weighted first-order rule whose weight is infinite.**

That single observation collapses the apparent zoo of techniques — SMT, temporal logic,
automata, knowledge graphs, Markov Logic, MDPs — into one object: a **weighted first-order
knowledge base over the Trip Knowledge Graph**. The weight dial slides continuously:

```
weight = +inf   "logical law"      venue closed AND slot overlaps closure  => impossible
weight =  8.0   "strong rule"      flight arrives after first activity      => almost always wrong
weight =  2.0   "soft preference"  activity far from the day's other stops  => probably misplaced
weight =  0.4   "weak hint"        DDG returned one reputable titled match  => mild support
```

Exact solvers (Datalog, Simple Temporal Networks, LTLf→DFA, SMT) are simply the *fast path
for the infinite-weight fragment*. Probabilistic inference (Markov Logic / PGM) handles the
finite-weight remainder. Markov Decision Processes sit on top and decide **what to spend the
next verification second on** and **how to repair** what fails. Exact and probabilistic
methods compose instead of competing, because they are two solvers for one knowledge base.

The rest of this document builds that knowledge base from the ground up.

## 3. The substrate: the Trip Knowledge Graph (TKG)

Everything operates on one typed, attributed **property graph** built per search, before any
verifier runs.

**Nodes** (typed, attributed): `Traveller`, `Destination`, `City`, `Neighbourhood`, `POI`,
`FlightLeg`, `Hotel`, `Activity`, `Place`, `Event`, `Day`, `Slot`, `SIMPlan`, `VisaRule`.
Each carries attributes (coords, price, opening hours, category, dates, cabin, …) and a
provenance tag (`model`, `crawler`, `serpapi`, `ddg`, `static`).

**Edges** (typed relations): `located_in`, `same_category`, `reachable_within(t)`,
`scheduled_at(day,slot)`, `precedes`, `requires_visa`, `costs`, `confirmed_by(source)`,
`derived_from`.

The graph reuses data we already hold: the place graph (`places`, `features`, `admin1`,
GeoNames ids), the itinerary slots (`services/carbon_daily.py`, `utils/schedule.js`), the
request (`TravelSearchRequest`: budget, travellers, nationality, dates, interests).

### Fundamental data structures under the TKG

| Concern | Structure | Why / complexity |
|---|---|---|
| Graph storage | CSR adjacency | cache-friendly, cheap to hash |
| Grounding / region membership | Union-Find (DSU) | "is this in the destination's component?" in O(α(n)) |
| Slot overlap, opening-hours containment | Interval tree | O(log n + k) vs O(n²) pairwise |
| Entity resolution across sources | MinHash + LSH | robust near-duplicate match, tolerant of spelling/accents |
| "closed / cancelled / sold out" scan | Aho-Corasick automaton | all patterns in one O(n+m+z) pass over snippets |
| Skip unchanged sub-plans | Merkle-DAG of the TKG | content-hash subgraphs; re-verify only what changed |

## 4. Representation layer — Markov Logic over the TKG

A **Markov Logic Network (MLN)** is the keystone: a set of first-order formulas, each with a
real weight. Grounding the formulas over the TKG's entities yields a **Markov Random Field**
(a probabilistic graphical model) whose random variables are the truth of each claim and
whose potentials are `exp(weight)` for every satisfied ground clause. The probability of a
world (an assignment of "trustworthy / not" to every claim) is

```
P(world) ∝ exp( Σ_i  w_i · n_i(world) )
```

where `n_i` counts satisfied groundings of formula `i`. This is exactly "FOL + PGM" in one
formalism (Richardson & Domingos, 2006), and it is where the user's **first-order /
constraint logic** and **probabilistic graphical models** fuse.

A few illustrative clauses (hard = `.`, soft = a weight):

```
# Hard laws (weight = +inf): violating them makes a world impossible
Slot(s,a) ∧ Closed(venue(a), day(s)) ⇒ ⊥ .
CheckIn(h) ≤ FirstUse(h) .
VisaLeadDays(nat,dest) ≤ DaysUntil(departure) .
Σ_x Cost(x)·travellers ≤ Budget .

# Soft rules (finite weight, learned from telemetry)
8.0  ArrivesAfter(flight, firstActivity(day1)) ⇒ Untrustworthy(day1Plan)
3.0  ¬PathTo(a, destSubgraph) ⇒ Untrustworthy(a)          # relevance / grounding
2.5  ReputableMatch(a, ddgResult) ⇒ Trustworthy(a)        # existence evidence
1.5  SameNeighbourhood(a, b) ∧ Adjacent(slot(a),slot(b)) ⇒ Trustworthy(scheduleOf(day))
0.4  ModelOnlySource(a) ⇒ Untrustworthy(a)
```

Per-claim **confidence = the marginal probability** of `Trustworthy(claim)` in the ground
MRF. The feature's existing `confidence` float (0.00–1.00) is unchanged in shape — it simply
becomes a real posterior instead of a clamped fraction. The **explanation** is the set of
max-weight clauses left unsatisfied in the MAP world — a far better popover than
"AI-generated".

## 5. Exact solvers for the hard fragment

The infinite-weight clauses form a logical core that must never be violated. Solving it with
general MLN inference would be wasteful — each sub-theory has a specialised, fast, *exact*
algorithm that also yields the minimal explanation.

### 5.1 Datalog — rule inference and grounding

Domain rules that are pure implication (visa lead time, child-age suitability, accessibility
needs, "event date ∉ trip window") are **Horn clauses**. A bottom-up fixpoint (semi-naïve
evaluation) with stratified negation derives all consequences in PTIME data complexity, and
the **derivation tree is the explanation** for free. No solver dependency; a few hundred
lines. This is the knowledge-graph reasoner.

### 5.2 Simple Temporal Networks — metric time, exactly

The itinerary is a **Simple Temporal Network (STN)**: time-point variables (flight arrival,
each slot start/end, hotel check-in) connected by **difference constraints**
(`t_activity − t_arrival ≥ transfer_time`, `slot ⊆ opening_hours`,
`t_event ∈ [trip_start, trip_end]`, `t_b − t_a ≥ dist(a,b)/speed`). The network is
**consistent iff its distance graph has no negative cycle** (Dechter–Meiri–Pearl, 1991):

* **Bellman-Ford** decides consistency in O(V·E) and returns a **negative cycle as the
  minimal counterexample** ("museum closes 17:00; you arrive 17:40 after a 40-min transfer").
* **Floyd-Warshall** yields the *minimal network* — the tightest feasible [earliest, latest]
  window for every event — which doubles as "free time left in the day".

This is the single highest-ROI addition: pure, no network, ~40 lines, and it discharges the
user's whole metric-temporal and budget-ordering wishlist exactly.

### 5.3 Contingency — STN with Uncertainty (STNU)

Flight delays and variable opening times are not ours to choose; "nature" picks them inside a
bound. Model them as **contingent links** (an STNU) and check **dynamic controllability**
(Morris, 2014): *does a feasible execution policy survive the worst-case contingency?* A plan
that is consistent but not dynamically controllable is one that works only if nothing slips —
exactly the fragile itinerary we want to warn about. (This is also where the MDP view of
scheduling appears; see §7.3.)

### 5.4 LTLf → DFA — qualitative temporal and well-formedness automata

Properties over the *sequence* of the trip are **linear temporal logic over finite traces
(LTLf)**, which compiles to a **deterministic finite automaton** (De Giacomo & Vardi, 2013):

```
F  (visited p)              for every must-include place p   "eventually visited"
G  ¬(overlap s1 s2)         no two slots overlap
G  (event → inWindow)       every event date inside the trip window
G  (ready → hasFlight)      lifecycle: a "ready" trip has a flight
```

Run the day-by-day trace through the product DFA; a **rejecting prefix is the
counterexample**. The same automata machinery covers the user's **well-formedness DFA** (the
`dreaming → planning → ready → on_the_road` lifecycle and structural gaps) — qualitative
temporal logic and automata are one mechanism.

### 5.5 SMT / z3 — the residual and the umbrella

Whatever is left after the specialised solvers — nonlinear or conditional arithmetic (budget
with per-traveller scaling and conditional discounts), mixed boolean-over-interval
constraints — goes to **z3** (pip-installable, pure, offline). SMT is the general backend for
the hard fragment and, crucially, returns an **UNSAT core**: the minimal set of clauses that
cannot hold together, i.e. the explanation. STN/Datalog/DFA are the fast paths; z3 is the
catch-all with the same explanatory output.

## 6. Probabilistic inference for the soft fragment

With the hard core proved, the finite-weight clauses are ground into the MRF and we compute
per-claim marginals.

* **Inference:** loopy **belief propagation** on the factor graph for the common case;
  **Gibbs sampling** (MC-SAT) when factors are tight; **MAP** via MaxWalkSAT or an ILP when
  we only need the single most-likely world plus its violated clauses (the explanation).
* **Evidence flows along edges.** A refuted flight drags down everything `derived_from` it;
  a hotel's trust lifts the activities scheduled around it. Independence assumptions — the
  flaw in today's per-section scoring — are gone.
* **Relevance as soft evidence — Personalized PageRank.** Seed PPR on the destination and the
  traveller's interest nodes; the stationary mass on each item node is a principled relevance
  score that *replaces the model's hand-assigned 0–1*. Low mass → the `¬PathTo(destSubgraph)`
  soft clause fires → lower trust. This is the graph/relevance layer, expressed as weighted
  evidence rather than a bolt-on filter.
* **Few-source fusion — Dempster-Shafer as the special case.** When only two or three
  verifiers have spoken, full MRF inference is overkill; combine their **belief masses** over
  `{trustworthy, refuted, unknown}` with a **conflict-aware rule (Yager / Dubois-Prade**, not
  naïve Dempster, to avoid the Zadeh high-conflict pathology). DS's explicit *unknown* mass is
  precisely the `unverified`-vs-`conflict` distinction the current engine loses.

## 7. Control layer — Markov Decision Processes

PGM/MLN answer "how much do we trust each claim *given the evidence we have*." MDPs answer the
two **decision** questions that evidence does not: which evidence to gather next, and how to
fix what breaks.

### 7.1 Verification as active sensing — a budgeted MDP / restless bandit

We have ~20 s and a finite DDG/SerpAPI budget, and dozens of claims. Round-robin is wasteful.
Frame it as an MDP:

* **State** — the current MRF marginals (our belief) plus remaining time/API budget.
* **Actions** — "run DDG on item i", "fetch item i's page", "run the AI cross-check",
  "run the STN".
* **Reward** — expected **information gain** about `Trustworthy` (entropy reduction) minus the
  action's cost (latency, API units).

Each claim is an arm whose belief-state evolves as we probe it — a **restless multi-armed
bandit**. The **Whittle index** gives a near-optimal, cheap-to-compute priority: spend the
next query on the claim where it buys the most trust per second. This is the principled answer
to the earlier "DDG budget blow-up" worry — queries go where they move trust most, not
uniformly. A greedy **value-of-information** policy is the shippable approximation.

### 7.2 Plan repair as an MDP — MCTS guided by the trust posterior

The existing adversarial itinerary loop (`services/itinerary_optimization.py`,
`stress_test` → `must_fix` → revise) *is* an MDP:

* **State** — the current plan. **Actions** — edits (swap, move, drop, re-time).
* **Transition** — re-schedule (the STN recomputes the minimal network).
* **Reward** — Σ trust marginals − hard-violation penalties − carbon.

Replace the prompt-only revise step with **Monte-Carlo Tree Search over edits**, evaluating
leaves with the MRF trust marginal and the STN feasibility. This is counterexample-guided
repair (CEGAR): the STN negative cycle / UNSAT core / rejecting DFA prefix becomes the
`must_fix` constraint the search must satisfy, and the trust posterior is the value function
it maximises — AlphaZero-style plan repair, grounded in the verifier's own gradient.

### 7.3 Scheduling under uncertainty — the STNU link

Dynamic controllability (§5.3) is itself an MDP: "nature" chooses contingent durations within
bounds and we choose execution times to keep the plan feasible. DC = "a winning policy
exists." So the robustness check and the control layer share one formalism.

## 8. Learning and calibration

The soft-clause weights should not be guessed. We already emit telemetry; log
**predicted-vs-observed** outcomes (did a "verified" venue turn out open? did a fare hold?)
and fit the MLN weights by **maximum-likelihood / online gradient** (contrastive divergence).
Calibrate the final marginal to a true probability with **isotonic regression** (monotone,
non-parametric) so "0.8" means "right about 80% of the time". The engine self-improves without
any heavy ML dependency, and verifier reliability is learned rather than assumed.

## 9. Explanations — every solver yields its own "why"

The popover stops saying "AI-generated" and starts saying what is wrong, because every layer
emits a native explanation:

| Layer | Explanation artifact |
|---|---|
| Datalog | derivation tree |
| STN | negative cycle (the conflicting constraints) |
| STNU | the contingency that breaks the schedule |
| LTLf/DFA | the rejecting trace prefix |
| SMT | the UNSAT core |
| MLN/MAP | the violated max-weight clauses |

All normalise to one small structure: `{claim, verdict, because:[reasons], confidence}`.

## 10. Systems integration

* **Streaming / incremental.** Sections arrive over SSE, so maintain the TKG incrementally
  and re-solve only the affected sub-network (incremental Bellman-Ford, incremental
  path-consistency). The checker is online, matching the orchestrator instead of fighting it.
* **Anytime / budget-bounded.** The cascade is monotone and ordered cheapest-first
  (DSU grounding → interval overlaps → Datalog → STN → DFA → SMT residual → MRF marginals).
  Return the best posterior reached when the clock runs out; never block the stream.
* **Memoisation.** The Merkle-DAG root of each subgraph keys a cache; an unchanged sub-plan
  across a re-plan skips re-verification entirely — the same build-inputs hashing the deploy
  pipeline already uses.
* **Honesty invariants (unchanged and non-negotiable).** Never label a claim `verified`
  without real external evidence; a hard-constraint violation can *refute* but existence
  still needs a source. `verify_section` stays pure (no network, no LLM, never an `error`
  key); the network-touching work stays in the background item-verifier behind
  `ITEM_VERIFICATION_ENABLED`.
* **Parity.** Confidence and explanation are computed server-side and streamed; web
  (`VerificationBadge`) and Android (`SectionRegistry`/`VerificationChip`) render what the
  backend sends, so every improvement reaches both clients with no client logic.

## 11. Complexity and budget

| Stage | Algorithm | Complexity | Typical budget |
|---|---|---|---|
| Grounding | Union-Find | O(α(n)) | < 1 ms |
| Slot/hours overlap | Interval tree | O(n log n) | < 1 ms |
| Rule inference | Datalog fixpoint | PTIME (data) | few ms |
| Metric temporal | Bellman-Ford STN | O(V·E) | few ms |
| Minimal network | Floyd-Warshall | O(V³) | V small (slots/day) |
| Qualitative temporal | LTLf → DFA run | O(trace length × DFA size) | ms |
| Relevance | Personalized PageRank | O(iters · E) | ms |
| Residual arithmetic | z3 (difference logic) | PTIME fragment | 10s–100s ms |
| Soft fusion | loopy BP on MRF | O(iters · factors) | 10s ms |

Every stage before SMT is sub-10 ms, so the anytime cascade almost always reaches the MRF
marginal inside the existing verification budget; SMT runs only on the residual.

## 12. Worked example

Plan: Tokyo, Day 1 — 16:40 teamLab Planets (closes 17:00 some days), then 17:30 a Kyoto
temple the model mislabelled as Tokyo; the inbound flight lands 15:50 at Narita.

1. **Grounding (DSU):** the Kyoto temple resolves to a GeoNames node outside Tokyo's
   component → `¬PathTo(destSubgraph)` → relevance clause fires.
2. **STN (Bellman-Ford):** Narita 15:50 + 90 min transfer ⇒ earliest teamLab 17:20 > 17:00
   close → negative cycle. Also 17:30 Kyoto is physically unreachable from Tokyo → second
   negative cycle.
3. **DFA (LTLf):** `G ¬overlap` holds, but `F visited(must_include)` fails if teamLab is now
   infeasible.
4. **MRF:** the two hard violations refute the day-1 schedule; the soft relevance clause and
   `ModelOnlySource` pull the Kyoto temple's marginal low; teamLab (confirmed by DDG + crawler
   hours) stays high as an *entity* but its *scheduling* is refuted.
5. **Repair MDP (MCTS):** cheapest edit that clears both negative cycles — drop the Kyoto
   temple, move teamLab to a day it opens late — becomes the `must_fix` fed to the itinerary
   agent.
6. **Explanation:** "Removed a Kyoto site from a Tokyo day; moved teamLab Planets to Day 2 —
   on Day 1 you'd arrive after it closes."

## 13. Phased roadmap

| Phase | Deliverable | Depends on | Ships value alone? |
|---|---|---|---|
| 1 | STN temporal-consistency engine (`services/consistency.py`, Bellman-Ford, pure, tested); feed verdicts into `confidence` and the stress-test `must_fix` loop | none | yes — the sharpest signal, no network |
| 2 | TKG builder + DSU grounding + PPR relevance (reuse the place graph) | 1 | yes — kills "right name, wrong city" |
| 3 | Datalog rule layer (visa lead, accessibility, child-age, event window) + LTLf/DFA well-formedness | 2 | yes — explainable rule checks |
| 4 | Replace ad-hoc confidence with the MRF/MLN factor graph; DS fast-path for few sources | 1–3 | yes — honest, calibrated confidence |
| 5 | MDP control: Whittle-index verification scheduler; MCTS plan-repair | 4 | yes — principled budget + repair |
| 6 | Weight learning + isotonic calibration from telemetry | 4–5 | yes — self-improving |

Build **Phase 1 first**: it is self-contained, needs no dependency or network, produces the
most convincing "Verified / here's the exact conflict" signal, and plugs straight into both
the confidence score and the existing adversarial optimiser.

## 14. Honest risks and non-goals

* **Over-engineering.** PPR, MLN inference and MDP control earn their keep only once there are
  several real signals to fuse; until then the exact solvers alone are the win. The roadmap is
  ordered so we never build fusion before there is something to fuse.
* **Weight provenance.** Soft weights must be learned or conservatively hand-set; a wrong
  weight silently biases trust. Until telemetry is plumbed, keep soft clauses few and their
  weights modest, and let the hard core dominate.
* **Latency.** SMT and loopy BP are the only stages that can blow the budget; both stay behind
  the anytime cut-off and the `ITEM_VERIFICATION_ENABLED` kill switch.
* **Not a fact oracle.** Consistency and relevance are provable offline; **existence is not**.
  The engine must never upgrade a logically-consistent claim to `verified` without an external
  source. Consistency can only ever *refute* or *support*, never *confirm existence*.

## 15. Glossary

* **TKG** — Trip Knowledge Graph; the per-search property graph everything runs on.
* **MLN** — Markov Logic Network; weighted first-order logic, grounds to an MRF.
* **MRF / PGM** — Markov Random Field / probabilistic graphical model; the factor graph whose
  marginals are our confidences.
* **MDP** — Markov Decision Process; the control view (what to verify, how to repair).
* **STN / STNU** — Simple Temporal Network (with Uncertainty); metric-time consistency and
  robustness.
* **LTLf** — linear temporal logic over finite traces; compiles to a DFA.
* **SMT** — satisfiability modulo theories (z3); the residual exact backend, emits UNSAT cores.
* **DSU** — disjoint-set union (Union-Find).
* **PPR** — Personalized PageRank; graph relevance.
* **CEGAR** — counterexample-guided abstraction refinement; the verify→repair loop.
* **VoI / Whittle index** — value of information / the restless-bandit priority for scheduling
  verification under budget.

## 16. References

* Richardson & Domingos, *Markov Logic Networks*, Machine Learning, 2006.
* Dechter, Meiri & Pearl, *Temporal Constraint Networks*, Artificial Intelligence, 1991.
* Morris, *Dynamic Controllability of STNUs*, 2014.
* De Giacomo & Vardi, *Linear Temporal Logic on Finite Traces*, IJCAI 2013.
* Shafer, *A Mathematical Theory of Evidence*, 1976; Yager, *On the Dempster-Shafer framework
  and new combination rules*, 1987.
* Whittle, *Restless bandits*, Journal of Applied Probability, 1988.
* de Moura & Bjørner, *Z3: An Efficient SMT Solver*, TACAS 2008.

## See also

* [Architecture](Architecture.md) — the three-phase orchestrator this plugs into.
* [Agent System](Agent-System.md) — the specialists whose output is verified.
* [Carbon Footprint](Carbon-Footprint.md) — a sibling pure, deterministic engine.
