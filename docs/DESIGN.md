---
version: alpha
name: Muse Mosaic Design System
description: "Technical Minimalist & Linear Modern design system for the Muse Mosaic Autonomous Data Assembly Studio cockpit."
colors:
  primary: "#0037b0"
  primary-container: "#1d4ed8"
  on-primary: "#ffffff"
  on-primary-container: "#cad3ff"
  primary-fixed: "#dce1ff"
  primary-fixed-dim: "#b7c4ff"
  on-primary-fixed: "#001551"
  on-primary-fixed-variant: "#0039b5"
  inverse-primary: "#b7c4ff"
  secondary: "#4b41e1"
  secondary-container: "#645efb"
  on-secondary: "#ffffff"
  on-secondary-container: "#fffbff"
  secondary-fixed: "#e2dfff"
  secondary-fixed-dim: "#c3c0ff"
  on-secondary-fixed: "#0f0069"
  on-secondary-fixed-variant: "#3323cc"
  tertiary: "#5700c0"
  tertiary-container: "#712ae2"
  on-tertiary: "#ffffff"
  on-tertiary-container: "#dfccff"
  tertiary-fixed: "#eaddff"
  tertiary-fixed-dim: "#d2bbff"
  on-tertiary-fixed: "#25005a"
  on-tertiary-fixed-variant: "#5a00c6"
  background: "#faf8ff"
  on-background: "#131b2e"
  surface: "#faf8ff"
  surface-bright: "#faf8ff"
  surface-dim: "#d2d9f4"
  surface-variant: "#dae2fd"
  surface-tint: "#2151da"
  surface-container-lowest: "#ffffff"
  surface-container-low: "#f2f3ff"
  surface-container: "#eaedff"
  surface-container-high: "#e2e7ff"
  surface-container-highest: "#dae2fd"
  on-surface: "#131b2e"
  on-surface-variant: "#434655"
  inverse-surface: "#283044"
  inverse-on-surface: "#eef0ff"
  outline: "#747686"
  outline-variant: "#c4c5d7"
  error: "#ba1a1a"
  on-error: "#ffffff"
  error-container: "#ffdad6"
  on-error-container: "#93000a"
  slate-canvas: "#F1F5F9"
  surface-panel: "#FFFFFF"
  surface-muted: "#F8FAFC"
  border-subtle: "#E2E8F0"
  border-strong: "#CBD5E1"
  text-primary: "#0F172A"
  text-body: "#334155"
  text-muted: "#64748B"
  status-verified: "#059669"
  status-verified-deep: "#15803D"
  status-verified-surface: "#ECFDF5"
  status-verified-border: "#86EFAC"
  status-warning: "#D97706"
  status-warning-deep: "#B45309"
  status-warning-surface: "#FFFBEB"
  status-warning-border: "#FDE68A"
  status-error: "#DC2626"
  status-error-deep: "#991B1B"
  status-error-surface: "#FEF2F2"
  status-error-border: "#FCA5A5"
  source-salesforce: "#2563EB"
  source-sap: "#0F766E"
  source-ciam: "#7C3AED"
  source-pim: "#EA580C"
  source-erp: "#475569"
  source-market: "#DB2777"
typography:
  headline-xl:
    fontFamily: Inter
    fontSize: 24px
    fontWeight: 800
    lineHeight: 32px
    letterSpacing: -0.03em
  headline-lg:
    fontFamily: Inter
    fontSize: 19px
    fontWeight: 800
    lineHeight: 26px
    letterSpacing: -0.025em
  headline-md:
    fontFamily: Inter
    fontSize: 16px
    fontWeight: 700
    lineHeight: 22px
    letterSpacing: -0.02em
  headline-sm:
    fontFamily: Inter
    fontSize: 14px
    fontWeight: 700
    lineHeight: 20px
    letterSpacing: -0.01em
  body-lg:
    fontFamily: Inter
    fontSize: 15px
    fontWeight: 400
    lineHeight: 24px
    letterSpacing: 0em
  body-md:
    fontFamily: Inter
    fontSize: 13.5px
    fontWeight: 400
    lineHeight: 21px
    letterSpacing: 0em
  body-sm:
    fontFamily: Inter
    fontSize: 12px
    fontWeight: 400
    lineHeight: 18px
    letterSpacing: 0em
  label-lg:
    fontFamily: Inter
    fontSize: 13px
    fontWeight: 600
    lineHeight: 18px
    letterSpacing: 0.01em
  label-md:
    fontFamily: Inter
    fontSize: 11px
    fontWeight: 700
    lineHeight: 16px
    letterSpacing: 0.04em
  code-md:
    fontFamily: JetBrains Mono
    fontSize: 12px
    fontWeight: 400
    lineHeight: 18px
    letterSpacing: 0em
  code-sm:
    fontFamily: JetBrains Mono
    fontSize: 10.5px
    fontWeight: 400
    lineHeight: 15px
    letterSpacing: 0.02em
  caption-micro:
    fontFamily: Inter
    fontSize: 10px
    fontWeight: 600
    lineHeight: 14px
    letterSpacing: 0.05em
