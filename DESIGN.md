---
name: QVM Workbench
description: Zero-build scientific quantum pre-flight simulator, drift-aware transpiler, and cloud QPU cost gatekeeper
colors:
  cryostat-blue: "#1d63ed"
  cryostat-blue-hover: "#1652c9"
  cryostat-blue-text: "#60a5fa"
  cryostat-cyan: "#22d3ee"
  obsidian-canvas: "#090b0f"
  instrument-surface: "#11151d"
  rack-elevated: "#171d28"
  terminal-well: "#0c1017"
  hover-slate: "#1f2736"
  hairline-subtle: "#2b3547"
  control-edge: "#5c6c84"
  ink-primary: "#f1f5f9"
  ink-secondary: "#cbd5e1"
  ink-muted: "#94a3b8"
  swiss-canvas: "#f5f6f8"
  swiss-surface: "#ffffff"
  swiss-ink: "#0f172a"
  telemetry-pass: "#34d399"
  telemetry-warn: "#fbbf24"
  telemetry-fault: "#f87171"
typography:
  display:
    fontFamily: "\"IBM Plex Sans\", \"Satoshi\", -apple-system, BlinkMacSystemFont, \"Segoe UI\", sans-serif"
    fontSize: "24px"
    fontWeight: 700
    lineHeight: 1.25
    letterSpacing: "-0.015em"
  subhead:
    fontFamily: "\"IBM Plex Sans\", \"Satoshi\", -apple-system, BlinkMacSystemFont, \"Segoe UI\", sans-serif"
    fontSize: "18px"
    fontWeight: 700
    lineHeight: 1.3
    letterSpacing: "-0.015em"
  headline:
    fontFamily: "\"IBM Plex Sans\", \"Satoshi\", -apple-system, BlinkMacSystemFont, \"Segoe UI\", sans-serif"
    fontSize: "16px"
    fontWeight: 700
    lineHeight: 1.35
    letterSpacing: "-0.015em"
  title:
    fontFamily: "\"IBM Plex Sans\", \"Satoshi\", -apple-system, BlinkMacSystemFont, \"Segoe UI\", sans-serif"
    fontSize: "13px"
    fontWeight: 600
    lineHeight: 1.4
    letterSpacing: "-0.01em"
  body:
    fontFamily: "\"IBM Plex Sans\", \"Satoshi\", -apple-system, BlinkMacSystemFont, \"Segoe UI\", sans-serif"
    fontSize: "14px"
    fontWeight: 400
    lineHeight: 1.55
    letterSpacing: "0.005em"
  prose:
    fontFamily: "\"IBM Plex Sans\", \"Satoshi\", -apple-system, BlinkMacSystemFont, \"Segoe UI\", sans-serif"
    fontSize: "15px"
    fontWeight: 400
    lineHeight: 1.68
    letterSpacing: "0.005em"
  label:
    fontFamily: "\"IBM Plex Sans\", \"Satoshi\", -apple-system, BlinkMacSystemFont, \"Segoe UI\", sans-serif"
    fontSize: "12px"
    fontWeight: 600
    lineHeight: 1.35
  data:
    fontFamily: "\"IBM Plex Mono\", \"JetBrains Mono\", ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace"
    fontSize: "13px"
    fontWeight: 600
    lineHeight: 1.45
    fontFeature: "\"tnum\""
  math:
    fontFamily: "Georgia, \"Times New Roman\", serif"
    fontSize: "15px"
    fontWeight: 400
    lineHeight: 1.45
rounded:
  xs: "4px"
  sm: "6px"
  md: "10px"
  pill: "999px"
spacing:
  xs: "4px"
  sm: "8px"
  md: "12px"
  lg: "16px"
  xl: "20px"
components:
  button-primary:
    backgroundColor: "{colors.cryostat-blue}"
    textColor: "#ffffff"
    typography: "{typography.title}"
    rounded: "{rounded.sm}"
    padding: "8px 14px"
  button-primary-hover:
    backgroundColor: "{colors.cryostat-blue-hover}"
    textColor: "#ffffff"
  button-secondary:
    backgroundColor: "{colors.rack-elevated}"
    textColor: "{colors.ink-primary}"
    typography: "{typography.title}"
    rounded: "{rounded.sm}"
    padding: "8px 14px"
  button-secondary-hover:
    backgroundColor: "{colors.hover-slate}"
    textColor: "{colors.ink-primary}"
  panel-card:
    backgroundColor: "{colors.instrument-surface}"
    textColor: "{colors.ink-primary}"
    rounded: "{rounded.md}"
    padding: "14px"
  input-field:
    backgroundColor: "{colors.terminal-well}"
    textColor: "{colors.ink-primary}"
    typography: "{typography.data}"
    rounded: "{rounded.sm}"
    padding: "7px 10px"
  status-badge:
    backgroundColor: "{colors.rack-elevated}"
    textColor: "{colors.ink-secondary}"
    typography: "{typography.label}"
    rounded: "{rounded.pill}"
    padding: "2px 8px"
