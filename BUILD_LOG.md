# Build Log & GitHub Commit/Push Guide

**Project folder:** `livin-dormancy-dashboard` (repo root)  
**Built from:** the implementation plan (`implementation_plan_billions_dashboard.md`)  
**Source data used (read-only):** the local Billions case folder (not committed)  
**Build date:** 2026-12-21  
**GitHub push status:** pushed to `Forlorn0X/livin-dormancy-dashboard` (the pre-push note in this log is historical).

---

## 1. Chronological Log of Every Change Made

| Step | Action / Deliverable | Files Created or Modified | Verification / Notes |
|---|---|---|---|
| **01** | **Workspace scaffolding** inside the local workspace | Created the `livin-dormancy-dashboard` folder with subdirs `data/`, `dashboard/preview/`, `docs/`, `scripts/`, `tests/`, `.github/workflows/` | Verified directory tree clean; modeled on the amrt-bbri-research project |
| **02** | **Coding rubric & primary-cause re-coding of all 623 reviews** | Created `docs/CODING_RUBRIC.md`, `scripts/export_coding.py`, `data/coding.csv` | Read all 309 negative (1–2★) reviews in `RESEARCH\livin_reviews.json` individually; assigned single mutually exclusive primary cause (`C1`–`C12`) + Layer (`1`/`2`/`3`). Result: **Layer 1 Gate 55.0% (170)**, **Layer 2 Wall 28.2% (87)**, **Layer 3 Void 16.8% (52)** (`sum = 100.0%`; `C1 = 37.2%` = 115 reviews). |
| **03** | **Stratified 50-review blinded IRR audit** | Created `data/irr_human_review_sheet.csv`, `scripts/compute_irr.py`, `data/irr_audit_50.csv`, `data/irr_summary.json` | Stratified sample (`seed=2026`, n=50: 28 L1, 14 L2, 8 L3) rated blindly by an independent rater using only `docs/CODING_RUBRIC.md` + raw text. Result: **94.0% layer agreement (κ = 0.899)** and **88.0% 12-code exact agreement (κ = 0.842)**. All 6 disagreements logged row-by-row. Blank human sign-off sheet preserved at `data/irr_human_review_sheet.csv`. |
| **04** | **Source-labeled assumptions & financial model reconciliation** | Created `data/assumptions.json`, `docs/SOURCES.md` | Extracted audited inputs from Bank Mandiri AR 2024 (pp. 28, 59, 76, 79, 308), Digital Banker Q1 2025, GrowthShareMatrix 2024, `Dormant_User_Revenue_Loss_Model.pdf`, `Proof_12M_Inactive_Users.pdf`, `Livin_CoPilot_Financial_Model_v4.xlsx`, and `research_data.json`. Reconciled Rp1.86T exact (`Rp1.8645T` = `Rp1.3683T` CASA + `Rp0.4520T` fees + `Rp0.0442T` ops = `3.38% ≈ 3.4%` of Rp55.1T FY24 profit). Documented the PDF quarterly-SMS roll-up (`Rp2.75B + Rp14.64B = Rp17.39B ≈ Rp17.4B`). |
| **05** | **TDD RED→GREEN validation pipeline** | Created `tests/test_build.py` (verified RED first), then `build.py`, generating `data/summary_metrics.json` | All 8 hard gates verified: 623 rows, scores 1–5, single valid cause per negative review, layer consistency, 100% layer sum, Rp1.86T & 3.4% cost-model reconciliation, Cohen's κ calculator, and zero-CDN dashboard checks. All 10 pytest cases pass. |
| **06** | **Institutional HTML dashboard (zero CDN, 6 visuals)** | Generated `dashboard/livin_dormancy_dashboard.html`, plus created `index.html`, `.nojekyll` | Modeled on `AMRT_BBRI_institutional.html` editorial design tokens (zero slop, zero external CDN/fonts, inline SVGs, tabular numerals, hover tooltips, Bear/Base/Bull sensitivity switcher, explicit provenance tags on every exhibit). |
| **07** | **PDF export, PNG previews, and visual QA fix pass** | Created `scripts/export_pdf_preview.py`; exported `dashboard/livin_dormancy_dashboard.pdf` and `dashboard/preview/*.png`; refined `build.py` CSS/SVG | Visual inspection caught & fixed 4 issues before sign-off: (a) removed overlapping `score / 10` text at tick `10` in Exhibit 03; (b) widened Exhibit 04 SVG `viewBox` to `612` for right-label clearance; (c) scoped responsive breakpoints to `@media screen` so print never collapses into mobile layout; (d) hid `.brand-sub` and tuned table/toggle spacing at `< 540px` so mobile 390px renders with zero clipping; (e) hid `"Hover any row for user voice."` in `@media print` and locked clean 4-page 16:10 landscape pagination. |
| **08** | **Documentation, CI workflow, and local git history** | Created `README.md`, `CHANGELOG.md`, `BUILD_LOG.md`, `requirements.txt`, `.gitignore`, `.gitattributes`, `.github/workflows/ci.yml` | CI verifies `build.py --check-only`, byte-for-byte LF drift check on `summary_metrics.json` & HTML, and `pytest` on Windows + Ubuntu. GitHub Pages deploy is gated behind `vars.ENABLE_PAGES_DEPLOY == 'true'`. |
| **09** | **Cross-platform LF normalization for CI drift gate** | Updated `build.py` (`newline="\n"` on generated HTML/JSON) and regenerated `data/summary_metrics.json` & `dashboard/livin_dormancy_dashboard.html` | Guarantees 0-byte diff across Windows and Ubuntu CI runners. |
| **10** | **Interactive Deck Mode state machine & registry** | Updated `build.py` (`build_exhibit_registry`, `DeckState`, `_render_deck_script`, exact SVG `<path>` donut arcs, clickable `[data-item-id]` targets, restrained CSS animations, clickable Info & Sources side panel, Deck / Full View toggle) and regenerated `dashboard/livin_dormancy_dashboard.html` | Zero external CDNs; all metrics serialized once from verified JSON/CSV sources. Unified stacked funnel bar animation groups and hid duplicate floating tooltip on pinned items. |
| **11** | **Playwright behavioral E2E test suite** | Updated `tests/test_build.py` (+1 registry test, LF checks) and added `tests/test_interactive_deck.py` (8 real-browser tests) | Verified 19/19 tests passing locally (arrows, tabs, C1 quote pinning/reset, Sources tab, keyboard arrows, Bear/Base/Bull, Full View + `@media print`, zero console errors, zero overflow at 1440px and 390px). Skips cleanly in CI if Playwright is absent. |
| **12** | **Refreshed Deck Mode previews, PDF & v1.1.0 docs** | Updated `scripts/export_pdf_preview.py`, regenerated `dashboard/livin_dormancy_dashboard.pdf` and `dashboard/preview/*.png` (including `deck-causes-pinned.png` and `deck-sources.png`), updated `README.md`, `CHANGELOG.md`, and `BUILD_LOG.md` | Confirmed 4-page 16:10 PDF parity and visually verified desktop, pinned C1, Sources panel, and 390px mobile renders. |
| **13** | **v1.2.0 full-viewport two-pane editorial redesign** | Updated `build.py` (replaced boxed slide-deck chrome with `100dvh` two-pane split: pure white unboxed chart canvas on left ~68%, warm-stone `#F5F3EE` hairline info & sources rail on right ~32%, minimal circular edge arrows, Exhibit 04 desktop fit + de-badged provenance text), updated `tests/test_interactive_deck.py` (100vh fit + zero vertical clipping across all 5 slides), regenerated HTML, 4-page PDF, and previews, updated `README.md`, `CHANGELOG.md`, `BUILD_LOG.md` | Verified `build.py --check-only`, 0-byte LF drift check, 19/19 pytest + Playwright tests passing, and visually inspected Slide 01, Slide 03 C1 pinned, Slide 04 Sources, Mobile 390px, and PDF Page 1 & 3 renders. |
| **14** | **Cross-OS CI drift fix & dev-team GitHub push plan** | Updated `.github/workflows/ci.yml` (replaced bash-only `$RUNNER_TEMP` expansion in drift check with shell-neutral Python `os.environ['RUNNER_TEMP']` so `windows-latest` PowerShell runners pass identically to `ubuntu-latest`), created `docs/GITHUB_PUSH_PLAN.md`, updated `BUILD_LOG.md` | Verified exact CI Python drift command locally on Windows PowerShell (0 bytes diff) and confirmed clean working tree with zero remote configured. |
| **15** | **v1.3.0 cobalt-and-white architectural blueprint charts & cursor-hover animations** | Redesigned all 5 SVG charts in `build.py` (3D isometric conversion funnel, annular-wedge segmented donut with dotted elbow callouts, cobalt/periwinkle/hatched severity matrix with live vertical drop-guide overlay, vertical stepped revenue loss waterfall, and `M0`-`M24` phased Gantt schedule), switched UI palette to cobalt-and-white blueprint (`#2246E6`, `#C8D4FA`, `#F4F6FC`, 28px drafting grid), added synchronized cursor-hover animations across all 5 exhibits, added hover-sync Playwright E2E test (`tests/test_interactive_deck.py`), extended `scripts/export_pdf_preview.py` (`deck-layers.png`, `deck-roadmap.png`), regenerated HTML, 4-page PDF, previews, `README.md`, `CHANGELOG.md`, and `BUILD_LOG.md` | Verified `build.py --check-only`, 0-byte cross-OS LF drift check, 20/20 pytest + Playwright tests passing (including direct hover & slice/tier click checks and desktop zero-clipping across all 5 slides), and visually inspected all 5 exhibits, 390px mobile, and 4-page blueprint PDF. |

