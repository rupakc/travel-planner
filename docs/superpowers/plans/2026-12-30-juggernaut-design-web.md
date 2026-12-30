# juggernaut-design, web foundation (Phase 0A) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Give Argonaut its own design system, juggernaut-design: a full token set generated from one file, a version 1 web component library documented and tested in Storybook, lint rules that keep app code on it, a new-look switch, and one real screen (sign-in) moved onto it as proof.

**Architecture:** Tokens stay in `frontend/design/tokens.json` (both native repos pin that path) and gain non-colour groups; `frontend/scripts/build-tokens.mjs` emits them as CSS variables and Tailwind reads them. Components live in `frontend/juggernaut-design/`, inside the web app's folder so the production image and the deploy's build-inputs hash need no change. Storybook is a development tool built in CI and published beside the developer docs; it never ships in the app.

**Tech Stack:** React 18, Vite 6, Tailwind 3.4, Vitest 4 + Testing Library (existing), `clsx` (already a dependency, unused), lucide-react (existing icons), Storybook with the React + Vite framework, Playwright for picture tests. Node 20 in CI.

**Spec:** `docs/superpowers/specs/2026-12-30-ui-ux-overhaul-design.md` (§5.7 and Phase 0 of §9; §6 and §8 for the rules and the switch).

## Scope

Phase 0 of the spec spans three repositories and one non-engineering track. This plan is the main-repository part. The rest follows from it:

| Part | Where | When |
|---|---|---|
| **0A (this plan)** | `travel-planner` | now |
| 0B Android: generate the full token set, bring `Tp*` to the specs, add Sheet/Dialog/Toast/PlanPill, add a JVM screenshot tool, gallery screen, sign-in proof | `travel-planner-android` | its own plan, after Task 2 merges (it needs the token file) |
| 0C iOS: generate the full token set in place of the hand-written files | `travel-planner-ios` | its own plan, after Task 2 merges |
| Owner track: mockups, five user sessions, visual direction | design canvas | in parallel; its outcome changes token **values** in one file, not this plan's structure |

Token values below are starting values taken from what Android and web already use. The visual-direction decision may change them; nothing else in this plan depends on the exact numbers.

## Global Constraints

- Additive only. The app and the SPA deploy independently: the SPA must work against a backend with no `features.ui_level`, and absent means today's UI.
- `frontend/design/tokens.json` keeps its path and its existing keys (`palette`, `dark`, `semantic`) unchanged in shape. Android reads `tokens["palette"]` and `tokens["dark"]`; new top-level keys must not break `tools/web-sync/gen_tokens.py` or iOS `tools/gen_tokens.py`.
- `src/theme/tokens.css` is generated, never hand-edited. `tokens.test.js` asserts the committed file equals the generator's output.
- Every user-visible string is an i18n key present in all 7 languages (`en es de fr hi zh bn`); `src/i18n/catalog.test.js` fails otherwise. Components take already-translated strings as props and add no strings of their own, except accessibility labels, which go in a new `jg` namespace.
- Interactive elements carry `data-tid`; existing `data-tid` names are never renamed.
- CSP is `script-src 'self'`: no inline scripts in anything that ships. Storybook does not ship.
- Verification badges are positive-only (spec §6): the Badge component renders only `verified`, `official`, `live`, `found-online`, `estimate`; it has no negative or traffic-light variant.
- No animation library, no Lottie. All motion ends immediately under `prefers-reduced-motion: reduce`.
- Touch targets at least 44 px. Text contrast at least 4.5:1 in both themes.
- Layout uses logical properties (`ps-*`, `pe-*`, `ms-*`, `me-*`, `start-*`, `end-*`), never left/right.
- Lint: `npx eslint src/ juggernaut-design/ --max-warnings 0`. Tests: `npm test` (on Node 20.18 prefix `NODE_OPTIONS=--experimental-require-module`).
- No model identifier in commits, code comments or docs.

## Review Focus

1. **Long and non-Latin labels** (German, Hindi, Bengali) in Button, Tabs, BottomTabs and Chip: text wraps or the row scrolls; nothing is clipped or truncated to an ellipsis without a full accessible name. Tests in Tasks 4 and 7.
2. **Keyboard-only use of Sheet and Dialog:** focus moves in on open, Tab stays inside, Escape and the browser Back button close, focus returns to the opener; opening a second overlay closes the first instead of stacking. Tests in Task 8.
3. **A backend or browser that cannot answer:** no `features.ui_level`, `/api/config` failing, or `localStorage` throwing (private mode) all mean today's UI, never a blank or half-new screen. Tests in Task 11.
4. **Reduced motion and 200 % text size:** no component depends on an animation finishing to become visible or usable; at 200 % root font size nothing overlaps or loses its control. Tests in Tasks 8 and 9, picture cases in Task 10.
5. **Dark theme for the new semantic colours:** every new semantic pair meets 4.5:1 in both modes. Test in Task 2.