---

# Design System: QVM Workbench

## Overview

**Creative North Star: "The Cryostat Instrument Rack"**

QVM Workbench behaves like a calibrated laboratory instrument rack rather than a marketing site or generic SaaS dashboard. Every pixel earns its place by surfacing physical truth: quantum state distributions, logical-versus-physical SWAP diffs, hardware coupling faults, calibration drift tails, and exact vendor cost formulas. The dark primary surface quiets ambient glare during long circuit-debugging sessions, while the paired Swiss Lab Light theme flips cleanly to high-contrast daylight paper for classroom demos and printed thesis figures.

Density is purposeful and structured. Related controls cluster tightly inside hairline-bounded bays, distinct analytical modules separate cleanly along a rigid 2-region grid, and progressive disclosure keeps advanced calibration-drift sliders collapsed until needed. Nothing animates for show; motion appears only to signal live state transitions, focus, or active computation.

**Key Characteristics:**
- Calm obsidian instrument bays paired with an equally rigorous Swiss Lab Light sheet (both exceeding WCAG 2.2 AA).
- Flat-by-default hairline architecture using crisp 1px borders and tonal surface stepping instead of decorative drop shadows.
- Deliberate Operate/Read typography pairing IBM Plex Sans for interface clarity with tabular IBM Plex Mono for probabilities, QASM source, and QPU costs.
- Strictly zero-CDN, zero-build CSS custom properties so the entire workbench runs identically offline and online.

## Colors

The palette is restrained and telemetry-driven: cool dark neutral surfaces recede so one calibrated blue accent directs action and three strict semantic signal colors report pass, caution, and fault states.

### Primary
- **Cryostat Blue** (`cryostat-blue`): Reserved for primary actions (`Run Simulation`, `Apply Recommended Config`), analytical probability bars, and active selection highlights.
- **Cryostat Blue Hover** (`cryostat-blue-hover`): Pressed and hover state for primary buttons.
- **Cryostat Blue Text** (`cryostat-blue-text`): High-contrast link, outline-button, and mapped logical-qubit label tint on dark surfaces.

### Secondary
- **Telemetry Cyan** (`cryostat-cyan`): Distinguishes sampled measurement shot counts, parameterized rotation gates, and measurement icons from analytical statevector data.

### Neutral
- **Obsidian Canvas** (`obsidian-canvas`): Base viewport background behind all instrument bays.
- **Instrument Surface** (`instrument-surface`): Primary panel and KPI card fill.
- **Rack Elevated** (`rack-elevated`): Panel header bars, segmented active tabs, secondary buttons, and status pills.
- **Terminal Well** (`terminal-well`): Recessed QASM editor, form inputs, code blocks, and metric wells.
- **Hairline Subtle** (`hairline-subtle`): 1px structural dividers and panel frames.
- **Control Edge** (`control-edge`): Higher-contrast 1px interactive input and button borders (≥ 3.6:1 contrast on dark, ≥ 4.4:1 on light).
- **Ink Primary / Secondary / Muted** (`ink-primary`, `ink-secondary`, `ink-muted`): Three-step text hierarchy maintaining ≥ 6.5:1 contrast even on muted labels.
- **Swiss Lab Light Pair** (`swiss-canvas`, `swiss-surface`, `swiss-ink`): Full daylight light-theme equivalents toggled via `html[data-theme="light"]`.
- **Telemetry Signals** (`telemetry-pass`, `telemetry-warn`, `telemetry-fault`): Strictly reserved for verified/ideal/GO states, noisy/SWAP/caution warnings, and parse/fault/BLOCK errors.

### Named Rules
**The Signal-Only Color Rule.** Semantic green, amber, and red appear exclusively on real physical or execution status (GO/CAUTION/BLOCK, SWAP insertions, TLS faults, ideal vs. noisy badges)—never as decorative card accents.

**The Dual-Theme Parity Rule.** Every color token ships both Dark Instrument and Swiss Lab Light values meeting WCAG 2.2 AA (`≥ 4.5:1` text, `≥ 3.0:1` controls) with matching `color-scheme`, selection, and caret styling.

