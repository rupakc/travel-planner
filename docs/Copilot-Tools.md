# Trip Co-pilot v2 — tools, context & guardrail

The Trip Co-pilot is the in-app assistant on the Results and Chat surfaces
(`POST /api/chat`). v2 makes it **context-aware**, **feature-aware**, **safely
executable** and **engaging** without changing any frozen contract: every new
wire field and SSE event is additive and gated by `COPILOT_V2_ENABLED` plus
per-request capability negotiation, so an old client (or the flag off) sees
exactly today's behaviour.

Design & frozen contract:
`docs/superpowers/plans/2026-12-25-copilot-overhaul.md`.

## Flag & capability negotiation

- `COPILOT_V2_ENABLED` (settings, default **true**) exposes `features.copilot_v2`
  in `GET /api/config`.
- A client opts in by sending `client_capabilities` on `/api/chat`
  (`{tools, confirm, chips_v2}`). A client that omits it gets no tools, no
  `confirm_required`/`tool_*` events — i.e. v1 behaviour. So a new backend paired
  with an old SPA is byte-identical to before.

## Context awareness (requirement 1)

`services/copilot_context.build_context_digest(...)` assembles **one bounded
(≤ 6000 char) reference-data block** from the page context, search results, My
Plan selections, the itinerary, the saved profile and learned taste. It is
appended to the chat system prompt, fenced as **untrusted DATA** (never
instructions). Missing context is resolved from the trip's saved plan
(`page_context.trip.id`, own plans only) or the session context.

## Feature awareness (requirement 2)

`app/data/app_features.json` is the single, hand-curated manifest of app features
(steps, where to find them, the related tool). `services/app_features.find_features`
does a cheap keyword match; the `explain_feature` tool passes the matched steps
to the model as the **only** permitted source — the co-pilot never invents how a
feature works.

## Guardrail (requirement 3)

Layered, cheapest first; the user's typed message is the **only** instruction
source:

1. Regex pre-filter (jailbreak / off-topic), unchanged.
2. A cheap LLM scope classifier (`planner.classify_scope` →
   `in_scope | out_of_scope | injection`, **fails open** to `in_scope`).
3. Untrusted-data fencing of the digest, every tool result and all provider text.
4. The tool gate: a tool runs only if it is offered, its args validate, and (for
   side effects) a valid confirm token arrives.

## Tool registry (requirement 4)

`agents/copilot/` holds the registry, the provider-agnostic selection seam
(`planner.select_tool`, one JSON-mode call — no `core/llm.py` surgery), dispatch,
and the HMAC confirm flow (`confirm.py`). Each tool reuses an **existing**
service/route (never a parallel path) and never does what the signed-in user
could not do in the UI; permission is re-checked at execution.

- **Read-only** tools run immediately: `explain_feature`, `summarize_itinerary`,
  `explain_section`, `answer_itinerary_qa`, `filter_results`, `list_my_plan`,
  `compute_cost`, `preview_best_value`.
- **Side-effect** tools (require an explicit confirm chip): `add_to_plan`,
  `remove_from_plan`, `add_best_value_package`, `save_plan`, `update_plan`,
  `delete_plan`, `update_preferences`, `create_share_link`, `revoke_share_link`,
  `create_fare_watch`, `create_price_watch`, `quick_watch`, `modify_watch`,
  `delete_watch`, `update_alert_preferences`, `start_replan`, `run_search`,
  `refine_search`, `compare_destinations`, `discover_destinations`,
  `import_from_link` (a hand-off, no mutation).

A side-effect tool mutates **only** after a valid HMAC confirm token over
`{uid, tool, args-hash, exp}` (10-minute expiry). Unit-costing tools go through
the existing search-bucket + daily-quota accounting (`_full_plan_refusal`); the
streaming planning tools self-account once via the agent's planning flow.

## Chips & SSE events (requirements 5 & 6)

Additive events (old clients ignore them): `tool_proposed`, `confirm_required`,
`tool_result`, `chips`. The `chips` event carries typed follow-up **question**
and **action** chips; an action chip with `confirm: true` carries its own
`confirm_token` and `confirm_text`, and the client shows a two-step confirm
before re-posting `action{tool, args, confirm_token}`. The legacy `suggestions`
and `plan_action` events are still emitted for back-compat. Chip labels and
confirm text are **server-localized** in all seven languages
(`agents/copilot/strings.py`).

Chips are interactive controls, **never** a trust/verification signal — they use
their own pill styling and no verification-badge visuals.

## Extending

A new tool = a new handler in `agents/copilot/tools/` registered in
`registry.py`. No wire, event or client change is needed.