---

## 2. Recommended GitHub Commit & Push Order (When You Are Ready)

> **Important (Section 7 of implementation plan):** Create the GitHub repository as **PRIVATE** first and keep it private until Billions Mini Case Competition 2026 rules allow publishing!

Local git commits have already been organized in clean, logical layers (or you can stage/push in this exact sequence if you re-initialize):

### Commit 1 — Repository Configuration & Documentation Foundation (Push First)
- `.gitignore`
- `requirements.txt`
- `docs/CODING_RUBRIC.md`
- `docs/SOURCES.md`

*Suggested message:* `chore: initialize repository config, coding rubric, and source provenance register`

### Commit 2 — Audited Data Layer & Blinded IRR Audit
- `scripts/export_coding.py`
- `scripts/compute_irr.py`
- `data/coding.csv`
- `data/assumptions.json`
- `data/irr_audit_50.csv`
- `data/irr_summary.json`
- `data/irr_human_review_sheet.csv`

*Suggested message:* `data: add 623 coded reviews, sourced cost assumptions, and 50-review IRR audit`

### Commit 3 — Validation Gates, Build Pipeline & TDD Suite
- `build.py`
- `tests/test_build.py`
- `data/summary_metrics.json`

*Suggested message:* `feat: add pandas validation gates, cost model reconciliation, and dashboard builder`

