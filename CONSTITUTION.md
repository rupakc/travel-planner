# Travel Planner — Product Constitution

These are the guiding principles for every change to the Travel Planner across all
clients (web app, Android, iOS, Chrome plugin). They override convenience and apply
to planning, implementation, testing and review.

## 1. Serve the whole trip journey
Every feature must enable the user at some step of their travel journey, and we cover
the full cycle:
1. **Trip discovery and planning** — deciding where and how to go.
2. **In-trip logistics** — everything the user needs during the trip and while travelling.
3. **Post-travel** — recaps, memories and follow-up workstreams, leading back into
   planning the next trip, completing the cycle.

## 2. Delight the user
All features are designed to delight our users and must be deeply user-focused. If a
change does not make the experience better for a real traveller, it does not ship.

## 3. Aim to be the world's best
Our goal is the world's best user experience and travel-planning app. Hold every
decision to that bar.

## 4. Correctness, real-time accuracy, and friendliness come first
The correctness, real-time nature, and user-friendliness of our features are the top
priority. Never show stale, guessed, or fabricated data; label estimates; prefer
observed/official/live sources; and keep the UI clear and easy.

## 5. AI everywhere, with full feature parity across every channel
Most (if not all) features carry some degree of AI. We reach users through every
channel and moat — **web app, mobile apps (Android, iOS), and the Chrome plugin** —
so **whenever implementing anything, feature parity MUST be maintained** across all
clients. A change to one client is not done until the others match (or a deliberate,
documented deprecation step is in flight).