rounded:
  sm: 0.25rem
  md: 0.375rem
  lg: 0.5rem
  xl: 0.75rem
  full: 9999px
spacing:
  space-xxs: 0.125rem
  space-xs: 0.25rem
  space-sm: 0.5rem
  space-md: 0.75rem
  space-lg: 1rem
  space-xl: 1.5rem
  space-2xl: 2rem
  gutter-dense: 0.5rem
  gutter: 1rem
  margin: 1.75rem
  margin-mobile: 1rem
components:
  page-canvas:
    backgroundColor: "{colors.slate-canvas}"
    textColor: "{colors.text-body}"
  button-primary:
    backgroundColor: "{colors.primary}"
    textColor: "{colors.on-primary}"
    rounded: "{rounded.lg}"
    padding: 6px 12px
  button-primary-hover:
    backgroundColor: "{colors.primary-container}"
  button-secondary:
    backgroundColor: "{colors.surface-panel}"
    textColor: "{colors.text-primary}"
    rounded: "{rounded.md}"
    padding: 6px 12px
  button-secondary-hover:
    backgroundColor: "{colors.surface-muted}"
  card-panel:
    backgroundColor: "{colors.surface-panel}"
    textColor: "{colors.text-primary}"
    rounded: "{rounded.xl}"
    padding: "{spacing.space-lg}"
  card-stage:
    backgroundColor: "{colors.surface-muted}"
    textColor: "{colors.text-muted}"
    rounded: "{rounded.lg}"
    padding: "{spacing.space-md}"
  card-stage-verified:
    backgroundColor: "{colors.surface-panel}"
    textColor: "{colors.status-verified-deep}"
    rounded: "{rounded.lg}"
    padding: "{spacing.space-md}"
  pill-status:
    backgroundColor: "{colors.status-verified-surface}"
    textColor: "{colors.status-verified-deep}"
    rounded: "{rounded.full}"
    padding: 4px 10px
  pill-warning:
    backgroundColor: "{colors.status-warning-surface}"
    textColor: "{colors.status-warning-deep}"
    rounded: "{rounded.full}"
    padding: 4px 10px
  badge-warning:
    backgroundColor: "{colors.status-warning}"
    textColor: "{colors.text-primary}"
    rounded: "{rounded.sm}"
    padding: 2px 6px
  pill-error:
    backgroundColor: "{colors.status-error-surface}"
    textColor: "{colors.status-error-deep}"
    rounded: "{rounded.full}"
    padding: 4px 10px
  badge-error:
    backgroundColor: "{colors.status-error}"
    textColor: "{colors.on-error}"
    rounded: "{rounded.sm}"
    padding: 2px 6px
  dot-source-salesforce:
    backgroundColor: "{colors.source-salesforce}"
    rounded: "{rounded.full}"
    size: 8px
  dot-source-sap:
    backgroundColor: "{colors.source-sap}"
    rounded: "{rounded.full}"
    size: 8px
  dot-source-ciam:
    backgroundColor: "{colors.source-ciam}"
    rounded: "{rounded.full}"
    size: 8px
  dot-source-pim:
    backgroundColor: "{colors.source-pim}"
    rounded: "{rounded.full}"
    size: 8px
  dot-source-erp:
    backgroundColor: "{colors.source-erp}"
    rounded: "{rounded.full}"
    size: 8px
  dot-source-market:
    backgroundColor: "{colors.source-market}"
    rounded: "{rounded.full}"
    size: 8px
  input-field:
    backgroundColor: "{colors.surface-panel}"
    textColor: "{colors.text-primary}"
    rounded: "{rounded.lg}"
    height: 36px
    padding: 0 8px
  modal-dialog:
    backgroundColor: "{colors.surface-panel}"
    textColor: "{colors.text-primary}"
    rounded: "{rounded.xl}"
    padding: "{spacing.margin}"