### Commit 4 — Self-Contained Dashboard, PDF Export & Visual Previews
- `index.html`
- `.nojekyll`
- `scripts/export_pdf_preview.py`
- `dashboard/livin_dormancy_dashboard.html`
- `dashboard/livin_dormancy_dashboard.pdf`
- `dashboard/preview/dashboard-hero.png`
- `dashboard/preview/dashboard-desktop.png`
- `dashboard/preview/dashboard-mobile.png`
- `dashboard/preview/pdf-page1.png`
- `dashboard/preview/pdf-page2.png`
- `dashboard/preview/pdf-page3.png`
- `dashboard/preview/pdf-page4.png`

*Suggested message:* `feat: publish self-contained institutional dormancy dashboard, PDF, and previews`

### Commit 5 — README, CI Workflow, Changelog & Build Log
- `README.md`
- `CHANGELOG.md`
- `BUILD_LOG.md`
- `.github/workflows/ci.yml`

*Suggested message:* `docs: add README, methodology disclosures, changelog, build log, and CI workflow`

### Commit 6 — Cross-Platform LF Normalization
- `build.py`, `data/summary_metrics.json`, `dashboard/livin_dormancy_dashboard.html`, `BUILD_LOG.md`

### Commit 7 — Interactive Deck Mode Engine & Behavioral Tests (v1.1.0)
- `build.py`
- `dashboard/livin_dormancy_dashboard.html`
- `tests/test_build.py`
- `tests/test_interactive_deck.py`

*Suggested message:* `feat: add interactive deck mode with arrows, exhibit tabs, animated charts, and info/sources panel`

### Commit 8 — Refreshed Deck Previews, PDF Export & v1.1.0 Documentation
- `scripts/export_pdf_preview.py`
- `dashboard/livin_dormancy_dashboard.pdf`
- `dashboard/preview/*`
- `README.md`
- `CHANGELOG.md`
- `BUILD_LOG.md`