---

## File structure

```
frontend/
  design/tokens.json                    + scale groups, + semantic colours (Task 2)
  scripts/build-tokens.mjs              emits --jg-* variables (Task 2)
  tailwind.config.js                    reads the scale groups; content includes juggernaut-design (Tasks 2, 3)
  .storybook/main.js, preview.jsx       Storybook config, theme and language toolbar (Tasks 1, 10)
  eslint-rules/jg-only.js               the "stay on the system" rule (Task 12)
  eslint.jg-files.json                  list of app files already migrated (Task 12)
  juggernaut-design/
    README.md, CHANGELOG.md, VERSION    what it is, how to add a component, version (Tasks 1, 14)
    index.js                            the only import surface for app code
    lib/cx.js, lib/useOverlay.js, lib/layers.js
    <Component>/<Component>.jsx         one folder per component
    <Component>/<Component>.test.jsx
    <Component>/<Component>.stories.jsx
    <Component>/<Component>.spec.md     the cross-platform specification
    native-map.md                       web name ↔ Android Tp* ↔ iOS V*
    pictures/                           picture-test runner and CI-recorded baselines (Task 10)
  src/hooks/useUiLevel.js               the new-look switch (Task 11)
  src/pages/LoginPageJg.jsx             proof screen (Task 13)
backend/app/core/config.py, api/routes/client_config.py   ui_level (Task 11)
.github/workflows/ci.yml, docs.yml, design-pictures.yml   (Tasks 1, 10)
docs/Design-System.md                   developer page (Task 14)
```

Every component spec file (`*.spec.md`) has exactly these headings, so Android and iOS can implement from it: `Purpose`, `Anatomy`, `Variants`, `States`, `Behaviour`, `Accessibility`, `Tokens used`, `Telemetry name`, `Native counterparts`.

---

### Task 1: Storybook trial and skeleton (decision gate)

Proves Storybook runs on the current toolchain before anything depends on it. If Step 4 cannot be made to pass, stop and report; do not continue to later tasks.

**Files:**
- Create: `frontend/.storybook/main.js`, `frontend/.storybook/preview.jsx`
- Create: `frontend/juggernaut-design/README.md`, `CHANGELOG.md`, `VERSION` (`0.1.0`), `index.js`, `lib/cx.js`, `lib/cx.test.js`
- Create: `frontend/juggernaut-design/Trial/Trial.stories.jsx` (deleted in Task 4)
- Modify: `frontend/package.json` (scripts `storybook`, `storybook:build`; dev dependencies), `frontend/tailwind.config.js` (content), `.github/workflows/ci.yml`

**Interfaces:**
- Produces: `cx(...parts): string` (re-export of `clsx`); `npm run storybook:build` writing `frontend/storybook-static/`; Storybook toolbar globals `theme` (`light|dark`) and `locale` (`en|de|hi|bn`).

- [ ] **Step 1:** Write `lib/cx.test.js`: `cx('a', false && 'b', ['c'])` equals `'a c'`. Run `npx vitest run juggernaut-design/lib/cx.test.js`; expect FAIL (module missing).
- [ ] **Step 2:** Create `lib/cx.js` re-exporting `clsx`; re-run; expect PASS.
- [ ] **Step 3:** Install Storybook's React + Vite framework and its accessibility and interaction-test addons as dev dependencies at the newest release that supports Vite 6 and Node 20 and is at least two weeks old; pin exact versions. `main.js`: stories glob `../juggernaut-design/**/*.stories.jsx`. `preview.jsx`: import `../src/index.css`; a decorator that sets `document.documentElement.classList.toggle('dark', theme === 'dark')`; a decorator that calls the app's i18n `changeLanguage(locale)` and waits for the lazy language chunk before rendering. Add `./juggernaut-design/**/*.{js,jsx}` to Tailwind `content`.
- [ ] **Step 4:** Write `Trial.stories.jsx` rendering `<button class="bg-orange-700 text-white font-display">Plan my trip</button>` plus a translated string from an existing namespace. Run `npm run storybook:build`. Expected: exit 0; open the built story with Playwright at both themes and `hi`: orange background present, text in Sora, the Hindi string rendered (not the key).
- [ ] **Step 5:** `ci.yml`: change the lint step to `npx eslint src/ juggernaut-design/ --max-warnings 0`; add job `design-system` (Node 20, `npm ci`, `npm run storybook:build`, upload `storybook-static` as an artifact named `storybook`, 3-day retention). Confirm `npm run build` output is unchanged in size apart from noise (Storybook must not enter the app bundle).
- [ ] **Step 6:** `README.md`: what juggernaut-design is, the folder layout, the spec headings, and "how to add a component" (spec, component, test, stories, native-map row, CHANGELOG line). Commit: `add juggernaut-design skeleton and Storybook`.

