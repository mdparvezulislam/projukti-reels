# DESIGN.md — Projukti Reels Broadcast Studio UI

## 1. Visual Direction & Craft Principles
- **Identity:** Broadcast Newsroom / Precision Media Operations Console — flat dark obsidian surfaces, hairline 1px borders, tabular metrics, and high-contrast legibility tailored for Bangla (`bn-BD`) + English (`en-US`) tech reel production.
- **Anti-Slop Rules:**
  - Zero generic purple/blue gradients, glassmorphism blur cards, or icons inside tinted circles.
  - Colour goes on **data & status signals**, not decorative chrome.
  - Surfaces are flat (`1px solid var(--border)` + subtle surface elevation steps), no heavy drop shadows.
  - Numbers use `font-variant-numeric: tabular-nums` and right-alignment in tables.
  - Honest empty/error/loading states (`0` prints as `0`, missing values print as `—`).

## 2. Color Tokens (CSS Variables / Tailwind v4 `@theme`)
- `--bg-canvas`: `#090D16` (Primary studio canvas)
- `--bg-surface`: `#101624` (Primary panels, sidebar, table rows)
- `--bg-elevated`: `#161F33` (Inputs, hover rows, active nav pill)
- `--border-subtle`: `#1E293B` (Hairline 1px borders)
- `--border-strong`: `#334155` (Focused/interactive borders)
- `--text-primary`: `#F8FAFC` (Headlines, primary data — >14:1 contrast)
- `--text-secondary`: `#94A3B8` (Labels, timestamps, secondary metadata — >6.5:1 contrast)
- `--text-muted`: `#64748B` (Table headers, placeholders)
- `--accent-primary`: `#06B6D4` (Cyan telemetry & primary CTA; dark text `#041016` on filled button for >8:1 contrast)
- `--status-ok`: `#10B981` (QC Passed / Published)
- `--status-warn`: `#F59E0B` (Sandbox / Pending / Ranked)
- `--status-danger`: `#EF4444` (QC Failed / Blocked / Error)

## 3. Typography & Scale
- **Display / UI Sans:** `Plus Jakarta Sans` + `Noto Sans Bengali` fallback (`font-sans`)
- **Code / Telemetry / Timestamps:** `JetBrains Mono` (`font-mono`, `tabular-nums`)
- **Scale:**
  - Page Title: `22px` (`1.375rem`), `font-semibold`, `-0.02em` tracking
  - Section Title: `15px` (`0.9375rem`), `font-semibold`
  - Body / Table Cell: `14px` (`0.875rem`), `line-height: 1.5`
  - Meta / Badge / Mono label: `12px` (`0.75rem`)

## 4. Layout, Safe Areas & Responsive Breakpoints
- **App Shell:** Fixed `240px` left navigation rail on desktop (`>=1024px`), collapsible accessible `<dialog>` / drawer navigation on tablet/mobile (`<1024px`).
- **Viewport Matrix:** Verified clean with zero horizontal overflow at `320px`, `375px`, `768px`, `1280px`, `1440px`.
- **Tap Targets:** Minimum `44×44px` on mobile interactive controls.
- **Accessibility:** Semantic landmarks (`<aside>`, `<header>`, `<main>`, `<nav>`), explicit `<label htmlFor>` on every control, high-contrast `:focus-visible` ring (`2px solid #06B6D4`), `@media (prefers-reduced-motion: reduce)` respected.