## Typography

**Display & UI Font:** IBM Plex Sans (with Satoshi and platform sans fallback, strictly zero external CDN)
**Body & Prose Font:** IBM Plex Sans
**Data & Code Font:** IBM Plex Mono (with JetBrains Mono and system `ui-monospace` fallback, tabular numerals enabled)

**Character:** Clinical, engineered legibility. IBM Plex Sans gives headings, controls, and long-form tutorials crisp humanist geometry without generic default blandness, while IBM Plex Mono aligns every probability, expectation value, bitstring, and dollar amount on vertical decimal columns.

### Hierarchy
- **Display** (700, 24px, 1.25 line-height, -0.015em tracking): Top-level documentation titles inside the Read pane.
- **Headline** (700, 16px, 1.35 line-height, -0.015em tracking): Brand mark title and Pre-Flight Go/Caution/Block verdict headlines.
- **Title** (600, 13px, 1.4 line-height, -0.01em tracking): Sentence-case panel headers and primary interactive buttons.
- **Body** (400, 14px, 1.55 line-height on dark / 1.5 on light): General workspace copy, hints, and helper text.
- **Prose** (400, 15px, 1.68 line-height, 70ch max measure): Tutorial paragraphs, lists, and blockquotes in Docs mode.
- **Label** (600, 12px, 1.35 line-height): Form labels, table column headers, KPI subtitles, badges, and metadata (strict 12px legibility floor).
- **Data** (600–700, 13px–20px mono, `tabular-nums`): KPI figures (`20px`), QASM code editor (`12.5px`, `1.55` line-height), table metrics, and cost figures.

### Named Rules
**The 12px Floor Rule.** No functional label, table header, KPI subtitle, or interactive control drops below `12px`, preventing high-DPI legibility collapse.

**The Sentence-Case Instrument Rule.** Panel headings and table column headers use crisp sentence case and weight contrast rather than long all-caps passages or decorative eyebrows above headings.

## Layout

The workbench uses a sticky single-row header (`54px` min-height), a `1640px` max-width centered main canvas, and a collapsible execution console pinned to the bottom edge.

- **Studio & Pre-Flight (`1440px` wide):** Two-region asymmetric grid—left column (`minmax(360px, 41%)`) houses the QASM editor, primary action bar, and execution controls (with advanced Drift/ZNE controls collapsed by default); right column (`minmax(0, 1fr)`) stacks the 4-card KPI strip, SVG visualizers, and comparison tables.
- **Docs & History:** Two-column reader—sticky navigation rail (`250px–300px`) beside a `70ch`-constrained prose reader.
- **Responsive Breakpoints:** At `≤ 1180px` (SRS minimum `1024px`), KPI strip shifts to 2×2 and Pre-Flight split panels stack to 1 column; at `≤ 920px` (tablet `768px`), the workbench and docs grids collapse cleanly to a single column; at `≤ 560px` (mobile), control grids and KPI cards stack 1-up with scrollable mode tabs.
- **Spacing Rhythm:** Built on a 4px base grid (`4px`, `8px`, `12px`, `14px`, `16px`, `20px`) with tighter internal grouping (`8px–12px`) and wider inter-panel separation (`14px–16px`).

## Elevation & Depth

QVM uses **tonal layering and hairline borders** rather than drop shadows. Surfaces step progressively from Obsidian Canvas (`#090b0f`) to Terminal Well (`#0c1017`), Instrument Surface (`#11151d`), and Rack Elevated (`#171d28`), giving immediate spatial hierarchy without visual noise.

### Shadow Vocabulary
- **Modal Elevation** (`box-shadow: 0 18px 40px rgba(0, 0, 0, 0.55)` on dark / `0 18px 40px rgba(15, 23, 42, 0.18)` on light): Reserved exclusively for the native `<dialog>` Export modal over a dimmed scrim (`rgba(5, 8, 14, 0.72)`), with `border: 0` so soft elevation never clashes with a hairline outline.

### Named Rules
**The Flat-By-Default Rule.** Standard panels, KPI cards, and banners carry zero drop shadow (`box-shadow: none`) and zero thick colored side-tab borders; depth comes strictly from tonal surface contrast and 1px hairline borders.

## Shapes

Form language is crisp, restrained, and functional:
- **Control Radius (`6px`):** Buttons, inputs, selects, segmented groups, alerts, and code blocks.
- **Container Radius (`10px`):** Instrument panels, KPI cards, and modal dialogs.
- **Status Pill Radius (`999px`):** Badges, version tags, health indicators, and session QPU equivalent pill.
- **Borders:** Uniform `1px solid` strokes everywhere; focus outlines use a crisp `2px solid` ring offset by `2px` (`:focus-visible`).

