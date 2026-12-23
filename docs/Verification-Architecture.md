# Verification Architecture — the Trip Knowledge Graph

> **Status: a design, not yet built.** What ships today is the section labeller
> (`backend/app/services/verification.py`), the background item checks
> (`backend/app/services/item_verification.py`) and the
> [badges](Verification-Badges.md) (per-item and "Official" badges are web-only so far).
> Section 4 describes today's behaviour and its known faults. Everything else is a proposal,
> built in the order given in the [roadmap](#15-roadmap).

**In one minute.** AI agents write the trip. A separate checker, which uses rules instead of
AI, tests it: does each place exist, is it in the right city, does the day fit, are the
traveller's wishes met? Every fact remembers where it came from. A problem is either repaired and
checked again, or put to the traveller as a choice. Nothing is called "Verified" without outside
evidence.

**Reading guide.** Sections 1–5 and 15 are for everyone. Sections 6–12 explain the methods in
plain words, then name them. Section 16 is for the person building steps 0 and 1. The glossary is
section 18. The app's own pipeline has *phases*; this roadmap has *steps*.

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

This pairing is called a **neuro-symbolic** design: neural networks plus symbolic logic.

**When a problem cannot be fixed.** The app allows two revisions per search, and this design keeps
that limit. A conflict that survives stays visible as an open warning; it is never hidden.

**When the traveller is asked.** The Fixer may reorder, retime or drop stops the agents chose; the
traveller is told and can undo it. It must ask before dropping something the traveller asked for, going over budget or changing trip dates.

## 3. The one picture everything uses: the Trip Knowledge Graph

The **Trip Knowledge Graph** is a set of things joined by their relationships.

- **Things:** the traveller, cities, neighbourhoods, flights, hotels, activities, places, events,
  days and time slots.
- **Relationships:** located in, scheduled at, comes before, reachable in, needs a visa, costs,
  confirmed by.
- **On every fact:** its source, the date it was read and how it was obtained.

Much of it already exists: the place tables (`places`, `features`, `admin1`), the itinerary and the
trip request. Two parts are new: opening hours, and positions for venues that our tables lack.

Step 1 needs only times and stops, so it uses a small time-only version. The full graph arrives in
step 2.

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

### 4.2 Known faults in the shipped labels

These matter more than any new algorithm. They break the constitution's "never invent data" rule or
weaken what "Verified" means.

| Section | What earns "Verified" today | Why that is too much |
|---|---|---|
| SIM, tips, getting around | Always, even after AI text replaces the curated text (since PR #295) | The agents never see the curated tables, so nothing supports the label |
| Currency | Same, when no published rate is attached | Same |
| Hotels | Every searched hotel's name was found in a search result | One signal, and it says nothing about price or availability |
| Walking tours | A provider page was read and there are listings | One signal for the whole list |
| Visa, emergency card | One curated table agrees; or, after the background checks, that table plus one web page | Our own table is not an outside source, and for visa it covers the visa type only |
| Weather, place facts, live fares | One direct source: the weather service, a cited page or the live fare | The source is good, but "Verified" suggests two |
| Activities, places, events, flights | Two passing checks, one of them not the AI | The AI check judges **the same search results** the search check used. One web page can produce both passes |
| My Plan summary | Counts any live fare or any name found online as "independently confirmed" | Repeats the hotel fault across the whole trip |

There is also a fault in the other direction: visa and emergency facts from an official source can
lose their "Official" badge once the background checks finish, because the marker is not passed on.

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
| Rooms needed | Not asked |
| Real outcomes | Visits, stars and notes per place, but not "was it open and as described?" |

## 5. What each label means

This table is the single definition. Every other section follows it.

| Label | Requires | Level sent to the apps |
|---|---|---|
| **Sources disagree** | Outside sources conflict, or the text shown contradicts an outside source or our own curated table. Both sides are shown | `conflict` |
| **Official** | Read from the responsible authority's own record, with the date it was read. A search result that merely points to a government page is one outside source, not Official | `verified` + `authority: official` |
| **Verified** | Two independent outside sources agree | `verified` |
| **From a named source** | Read directly from the service or business that provides it: a live fare, the weather service, a tour's own page, a cited fact | `partial` + `basis: source` |
| **Partly verified** | One other outside source agrees | `partial` |
| **Reference** | The key fact comes from, or matches, our curated tables, which may be out of date | `partial` + `basis: reference` |
| **Estimate** | Calculated from stated assumptions, such as a travel time | `unverified` + `basis: estimate` |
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

Two rules hold everywhere:

- **Existence and fit are separate.** "Is it real?" and "does it fit the day?" are different
  questions with different answers. Fitting well never makes something more real.
- **AI agreement is not a source.** It can lower trust or prompt a check. It never counts toward
  any label.

A problem of fit is not a label. It is a **finding** with a reason: "clashes" when sourced facts
prove it, "may clash" when an estimate is involved.

Today's screens show a confidence number beside some labels. It is a hand-made score, not a
probability, so step 0a removes it from the labels. A number returns in step 6b, beside "Verified"
only, once it can be measured.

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
| **Wishes** (hard until the traveller releases them) | Total cost ≤ budget · every must-include place appears · trip dates | Ask the traveller |
| **Hints** (finite) | Nearby stops together · a sensible pace · extra supporting evidence | Lower score |

Details that would otherwise cause false alarms:

- **Cost** is Σ(price × units needed) in one currency. A hotel is priced per room and night, a
  ticket per person, a taxi per ride. The budget covers the whole trip, while itinerary costs are per
  person. The number of rooms must be asked for or shown as an assumption.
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
least 30 minutes after A ends", measured from midnight at the start of the trip. The
**Bellman-Ford** algorithm says whether all rules can hold together. If not, it returns a loop of
rules that clash, which becomes the explanation. **Floyd-Warshall** then gives the earliest and
latest time for every stop.

This method checks *one* order of stops with *one* opening period per visit. It cannot express "A
before B, or B before A", or "open 10–13 or 15–18". A day has few stops, so we try the few possible
combinations; larger choices go to the route solver (11.5) or check e.

NASA's MAPGEN tool used constraint-based planning and temporal reasoning to help build daily plans
for the Mars rovers.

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
  a fallback. It may lower trust or raise the "fit" score, never "is it real?".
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
  **counterexample-guided synthesis**, a cousin of the better-known CEGAR
  (counterexample-guided abstraction refinement), which refines a model where we refine a plan. **Monte-Carlo Tree Search**, which explores promising edits by sampling, is
  kept in reserve for cases the route solver cannot handle. Among plans that pass, prefer the best
  supported items and the least change.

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
  they cannot be saved evidence. Every new source needs a licence check first.
- **Keep little.** Saved evidence holds facts and links, not traveller details, and expires. Answers
  about visits are optional and are deleted with the account.
- **Fail quietly and honestly.** If a check crashes or times out, the plan still appears and the item
  says "not checked".
- **High-risk facts** (visa, emergency, medical) always link to the responsible authority, whatever
  the label says.

## 11. Eight foundational algorithms

Each closes a gap a traveller would feel. None was invented here; all come from published research.
What we would add is combining them in one live travel product. Pairing a language model with a
solver for travel is already established: one such system reported a 93.9 % success rate on the
TravelPlanner benchmark (Hao et al., 2025).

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

- **Fixes a real fault:** see "Activities, places, events, flights" in 4.2.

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
    - It covers all items, so the error rate *among badged items* must be published beside it.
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

- **Limits:** under certain conditions this kind of rule is proven to reach, on average, at least
  about 63 % of the best possible value. The conditions are that checks never hurt and that each helps
  less than the one before. With a strict time limit that proof does not fully apply, so also compare
  with the single best check. We treat it as a good rule of thumb.

### 11.9 Considered and set aside

| Idea | Why |
|---|---|
| Union-Find to test "same region" | Tokyo and Kyoto are both joined to Japan, so they land in one group. Use distance and the place's parent region |
| Whittle index inside one search | Unchecked claims do not change while they wait. Kept for saved trips |
| Monte-Carlo Tree Search first | A day is small. The route solver is simpler |
| Full Markov Logic from the start | Needs learned strengths, so it waits for outcome data |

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

**Expectations, not measurements.** Each step must record real timings on the production machine. "V" is
the number of times in a day, "E" the number of rules between them.

| Work | Method | Growth | Expected |
|---|---|---|---|
| Right place | distance | per item | under 1 ms |
| Day fits | Bellman-Ford, a few orders | V × E per order | a few ms |
| Spare time | Floyd-Warshall | V³, V is small | a few ms |
| Trip rules, completeness | Datalog, automaton | moderate; one pass over the slots | a few ms |
| Independent sources | text comparison | pairs of sources | a few ms |
| Small sets of choices | conflict search | can explode; stop at three | capped |
| Route solver | iterated local search | fixed number of rounds | capped |
| Leftovers | z3 | can explode; step limit | capped |
| Combining (step 6b) | belief propagation | rounds × links | capped |
| Outside evidence | web search | per query, rate-limited | seconds, in the background |
| Repeated questions | AI calls | per question | seconds, rarely used |

## 14. A worked example

*Venues and times are invented. The example assumes steps 0–3 are built.*

Tokyo, day 1. A live fare lands at 15:50 local time. The agent planned "Harbour Museum" for the afternoon
and a temple for the evening; after an earlier stop, the app shows these as about 16:40 and 18:30. The traveller asked for
neither.

1. **Facts.** The museum closes at 17:00 (its own site) and a visit takes an hour (*estimate*). The temple's
   position comes from an outside source. The airport transfer takes 90 minutes (*estimate*).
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
   probably arrive after it closes at 17:00. We also removed a temple that is in Kyoto, not Tokyo." With
   an Undo.

Had the traveller asked for the temple, step 5 would offer choices instead: add a day in Kyoto, or leave
it out.

## 15. Roadmap

| Step | What is built | Needs | Traveller gains |
|---|---|---|---|
| **0a** | **Correct today's labels** (4.2) to match section 5 | nothing | honest badges |
| **0b** | **Sourced facts:** opening hours and venue positions, each with its source | a chosen, licensed source | hours they can trust |
| **1** | **Time engine:** arrival and departure, overlaps, estimated travel, hotel check-in, spare time | flight dates (part of this step). Opening hours and sourced positions join when 0b is ready | days that cannot work are caught; anything resting on estimates says "may clash" |
| **2** | Full Trip Knowledge Graph, wrong-city check, wider copy detection | 0b | no more "right name, wrong city" |
| **3** | Trip rules (budget, visa time, event dates, must-includes), completeness, small sets of choices; z3 only if needed | 1, 2 | a clear choice when wishes clash |
| **4** | Route solver, proposing days beside the agent's | 1, 2 | better-paced days |
| **5** | Harm-first checking, repeated questions, re-checking saved trips | 2 | the riskiest facts checked first |
| **6a** | **Collect outcomes:** one optional question after a visit, "Was it open and as described?" Can start any time | nothing | their feedback improves the app |
| **6b** | Learned strengths, scores adjusted to match outcomes (isotonic regression), belief propagation, measured badge | 2, enough outcomes from 6a, and a randomly chosen sample checked by hand | a badge with a published error rate |

Delay ranges, Markov chains for delays, Personalized PageRank, Dempster-Shafer and Monte-Carlo Tree
Search are research options. They join only if they beat the simpler method on the test set.

**How each step is judged.** Before step 1, build a test set: the six saved searches in
`backend/tests/fixtures/llm_eval/`, plus trips with errors planted on purpose. For every step
from 1 onward, report:

- planted errors caught: at least 90 %;
- false alarms: at most 5 % of correct days flagged;
- share of items it could check at all;
- added time and memory on the production machine.

These two limits are starting targets to confirm with real data. Step 0a is judged by a table test: every
row of 4.2 must produce its section 5 label. Step 0b is judged by coverage and a hand-checked sample. Once 6a has answers, add the question
that matters most: are fewer travellers meeting a wrong fact?

**How each step ships.** On web and Android together. Step 0b and steps 1–6 each have their own switch, and with it off
the output is identical to today's. Step 0a corrects a fault, so it has no switch. The existing `ITEM_VERIFICATION_ENABLED` switch covers only the
background item, visa and emergency checks, so it must not be reused.

## 16. Building steps 0 and 1

### 16.1 Step 0a: honest labels

| Where | Change |
|---|---|
| `verification.py`: SIM, tips, getting around, currency | SIM, tips, getting around: curated text is Reference; AI text is Not confirmed, or has no chip (open decision 2). Currency with a published rate: Official (central bank) or From a named source, and the details say the money tips are AI-written. Currency without a published rate: Not confirmed, curated or AI |
| Hotels, single-page visa matches | Partly verified |
| Weather, place facts, walking tours, live fares | From a named source |
| Visa and emergency (`verification.py`; `_obj` in `emergency_verification.py`; `checks_status`) | Matching only our own table: Reference. The table plus one outside page, government or not: Partly verified. A dated record from the authority: Official. `reference` passes never count toward the two |
| Visa or emergency text that contradicts a source or our table | Keep `conflict` and its warning, by today's rules. A page that merely mentions a different number is not a contradiction. When an official value replaces the AI's, the official value is shown |
| Emergency evidence | `_as_checks` drops each check's id and there is no date. Keep `id` and `as_of`, and record which numbers the official source supplied, so an AI-written number can never inherit "Official" |
| Section functions (`_item_level`, `_hotels`, `_facts`, `_weather`, `_forex`) | Label by key fact (section 5), not by whether any AI text is present |
| Items with evidence against them | A claim nobody else supports, such as one page saying "closed", shows Sources disagree. Today `_run` deletes every item whose status is `conflict`, so change that first: delete only when `unit.conflict` is set, and keep today's protection for live fares |
| Search results on government or tourism pages | Keep them as `web_search` checks. `_object` and `ItemVerifiedBadge.jsx` must stop deriving "Official" from the check's id |
| `item_verification.py`, activities, places, events | Collect *all* suitable search results, not only the first. Count distinct websites by registered domain. Two are needed for Verified. The AI check never counts |
| `item_verification.py`, flights | Live fare: From a named source. AI-written flight: two websites, as above. Google Flights and Google Search count as one source |
| Official facts | Decide Official separately from the two-source count, and pass it through `_visa_multi` and `_emergency_multi` |
| `utils/planTrust.js` and its wording | "Independently confirmed" counts only Verified and Official |
| Confidence number | Hidden on both clients |

**Compatibility.** The four level names stay, and `basis` is a new optional field. Clients should translate
wording from the level and `basis`, not show the server's English `label` first, as the web does today.
Installed Android versions keep their old words ("Partly verified", "AI-generated") until updated; those
stay honest. New wording needs all seven languages.

**Tests.** Several tests lock today's behaviour, including
`test_reference_yields_are_verified_in_both_phases` and others in `test_verification.py`,
`test_item_verification.py` and `test_emergency_verification.py`. Change each on purpose, with a reason.

**Expect fewer "Verified" badges.** That is the point.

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
with a guess. Itinerary slots hold free text, so matching a slot to a place needs its own rule: name plus
city plus distance, or no match. Fetch in the background and store until expiry, so searches never wait.
Set a coverage target once the source is known.

### 16.3 Step 1: the time engine

A new pure module, `services/consistency.py`:

```
check(itinerary, flight, request, facts) -> { findings, unchecked, slack }
finding    id, severity, category, day_number, title, detail, suggestion, certainty, facts_used
certainty  "clashes" | "may clash"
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
- **Severity.** *Shortfall* is how much later a stop would start than the latest start that works.

| Severity | When |
|---|---|
| High (triggers a revision) | Sourced facts prove the clash; or only a travel, transfer or visit-length estimate is involved and the shortfall is over 30 minutes |
| Medium | Smaller shortfalls; or the finding depends on an assumed slot time, an AI-written flight or a position written by the agent |

- **Arrival and departure days.** The itinerary agent is not told the flight times today and must fill three
  slots on every day. The engine would therefore raise an alarm on many ordinary trips. So this step also
  gives the agent the flight times and allows fewer slots on those days, and the engine skips slots that
  *are* the arrival, transfer, check-in or departure.
- **One set of assumptions.** `services/routing.py` (server), `utils/schedule.js` (web) and the Android
  scheduler already estimate times. Agree one shared set of start times, speeds and buffers, and test all
  three against the same examples, or the warning will contradict the times on screen.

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
- If coordinates, times or a needed time zone are missing, the stop goes in `unchecked`.

**Tests to write:** an ordinary mid-afternoon arrival that must stay quiet, overnight and "+1" arrivals, crossing the date line, clock changes, missing
coordinates, the fallback itinerary, several cities, late-night slots, a must-include place, each failure
case, switch off, and the shared scheduling examples.

## 17. Open decisions

1. Which source provides opening hours and positions?
2. For AI-written SIM, tips and getting-around text: "Not confirmed" or no chip at all?
3. Should the traveller be asked for the number of rooms?
4. Should chat plans get the time engine after step 1?
5. How will flight times reach the itinerary agent without making the search slower, given that both
   run side by side today?
6. Which error rate should "Verified" promise in step 6b?

## 18. Glossary

- **Adaptive greedy selection** — repeatedly making the most useful next check.
- **Aho-Corasick, interval tree, MinHash, locality-sensitive hashing, compressed sparse row, Merkle-DAG** —
  ways to store or search large data quickly (section 12). O(…) says how the work grows with size.
- **Automaton** — a simple machine that reads a sequence step by step and accepts or rejects it.
- **Belief propagation** — passing doubt or support between linked items.
- **Bellman-Ford, Floyd-Warshall** — classic methods that test and tighten a network of time rules.
- **Conformal risk control** — setting a bar from known cases so errors stay under a limit on average.
- **Copy detection** — spotting sources that repeat each other.
- **Counterexample-guided synthesis** — each new version must avoid the exact problem found in the last.
- **Datalog** — a small language for if-then rules.
- **Dempster-Shafer theory** — combining evidence while keeping "unknown" apart from "conflict".
- **Dynamic controllability** — whether a plan can still succeed by adjusting as delays happen.
- **First-order rule** — a rule about all things of a kind, such as "every museum visit".
- **Grounding** — matching an item to a real, known place.
- **Iterated local search** — improving a plan by small changes and occasional shakes.
- **Isotonic regression** — adjusting scores so that higher ones really are right more often (step 6b).
- **Key fact** — the one fact a label speaks for (section 5).
- **Marginal probability** — the chance one item is right, given everything else.
- **Markov chain** — a model of step-by-step chance.
- **Markov Decision Process** — a framework for choosing actions under uncertainty.
- **Markov Logic Network** — logical rules with strengths.
- **Minimal conflict, minimal correction** — a clash or a fix with nothing unnecessary in it.
- **Monte-Carlo Tree Search** — exploring many options by sampling the promising ones.
- **Neuro-symbolic** — combining neural networks with logic.
- **Orienteering problem** — choosing and ordering stops to gain the most in limited time.
- **Personalized PageRank** — ranking things by how closely they link to a starting point.
- **Probabilistic graphical model, Markov random field** — a network of linked likelihoods.
- **Provenance** — the record of where a fact came from.
- **Semantic entropy** — how much repeated answers differ in meaning.
- **Simple Temporal Network** — a set of "at least" and "at most" rules between times.
- **Slack** — spare time before something breaks.
- **Shortfall** — how much too late a stop would start.
- **SMT solver (z3)** — a general tool for mixed logic and arithmetic.
- **Temporal logic over finite traces** — "always", "never" and "eventually" rules about a sequence that
  ends.
- **Trip Knowledge Graph** — the trip as things joined by relationships.
- **Union-Find** — a quick way to merge groups.
- **Whittle index** — a priority rule for things that change while nobody looks.

## 19. References

- Angelopoulos et al., *Conformal Risk Control*, ICLR 2024 (11.4)
- Bresina et al., *Activity Planning for the Mars Exploration Rovers*, 2005 (7b)
- de Moura & Bjørner, *Z3: An Efficient SMT Solver*, TACAS 2008 (7e)
- Dechter, Meiri & Pearl, *Temporal Constraint Networks*, Artificial Intelligence, 1991 (7b, 11.6)
- De Giacomo & Vardi, *Linear Temporal Logic and Linear Dynamic Logic on Finite Traces*, IJCAI 2013 (7d)
- Dong, Berti-Équille & Srivastava, *Integrating Conflicting Data: The Role of Source Dependence*, VLDB 2009 (11.2)
- Farquhar et al., *Detecting Hallucinations in Large Language Models Using Semantic Entropy*, Nature, 2024 (11.3)
- Golovin & Krause, *Adaptive Submodularity*, Journal of Artificial Intelligence Research, 2011 (11.8)
- Green, Karvounarakis & Tannen, *Provenance Semirings*, PODS 2007 (11.1)
- Hao et al., *Large Language Models Can Solve Real-World Planning Rigorously with Formal Verification Tools*, NAACL 2025 (11)
- Morris, *Dynamic Controllability and Dispatchability Relationships*, CPAIOR 2014 (7)
- Reiter, *A Theory of Diagnosis from First Principles*, Artificial Intelligence, 1987 (11.7)
- Richardson & Domingos, *Markov Logic Networks*, Machine Learning, 2006 (6)
- Shafer, *A Mathematical Theory of Evidence*, 1976 (8)
- Vansteenwegen et al., *Iterated Local Search for the Team Orienteering Problem with Time Windows*, 2009 (11.5)
- Whittle, *Restless Bandits: Activity Allocation in a Changing World*, Journal of Applied Probability, 1988 (9)
- Yager, *On the Dempster-Shafer Framework and New Combination Rules*, Information Sciences, 1987 (8)

## See also

- [Verification Badges](Verification-Badges.md): the badges shipped today
- [Architecture](Architecture.md): the pipeline this plugs into
- [Agent System](Agent-System.md): the agents being checked
