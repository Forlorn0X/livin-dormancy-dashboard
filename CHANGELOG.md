# Changelog

All notable changes to this project are documented here. Format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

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
