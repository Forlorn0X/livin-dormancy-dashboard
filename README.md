# Livin' Dormancy Dashboard (Billions Mini Case 2026)

[![Live demo](https://img.shields.io/badge/demo-live-brightgreen)](https://forlorn0x.github.io/livin-dormancy-dashboard/)
[![CI](https://github.com/Forlorn0X/livin-dormancy-dashboard/actions/workflows/ci.yml/badge.svg)](https://github.com/Forlorn0X/livin-dormancy-dashboard/actions/workflows/ci.yml)
[![Python 3.12](https://img.shields.io/badge/python-3.12-blue)](https://www.python.org/)
[![Zero CDN](https://img.shields.io/badge/external%20requests-0-informational)](#how-it-works)

> **Thesis:** Livin' by Mandiri dormancy is an **access problem**, not a feature problem.

An auditable, zero-CDN, print-ready interactive dashboard diagnosing user inactivity on Livin' by Mandiri (`id.bmri.livin`) for the Billions Mini Case Competition 2026. Styled in a cobalt-and-white architectural blueprint aesthetic with diagonal hatching, crisp linework, and cursor-hover animations across every exhibit. The page opens in a full-viewport two-pane split: the left drafting canvas displays one interactive chart at a time (3D isometric funnel, segmented blueprint donut, severity bar matrix, stepped revenue waterfall, and phased Gantt roadmap) with edge arrows and a bottom exhibit index, while the right ice-blue rail holds key figures, clicked item breakdowns, and sources. A one-click `Full report` toggle expands all five exhibits with the full KPI header for vertical scrolling and four-page landscape PDF export. Every number is computed and verified by `build.py` from `data/coding.csv`, `data/assumptions.json`, and `data/irr_summary.json`. Any broken row, invalid score, layer mismatch, or financial reconciliation drift fails the build loudly.

> **Live demo:** [forlorn0x.github.io/livin-dormancy-dashboard](https://forlorn0x.github.io/livin-dormancy-dashboard/). Published as a public demonstration on 2026-12-21.

![Livin' dormancy dashboard cobalt blueprint full-viewport split view showing the 3D isometric Exhibit 01 Funnel on the left, minimal right arrow, and ice-blue information rail on the right](dashboard/preview/dashboard-hero.png)

**Views:** [Interactive HTML dashboard](dashboard/livin_dormancy_dashboard.html) · [4-page executive PDF](dashboard/livin_dormancy_dashboard.pdf) · Previews: [Slide 01 3D Funnel](dashboard/preview/dashboard-hero.png) · [Slide 02 Blueprint Donut](dashboard/preview/deck-layers.png) · [Slide 03 C1 Pinned](dashboard/preview/deck-causes-pinned.png) · [Slide 04 Waterfall & Sources](dashboard/preview/deck-sources.png) · [Slide 05 Gantt Roadmap](dashboard/preview/deck-roadmap.png) · [Full View desktop](dashboard/preview/dashboard-desktop.png) · [Mobile 390px](dashboard/preview/dashboard-mobile.png) · [PDF Page 1](dashboard/preview/pdf-page1.png) · [PDF Page 2](dashboard/preview/pdf-page2.png) · [PDF Page 3](dashboard/preview/pdf-page3.png) · [PDF Page 4](dashboard/preview/pdf-page4.png)

## Exhibits at a Glance

<table>
  <tr>
    <td align="center" width="50%"><img src="dashboard/preview/dashboard-hero.png" width="440" alt="Exhibit 01: 3D isometric activation funnel"><br><b>01 · Activation funnel</b><br>Registered 30.7M vs ~18.5M active: a 12.2M dormant gap</td>
    <td align="center" width="50%"><img src="dashboard/preview/deck-layers.png" width="440" alt="Exhibit 02: blueprint donut of dormancy layers"><br><b>02 · Dormancy layers</b><br>Gate 55.0% / Wall 28.2% / Void 16.8% of negative reviews</td>
  </tr>
  <tr>
    <td align="center"><img src="dashboard/preview/deck-causes-pinned.png" width="440" alt="Exhibit 03: severity matrix with C1 pinned"><br><b>03 · Severity matrix</b><br>12 root causes scored 0-10, with a pinned user quote</td>
    <td align="center"><img src="dashboard/preview/deck-sources.png" width="440" alt="Exhibit 04: revenue loss waterfall with sources panel"><br><b>04 · Revenue loss waterfall</b><br>Rp1.86T/yr: CASA float 73.4%, fees 24.2%, ops 2.4%</td>
  </tr>
  <tr>
    <td align="center"><img src="dashboard/preview/deck-roadmap.png" width="440" alt="Exhibit 05: phased Gantt roadmap"><br><b>05 · Phased roadmap</b><br>Fix the Gate first, then build trust, then deepen habit</td>
    <td align="center"><img src="dashboard/preview/dashboard-mobile.png" width="220" alt="Mobile 390px view"><br><b>Mobile · 390px</b><br>Stacks to one column with no horizontal overflow</td>
  </tr>
</table>

## Screenshots

| Exhibit 01: activation funnel | Exhibit 02: the three dormancy layers |
|---|---|
| ![Cobalt blueprint funnel showing 30.7M registered users, 18.5M active, and a 12.2M dormant gap](dashboard/preview/dashboard-hero.png) | ![Blueprint donut splitting 309 negative reviews into Gate 55.0%, Wall 28.2%, and Void 16.8%](dashboard/preview/deck-layers.png) |
| **Exhibit 03: severity matrix, C1 pinned** | **Exhibit 04: revenue waterfall and sources** |
| ![Severity matrix of twelve root causes with C1 login and OTP pinned at 9.8 out of 10](dashboard/preview/deck-causes-pinned.png) | ![Stepped revenue waterfall showing Bear Rp0.90T, Base Rp1.86T, and Bull Rp3.24T](dashboard/preview/deck-sources.png) |
| **Exhibit 05: phased Gantt roadmap** | **Full report view (all five exhibits)** |
| ![Phased Gantt roadmap with P0, P1, and P2 workstreams](dashboard/preview/deck-roadmap.png) | ![Full report view stacking all five exhibits with the KPI header](dashboard/preview/dashboard-desktop.png) |
| **Mobile layout at 390 px** | **Four-page executive PDF** |
| ![Mobile layout of the dashboard at 390 pixels wide](dashboard/preview/dashboard-mobile.png) | ![Page one of the four-page landscape PDF](dashboard/preview/pdf-page1.png) |

---

## How It Works

The dashboard is a static page with no server, no database and no external requests. `build.py` reads three data files, runs eight hard checks, then writes the metrics and the HTML. The same page becomes the PDF and the GitHub Pages demo.

```mermaid
flowchart LR
  A["Google Play reviews<br/>623 reviews, id.bmri.livin"] --> B["Single-label coding<br/>C1-C12 and Layer 1-3"]
  B --> C["data/coding.csv"]
  A --> D["Blinded 50-review audit<br/>Cohen's kappa"]
  D --> E["data/irr_summary.json"]
  F["data/assumptions.json<br/>audited AR 2024 inputs<br/>and labelled team estimates"] --> G["build.py<br/>8 hard gates"]
  C --> G
  E --> G
  G --> H["data/summary_metrics.json"]
  G --> I["dashboard HTML<br/>inline SVG, zero CDN"]
  I --> J["4-page PDF and preview PNGs"]
  I --> K["GitHub Pages demo"]
```

Every negative review gets exactly one primary cause, which maps to one of three dormancy layers. That split is the core finding:

```mermaid
flowchart TD
  R["309 negative reviews<br/>1-2 stars, 23 Mar to 5 Aug 2026"] --> L1["Layer 1: The Gate<br/>55.0% - 170 reviews<br/>login and OTP deadlocks, crashes, update regressions, network errors"]
  R --> L2["Layer 2: The Wall<br/>28.2% - 87 reviews<br/>failed transfers and QRIS, onboarding, card delivery, support, RPT-02 blocks"]
  R --> L3["Layer 3: The Void<br/>16.8% - 52 reviews<br/>UX clutter, app weight, fees"]
  L1 --> M["Access first:<br/>fix the gates before<br/>funding personalisation"]
  L2 --> M
  L3 --> M
```

Deployment is equally plain: a push runs the gates and the tests on Ubuntu and Windows, then publishes only the entry page, the dashboard and its PDF.

```mermaid
flowchart LR
  P["git push to main"] --> CI["CI matrix<br/>Ubuntu and Windows<br/>gates, drift check, 20 tests"]
  CI --> PG["Pages deploy<br/>index.html, dashboard HTML, PDF"]
  PG --> LIVE["forlorn0x.github.io/livin-dormancy-dashboard"]
```

---

## What the Data Shows (2-Minute Summary)

1. **12.2M dormant gap (~40% implied dormancy).** Livin' has **30.7M** registered users (The Digital Banker, Q1 2025) versus **~18.5M** MAU (GrowthShareMatrix, 2024) — a derived gap of **12.2M** inactive accounts (`39.7%`). Against Bank Mandiri's audited Dec-2024 active user figure (**14.874M**, AR 2024 p. 308), the implied gap widens to **~15.8M** (`51.6%`), confirming `12.2M` is a conservative floor.
2. **55.0% of negative reviews fail at the access gate.** Individual single-label primary-cause coding of all **309** negative (1–2★) Google Play reviews (`n = 623` total, 23 Mar – 5 Aug 2026) shows **55.0%** (`170/309`) fail in **Layer 1: The Gate** (login/OTP deadlocks, reinstall-to-login loops, post-update regressions, crashes, cellular network errors), **28.2%** (`87/309`) hit **Layer 2: The Wall** (failed transfers/QRIS, onboarding/card delivery, powerless support, RPT-02 blocks), and only **16.8%** (`52/309`) fall into **Layer 3: The Void** (UX clutter, app weight, fees).
3. **Estimated Rp1.86T/yr annual loss (3.4% of FY2024 net profit).** Combining audited Bank Mandiri AR 2024 rates (NIM **4.93%**, p. 79; fee income per active user **Rp176,415/yr**, p. 308; FY2024 net profit **Rp55.1T**, p. 28) with transparent team recovery assumptions (`35%` reactivation, `Rp6.5M` CASA delta, `60%` fee ramp) yields:
   - **Lost CASA float (NIM spread):** `Rp1.37T` (`73.4%`)
   - **Lost interchange & fee income:** `Rp0.45T` (`24.2%`)
   - **SMS OTP & call-center overhead:** `Rp0.04T` (`Rp44.2B`, `2.4%`)
   - **Sensitivity range (Model v4):** Bear `25% / Rp4.0M` → **Rp0.90T**; Base `35% / Rp6.5M` → **Rp1.86T**; Bull `50% / Rp8.0M` → **Rp3.24T**.
4. **Sequencing matters.** Spending budget on feature personalization before fixing Phase-0 access gates (`C1` Login/OTP 9.8/10, `C4` Transaction failures 8.2/10, `C7` Update regressions 6.9/10, `C9` Support recovery 6.5/10, `C12` RPT-02 blocks 4.8/10) pours acquisition effort into a leaking bucket.

---

## Methodology & Inter-Rater Reliability

- **Review coding (`data/coding.csv`):** All 623 deduplicated Google Play reviews (`id.bmri.livin`, ID locale) were exported with schema `review_id, score, date, thumbs, cause_code, layer, persona, quote_flag`. Every 1–2★ review (`n = 309`) was individually read and assigned **exactly one** mutually exclusive primary root cause (`C1`–`C12`) under [`docs/CODING_RUBRIC.md`](docs/CODING_RUBRIC.md). Three-star reviews (`n = 58`) are labeled `NEUTRAL`; 4–5★ reviews (`n = 256`) are labeled `POS`.
  - *Reconciliation vs. earlier multi-label case notes:* Earlier multi-label keyword coding (`Livin_User_Inactivity_Diagnosis.md`) allowed one review to hit multiple codes and reported `55% / 26% / 19%`. Strict single-label primary coding confirms Layer 1 at **55.0%**, with Layer 2 at **28.2%** and Layer 3 at **16.8%** (`sum = 100.0%`).
- **Inter-rater agreement (`data/irr_audit_50.csv`, `data/irr_summary.json`):** A stratified blind random sample of **50 negative reviews** (`seed = 2026`: 28 L1, 14 L2, 8 L3) was independently coded by a blinded second rater using only `docs/CODING_RUBRIC.md` and raw review text (zero access to `coding.csv`):
  - **3-Layer agreement (Gate / Wall / Void):** **94.0%** (`47/50`), **Cohen's κ = 0.899**
  - **12-Code exact agreement (`C1`–`C12`):** **88.0%** (`44/50`), **Cohen's κ = 0.842**
  - **Human 2-person sign-off:** A clean blank rating sheet is staged at [`data/irr_human_review_sheet.csv`](data/irr_human_review_sheet.csv) for two independent human reviewers to complete before external citation.

---

## Limitations & Honesty Disclosures

1. **Reporting-period mismatch:** Registered users (`30.7M`, Q1 2025) and MAU (`~18.5M`, 2024) come from two different external reports in different periods. Dormant count (`12.2M`) is a derived subtraction, not an official Bank Mandiri disclosure.
2. **Play Store selection bias:** App-store reviews over-represent angry or blocked users; percentages measure **relative complaint share among dissatisfied reviewers**, not population churn rates.
3. **Estimated CASA & recovery assumptions:** Bank Mandiri does not disclose CASA balances by user activity tier (`Rp8.0M` active vs. `Rp1.5M` dormant is a team estimate). Incremental deposits may earn below the headline `4.93%` bank-wide NIM if deployed into liquid instruments, and all fee/CASA figures scale linearly with the `35%` reactivation assumption.
4. **PDF SMS line reconciliation:** In the original case PDF (`Dormant_User_Revenue_Loss_Model.pdf`), quarterly security SMS (`12.2M × 4 × Rp300 = Rp14.64B`) was rolled into the failed-login OTP row (`Rp2.75B + Rp14.64B = Rp17.39B ≈ Rp17.4B`). Both sub-lines are broken out explicitly in `data/assumptions.json` and the dashboard ledger.
5. **SNLIK literacy scope:** OJK-BPS SNLIK 2025 (`66.46%` national literacy vs. `80.51%` inclusion; urban `70.89%` vs. rural `59.60%`) publishes national and province-level estimates only — no official city/regency rankings exist.

---

## Quickstart & Verification

Python 3.12 + pandas + pytest (no database server, no Node toolchain, no external CDNs):

```bash
pip install -r requirements.txt
python build.py --check-only      # Runs all 8 hard data & reconciliation gates
python build.py                   # Validates data, writes data/summary_metrics.json & dashboard HTML
python -m pytest tests -v         # Runs 11 data/gate tests + 9 Playwright browser tests (skipped cleanly if Playwright is not installed)
```

To re-export the PDF and preview PNGs locally (requires local Chrome or Edge + `pymupdf` + `playwright`):

```bash
python scripts/export_pdf_preview.py
```

---

## Repository Layout

```text
index.html                              GitHub Pages entry redirect (HTML + PDF links)
.nojekyll                               Disables Jekyll processing for GitHub Pages
build.py                                Pandas validation gates, cost model, & zero-CDN HTML renderer
requirements.txt                        Minimal Python dependencies (pandas, pytest)
CHANGELOG.md                            Keep-a-Changelog release history
BUILD_LOG.md                            Detailed change log & step-by-step GitHub commit/push order
data/
  coding.csv                            623 coded reviews (309 negatives primary-coded C1-C12)
  assumptions.json                      Every user-base, cost, severity & roadmap input with source tags
  irr_audit_50.csv                      Row-by-row 50-review blinded IRR comparison
  irr_summary.json                      Exact raw agreement % and Cohen's kappa summary
  irr_human_review_sheet.csv            Blank 50-review sheet for 2-person human sign-off
  summary_metrics.json                  Auditable computed output generated by build.py
dashboard/
  livin_dormancy_dashboard.html         Self-contained one-page dashboard (inline SVGs, zero CDN)
  livin_dormancy_dashboard.pdf          4-page widescreen executive PDF export
  preview/                              Desktop, hero, mobile, and PDF page PNG previews
docs/
  CODING_RUBRIC.md                      Mutually exclusive C1-C12 primary coding rules
  SOURCES.md                            Full provenance register (Official / External / Derived / Estimate)
  GITHUB_PUSH_PLAN.md                   The release/push plan kept with the repo
scripts/
  export_coding.py                      Reproducible export of data/coding.csv from local JSON source
  compute_irr.py                        Computes IRR metrics and writes data/irr_audit_50.csv & JSON
  export_pdf_preview.py                 Headless Chrome/Edge PDF & PNG preview generator
tests/
  test_build.py                         11-test TDD suite verifying gates pass on real data, pure LF output, and loud failures
  test_interactive_deck.py              9 Playwright E2E behavioral tests for arrows, tabs, hover sync, pinning, sources panel, scenarios, Full View, print parity, and mobile overflow
.github/workflows/ci.yml                CI checks (Windows + Ubuntu) + gated GitHub Pages deploy
```

Full provenance details are documented in [`docs/SOURCES.md`](docs/SOURCES.md).
