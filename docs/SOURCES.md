# Data Sources & Provenance Register

Every figure on the Livin' Dormancy Dashboard carries an explicit provenance tag distinguishing **official audited filings**, **external research**, **primary review dataset**, **derived calculations**, and **team estimates**. Source binaries (the local Billions case folder) are not committed to this repository; only structured, auditable CSV/JSON extracts live under `data/`.

## 1. Official Audited Filings

| Source Document | Figures Used | Page / Section | Notes |
|---|---|---|---|
| **PT Bank Mandiri (Persero) Tbk Annual Report 2024** (`AR_2024_English.pdf`) | Net profit FY2024: **IDR 55.1T** | p. 28 | Consolidated audited denominator for the 3.4% loss share |
| **Bank Mandiri Annual Report 2024** | CASA ratio: **74.83%** | p. 59 | Context on low-cost funding base |
| **Bank Mandiri Annual Report 2024** | Total CASA: **IDR 1,271.2T** | p. 76 | Baseline deposit pool |
| **Bank Mandiri Annual Report 2024** | Net Interest Margin (NIM): **4.93%** | p. 79 | Applied to estimated incremental CASA delta (sensitivity tested at 4.80%–5.00%) |
| **Bank Mandiri Annual Report 2024** | Livin' active users (Dec 2024): **14.874M**; Livin' fee-based income (FY2024): **IDR 2,624B**; Transaction volume: **3,879M**; Transaction value: **IDR 4,027T** | p. 308 (*Livin' Performance Highlights*) | Yields audited fee income per active user = **IDR 176,415/yr** (`2,624B / 14.874M`) and confirms a conservative ceiling of ~15.8M inactive users against 30.7M registered |
| **OJK-BPS SNLIK 2024 & 2025** (`RESEARCH/research_data.json`) | National financial literacy **66.46%** (2025) vs. inclusion **80.51%**; Urban literacy **70.89%** vs. Rural **59.60%** | National / Province tables | Official macro context only. SNLIK does **not** publish official city/regency rankings. |

## 2. External Industry Research (Non-Audited)

| Source | Figures Used | Period | Caveat |
|---|---|---|---|
| **The Digital Banker** (*Banking on Experience*) | Livin' registered users: **30.7M**; Q1 2025 txns: 1.1B; txn value: IDR 1,070T | Q1 2025 | Different reporting period than 2024 MAU |
| **GrowthShareMatrix** (*Porter's Five Forces of Bank Mandiri*) | Livin' Monthly Active Users (MAU): **~18.5M** | 2024 | Point-in-time estimate; 30-day active window sits above Dec-2024 AR active count (14.874M) |
| **Mulyanto et al. (2025)** (*Jurnal EKOMBITAL*, 4(1), 141–152) | **37.6%** negative sentiment across 5,000 Livin' reviews; login/crashes/slowness top themes | 2025 | External triangulation benchmark for Play Store coding |

## 3. Primary User-Review Dataset

| File | Scope | How Used |
|---|---|---|
| `RESEARCH/livin_reviews.json` (local source; coded into `data/coding.csv`) | **623** unique Google Play reviews (`id.bmri.livin`, Indonesian locale, **23 Mar – 5 Aug 2026**; 1★ = 250, 2★ = 59, 3★ = 58, 4★ = 33, 5★ = 223) | Every 1–2★ review (`n = 309`) individually read and assigned one mutually exclusive primary root cause (`C1`–`C12`) and dormancy layer (`1`–`3`) under `docs/CODING_RUBRIC.md`. |

## 4. Case Competition & Team Derived Models

| Source | Figures Used | Provenance Tag |
|---|---|---|
| `Case Release Billions Mini Case Competition 2026.pdf` | Strategic objective, CAN/CANNOT constraints, rural Siti persona, issue tree | **Case-provided** |
| `Livin_User_Inactivity_Diagnosis.md` (7 Aug 2026) | Three-layer framework (Gate / Wall / Void), 12 cause-code severity scores (`9.8` down to `2.1`), Phase 0 / 1 / 2 recommendations & KPIs | **Derived / Team diagnosis** |
| `Dormant_User_Revenue_Loss_Model.pdf` & `IDEA/Livin_CoPilot_Financial_Model_v4.xlsx` | **Rp1.86T/yr** revenue loss model (`35%` reactivation, `60%` fee ramp, `Rp6.5M` CASA delta, SMS/call-center overhead `Rp44.2B`), Bear/Base/Bull sensitivity bounds, ~Rp455B 24-month investment budget | **Derived / Team estimate** |
