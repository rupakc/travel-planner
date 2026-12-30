# Argonaut UI/UX overhaul: the answer first, everything else one tap away (program design)

Status: **draft 8 for owner review, 2026-12-30.** Nothing here is built. Earlier drafts went through four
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
| 6 | Three floating buttons (Feedback, co-pilot, My Plan) cover content. | `index.css:55-78`, `TravelApp.kt:805-830` |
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
| Chat edits the plan in place | Google Canvas, Mindtrip | Co-pilot changes land in the plan with Undo |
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
- **C. Chat-first rebuild.** The co-pilot becomes the home screen. It discards our strongest asset, the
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
- anything else, or the always-present last row "Ask the co-pilot: …" → opens the co-pilot sheet.

This replaces the floating co-pilot button (which stays until the bar can ask, in Phase 6), the Explore
search icon and Android's separate global-search icon. Android's on-device search index is the starting point for all three clients; the index holds our own
labels, trips and sections only (never Tripadvisor or Near me results), matches all seven languages and
Latin-typed Hindi and Bengali, and works offline for navigation.

Everything that leaves the tab bar keeps its route and deep links and has a stated home:

| Was | Now |
|---|---|
| Near me tab | The lead card on Home while a trip is on the road; a Home tile otherwise, pinned once used; a button in the trip header during the trip; the bar |
| Play tab | A Home card (today's quiz and streak), pinned once used; a row and the level in You; the bar. Hidden for `hide_game` users |
| Feed (when social is on) | A Home rail and the bar |
| Co-pilot floating button | The bar; the inline Swap / Why here pills stay |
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

The co-pilot sheet and the full-screen chat read and write the same plan state as the plan screen. A change
shows as a card in the chat ("Swapped Day 2 afternoon: teamLab → Senso-ji · Undo · View") and the plan
updates in place. Undo reverses that one change only, and only
while the plan's version is unchanged, so it can never overwrite a collaborator's edit made in between. Staged Itinerary Studio edits and co-pilot changes go through the one existing re-plan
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

### 5.6a Draft 6 additions: co-pilot, discovery rails, three layouts

Owner feedback on the second prototype (2026-12-30). These add to §5.1 to §5.6 and win where they differ.

- **The co-pilot is always in sight.** This reverses the earlier decision to fold it into the bar alone.
  A labelled **Ask co-pilot** button is on every screen: floating above the tab bar on phones, in the top
  header on tablet and desktop. Home leads with a co-pilot card and three ready-made questions. In the
  plan, the Brief carries the same card, and every section offers one question written for it ("Which
  flight is best for us?"). On desktop the plan's right column has two tabs, My Plan and Co-pilot, so the
  chat sits beside the plan it changes. The bar keeps its ask row.
- **Every feature has a visible, named entry on Home.** One grid of ten tiles: Plan a trip, Surprise me,
  Compare, From a link, Co-pilot, Trending, Travel reads, Near me, Price watches, Play. Plan actions that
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

### 5.6b Draft 7 refinements: nothing floats, a quiet co-pilot, a visual Brief

Owner feedback on the third prototype (2026-12-30). These win over §5.6a where they differ.

- **Nothing floats over content.** No floating buttons anywhere. On phone and tablet the plan screen has
  one docked bottom bar that owns its space: the My Plan bar and, beside it, a small co-pilot icon.
  Content ends above it. The floating Sections button is gone: the section's "3 of 26" line opens the
  full list, alongside the rail and Previous / Next. Confirmations ("Added · Undo") appear in the bar's
  own place for a moment, never over a button the user needs.
- **The co-pilot is present, never loud.** One small purple spark means co-pilot everywhere. It sits at
  the end of the search field on every screen ("Search, or ask anything"), beside the plan bar, and as a
  single quiet link at the end of each section with a question written for that section. Desktop keeps
  the Co-pilot tab beside My Plan. Removed: the Home banner, the gradient buttons, the Co-pilot tile and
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
  Itinerary Studio and the co-pilot, teal for Logistics & Wallet, green only for add-to-plan and done.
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
| Full chat page, daily AI allowance | "Open full chat" in the co-pilot; allowance in the co-pilot and under You |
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
| Ask Argonaut in-trip | The same co-pilot; live answers carry a source or say they cannot be confirmed |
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
   Version 1 is the set the first phases need, not everything:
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
   co-pilot). **[call]** web and Android lead and iOS adopts the finished design in Phase 8; the alternative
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
| Owner feedback on the second prototype: co-pilot hard to find; features should be easier to find; add trending destinations and curated blog excerpts; three layouts | §5.6a |
| Owner feedback on the third prototype: remove the co-pilot banner; no floating buttons; co-pilot too prominent; Brief too text-heavy; refine the whole look and the logo | §5.6b |
| Owner direction after draft 3: build our own design system, juggernaut-design, with Storybook, as the prerequisite | §5.7 rewritten as the design system; it is now Phase 0 and every later phase builds only from it. An earlier review had advised growing components alongside the phases; the two are reconciled by scoping Phase 0 to foundations plus a version 1 set, with clear exit criteria |
| Review of the design-system section: Playwright is not in CI today, Android has no screenshot tool, a package outside `frontend/` would break the production build, the token path is pinned by both native repos, and the proof screen needed the switch before it existed | §5.7 corrected on each point; the package sits inside `frontend/`, the token path stays, the switch moves to Phase 0, user sessions come before approval |
| Research was thinner than "deep" | Limits stated; device teardown (Phase 1) and user sessions (Phase 0) added |
