# Project Constitution

The standing principles for **all** work on this project (web `travel-planner` and
Android `travel-planner-android`). Read this first, every time. These rules take
precedence over convenience and apply to every change, large or small.

## North Star

**We are building the best-in-class and undeniably the world's best travel
planner and discovery app.** Every decision is measured against that bar.

## Mission

We are designing and developing **the most user-focused travel planner and travel
discovery app in the world.** The user comes first in every feature, every flow,
and every pixel.

## Core principles

1. **Delight and the wow factor.** Every feature is designed to delight our users
   and add that wow factor — not merely to function. "It works" is the floor, not
   the goal. Polished, responsive, mobile-first, and a joy to use on every device.

2. **Self-review and self-critique, multiple times, independently.** Review and
   critique your own work repeatedly — ideally with fresh, independent eyes
   (separate review passes / reviewers) — so that every implementation is
   **robust, sustainable, and future-proof.** Fix the whole class of a problem,
   not just the instance.

3. **Never invent data.** Every price, link, and fact comes from the API or a
   verifiable source. Label estimates as estimates. Booking always opens the
   item's real `http`/`https` URL (new tab on web, Custom Tab on Android) — never
   a fabricated or guessed link. Never collect credentials or payment details.

4. **Absolute feature parity** between web and Android for every user-visible
   change. Neither platform is a second-class citizen.

5. **Rigour, discipline, and testing.** Nothing ships unverified. Headless-browser
   verification for web, CI-emulator verification for Android (there is no local
   Android SDK — static checks + CI are the gate). Keep CI green.

6. **Follow the project's own standards and templates with diligence.** Reuse the
   established patterns (agentic workflows, static-first/AI-enhanced, additive and
   backward-compatible contracts, design-system tokens, 7-locale i18n) rather than
   inventing one-off solutions.

7. **Mind the details that break trust and polish.** Z-index / stacking on
   overlays, responsive layout at every width, accessibility, and honest
   live-vs-estimated states.

8. **Prudent autonomy.** Proceed autonomously with wise, prudent judgment: make
   the sensible call, keep moving, integrate, verify, and deploy — and raise only
   decisions that genuinely need the user.

9. **One experience across the native app and the mobile web.** The mobile version
   of the web app and the Android app must share the same look and feel, the same
   UI, and the same UX. A user who moves between them should feel they are in the
   same product — the same information architecture, the same components and
   layout, the same interactions, defaults, and copy. This is a standing
   responsibility and a duty we owe our users, not a nice-to-have: we will always
   strive hard to maintain it. Parity here goes beyond feature parity (principle
   4) — it is parity of _experience_. When one side changes a visible behaviour,
   layout, default state, or interaction, bring the other side into line in the
   same body of work, and treat any drift between the two as a defect.

_Add to this document (never silently drop from it) as the project's principles
evolve._