## Components

Components feel precise, quiet, and immediately responsive—familiar engineering affordances with complete default, hover, focus, active, disabled, loading, and error states.

### Buttons
- **Shape:** Subtle technical corner (`6px` radius), `8px 14px` padding (`4px 10px` for compact `.btn-sm`).
- **Primary:** Solid Cryostat Blue (`#1d63ed`) with white `13px` semibold text; darkens cleanly to `#1652c9` on hover; `0.55` opacity with `not-allowed` cursor when disabled.
- **Accent Outline:** Tinted blue surface (`rgba(29, 99, 237, 0.16)`) with `1px` Cryostat Blue edge; fills solid on hover.
- **Secondary & Ghost:** Rack Elevated fill or transparent surface with `1px` edge, transitioning smoothly (`150ms ease`) to Hover Slate.

### Chips & Status Badges
- **Style:** Full pill (`999px`), `2px 8px` padding, `12px` IBM Plex Mono semibold text with semantic tinted backgrounds (`--good-bg`, `--warn-bg`, `--bad-bg`, `--accent-soft`).
- **Usage:** Ideal/Noisy run state, GO/CAUTION/BLOCK verdicts, DM-vs-ESP verification provenance, and `FAULT` chip markers.

### Cards / Instrument Panels
- **Corner Style:** `10px` radius.
- **Background:** Instrument Surface (`#11151d`) topped by a `1px`-separated Rack Elevated header bar (`#171d28`) holding sentence-case title and inline controls.
- **Shadow Strategy:** Flat at rest (see Elevation & Depth).
- **Stale State:** Dimmed opacity (`0.52`) and desaturated (`0.45`) with an explicit top warning alert whenever an edited circuit fails validation.

### Inputs & Code Editor
- **Style:** Terminal Well fill (`#0c1017`), `1px solid` Control Edge (`#5c6c84`), `6px` radius, `12.5px` IBM Plex Mono with themed accent caret (`caret-color`).
- **Focus:** `2px` inset or offset Cryostat Blue focus ring (`:focus-visible`).
- **Error State:** Red gutter line highlight (`.gutter-line.is-error`) synchronized with exact parser `{line, col}` diagnostics and auto-scroll.

### Navigation
- **Mode Switcher:** Segmented container inside the sticky header switching `Studio`, `Pre-Flight & QPU Cost`, and `Docs & History` via `aria-pressed` state with `1px` control border on the active tab.
- **Sub-toggles:** Compact segmented controls for `Logical | Physical`, `Analytical Probs | Sampled Counts`, and `Physical (Routed) | Logical (Input)` with explicit disabled tooltips when views are identical.

### Signature Component: Quantum Telemetry SVG Stages
- **Distribution Bar Chart, Circuit Diff Diagram & Interactive Hardware Coupling Map:** Pure inline SVG bound directly to CSS custom properties so Light/Dark theme flips are instantaneous. Physical circuit wires consistently label `P<n> · q<l>` while dimming idle device wires (`opacity: 0.45`, dashed); interactive topology links allow one-click TLS fault injection scoped strictly to the selected chip.

## Do's and Don'ts

### Do:
- **Do** keep every interactive label, table header, badge, and helper caption at `≥ 12px` (The 12px Floor Rule).
- **Do** use sentence-case headings, tabular monospace numerals (`font-variant-numeric: tabular-nums`), and `70ch` max width for long-form prose.
- **Do** convey status and elevation with 1px hairline borders, tonal surface steps, and restrained semantic pills.
- **Do** verify every change in both Dark Instrument and Swiss Lab Light themes across desktop (`1440px`), SRS minimum (`1024px`), and tablet (`768px`).
- **Do** keep all typography, icons, charts, and math rendering 100% self-contained with zero external CDN requests.

### Don't:
- **Don't** add thick colored `border-left` / `border-right` side-tabs (`> 1px`) on cards, banners, or blockquotes.
- **Don't** mix hairline `1px` borders with wide diffuse drop shadows (`24px+`) on the same container.
- **Don't** place uppercase eyebrow kickers above section headings or use all-caps on long passages.
- **Don't** animate layout properties (`width`, `height`, `stroke-width`, `padding`, `margin`); restrict transitions to `opacity`, `background`, `color`, `border-color`, or `transform`.
- **Don't** rely on generic `Inter` / `Roboto` defaults or display fabricated/stale metrics without explicit provenance badges.