---

### Task 2: The full token set

**Files:**
- Modify: `frontend/design/tokens.json`, `frontend/scripts/build-tokens.mjs`, `frontend/tailwind.config.js`, `frontend/src/theme/tokens.css` (regenerated), `frontend/src/theme/tokens.test.js`
- Modify: `docs/Theming.md`

**Interfaces:**
- Produces: CSS variables and Tailwind utilities below. Exports from `build-tokens.mjs`: existing ones unchanged, plus `SCALE_GROUPS: string[]`.

Add to `tokens.json` (existing keys untouched):

```json
"scale": {
  "space":  {"0": 0, "1": 4, "2": 8, "3": 12, "4": 16, "6": 24, "8": 32, "12": 48},
  "radius": {"sm": 8, "md": 12, "lg": 24, "pill": 999},
  "type": {
    "display": {"size": 30, "line": 36, "weight": 700, "family": "display"},
    "title":   {"size": 22, "line": 28, "weight": 700, "family": "display"},
    "heading": {"size": 17, "line": 24, "weight": 600, "family": "display"},
    "body":    {"size": 16, "line": 24, "weight": 400, "family": "sans"},
    "body-sm": {"size": 14, "line": 20, "weight": 400, "family": "sans"},
    "label":   {"size": 13, "line": 18, "weight": 600, "family": "sans"},
    "caption": {"size": 12, "line": 16, "weight": 500, "family": "sans"}
  },
  "elevation": {"0": "none", "1": "0 1px 2px rgb(0 0 0 / 0.06)", "2": "0 4px 12px rgb(0 0 0 / 0.10)", "3": "0 12px 32px rgb(0 0 0 / 0.16)"},
  "motion": {"quick": 120, "base": 200, "slow": 320, "ease": "cubic-bezier(0.2, 0, 0, 1)", "ease-exit": "cubic-bezier(0.4, 0, 1, 1)"},
  "haptic": ["tick", "select", "success"],
  "breakpoint": {"phone": 0, "tablet": 640, "desktop": 1024, "wide": 1440},
  "layer": {"base": 0, "sticky": 10, "nav": 20, "sheet": 40, "dialog": 50, "toast": 60, "overlay": 100},
  "touch": 44
}
```

and to `semantic`: `"primary": "orange-700"` (the owner chose an orange brand colour on 2026-12-30; `orange` is already a generated family, and the contrast test in Step 1 decides the exact stop), `"on-primary": "white"`, `"surface-sunken": "gray-100"`, `"danger": "red-700"`, `"success": "emerald-700"`.

