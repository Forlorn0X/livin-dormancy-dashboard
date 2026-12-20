# Primary-Cause Review Coding Rubric (Livin' by Mandiri)

**Dataset:** 623 deduplicated Google Play reviews (`id.bmri.livin`, Indonesian locale, 23 Mar – 5 Aug 2026).  
**Scope of coding:** All 309 negative reviews (1★ = 250, 2★ = 59). 3★ reviews (n = 58) are labeled `NEUTRAL`; 4–5★ reviews (n = 256) are labeled `POS`.

## Assignment Rule (Mutually Exclusive Primary Root Cause)

Each negative review receives **exactly one** primary cause code (`C1`–`C12`) corresponding to the **upstream / blocking root cause** described by the user:

1. **Trigger priority:** If an app update explicitly triggered the failure (*"setelah update tidak bisa login/transfer"*), code **`C7` (Update regression)**.
2. **Access before downstream friction:** If the user cannot open or log into the app AND mentions secondary irritation (e.g., slow CS or missing features), code the access failure (**`C1`**, **`C2`**, **`C7`**, or **`C11`**) unless the review's central focus is an account/funds freeze (**`C12`**) or dead customer support (**`C9`**).
3. **Unelaborated 1–2★ reviews:** Ultra-short reviews expressing general dissatisfaction without naming an access, transaction, or fee failure (e.g., *"kurang bagus"*, *"jelek"*) are assigned to **`C6`** (general perceived value / UX dissatisfaction) and tracked transparently in methodology notes.

## Codebook (12 Causes Across 3 Dormancy Layers)

### Layer 1 — The Gate (Access & Reliability: Can't get in)

| Code | Name | Inclusion Criteria & Typical Signals |
|---|---|---|
| **C1** | Login & authentication failure | Cannot log in, stuck on loading/logo on open, OTP never arrives or rejected, reinstall-to-login loop (*"hapus lalu instal ulang"*), card-number login barrier, forced password change loop, biometric/fingerprint login broken, device/OS/accessibility lock blocking app entry, chronic *"layanan tidak tersedia"* on login/device migration. |
| **C2** | Crashes & force-close | App exits mid-session or on open (*"keluar sendiri"*, *"terus berhenti"*, *"mental"*, *"force close"*), blank screen (*"ngeblank"*), or freezes/reboots phone. |
| **C7** | Update regressions | Explicitly attributes login failure, crash, transfer bug, or device incompatibility to an app update (*"setelah update"*, *"habis update"*, *"per tanggal 24/6"*), or reports forced update loops / excessive breaking updates. |
| **C11** | Network sensitivity | Fails specifically on cellular/mobile data or weak/rural connections while other apps work (*"jaringan tidak stabil"*, *"harus pakai WiFi"*, *"pedalaman"*), or persistent *"belum berhasil terhubung"* connectivity failure. |

### Layer 2 — The Wall (Usability, Transactions, Onboarding & Recovery: Gets in, hits a wall)

| Code | Name | Inclusion Criteria & Typical Signals |
|---|---|---|
| **C4** | Failed / pending transactions | Transfer, QRIS, VA payment, bill pay, BI-FAST, or cash withdrawal fails or stays pending at moment of need; includes the recurring *"cek pengaturan jam/waktu otomatis"* transaction blocker and debited-but-failed QRIS/ATM transactions. |
| **C5** | Top-up & e-wallet linking errors | Specific failure topping up or linking e-wallets (Dana, GoPay, OVO, ShopeePay), e-toll NFC read failures, electricity/pulsa top-up errors, *"nomor tidak ditemukan"*, or restrictive top-up limits without fee grievance. |
| **C9** | Weak customer service & recovery | Primary complaint is unreachable/unhelpful support (14000 unanswered, email/WA ignored, branch/teller powerless, rude CS, unresolved mis-transfer or fraud dispute, slow branch teller queue/system). |
| **C10** | Onboarding, KYC & card delivery | New account opening stuck (*"pendaftaran"*, *"pembukaan rekening"*), e-KTP/NIK verification errors, facial recognition (*"verifikasi wajah"*) rejection loops, registration OTP failure, or physical debit card / passbook delivery failure (never arrived, wrong recipient, returned). |
| **C12** | Blocked account / funds stuck | Account or balance suddenly blocked/frozen (including code **`RPT-02`**), PIN auto-block trapping funds, funds trapped/missing/unexplained debit with account lockout. |

### Layer 3 — The Void (Engagement, Footprint & Value: Can use it, doesn't want to)

| Code | Name | Inclusion Criteria & Typical Signals |
|---|---|---|
| **C3** | Slow / heavy app | Sluggish performance (*"lemot"*, *"lambat"*, *"lelet"*, *"nge-lag"*) or excessive RAM/storage footprint forcing users on low-end phones to delete apps (when not completely blocked from opening). |
| **C6** | Feature overload, UX clutter & value gap | Calls for a simpler app (*"bikin mbanking yang simpel aja"*, *"kebanyakan fitur"*, *"rame kayak pasar"*), confusing navigation/e-billing UI, missing/removed features (PayLater, Power Cash, loans, credit card menu), or unelaborated generic 1–2★ dissatisfaction. |
| **C8** | Fees, admin charges & balance deductions | Monthly account/debit card admin fees, minimum balance penalties (*"saldo mengendap"*), transfer or e-wallet top-up admin fees vs. free competitors, early withdrawal penalties, or unsolicited credit card/insurance charges. |
