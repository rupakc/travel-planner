# Argonaut UI/UX overhaul: the answer first, everything else one tap away (program design)

Status: **draft 12 for owner review, 2027-01-01. The live-parity audit is closed (rounds 15 to 21): no known gap remains; §5.6f is the closing record.** Draft 12 adds the rules from rounds 15 to 21 to §5.6e (new-user setup and traveller types, the assistant's name Jason, account creation and recovery, sharing, multi-city legs, price watches, offline pack, Play, Admin and more) and the closing record. Draft 11 fixes the layout of prototype v6 as the base that nothing may move (§5.6e), ports the live header and footer on top of it, and records review round 12. Draft 10 added the parity ledger for review rounds 5 onward, the behaviour rules and the section-by-section pill parity those rounds produced, and the components they added to juggernaut-design (§5.6d, §5.7a). Draft 9 checks the design against the running production app screen by screen, fixes the card and detail anatomy for every section, gives every Companion-roadmap feature a drawn "Coming soon" slot, redesigns sign-in, replaces the cart with a compass, and specifies juggernaut-design from the prototype for desktop web, phone web, tablet and the phone apps (§5.6d, §5.7a). Nothing here is built. Earlier drafts went through four
independent reviews (a task walkthrough, a buildability check against the code, a sceptic, and a second
fresh-eyes pass on the revision); §12 records what they changed. Draft 4 adds the owner's direction that our
own design system, **juggernaut-design**, is the prerequisite and first step (§5.7, Phase 0). Draft 5 applies the owner's feedback on the clickable prototype: the plan is browsed one section at a time with a rail instead of one long scroll, the search form keeps multiple stops, the look follows the food-delivery pattern in orange, and mobile and web are designed as two layouts (§5.2, §5.3, §5.7). Each phase in §9 gets its own implementation plan (`docs/superpowers/plans/`) and its own PRs.
Decisions marked **[call]** are mine and open to correction; §10 lists the ones only the owner can make.

## 1. Intent

Argonaut can do more than any planner we looked at, and the UI hides it. This program rearranges what exists
so a traveller reaches anything quickly, reads the answer before opening anything, and enjoys it. It adds
almost no capability; the short list of genuinely new things is in §7.

Success tests, each measured on telemetry (§8):

1. **Answer first.** When a plan finishes, its first phone screen (360 × 640) shows the trip verdict and how
   many things still need the traveller, without a tap or a scroll.
2. **One tap to any section.** From anywhere in a plan with no sheet open, any section's full content is one
   tap away.
3. **Two taps to any area.** Any top-level area is at most two taps from any screen. Rare settings may be
   three, or one tap plus typing in the bar.
4. **A short start.** A returning user starts a plan from one screen with From, To and dates; a new user also
   gives nationality once.
5. **Nothing gets slower.** First paint, typing, scrolling and streaming stay at or under the Phase 1 numbers.

## 2. What the audit found

Web, Android and iOS code was read; web was run against a mocked API and screenshotted (the plan page was
read, not rendered).

| # | Finding | Where |
|---|---|---|
| 1 | Plan content is hidden twice: behind a tab, then a closed accordion. After a 19-agent search the user sees header rows. An unused answer-first component exists. | `ResultsPage.jsx:5384,6368`, `workspace/SectionSummary.jsx`; Android `ResultsStateBuilder.kt:209` |
| 2 | No jump navigation in a plan on web: the workspace tabs are not sticky and the wallet chips are not links. Android's jump bar disappears in workspace v2. | `WalletSummary.jsx:24`, `WorkspaceTab.kt` |
| 3 | A plan has no URL on web and results are not stored, so a plan cannot be refreshed, linked or reopened without re-running the search. | `App.jsx:81-89`, `plans` table |
| 4 | The search form shows about 13 controls; 3 are required. On a phone the submit button is two screens down and the mode row is clipped. | `SearchPage.jsx`, `KnownSearchContent.kt:84-160` |
| 5 | Six to eight bottom tabs with truncating 11 px labels. Platform guidance is three to five. | `BottomTabs.jsx:36-41`, `TopLevelDestination.kt` |
| 6 | Three floating buttons (Feedback, Jason, My Plan) cover content. | `index.css:55-78`, `TravelApp.kt:805-830` |
| 7 | Two planning surfaces with separate plan state: the plan page and the full-screen chat. | `CoPilotProvider.jsx:31-39` |
| 8 | Settings are scattered across You, Account (8 stacked sections), Preferences (one long form) and the avatar menu. | `YouPage.jsx`, `AccountPage.jsx:74` |
| 9 | The design system is colour only. Web has no Button, Card, Sheet, Tabs or Skeleton primitive; six tab styles; 231 arbitrary font sizes; emoji mixed with icons. Neither native app has haptics or motion tokens. `ResultsPage.jsx` is 6,713 lines with 21 test files pinned to it. | `design/tokens.json`, `components/ui/` |
| 10 | The clients disagree on defaults: sections closed on web and Android, open on iOS; My Plan is a drawer, a screen and a sheet; iOS has 4 tabs and 17 sections against 6 and 20. | parity audit |
| 11 | The look is calm and generic: teal gradient, white cards, no imagery, text-only empty states. Trip tabs change order by phase. | screenshots, `tripTabs.js:6-12` |

Docs have drifted (`docs/Frontend.md`, `Feature-Parity.md`, flag defaults in `CLAUDE.md`, Android's tab count).

## 3. What the research says

**Limits, stated plainly.** Most competitor and research sites were not reachable from this session, so the
findings below come from search summaries and official posts, and competitor tab layouts come from background
knowledge. Phase 1 therefore includes a hands-on device teardown with screenshots, and Phase 0 runs five short user
sessions on the mockups before the visual direction is fixed.

| Pattern | Seen in | What we take |
|---|---|---|
| The trip is the unit of navigation; 3 to 5 global tabs | Wanderlog, TripIt, Airbnb Trips; Material and Apple guidance | Four tabs; everything trip-specific lives in the trip |
| Verticals are home tiles or modes, not tabs | Swiggy, Uber "Services"; Zomato withdrew its experimental tabs | Near me, Play and Feed leave the bar |
| One dominant entry point | Booking, Kayak AI mode; Baymard on findability | One bar for search, navigation and questions |
| A sticky section bar on long pages | Zomato and Swiggy menus; NN/g on in-page links | One sticky chip row with scroll-spy |
| Collapsed sections that already show the answer | Commerce rails with "See all"; NN/g on accordions | Answer-first sections |
| A path to done, not a catalogue; sticky cart; ADD in place | Blinkit, Zepto, Zomato | "Decisions left", the My Plan pill, Add → Added ✓ |
| Detail as a sheet, never stacked | Quick commerce; NN/g | Item detail sheet on phones |
| Chat edits the plan in place | Google Canvas, Mindtrip | Jason’s changes land in the plan with Undo |
| Phase-aware trip home | Airbnb Trips, ixigo Trip Mode | Home and the trip lead with "what now" |
| Honest price context, no urgency | Google Flights; CMA and India's CCPA rules | Our honesty rules stay; no countdowns or scarcity copy |
| Speed is a feature on low-end Android | Zomato, Swiggy, Flipkart | A numeric performance budget |

White space nobody owns, and we already have the data for: a **readiness layer with deadlines** (visa, SIM,
forex, packing, emergency), a **verified plan that shows its proof**, and a **neutral stance** because we
hold no inventory. The redesign puts those three on the first screen.

Not copied: scarcity copy, promo carousels, sponsored picks, new features promoted into the tab bar, stacked
sheets, high-frequency push.

## 4. Approaches considered

- **A. Polish in place.** Keep the structure; add primitives and restyle. Cheapest. Fixes findings 9 and 11
  and leaves 1 to 8, which are what the brief is about.
- **B. Trip-centred restructure (recommended).** Our own design system first, then four tabs, one bar, an
  answer-first plan that lives inside its trip, and one planning surface. Mostly client work; the backend additions are
  small and additive (§7).
- **C. Chat-first rebuild.** Jason becomes the home screen. It discards our strongest asset, the
  structured plan, and chat-led planners are criticised for burying the plan in scrollback.

B is the only one that can pass the tests in §1.

## 5. The design

### 5.1 Shell: four tabs and one bar

| Tab | Holds |
|---|---|
| **Home** | The bar, the short search form, and what matters now (§5.2) |
| **Trips** | Every trip by phase. A trip contains its plan and everything about it (§5.3, §5.5) |
| **Inbox** | Price watches first, each with a one-line status ("no change since Tue", "down $42"); notifications as the second segment. The bell and its badge move here |
| **You** | Profile, then grouped settings (§5.6) |

**The bar** is the one text input in the product. It sits large on Home ("Where to? Or ask anything") and as
a compact field in the top bar everywhere else (`/` or `⌘K` on web). What it does depends on what is typed,
and it shows which before the user commits:

- a place → starts a plan (opens the short form with To filled);
- a word that matches something we have → jumps there: a section or day of the open trip ("visa", "day 3"),
  a trip, an area (Near me, Play, Inbox), a settings page;
- anything else, or the always-present last row "Ask Jason: …" → opens Jason sheet.

This replaces the floating Jason button (which stays until the bar can ask, in Phase 6), the Explore
search icon and Android's separate global-search icon. Android's on-device search index is the starting point for all three clients; the index holds our own
labels, trips and sections only (never Tripadvisor or Near me results), matches all seven languages and
Latin-typed Hindi and Bengali, and works offline for navigation.

Everything that leaves the tab bar keeps its route and deep links and has a stated home:

| Was | Now |
|---|---|
| Near me tab | The lead card on Home while a trip is on the road; a Home tile otherwise, pinned once used; a button in the trip header during the trip; the bar |
| Play tab | A Home card (today's quiz and streak), pinned once used; a row and the level in You; the bar. Hidden for `hide_game` users |
| Feed (when social is on) | A Home rail and the bar |
| Jason floating button | The bar; the inline Swap / Why here pills stay |
| Feedback floating button | A row in You and a "Was this useful?" line at the end of a plan |
| Language, theme in the top bar | The avatar menu (one tap from every screen) and the sign-in pages; also in You |
| Admin | A row in You, admins only |

Users of a moved tab get a one-time "Play now lives here" pointer. Web from 640 px keeps a top bar with the
same four items; from 1024 px a left rail. Tabs are the same for everyone; Android's per-traveller feature
visibility keeps governing Home cards and search modes only.

### 5.2 Home

1. **The bar** (above).
2. **The short form.** From (last used, else nearest airport if location is already granted), To, dates.
   **Add a stop** adds further destinations with nights per stop (today's multi-city, up to five), and the
   form shows the resulting route in one line. Round trip or one way sits with the travellers line.
   Travellers and nationality come from the saved profile as one editable line ("2 travellers · Indian
   passport"). Budget, interests, pace, permits, visas and the two dials sit under **Trip style**, collapsed,
   showing a one-line summary of the saved values. The submit button stays visible above the keyboard.
   Surprise me, Compare and From a link are chips that wrap; none is clipped.
3. **What now**, at most three cards, by this fixed order: the trip on the road (Today, Near me, emergency
   number); else the next trip's countdown and its next readiness step; a plan in progress to resume; a price
   drop we caught; then pinned Play or Near me; then recent searches. No AI call is made to fill Home.
4. **New users** (the web app requires sign-in today, and that does not change) see the bar, the short form
   and nothing else to learn. Onboarding's
   "first trip" step becomes this screen rather than a separate one, and the tours are rewritten for four
   tabs (their anchors change).

Typing a whole sentence into the bar ("5 days in Lisbon in May, food, ₹1.5L") and having it fill the form as
editable chips is deferred to Phase 7: it needs a new endpoint and an AI call per use (§10).

### 5.3 The plan lives in its trip

Today a search result and a trip are separate things, and a saved plan cannot be reopened without re-running
the search. In this design there is one object:

- Running a search opens the plan at `/plan` (web), held in the same always-mounted state as today, so
  nothing is lost while it streams. Back returns to Home with the form as it was.
- **Save** makes it a trip (adding items to My Plan does not, so Trips never fills with accidents). The plan
  is then the trip's **Plan** tab at `/trips/:id/plan`: it can be refreshed, linked and reopened later from
  stored results, with an honest "as of 12 Jan" line and a Refresh that re-runs the search.
- **Stored results are captured by the server**, from the stream it has just sent, and attached to the trip
  on Save. A client never uploads results, so a stored fact or badge is always one the server produced.
  Everyone the trip is shared with can read them (owner, editors, viewers); only a re-run replaces them.
  **[call]** capped at 1 MB compressed per trip (§7, §10).

| Case | What happens |
|---|---|
| Saving while the plan is still streaming | The URL changes in place; the page is not remounted and the stream continues |
| A plan saved before this change (no stored results) | The Plan tab shows the saved selections and itinerary with "Rebuild the full plan", which runs the search |
| Opening another trip while a plan is streaming | The stream keeps running in its own slot and Home shows "Still planning Lisbon"; the other trip reads its stored results separately |
| A collaborator opens the trip | Sees the stored plan, votes and edits as today; cannot re-run unless an editor |

**What a plan screen shows, top to bottom:**

1. **Header.** Destination, dates, party; Edit search; Share; a ⋯ menu with Export, Invite and Print. It
   shrinks to one line on scroll.
2. **The Brief.** Not a dashboard. Three parts:
   - **The verdict**, one or two sentences assembled from fields the sections already carry:
     "Lisbon, 5 days in May. Fits your ₹1.5L by estimates. No visa needed for Indian passports — Official.
     Rain likely on day 3." Each clause links to its section and, on tap-and-hold or the ⓘ, shows its
     sources and as-of date. A clause appears only when its section has finished and its data supports it;
     a missing price makes the budget clause "cannot tell yet", never "under".
   - **Needs you**, at most three cards for what is undecided or at risk: "Pick a flight (3 good options)",
     "Apply for the visa by 12 Jan", "Day 2 is overpacked". Tapping one goes to the place where it is solved.
   - **At a glance**, one compact row of the remaining facts (weather, SIM pick, getting around, carbon,
     health) that expands to tiles. Carbon appears once its own calculation has answered.
   The verdict and "needs you" rules are written once as a shared rule table with worked cases
   (`backend/tests/fixtures/brief/cases.json`), and web, Android and iOS run the same cases, the way the
   money ledger does. No verdict is colour-coded as good or bad; verification stays positive-only.
3. **Getting around the plan: one section at a time.** The plan is not one long page. It opens on the
   Brief, and under the Brief sits a grid of section tiles in three labelled groups, keeping today's names
   (Discover · Itinerary Studio · Logistics & Wallet). A tile shows a quiet dot while its section is
   loading and a count once something from it is in My Plan. Tapping a tile opens that section on its own.
   Inside a section there are three ways to move, and the user always knows where they are:
   - **The rail.** Every section, in order, stays on screen beside the content: an icon rail on the left on
     phones (about 78 px, short labels), a full-name list in a left column on web. The current section is
     marked; "Brief" is the first entry.
   - **Previous and Next** at the end of every section, naming the neighbour, and a position line at the
     top ("Discover · 3 of 25").
   - **Sections** (phones only), a floating button that opens the full list with each section's one-line
     answer, like a menu.
   The bar still jumps to any section by name. Until Phase 5, "needs you" cards link to sections of the
   plan; from Phase 5 a to-do such as the visa deadline links to the trip's Prep.
4. **Answer-first sections.** A section opens with its one-line answer, then its items in the existing
   order (relevance, best value; no new ranking). Filters use one grammar
   everywhere: chips, a sheet with "Show N results", applied filters as removable chips. Multi-city trips
   repeat the answer line per city. The Tripadvisor card stays what it is: on demand, in its own card, in
   Tripadvisor's order, never summarised, counted or indexed.
   **Where every one of today's sections lives.** Nothing is removed, renamed or moved to another screen.
   All of them stay on the one plan page, in today's three groups and today's order; the groups stop being
   tabs you switch between and become labelled runs of one page. Each is one tap away from the section
   row, and each shows its answer while closed.

   | Run | Sections, in order | What the Brief shows from it |
   |---|---|---|
   | **Discover** | Travel Ease, Remix, Flights, Weather, Stays, Activities, Places to see (with the Tripadvisor card after it), Shopping, Gastronomy, Free walking tours, What's on (events) | Flight and stay decisions under "needs you"; weather in the verdict or the glance row |
   | **Itinerary Studio** | The day-by-day timeline with its map, Trip Optimization (the health check), Best-value package, Budget planner, Carbon footprint and planner | Budget verdict, overpacked or risky days under "needs you", carbon in the glance row |
   | **Logistics & Wallet** | Visa, SIM, Tips, Place facts, Emergency card, Getting around (with car rental and airport transfers), Currency and forex, Insurance, Packing list | Visa verdict and deadline, SIM and getting around in the glance row |

   Today's wallet summary chips (visa, currency, eSIM, emergency number) become part of the glance row
   and are links. On a saved trip the same page is the trip's Plan tab. On a multi-stop trip each section
   carries a chip per city and shows that city's results.
5. **Cards.** Tapping a card opens its detail. Two visible actions: Add to plan (becomes Added ✓ with Undo)
   and Book, which opens the item's real provider link, named. Watch price and layover details move into
   the detail sheet.
6. **Item detail** is a bottom sheet on phones and a side panel on wide screens. One sheet at a time;
   system Back closes it.
7. **Day strip** in the itinerary: dragging across days moves the map and redraws that day's route.
8. **My Plan pill.** On a plan screen the bottom tab bar gives way to one bar: "My Plan · 7 items · $2,140 by
   estimates · 2 decisions left". It opens the plan drawer (selections, cost, trust summary, export, watch,
   share). This is Android's `PlanBar`, brought to web and iOS. Toasts and celebration overlays sit above it.
9. **While it streams.** The verdict writes itself clause by clause as agents finish, "needs you" cards
   arrive, section dots settle, and one line names what is being checked. Every part reserves its space, so
   nothing jumps. A first clause appears with the instant static data, so the wait starts with an answer.

Fixed on a 360 px phone: the one-line header (which carries the bar's search icon), the section rail while
a section is open, and the pill. On web the plan is three columns: section list, content, and My Plan
always visible on the right (the pill is not needed there); item detail opens as a side panel. The app's top bar and any banner scroll away on a plan screen. Nothing else sticks.

### 5.4 One planning surface

Jason sheet and the full-screen chat read and write the same plan state as the plan screen. A change
shows as a card in the chat ("Swapped Day 2 afternoon: teamLab → Senso-ji · Undo · View") and the plan
updates in place. Undo reverses that one change only, and only
while the plan's version is unchanged, so it can never overwrite a collaborator's edit made in between. Staged Itinerary Studio edits and Jason’s changes go through the one existing re-plan
queue. When the user is unverified, over quota or offline, the bar's ask row says so instead of opening a
dead sheet.

### 5.5 The trip

- **Tabs** in one fixed order: Overview, Plan, Prep, Today, Money, Journal, Recap, Offline. A phase shows
  only the tabs that apply to it (a dreaming trip has two, not eight), and chooses which one opens, but never
  reorders them; the row scrolls when it has to.
- **Overview is the readiness timeline**: the existing prep checklist laid out by date ("Apply for the visa
  by 12 Jan · Buy the eSIM a day before · Download the offline pack"), with a ring for progress. This is the
  white space from §3 and the reason to come back between planning and travelling.
- **One home per fact.** The Plan tab explains (visa rules, forex, SIM options); Prep is the to-do that links
  to it. Money is the trip's spending; the plan's budget verdict links to it.
- **On the road:** the trip header carries an **Emergency** chip (local number and embassy, from the stored
  plan, so collaborators have it too; available offline) and Near me. Offline, Today and Offline work as today; other tabs and the
  ask row say they need a connection. Near me needs a connection and says so.

### 5.6 You, sharing, and the rest

- **You:** a profile header (avatar, name, countries; level and streak unless `hide_game`), then five pages:
  Travel profile (today's Preferences), Notifications, Appearance and language, Privacy and data (export,
  delete account), Account and security. Rows for Play, My shares, Feedback, Replay tour.
- **Share page** (what a friend without an account sees) gets the Brief's verdict, the day plan and a
  "Plan your own" action, in the new look. Collaborators and vote pills stay on the trip header and cards;
  invites arrive in Inbox.
- **Compare** results get the same card and header treatment and a URL-safe Back to the form. **From a
  link** keeps its review step. Verify-email, consent and offline banners share one slot under the top bar.

### 5.6a Draft 6 additions: Jason, discovery rails, three layouts

Owner feedback on the second prototype (2026-12-30). These add to §5.1 to §5.6 and win where they differ.

- **Jason is always in sight.** This reverses the earlier decision to fold it into the bar alone.
  A labelled **Ask Jason** button is on every screen: floating above the tab bar on phones, in the top
  header on tablet and desktop. Home leads with a Jason card and three ready-made questions. In the
  plan, the Brief carries the same card, and every section offers one question written for it ("Which
  flight is best for us?"). On desktop the plan's right column has two tabs, My Plan and Jason, so the
  chat sits beside the plan it changes. The bar keeps its ask row.
- **Every feature has a visible, named entry on Home.** One grid of ten tiles: Plan a trip, Surprise me,
  Compare, From a link, Jason, Trending, Travel reads, Near me, Price watches, Play. Plan actions that
  were in a ⋯ menu (Edit search, Invite, Share, Export, Watch prices) are a visible row on the Brief.
- **Trending on social** is a rail on Home, directly above Popular. Each card names the place and why it
  is trending, and starts a plan. The list must come from a real, named source with its date; we never
  invent a ranking, and with no source the rail is hidden. It needs a new backend source (§7).
- **Travel reads** (curated blog excerpts with links) appear in three places, because they answer three
  questions. On Home, a rail to help choose where to go. In Surprise me, one post beside each idea. In the
  plan, a **Guides & reads** section in Discover for the chosen places. Every excerpt is short, credits
  the blog and links to the original post, which stays on the author's site. "Plan from this post" and
  "Add its places" hand the post to the existing Plan-from-a-link flow, so places are reviewed before they
  enter a plan. Blog text is reference material: it is not shown as verified fact and carries no badge.
  It needs a curated store and an owner decision on permissions for excerpts (§7, §10).
- **Three layouts, one system.** Phone app: bottom tabs, icon rail, plan bar, bottom sheets. Tablet and
  mobile web (about 700 to 1100 px): top header with icon navigation, a named section list beside the
  content, the plan bar, side panels. Desktop web: full header and the three-column plan. Phone-sized
  mobile web uses the phone layout, so the Android app and mobile web stay the same experience.
- **Polish.** Illustrated cards and thumbnails where no real photo exists (drawn, never passed off as a
  photo of the place), lift on hover, a pop on ADD, shimmer while loading, and the save celebration.

### 5.6b Draft 7 refinements: nothing floats, a quiet Jason, a visual Brief

Owner feedback on the third prototype (2026-12-30). These win over §5.6a where they differ.

- **Nothing floats over content.** No floating buttons anywhere. On phone and tablet the plan screen has
  one docked bottom bar that owns its space: the My Plan bar and, beside it, a small Jason icon.
  Content ends above it. The floating Sections button is gone: the section's "3 of 26" line opens the
  full list, alongside the rail and Previous / Next. Confirmations ("Added · Undo") appear in the bar's
  own place for a moment, never over a button the user needs.
- **Jason is present, never loud.** One small purple spark means Jason everywhere. It sits at
  the end of the search field on every screen ("Search, or ask anything"), beside the plan bar, and as a
  single quiet link at the end of each section with a question written for that section. Desktop keeps
  the Jason tab beside My Plan. Removed: the Home banner, the gradient buttons, the Jason tile and
  the question row at the top of sections.
- **The Trip Brief is visual.** A destination hero with dates, travellers and nights; a route line
  (home → each stop with its nights → home); a status ring while the plan builds and a tick when it is
  ready; numbered "needs you" cards; then **At a glance**, a grid of tappable cards, each one figure and
  one small graphic: budget ring, flights, stay, weather bars, a dot per day (the overfull day marked),
  visa, carbon, travel ease. A row of small fact chips (eSIM, airport transfer, exchange rate, emergency
  number) follows. Every card opens its section. Rules are unchanged: a figure appears only when we have
  it, estimates are labelled, and an unknown price shows as "cannot tell yet", never as a guess.
- **Home, simplified.** Logo, one heading, one search field, then the four ways to start (Plan a trip,
  Surprise me, Compare, From a link) as chips directly on the form. Trending, Travel reads, Near me,
  Price watches and Play sit in one Explore row below. On wide screens Popular sits beside the form.
- **Look.** Colour carries meaning, not decoration: orange for Discover and the brand, purple for
  Itinerary Studio and Jason, teal for Logistics & Wallet, green only for add-to-plan and done.
  Fully rounded buttons, hairline card edges, generous spacing, frosted header and bars.
- **Logo.** A rounded orange tile holding a white "A" whose crossbar is a dotted route ending in a
  destination dot, next to the wordmark "argonaut" with "naut" in orange. This is a direction for the
  owner to react to; the final mark is a brand decision.

### 5.6c Draft 8: every current feature has a home, and the roadmap has room

Two checks were run for this draft. An audit of `docs/Feature-Parity.md` and the web code against the
prototype (about 122 features: 65 present, 26 partial, 31 missing), and a read of
`docs/Companion-Roadmap.md` (v3). This section closes the gaps and fixes where future features go.

**Where the features the earlier drafts missed now live**

| Feature today | Home in the redesign |
|---|---|
| Round trip / one way, transport modes (flight, train, bus, car) | Top of the Plan a trip form |
| Traveller breakdown, passport, accessibility needs | "Who is travelling" sheet from the travellers line |
| Residence permits and visas held, budget helper | Trip style, on the form |
| Compare (2–3 destinations, table, "Plan this trip") | Compare chip on Home, results in place |
| Plan from a link (link, text, screenshots, review) and booking import | From a link chip on Home, review step in place |
| Filters (flights, stays, activities, places, food) | A chip row under each section's answer line |
| Fare calendar, pricing advice, price watch on a fare | "Cheapest by day" card at the top of Flights |
| How to get there by land | Flights section, when a ground mode is chosen |
| Itinerary editing: move, note, remove, reset, add all days | "Edit day" on the day view; times stay in their slots |
| Re-plan with every pending change | "N changes waiting · Update plan" banner in Itinerary Studio |
| Re-check, Trip Health score | Trip Optimization |
| Verification detail | Tap the badge; a sheet lists the checks |
| Plan name | Editable title at the top of My Plan |
| Share options (dates, origin, name; link and story card) | Share sheet from My Plan and the Brief |
| Saved-plan and trip management | Trip ⋯ menu: rename, dates, phase, people, archive, delete |
| Invitations, roles | Inbox card (accept / decline); "Travelling with" on the trip |
| Section load error with retry | In place, inside the section; the rest of the plan stays |
| Full chat page, daily AI allowance | "Open full chat" in Jason; allowance in Jason and under You |
| Dream trip, bucket goal | Trips |
| Expenses, journal, place ratings, visited marks, recap, offline pack contents | Trip tabs: Money, Journal, Today, Recap, Offline |
| Community: profile, follows, ideas feed, comments, save, remix, report, publish | Community, from Home's Explore row and from You |
| Play: quiz, topic packs, head to head, weekly challenge, leaderboard, badges | Play, from Home's Explore row and from You |
| Price watch create / edit / pause / delete, price history, caught-drops card | Inbox › Price watches |
| Sign out, sign-in and sign-up, onboarding questions | You; the sign-in screen |
| Hide Play / hide Community, privacy choices, attribution | You; footer of Home and You |
| Admin | A row under You, shown to admins only |

Still to draw in detail (they have a home but no screen yet): the public share page, the admin screens,
the full-page chat, live collaboration (presence, "updated by", votes), and the place typeahead rows.

**Room for the Companion roadmap.** The trip screen is the extension point: its tabs and lead card
change with the phase, so each planned feature lands in a slot that already exists.

| Planned (roadmap) | Slot |
|---|---|
| Live Today: weather now, time to leave, spend pulse, gap-filler | Today tab, which leads the trip while on the road |
| Flight and journey status | A status card on Today; each figure labelled Observed, Predicted or Unavailable |
| Crisis companion and SOS | An SOS button fixed in the trip header; an Official alert sheet; mirrored in Inbox |
| Disruption advice | "Your day changed" sheet: before → after, the reason, Confirm / Keep mine |
| Ask Argonaut in-trip | The same assistant, Jason; live answers carry a source or say they cannot be confirmed |
| Receipt capture, split and settle up, expense export | Money tab |
| Group mode | The avatar row on the trip; status beside each person |
| Document wallet (device only), companion-ready check | Prep tab |
| Offline base map | Offline tab |
| Photo journal, Trip wrapped | Journal and Recap tabs |
| Booking ingestion | "Add a booking you made elsewhere" on Trips and the trip Overview |
| Good-time-to-go, watch-to-plan | Destination cards on Home and in Surprise me |
| Web push, notification budget | You › Notifications |
| Argonaut for Teams | A workspace switcher on the avatar; manager views are a separate surface |

Rules these slots already follow in the prototype: nothing is called safe; an official instruction is
shown word for word with its source and time; options include "leave the plan as it is"; nothing
changes until the user confirms; the disclaimer that Argonaut is not an emergency service is permanent;
the SOS card works with no signal; documents stay on the device.

**Wording and discipline changes from the independent reviews** (two rounds, four fresh reviewers):
orange is the one primary action colour and green is kept for add, save and accept; "Update plan" and
"changes waiting" replace "re-plan" and "staged" in the interface; unit labels are spelled out ("total
for 2", "per room, per night", "per person"); a pay-there item is never counted as ₹0 in the total;
predictions are labelled as predictions and never urge a purchase; confirmations appear above the
bottom bar, never over a button, and clear when the screen changes.

**Logo.** Wordmark "Argonaut" with a capital A; the mark is an original bold geometric A with a
destination dot. It does not copy any other company's mark.

### 5.6d Draft 9: checked against the live app, line by line

For this draft the running production app was opened in a headless browser, signed in with an account the
owner provided, and walked end to end: every page in the navigation, one full search (all sections
expanded, each card's detail view, each filter dialog, each verification popover), the My Plan drawer,
trips in every stage, Alerts, Play, You, Preferences, Admin, and the phone layout. 144 screens were captured
and compared with the prototype. Two earlier audits (the web code section by section, and
`docs/Companion-Roadmap.md` feature by feature) were merged with it. Everything below is now drawn in
prototype v6.

**Owner corrections applied**

- **My Plan uses a compass, not a shopping cart.** Argonaut is a travel product; the compass is the My Plan
  mark in the navigation, the plan bar and empty states. No cart or basket icon appears anywhere.
- **Features that are not built yet say "Coming soon"** (never "Planned"), on a small purple tag. One switch
  in the prototype shows or hides them; in the product they stay hidden until their phase ships.
- **Sign-in is redesigned** (below).

**Sign-in, sign-up and reset: one screen, three states**

| Part | Rule |
|---|---|
| Layout, desktop | Two halves: a full-height picture with the wordmark and three plain promises; a centred card on the right |
| Layout, phone and tablet | A short picture band (about 150 px on a phone) with the card overlapping it, so the Sign in button is visible without scrolling |
| Card | Logo, "Welcome back", "Continue with" Apple, Google, Facebook, GitHub in a 2 × 2 grid (only providers the server reports), "or use your email", username or email, password with Show, Forgot password, the primary button, Create an account |
| Create account | Name, email, password with the length rule, optional invite code; then "Check your email for the confirmation link" |
| Reset | Email only; the answer never reveals whether the address has an account |
| Always present | Language and theme chips; the footer with the AI notice, GeoNames and OurAirports attribution, and Privacy choices |
| Not shown | Navigation, the plan bar, Jason spark |

Provider buttons carry each provider's own mark in the product, as their brand rules require; the prototype
uses text only.

**One card anatomy and one detail anatomy for every list section**

Today each section draws its cards differently. The redesign keeps every field and control but gives them
fixed places, so a traveller learns the card once.

| Slot | What goes there |
|---|---|
| Top line | Category chip (outlined), then the positive trust chip if earned ("Verified", "Live price", "Found online"), then "% match" where a score exists |
| Title | Name, with hotel stars |
| Rating | "★ 4.8 (2,140)" or "8.6 / 10" as the source gives it |
| Price | Amount with its unit ("total for 2", "per room, per night", "each"); "estimate" beside AI-written prices; "Pay there" when free of charge; an unknown price is listed as unknown |
| Meta line | Duration, place, times; flights add "≈ kg CO₂e each" |
| Tag pills | At most three on the card, all in the detail view. Grey for neutral facts, green for good news (Free entry, Top pick, Best match, Supports local makers, Meets visa rule), amber for cautions (Check weather, Closes 17:30, Over your budget, Typical season), purple for "From your link" |
| Right side | A real, credited photo when the image pipeline has one; otherwise the section's icon tile. The ADD button sits on its lower edge and turns to a green ADDED |
| Last line | "View details ›" |

The detail view (a sheet on phones, a side panel or centred dialog on larger screens) always runs in this
order: tags; one-line description; flight legs with the layover link; price block with the party total;
facts grid; highlights or "Must try" or "What to buy"; what is included; "Why we picked it"; "How we checked
this" with each check and whether it counted; then one filled button (Add to My Plan) and a quiet row of
outbound links (book or view on the provider, compare, Open in Maps, Watch price). It carries no picture,
as today.

**Every section, with what its cards and blocks carry**

| Section | Cards, pills and blocks kept from the live app |
|---|---|
| Travel Ease | Score ring out of 100 with Easy, Moderate or Challenging; five factors out of 20 (visa ease, safety, English friendliness, cost vs budget, infrastructure); "How this score works"; the tip for the weakest factor |
| Remix | Five presets (A week later, Half the budget, Make it luxe, Slow it down, Long weekend), disabled when not applicable; before and after figures; Use this version, Dismiss |
| Flights | Cheapest-by-day strip with Watch prices; Filters (stops, max price, departure and arrival times) and Watch fare; "Is this a good price?" with the trend, the typical range, our typical cached fare marked "not a live price", the AI's own confidence and Why; multi-city note; card with trip type, live-price chip, stops and layover pills, CO₂e; detail with both legs, airline and flight numbers, cabin and baggage, the layover sheet (can you leave, mini-plan, transit and entry rules, terminal transfer, shopping and dining, lounges, amenities, good to know), Book on Google Flights, Compare on Skyscanner and Kayak, Watch price; the "over your flight budget" line with Show them |
| Weather | Day rows with conditions, high and low, rain amount and chance, wind, a Poor day marker; "When to go"; labelled as typical weather from climate records until a forecast exists; source line |
| Stays | Tier chips (Luxury, Premium, Mid-range, Budget); Filters (beds, max cost a night, Wi-Fi quality, distance from centre, private washroom); card with stars, score out of 10, amenity pills with "+3", per-night and stay total, Over your stay budget; detail with neighbourhood, amenities, room, Why we picked it, View and book, Open in Maps, Watch price |
| Activities | Filters (interests, max cost, dates, minimum rating); card with category, "% match" or "From your link", rating with review count, Day trip, Family, Accessible, Hidden gem, Check weather; detail with duration, best time, location, highlights, what is included, Book now, Watch price, the partner-link note |
| Places to see | Category, rating, visit length, best time, Free entry or the fee, highlights, Why visit, Visit site, Open in Maps. The separate live ratings card stays an on-demand button, shown as returned and never stored |
| Shopping Avenue | Category, "To buy", hours, where, what-to-buy pills, Supports local makers, Visit site, Open in Maps |
| Gastronomy | Restaurant, market and street-food cards with cuisine, price tier, dietary notes, hours, calories and carbon level, World-renowned and Must try; Reserve, Open in Maps; "Must-try dishes" and "Food delivery apps" blocks |
| Free walking tours | Provider chip, Top pick, rating with review count, languages, duration, meeting point, "Free · tip your guide", View on the provider; "Searched: …" footer |
| What's On | Public holidays panel with its official source; event cards with category, dates, venue, price, "Matches: …", Typical season; "Plan around these" disruptions |
| Day-by-day itinerary | Route map with numbered pins; Add all and per-day add with Undo; day cards with theme and weather; morning, afternoon and evening slots with time, place, duration and cost; Swap and Why here; per-day estimated spend and carbon with "How this is worked out" |
| Trip Optimization | Health ring with Looking solid, Needs attention or At risk; "N high risks fixed automatically"; resolved list; findings with severity and category pills and a suggestion each; tick, then Update plan; Re-check |
| Best-value package | One row per pick with the reason; package total; budget line "by estimates"; Add all with Undo; "Replaces your current flight and stay" |
| Budget Value Planner | Total and per-person; a slider per share with "x of y fit"; Show only what fits; Find cheaper hotels; Use this budget; Reset |
| Carbon Footprint | Total and per person; bars by category; plain comparisons; meals choice (five diets); the planner slider with levers and Aim for this; "How we calculate" with what was counted, assumptions and sources |
| Visa | Type pill (Visa free, On arrival, eVisa, Visa required) with the Official chip; facts grid (type, max stay, processing, fee, passport validity, apply by); checklist; Official application page; travel advice level; labelled cross-check; vaccination and health; customs, including prohibited items; source and date |
| SIM and data | Plan cards with data, validity, speed, coverage; Get plan; portable Wi-Fi and pocket routers; satellite internet availability |
| Tips | Category chips with counts; rows with a severity dot, the tip, its source, Add |
| Place facts | Place chips (city, region, country); group chips with counts; fact cards with source, licence and date, or "AI-suggested, not verified"; Add to My Plan |
| Emergency card | Number tiles; embassy with hours, Call, Website; official medical list; essential phrases with pronunciation; laws to know; Print card; the "not an emergency service" line |
| Getting Around | Mode code chip (METRO, TAXI, CAR), coverage, hours, tourist pass; airport to centre; between cities with CO₂e; rental car requirements and advice |
| Currency & Forex | Rate with its official source and date; card acceptance (Visa and Mastercard, Amex, contactless); cash, ATM and tipping notes; where to exchange with a quality pill; a money tip |
| Insurance | Best match, Meets visa rule, Family or Senior cover; price, deductible, rating; covered and not covered; Get a quote; the estimate note |
| Packing | Baggage guidance with the airline source; "x of y packed"; essentials starred; add an item; Save to My Plan |

Trip-wide sections (Travel Ease, Remix, Flights, the itinerary, Optimization, Package, Budget, Carbon, Visa,
SIM, Insurance, Emergency, Forex, Packing) do not show the per-city switch; only sections whose content
differs by city do.

**Things the live crawl found that had no home, and where they now live**

| In the live app | Home in the redesign |
|---|---|
| Three filter dialogs | A Filters chip at the top of Flights, Stays and Activities, opening one sheet each |
| Plan completeness ring; Saved plans with Load, View, Share, Watch, delete | My Plan, above Save; "Saved plans" folds open below it |
| Recent searches with Search again and remove | Home, under "What now" |
| Separate "Existing visas" and "Residence permits" | Two fields in More options |
| Stage menu "Follow my dates"; Open in planner; Add to calendar; Print or PDF | The trip's "…" menu |
| Journal moods; Rate your places | Journal tab |
| Spend against budget; Suggest my next trip | Recap tab |
| Share status | Today, beside Near me |
| Watch sort chips; next check time; Google's price level; Price story with typical range, timing tip, Re-plan with this fare | Inbox → Price watches, and the watch's own sheet |
| Alert preferences: target hits only, grouping, per-kind daily limit, seven kinds of notification | You → Notifications |
| Photo, currency, units, time zone, spending style, profile visibility, where you live, Hide Play, Hide community, taste profile with Reset, sign-in methods, signed-in devices with Sign out everywhere, daily AI allowance, Download my data, Delete account | You → Account and security, and Privacy and data (one grouped sheet) |
| Admin tabs: Users, Feedback, Analytics with the paid-data budget, Invites, plus moderation | You → Admin (admins only), five chips |
| Floating Feedback button with stars, category and a 500-character note | You → Send feedback; also asked once at the end of the Brief. Nothing floats |
| First-run tour of five steps | The Guide, three steps, offered once |

**Problems seen in the live app that the redesign removes**

| Seen in production | In the redesign |
|---|---|
| Three floating pills (Feedback, Jason, My Plan) cover card content on a phone | Nothing floats; the plan bar is docked and reserves its space |
| On a phone the Flights header title is squeezed to nothing by three buttons | The title has its own line; section actions are chips under it |
| The phone itinerary keeps three columns at 390 px | One column of day cards |
| Every accordion starts closed on one long page; seven navigation items | One section at a time with a rail; four destinations |
| Sections contradict each other (visa says free, packing says bring the visa letter) | Not a layout fix: a cross-section consistency check is added to §7 as backend work. The Brief shows one visa line from the official source, and other sections link to it rather than restating it |
| Jason panel and full chat answer the same question twice, differently | One conversation with Jason, the same on every surface |

**Companion roadmap: every feature has a drawn slot**

All slots are tagged "Coming soon" and hidden by the switch. This table completes the one in §5.6c.

| Roadmap feature | Slot |
|---|---|
| Is it a good time to go | A green pill with its sources on destination cards and in the Brief's glance row |
| Official alert, stay-put and evacuate branches | Alert banner on Today (issuer, original-language headline, translation labelled) and the same item in Inbox; the alert sheet with the original text first, a machine translation marked as such, a link to the original, options with the official guidance first and "Leave the plan as it is" last; nothing changes until the traveller confirms |
| Evacuation specifics | Places to stay outside the stated area "as of" a time, directions handed to the maps app with "we cannot confirm road conditions", contacts kept to hand (112, embassy, medical list, insurer), re-plan shown as a list of changes to confirm |
| Visa and overstay impact | A line in the alert sheet, the disruption sheet and Prep that states the official rule and its source and tells the traveller to check their own visa dates. It never concludes "you will not overstay" |
| Monitoring state | A line at the foot of Today: watching while online; alerts cannot reach you offline; and a distinct "Alert monitoring is unavailable right now" state |
| Trusted contacts, "I'm OK", timed location share | You → Trusted contacts; the SOS sheet's "Tell someone" card with a delivery state (delivered with time, or not delivered with Retry); shares are started by the traveller and end by themselves |
| Disruption advice | "Your day changed" sheet with old and new times marked Predicted, Keep mine, and the line that tickets and bookings are not changed |
| Flight companion | Today's "Your flight home" card: departs, leave by, gate, boarding, baggage belt, inbound aircraft, connection risk; each value carries Observed, Predicted or Unavailable, and each Observed names its source and age. On Android the same card is the ongoing notification |
| Open now, live weather, time to leave | Today, each with its tier chip and source |
| Gap filler, rain variant, eSIM top-up, evening digest | Cards on Today; the digest also arrives in Inbox |
| In-trip Jason | Suggested questions on a trip; answers carry a tier chip and source, and say "I can't confirm this live right now" when they cannot. It never says what is safe; with an active alert it quotes the alert |
| Offline translator, offline transit map | Offline tab, with the "not for allergy, medical or legal use" line |
| Group mode | People button in the trip header: roles and invite today; group check-in, "Where is everyone" (opt-in, rough area, time-boxed) and "Is everyone OK?" later |
| Receipts, split and settle, tidy up before export | Money tab |
| Smart review prompt | Journal tab, at most one a day |
| Wrapped, plan a trip like this again, a year ago today | Recap tab and a Home card |
| Daily notification limit, channels, browser alerts, the severe-warning exception | You → Notifications; the browser prompt in Inbox |
| "We told you before the airline" | An Inbox item with its Observed source |
| Argonaut for Teams (roster, incident alerts and "also tell my manager", expenses and ledger export, approvals and policy nudges, Scope 3 report, team trips, two plans) | You → Argonaut for Teams preview; "Travelling for work" in the People sheet, where the traveller chooses per trip what a manager sees; the Money and Recap export rows |

Not drawn, because the roadmap itself defers them: money-stranded help, communications blackout, and
dependants travelling alone.

**Honesty rules, restated for the new surfaces**

- Per-item chips are positive only. A weak or missing check shows nothing.
- A total says "by estimates" only when it includes an AI-written price; with any unknown price the budget
  line is "cannot tell".
- Typical weather from climate records is never laid out as if it were a forecast without saying so.
- Every Observed value names its source and age. Predicted and Unavailable are said in words on the chip.
- An example state in a "Coming soon" preview is labelled as an example.
- A price watch on an estimate is refused, as today; watch cards show the live source.

**Parity ledger: what review rounds 3 and 4 added (minute level)**

Rounds 3 and 4 put four fresh reviewers on the prototype with the 144 live captures beside it. Two compared
every label, pill, field and button (596 element types on the results page, about 465 elsewhere); one
audited the roadmap rules; one clicked every control in every layout (about 20,500 clicks). The rule they
applied: a feature that exists only as a sentence in a toast does not count as drawn. Everything in this
table is now a real control or a visible block in the prototype, and is part of the design.

| Area | Added so that nothing the live app does is lost |
|---|---|
| Any section | "Add to My Plan" works for things that are not priced items (tips, place facts, pocket Wi-Fi, a packing list, a layover idea, an itinerary slot, a day, the whole itinerary): the button becomes "In your plan", and My Plan lists them under "Also in your plan" with remove. The AI and data-credit line closes every section |
| Search criteria | "Your search" opens in place from Edit search with every field (trip type, add a stop, dates, budget, residence permits, visas held, discovery style, carbon preference) and "Update search", which reruns and keeps My Plan |
| Travel Ease | All five factors explained, each with its weight, the formula and a tip |
| Remix | A preset that cannot apply is shown disabled with the reason |
| Flights | Price difference against your dates on every day of the fare strip; arrival-time earliest and latest filters; every flight's detail carries both legs, airline, baggage, emissions and the cabin-class emissions table; Watch fare opens the watch editor |
| Stays | Booking source named with "live, checked today"; "Found online" when a stay came from a web search; a trust chip where Google verified it; amenities and "Why we picked it" on every stay; beds 1, 2, 3, 4+; Wi-Fi Basic, Good, Excellent |
| Activities | Ten interests in the filter; minimum rating 3+, 3.5+, 4+, 4.5+ |
| Shopping | Price range, best time, Why visit, "Where to buy" with a Maps link per shop, the supports-local explanation |
| Gastronomy | Group chips (Michelin and world-renowned, local favourites, street food and bakeries, markets); calories and carbon pills; Highlights; Website, Android app and iOS app links |
| Itinerary | Day theme and weather chip; a time range, duration, place and cost on every slot with a "More" note; "+ Plan" per slot, "Add day", "Add all days", "Add a day"; numbered pins and zoom on the map; per-day spend and carbon bars with the basis; drag between days on desktop, Edit day on a phone |
| Optimization | Score; Select all and Clear tick the boxes |
| Carbon | A slider per category with Reset, each category's share, a whole-trip target, "Targets and savings are estimates" |
| Visa | Vaccinations (required and recommended) and customs in full, with sources |
| SIM and data | Pocket Wi-Fi with its source and Add; satellite internet with its source |
| Tips, Place facts | Add to My Plan |
| Emergency card | Embassy and two hospitals with address, phone and hours; ten phrases |
| Getting Around | Train, bus and car options between cities with operator, live or estimated price and CO₂e; airport transfers with sources and operator links; how to use public transport |
| Currency & Forex | Second rate; cash machines (networks, limit, fees); digital payments; surcharges; notes and coins; "Bring dollars or euros?"; titled money tips |
| Insurance | Why it is needed; three plans, each with Add, View details and Get a quote; the coverage table and "What is covered" |
| Packing | Category groups, item notes, remove an item, add an item to a group, airline, battery and liquids links |
| Layover | Named ideas inside the airport with location and cost, the return-buffer warning, tips, the airport's own page as source, Add to My Plan |
| My Plan | Where the money goes; who else is looking and their last change; votes; Export with "Add to calendar" and "Print or save as PDF"; saved plans with saved date, total, budget verdict and watch status, and Load, View (read-only), Share, Watch, Delete; drag a saved plan onto My Plan on desktop |
| Jason | One conversation in two sizes: the side panel and a full view with a message box, your plan beside it, Stop, New conversation, and actions that list what would change before you confirm |
| Home | Surprise me has its form (from, dates, nationality, budget, interests, ways to get there) above the ideas; Compare has editable destinations, "Add another" and the trip fields; ten interests as real toggles; "Try an example" for a link; a recent search loads into the form with a notice; a sixth accessibility need (cognitive or neurodivergent); age bands as today (children 5 to 17, infants 0 to 4) |
| Trips | Phase chips with counts; all five phases are real screens (Dreaming with "Plan it" and "Add dates"; Ready with the prep meter); the phase picker changes the phase; Rename, Change dates and Delete (with confirmation) are real dialogs; "Save an idea" |
| Trip | Overview in every phase with the plan's parts, last editor, Prices (each watched price, live or estimate) and presence; Prep with the readiness meter, 12 steps, automatic steps, overdue and "not needed"; Money with the expense form (eight categories including Flights), edit and delete, converted totals, a converter; Journal with the entry form, day or "No day"; Recap with distance, entries, average rating, planned cost, the planned route, the passport and continents; Offline with the "could not be saved" state; Directions on every stop today |
| People | Invite by username with a role, a pending state, a role selector and Remove per person |
| Price watches | Kind and sort chips with counts; every card has Check now, Edit, Price history, Open listing or See the flight, Pause and Delete; the "meaningful drop" rule; the cheaper-nearby-date line with See dates; Sold out, No price yet, Getting today's price; Search the web now; the whole-trip watch with its parts, shares, last change and Re-plan; the editor's "when it drops" or "below an amount" and ±3 days |
| Alert settings | Quiet hours with From and Until in your time zone; a daily limit per category and overall as steppers; more note kinds; email for alerts |
| Notifications | Mark all as read; Open trip on each note |
| You | Email confirmation banner; display name, email, remove photo; change password; sign out one device or all (confirmed); delete account (confirmed); AI allowance per kind including comparisons; interests, default trip type, default group, what Argonaut has learned with counts; shared links with date, Open, Turn off and older links; the public share page preview; "Use this device's settings" |
| Play | Practice packs; challenge a friend with a pack, the 48-hour rule and matches; global and friends boards, this week and last; level and XP to the next; check-in streak; bucket-list goal you can save; recent awards; all 35 badges |
| Near me | Use my location with the 100-metre rounding statement; personalise and surprise switches; result rows by category with Maps |
| Community | Follow requests, following and blocked, comments with helpful and report |
| Admin | Users with email, joined date and pending state, and Create user; feedback with page and minimum-rating filters; analytics with users and sessions today, 30-day chart, top screens and events; invites with max uses and expiry |
| First run | The five-step tour, skippable, replayable from You; privacy policy, terms and credits links |

**Parity ledger, continued: what review rounds 5 to 8 added**

Each round froze the prototype and gave fresh auditors only the live captures and the build. A feature that
answered with a message alone counted as missing. The list below is what those rounds added; every row is
a requirement for the build, not a prototype nicety.

| Area | Added or made real |
|---|---|
| Flights | A stop on each leg: the outbound and the return layover each open their own sheet. The fare per person beside the total. Flight numbers and times on every option, not only the first two |
| Layover sheet | Transit and entry rules with a status and an official-source link; five sections, each with a count (terminal transfer, shopping and dining, lounges, amenities, good to know); each entry has a name, where it is, and one line of description |
| Travel Ease | A weight per factor (safety 30 %, visa 25 %, cost 20 %, infrastructure 15 %, language 10 %) with the reason for each weight; the formula; the rule for several destinations; grade thresholds 71 and 41 |
| Remix | Each preset says what it does; a preset that does not apply is shown disabled with the reason |
| Search criteria on results | From, To, Departure, Return, Nationality, Travellers, the ten interests and trip pace are editable in place; "Add a stop" works there |
| Filters | Activities filter by all the interests including Culture and Nature; date pickers for the available range; the apply button counts the filters set |
| Food | Dishes carry dietary, calories, carbon and "Exotic" chips; delivery apps carry what they cover and Website, Android, iOS and More info; every restaurant sheet has its location |
| Walking tours and events | An About paragraph on the card's detail |
| Getting around | Every mode, between-city option, rental and transfer can be added to the plan; rental pick-up location with More info; transfer contact; "the same options run in reverse"; operator sources |
| SIM and Wi-Fi | Rental and buy routers as two cards with spec, pick-up, tip and source; each can be added |
| Tips and facts | Each tip and each fact can be added on its own; every "source" opens its page |
| Carbon | Share per category; the two planner rules (hotel factors are country averages; lower a slider to set a target) |
| Visa | Customs allowances by category including gifts, with the legal warning; health and customs sources |
| Emergency | "Check every detail before you travel" warning; the embassy after-hours number |
| Packing | Carry-on and checked rules, liquids rule, customs reminder, three sources |
| Insurance | Covid and adventure-sports rows in the coverage table |
| Best value | "Why we picked it" inside the detail; the free and optional parts of the package listed |
| My Plan and chat | A saved plan can be dragged onto My Plan on desktop; the full conversation has Stop, New conversation, plan completeness, saved plans, a name field and Save plan |
| Home form | Departure and Return as two fields; permits and visas as chip inputs (Enter or comma adds, × removes); recent searches offer Edit and Search again; Compare uses the same travellers control as Plan a trip |
| Trip | The stage shown as a pill in the trip header, tappable to change it; the plan's parts on Overview with expandable rows; 12 prep steps each with a due date, including "Save the offline pack" with its saved state; places rated with five stars and a Visited tick; "Suggest my next trip" opens five ideas with Plan this |
| Money and journal | Expenses really save, list, edit and delete, with date and category on each row and the total in local currency; journal entries save with a mood |
| Price watches | Kind chips filter and sort chips reorder; each card has its price level, the checks as a list, a chart, "Next check", "Checked N h ago", lowest seen, and Pause, Check now and Search the web that act; nearby dates open as a list with "Watch this date"; the two rules (meaningful drop; re-checked about twice a day) |
| Alerts settings | Quiet hours has its own on/off and says it needs a time zone; trip reminders state "30, 7 and 1 days before"; the daily limit states that price drops are not counted |
| Notifications | "Mark all as read" clears the count everywhere it shows |
| Play | Today's quiz is five questions, one try a day, with a done state; four head-to-head packs; goal saved with the 1 to 250 rule; 35 badges with progress; the entry tiles jump to their parts |
| You | Preferences and Send feedback in the avatar menu; taste dials show their value and end labels; "Use this device's time zone" sets it; data export says what the file holds; stop sharing a link, sign out one device and remove photo act in place; delete account asks first |
| Admin | Create user adds a pending row; invite codes can be created and revoked; a feedback row shows who, page, kind and time |
| Feedback | Five selectable stars and a live character count |

**Patterns these rounds added to the system** (see §5.7a for the components)

- **Small add.** Anything that is not a bookable item (a tip, a fact, a transport mode, a router) is added
  with the same chip, which flips to "In your plan" and lists under "Also in your plan".
- **Inline confirm.** A setting that saves in place changes its own label to the saved state; a toast is
  not the only evidence.
- **Two actions and More.** A card shows at most two actions; the rest sit under "More".
- **Chip input.** Free lists (permits, visas) are chips with a hint line.
- **Stage pill.** One pill in the trip header carries the trip's stage and opens the stage picker.
- **Source link.** Every "source" is a link to the page it names; none is plain text.
- **No stub rule.** In the build, a control either does its job or is not shown. "Coming soon" items are
  the only exception, and they are tagged.
- **Actions persist.** (Rounds 9 and 10.) An action that reports success leaves evidence that survives
  closing and reopening the surface: a renamed trip is renamed in the header and the Trips list, a removed
  collaborator stays removed, a saved preference reopens as saved, a dialog reopens with what was last
  saved. A success message with no lasting change is a bug.
- **Switches flip in place.** A switch inside a sheet changes where it is tapped and never replaces or
  reloads the sheet around it.
- **Edit is bound to its object.** "Edit" on a card opens that card's own values, names the object at the
  top ("Editing · Delhi → Lisbon") and saves back to the same card. Only "New" creates a card, and the
  list count follows.
- **Quick chips filter.** A chip above a list is a filter, never decoration: it narrows or re-sorts the
  list, shows "Filtered · n of m" with one "Clear the filters" action, and holds across re-renders.
- **Selection drives the button.** Where a list has ticks (Trip Optimization), the action button counts
  them ("Re-plan with 2 selected"), is disabled at zero, and applied rows are marked "Applied".
- **A re-plan shows what it changed.** After any re-plan (new search values, a Remix, ticked suggestions,
  a carbon target) the result carries a banner naming the change, with Undo, and the header reflects the
  new values everywhere they are quoted.
- **Sliders hold.** A slider keeps its position, shows its value as text beside it ("Target ≈ 2,312 kg"),
  and never re-renders its own container while being dragged.
- **Item-type label.** Every detail sheet starts with a type pill (Flight, Hotel, Activity, Place, Shop,
  Product, Restaurant, Walking tour, Event, SIM, Transport, Insurance), as the live modals do.

**Pill and badge parity by section (round 10, dedicated audit).** A separate auditor compared only the
pills on cards, rows and detail sheets: 146 live pill types, 138 already matched. The eight that were
missing are now in the design, and one was moved:

| Section | Pill added or corrected |
|---|---|
| Places to see | "Check weather" and "Day trip" attribute tags |
| Shopping Avenue | "Accessible"; specific categories (Market, Craft, Textile, Food & drink) instead of one "Shopping"; "To buy" and the "Where to buy" block only on products, never on a shop or market |
| Gastronomy | "Hidden gem"; dish chips state the level and the number ("Calories: high · ≈ 520 kcal") |
| Best-value package | City chip on each included line |
| Getting Around | Airport code badge (LIS) and "Tourist transport" / "Public transport" chips |
| Packing list | "Authority" tag on rule sources; six groups as in the live app |
| Flights | CO₂e as a chip on the card, green when below the route's typical figure |
| Currency & Forex, Visa, Insurance | "Cash dependency", prohibited items and "Senior cover" as chips, not sentences |
| Every detail sheet | Item-type label |

### 5.6e Draft 11: the v6 layout is fixed; the live header and footer are carried on top of it

**Owner decision (31 Dec).** The design, component and element layout of prototype v6 is the best version
and is the base. Nothing in it moves, is renamed or is replaced. Every later change is an addition on top
of it. A parity fix that would need a layout change is solved inside the existing layout instead (a row in
a menu, a line on a card, a chip in a sheet).

**Header (carried from the live app without changing the v6 header).** The live header holds: logo,
Trips, Explore, Alerts, Near me, Play, You, Admin, a language selector (7 languages), a light/dark button,
the level chip ("Lv 4"), the avatar with the account menu, the notifications bell and an "Admin" role badge.
Where each one lives in the new design:

| Live header element | New design |
|---|---|
| Logo (home link) | Logo, same place |
| Trips, You | Tabs, unchanged |
| Explore | Home tab (the search form and the discovery rails) |
| Alerts, notifications bell | Inbox tab: Price watches and Notifications, with the unread count on the tab |
| Near me, Play | Home and You entries; each opens its sheet |
| Admin (nav item and role badge) | You row and account-menu row, shown to admins only, with the "Admin" badge |
| Language selector | Account menu row "Language · English" (opens the 7-language list) and You → Appearance |
| Light/dark button | Account menu row and You → Appearance |
| Level chip | Account menu row "Level 4 · Play"; hidden when the user hides Play |
| Account menu (Account, Preferences, Feedback, Sign out) | Account menu, same four plus the rows above |

On desktop widths of 1560 px and more, where the v6 header has free space, language, light/dark, the level
chip and the Admin badge also show as small controls beside the avatar. Below that width, and on tablet, the
header is exactly v6. On the phone Home screen the same three small controls sit between the logo and the
avatar, in space that was empty.

**Results header.** As live, the title names the route ("Delhi → Lisbon"), the line under it gives dates and
travellers, and a status reads "Planning…" while sections load and "Done" when all are ready. Edit search,
Refresh and Share stay where v6 put them. Changing From, the dates or the nationality in "Your search", or
picking another day in the fare calendar, changes this header and the visa text.

**Footer (carried from the live app, one footer on every screen, signed-in or not).** Three lines:

1. "Made with ♥ in Berlin"
2. "Some results are AI generated and may contain mistakes."
3. "Place data © GeoNames (CC BY 4.0) · Airport data: OurAirports · Weather by Open-Meteo · Maps ©
   OpenStreetMap contributors · Privacy choices"

Each credit is a link to its source; Privacy choices opens the consent sheet. The live line "Flag art by
Twemoji (CC BY 4.0)" is not carried because the new design uses no flag images; it returns if flags do. The
footer sits at the end of the scrolling content (the end of the section pane in the planner), never fixed.

**Cards, round 12.** The pills audit found 184 of about 193 live pill types on the card, 8 only in the
detail sheet and 1 missing. Now on the card:

- Shopping: "What to buy" chips, where it is, opening hours, price range (estimate), best time.
- Gastronomy: "Must try" dish chips and the area; markets show their hours.
- Places: highlight chips, a one-line description.
- Activities, walking tours, events: where they start and a one-line description.
- Insurance: deductible and the three cover points on every card, not only from the second.
- Flights: a layover of four hours or more labels its chip "Make the most of your layover".
- Price watches: travellers and the flexible-dates tag ("±3 days").
- Tips: the severity dot carries its word.
- A place's detail sheet has an About paragraph; an item opened from the best-value package says why it is
  in the package.

**Behaviour, round 12.**

- Departure and Return are two fields; editing either keeps the other.
- The watch kind chips hide the other kinds and the counter follows ("Showing 1 watch · Active (1)").
- Edit watch shows the price story, target and kind of the watch it was opened from.
- A date being watched is marked on the flight watch only.
- "Help improve Argonaut" is one value, whichever sheet shows it. It starts off.
- Trip-style captions follow their sliders after leaving Home and returning.
- A collaborator's role label follows the role select; removing them clears their presence line.
- The diet selector changes the Food line of the carbon estimate.
- Sample numbers agree with each other (prep progress on Overview and Prep, Play points and countries,
  watch history).

**Round 13 additions.** Pills audit: about 255 of 264 live label types on-card; the rest and 14
contradictions fixed. Results side: no section, dialog or filter missing, three controls with a wrong
result. Rest of app: one minor control missing, 18 behaviour defects. The rules they produce:

- **A card never disagrees with its own detail sheet.** Deductible, medical cover, source, price a night:
  the card and the sheet read the same field. (Insurance, stays and watches failed this in the prototype.)
- **A grade matches its own thresholds.** Travel Ease 74 is "Easy" because the card itself says Easy is 71
  and above.
- **A status agrees with the history under it.** A watch that says "Checking for the first time" has no
  history rows; "Sold out" appears in the status and in today's row; the price a night is one number.
- **A pill sits on the item it describes.** Transport mode (public transport, taxi and rideshare, rental
  car) is on each transport card, not on the airport line; "To buy" marks products only; section-level
  loose tags are not allowed.
- More on the card, as live: flights show every leg's duration and stops and a "Stop: 4 h 20 m in Doha" tag;
  walking tours a one-line description; getting-around cards their coverage, hours or requirements and a
  tip; SIM and insurance cards the provider; events their venue; markets their hours and "Known for" chips;
  the product card its "Where to buy" chips; watch cards without another status show "Watching"; the
  whole-trip watch shows its total.
- The trip Overview in Planning shows **Plan completeness** with its five named checks (Flights, Stay, Days
  planned, Visa checked, Packing list), as live; "Getting ready" is not shown once the trip is on the road
  or over.
- **A price watch opens in the context it was tapped from.** From a stay card it is a stay watch with the
  stay's price story; from an activity an activity watch; from My Plan, a saved plan or the trip Overview a
  whole-trip watch. Alert mode, "Email me too" and "Include nearby dates" are kept per watch.
- **Loading a saved plan** names My Plan after it; a plan saved in the session gets the same View and Delete
  as any saved plan.
- **Recent searches** restore origin, destination, stops, travellers and month, and replace any stop already
  on the form.
- **Compare** uses the destinations typed.
- **"Follow my dates"** derives the stage from the dates: over = Memories, under way = On the road, 14 days
  or fewer to go = Ready, otherwise Planning; no negative day counts.
- **Removing a collaborator** clears them from the Overview, the header avatars and the presence line at
  once.
- **"Re-plan this trip"** from a watch opens the plan and re-runs it; without a plan it says so.
- "Your search" refuses a return date before the departure; a remix to "a week later" moves the header
  dates; the footer carries Feedback on every screen; language is one value across the account menu, the
  header control and Appearance; a Passport or Nationality field has a clear (✕) button.
- Small things that must also hold (round 13, minor): the quick converter works in both directions; the
  local-currency line and "% of budget" on Money are computed from the running total; a suggested budget
  updates the Trip style summary and is kept; the traveller line follows the passport as soon as the sheet
  closes; the day's mood chip is kept; "Copy link" adds the share to My shares; an expense can be dated
  before or after the trip days; the Account email has its own Save (with a confirmation link); a dream idea
  can be renamed, moved to another stage and price-watched from its sheet; Pause inside the watch editor
  pauses that watch.
- A long layover is labelled "Make the most of your layover" only from six hours, the point where the
  layover sheet itself says leaving the airport is worthwhile.

**Round 14 and the three other ways to start (captured from the running app).** Round 14: pills 238 of
about 240 on the right card; results side nothing missing and no major finding; rest of app nothing missing,
one feature reduced to a message (Recap map zoom) and four wrong-result controls. All fixed in the prototype.
The owner then asked for Surprise me, Compare and From a link to be checked against the live app by running
them. Their forms were already carried; their **result screens** were thinner than live and are now specified
as follows. The layout stays the v6 Home card with its four mode chips; results render inside that card.

*Surprise me.* Required: Flying from and Nationality (the button says why if either is empty). While it
runs the button reads "Finding destinations…" and placeholders show. Result: "Your personalised picks",
five cards. Each card: city and country; a visa status pill (Visa-free, Visa on arrival, e-Visa, e-Visa
needed, or "Check the visa rule" when unknown); one weather sentence with the temperature range for the
travel month and "typical for the season"; approximate flight time from the origin; a cost range tagged
"AI estimate, not a quote" with "Whole trip for N travellers, flights included."; two reasons it fits the
chosen interests; "Plan this trip →", which opens the planner with that destination filled in.

*Compare.* Two or three destinations, From, trip type, dates, nationality, budget, travellers (adults,
seniors, children, infants and accessibility needs), interests and ways to get there. Needs From,
nationality and at least two different destinations. While it runs the heading reads "Comparing…" and the
table shows its row labels with placeholders. Result: one table, a column per destination (city, country),
with these rows and a "Best" marker on the winning column of each row where there is a single winner:
- Est. trip cost / person: amount, "estimate" tag, "Under budget" or "Over budget" pill when a budget was
  given, and the line "Adds the flight price shown below and our reference daily spend (stay included) for
  each day. Budget compared by this estimate, not a fact."
- Cheapest flight / person: price, then stops · duration · airline.
- Hotel / night (per room): typical price, then "from … (well reviewed)".
- Weather: high / low with a "climate estimate" tag, then "N of M days poor".
- Visa: status with an "AI — check official site" tag, then fee and maximum stay.
- Travel Ease: score out of 100 with its word (Easy, Moderate). Safety out of 20. English out of 20.
- Typical daily spend / person (incl. stay).
- "Plan this trip" under every column.
Footnote: "Est. trip cost is an estimate, not a quote; each column says what it adds up. A fare marked
'estimate' was written by AI. Your budget is compared with the cost for all travellers." Each column loads on
its own and can be retried.

*From a link.* Input: one box for a link or the text itself, up to four screenshots (drop, choose or
paste), three examples that fill the box, and "Find the places", disabled while the box is empty. Under the
box a line says what we will do with what was typed: "Text — we'll pick out the places", "Link — we'll read
the page", and for a video link also "We'll watch this video. For a long one, we read the first 5 minutes."
and "We send the video to Google's AI to read it — we don't store it." While reading: a status card with the
step, "Usually 5–10 seconds · Ns so far" and "Cancel (Esc)". If nothing is found: "We couldn't spot any
places — try pasting the part of the article with the list." with "Paste the text". Result, "Here's what we
found":
- title and one-paragraph summary of the source, the source name ("Your pasted text", the site, or "Your
  screenshots") and "Read just now — N places found";
- a map with a numbered pin per place and zoom buttons (pins of unticked places are dimmed);
- "Your route": each stop with its nights and − / + buttons, then "N nights in total — the source suggests
  about M days.";
- places grouped by stop, each group with All / None; each place has its number, an include checkbox, the
  name with a rename button (inline field, Enter saves, Esc cancels), an "Approximate" tag, a note such as
  "day trip to Sintra" where the source implies one, the quoted words it was found in, a one-line
  description, and on multi-stop routes a "Stop" selector that moves it to another stop;
- trip fields: From (required), Leaving on with the computed "Back <weekday, date>", Nationality, Budget
  ("For the whole trip and everyone travelling."), travellers, the interests read from the source, the hint
  "Add where you're flying from." until From is filled;
- "Start over" and "Plan this trip (N places)", where N follows the ticks and the button is disabled until
  From is filled and at least one place is ticked. Planning carries the origin, the stops with their nights
  and the ticked places into the search.

*Hand-off (checked on the live app; corrected in round 19).* "Plan this trip" from a Surprise me pick does
not start a search: it switches to the Plan a trip form with origin, destination, dates, trip type and
nationality filled in, so the traveller can check and press Plan. From a Compare column it starts the full
search at once with those same details and opens the results.

Rules from round 14: a product card (To buy, Where to buy) is a product, never a shop; "Day trip" marks
out-of-town places only; a long-layover chip is amber, a short one grey; deleting a watch works the same
from its card and from its edit sheet; a tick in Prep and the same step on the Overview are one value;
removing a collaborator survives a role change; Feedback cannot be sent without a rating; one leaderboard,
and the badge count equals the earned badges shown; "One way" in the search dialog disables Return and
relabels the header and flight cards; Enter adds a packing item; Recap map zoom really zooms.

**Round 15 (narrow).** The minor items left open after round 14 are closed in the prototype, and they add
these rules: an invitation or follow request that is accepted or declined shows that result in place of its
buttons and keeps it; like and save are toggles that stay; a moderation action leaves its result on the row;
Archive puts an "Archived" label on the trip in Trips and the menu then offers Unarchive; the share sheet's
date line says what the switch currently does, and a share made with exact dates is listed that way; the
destination hint under "To" follows what is typed; the route line and the Trip style summary refresh when a
form field is committed; changing trip dates also moves the Prep due dates; a Prep step marked "N/A" leaves
the count's total; the travel profile shows the party actually saved; an expense whose category changes
takes the new category as its title unless the user typed one; Appearance always shows a time zone.

**Round 16 (one independent auditor driving the running app).** About 450 live items were checked against
the prototype; 16 were missing or wrong and are now in the design. Everything below is additive to the fixed
layout.

*First-run setup (was missing; specified in full from the app's own source, same keys, order and copy as
Android and iOS).* A signed-in person who has not finished setup is taken to it once per browser session.
Finishing or skipping marks it done, so it never comes back by itself. It is a full-screen page on the web
and a full-height sheet on phones, outside the normal navigation. Every step shows "Step N of 5" with a
five-segment progress bar and "Skip setup" in the header. Each step is reported to the account as it is
shown, so setup resumes at the same step on any device with the note "Welcome back! We kept your place, so
you can pick up where you left off." While the account is being read, a placeholder block is shown. Focus
moves to the step for screen readers.

1. **Welcome.** "Welcome to Argonaut", "Plan trips with AI: flights, hotels, activities and a day-by-day
   itinerary, all in one place.", "Six quick questions tailor Argonaut to you. You can skip any of them.",
   and "Get started".
2. **How do you travel?** Six questions, one per screen, each with a six-segment bar, "Question N of 6",
   "Choose one" or "Choose all that apply", options as full-width cards (radio or tick-box, with a check
   mark when chosen), and Back, Skip and Next. Next is disabled until something is chosen; Skip clears that
   question's answer; Back on question 1 returns to Welcome; the last Next reads "See my type". Answers are
   kept on the device as they are made.

   | # | Question | Kind | Options |
   |---|---|---|---|
   | 1 | Who do you usually travel with? | one | Solo · With a partner · Family with kids · Friends group · For work |
   | 2 | What's your usual spending style? | one | Shoestring · Mid-range · Comfort · Luxury |
   | 3 | What do you love doing? | many | Food · History & culture · Nature & outdoors · Adventure & sports · Nightlife · Shopping · Art & museums · Beaches & relaxation · Photography · Wellness |
   | 4 | What pace do you like? | one | Relaxed · Balanced · Packed |
   | 5 | How do you plan? | one | Book far ahead and hunt deals · Plan loosely · Spontaneous, last-minute |
   | 6 | Anything we should plan around? | many | Wheelchair / Mobility aid · Visual impairment · Hearing impairment · Cognitive / Neurodivergent · Travelling with infants · Dietary needs |

   **Result.** "Your traveller type" with the type's name and one-line description, "Also a bit of" with
   the secondary types, "Not you? Change answers" (back to question 1 with answers kept) and "Continue".
   When nothing scored: "You skipped every question, so we started you with a broad mix. You can retake the
   quiz any time." The eight types: Budget Backpacker, Family Traveller, Luxury Traveller, Adventurer,
   Culture Seeker & Foodie, Business Traveller, Relaxation Seeker, Accessible Traveller.

   **Scoring (must be identical on every client).** Each chosen option adds points: Solo → Backpacker 2,
   Adventurer 1 · Partner → Relaxation 2, Luxury 1, Culture 1 · Family with kids → Family 4 · Friends →
   Adventurer 2, Backpacker 1 · Work → Business 4 · Shoestring → Backpacker 3 · Mid-range → Culture 1,
   Family 1 · Comfort → Relaxation 1, Business 1 · Luxury → Luxury 4 · Food → Culture 2 · History & culture
   → Culture 2 · Nature → Adventurer 1, Relaxation 1 · Adventure → Adventurer 2 · Nightlife → Backpacker 1 ·
   Shopping → Luxury 1 · Art & museums → Culture 1 · Beaches → Relaxation 2 · Photography → Adventurer 1,
   Culture 1 · Wellness → Relaxation 1, Luxury 1 · Relaxed → Relaxation 2, Family 1 · Balanced → Culture 1 ·
   Packed → Adventurer 1, Business 1, Backpacker 1 · Book ahead → Backpacker 1, Family 1 · Plan loosely →
   Culture 1, Relaxation 1 · Spontaneous → Adventurer 1, Backpacker 1 · Travelling with infants → Family 3.
   The four accessibility needs and Dietary needs score nothing. The highest score is the primary type;
   ties go to the earlier type in the list above; with no score the type is Culture Seeker & Foodie. The
   runner-up is a secondary when its score is at least 60 % of the primary's. Accessible Traveller never
   scores: it is added as a secondary whenever an accessibility need is chosen.
3. **Home and passport.** "Tell us where you fly from and which passport you hold, so we can check visas and
   find the right flights." Home airport (the airport search field, "City or airport code", hint "Kept on
   this device to start your searches from home.") and Passport (the nationality search field, "Your
   nationality, e.g. Indian", hint "Used to check visa rules. Saved to your preferences.", pre-filled from
   preferences). Back, Skip, Next.
4. **Stay on top of your trips.** "Get trip reminders and price-drop alerts. You can turn each one off in
   Settings." Not yet asked: "Not now" and "Allow notifications" (the system prompt appears only after this
   press, then setup moves on). Already allowed: "Notifications are on." and Continue. Blocked: "Your
   browser blocks notifications" with "To get alerts later, allow notifications for this site in your
   browser settings." and Continue. Where notifications cannot be requested at all, this step is left out
   in both directions.
5. **Plan your first trip.** "Search for a destination, or ask Argonaut to surprise you." Two large
   choices: "Plan my first trip" (opens the search form) and "Just explore" (opens Home), plus Back. Either
   one saves and finishes, showing "Saving…" with the choices disabled. If saving fails: "Couldn't save your
   preferences to your account" / "Your answers are kept on this device. Your interests, spending style,
   travel group and passport didn't reach your account." with Retry and "Continue without syncing".

**What finishing saves.** The answers are merged into the existing preferences and never wipe anything:
interests and accessibility needs are added to what is there; spending style sets the budget category
(Shoestring low, Mid-range and Comfort medium, Luxury high) only if that question was answered; the party
comes from question 1 (Solo 1 adult, Partner 2 adults, Family 2 adults and 1 child, Friends 3 adults, Work 1
adult) only while the account still has the default party; "Travelling with infants" guarantees at least
one infant; pace goes to the search form; the passport goes to preferences; the home airport stays on the
device and pre-fills "From". The traveller type is stored on the account and finishing earns the starter
XP. "Skip setup" marks setup done and skipped, with no reward.

**After setup.** The coach-mark tour opens once, shortly after, and again on request from You ("Replay the
tour"): in the live app it points at Trips, Explore, Alerts, Play, You and "Start a trip"; in the new
layout it points at the matching places (Home search, Trips, Inbox, You, My Plan). You shows "Traveller
type · <type>" and reopens the quiz; the travel profile shows the type, "Also like: …", what the answers
added, and "Retake the quiz".

*Near me results (was a static example).* After "Use my location": "Found N places near <city>." with
Refresh, the resolved location and distance from the traveller, and four counted groups (Places to see, eat,
shop, stay). Each card carries Rating, review count, Price where known, Distance, an "Open now" or "Closed"
pill where known, a one-line description, "View details" and "Open in Google Maps". The detail sheet shows
category, rating, price, distance, status, address, About, opening hours for each weekday and links (Website,
Open in Google Maps). "Places from Google Maps" closes the list. The See / Eat / Shop / Stay tiles filter the
groups. Nothing here is stored (§ privacy rules unchanged).

*Set a new password at first sign-in (was missing).* An account an admin created signs in with a temporary
password and sees only "Welcome, <username>! Please set a new password to continue." with Temporary
password, New password, Confirm new password and "Set password & continue". Nothing else opens until it is
done. The admin "Create user" form therefore has Username *, Email (optional), Temporary password *, an
"Admin privileges" switch, Create and Cancel.

*Smaller additions.*
- Public pages come in four kinds, each ending in "Plan your own trip": a trip (flights, stay with rating
  and amenities, the day-by-day plan with item links, "Download trip card"), a trip recap, a trip status and
  a quiz score ("Cuisine quiz: 5/5 · 5 Correct · Shared by …"). A finished quiz offers "Share score".
- My Plan rows carry their actions: a flight shows its outbound and return legs with "Book this flight" and
  "Watch fare"; a stay "View & Book" and "Watch price"; an activity "Book" and "Watch price"; a restaurant
  "Details".
- "Where the money goes" shows a percentage beside each amount ("<1%" for tiny shares), the stay sum as
  "nightly rate × nights (N) × rooms (N)", who the total is for, the estimates note when it applies, "We
  assumed 1 room: one for every two travellers." and "Meals and local transport are not included."
- Trust and verification reads "N of M selected items independently confirmed · K prices are estimates" and
  "Items we could independently confirm are marked. Unmarked items are AI-generated — verify before booking."
- Trip Optimization separates findings no re-plan can fix: "Only you can act on these", with the finding and
  a "What to do:" line, and no tick box. Tickable findings are grouped "Still needs your attention",
  "Worth a look" and "Nice to have", each with its count.
- The trip dates sheet has "Clear dates" and the hint that an empty end date means a one-day trip.
- The footer on every page, including sign-in and public pages, credits "Flag art by Twemoji (CC BY 4.0)".
- The visa card shows a "Confidence: high / medium / low" tag beside the visa type when the source gives one.
- Admin invite codes take an optional note; with no codes the list says "No invite codes yet."
- A price story also shows "First seen: <price>" and a one-tap suggested target: "Alert me at or below
  <price> — N of your last M checks were at or below this."
- A restaurant's detail sheet uses the headings "Why eat here" and "About", and every restaurant shows a
  Calories tag.
- After each Jason answer the suggestion chips change to three follow-ups about that answer.

**Round 17 (a second independent auditor: phone viewport, every dialog, accounts, and setup compared with the
source).** About 4,300 live lines and 70 screens were compared; 15 gaps were found and are now in the design.
Setup steps 1–5 and their scoring matched the source.

*Multi-city flights (was one ordinary list).* With more than one city the Flights section becomes a leg
picker: a header "Multi-city trip — pick one flight per leg (N/M selected)" with the running total, then
"Leg N · City → City · date" for every hop including the way home, each with its own flight options. An
option shows Depart, stops, the source, airline and flight number, route, times, duration, any layover with
"View Layover Details", price per person, "View details on Google Flights", "Compare on Skyscanner · Kayak"
and Add / Added. One option per leg; the chosen legs together are the flight line in My Plan.

*Account creation and recovery (was a toast).*
- Sign-up fields: Username ("3-20 lowercase letters, numbers or underscores."), Email, Password with a
  strength meter ("Strength: very weak / weak / fair / good / strong" plus hints: use at least 10
  characters, longer is stronger, mix letters, numbers and symbols, avoid repeated characters, avoid
  sequences like abc or 123, don't include your username or email), Display name (optional), Invite code,
  "Create account", and "Already have an account? Sign in".
- "Check your email": "We sent a link to <email>. It works for 30 minutes.", the spam-folder hint, a
  "Resend in 58s" countdown that becomes "Resend email" then "Sent. Check your inbox.", and "Back to sign in".
- The emailed link ends in one of: "Email confirmed" with "Go to your account" (which signs in and starts
  setup); "This link has expired…" or "Your email address changed since this link was sent…" with an email
  field and "Send a new link"; "That link is not valid." with "Create an account"; "Your email is already
  confirmed. Sign in to continue."; or "Switch account?" with "Sign out and switch" / "Stay signed in".
- Signing in before confirming shows "Confirm your email first" with the masked address and "Resend
  confirmation email".
- Social sign-up finishes on "Choose your username" (username, display name, invite code, "Signed in as
  <email>"). Providers not yet switched on say "<Provider> sign-in is coming soon — use your username and
  password for now."
- Forgot password: after "Send reset link", "If an account uses that email, a link is on its way. It
  expires in 30 minutes." The link opens "Choose a new password" (New password, Confirm new password, "The
  passwords don't match.", "Change password", then "Password changed — other devices were signed out" and
  Continue). A link without its token says so and offers "Request a new link". Where email reset is off:
  "Password reset by email isn't available right now. Please contact the administrator."

*Sharing (was a simpler sheet).* Every share sheet (plan, recap, status) says "Choose what the link shows.
Your email, nationality and visa details are never shared." and, for plans and recaps, "Always shown: the
title, destination, number of days and the items in your plan." Under "Also show": Dates as a three-way
choice (Hide dates / Month and year only / Exact dates, with "Link previews never show more than the month
and year."), "Where I'm travelling from" and "My name" (status: "My name" only). "Create link" becomes
"Update link"; once a link exists the sheet shows the Share link field, Copy link, Download card, Download
story card, X, Facebook, WhatsApp, LinkedIn and "Stop sharing" ("Link removed. It no longer works.").
Public pages: the trip page also carries summary chips (origin, travellers, planned total, interests,
counts), Morning / Afternoon / Evening rows with times for each day, "Est. itinerary cost … / person",
"Activities (N)", "Free Walking Tours (N)", "Staying Connected" and "Shared read-only — personal details
are never included."; the status page shows "Trip status", "Day N in <place>", who shared it and "Plan your
own trip"; a removed or mistyped link shows "This shared trip isn't available / The link may have been
revoked or mistyped." with "Plan your own trip".

*Smaller additions.*
- On the setup result, each "Also a bit of" type is a small card with its name and description.
- The tour has Skip tour, Back and Next, and ends on "Get started". Its stops cover everything the live
  tour covers, mapped to this layout: Search or ask, Your trips, Start a trip, The plan, My Plan, Inbox,
  Play, You.
- "Watch the whole trip" / "Watch prices" on a trip opens "Want us to watch these prices? We'll check them
  for you and tell you when one drops.": suggested watches, each with a reason ("You picked this for your
  plan", "Your trip total", "Your trip starts soon"), tick boxes, "Not now" and "Watch N". Rows then read
  "Watching" (or "Already watching"), the button reads Done, and a watch limit is explained.
- "Drops caught" opens a summary: the amount, "N drops caught", "N targets hit", best catch, milestones
  with progress, the caveat that it only becomes money if you book at that price, and Share ("Share your
  catches" with a card preview and "Download image"). A caught drop is announced as "Price drop caught" (or
  "Your target price is here"): "Caught a drop of <amount> (<percent>)", the price now, XP and any badge,
  the observed-prices note, and See price story, Book, Share, Close.
- Empty states use the live wording: "No expenses yet. Add the first one above."; "No entries yet. Write
  about your day."; "Nothing is being watched for this trip yet." with a link to Inbox watches; "Just you so
  far. Invite someone to edit together."; "Your first drop will show here".
- Failure states: a search that cannot reach the server shows the failure in the "Your search" panel and
  leaves sections empty, never stale results; My Plan says "The footprint isn't available right now." when
  the carbon figure cannot be worked out; a section that fails alone keeps its own message and Retry.
- Activities can carry "International day trip" as well as "Day trip".

**Round 18 (third independent auditor: fresh desktop searches, the three other ways to start, Near me, the
assistant, Admin, Play, account screens).** About 600 live items checked; no major gap, 12 minor ones, now in
the design:

- **Admin, users.** "Reset pw" opens a form: "Setting a new password for <user>. They will be required to
  change it on next login.", New password * ("Min. 10 characters"), Confirm password * ("Repeat the new
  password"), Reset password, Cancel. The admin's own row reads "Reset own pw". Statuses are Active, Pending
  and Inactive. An inactive user's row offers only "Reactivate". Deactivating takes effect at once with an
  Undo (the live app has no confirmation; the Undo is our addition).
- **Emergency card.** When a number from the AI and our reference table disagree, a notice leads the
  section: "Contradicted by another source — <service>: the AI answer says X; our reference table says Y.
  Check official sources." The reference number is the one shown.
- **Jason, changes that need a re-plan.** Jason first answers "Just to confirm — tap below and I'll do it."
  with one action: "Re-plan your trip with these changes? (uses one search)". Nothing changes until it is
  tapped; afterwards Jason says what changed, with View. Small swaps he can make without a search keep the
  existing Apply / Undo pattern.
- **Jason, Copy.** Every answer has a Copy button that briefly reads "Copied".
- **My Plan.** "Archive plan" moves the working plan to Saved plans and empties My Plan (on desktop the plan
  name can also be dragged there). A plan loaded from Saved plans shows "Editing saved plan" with "Update
  plan" (overwrites that saved plan, never a duplicate) and "New" (starts an empty plan).
- **Near me, "Surprise me a little".** Turning it on looks again, returns a different set and tags every
  card "Hidden gem"; turning it off returns to the usual mix.
- **Carbon, "How we calculate".** Below the method summary: "What we counted" line by line (each flight leg
  with its distance, each stay with nights and rooms, local trips, meals, activities) with the amount and a
  Factor or Estimate tag; the nine Assumptions (cheapest listed flight; economy cabin; distance-band factor
  with non-CO₂ effects where Google's model has no figure; one room per two travellers; 40 % metro, 40 %
  bus, 20 % taxi when no transport is picked; straight-line distances between stops; trains between cities
  when no flight is picked; a typical day of food for the chosen diet; only boat trips, coach tours and
  drives estimated among activities); and Sources with their licences (UK Government GHG Conversion Factors,
  DESNZ, Open Government Licence v3.0, with the required "Contains public sector information…" line; Our
  World in Data, based on Poore & Nemecek (2018), CC BY 4.0; Argonaut assumptions, MIT).
- **Carbon planner.** Lowering a slider shows the target, "−N% vs now", and for the whole trip "Saves about
  X kg CO₂e, like not driving Y km in an average car" and "Z% of a 2 t yearly budget per person". Under the
  re-plan button: "Whole trip target X kg CO₂e (−N%). Runs a new search aiming for these targets and
  favouring lower-carbon flights, stays and activities. Your selections reset."
- **Walking tour detail.** Under a shortened provider description: "This is only the beginning of the
  provider's description. The rest is on their page."
- **Shop detail.** Has an About paragraph as well as Why visit.
- **Provider sign-in.** While returning from a provider: "Signing you in…"; after linking from settings:
  "Account connected."; when the provider's email belongs to an unconfirmed account: "Sign in with your
  password, then connect this provider from your account settings."; otherwise "Please start again." Sign-in
  started in the phone app ends on "Continue in the Argonaut app" with "Open the Argonaut app", the warning
  to continue only if you started there, "This link works on the phone where you started signing in." and
  "Sign-in didn't finish · Go back to the Argonaut app and start again."

**Round 19 (fourth independent auditor: Compare and the fare calendar driven live; the rest read from the
app's source, because the saved sign-in expired mid-run).** About 330 items checked; no major gap, 12 minor
ones, now in the design:

- **Compare → "Plan this trip" starts the search at once** and opens the results, carrying origin, dates,
  travellers, nationality and budget. (This corrects the earlier hand-off rule for Compare. Surprise me
  still fills the form for review.)
- **Compare without Flight among the ways to get there.** The flight row becomes "Cheapest transport /
  person", tagged "estimate", with "<mode> · <duration> · per person, each way".
- **Compare with incomplete data.** Under the cost: "partial — some costs unknown". Under the column title,
  in amber: "Missing: <list>". Missing cells show a dash, never a guess.
- **Fare calendar.** Picking another day asks in place: "Re-plan for <dates>? This runs a new search." with
  Cancel and Re-plan. Each day's tooltip reads "Re-plan for <day>". Nothing changes until Re-plan.
- **Browser alerts.** After a watch is saved the sheet offers, once: "Get a heads-up on this device too?"
  with "Allow browser alerts" and "Not now", and the line that it works while Argonaut is open in another
  window and can be changed in the browser. It is a live feature, not Coming Soon.
- **Hotel price watch.** The sheet says which listing is tracked: "Tracking: <hotel> on Google Hotels" and,
  when the names differ, "Your plan calls it "X"; Google Hotels lists it as "Y"." "Not this one?" opens
  "Other hotels on Google Hotels" to switch.
- **Watching an AI-estimated price.** "Our AI estimate was <price> — an estimate, not a live price, so we
  can't watch it.", then "Live prices we did find:" with "Watch this instead" on each.
- **Itinerary, "Tight schedule".** A day whose timings clash carries an amber "Tight schedule" pill that
  opens the reasons ("<activity> starts at HH:MM — later than planned", "Day N runs past 23:00"), worked out
  on the device from opening hours, visit lengths and travel time.
- **Recent searches whose dates have passed.** Amber "dates passed"; "Search again" is disabled with "These
  dates have passed — load it and pick new dates". Edit loads it with the dates moved to next week at the
  same length and says so.
- **From a link, review screen.** "Couldn't place this one / these N" with "Which town?", "or add it to
  <stop>" and "Leave out"; "Unsure about N — tap to include"; above the limit, "We'll plan the first N ticked
  places — untick a few to choose which."; for a video, a "Watch at m:ss" link on each place. Screenshot
  rules are stated where files are added (PNG, JPEG or WebP, 5 MB or less; HEIC cannot be read yet) and a
  file that breaks one is named and skipped.
- **Admin, "Reset own pw".** The form warns in amber that you are resetting your own password and will be
  sent to the change-password page on the next page load.
- **Today and shared plans.** After Check in: "N-day streak" beside the button and, on a first visit, a "New
  country" stamp. On a shared plan: "<name> just updated this" with Refresh.

**Round 20 (fifth independent auditor; the fullest live round: about 1,000 items driven, including From a
link end to end and 17 phone trip screens).** No major gap, 11 minor ones, now in the design:

- **Offline pack, once saved, shows what is in it.** "Saved <date, time> · <size>" with Refresh and Remove;
  emergency numbers per city with the date checked (police, ambulance, fire, tourist police, embassy,
  hospitals; an unconfirmed number reads "Phone number not verified — check the official website."); a
  "Show this to your driver" card ("Please take me to: <stay, area>", in the local language first); and a
  currency converter with an amount, "Swap direction" and "Rate from <date> (saved with your trip),
  approximate".
- **From a link → "Plan this trip (N places)" starts the search at once** with the loading line "Fitting
  your N places into the days — from <title>." Nights chosen on the review screen carry over exactly.
- **Results planned from a link** lead with a banner: "Planned around N places from <title> — all N are in
  your itinerary. Look for the "From your link" tags below." with Dismiss (when some did not fit: "N of M
  are in your itinerary" and "N didn't fit: show"). My Plan reads "Inspired by <title>".
- **Link review, route.** With more than one stop, each has "Leave out <stop>" (its places, nights and the
  place count drop) and then "Add <stop> back". A place we could not locate has a town field with "Place
  it", a stop picker (each stop, or Leave out), and on failure: "We couldn't find a town called "X". Check
  the spelling, or add the country (e.g. "Porto, Portugal")."
- **Travel Ease on a multi-city trip** says "N destinations", notes that each factor is "combined across
  your N destinations (nights-weighted)", and adds "By destination": one card per city with its score,
  grade, the five factors and a tip.
- **Play, global leaderboard.** Nobody is listed without opting in: "The global board shows handles only,
  and only for people who join. Want to be on it?" with "Choose a handle" and "Join the leaderboard". The
  profile stays private; friends boards need no handle.
- **Recap** has a "Finish recap" action; afterwards it reads "Recap finished".
- **Price-watch sheet says what will be tracked before saving.** Flight: the cheapest fare on your dates,
  per person. Stay: "<hotel> · N nights · N guests · N room" and the price shown now. Activity: "We'll look
  for X in <city> on GetYourGuide and Viator and watch its "from" price per person." and "For <day> — we
  stop checking after that day." Whole trip: "Your plan, as we'll count it" (flights as the cheapest fare on
  your dates; stay as nightly rate × nights × rooms; activities; SIM) and that estimates are fixed and never
  trigger alerts.
- **Alerts, "Search the web now"** opens a "Live web search" panel: prices found, "Searched for: …",
  sources, and "From a live web search just now. Prices change quickly — check the provider before booking.
  Not used for your price alerts.", with a dismiss button.
- **Weekly digest, when on,** reveals "Send it on" (weekday) and "Also push the weekly digest".
- **Jason and links.** A message containing a link gets "Plan a trip from this link", which opens From a
  link with it filled in.

**Round 21 (sixth independent auditor, final: the less visited sections, about 750 live items).** No major
finding; 7 minor ones, now in the design:

- **Head-to-head match page.** Each match row has "Open". The match screen shows "You vs <handle>", a state
  (Your turn, Waiting for them, Finished, Declined, Expired), the score "<you> to <them>", a result line
  (You won! / They won this one. / A draw.), "Accept and play" and "Decline" on an incoming challenge, and
  "Back to Play". A missing match reads "This match was not found."
- **Visa, "Official entry information: <country>".** One block per country. Travel advice is listed per
  issuer (US Department of State, UK FCDO, Global Affairs Canada), each with its own level, "as of <date>",
  source link and licence line (Open Government Licence v3.0 for the UK, Open Government Licence – Canada).
  When issuers differ: "Sources disagree on this — check the official site."
- **Delete account** is one dialog, effective at once: "This permanently deletes:" profile, settings and
  avatar; saved plans, searches and preferences; fare and price watches, alerts and devices; feedback, game
  progress and usage data. "This can't be undone. Download your data first if you want a copy." A password
  field ("Enter your password to confirm"), Cancel and "Delete my account". There is no 30-day delay and no
  emailed link (an earlier draft of this design said otherwise; that is corrected).
- **Download my data** downloads a JSON file to the device straight away (button reads "Preparing…"; on
  failure "We couldn't prepare your export. Please try again."). Nothing is emailed.
- **SIM, Starlink card** has its own "Add to Plan".
- **Leaderboard states.** An empty board: "Nobody here yet this week." A new handle: "You are not ranked
  yet. Play the daily quiz to get on the board." A failed load: "The leaderboard could not be loaded."
- **Daily AI allowance** reads "No daily limit" for each kind when the account has none (specified here;
  the prototype's sample account has limits).

Also confirmed in round 21: the live app has no Moderation tab in Admin, no 404 page (unknown addresses go
to Explore) and no keyboard-shortcut help; and Trending, Travel reads, Community and public profiles are
switched off on the server and redirect to Explore. In this design those stay as marked: Moderation and the
community surfaces are roadmap items, shown as Coming soon.

**The assistant is called Jason.** Everywhere the product said "Co-pilot" or "Trip co-pilot" it now says
Jason: the purple spark button reads "Ask Jason", the panel and the full conversation are titled "Jason",
the greeting is "Hi, I am Jason, your travel assistant.", and the allowance line reads "Questions to Jason".
Jason is the captain of the Argonauts, so the name fits the brand; it is a name for the assistant, not a
person, and the "AI generated" notices stay. All seven languages keep the name unchanged.

**What a card carries (round 11).** The round-11 pills audit covered the whole app (197 live pill types,
195 matched, no major gap) and the results audit found that some pills and links sat one tap deeper than in
the live app. The card rule is now explicit:

- A card shows **every** tag its item has, not the first three. The detail sheet repeats them; it never
  holds a pill the card lacks.
- A card names its **source** as a pill (Google Flights, Booking.com, the activity provider, "Web search"
  for a listing found online).
- Flight cards show both legs (flight numbers, times); stay cards show the total for the stay; activity
  cards show where they start.
- A card carries at most **two links** besides ADD: the primary outside action and one more (flight: Book,
  Layover details; stay: View & book, Watch price; activity: Book now, Watch price; food, places, shops:
  Visit site or Reserve, Open in Maps; SIM: Get plan). Everything else stays in the detail sheet.
- A trust label that would contradict another is not shown: a stay with a live price carries no
  "estimate" label; a price-level pill appears on a watch only when a level was actually observed.
- Sign-in methods that are not built carry "Coming soon", not a "Link" button. Admin role, status,
  feedback page and category are pills.
- A filter sheet reopens as it was applied, and its button counts filters that differ from the defaults,
  not keystrokes.
- Plan completeness responds to what the user did: "Visa checked" when the visa checklist is ticked,
  "Days planned" when days are in the plan.

**Bugs the click-everything pass found, now fixed in the design rules**

- A toast must never cover the control it confirms: on plan screens it sits just above the plan bar.
- One-way trips show no return leg and are labelled One way on every flight.
- Removing stops restores the nights of the first city; the form refuses more than 19 nights, more than 9
  travellers, or more infants than adults; an empty destination is refused with a message.
- Text typed into Jason is shown as text, never as markup, and long words wrap.
- Rows that hold a name and several buttons put the name on its own line on narrow screens.
- On dark backgrounds, text on green uses the dark ink (contrast was 2.1:1 with white).
- Small text buttons get a 44 px touch area even when the text is smaller.
- Save as a trip is disabled until the plan has something in it.
- A save must be visible afterwards: renaming, expenses, journal entries and goals show the new value at
  once, and an empty or invalid field is refused beside the field, not in a toast.
- A toast shown while a sheet is open sits at the top of the sheet and never stretches.
- Numbers that describe the same thing agree everywhere (package total, budget left, per-person fare).
- The stage of a trip decides its first tab; changing the stage opens that tab.

### 5.6f Parity audit: closing record (rounds 15 to 21)

This section is the record of how parity between the live app and this design was checked, what was found,
and what is knowingly left different. It is written for whoever builds the redesign: the rules themselves
are in §5.6d and §5.6e; this is the map.

**Method.** Each round used a fresh reviewer with no knowledge of earlier rounds. The reviewer drove the
live app in a headless browser with a signed-in session, captured what every screen, card, pill, badge,
dialog and link showed, and compared it against a frozen build of prototype v6 and against the app's source
where a state could not be reached with the account's data. Findings were fixed in the prototype, written
into this document as rules, and checked by an automated click-through (25 suites, desktop and phone
widths) before the next round. From round 19, write requests were blocked in the browser.

| Round | What it covered | Items checked | Major | Minor | Outcome |
|---|---|---|---|---|---|
| 15 | The minor items left open after round 14; Surprise me hand-off checked live | narrow | 0 | closed | Fixed |
| 16 | Whole app, desktop; new-user setup compared with source | ~450 | 3 | 13 | Fixed: setup quiz and traveller types, Near me results, forced password change |
| 17 | Whole app at phone width; account screens | ~4,300 lines | 3 | 12 | Fixed: multi-city leg picker, trip-status public page, Check your email; 3 specified in words |
| 18 | Fresh searches, the three other ways to start, Near me, Jason, Admin, Play, account | ~600 | 0 | 12 | Fixed |
| 19 | Compare and fare calendar live; the rest from source (sign-in expired mid-run) | ~330 | 0 | 12 | Fixed; Compare hand-off rule corrected |
| 20 | From a link end to end; 17 phone trip screens; Alerts, Play, You, Near me | ~1,000 | 0 | 11 | Fixed |
| 21 | Less visited sections: long-tail result sections, Play, You, Admin, public pages, routes | ~750 | 0 | 7 | Fixed |

No round came back with zero findings. The last four rounds found nothing major, and the findings moved
from whole screens (rounds 16 and 17) to single lines and rare states (rounds 18 to 21). Parity is therefore
stated as: **every feature, screen and flow of the live app has a home in this design; no known gap
remains; rare states not reachable with one account's data may still differ and should be checked against
the source during the build.**

**Where each live area stands.**

| Area of the live app | Checked in rounds | Standing |
|---|---|---|
| Sign in, sign up, email confirmation, password recovery, provider sign-in, forced password change | 16, 17, 18 | Matched; provider hand-back pages specified in words |
| New-user setup (six questions, eight traveller types, home airport, notifications), first-run tour | 16, 17 | Matched, compared with source (never run on the live account) |
| Plan a trip form, criteria panel, recent searches (including past-dated) | 14 to 20 | Matched |
| Surprise me, Compare, From a link (review, route, unplaced and unsure places, hand-off, results banner) | 14, 15, 19, 20 | Matched; Compare and From a link start the search at once, Surprise me fills the form |
| Results header, Brief, Travel Ease (single and multi-city), Remix and what-changed | 10 to 21 | Matched; Remix compared from source in 21 |
| Flights (fare calendar, filters, multi-city leg picker, layover plans), Stays, Activities, Places | 10 to 20 | Matched, including pills and badges on every card |
| Shopping, Gastronomy, Free walking tours, What's On, Guides | 12 to 21 | Matched |
| Day-by-day itinerary (Tight schedule, carbon per day), Trip Optimization, Best-value package, Budget planner | 10 to 21 | Matched |
| Carbon footprint (method, what was counted, assumptions, sources, planner) | 10, 18 | Matched |
| Visa (official entry information per country), SIM (incl. Starlink), Forex, Insurance, Packing, Tips, Facts, Getting around, Emergency card | 12 to 21 | Matched |
| My Plan (per-item actions, trust line, archive, editing a saved plan, export, share) | 11 to 20 | Matched |
| Price watches and Alerts (per-kind dialogs, hotel match, estimates, suggestions, caught drops, live web search, digest, browser alerts) | 14 to 20 | Matched |
| Trips list and a trip in every stage and tab (Overview, Plan, Prep, Money, Journal, Today, Offline, Recap) | 11 to 20 | Matched at phone and desktop widths |
| Sharing (trip, recap, quiz score, trip status, link removed) and public pages | 16, 17, 21 | Matched |
| Near me (results, detail, hidden gems) | 16, 18, 20 | Matched; Google-grounded results are never cached |
| Jason (answers, follow-ups, confirm before a re-plan, Copy, link in a message, allowance) | 16, 18, 20 | Matched |
| Play (daily quiz, packs, head to head and match page, leaderboard opt-in and states, badges, stamps) | 16, 20, 21 | Matched; quizzes were never played on the live account |
| You (profile, preferences, traveller type, notifications, devices, sign-in methods, your data, delete account) | 16 to 21 | Matched |
| Admin (Users, Feedback, Analytics, Invites) | 16, 18, 19, 21 | Matched; writes never executed live |
| Header, footer, language list, privacy choices, feedback form | 14, 21 | Matched; the prototype is English only, the build keeps all seven languages |

**Specified here in words, not built into the prototype** (they need a failing server, an empty account or
different sample data): the live empty-state wording per screen; failed search and failed footprint states;
the "International day trip" tag; "Watch at m:ss" and the over-the-limit note on the link review screen;
"N of M are in your itinerary" and "N didn't fit: show" on the link banner; provider sign-in hand-back
pages; "No daily limit" for an account without limits; leaderboard "not ranked yet" and failed-load lines;
the Download my data failure line.

**Corrections made to earlier drafts by these rounds.** Compare "Plan this trip" starts a search (it does
not only fill the form). From a link "Plan this trip" starts a search. Delete account is immediate with a
password, not a 30-day emailed flow. Download my data is an immediate file, not an email. Browser alerts are
live, not Coming soon. The assistant is named Jason throughout.

**Deliberate differences from the live app** (all additive, none removes a live feature): the v6 layout of
four tabs (Home, Trips, Inbox, You) with My Plan and the avatar; Undo after an admin deactivation (live has
no confirmation); Coming soon markers on roadmap items (Moderation, community surfaces, offline maps, menu
translation, transit map); sample data throughout under the profile "Asha (sample profile)".

**Not verified, and why.** Anything that writes to the live account was not exercised: playing a quiz or a
head-to-head match, saving a watch, creating a share link, check-in, finishing a recap, changing a photo,
downloading data, deleting anything. Other languages were not compared. Android and iOS were not part of
these rounds; the web↔Android parity rule applies at build time. Result-card popovers on a fresh multi-city
result were compared from captures, not re-driven, in rounds 20 and 21.

**For the build.** Treat §5.6d and §5.6e as the acceptance list: each bullet is a behaviour the new UI must
have. Where the prototype and this document disagree, this document wins. Where this document is silent,
the live app's current behaviour wins. The prototype (one HTML file, sample data, no backend) is the
reference for layout and interaction only; it is not code to ship.

### 5.7 juggernaut-design: our own design system (prerequisite, Phase 0)

**Owner direction (2026-12-30):** Argonaut gets its own design system, named **juggernaut-design**, so that UI
elements and behaviour are the same on web, mobile web, Android, iOS and other screen sizes. Its components
live in Storybook and are reused. It is the first step of this program; no redesigned screen is built before
its foundations exist.

**What exists today.** Colour tokens in `frontend/design/tokens.json`, generated to web, Android and iOS by
three scripts (`frontend/scripts/build-tokens.mjs`, Android `tools/web-sync/gen_tokens.py`, iOS
`tools/gen_tokens.py`); all three emit colour only. Beyond that the clients differ:

| | Web | Android | iOS |
|---|---|---|---|
| Type, spacing, radius, motion | ad hoc Tailwind classes | hand-written `Type.kt`, `Shape.kt`; no motion | hand-written `Typography`, `Spacing`, `Radius`, one `Motion` curve |
| Components | 13 one-off files in `components/ui/`, no component library | `Tp*` buttons, chips, cards, top bar, skeleton, empty and error states; no Sheet, Dialog, Toast or PlanPill in the design system | `VButton`, `VCard`, `VChip`, Skeleton, Toast, EmptyState, ErrorState, PriceText |
| Catalogue and picture tests | none; no Storybook, no Playwright in CI | Compose previews in 49 files; no screenshot-test tool | a previews file and recorded snapshot tests |

So juggernaut-design starts from real pieces. Its job is to turn the hand-written values into generated
ones and bring three sets of components to one specification.

**Three layers.**

1. **Tokens: one source for every platform.** The token file grows from colour only to colour, type scale,
   spacing, radius, elevation, motion (durations and curves), haptics, breakpoints (phone, tablet and
   foldable, desktop), stacking layers and minimum touch size. The three generators are extended to emit all
   of it, so a value is changed once and reaches every client. Semantic names only (`surface`, `text-muted`,
   `space-4`, `motion-quick`), light and dark designed together.
2. **Components: one specification, three implementations.** Each component has one written spec in
   juggernaut-design: name, anatomy, variants, states (default, hover, focus, pressed, disabled, loading,
   error), accessibility behaviour, copy keys and the telemetry name. Web implements it in React; Android's
   `Tp*` and iOS's `V*` are brought to the same spec and keep their code names, with a mapping table.
   Version 1 is the set the first phases need, not everything (the full table, as drawn, is in §5.7a and
   takes precedence over this list):
   Button, IconButton, Chip, Card, ListRow, TextField, the Bar, Tabs (navigation, section, filter), Sheet,
   Dialog, Toast, Skeleton, EmptyState, ErrorState, Badge (the existing verification and estimate labels,
   rules unchanged), PriceText, TopBar, BottomTabs, PlanPill, SectionHeader with its answer line,
   ProgressRing. Sheet and Dialog own focus trapping and stacking order in one place.
3. **Patterns:** the compositions this design repeats, documented once: the verdict, a "needs you" card, an
   answer-first section, filter chips with their sheet, a readiness step.

**Storybook.**

- Web and mobile web: every component and pattern has stories for each variant and state, in light and
  dark, at 360, 768 and 1440 px, and in English, German, Hindi and Bengali (the longest and the non-Latin
  cases). Accessibility checks and interaction tests run on the stories in CI. Picture comparisons use
  Playwright, added as a development dependency (free; no paid service), in a pinned container so Hindi and
  Bengali fonts render the same every run. The picture matrix is capped: every state once, and the theme,
  width and language variations only on the components where they change the layout.
- Storybook cannot run Compose or SwiftUI. The native equivalents are a component gallery screen in debug
  builds plus the existing previews, with screenshot tests in CI. iOS already records snapshots; Android
  gains a JVM-based screenshot tool with a record workflow in CI, since there is no local Android SDK. **[call]** each component's
  Storybook page also shows its Android and iOS screenshots from CI, so one page shows all three side by
  side and drift is visible.
- Storybook is a development tool: it is built by a new job in the docs workflow and published as a static
  site next to the developer docs. It is never part of the shipped app, so the app's content security policy
  and bundle are untouched.
- The first task of Phase 0 is a short trial: Storybook running on the current toolchain (Vite 6, React 18,
  Tailwind 3, the generated `tokens.css`, the `html.dark` theme class, lazily loaded languages, CI's Node
  version). If it does not fit, that is known before anything depends on it.

**Where it lives. [call]** Inside the web app's folder, at `frontend/juggernaut-design/` (component specs,
the web component library, Storybook, the mapping table to `Tp*` and `V*`). The production image builds
from `frontend/` only and the deploy decides what to rebuild from that folder's contents, so keeping it
there needs no change to the build or deploy. The token file stays at `frontend/design/tokens.json`: that
path is hard-coded in five places across the two native repos, each of which pins its own web commit, so it
does not move. A separate repository is the alternative (§10).

**Ownership and versions.** juggernaut-design has a changelog and a version number. A native repo records
which version its pinned web commit carries, and a token or spec change that would alter a native screen is
called out in the changelog so the pin is moved deliberately. Token names move from Tailwind families
(`gray-50`) to semantic names in one mapped step, with the old names kept as aliases until the last use is
gone. Layout uses start and end rather than left and right, so a right-to-left language can be added later
without rework; none of today's seven needs it.

**Rules that keep it a system.**

- App code may not use raw colours, arbitrary sizes or hand-rolled dialogs. A lint rule enforces it for new
  and touched code on each client (ESLint on web, detekt on Android, SwiftLint on iOS).
- A feature that needs something new adds it to juggernaut-design first, with its spec and stories, on web
  and Android together.
- A component is done when it has: spec, stories for all states, keyboard and screen-reader behaviour,
  reduced-motion behaviour, both themes, the long-text locales, tests, and its Android counterpart matching.
- Existing screens are not rewritten in one go. New work uses juggernaut-design from day one; an old screen
  moves over when a phase touches it; the clean-up phase sweeps what is left.

**Look, motion and imagery** (decided in Phase 0 from mockups, then recorded as tokens and stories):

- **Owner direction (2026-12-30): the look and navigation follow the food-delivery pattern users already
  know (Swiggy, Instamart).** Orange as the brand colour on white and light grey, green for add and plan
  actions, bold type, round category tiles on Home, section tiles and a category rail in the plan, item
  cards with an ADD button over the picture, and My Plan as a cart bar with a budget meter. We borrow the
  pattern, never another company's logo, artwork or name. Button and text colours are tuned so contrast
  stays at 4.5:1, which means a deeper orange than the reference apps use.
- One icon set, no emoji in labels; wide screens use their width (three-column plan, grid Home).
- Destination photos appear only where the real-image pipeline is switched on and returns one; otherwise the
  trip map is the hero. No stock, generated or placeholder art.
- Motion and haptics are short, off under reduced-motion, and native to each platform with no animation
  library: the verdict writing in, Add to plan flowing into the pill, the readiness ring closing, the
  existing price-drop and level-up moments, a light haptic on add, select and success.
- Mockups cover Home, Brief, a section, My Plan, trip Overview and You; light and dark; 360 px phone and
  desktop; English and Hindi. The canvas of seven phone screens shared on 2026-12-30 is the structural
  starting point, not the final look.

**Phase 0 is finished when:** five user sessions on the mockups are done and the visual direction is
approved; the full token set generates to web, Android and iOS, replacing the hand-written values; the
version 1 components exist on web in Storybook and match on Android (the ones Android lacks are built
there); Android has its screenshot tests; the Storybook site is published; lint rules are on; and one real
screen (sign-in, the simplest) has been moved onto juggernaut-design on web and Android, behind the new-look
switch, as proof. iOS takes the generated tokens in Phase 0 and its components in Phase 8, unless the owner
decides otherwise (§10). Phase 0's own implementation plan sizes the work; this document does not guess a
duration.

### 5.7a juggernaut-design as drawn in prototype v6 (draft 9)

This section turns the prototype into the system's first specification. It replaces the "Look, motion and
imagery" notes above wherever the two differ. Values are the prototype's; Phase 0 confirms them in mockups
and records them as tokens. Nothing here is built.

**Principles (the tests a component must pass)**

1. **Obvious without a manual.** One main action per screen, in the same place every time. A control looks
   like what it does. Labels are verbs and plain nouns.
2. **Colour carries meaning, never decoration.** Four meanings, listed below. A fifth is not added.
3. **Nothing floats over content.** Persistent actions are docked and reserve their space.
4. **Honest by construction.** Trust, estimate, tier and "Coming soon" labels are components with fixed
   wording, so a screen cannot improvise them.
5. **One anatomy per kind of thing.** One card, one detail view, one list row, one sheet.
6. **Quiet delight.** Motion confirms an action (ADD pops, the plan bar counts up, the readiness ring
   closes); it never decorates and is off under reduced motion.

**Colour tokens (semantic names; light and dark designed together)**

| Token | Light | Dark | Use |
|---|---|---|---|
| `page` | `#DCDDE6` | `#07080B` | Behind the app on wide screens |
| `ground` | `#F1F1F6` | `#121319` | Screen background, sheets |
| `raised` | `#FFFFFF` | `#1C1E27` | Cards, bars, fields on ground |
| `sunken` | `#E6E7EE` | `#0B0C10` | Fields, fact tiles, tracks |
| `ink` | `#1F2230` | `#F0F1F6` | Text |
| `muted` | `#676A7B` | `#A1A4B5` | Secondary text (4.5:1 on ground and raised) |
| `line` | `#E2E3EA` | `#2C2F3C` | Hairlines and outlines |
| `brand` / `brand-soft` / `on-brand` | `#D9480F` / `#FFEBDD` / `#FFFFFF` | `#FF8A4C` / `#3A2114` / `#1A0D05` | Discover, the wordmark, the primary action |
| `go` / `go-soft` | `#0C7F56` / `#DDF3EA` | `#4CC79A` / `#143328` | Add, added, save, accept; positive trust chips; the plan bar |
| `ai` / `ai-soft` | `#6A2BD0` / `#F1E9FF` | `#C9B2FF` / `#2B1F47` | Itinerary Studio, Jason spark, "Coming soon" |
| `logistics` | teal, hue 172 | lighter teal on dark | Logistics & Wallet tiles |
| `caution` | amber text `#9A4A00` on `#FFF0D9` | `#F2C879` on amber at 16 % | Caution pills, Predicted |
| `danger` | `#C92A2A` | `#FF6B6B` | SOS, official alerts, destructive confirm |

Colour by meaning: **orange** is the brand and the one primary action on a screen; **green** means the
thing is going into, or is in, your plan (ADD, ADDED, Save as a trip, the plan bar) and positive trust;
**purple** is anything the AI composes (Itinerary Studio, Jason) and "Coming soon"; **teal** is
logistics. Red is reserved for safety. Section tiles take their group's hue. Status is never colour alone:
every chip has words.

**Type.** One family (Plus Jakarta Sans in the prototype; Hindi, Bengali and Chinese use the platform's
matching weights). Base 15 px / 1.45, weight 500. Scale: caption 11 (800, caps, tracked), small 13, body
15, title 17–19, screen title 24–26, hero 30 on phones and 40–46 on desktop. Numbers use tabular figures.
Native clients map the same steps to their text styles and honour the system text-size setting up to
200 %.

**Shape, space and elevation.** Radius: 999 (buttons, chips, pills, the plan bar), 22 (cards), 14–16
(fields, fact tiles, option rows), 28 (sheet top corners, dialogs, the sign-in card). Spacing on a 4 px
grid; card padding 16; screen gutter 16 on phones, 24 from tablet up. Cards are flat with a 1 px line;
shadow is kept for things that sit above the page (sheets, dialogs, toasts). Minimum touch target 44 px
(48 dp on Android).

**Breakpoints and the four surfaces**

| | Phone app (Android, iOS) | Phone web | Tablet and foldable (app and web) | Desktop web |
|---|---|---|---|---|
| Width | under 600 | under 600 | 600 – 1199 | 1200 and up |
| Navigation | Bottom tabs: Home, Trips, Inbox, You | Same bottom tabs | Top bar with the four destinations | Top bar with search, the four destinations, My Plan |
| Plan screen | Icon rail (66 px) + one section | Same | Labelled rail (232 px) + one section | Rail (250 px) + section + a fixed My Plan / Jason column |
| My Plan | Docked green bar, opens a sheet | Same | Docked bar, opens a side panel | Always-visible right column |
| Jason | Spark in the search field and beside the plan bar; opens a sheet | Same | Side panel | Tab in the right column |
| Detail and forms | Bottom sheet, up to 88 % height | Same | Side panel 440 px, or a centred dialog (500 px) when the content is short | Same |
| Trip, Trips, Inbox, You | One column | One column | One column, 760 px | Two columns of cards, 1,040 px, tabs aligned to the same grid |
| Toast | Over the bottom bar; just above the plan bar on plan screens | Same | Same as phone | Bottom right |
| System | Safe areas, back gesture, haptics, share sheet, system text size | Browser chrome; no haptics; install prompt | Split view and fold-aware panes | Keyboard first: visible focus, Esc closes, `/` focuses search |

The phone app and phone web are the same design. They differ only where the platform does: the app has
haptics, the ongoing flight notification, offline storage and the native share sheet; the web has the
browser's alert permission and print. A component's spec lists these differences in one "platform notes"
row, so parity is checked there rather than rediscovered per screen.

**Components, version 1 (replaces the list above)**

| Component | Anatomy and rules | Variants and states |
|---|---|---|
| Button | Pill, 46 px, weight 800 | Primary (brand fill, one per screen), Go (green fill: add, save), Secondary (outline), Quiet (text), Danger; sizes md and sm; loading, disabled |
| Chip | 34 px pill, outline | Filter (on = ink fill), action (leading icon), link-out (ends with ↗) |
| Tag pill | 11 px, weight 700, not tappable | Neutral, category (outlined), good, caution, from-link |
| Trust chip | Fixed wording only: "Verified", "Live price", "Found online", "Official · as of <date>" | Opens "How we checked this"; never rendered for weaker results |
| Estimate label | The word "estimate" beside an AI-written price | — |
| Tier chip | "Observed", "Predicted", "Unavailable" | Observed is followed by source and age |
| Coming-soon tag | Purple, caps, "Coming soon" | On the card or sheet title of an unbuilt feature |
| Card | Raised, radius 22, 1 px line | Plain, tappable (chevron), stat, "needs you", alert (danger outline) |
| Item card | The anatomy in §5.6d | With photo, with icon tile; added |
| Add button | 86 × 38, on the picture's lower edge | ADD → ADDED with tick and a short pop |
| List row | Icon tile, title, one line of help, chevron | With switch, with value, with trailing chip |
| Fact grid | Two columns of label over value on sunken tiles | — |
| Source line | Small icon, "Source: name · as of date" | Official, open-licence, AI-suggested |
| Section header | Group caption with position ("Discover · 3 of 26"), title, one answer sentence, trust chip | — |
| Rail | Section list grouped by Discover, Itinerary Studio, Logistics & Wallet | Icon (phone), labelled (tablet, desktop); count dot for added items |
| Tabs | Underlined text tabs for trip phases; segmented control for two to four views | — |
| Plan bar | Docked, green, count, total, "by estimates" when true, progress to budget, View plan | Empty (hint), filled, over budget (words, not colour alone) |
| Spark | 38 px purple circle with the four-point star | In the search field, beside the plan bar, as a text link at the end of a section |
| Top bar / Bottom tabs | Per the surface table | Badge counts on Inbox and My Plan with reserved width |
| Sheet / Side panel / Dialog | One component, three presentations chosen by surface and content height; sticky title with Close; owns focus trap, Esc, scrim and stacking | — |
| Toast | One line, optional Undo, 3.5 s (7 s with Undo). Phone and tablet: over the bottom bar, and just above the plan bar on plan screens so the bar stays tappable. Desktop: bottom right. Top of the screen only while a sheet is open. Cleared on navigation | — |
| Progress ring, Bars, Stepper, Slider, Switch, Select, Text field, Password field | Shared tokens; every field has a visible label | Error and help text below the field |
| Route line, Stat card, Hero | The Brief's visual pieces | — |
| SOS button | Red pill in the trip header while planning and travelling | Opens the emergency sheet, which works offline |
| Alert card | Danger outline; issuer and time; original-language text; translation marked | — |
| Skeleton, Empty state, Error state | An error says what still works and that nothing was guessed | — |
| Auth layout | §5.6d | Sign in, create account, reset |
| Small add chip | "Add to My Plan" for things that are not bookable items (a tip, a fact, a transport mode, a router). Same green as the Add button | Add → "In your plan" (tap again removes); the thing is listed under "Also in your plan" |
| Stage pill | Pill in the trip header carrying the trip's stage | Dreaming, Planning, Ready, On the road, Memories; opens the stage picker |
| Chip input | Text field that turns each entry into a removable chip on Enter or comma, with the hint line below | Empty, with chips, error |
| Star rating | Five 44 px stars, a radio group | Unset, set; read-only for other people's ratings |
| Confirm dialog | Title as a question, one sentence on what is lost, a named destructive button and Cancel | Used for delete, sign out everywhere, stop sharing, revoke |
| Overflow "More" | A disclosure holding a card's third and later actions | Closed by default; a card never shows more than two actions beside it |
| Inline saved state | A control that saves in place changes its own label ("Email saved", "Photo removed") | The toast is extra, never the only evidence |
| Field validation | The message sits under the field it concerns and focus moves there | Required, format, range (for example a goal from 1 to 250) |
| Dial | Slider with its current value in words between two end labels | Pace, discovery style, carbon |
| Price story | Price-level pill, number of checks, chart, and the checks as a list | Shown on a watch card by default; "Hide history" collapses it |
| Count section | Disclosure with a title and a count pill, entries of name, place and one line | Layover sheet, plan parts on the trip overview |
| Source link | Chip ending in ↗ that names the page it opens | Official, operator, AI-suggested |

Patterns documented once: the Brief (verdict, needs-you cards, glance row), an answer-first section, filter
chips with their sheet, the item detail view, staged edits with one Update plan, the "Coming soon" preview,
the official-alert flow, a readiness step, a form that saves and shows the saved value, a list whose
chips filter and sort it, a quiz run (question, progress, result, one try a day), and the rule that a
control either works or is not shown.

**Icons and the mark.** One outline set, 1.75 px stroke, 24 px grid, rounded joins; no emoji in labels. My
Plan is a compass. The logo is an original geometric capital A on the brand tile with the word
"Argonaut"; it is ours and imitates no other company's mark.

**Imagery.** Real, credited photos only, from the existing image pipeline; a card without one shows the
section's icon tile; the detail view has no picture. The prototype's sunset illustrations are stand-ins
for those photos and for the destination hero, and are not shipped. In dark mode pictures are dimmed to
about 72 % so they do not glare.

**Motion and haptics.** 120 ms for presses, 220 ms for sheets and panels, 300 ms for the ADD pop; ease-out;
no animation library. Light haptic on add, select and success in the apps. Reduced motion turns all of it
into instant state changes.

**Accessibility floor.** Contrast 4.5:1 for text and 3:1 for controls in both themes; visible focus ring in
the brand colour; every icon button has a name; sheets trap focus and return it; text scales to 200 %
without loss; the plan bar, tabs and rail are reachable by keyboard and screen reader in reading order;
original-language alert text carries its language attribute.

**How each surface differs for the new components.** Phone app and phone web: the stage pill sits under
the trip name; chip inputs wrap under the field; "More" opens in place. Tablet: the same, with sheets as
side panels. Desktop: the stage pill sits beside the trip name; a saved plan can be dragged onto My Plan;
date fields use the browser's picker; hover shows a preset's description, which is also printed below the
presets because touch has no hover. Apps add a light haptic to Small add, Star rating and the inline saved
state.

**Stories that must exist before a component is done** (in addition to the rules above): both themes; the
four surfaces in the table; English, German, Hindi and Bengali; empty, loading, error and longest-content
states; and for honesty components, a story that proves the weaker case renders nothing.

**Storybook structure.** Foundations (colour, type, shape, space, motion, icons) → Components → Patterns →
Screens (Sign in, Home, Brief, a section, item detail, My Plan, trip Today, Inbox, You), each screen shown
on the four surfaces side by side with the Android and iOS screenshots from CI.

## 6. Constitution check

- **Delight (1):** the self-writing verdict, "decisions left", the readiness timeline, the day strip.
- **Never invent data (3):** the Brief only restates fields sections carry, by one tested rule table;
  unknown stays unknown; estimates stay labelled; Book opens the real URL; no badge is added or loosened.
  Tripadvisor and Google-grounded Near me content is never summarised, indexed or stored.
- **Parity (4, 9):** every visible phase lands on web and Android together from one screen spec (same tabs,
  order, labels, defaults, copy keys), and fixes today's drift in defaults. iOS: §10.
- **Standards (6):** one design system, juggernaut-design, is the only source of tokens and components on
  every client (§5.7). Additive only. New look behind `features.ui_level` in `/api/config`, a number that
  says which phases are on by default, with a per-device override (the `tp_journey` pattern on web, a row in
  Settings → Features on Android) so a phase can be opt-in before it is default; absent means today's UI. It applies on top of the journey shell
  (already the default); the classic shell is not extended. Existing `data-tid` names are kept so telemetry
  baselines continue. All strings in seven languages; web merges first because Android generates from it.
- **Details (7):** one Sheet and Dialog primitive; checked at 360, 390, 768, 1024, 1440; WCAG 2.1 AA; Android
  system and predictive Back.

## 7. What is new on the backend (all additive)

| Item | Phase | Note |
|---|---|---|
| `features.ui_level` (the new-look switch) | 0 | Its number is the highest phase that is on by default, so 3 means the answer-first plan and 5 the new shell |
| A `ui` arm on telemetry events | 1 | Registry and `docs/Telemetry.md` updated together |
| New telemetry events for the Brief, section tiles and rail, bar and pill; the Brief rule-table fixture | 1–6 | Closed registry; an older backend drops them silently, which is safe |
| Stored plan results for a saved trip | 5 | The server keeps the sections it streamed and attaches them to the trip on Save (the stream's final event gains a run id); readable by everyone with access to the trip, 1 MB compressed cap; never includes Tripadvisor or grounded content. Owner decision (§10) |
| Sentence-to-form parse endpoint | 7 | Optional; one light AI call per use, rate-limited |

Nothing is removed or renamed. Old SPA and installed apps keep working against the new backend indefinitely.

Draft 6 adds two backend needs, both additive and behind their own flags: a **trending source** (a named provider or our own search counts, with a date; cached; the rail is absent when it has nothing) and a **curated reads store** (title, blog, author, link, short excerpt, places mentioned, with the permission basis recorded per post).

Draft 9 adds one backend need found on the live app: a **cross-section consistency check**. After a search,
facts that more than one section states (whether a visa is needed, the currency, the emergency number) are
compared, and a section that disagrees with the official record is corrected to it or flagged, so Packing
cannot ask for a visa letter when Visa says none is needed. It is additive, runs on existing results, makes
no model call, and adds no badge. The Companion slots in §5.6d need the backend work the roadmap itself
lists; none of it is part of this program.

## 8. Measuring and rolling out

- **Baseline first.** Phase 1 reads what telemetry already records (tab taps, `section_expand`,
  `plan_select`, `search_submit`) and adds what is missing: Brief seen and tapped, time and taps from plan
  ready to first section open, share of sessions opening each section, search completion and time, bar
  use, add-to-plan and save rates, Book link-outs. Numbers are read from `telemetry.db` by query; the admin
  page does not show funnels. EU users are opted out by default, and the user base is small, so each phase
  states in advance how many sessions it needs before it is judged.
- **Performance numbers** are recorded in Phase 1 on a throttled low-end profile and become the budget.
- **Rollout per phase:** off by default → "Try the new look" opt-in in You with one-tap return → on by
  default → old path removed only in the clean-up phase. Each phase names its kill criterion in its plan and is reworked before the next
  begins. Phase 3's, as the pattern: after 200 plan sessions per arm or four weeks, whichever comes first, the
  new plan page is withdrawn if add-to-plan or Book link-outs per session fall by more than 10 %, or time to
  a usable plan rises by more than 10 %.
- **Five user sessions** on the Phase 0 mockups, timing "do I need a visa?" and "start a Lisbon trip".

## 9. Phases

The order puts the largest user gain and the least relearning first, and keeps each phase coherent alone.

| # | Phase | Contents | Backend |
|---|---|---|---|
| 0 | **juggernaut-design** (prerequisite) | Storybook trial; mockups, five user sessions and the visual direction; full token set generated to all three clients; version 1 components on web in Storybook and matched on Android; picture tests; lint rules; one proof screen (§5.7) | new-look switch |
| 1 | Ground truth | Baseline telemetry and performance numbers; device teardown of competitors; docs drift fixed. Starts alongside Phase 0, because the baseline needs weeks to collect | telemetry |
| 2 | Split the plan page | `ResultsPage.jsx` split by section, behaviour unchanged, tests green; web only, nothing visible | none |
| 3 | Answer-first plan | The Brief, section tiles and rail, answer-first sections, detail sheet, My Plan pill (on web it takes the tab bar's place on the plan screen, as Android's already does), streaming polish; tabs unchanged | telemetry, fixture |
| 4 | Short start | Short form, Trip style, mode chips, sticky submit, and "what now" cards on today's Explore screen (it becomes Home in Phase 5) | telemetry |
| 5 | Shell and trips | Four tabs, the bar (navigation), Inbox, You regrouped, plan inside its trip, fixed trip tabs, readiness Overview, Emergency chip, tours rewritten, Share page | stored results |
| 6 | One planning surface | Shared plan state, change cards with Undo, the bar's in-trip jumps and ask row | none |
| 7 | Delight and reach | Day strip, imagery, motion, haptics, empty states, accessibility and performance pass; sentence parsing if approved | parse endpoint |
| 8 | Clean-up and iOS | Remove flagged-off paths on web; sweep remaining screens onto juggernaut-design; iOS brought to the same design | none |

Every screen from Phase 3 on is built only from juggernaut-design components; a phase that needs a new one
adds it there first. Phases 3 to 7 ship on web and Android together. Every phase: its own plan, tests,
headless-browser and CI-emulator verification, independent review passes, and `docs/Feature-Parity.md`
updated.

## 10. Decisions for the owner

1. **Tabs.** Four (Home · Trips · Inbox · You) with one bar, as designed. The main alternative is five with
   a centre action; if so, **[call]** the centre should be "New trip", not Ask, because a tab should be a
   place.
2. **Store plan results with a saved trip**, so a plan can be reopened and linked without re-running the
   search. **[call]** yes; without it "the trip is the unit" is not true. It costs disk on the one VM, so it
   is capped per trip and per user.
3. **iOS.** The constitution names web and Android. iOS is already behind (4 tabs, 17 sections, no
   Jason). **[call]** web and Android lead and iOS adopts the finished design in Phase 8; the alternative
   keeps all three in step for roughly a third more work per phase.
4. **Sentence parsing in the bar** (Phase 7): a new endpoint and an AI call per use. **[call]** defer, decide
   after Phase 4's numbers.
5. **Book stays on the card** (as designed) or moves into the detail sheet for calmer cards. **[call]** stay;
   it is the action users came for.
6. **Visual direction and photography.** Chosen from Phase 0 mockups. Photos need the image pipeline switched
   on in production (its setting defaults to off).
7. **Where juggernaut-design lives.** **[call]** inside `frontend/` in the main repository, because both
   native repos already pin and generate from it and the build needs no change. A separate repository gives cleaner versioning at the cost
   of a release step on every change.
8. **How much of juggernaut-design comes before the first redesigned screen.** As designed, Phase 0 builds
   the foundations and the version 1 component set, then later phases add components as they need them. The
   alternative, every component on all three platforms first, delays the first visible improvement by the
   length of that work.
9. **Naming.** User-visible "Voyager" leftovers are renamed to Argonaut; deep-link schemes and identifiers are
   not (that would break installed apps).

- **Draft 6:** which source feeds Trending; and on what basis we show blog excerpts (permission from each blog, or a short quoted excerpt with credit and link). Until decided, both are designed but not built.

## 11. Left to the builder

Copy for verdict clauses and "needs you" cards within the rule table; chip order inside each run; the bar's
ranking; the rail breakpoint; skeleton sizes; where the Tripadvisor card sits in its run; new `data-tid`
names (existing ones are kept).

## 12. What the reviews changed

| Review finding | Change |
|---|---|
| Ten equal tiles is a dashboard, and does not fit a small phone | The Brief became a verdict, at most three "needs you" cards, and a collapsed glance row |
| Too many new concepts: three text inputs, four routes to a section, five sticky layers | One bar; one section row (group tabs and Jump button cut); a three-row sticky budget; the tab bar yields to the pill on a plan |
| "Ask" as a centre tab is an action among places and duplicates the bar | Four tabs; the bar carries asking |
| Plan and trip were two overlapping objects; visa and money had two homes | The plan is the trip's Plan tab; one home per fact |
| `/plan/:key` was not buildable (the cache key is server-only, 30 minutes, in memory) and saved plans hold no results | Session plan at `/plan`; stored results for saved trips as an explicit backend item and owner decision |
| "No backend work" was false | §7 lists every backend addition |
| Chat extraction is not a reusable parser; discovery on Home is an AI call | Sentence parsing deferred and flagged; Home makes no AI call |
| Client-side verdicts on three platforms risk inventing or diverging | One rule table with shared worked cases; no colour-coded verdicts |
| On-trip, offline and safety paths were unspecified | Emergency chip, offline behaviour per surface, Near me led on Home while travelling |
| Language and theme were buried; Play and Near me regulars displaced | Avatar menu and sign-in pages keep language and theme; pinned cards and a one-time pointer |
| Unplaced screens: share page, export, collaborators, compare, multi-city, tours, banners, `hide_game` | Each placed in §5 |
| Shell-first rollout breaks muscle memory twice and carries the most test churn | Plan page (Phase 3) before the shell (Phase 5); opt-in rollout with kill criteria |
| Second pass: owner-only stored results would give collaborators an empty plan; client-uploaded results would be a trust hole | The server captures results; everyone on the trip can read them |
| Second pass: auto-creating trips, old saved plans, saving mid-stream and two plans at once were unspecified | The case table in §5.3 |
| Second pass: whole-state Undo could overwrite a collaborator; one on/off flag cannot stage the phases; the plan-page and short-start phases leaned on the shell phase | Single-change Undo; a level flag with per-device opt-in; interim targets named in §5.3 and §9 |
| "Same three groups" was untrue; the title over-promised; the performance budget had no number | Labels kept as they are; tests in §1 restated; numbers set in Phase 1 |
| Owner feedback on the prototype: the one-page plan scrolls far too long and is hard to move around; multiple stops were missing from the form; the look should follow Swiggy and Instamart; web needs its own design | Plan browsed one section at a time with a rail, Previous and Next, and a Sections menu; Add a stop in the form; orange food-delivery look; three-column web plan (§5.2, §5.3, §5.7) |
| Owner feedback on the second prototype: Jason hard to find; features should be easier to find; add trending destinations and curated blog excerpts; three layouts | §5.6a |
| Owner feedback on the third prototype: remove Jason banner; no floating buttons; Jason too prominent; Brief too text-heavy; refine the whole look and the logo | §5.6b |
| Owner direction after draft 3: build our own design system, juggernaut-design, with Storybook, as the prerequisite | §5.7 rewritten as the design system; it is now Phase 0 and every later phase builds only from it. An earlier review had advised growing components alongside the phases; the two are reconciled by scoping Phase 0 to foundations plus a version 1 set, with clear exit criteria |
| Review of the design-system section: Playwright is not in CI today, Android has no screenshot tool, a package outside `frontend/` would break the production build, the token path is pinned by both native repos, and the proof screen needed the switch before it existed | §5.7 corrected on each point; the package sits inside `frontend/`, the token path stays, the switch moves to Phase 0, user sessions come before approval |
| Owner feedback on the fifth prototype: a cart is the wrong mark for a travel product; redesign sign-in; make sure every pill, badge and detail view of every section is carried over; make sure every roadmap feature is included; say "Coming soon" | §5.6d: compass for My Plan, the sign-in screen, one card and one detail anatomy with the full section table, the completed roadmap slot table, the "Coming soon" tag |
| Headless walk of the production app (144 screens): filters, layover details, plan completeness, saved plans, recent searches, journal moods and ratings, watch price story, alert preferences, account, devices, admin tabs and the feedback form had no home; phone results had floating pills over content, a squeezed section title and a three-column itinerary; sections contradicted each other | Each given a home in §5.6d; the layout problems are removed by design; a consistency check added to §7 |
| Draft 9 review round 1 (three fresh reviewers: first-time phone use, desktop and tablet polish, honesty and safety rules): toasts covered content; every desktop sheet was a full-height drawer; dark mode left pictures and some chips at light-mode brightness; the visa line concluded "would not overstay"; live facts on Today lacked tier chips; no monitoring-unavailable state; an estimate was shown as a watched live price; the detail sheet carried a placeholder picture | Toasts sit on the docked bar; short content opens as a centred dialog; dark-mode recipes for pictures and chips; the visa line states the rule and its source only; tier chip and source on every live fact; the unavailable state; watches show a live source; no picture in the detail view (§5.6d, §5.7a) |
| Round 2 (a design director's cold read and a nine-task walkthrough on phone and desktop): the Today hero text was unreadable; six different add controls; one button both confirmed and removed; filters did not filter; two settings rows did nothing; sign out was hard to find; numbers disagreed between screens; desktop trip pages left holes | One green add style in two sizes; "In your plan" with a separate Remove; filters show an active chip, a count and an honest empty state; every settings row opens its sheet; Sign out in the avatar menu; figures derive from one source; desktop pages flow in two balanced columns |
| Round 3 (a click-everything bug hunt over three layouts, light and dark, with coming-soon features shown and hidden; and a completeness audit against the live captures and the roadmap): 19 reproducible bugs, none a crash; about 95 live features either missing or present only as a toast; one feature wrongly tagged Coming soon (adding a booking already works) | All 19 fixed; the features drawn (§5.6d ledger); the booking import shown as working today, with email forwarding as the Coming-soon part |
| Round 4 (two auditors comparing label by label: 596 element types on the results page, about 465 elsewhere): 77 and about 83 unmatched | Drawn as real controls (§5.6d ledger). Left out on purpose: the "Confidence" line on Visa (the contract's `confidence` is always null, and the Official chip carries the claim) and the flag-art credit (the new design uses no flag images) |
| Round 5 (a full parity re-audit of 870 live elements, and a cold-use and visual pass): 825 matched; 45 missing or weaker in the trip workspace, watch cards and Play; 16 blockers in cold use (saves that did not save, numbers that disagreed, layouts that broke) | Trip overview shows the plan's parts; ratings are tappable; 12 prep steps; watch facts; real saves with validation at the field; one total everywhere (§5.6d ledger, continued) |
| Owner direction: keep auditing until nothing on the live app is missing | Rounds 6 onward: each freezes the build, uses fresh auditors with no context, and counts a message-only control as missing |
| Round 6: no section or dialog missing; 16 controls absent or message-only, about 27 places with fewer fields | Return-leg layover, small add on every tip, fact and transport option, criteria editable in place, fuller layover and food detail, quiet-hours switch, daily quiz, working watch filters, stage pill |
| Round 7: no feature missing; 10 actions message-only, 8 small fields absent, 16 places thinner or with inert source text | Stubs made real (stop sharing, sign out a device, create user, invite codes, save goal); About text for tours and events; per-person fare; baggage, carbon, customs and emergency rule texts; every source a link; price story; chip inputs; dials with values |
| Round 8: rest of app nothing missing, 6 thinner; results side 4 small texts missing, 9 controls that rendered but changed nothing | Every filter control filters and counts; tip and fact chips change the list; the meals selector recalculates; the full conversation shows its thread; saved-plan watch chips open the watch; "No stub" rule added to the system |
| Round 9 (auditors now also test that controls change something and keep it): every live element displayed; about 30 actions reported success without a lasting change, and about 25 quick chips highlighted without filtering | "Actions persist", "Quick chips filter", "Selection drives the button" and "A re-plan shows what it changed" added as system rules; trip rename, dates, delete, ideas, watches, preferences, sharing and the search form hold their state |
| Owner: stop at round 14 if nothing major surfaces; watch pill and badge parity on cards and line-items in particular | A third, pills-only auditor added to every round from round 10; each finding is classed major or minor |
| Round 10: results side about 97% matched, 2 major (carbon sliders reset and their re-plan changed nothing; layover mini-plan never reached the itinerary) and 10 minor; rest of app nothing missing, 3 major (switches inside sheets, per-watch edit) and 16 minor state gaps; pills 138 of 146 | Carbon planner with holding sliders, per-part saving actions and an applied-target banner; layover mini-plan lands on Day 1 and in My Plan; every insurance plan a full card with its own details; six packing groups; phonetics on every phrase; "Switches flip in place", "Edit is bound to its object", "Sliders hold" and the item-type label added; the eight missing pill types added (table in §5.6d) |
| Round 11: results side no feature missing, nothing major, 2 small texts and 6 minor behaviours (pills and links one tap deeper than live, filter sheets forgetting, two completeness steps); pills across the whole app 195 of 197, all gaps minor | "What a card carries" rule: all tags, source pill, legs and totals, two links on the card; filters remember and count correctly; completeness responds; "Coming soon" on sign-in methods; admin pills; contradictory labels removed |
| Round 11, rest of app: nothing missing; 1 major (hiding Play on You also hid Near me, My shares, the tour and Admin, a regression from the round-10 fix) and 14 minor state details | "Hide Play" hides only Play, points and levels, everywhere; passport typed in Travellers shows everywhere; recent searches restore route, travellers and month; expense edit opens the row as saved and replaces it; totals follow deletes; "I went here" marks the place visited; ideas keep their own dates; watch counters follow adds and pauses; every watch card states its alert rule |
| Owner, 31 Dec: up to 17 review rounds, stop early on a clean round; port the live header and footer; the v6 layout is the base and must not change | §5.6e: header mapping table, one footer on every screen, results header with route and status; a first attempt that replaced the four tabs with the live seven destinations was withdrawn the same day |
| Round 12 (3 fresh auditors): no feature missing; results side 0 major, 9 minor (card chips, footer on the Brief, header status and origin); pills 184 of about 193 on-card, shopping and gastronomy chips sheet-only; rest of app 5 controls with a wrong or non-lasting result (return date, watch kind filter, edit-watch contents, watched date on the wrong card, admin deactivate) and 8 minor | All fixed in the prototype and written into §5.6e; checks added for each on desktop and phone |
| Round 13 (3 fresh auditors): no section, sheet or field missing; pills about 255 of 264 on-card and 14 contradictions between a card and its own sheet or a status and its own history; results side 3 wrong-result controls (watch context, load saved plan, session-saved plan actions) and 6 card facts; rest of app 1 minor control missing (clear nationality) and 18 behaviour defects (recent searches, compare, per-watch settings, automatic stage, collaborators) | Fixed in the prototype; §5.6e "Round 13 additions" states the rules (card agrees with sheet, status agrees with history, watch opens in context, stage follows dates) |
| Round 14 (3 fresh auditors) and a live run of Surprise me, Compare and From a link: nothing missing in the audits; 1 major pill mix-up (product labels on a shop), 4 wrong-result controls and 1 message-only feature in the rest of the app; the three modes' result screens were far thinner than live | Fixed in the prototype; §5.6e "Round 14 and the three other ways to start" specifies the three result screens from the live captures. Still open (minor): share-sheet date subline, Appearance time zone after "use device settings", travel-profile party line, stale hint lines on the Home form until re-render, edited expense title, Prep "N/A" count, message-only Accept/Decline, Archive, Add a booking, Moderation and Community actions |
| Round 15 (narrow, to save cost): the minor items left open after round 14 | Fixed in the prototype and stated as rules in §5.6e "Round 15". Left as sample data on purpose: Recap totals, the Money ring's rounding, the Home "next trip" card after re-planning from a Recap, "Add a booking you made elsewhere" (Coming soon) |
| Round 16 (one fresh auditor on the running app, ~450 items): 3 larger gaps (first-run setup quiz, Near me results and place detail, forced password change) and 13 minor | All 16 added to the prototype and specified in §5.6e "Round 16". Not checked by the auditor, to avoid changing the live account: setup steps 3–5 (taken from the app's own text), playing a quiz, anything that deletes, sends or changes settings, the mobile viewport, other languages |
| Round 17 (second fresh auditor, ~4,300 live lines, phone viewport and source comparison): 3 larger gaps (multi-city leg picker, trip-status public page, "Check your email") and 12 minor | All added to the prototype except three that need a failing server or different sample data (live empty-state wording, search and footprint failure states, the "International day trip" tag), which are specified in §5.6e "Round 17" |
| Round 18 (third fresh auditor, ~600 items): no major gap; 12 minor (admin password reset and inactive users, emergency cross-check notice, Jason's confirm-before-re-plan and Copy, Archive plan and editing a saved plan, Near me hidden gems, carbon method detail and planner feedback, two detail-sheet lines, provider sign-in states) | All 12 added to the prototype and specified in §5.6e "Round 18" |
| Round 19 (fourth fresh auditor, ~330 items, mostly from source after the live sign-in expired): no major gap; 12 minor (Compare hand-off and two table states, fare-calendar confirm, browser alerts, hotel and estimate watches, Tight schedule, past-dated recent searches, link-review states, own-password warning, streak/stamp and "just updated") | All 12 added to the prototype and specified in §5.6e "Round 19"; live sign-in renewed for the next round |
| Round 20 (fifth fresh auditor, ~1,000 items driven live): no major gap; 11 minor (offline pack contents, From a link hand-off/banner/route controls, multi-city Travel Ease, leaderboard opt-in, Finish recap, what a watch tracks, live web search panel, digest options, link in chat) | All 11 added to the prototype and specified in §5.6e "Round 20" |
| Round 21 (sixth fresh auditor, final, ~750 items in the less visited sections): no major gap; 7 minor (head-to-head match page, official entry information per issuer, delete-account dialog, immediate data download, Starlink Add, leaderboard states, "No daily limit") | All 7 specified in §5.6e "Round 21", 6 built into the prototype; delete-account and data-download rules corrected |
| Owner: if the final round shows nothing major, close the audit and record it thoroughly | Audit closed after round 21. §5.6f added: method, a table of rounds 15 to 21, standing of every live area, what is specified in words only, corrections, deliberate differences, what was not verified, and how the build should use this document |
| Research was thinner than "deep" | Limits stated; device teardown (Phase 1) and user sessions (Phase 0) added |