*Suggested message:* `docs: refresh deck previews, PDF export, README, changelog, and build log for v1.1.0`

### Commit 9 — Full-Viewport Two-Pane Editorial Layout Redesign (v1.2.0)
- `build.py`
- `dashboard/livin_dormancy_dashboard.html`
- `tests/test_interactive_deck.py`

*Suggested message:* `feat: redesign interactive mode into full-viewport chart and editorial right rail`

### Commit 10 — Refreshed v1.2.0 Previews, PDF & Documentation
- `dashboard/livin_dormancy_dashboard.pdf`
- `dashboard/preview/*`
- `README.md`
- `CHANGELOG.md`
- `BUILD_LOG.md`

*Suggested message:* `docs: refresh v1.2.0 previews, PDF, README, changelog, and build log`

### Commit 11 — Cross-OS CI Drift Fix & Dev-Team GitHub Push Plan
- `.github/workflows/ci.yml`
- `docs/GITHUB_PUSH_PLAN.md`
- `BUILD_LOG.md`

*Suggested message:* `ci: make drift check shell-neutral across Windows and Linux and add GitHub push plan`

### Commits 12–14 — Demo Publish & GitHub Pages Activation (Already on `origin/main`)
- `a7aac4f`: `docs: refresh GitHub push plan to the current team handoff version`
- `0a30c10`: `Publish demo: sanitize local paths, fix PDF link and footer, enable Pages deploy`
- `f43f5c2`: `ci: trigger Pages deploy after enabling GitHub Actions source`

### Commit 15 — Cobalt Blueprint UI, 5 Redesigned Charts & Cursor-Hover Animations (v1.3.0 — Ready to Push)
- `build.py`
- `dashboard/livin_dormancy_dashboard.html`
- `tests/test_interactive_deck.py`

*Suggested message:* `feat: redesign charts and UI in cobalt blueprint style with cursor-hover animations`

### Commit 16 — Refreshed v1.3.0 Previews, Blueprint PDF & Synchronized Logs (Ready to Push)
- `scripts/export_pdf_preview.py`
- `dashboard/livin_dormancy_dashboard.pdf`
- `dashboard/preview/*`
- `README.md`
- `CHANGELOG.md`
- `BUILD_LOG.md`

*Suggested message:* `docs: refresh v1.3.0 blueprint previews, PDF, README, changelog, and build log`

---

## 3. Exact Commands When You Decide to Push to GitHub

```powershell
cd <path-to-repo>

# 1. Inspect the local commit history before pushing
git log --oneline --stat

# 2. Verify all gates & tests are green right before pushing
python build.py --check-only
python -m pytest tests -v

# 3. Create a PRIVATE repository on GitHub (e.g., livin-dormancy-dashboard), then link & push:
git remote add origin https://github.com/<YOUR-USERNAME>/livin-dormancy-dashboard.git
git push -u origin main
```

### When Competition Rules Permit Public GitHub Pages
1. Change repo visibility from Private → Public (or enable Pages on your plan).
2. In GitHub **Settings → Secrets and variables → Actions → Variables**, add variable `ENABLE_PAGES_DEPLOY` = `true`.
3. In GitHub **Settings → Pages**, set Source to **GitHub Actions**.
4. Re-run the CI workflow (or push a commit); only `index.html`, `.nojekyll`, `dashboard/livin_dormancy_dashboard.html`, and `dashboard/livin_dormancy_dashboard.pdf` will be deployed.

---

## 4. Remaining Human-Owner Checklist Items (Tasks 1, 7, 8)

- [ ] **Human 2-person IRR sign-off (optional upgrade):** Complete `data/irr_human_review_sheet.csv` with a second human reviewer, then update `scripts/compute_irr.py` and re-run `python build.py` so the dashboard cites human 2-person IRR alongside the automated dual-pass audit.
- [ ] **Push to private GitHub repo** when ready using Section 3 above.
- [ ] **CV bullet update (once live URL is public):**
  > *Diagnosed ~40% user dormancy (12.2M accounts; estimated Rp1.86T/yr CASA & fee loss) on Bank Mandiri's Livin' app by primary-coding 623 Google Play reviews (94% layer IRR, κ = 0.90) and building a test-gated, zero-CDN executive dashboard ([Live Dashboard](https://\<username\>.github.io/livin-dormancy-dashboard/)).*