Generated names: `--jg-space-4: 16px`, `--jg-radius-md: 12px`, `--jg-type-body-size: 1rem` (sizes and line heights in rem, px ÷ 16, so text scaling works), `--jg-elevation-2`, `--jg-motion-base: 200ms`, `--jg-ease`, `--jg-layer-sheet: 40`, `--jg-touch: 44px`. Scale variables go in `:root` only (they do not change with theme). Tailwind: `spacing` gains `jg-1…jg-12`; `borderRadius` `jg-sm|md|lg|pill`; `fontSize` `jg-display…jg-caption` as `[size, {lineHeight, fontWeight}]`; `boxShadow` `jg-1…3`; `transitionDuration` `jg-quick|base|slow`; `transitionTimingFunction` `jg`, `jg-exit`; `zIndex` `jg-sticky…jg-overlay`; `minHeight`/`minWidth` `jg-touch`; `screens` gains `tablet`, `desktop`, `wide` (Tailwind's own `sm…2xl` stay). Semantic colours: `bg-primary`, `text-on-primary`, `bg-surface-sunken`, `text-danger`, `text-success`.

- [ ] **Step 1: Write failing tests** in `tokens.test.js`:
  - `buildCss(tokens)` contains `--jg-space-4: 16px;`, `--jg-type-body-size: 1rem;`, `--jg-type-caption-size: 0.75rem;`, `--jg-motion-base: 200ms;`, `--jg-layer-dialog: 50;`, `--jg-touch: 44px;` exactly once each, inside `:root` and not inside `html.dark`.
  - No type size is below 12 px.
  - `tailwindConfig.theme.extend.spacing['jg-4']` is `var(--jg-space-4)`; `screens.tablet` is `640px`.
  - Contrast (existing `contrast()` helper), light and dark: `on-primary` on `primary` ≥ 4.5; `danger` on `surface-raised` ≥ 4.5; `success` on `surface-raised` ≥ 4.5; `text` on `surface-sunken` ≥ 4.5.
  - `SEMANTIC` contains the five new names.
  - A `scale` group with an unknown shape (for example a string where a number is expected) makes `buildCss` throw with the group and key in the message.
- [ ] **Step 2:** Run `npx vitest run src/theme/tokens.test.js`; expect the new tests to FAIL.
- [ ] **Step 3:** Extend `tokens.json`, `build-tokens.mjs` and `tailwind.config.js` as above. If a dark-mode contrast test fails, the semantic reference for that name may differ per mode: allow `semantic` values to be either a string or `{"light": ref, "dark": ref}` and use that for the failing name only. Run `npm run tokens`.
- [ ] **Step 4:** Run `npm test`; expect PASS, including the existing "committed tokens.css is exactly what the generator writes" test and every existing theme test.
- [ ] **Step 5: Native generators still accept the file.** With local clones of both native repos, point each generator's check at this branch's `tokens.json` (Android: `python3 tools/web-sync/test_gen_tokens.py` with the file copied over its fixture source; iOS: `python3 tools/gen_tokens.py` against it). Expected: both produce the same colour output as before. Record the two commands and results in the PR description. If either fails, the new keys move under a sibling file `frontend/design/tokens.scale.json` and Steps 1 to 4 are adjusted to read both.
- [ ] **Step 6:** `docs/Theming.md`: a "Scale tokens" section listing the groups and the generated names. Commit: `extend design tokens beyond colour`.

---

### Task 3: Component conventions and overlay plumbing

**Files:**
- Create: `frontend/juggernaut-design/lib/layers.js`, `lib/useOverlay.js`, `lib/useOverlay.test.jsx`, `lib/useReducedMotion.js`
- Create: `frontend/src/i18n/locales/<7 langs>/jg.json`
- Modify: `frontend/vite.config.js` (alias `@jg` → `./juggernaut-design/index.js`, in both `resolve.alias` and the Vitest config), `frontend/juggernaut-design/index.js`

**Interfaces:**
- Produces:
  - `useOverlay({open, onClose, kind}) → {containerProps, titleId}` where `kind` is `'sheet'|'dialog'`. One overlay at a time across the app: opening one calls the previous one's `onClose`. Traps Tab, closes on Escape, pushes one history entry on open and closes on `popstate`, restores focus to the element focused at open, sets `inert` on the app root while open, locks body scroll.
  - `useReducedMotion() → boolean` (live `matchMedia`).
  - i18n keys `jg:close`, `jg:back`, `jg:loading`, `jg:clear`, `jg:more`.

- [ ] **Step 1: Failing tests** `useOverlay.test.jsx` (Review Focus 2): focus enters the container on open; Tab from the last focusable goes to the first; Escape calls `onClose`; `window.history.back()` calls `onClose`; after close, focus is on the opener; opening B while A is open calls A's `onClose` exactly once; unmounting while open restores scroll and `inert`.
- [ ] **Step 2:** Run; expect FAIL. Implement the three lib files; run; expect PASS.
- [ ] **Step 3:** Add the `jg` namespace in all 7 languages; run `npx vitest run src/i18n/catalog.test.js`; expect PASS.
- [ ] **Step 4:** Commit: `add overlay plumbing and conventions for juggernaut-design`.

**Conventions every component task below follows** (not repeated per task):
- Props: `className` is not accepted (variants only); `tid` sets `data-tid`; children or explicit string props carry text, already translated.
- Styling: Tailwind classes built with `cx`, using only semantic colours and `jg-*` scale utilities.
- Each component ships its `.spec.md`, `.test.jsx`, `.stories.jsx` (one story per variant and per state, plus one `LongText` story using German and Hindi sample strings), an `index.js` export, a `native-map.md` row, and a `CHANGELOG.md` line.
- Each test file includes: renders the right element role; `tid` lands on the interactive element; keyboard activation; the disabled and loading states do not fire handlers; an axe check with no violations.

---

### Task 4: Actions — Button, IconButton, Chip

**Files:** `frontend/juggernaut-design/{Button,IconButton,Chip}/…`; delete `Trial/`.

**Interfaces (Produces):**
- `Button({variant: 'primary'|'secondary'|'quiet'|'danger', size: 'md'|'lg', loading, disabled, iconStart, fullWidth, as: 'button'|'a', href, onClick, tid, children})`. `as="a"` with an `http(s)` href sets `target="_blank" rel="noopener noreferrer"`; any other scheme renders a disabled button (never a guessed link).
- `IconButton({icon, label, variant: 'quiet'|'filled', onClick, tid})`: `label` is required and becomes `aria-label`.
- `Chip({selected, onClick, onRemove, iconStart, tid, children})`: a toggle (`aria-pressed`) when `onClick` is given; a removable filter chip when `onRemove` is given (remove control is its own 44 px button labelled `jg:clear` + the chip text).

- [ ] **Step 1: Failing tests**, beyond the shared set: Button `loading` sets `aria-busy` and keeps its width; `as="a"` with `javascript:alert(1)` renders no anchor; minimum height is `jg-touch`; a 40-character German label wraps to two lines without clipping (assert `scrollWidth <= clientWidth` in the story's container at 360 px via the picture runner in Task 10, and here that no `truncate`/`overflow-hidden` class is present). IconButton without `label` throws in development. Chip `onRemove` does not fire `onClick`.
- [ ] **Step 2:** Run; FAIL. Implement; run; PASS.
- [ ] **Step 3:** Stories and specs. `npm run storybook:build`; expect exit 0. Commit: `add Button, IconButton and Chip`.

---

### Task 5: Surfaces and rows — Card, ListRow, SectionHeader, Badge, PriceText

**Files:** `frontend/juggernaut-design/{Card,ListRow,SectionHeader,Badge,PriceText}/…`

**Interfaces (Produces):**
- `Card({as, padding: 'sm'|'md', interactive, onClick, tid, children})`: `interactive` renders a `button`-role element with a focus ring.
- `ListRow({title, subtitle, start, end, href, onClick, tid})`: one row, min height `jg-touch` + 8; chevron only when navigable.
- `SectionHeader({title, answer, badge, loading, open, onToggle, count, tid})`: the answer-first header from spec §5.3: `title`, a one-line `answer`, an optional `<Badge>`, a quiet loading dot while `loading`, and a "See all {count}" toggle wired to `aria-expanded`/`aria-controls`. No colour-coded status.
- `Badge({kind: 'verified'|'official'|'live'|'found-online'|'estimate', label, asOf})`: `kind` outside that list renders nothing.
- `PriceText({amount, currency, basis: 'total'|'per-person'|'per-night', estimate, unknown})`: uses `src/i18n/format.js` `fmtCurrency`; `unknown` renders the translated "price unknown" text passed as `children`, never `0`.

- [ ] **Step 1: Failing tests:** Badge with `kind="unverified"`, `"partial"`, `"conflict"` or `"pending"` renders nothing (positive-only rule); `official` shows `asOf` formatted with `fmtDate`. PriceText with `unknown` never renders a digit; with `estimate` renders the estimate label next to the amount; `amount={0}` with `unknown={false}` renders the formatted zero. SectionHeader: toggle flips `aria-expanded`; with `loading` and no `answer` shows the loading text from `jg:loading`. ListRow with neither `href` nor `onClick` is not focusable.
- [ ] **Step 2:** Run; FAIL. Implement; PASS. Stories, specs. Commit: `add Card, ListRow, SectionHeader, Badge and PriceText`.

---

### Task 6: Inputs — TextField, Bar

**Files:** `frontend/juggernaut-design/{TextField,Bar}/…`

**Interfaces (Produces):**
- `TextField({id, label, value, onChange, type, hint, error, required, iconStart, tid})`: visible `<label for>`; `error` sets `aria-invalid` and is linked with `aria-describedby`; input font size is 16 px (prevents iOS zoom).
- `Bar({value, onChange, onSubmit, placeholder, groups, onPick, size: 'lg'|'compact', tid})`, the single ask-or-jump input (spec §5.1), presentational only in this plan. `groups` is `[{id, label, items: [{id, title, subtitle}]}]`; it renders as a combobox (`role="combobox"`, `aria-expanded`, `aria-activedescendant`) with a listbox of grouped options. `onPick(groupId, item)`; Enter with no highlighted item calls `onSubmit(value)`.

- [ ] **Step 1: Failing tests:** TextField error wiring; label click focuses input. Bar: ArrowDown/ArrowUp move across group boundaries; Home/End; Enter picks the highlighted item; Enter with none highlighted submits the text; Escape closes the list and keeps the text; an empty `groups` renders no listbox; group labels are not selectable options.
- [ ] **Step 2:** Run; FAIL. Implement; PASS. Stories (Bar with the spec's "visa" example data), specs. Commit: `add TextField and Bar`.

---

### Task 7: Navigation — Tabs, TopBar, BottomTabs

**Files:** `frontend/juggernaut-design/{Tabs,TopBar,BottomTabs}/…`

**Interfaces (Produces):**
- `Tabs({variant: 'navigation'|'section'|'filter'|'rail', items: [{id, label, icon?, count?, loading?, disabled?}], value, onChange, label, tid})`. The three sanctioned styles from spec §5.7. `navigation` and `filter`: `role="tablist"`, roving tabindex, arrow keys. `section`: a horizontally scrolling `nav` of links with `aria-current`, optional run labels via items `{type: 'label', label}`, and the active item scrolled into view. `rail` is the same list laid out vertically for the plan's section rail (icon over short label on phones, icon beside full label from the `desktop` breakpoint), with an optional `count` badge.
- `TopBar({title, subtitle, onBack, actions, collapsed, tid})`.
- `BottomTabs({items: [{id, label, icon, badge?}], value, onChange, tid})`: at most 5 items (throws in development above 5); labels never truncate: font is `jg-caption` and a label that does not fit wraps to a second line.

- [ ] **Step 1: Failing tests** (Review Focus 1): Tabs arrow keys wrap and skip disabled items; `section` variant marks exactly one `aria-current`; BottomTabs with 6 items throws; BottomTabs renders the full Hindi label text for "सूचनाएँ और निगरानी" with no `truncate` class; each tab's hit area min height is `jg-touch`; a `badge` number is included in the accessible name.
- [ ] **Step 2:** Run; FAIL. Implement; PASS. Stories include the four-tab set from the spec (Home, Trips, Inbox, You) in en, de, hi, bn. Specs. Commit: `add Tabs, TopBar and BottomTabs`.

---

### Task 8: Overlays — Sheet, Dialog, Toast

**Files:** `frontend/juggernaut-design/{Sheet,Dialog,Toast}/…`

**Interfaces:**
- Consumes: `useOverlay`, `useReducedMotion` (Task 3).
- Produces:
  - `Sheet({open, onClose, title, side: 'bottom'|'end', children, footer, tid})`: bottom sheet below the `tablet` breakpoint, side panel from it (`side` overrides). Always has a visible close button. z-index `jg-sheet`.
  - `Dialog({open, onClose, title, children, actions, tone: 'default'|'danger', tid})`: `role="dialog"` or `alertdialog` for `danger`. z-index `jg-dialog`.
  - `ToastProvider`, `useToast() → {show({message, action?: {label, onClick}, tone?})}`: one polite live region, z-index `jg-toast`, auto-dismiss after 6 s unless it has an action (then 10 s), pauses on hover and focus.

- [ ] **Step 1: Failing tests** (Review Focus 2 and 4): Sheet and Dialog get `aria-modal`, are labelled by their title, and close via close button, Escape and Back; opening a Dialog while a Sheet is open closes the Sheet; with reduced motion on, the open element has no transition class and is visible on the first frame; content is in the DOM and visible immediately on open (no dependence on `animationend`). Toast: message announced in a `role="status"` region; action button reachable by keyboard; a second toast replaces the first.
- [ ] **Step 2:** Run; FAIL. Implement; PASS. Stories, specs. Commit: `add Sheet, Dialog and Toast`.

---

### Task 9: Status — Skeleton, EmptyState, ErrorState, ProgressRing, PlanPill

**Files:** `frontend/juggernaut-design/{Skeleton,EmptyState,ErrorState,ProgressRing,PlanPill}/…`

**Interfaces (Produces):**
- `Skeleton({shape: 'line'|'block'|'circle', width, height, lines})`: `aria-hidden`; shimmer off under reduced motion.
- `EmptyState({title, body, action: {label, onClick}, media})` and `ErrorState({title, body, onRetry, retryLabel})`: `ErrorState` uses `role="alert"`.
- `ProgressRing({value, max, label, size})`: `role="img"` with `aria-label` = `label`; clamps `value` to `0…max`; `max={0}` renders an empty ring, not `NaN`.
- `PlanPill({count, totalText, statusText, onOpen, tid})`: the sticky bottom bar from spec §5.3; one button, full width, min height 56 px, z-index `jg-nav`; `count={0}` renders nothing.

- [ ] **Step 1: Failing tests:** ProgressRing with `value > max`, negative `value`, and `max = 0`; PlanPill with `count = 0` renders nothing and with a long `totalText` wraps rather than clips; ErrorState retry fires once per click; Skeleton has no animation class under reduced motion (Review Focus 4).
- [ ] **Step 2:** Run; FAIL. Implement; PASS. Stories, specs. Commit: `add status components and PlanPill`.

---

### Task 10: Storybook matrix, picture tests and publishing

**Files:**
- Create: `frontend/juggernaut-design/pictures/run.mjs`, `pictures/cases.json`, `pictures/baseline/` (CI-recorded), `frontend/juggernaut-design/Patterns/*.stories.jsx`
- Create: `.github/workflows/design-pictures.yml`
- Modify: `.github/workflows/ci.yml` (`design-system` job), `.github/workflows/docs.yml`, `frontend/package.json` (script `pictures`, dev dependency Playwright, pinned)

**Interfaces:**
- Consumes: built `storybook-static/`.
- Produces: `npm run pictures -- --check|--record`; published site path `/storybook/` beside the docs.

- [ ] **Step 1: Pattern stories** composed only from Tasks 4 to 9 with the spec's sample content: the verdict, a "needs you" card, an answer-first section (closed and open), filter chips with their Sheet, a readiness step, the four-tab shell.
- [ ] **Step 2: `cases.json`** caps the matrix: every story once at 390 px, light, English. Additionally dark for every story; 360 px + German, Hindi and Bengali for Button, Chip, Tabs, BottomTabs, SectionHeader, PlanPill and the patterns; 1440 px for Sheet, Dialog, TopBar and the patterns; one case per component at 200 % root font size (Review Focus 4).
- [ ] **Step 3: `run.mjs`:** serves `storybook-static`, opens each case's story iframe with Playwright, waits for fonts, asserts no element inside the story root has `scrollWidth > clientWidth + 1` unless it is marked `data-scrolls` (catches clipped long text, Review Focus 1), runs axe on the story, then compares a screenshot with `baseline/` at a 0.1 % pixel threshold. `--record` writes baselines instead.
- [ ] **Step 4:** `design-pictures.yml`: `workflow_dispatch` only; runs in a pinned Playwright container with Noto Devanagari and Bengali fonts installed; runs `npm run pictures -- --record` and opens a pull request with the changed baselines. Baselines are never recorded on a developer machine.
- [ ] **Step 5:** `ci.yml` `design-system` job: same container; after the Storybook build runs Storybook's interaction tests and `npm run pictures -- --check`; uploads a diff artifact on failure. First run: dispatch the record workflow once, merge its baselines.
- [ ] **Step 6:** `docs.yml`: add `frontend/juggernaut-design/**`, `frontend/.storybook/**`, `frontend/design/**` to the pull-request path filter; in `build`, add Node 20, `npm ci`, `npm run storybook:build` in `frontend`, and copy `frontend/storybook-static` to `site/storybook` before the upload. The `publish` job is unchanged (it still installs nothing).
- [ ] **Step 7:** Verify locally: `mkdocs build && cp -r frontend/storybook-static site/storybook`, serve `site/`, open `/storybook/` with Playwright; a component story renders. Commit: `test and publish the juggernaut-design Storybook`.

---

### Task 11: The new-look switch

**Files:**
- Modify: `backend/app/core/config.py`, `backend/app/api/routes/client_config.py`, `backend/tests/test_client_config.py`, `docs/Configuration.md`
- Create: `frontend/src/hooks/useUiLevel.js`, `frontend/src/hooks/useUiLevel.test.js`
- Modify: `backend/app/telemetry/registry.py`, `docs/Telemetry.md`

**Interfaces:**
- Produces:
  - Setting `ui_level: int = 0` (env `UI_LEVEL`, clamped to 0–8); `/api/config` → `features.ui_level` (int).
  - `uiLevelState(config, override) → {level: number, source: 'config'|'override'|'off'}` and `useUiLevel() → {level, loaded, atLeast(n): boolean}`. Override key `tp_ui` in localStorage: a number string sets the level for this browser; `"0"` forces today's UI. Mirrors `useWorkspace.js`.
  - Telemetry event `ui_shell` with props `level` (int 0–8) and `source` (enum), emitted once per page load after `/api/config` answers.
- Level meaning: `1` = juggernaut-design foundation screens (this plan's proof screen); from `3` up the number is the spec's phase number (3 = answer-first plan, 5 = new shell). Phases 1 and 2 show nothing new, so 1 is free for the foundation.

- [ ] **Step 1: Failing backend tests:** default config has `features.ui_level == 0`; `UI_LEVEL=3` → `3`; `UI_LEVEL=99` → `8`; `UI_LEVEL=-1` → `0`. Run `cd backend && python3 -m pytest -q tests/test_client_config.py`; FAIL. Implement; PASS.
- [ ] **Step 2: Failing frontend tests** (Review Focus 3): the override works the way `tp_journey` does (it is how a phase is opt-in before it is default): no server value + no override → 0; no server value + override `"1"` → 1, source `override`; server 3 + override `"0"` → 0; server 3 + override `"abc"` → 3; `localStorage.getItem` throwing → server value; `/api/config` not loaded → `atLeast(1)` is false.
- [ ] **Step 3:** Run; FAIL. Implement `useUiLevel.js`; PASS.
- [ ] **Step 4:** Add `ui_shell` to the registry following the existing shell event's pattern, list it in `docs/Telemetry.md` (the registry test requires it), document `UI_LEVEL` in `docs/Configuration.md`. Run `python3 -m pytest -q` in `backend`; PASS. Commit: `add the ui_level switch`.

---

### Task 12: Lint rule — stay on the system

**Files:**
- Create: `frontend/eslint-rules/jg-only.js`, `frontend/eslint-rules/jg-only.test.js`, `frontend/eslint.jg-files.json` (`[]` initially)
- Modify: `frontend/eslint.config.js`

**Interfaces:**
- Produces: ESLint rule `jg/only`, applied to `juggernaut-design/**` and to every file listed in `eslint.jg-files.json`. It reports, in JSX `className` strings and `cx()` arguments: arbitrary text sizes (`text-[…]`), raw palette families (`gray-`, `slate-`, `stone-`, `teal-`, `red-`, `emerald-`, … every name in `FAMILIES`) in colour utilities, Tailwind's own `rounded-*`, `shadow-*`, `z-*` and `duration-*` where a `jg-*` equivalent exists, physical `pl-/pr-/ml-/mr-/left-/right-`; and any JSX attribute `role="dialog"` or `role="alertdialog"` outside `juggernaut-design/`.

- [ ] **Step 1: Failing tests** with ESLint's `RuleTester`: each forbidden class reports once with a message naming the replacement (`text-[11px]` → "use text-jg-caption"); allowed: `bg-surface`, `text-text-muted`, `p-jg-4`, `rounded-jg-md`, `ps-jg-4`; a file not in the list is not checked.
- [ ] **Step 2:** Run; FAIL. Implement; wire into `eslint.config.js`; PASS. Run `npx eslint src/ juggernaut-design/ --max-warnings 0`; fix any report inside `juggernaut-design/`.
- [ ] **Step 3:** Commit: `add the juggernaut-design lint rule`.

---

### Task 13: Proof screen — sign-in on juggernaut-design

**Files:**
- Create: `frontend/src/pages/LoginPageJg.jsx`, `frontend/src/pages/LoginPageJg.test.jsx`
- Modify: `frontend/src/App.jsx` (route `/login` renders `LoginPageJg` when `useUiLevel().atLeast(1)`, else `LoginPage`), `frontend/eslint.jg-files.json` (add the new file), `docs/Feature-Parity.md`

**Interfaces:**
- Consumes: `Button`, `TextField`, `Card`, `ErrorState`/inline error, `useUiLevel`; the same auth calls, i18n keys and `data-tid` names as `LoginPage.jsx`.

- [ ] **Step 1: Failing tests:** every `data-tid` present in `LoginPage.jsx` is present in `LoginPageJg` (read the list from the old file in the test, so a later addition to either is caught); submitting calls the same login function with the same arguments; a failed login shows the server's message; social buttons render exactly as the existing `SocialSignInButtons` component decides; the language and theme controls are present (spec §5.1 keeps them on sign-in pages); with level 0 the route renders the old page (existing `LoginPage.test.jsx` stays green, untouched).
- [ ] **Step 2:** Run; FAIL. Implement `LoginPageJg.jsx` from juggernaut-design components only (the lint rule now applies to it); wire the route. PASS.
- [ ] **Step 3: Headless-browser verification** (constitution, principle 5): run the frontend with the mocked API, set `localStorage.tp_ui = "1"`, screenshot `/login` at 360 × 640 and 1440 × 900, light and dark, English and Hindi; confirm no clipped text, visible focus ring on Tab, and that removing the override shows the old page. Attach the screenshots to the PR.
- [ ] **Step 4:** `docs/Feature-Parity.md`: add a "juggernaut-design sign-in" row (web: behind `ui_level ≥ 1`; Android and iOS: pending 0B/0C). Commit: `move sign-in onto juggernaut-design behind ui_level`.

---

### Task 14: Documentation and hand-off to the native plans

**Files:**
- Create: `docs/Design-System.md`; Modify: `mkdocs.yml` (nav, under the developer section), `CLAUDE.md` (Frontend section: a juggernaut-design paragraph and the lint/test commands), `frontend/juggernaut-design/native-map.md`, `CHANGELOG.md`, `VERSION` (`1.0.0`)

- [ ] **Step 1:** `docs/Design-System.md`: what juggernaut-design is; the three layers; where things live; the link to `/storybook/`; the definition of done for a component (spec §5.7); how versions and native pins work (a native repo records the juggernaut-design version its pinned web commit carries; a change that alters a native screen is flagged in the changelog); the `ui_level` table.
- [ ] **Step 2:** `native-map.md` complete for all 21 components: web name, Android name (existing `Tp*` or "to build in 0B"), iOS name (existing `V*`/unprefixed or "to build").
- [ ] **Step 3:** Run `mkdocs build --strict`; expect no warnings. Run the full gates: `npm test`, `npx eslint src/ juggernaut-design/ --max-warnings 0`, `npm run build`, `npm run storybook:build`, `cd backend && python3 -m pytest -q`, `ruff check backend/`. All pass.
- [ ] **Step 4:** Commit: `document juggernaut-design 1.0`. Then write the 0B (Android) and 0C (iOS) plans from the specs and `native-map.md`.

---

## Exit check against the spec (Phase 0, §5.7)

| Spec criterion | Covered by |
|---|---|
| Storybook trial first | Task 1 |
| Full token set generates on web; native generators unaffected | Task 2 (native generation itself: plans 0B, 0C) |
| Version 1 components on web in Storybook | Tasks 4 to 9 |
| Picture tests, accessibility checks, capped matrix, pinned fonts | Task 10 |
| Storybook published beside the docs, never shipped | Tasks 1, 10 |
| Lint rules on | Task 12 |
| New-look switch | Task 11 |
| One real screen as proof, behind the switch | Task 13 |
| Ownership, versions, mapping table | Task 14 |
| Android match, Android screenshot tool, iOS tokens | plans 0B and 0C |
| Mockups, user sessions, visual direction | owner track |