---

## Overview

Muse Mosaic is an **Autonomous Data Assembly Studio** built around **Deterministic Veracity and Observability**. The v0.4.0 Studio (`web/index.html` + `web/tokens.css` + ES modules under `web/js/`) presents live ledger telemetry, Datalog policy execution, operational invariants, and downstream dispatch controls across five left-rail workspaces (Command Center, Live Event Lab, Entity Explorer, Steward Workbench, Policy & Models).

- **Design Movement**: Technical Minimalist & Linear Modern — crisp `1px` structural framing on a cool slate canvas (`#F1F5F9`), high-contrast slate typography (`#0F172A`), and jewel-toned semantic status accents.
- **Evidentiary Semantics**: Visual attributes encode trust boundaries directly. Solid emerald borders (`#86EFAC`) mark Datalog-certified facts and Stage 05 dispatch; dashed amber borders (`#FDE68A` / `#D97706`) mark probabilistic hypotheses or policy-quarantined disputes; crimson (`#DC2626`) marks API-unreachable or policy-violation states.
- **Zero-Fabrication Principle**: Every KPI, stage count, rule row, and Merkle root is read live from `mosaic-api` (or explicitly labeled `DEMO SNAPSHOT` / `API UNREACHABLE · DEMO` when the ledger is empty or offline).

## Colors

The palette anchors on a cool slate canvas (`#F1F5F9`) with pure white elevated panels (`#FFFFFF`) and muted sub-cards (`#F8FAFC`), paired with royal blue (`#0037b0` / `#1d4ed8`) for primary actions and indigo (`#4b41e1`) for graph clustering.

- **Canvas & Surfaces**:
  - `slate-canvas` (`#F1F5F9`): Base page background (`<body>`).
  - `surface-panel` (`#FFFFFF`): Sticky header, KPI cards, section containers, modals, and Stage 05 active dispatch card.
  - `surface-muted` (`#F8FAFC`): Nested stage cards (Stages 01–04), Horn clause blocks, dispatch target cards, and form dropzones.
  - `border-subtle` (`#E2E8F0`) and `border-strong` (`#CBD5E1`): `1px` structural dividers, card outlines, and interactive input borders.
- **Text Hierarchy**:
  - `text-primary` (`#0F172A`): Headings, KPI numerals, primary values, and active labels.
  - `text-body` (`#334155`): Descriptions, Horn clause text, and secondary controls.
  - `text-muted` (`#64748B`): Section kickers, metadata labels, units, and timestamps.
- **Semantic Trust States**:
  - **Verified / Certified**: `status-verified` (`#059669`), `status-verified-deep` (`#15803D`), `status-verified-surface` (`#ECFDF5`), `status-verified-border` (`#86EFAC`).
  - **Quarantine / Warning**: `status-warning` (`#D97706`), `status-warning-deep` (`#B45309`), `status-warning-surface` (`#FFFBEB`), `status-warning-border` (`#FDE68A`).
  - **Error / Unreachable**: `status-error` (`#DC2626`), `status-error-deep` (`#991B1B`), `status-error-surface` (`#FEF2F2`), `status-error-border` (`#FCA5A5`).
- **Source System Provenance Tokens**:
  - `source-salesforce` (`#2563EB`), `source-sap` (`#0F766E`), `source-ciam` (`#7C3AED`), `source-pim` (`#EA580C`), `source-erp` (`#475569`), `source-market` (`#DB2777`). Used as `6px`–`8px` circular dots on dataset pills and Stage 01 source rows.

## Typography

Two typefaces carry the entire interface, loaded via Google Fonts with system fallbacks:

- **Interface & Narrative (`Inter`)**:
  - `headline-xl` (`24px / 32px`, `800`, `-0.03em`): Primary KPI metrics (`#kpi-shards`, `#kpi-clusters`, `#kpi-goldens`, etc.).
  - `headline-lg` (`19px / 26px`, `800`, `-0.025em`): Section titles (`High-Throughput Autonomous Pipeline Landscape Map`, `Autonomous Downstream Export & Agent Dispatch Deck`, modal titles).
  - `headline-md` (`16px / 22px`, `700`, `-0.02em`): Brand title (`Muse Mosaic`).
  - `headline-sm` (`14px / 20px`, `700`, `-0.01em`): Stage card titles, Invariant titles, Dispatch target titles, and dialog headers.
  - `body-md` (`13.5px / 21px`, `400`) & `body-sm` (`12px / 18px`, `400`): Operational copy and descriptions.
  - `label-lg` (`13px / 18px`, `600`, `0.01em`): Header navigation tabs and modal action buttons.
  - `label-md` (`11px / 16px`, `700`, `0.04em`): Uppercase KPI kickers and form field labels.
  - `caption-micro` (`10px / 14px`, `600`, `0.05em`): Sub-labels, stage badges (`STAGE 01`–`05`), and footer notes.
- **Technical & Proof Data (`JetBrains Mono`)**:
  - `code-md` (`12px / 18px`, `400`) & `code-sm` (`10.5px / 15px`, `400`, `0.02em`): Mandatory for Datalog Horn clauses, rule IDs (`R1`, `R2`, `L1`, `C1`), run IDs, latency telemetry, Merkle roots, JSON Schema textareas, and status pills.

## Layout

The studio uses a single-page centered cockpit constrained to `max-w-[1560px]` with `space-xl` (`1.5rem`) vertical rhythm and `margin` (`1.75rem`) horizontal padding:

1. **Sticky Application Header (`min-h-[52px]`)**: Two-row wrap-safe ribbon with brand lockup, Dataset Pill, Policy Profile selector, `Muse Impact` & `Policy Copilot` triggers, Autonomy Status Pill, and `xl:flex` phase navigation (`1. Ingested Shards`, `2. Autonomous Datalog Pipeline`, `3. Verified Goldens`).
2. **Executive KPI Banner (`#intake`)**: `grid-cols-2 sm:grid-cols-3 lg:grid-cols-6` with `space-md` (`0.75rem`) gap.
3. **5-Stage Panoramic Pipeline (`#pipeline`)**: `grid-cols-1 sm:grid-cols-2 xl:grid-cols-5` with `space-md` (`0.75rem`) gap, followed by the full-width **Live Stream Diagnostics Bar**.
4. **Operational Invariants Grid**: `grid-cols-1 md:grid-cols-2 lg:grid-cols-4` with `space-md` (`0.75rem`) gap.
5. **Downstream Export & Agent Dispatch Deck (`#goldens`)**: `grid-cols-1 md:grid-cols-3` with `space-lg` (`1rem`) gap and executive summary footer.
6. **Spacing Scale**: All spacing adheres to the `tailwind.config.js` scale (`space-xxs: 0.125rem` through `space-2xl: 2rem`, `margin: 1.75rem`).

## Elevation & Depth

Depth is functional rather than decorative, relying on `1px` borders and restrained slate shadows:

- **Level 0 (Canvas)**: `bg-slate-canvas` (`#F1F5F9`) flat plane.
- **Level 1 (Panels & Cards)**: `bg-surface-panel` (`#FFFFFF`) with `1px solid border-subtle` (`#E2E8F0`) and `shadow-sm` (`0 1px 2px 0 rgba(0, 0, 0, 0.05)`). Stage 05 uses `border-2 border-status-verified-border` to anchor the final verified output.
- **Level 2 (Sticky Header)**: `sticky top-0 z-30 bg-surface-panel shadow-sm border-b border-border-subtle backdrop-blur-md`.
- **Level 3 (Toasts)**: `z-50` floating stack (`bottom-6 right-6`) with `shadow-[0_8px_24px_rgba(15,23,42,0.12)]`.
- **Level 4 (Modals & Dialogs)**: `z-40` centered overlays (`#source-modal`, `#muse-dialog`, `#copilot-dialog`) with `shadow-[0_24px_64px_rgba(15,23,42,0.28)]` over a `rgba(15, 23, 42, 0.35)` / `black/40` backdrop scrim.

