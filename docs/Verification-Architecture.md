# Verification Architecture — the Trip Knowledge Graph

> **Status: step 0a (honest labels) is built; everything after it is a design.** What ships today is the section labeller
> (`backend/app/services/verification.py`), the background item checks
> (`backend/app/services/item_verification.py`) and the
> [badges](Verification-Badges.md) (web and Android).
> Section 4 describes the labels before step 0a and why they had to change. 19.3 says what was built. Everything else is a proposal,
> built in the order given in the [roadmap](#15-roadmap).

**In one minute.** AI agents write the trip. A separate checker, which uses rules instead of
AI, tests it: does each place exist, is it in the right city, does the day fit, are the
traveller's wishes met? Every fact remembers where it came from. A problem is either repaired and
checked again, or put to the traveller as a choice. Nothing is called "Verified" without outside
evidence.

**Reading guide.** Sections 1–5 and 15 are for everyone. Sections 6–12 explain the methods in
plain words, then name them. Section 16 holds the building decisions for steps 0 and 1. Section 18 gives
every method in exact form, with references. Section 19 is the work plan, written so that a person or an AI agent
can build from it. The glossary is section 20. The app's own pipeline has *phases*; this roadmap has *steps*.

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

### 4.2 Label faults, corrected by step 0a

> **Fixed on web, Android and the backend on 2026-12-23.** The table is kept because it explains the rules in section 5.

These matter more than any new algorithm. They break the constitution's "never invent data" rule or
weaken what "Verified" means.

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
| Rooms needed | Not asked |
| Real outcomes | Visits, stars and notes per place, but not "was it open and as described?" |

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

**What the traveller sees.** Section headers and cards show a chip only for good news: **Verified** or
**Official** in a header; on a card also a live fare or a listing found online. This is today's rule on web and
Android, and step 0a keeps it. The other labels are **not badges and are not shown as such**: the owner decided on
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
probability, so step 0a removed it. A number returns in step 6b, beside "Verified"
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
rules that clash, which becomes the explanation. Step 1 can use a simpler exact form, one walk through the day (F2). **Floyd-Warshall** then gives the earliest and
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
| Day fits | forward pass; Bellman-Ford as cross-check in tests | one step per stop | under 1 ms |
| Spare time | backward pass; Floyd-Warshall for general networks | one step per stop; V³ | under 1 ms |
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
| **0a** (built) | **Correct today's labels** (4.2) to match section 5 | nothing | honest badges |
| **0b** | **Sourced facts:** opening hours and venue positions, each with its source | a chosen, licensed source | hours they can trust |
| **1** | **Time engine:** arrival and departure, overlaps, estimated travel, spare time | flight dates (part of this step). Opening hours and sourced positions join when 0b is ready | days that cannot work are caught; anything resting on estimates says "may clash" |
| **2** | Full Trip Knowledge Graph, wrong-city check, wider copy detection | 0b | no more "right name, wrong city" |
| **3** | Trip rules (budget, visa time, hotel check-in, event dates, must-includes), completeness, small sets of choices; z3 only if needed | 1, 2 | a clear choice when wishes clash |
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

These two limits are starting targets to confirm with real data. **Small samples prove little:** a limit counts as
met only when the one-sided 95 % exact binomial (Clopper-Pearson) bound meets it. With no errors at all, that takes
29 cases for a 10 % limit and 59 for 5 %. Count trips, not days, when days of one trip are related. Step 0a is judged by a table test: every
row of 4.2 must produce its section 5 label. Step 0b is judged by coverage and a hand-checked sample. Once 6a has answers, add the question
that matters most: are fewer travellers meeting a wrong fact?

**How each step ships.** On web and Android together. Step 0b and steps 1–6 each have their own switch, and with it off
the output is identical to today's, apart from the extra `arrival_date` on flights. Step 0a corrects a fault, so it has no switch. The existing `ITEM_VERIFICATION_ENABLED` switch covers only the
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
with a guess. Itinerary slots hold free text, so matching a slot to a place needs its own rule: the matching rule
in F12, or no match. Fetch in the background and store until expiry, so searches never wait.
Set a coverage target once the source is known.

### 16.3 Step 1: the time engine

A new pure module, `services/consistency.py`:

```
check(itinerary, flight, request, facts, places) -> { findings, unchecked, slack }
finding    id, severity, category, day_number, title, detail, suggestion, certainty, facts_used
certainty  "clashes" | "may clash"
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
- **Severity.** *Shortfall* is how much later a stop would start than the latest start that works.

| Severity | When |
|---|---|
| High (triggers a revision) | Sourced facts prove the clash; or only a travel, transfer or visit-length estimate is involved and the shortfall is over 30 minutes |
| Medium | Smaller shortfalls; or the finding depends on an AI-written flight, or on a position that is missing or written by the agent; or a venue simply opens after the chosen part of the day |
| None | An estimated shortfall under 10 minutes |

The part of the day (morning, afternoon, evening) is the plan's own claim, not an assumption. Only exact clock
times are assumed.

- **Arrival and departure days.** The itinerary agent is not told the flight times today and must fill three
  slots on every day. The engine would therefore raise an alarm on many ordinary trips. So this step also
  gives the agent the flight times and allows fewer slots on those days, and the engine skips slots that
  *are* the arrival, transfer, check-in or departure. A new optional slot field, `kind`, says which they are. If a slot's kind is unknown, flight
  limits are not applied to it, so older plans stay quiet. The first
  draft never waits for flights, so the search is not slower; a revision always has them.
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
- If a flight time, opening hours or a needed time zone is missing, that rule is skipped and noted in `unchecked`.
  A missing position is also noted; 20 minutes of travel is assumed, at medium severity at most.

**Tests to write:** an ordinary mid-afternoon arrival that must stay quiet, overnight and "+1" arrivals, crossing the date line, clock changes, missing
coordinates, the fallback itinerary, several cities, late-night slots, a must-include place, each failure
case, switch off, and the shared scheduling examples.

## 17. Open decisions

1. Which source provides opening hours and positions?
2. For AI-written SIM, tips and getting-around text: "Not confirmed" or no chip at all?
3. Should the traveller be asked for the number of rooms?
4. Should chat plans get the time engine after step 1?
5. Which error rate should "Verified" promise in step 6b?

## 18. Formal methods in detail

This section gives the exact form of every method named above. Sections 1–17 say *why* and *when*; if
the two ever differ, section 16 decides what is built.

**How to read an entry.** *Model*: what is written down. *Method*: how it is solved. *Guarantee*: what is
certain, and what it costs. *Here*: its use in Voyager. *Limits*: when not to trust it. Numbers in square
brackets point to section 21.

| | Method | Question it answers | Step |
|---|---|---|---|
| F1 | Three-valued verdicts and certificates | Can someone else check this answer? | 1 |
| F2 | Simple Temporal Network | Does the day fit? | 1 |
| F3 | Uncertain and either-or times | Does it survive delays? | later |
| F4 | Datalog with provenance | Do the trip's rules hold, and why? | 3 |
| F5 | Finite-trace temporal logic | Is the trip complete and in order? | 3 |
| F6 | SAT, SMT and optimisation | Do mixed rules have any answer? | 3, if needed |
| F7 | Minimal conflicts and corrections | What is the smallest story to tell? | 3 |
| F8 | Counterexample-guided repair | How do we fix it without repeating the error? | 1 |
| F9 | Markov Logic | How do laws and hints combine? | 6b |
| F10 | Graphical models, belief propagation | How does doubt spread? | 6b |
| F11 | Dempster-Shafer theory | How do "unknown" and "conflict" stay apart? | optional |
| F12 | Place matching | Is this the right place? | 0b, 2 |
| F13 | Copy detection | Are these sources independent? | 2 |
| F14 | Semantic entropy | Is the model guessing? | 5 |
| F15 | Calibration and conformal risk control | Can the badge promise an error rate? | 6b |
| F16 | Decision processes and priority rules | What do we check next? | 5 |
| F17 | Orienteering with time windows | Which stops, in which order? | 4 |
| F18 | Checking the Checker | Can we trust our own code? | 1 onward |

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
deadline, and costs O(n). *Checked with a prototype on 2026-12-23: no disagreement on 20,000 random days, and Bellman-Ford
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
site(host) = the registered domain                    16.1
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
start use `harm × (1 − e^(−rate × days since read))`, an approximation, not the Whittle index.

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

**Goal.** Build steps 0a and 1 exactly, step 0b once its source is chosen, and give steps 2–6 firm interfaces.
**Shape.** Pure Python checks inside the existing backend, additive JSON, web and Android together.

**For an implementing agent.** Read [`CONSTITUTION.md`](https://github.com/rupakc/travel-planner/blob/main/CONSTITUTION.md),
sections 5, 6.1 and 16, then only your work package. Do packages in order within a step. For each: write the
named tests, watch them fail, implement, run the commands in 19.7, commit. Use a skill for executing plans if
you have one. If the code no longer matches a name given here, trust the code, then correct this page in the
same pull request. Line numbers are avoided on purpose.

**Readiness.**

| Step | State |
|---|---|
| 0a | Built on 2026-12-23. See "As built" in 19.3 |
| 1 | Ready. The rules in 1-3 were built and tested in a prototype on 2026-12-23. Until 0b supplies opening hours, serious findings come mainly from live flights |
| 0b | Blocked on open decision 1. Package 0b-1 produces the evidence for it |
| 2–6 | Interfaces fixed in 19.6. Write a detailed plan before starting each |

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

### 19.2 Fields on the wire

```jsonc
// section: data.verification         item: item.verification (uses "status" instead of "level")
{
  "level": "partial",          // unchanged names: verified | partial | unverified | conflict
  "basis": "source",           // NEW, optional: source | reference | estimate
  "authority": "official",     // existing, optional
  "as_of": "2026-12-20",       // existing, optional
  "confidence": null,          // key kept, always null: both current clients then hide the number
  "not_covered": ["prices"]    // NEW, optional: prices | tips | details
}
// one entry of item.verification.verifiers
{ "id": "web_search", "status": "pass", "sites": ["example.org", "example.jp"] }   // sites is NEW

// one finding of stress_test.findings made by the engine
{
  "id": "timing-closes-too-early-harbour-museum",
  "severity": "high", "category": "timing", "day_number": 1,
  "title": "…", "detail": "…", "issue": "…", "suggestion": "…",      // English, as fallback
  "origin": "engine",                                              // NEW
  "certainty": "may clash",                                        // NEW: clashes | may clash
  "code": "closes_too_early",                                      // NEW: for translation
  "params": {"stop": "Harbour Museum", "earliest": "18:20", "limit": "17:00", "minutes": 80},   // NEW
  "facts_used": ["flight:live", "hours:official", "transfer:estimate", "visit:estimate"]         // NEW
}
// beside findings, all NEW: "unchecked": [{"day_number", "stop", "reason", "count"?}],  "slack": [{"day_number", "stop", "minutes"}]
```

An older client ignores the new fields and shows `level` and the English text.

### 19.3 Step 0a: honest labels

> **As built (2026-12-23).** The specification below was followed, with these differences. Where they disagree,
> this list and the code win.
>
> - **No new badges or labels on screen.** `labelKey`, the `verification.basis.*` wording and `not_covered` were left
>   out. `basis` is in the data only.
> - **`rules: 2` on every section verdict.** Results saved before this change can still say `verified` on one source
>   or on AI text. Clients show a header chip only when `rules >= 2`.
> - **Saved items are re-judged by the client.** `utils/evidence.js` (web) and `ItemVerification.isVerified` (Android)
>   need two different websites in the stored checks before showing Verified, whatever the stored status says.
> - **Items never show Official.** A page on a government host is one website. Only sections can be Official.
> - **My Plan** counts only Verified items as "independently confirmed". It says "visa & emergency info from official
>   sources" only when both are official.
> - **Flights:** a Verified flight says its price is live only when the fare is live.
> - **AI text in SIM, tips and getting around has no chip** (open decision 2).

#### 0a-1. Count websites, not checks (items)

**Files.** `backend/app/services/item_verification.py`; `backend/tests/test_item_verification.py`.

**Build.**

1. `site_of(host: str) -> str`: the registered domain. The last two labels; the last three when the top label has
   two letters and the one before it is in `{ac, co, com, edu, go, gob, gouv, gov, govt, gc, gv, ne, net, or, org}`.
   Special case: every `google.*` host returns `"google"`.
2. `_v(...)` gains `sites: list[str] | None = None` and includes the key only when given.
3. `_link_check`: a pass carries `sites=[site_of(own host)]` and always uses id `link`.
4. `_search_check`: look at **all** qualifying results. Collect distinct sites, leaving out the item's own site
   when it has one. One or more sites is a pass with up to three `sites` and the detail "Results on a and b name it".
   Always use id `web_search`. A result that says it has closed is still a `fail`, and wins.
5. `_link_check`: a missing page (404) stays a `fail`, but it is not a contradiction: the model may have invented the
   address. It adds no site and caps the status at `partial`.
6. `_status(verifiers, conflict)`: let `n` be the number of distinct sites over passing non-AI checks.

   | First match | Status |
   |---|---|
   | `conflict`, or a `web_search` `fail` | `conflict` |
   | `n ≥ 2` | `verified` |
   | `n = 1` | `partial` |
   | otherwise | `unverified` |

   An AI `fail` alone caps the status at `partial`.
7. `_object`: stop deriving `authority` from a check id.
8. `_flight_verification`: for several legs, `sites` is the list from the leg with the fewest. A live fare returns
   `status: partial, basis: source`, whatever else passed, and stays exempt from `conflict`.
9. `_run`: drop an item **only when `unit.conflict` is set** (flights: and the fare is not live). Items with status
   `conflict` but no `unit.conflict` stay, sorted last by `_RANK`. Remove
   `link_verified` from them, or today's apps would still show "Found online".

**Tests.**

| Test | Expect |
|---|---|
| `test_site_of` | `www.bbc.co.uk`→`bbc.co.uk`; `en.wikipedia.org`→`wikipedia.org`; `travel.gc.ca`→`travel.gc.ca`; `google.co.jp`→`google` |
| `test_two_sites_verify` | results on two sites → `verified` |
| `test_two_pages_of_one_site_are_partial` | `a.example.org`, `b.example.org` → `partial` |
| `test_ai_agreement_never_counts` | one site + AI pass → `partial`; AI pass alone → `unverified` |
| `test_own_page_plus_other_site_verifies` | link pass + one other site → `verified` |
| `test_closed_report_is_kept_and_marked` | one "permanently closed" result, no AI backing → status `conflict`, item still in `results` |
| `test_backed_closure_is_removed` | same with `unit.conflict` → removed, as today |
| `test_live_fare_is_from_a_named_source` | `partial`, `basis == "source"` |
| `test_government_page_is_not_official` | a `.gov` result → no `authority` |
| `test_dead_link_is_not_a_conflict` | 404 plus one outside site → `partial` |
| `test_reported_closed_loses_found_online` | status `conflict` → no `link_verified` |

**Change on purpose:** `test_live_fare_plus_web_search_verifies_a_flight`, tests that compare the exact keys of a
verifier, and any test expecting id `official_source` from a link or search. A trial build broke about a dozen tests
in this file; review each one, do not bulk-edit.

#### 0a-2. Visa and emergency evidence

**Files.** `backend/app/services/emergency_verification.py`, `verification.py`, `crawler_facts.py`;
`test_emergency_verification.py`, `test_verification.py`, `test_crawler_data.py`.

**Build.**

1. `_v` accepts `as_of` and `sites`; `_as_checks` copies `id`, `as_of` and `sites` when present.
   `_web_number_check` and `_web_visa_check` collect all agreeing results on official hosts, with up to three
   distinct `site_of` values. `_result` in `verification.py` gains `basis` here, because this package needs it first.
2. A crawler record (`official_entry`, an entry of `emergency_numbers_source`, or `embassy.source` for the
   embassy's phone) that has a reading date is the only thing that makes an `official_source` pass. Without a date
   it counts as one outside site: record it as a `web_search` pass with that `sites` value. `crawler_facts` records which numbers it supplied, as
   `emergency_numbers_source.fields: list[str]`; a number not in that list gets no official pass. If `fields` is
   missing (older cached data), no number is official.
3. One shared function, `evidence_status(checks) -> dict`, used by `_obj` and `checks_status`:

   | First match | Status |
   |---|---|
   | an `official_source` pass | `verified`, `authority: official`, `as_of` |
   | any `fail` | `conflict` |
   | two distinct `sites` among `web_search` passes | `verified` |
   | one such site | `partial` |
   | only a `reference` pass | `partial`, `basis: reference` |
   | otherwise | `unverified` |

   Order matters: an official value beats a differing table. If the *shown* value differs from the official one,
   the official check is itself a `fail`, so the result is `conflict`.
4. `_visa_multi` and `_emergency_multi` pass `authority`, `as_of` and `basis` on. A section takes the weakest of
   its key facts, and `conflict` if any is one. Official applies only when every key fact is official; `as_of` is
   then the oldest date.
5. Without background checks, `_visa` and `_emergency` give Reference for a table match.

**Tests.** `test_table_only_is_reference`, `test_table_plus_one_page_is_partial`,
`test_official_record_keeps_authority_after_background_checks`,
`test_ai_number_cannot_inherit_official` (police official, ambulance not in `fields` → section not official),
`test_number_contradicting_table_is_conflict`, `test_official_beats_table`.

#### 0a-3. Section labels

**Files.** `backend/app/services/verification.py`; `backend/tests/test_verification.py`; the label tests of any
route that returns `verification`.

**Build.** `_result` gains `not_covered`, and always sends `confidence: None`. Delete `_confidence`.
`_LABELS`: `unverified` becomes "Not confirmed", `conflict` becomes "Sources disagree". Then:

| Section | `level` / `basis` / extra |
|---|---|
| Flights, all live | `partial` / `source` |
| Flights, some or none live | weakest over the flights shown; without item checks, `unverified`. The summary says how many are live |
| Hotels, every one shown was found | `partial`; `not_covered: [prices]`. Hotels that were not searched count as not found |
| Hotels, some or none found | `unverified`, summary "x of y found online" |
| Activities, places, events | weakest status over the items **shown**, summary "x of y confirmed"; `not_covered: [prices]` where prices show |
| The same three, without item checks | `partial` if every one shown is `link_verified`, else `unverified` |
| Any section still being checked | the row's level, with `pending: true` |
| Walking tours, provider page read | `partial` / `source` |
| Weather, all Open-Meteo | `partial` / `source` |
| Weather, mixed or AI | `unverified`, summary says which cities are estimates |
| Place facts, at least one cited | `partial` / `source`; `not_covered: [details]` when AI facts are present |
| Place facts, none cited | `unverified` |
| Currency, every rate published | `verified` / `authority: official` if all are from central banks, else `partial` / `source`; `not_covered: [tips]` |
| Currency, any rate not published | `unverified` |
| SIM, tips, getting around, `source == "static"` | `partial` / `reference` |
| SIM, tips, getting around, AI | `unverified` (no chip, if open decision 2 goes that way) |
| Itinerary, packing, pricing, stress test | none, as today |

Central-bank `source_id`s are a named constant. Take the ids from the crawler's `/v1` sources
(`ecb-eurofxref` is one); an aggregator that republishes rates is a named source, not a central bank. `as_of` is the
*oldest* date among the facts shown, everywhere (currency uses the newest today).

**Weakest-first order:** `unverified < partial < verified`; `conflict` overrides all. If the parts differ in
`basis`, leave `basis` out.

**Tests.** One parametrised `test_section_label_table` with a row for every line above. Then change, on purpose:

```
test_reference_yields_are_verified_in_both_phases    test_flights_all_live_verified
test_hotels_all_found_verified                       test_walking_tours_verified_with_source_checks
test_weather_sources                                 test_visa_static_yield_verified
test_visa_ai_same_type_normalised_verified           test_emergency_static_yield_verified
test_emergency_equal_ignoring_formatting_verified    test_emergency_two_numbers_matched_is_verified
```

and every test that asserts a `confidence` number. Also review the shared helpers `_shape_ok` and `_base_shape_ok`,
`test_filtered_verification.py`, `test_place_facts.py` and `test_crawler_data.py`. In a trial build about twenty more
tests in `test_verification.py` and eight in `test_emergency_verification.py` changed through those helpers.

#### 0a-4. Web

**Files.** `frontend/src/components/VerificationBadge.jsx`, `items/ItemVerifiedBadge.jsx`,
`utils/planTrust.js`, `components/TripTrustSummary.jsx`; `i18n/locales/*/misc.json`, `plan.json`.

**Build.**

1. **Keep the positive-only rule** in headers and on cards (section 5). A header chip appears only for `verified`
   or official. `itemSignal` returns null for `conflict`.
2. `labelKey(v)`, pure and exported, for every place that writes a label out: official → `official`; else `basis` →
   `basis.source | basis.reference | basis.estimate`; else `level.<level>`. Translate the key. Use the server's
   `label` only for an unknown level.
3. New keys: `verification.basis.source` "From a named source", `.reference` "Reference", `.estimate` "Estimate".
   Change `verification.level.unverified` to "Not confirmed" and `.conflict` to "Sources disagree".
4. Never print `confidence`, also when an older backend sends it.
5. `normaliseItemVerification`: `authority` only from `v.authority === 'official'`. Remove the check on the id.
6. `computePlanTrust`: `confirmed` counts `verified` or official only. Live fares and found names keep their own
   counts. The sentence "{{confirmed}} of {{total}} selected items independently confirmed" is then true.
7. Where details are shown, list `not_covered` as "Not checked: prices".

**Tests.** `labelKey` for all eight labels and a payload from today's backend; `planTrust`: one hotel with only
`link_verified` → `confirmed 0, foundOnline 1`; `catalog.test.js` passes. Update `planTrust.test.js`,
`TripTrustSummary.test.jsx` and `ItemVerifiedBadge.test.jsx`, which lock the old counting and the id rule.

#### 0a-5. Android

**Files.** `core/model/.../section/Verification.kt` (add `basis`, `not_covered`; `authority` and `as_of` exist),
`ItemVerification.kt`, `core/domain/.../plan/PlanTrust.kt`, `core/ui/.../VerificationChip.kt`,
`core/ui/.../verification/ItemVerificationBadge.kt`, `strings.xml` in seven languages. Regenerate the web-synced
strings.

**Build.** The same seven rules. `ItemVerification.isOfficial` must stop accepting a passing `official_source` id.
**Tests.** `VerificationLabelTest`, `ItemVerificationBadgeTest` and the `PlanTrust` test; decoding a payload with and
without the new fields.

**Step 0a is done when** every row of 4.2 gives its section 5 label (`test_section_label_table`, the 0a-2 tests
for visa and emergency, the `planTrust` tests for My Plan), both clients
show the same words for the same payload, and a screenshot of a real search is checked by eye.

### 19.4 Step 1: the time engine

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

`opens_too_late` is always medium: the venue is fine and only the part of the day is off.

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
  on purpose, so a stop that moves and still fails is not counted as fixed.
- `facts_used` values: `part_of_day`, `flight:live`, `flight:agent`, `transfer:estimate`, `visit:estimate`,
  `visit:<source>`, `travel:estimate`, `travel:agent`, `travel:unknown`, `hours:<source>`.

**`unchecked` reasons** (codes, translated by clients): `no_flight_time`, `no_position`, `no_opening_hours`,
`unknown_slot_kind`, `several_cities_flight`, `too_many_windows`. Report `no_opening_hours` once per trip, with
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

*Prototype result, 2026-12-23: a reviewer built this package from the text alone. After the corrections above, all 20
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
   - otherwise engine findings first, then the agent's, leaving out an agent finding with the same id, or in category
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
            ∪ engine highs whose id is not among the new engine findings
```

   `safe_check` catches everything and returns an empty result.
5. `finalize` keeps the new fields. An engine-only verdict has `summary: "Checked by rules only."` and
   `summary_code: "rules_only"`.
6. `/stress-test` uses the same `safe_check` and `merge_verdict`, so Re-check agrees with search.
7. `run_revision` passes `flights`.

**Tests.** Every existing test passes untouched with the switch off. New: agent times out and the engine finds one
high → verdict with that finding, no error; engine raises → today's output; engine-fixed finding appears in
`mitigated`; a stop that moves but still fails is *not* in `mitigated`; agent score 95 with one engine high → 80 and
not green; duplicate is shown once; **exhaustive loop test**: every combination of {agent ok, fails} × {engine
finds 0, 1, 2 highs, raises} × {revision better, equal, worse, invalid} over two rounds satisfies: at most two
revisions, the kept plan is never worse, every remaining high is `unresolved`.

#### 1-5. Show it on web and Android

**Files.** `frontend/src/components/results/TripOptimization.jsx` and `results.json` in seven languages; the
Android stress-test model (`Itinerary.kt`), its results card and strings.

**Build.** For `origin: engine`, translate `code` with `params`; for an unknown code use the English text. Show
`certainty` in words, never by colour alone. Below the findings, one quiet line: "Not checked: opening hours (3
stops)". Show spare time only for the tightest stop of a day, and only under 45 minutes. Re-plan buttons work as for
other findings. **Tests:** each code in two languages, unknown code, a payload without the new fields.

**Step 1 is done when** the tests pass; the planted-error set of section 15 meets both limits there; on the six saved searches every engine finding has been read by a person and
fewer than 1 in 10 is wrong by the bound in section 15 (at least 29 findings, so add saved searches
until there are enough); added time per search is measured on the production machine and under 20 ms; then the
switch is turned on.

### 19.5 Step 0b: sourced facts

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
- Two sources differ → both are kept; the check returns `unknown`, the label is **Sources disagree**.
- Fetch after a search, in the background, within a daily limit. A search only reads.
- Switch `VENUE_FACTS_ENABLED`, off by default. Add the table to the documented list and to the backup rules.

**Tests.** Round trip, expiry, rejected malformed hours, disagreement, past-midnight hours, attribution present, no
network call during a search.

### 19.6 Steps 2–6: interfaces

Names and shapes to build toward. Write a full plan, in the style of 19.4, before each.

| Step | Module | Interface | First tests |
|---|---|---|---|
| 2 | `services/trip_graph.py` | `build(request, results, itinerary, facts) -> TripGraph` with `nodes: dict[id, Node]`, `edges: list[Edge(src, kind, dst, fact)]`; read-only | same input → same graph; nothing without a source tag |
| 2 | `services/place_check.py` | `check_places(graph) -> CheckResult`, code `wrong_city`, params `stop, city, km`; needs a sourced position; 100 km; day trips use their own destination | Kyoto temple in Tokyo → 360 km; Nikko day trip quiet; no position → unchecked |
| 2 | `services/witnesses.py` | `witnesses(sources: list[Source]) -> list[list[Source]]` (F13) | syndicated text counts once |
| 3 | `services/trip_rules.py` | `check_rules(graph) -> CheckResult`; codes `outside_dates, room_before_checkin, too_young, over_budget, visa_too_late, missing_must_include, bad_order` | one passing, one failing and one unknown case per code |
| 3 | `services/choices.py` | `minimal_conflict(rules, holds) -> list`, `corrections(rules, holds, limit=3) -> list[list]` (F7) | compared with brute force on up to 10 rules; laws never offered |
| 4 | `services/route_solver.py` | `solve(stops, days, travel, seed, rounds=200) -> Plan` (F17) | every plan passes the step 1 engine; same seed → same plan; must-includes kept |
| 5 | `services/check_order.py` | `next_check(claims, seconds_left) -> Claim or None` (F16) | visa before café; never over budget |
| 5 | `services/answer_spread.py` | `entropy(groups: list[int]) -> float` (F14) | `[3,1,1]` → 0.950; `[5]` → 0 |
| 6a | `db/outcomes_db.py` | item id, label shown, scores used, outcome, how known (`volunteered` or `sampled`), consent; deleted with the account | deletion; export |
| 6b | `services/calibration.py` | `fit_isotonic(scores, outcomes)`, `risk_bar(losses, alpha) -> float or None` (F15) | 18 perfect cases at 5 % → `None`; 19 → a bar |

**Three special cases.** `visa_too_late` must not use `trip_prep.visa_lead_days` when the processing time is
unknown, because that function then returns a default: report `unknown`. It goes to the traveller and never triggers
a revision. `over_budget` needs the number of rooms (open decision 3).

### 19.7 Commands and definition of done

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

**Turning it off.** Steps 1 and later: set the switch to `false`. Step 0a has no switch: revert the pull request.

### 19.8 Inputs most likely to cause trouble

| Input | Expected behaviour | Package |
|---|---|---|
| Landing after midnight, plan starts the day before | Typed stops on the day before are flagged; slots of unknown kind are only noted as unchecked | 1-3 |
| Itinerary written in Hindi or Chinese | `kind` drives the logic, never the text; ids use a CRC-32 when a name has no Latin letters | 1-3 |
| Traveller moved or renamed stops, then pressed Re-check | The edited plan is checked, not the original | 1-4 |
| Template itinerary after a timeout (no `kind`, no positions) | No high findings | 1-3 |
| Older Android app with the new backend | Shows its old words, no number, no crash | 0a-5 |

## 20. Glossary

- **Basis** — an extra field that says what a label rests on: a named source, a reference table or an estimate.
- **Certificate** — a small piece of evidence that lets anyone re-check a verdict (F1).
- **Exchangeable** — drawn in the same way, so that order does not matter (F15).
- **Forward pass** — one walk through a day, working out the earliest time for each stop (F2).
- **Hitting set** — a set that takes at least one member from every conflict (F7).
- **MaxSAT, MaxSMT** — breaking the cheapest set of wishes while keeping every law (F6, F9).
- **Metamorphic, property-based testing** — testing general laws on many generated inputs (F18).
- **Model checking** — exploring every state of a system to prove a rule (F5, F18).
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

## See also

- [Verification Badges](Verification-Badges.md): the badges shipped today
- [Architecture](Architecture.md): the pipeline this plugs into
- [Agent System](Agent-System.md): the agents being checked
