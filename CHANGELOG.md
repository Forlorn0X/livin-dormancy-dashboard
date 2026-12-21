# Changelog

All notable changes to this project are documented here. Format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [1.3.0] - 2026-12-22

### Changed

- **Cobalt-and-white architectural blueprint UI & charts (`build.py`, `dashboard/livin_dormancy_dashboard.html`):**
  - Replaced warm editorial colors with a cohesive cobalt-and-white blueprint system (`#2246E6` electric cobalt, `#C8D4FA` periwinkle, `#F4F6FC` ice-blueprint rail, `#FFFFFF` 28px blueprint drafting grid canvas, fine 45-degree diagonal cobalt hatching, crisp technical strokes, uppercase monospace exhibit titles, and white cobalt-bordered telemetry tooltips).
  - **Exhibit 01 (`#exhibit-funnel`):** Redesigned into a 3D isometric blueprint conversion funnel with elliptical frustum tiers, dotted left callout pills, a hatched right-side `12.2M` dormant gap bracket, and an electric cobalt `22.8M` recovery base cylinder.
  - **Exhibit 02 (`#exhibit-layers`):** Redesigned into an annular-wedge blueprint segmented donut (`Gate 55.0%` solid cobalt, `Wall 28.2%` periwinkle, `Void 16.8%` diagonal hatch) with dotted elbow callout boxes and live center readout updates on hover.
  - **Exhibit 03 (`#exhibit-severity`):** Restyled into a cobalt/periwinkle/hatched blueprint severity matrix with pulsing bar tip nodes and a live `pointer-events="none"` vertical dashed score drop-guide overlay.
  - **Exhibit 04 (`#exhibit-cost`):** Redesigned into a vertical stepped blueprint revenue loss waterfall (`CASA Float`, `Fee Income`, `Ops Overhead`, `Total Loss`) with dotted step connectors and smooth vertical Bear/Base/Bull column morphing.
  - **Exhibit 05 (`#exhibit-roadmap`):** Added a synchronized `M0`-`M24` blueprint phased Gantt schedule (`P0 Fix the Gate`, `P1 Build Bridge`, `P2 Deepen Habit`) with stepped phase-gate connectors above the execution table.
  - **Cursor-hover animation system across all five exhibits:** Smooth tier elevation and marching dotted leader dashes on Exhibit 01; radial wedge pop-out and center metric preview synced with layer cards on Exhibit 02; bar slide, tip halo pulse, vertical score drop-line, and sibling dimming on Exhibit 03; vertical waterfall lift, connector flow, and formula-row sync on Exhibit 04; Gantt bar glide and roadmap-row sync on Exhibit 05 (all respecting `prefers-reduced-motion`).
- **Tests & previews (`tests/test_interactive_deck.py`, `scripts/export_pdf_preview.py`, `dashboard/preview/`):**
  - Added `test_hover_animations_and_cross_chart_sync_across_all_five_exhibits` (20 total passing tests: 11 unit/gate + 9 Playwright real-browser checks).
  - Added `deck-layers.png` and `deck-roadmap.png` and refreshed all desktop, mobile, and 4-page blueprint PDF previews.

## [1.2.0] - 2026-12-21

### Changed

- **Full-viewport two-pane editorial layout (`build.py`, `dashboard/livin_dormancy_dashboard.html`):**
  - Replaced the boxed slide-deck layout (top sticky header, masthead, 5-card KPI ribbon, boxed tab bar, and framed chart card) with a `100dvh × 100vw` two-pane editorial split in interactive mode.
  - **Left chart plane (~68%, pure white `#FFFFFF`):** Unboxed chart canvas with a single-line micro-bar (`Livin' by Mandiri · Dormancy Diagnosis`, `Full report`, `Print PDF`), Georgia serif exhibit headline, full-bleed inline SVG chart, minimal circular edge arrows (`#btn-next-stage`, `#btn-prev-stage`), and a bottom hairline exhibit index (`01 Funnel` through `05 Roadmap` with `1 / 5` counter).
  - **Right information & sources rail (~32%, warm stone `#F5F3EE`):** Separated by a single `1px` vertical rule with plain underlined `Information` and `Sources` tabs, hairline key-value data ledger (surfacing all five headline KPI anchors on Exhibit 01), unboxed provenance labels, a crimson left-ruled quote block on pinned items, and quiet `Prev` / `Next` footer links.
  - Tightened Exhibit 04 (`#exhibit-cost`) vertical fit and removed boxed provenance pills inside its formula table on screen so every exhibit fits cleanly within a `1440×900` desktop viewport with zero clipping.
  - Preserved full **Full report** vertical view and exact 4-page 16:10 widescreen `@media print` / PDF parity.
- **Browser tests & previews (`tests/test_interactive_deck.py`, `dashboard/preview/`):**
  - Added desktop `100vh` fit checks (`scrollHeight <= innerHeight + 2`), desktop stage vertical-fit assertions across all five slides (`stageScrollH <= stageClientH + 2`), and verification that headline KPI anchors render inside the right rail on initial load.
  - Refreshed `dashboard-hero.png`, `deck-causes-pinned.png`, `deck-sources.png`, `dashboard-desktop.png`, `dashboard-mobile.png`, and `dashboard/livin_dormancy_dashboard.pdf`.