## Shapes

Corner radii follow a tight enterprise scale defined in `web/tailwind.config.js`:

- **`rounded-xl` (`0.75rem` / `12px`)**: Top-level section containers, KPI cards, Invariant cards, and modal/dialog shells.
- **`rounded-lg` (`0.5rem` / `8px`)**: Stage 01–05 cards, Dispatch target cards, form inputs/selects/textareas, primary modal buttons, and toast notifications.
- **`rounded-md` (`0.375rem` / `6px`)**: Secondary full-width deck action buttons and inline status/error banners.
- **`rounded` (`0.25rem` / `4px`)**: Compact rule rows, source rows, Horn clause blocks, and numbered step badges.
- **`rounded-full` (`9999px`)**: Header control pills (`#dataset-pill`, `#policy-select`, `#muse-open`, `#copilot-open`, `#autonomy-pill`), status indicator dots, and progress tracks.

## Components

- **Header Control Pills**: `rounded-full`, `font-code-sm`, `whitespace-nowrap`, `focus-visible:ring-2 focus-visible:ring-primary/40`. `#copilot-open` uses solid `bg-primary text-on-primary`; `#muse-open` and `#dataset-pill` use `bg-surface-panel` / `bg-surface-muted` with `border-border-strong`.
- **KPI Cards**: `bg-surface-panel p-space-lg rounded-xl border border-border-subtle`. The Certified Goldens card uses `border-status-verified-border bg-gradient-to-b from-white to-status-verified-surface/30`.
- **Pipeline Stage Cards**: `bg-surface-muted rounded-lg border border-border-subtle p-space-md` (Stages 01–04) and `bg-surface-panel border-2 border-status-verified-border` (Stage 05). Stage 03 includes an expandable `<details>` block for active profile Horn clauses.
- **Modals & Native Dialogs**:
  - `#source-modal`: Custom `<div role="dialog" aria-modal="true">` with sticky header/footer and 2-column grid (`Source dataset` + `Expected output` Draft 2020-12 JSON Schema).
  - `#muse-dialog` & `#copilot-dialog`: Native `<dialog>` elements opened via `.showModal()`.
- **Inputs & Textareas**: `36px` (`h-9`) selects and `font-code-sm` monospace textareas with `border-border-strong`, `focus:border-primary focus:ring-1 focus:ring-primary`.
- **Toast Notifications**: Positioned `fixed bottom-6 right-6 z-50` with `toastIn` `180ms ease-out` entrance and semantic border/surface colors (`ok`, `warn`, `err`).

## Do's and Don'ts

- **Do** rebuild `web/studio.css` via `scripts/build_css.sh` after any Tailwind class changes in `web/index.html` or `web/studio.js` (`test_ui_wiring.py` forbids runtime `cdn.tailwindcss.com` in `web/index.html`).
- **Do** keep `web/tailwind.config.js` and `docs/DESIGN.md` tokens synchronized; never hardcode arbitrary hex colors or `shadow-[...]`/`text-[...]` values when a token exists.
- **Do** standardize all modal close buttons on Material Symbols `close` and unify `#source-modal`, `#muse-dialog`, and `#copilot-dialog` on a single accessible pattern (native `<dialog>` or consistent ARIA + Escape handling).
- **Do** replace emoji prefixes in header buttons (`📈`, `✨`) with Material Symbols Outlined icons (`analytics`, `auto_awesome`) to match the rest of the cockpit.
- **Do** respect `prefers-reduced-motion` on `animate-ping` and `animate-pulse` status dots.
- **Don't** render raw fragment lists on the main canvas; keep raw upload/schema editing inside `#source-modal` so the cockpit scales uniformly from 26 to 10,000+ shards.
- **Don't** diverge `web/intro.html` onto an un-tokenized dark theme with runtime Tailwind CDN; align it with `studio.css` tokens or explicitly mark it as a standalone presentation view.
- **Don't** invent or client-derive KPIs; always display live `mosaic-api` values or explicit `DEMO SNAPSHOT` / `API UNREACHABLE · DEMO` labels.
