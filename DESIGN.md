# DESIGN.md — Projukti Reels Studio (Apple + Facebook Web UI)

## 1. Visual Direction & Craft Principles
- **Identity:** Precision Creator Studio modeled after **Facebook Web App + Apple HIG Light UI** — soft cool-gray workspace canvas (`#F2F4F7`), crisp pure-white cards (`#FFFFFF`), 1px hairline dividers (`#E4E6EB`), subtle surface elevation (`0 1px 2px rgba(0, 0, 0, 0.05)`), tabular telemetry metrics, and clean Action Blue interactive controls (`#0866FF` / `#0071E3`).
- **Optional Dark Mode:** Supports 1-click user Light / Dark toggle via CSS custom properties & `<meta name="color-scheme">`; **Light Mode is the studio default**.
- **Anti-Slop Rules:**
  - Zero generic purple/blue gradients, heavy drop shadows, or decorative chrome.
  - Colour goes on **primary actions, active navigation pills, and semantic status signals**.
  - Media/video players (`<video>`, 9:16 thumbnails) intentionally frame on dark obsidian (`#0F172A`) inside white studio cards.
  - Numbers use `font-variant-numeric: tabular-nums` and right-alignment in tables.
  - Honest empty/error/loading states (`0` prints as `0`, missing values print as `—`).

## 2. Color Tokens (Light Default / Optional Dark)
- `--background`: `#F2F4F7` (Light workspace canvas) / `#090D16` (Dark)
- `--card`: `#FFFFFF` (Pure white elevated card) / `#101624` (Dark)
- `--secondary` / `--muted`: `#F0F2F5` (Subtle controls, pill wells, table headers) / `#161F33` (Dark)
- `--border` / `--border-strong`: `#E4E6EB` / `#CED0D4` (Light hairlines) / `#1E293B` / `#334155` (Dark)
- `--foreground`: `#1D1D1F` (Apple ink — >16:1 contrast on `#FFFFFF`) / `#F8FAFC` (Dark)
- `--muted-foreground`: `#5A6270` (>5.8:1 contrast on `#FFFFFF`) / `#94A3B8` (Dark)
- `--primary`: `#0866FF` (Meta/Apple Action Blue, hover `#0055D4`, foreground `#FFFFFF`)
- `--ring`: `#0071E3` (Apple focus ring)
- `--status-ok-text` / `--status-ok-bg`: `#15803D` on `#DCFCE7` (Light) / `#34D399` on `rgba(16,185,129,0.14)` (Dark)
- `--status-warn-text` / `--status-warn-bg`: `#B45309` on `#FEF3C7` (Light) / `#FBBF24` on `rgba(245,158,11,0.14)` (Dark)
- `--status-danger-text` / `--status-danger-bg`: `#B91C1C` on `#FEE2E2` (Light) / `#FCA5A5` on `rgba(239,68,68,0.14)` (Dark)

## 3. Typography & Scale
- **Display / UI Sans:** `Plus Jakarta Sans` + `Noto Sans Bengali` fallback (`font-sans`)
- **Code / Telemetry / Timestamps:** `JetBrains Mono` (`font-mono`, `tabular-nums`)
- **Scale:**
  - Page Title: `22px` (`1.375rem`), `font-semibold`, `-0.02em` tracking
  - Section Title: `15px` (`0.9375rem`), `font-semibold`
  - Body / Table Cell: `14px` (`0.875rem`), `line-height: 1.5`
  - Meta / Badge / Mono label: `12px` (`0.75rem`)

## 4. Layout, Safe Areas & Responsive Breakpoints
- **App Shell:** Crisp white `240px` left navigation rail on desktop (`>=1024px`) with `#E7F3FF` active pill highlight; collapsible accessible mobile header + drawer on `<1024px`.
- **Viewport Matrix:** Verified clean with zero horizontal overflow at `320px`, `375px`, `768px`, `1280px`, `1440px`.
- **Tap Targets:** Minimum `44×44px` on mobile interactive controls.
- **Accessibility:** Semantic landmarks (`<aside>`, `<header>`, `<main>`, `<nav>`), explicit `<label htmlFor>` on every control, high-contrast `:focus-visible` ring (`2px solid #0071E3`), `@media (prefers-reduced-motion: reduce)` respected.