## [1.1.0] - 2026-12-21

### Added

- **Interactive Deck Mode (`build.py`, `dashboard/livin_dormancy_dashboard.html`):**
  - Single state machine (`DeckState`) and data-derived `EXHIBIT_REGISTRY` generated from `data/assumptions.json`, `data/coding.csv`, and `data/irr_summary.json`.
  - Stage right and left navigation arrows (`#btn-next-stage`, `#btn-prev-stage`), top step controls (`1 / 5`), clickable 5-exhibit tab strip (`01 Funnel` through `05 Roadmap`), keyboard `ArrowRight`/`ArrowLeft`/`Escape` navigation, and mobile horizontal touch swipe.
  - Clickable right-hand **Insight & Detail** and **Sources & Basis** side panel (`#deck-side-panel`) with provenance pills (`Official`, `External`, `Derived`, `Team Est.`), caveats, and click-to-pin detail cards across all five exhibits (funnel bars, donut arcs and layer cards, C1-C12 severity bars with translated user quotes, Rp1.86T cost channels, and Phase 0-2 roadmap blocks).
  - Restrained chart entrance and transition animations (unified stacked funnel bars, exact SVG `<path>` donut sweep, staggered severity bars, smooth Bear/Base/Bull cost bar morphing, and `prefers-reduced-motion` support).
  - One-click **Deck / Full View** toggle preserving the full vertical report layout and exact 4-page 16:10 widescreen PDF print parity.
- **Browser behavioral tests (`tests/test_interactive_deck.py`):**
  - 8 Playwright E2E tests verifying arrow wrap, tab jumping, C1 pinning and reset, Sources panel citations, keyboard navigation, Bear/Base/Bull cost totals, Full View and print parity, zero console errors, and zero overflow at 1440px and 390px.
- **Refreshed previews (`dashboard/preview/`):**
  - Updated `dashboard-hero.png`, `dashboard-mobile.png`, `dashboard-desktop.png`, `pdf-page1..4.png`, plus new `deck-causes-pinned.png` and `deck-sources.png`.

## [1.0.0] - 2026-12-21

### Added

- **Data layer (`data/`):**
  - `data/coding.csv`: 623 Google Play reviews (`id.bmri.livin`, 23 Mar – 5 Aug 2026) with all 309 negative (1–2★) reviews individually read and primary-coded to `C1`–`C12` + Layer 1/2/3 (`55.0%` Gate / `28.2%` Wall / `16.8%` Void), 3★ as `NEUTRAL`, and 4–5★ as `POS`.
  - `data/assumptions.json`: Complete source-labeled register of user-base metrics, AR 2024 audited inputs, first-principles Rp1.86T dormancy loss assumptions, Bear/Base/Bull scenarios (Model v4), 12 cause-code severity scores, Phase 0/1/2 recommendations, and OJK-BPS SNLIK 2025 context.
  - `data/irr_audit_50.csv` & `data/irr_summary.json`: Blinded 50-review stratified dual-pass inter-rater audit reporting **94.0%** layer agreement (`κ = 0.899`) and **88.0%** 12-code agreement (`κ = 0.842`), plus `data/irr_human_review_sheet.csv` for 2-person human sign-off.
  - `data/summary_metrics.json`: Deterministic auditable JSON snapshot emitted by `build.py`.
- **Build & verification pipeline:**
  - `build.py`: Pandas validation gates (623 rows, scores 1–5, single valid cause code per negative review, cause→layer consistency, 100% layer sum, exact Rp1.86T & 3.4% profit reconciliation) + self-contained zero-CDN HTML/SVG renderer.
  - `tests/test_build.py`: 10-test TDD suite verifying real-data pass and loud failures on broken rows, invalid scores, missing/multi-label codes, layer mismatches, and cost-model drift.
  - `scripts/export_coding.py`, `scripts/compute_irr.py`, `scripts/export_pdf_preview.py`.
- **Institutional dashboard & exports (`dashboard/`):**
  - `dashboard/livin_dormancy_dashboard.html`: One-page, zero-CDN, responsive (desktop + mobile) and print-ready institutional dashboard with all 6 required visuals, interactive tooltips, Bear/Base/Bull sensitivity toggle, and explicit provenance badges on every figure.
  - `dashboard/livin_dormancy_dashboard.pdf`: 4-page 16:10 widescreen executive PDF export matching the HTML exhibits.
  - `dashboard/preview/`: Retina PNG previews (`dashboard-hero.png`, `dashboard-desktop.png`, `dashboard-mobile.png`, `pdf-page1.png`–`pdf-page4.png`).
- **GitHub Pages & documentation scaffolding (local only — NOT pushed):**
  - `index.html`, `.nojekyll`, `requirements.txt`, `.gitignore`, `.github/workflows/ci.yml` (Pages deploy gated behind `vars.ENABLE_PAGES_DEPLOY == 'true'`).
  - `README.md`, `docs/CODING_RUBRIC.md`, `docs/SOURCES.md`, `BUILD_LOG.md`.
